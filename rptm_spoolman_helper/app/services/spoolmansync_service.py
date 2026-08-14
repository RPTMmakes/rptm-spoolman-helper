"""Read-only access to SpoolmanSync's public HTTP API."""

from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.services.supervisor_service import (
    SupervisorConnectionError,
    SupervisorClient,
    supervisor_client,
)


class SpoolmanSyncConnectionError(RuntimeError):
    """Raised when the installed SpoolmanSync app cannot be reached."""


@dataclass(slots=True)
class CachedInventory:
    value: dict[str, Any]
    created_at: float


class SpoolmanSyncClient:
    """Discover and query SpoolmanSync without modifying its data."""

    def __init__(
        self,
        *,
        supervisor: SupervisorClient | None = None,
        timeout: float = 5.0,
        cache_seconds: float = 10.0,
    ) -> None:
        self.supervisor = supervisor or supervisor_client
        self.timeout = timeout
        self.cache_seconds = max(cache_seconds, 0.0)
        self._cache: CachedInventory | None = None
        self._lock = asyncio.Lock()

    @staticmethod
    def _port(info: dict[str, Any]) -> int:
        options = info.get("options") if isinstance(info, dict) else None
        raw = options.get("port") if isinstance(options, dict) else None
        try:
            port = int(raw)
        except (TypeError, ValueError):
            port = 3000
        return port if 1 <= port <= 65535 else 3000

    async def _discovery(self) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        addon = await self.supervisor.find_spoolmansync()
        if not addon:
            return None, {}
        slug = str(addon.get("slug") or addon.get("id") or "").strip()
        if not slug:
            return addon, {}
        try:
            info = await self.supervisor.get_addon_info(slug)
        except SupervisorConnectionError:
            info = {}
        return addon, info

    @staticmethod
    def _unique(values: list[str]) -> list[str]:
        result: list[str] = []
        for value in values:
            normalized = str(value or "").rstrip("/")
            if normalized and normalized not in result:
                result.append(normalized)
        return result

    def _candidate_urls(
        self,
        addon: dict[str, Any] | None,
        info: dict[str, Any],
    ) -> list[str]:
        port = self._port(info)
        configured = os.getenv("RPTM_SPOOLMANSYNC_URL", "").strip()
        spoolman_host = urlsplit(settings.spoolman_url).hostname or ""
        slug = str((addon or {}).get("slug") or (addon or {}).get("id") or "").strip()
        dns_name = slug.replace("_", "-") if slug else ""
        hostname = str(info.get("hostname") or "").strip()
        return self._unique([
            configured,
            f"http://{spoolman_host}:{port}" if spoolman_host else "",
            f"http://{hostname}:{port}" if hostname else "",
            f"http://{dns_name}:{port}" if dns_name else "",
            f"http://172.30.32.1:{port}",
            f"http://homeassistant.local:{port}",
        ])

    async def _get_json(self, path: str, *, params: dict[str, Any] | None = None) -> tuple[Any, str]:
        try:
            addon, info = await self._discovery()
        except SupervisorConnectionError as exc:
            raise SpoolmanSyncConnectionError(str(exc)) from exc
        if not addon:
            raise SpoolmanSyncConnectionError("SpoolmanSync ist nicht installiert.")

        errors: list[str] = []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for base_url in self._candidate_urls(addon, info):
                try:
                    response = await client.get(f"{base_url}{path}", params=params)
                    response.raise_for_status()
                    return response.json(), base_url
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append(f"{base_url}: {exc}")
        raise SpoolmanSyncConnectionError(
            "SpoolmanSync-API konnte nicht erreicht werden. " + " | ".join(errors[-3:])
        )

    async def get_inventory(self, *, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        if (
            not force
            and self._cache is not None
            and now - self._cache.created_at <= self.cache_seconds
        ):
            return self._cache.value

        async with self._lock:
            now = time.monotonic()
            if (
                not force
                and self._cache is not None
                and now - self._cache.created_at <= self.cache_seconds
            ):
                return self._cache.value

            printers_payload, source = await self._get_json("/api/printers")
            try:
                virtual_payload, _ = await self._get_json("/api/virtual-printers")
            except SpoolmanSyncConnectionError:
                virtual_payload = {}
            try:
                settings_payload, _ = await self._get_json("/api/settings")
            except SpoolmanSyncConnectionError:
                settings_payload = {}

            printers = (
                printers_payload.get("printers", [])
                if isinstance(printers_payload, dict)
                else []
            )
            virtual_printers = (
                virtual_payload.get("virtualPrinters", [])
                if isinstance(virtual_payload, dict)
                else []
            )
            value = {
                "available": True,
                "source": source,
                "printers": [item for item in printers if isinstance(item, dict)],
                "virtual_printers": [
                    item for item in virtual_printers if isinstance(item, dict)
                ],
                "sync_spoolman_location": bool(
                    settings_payload.get("syncSpoolmanLocation")
                    if isinstance(settings_payload, dict)
                    else False
                ),
            }
            self._cache = CachedInventory(value=value, created_at=time.monotonic())
            return value


    async def get_settings(self) -> dict[str, Any]:
        """Return the small public SpoolmanSync settings needed for conflict checks."""
        payload, source = await self._get_json("/api/settings")
        data = payload if isinstance(payload, dict) else {}
        return {
            "available": True,
            "source": source,
            "sync_spoolman_location": bool(data.get("syncSpoolmanLocation")),
            "unassigned_spool_location": str(data.get("unassignedSpoolLocation") or ""),
        }

    @staticmethod
    def printer_aliases(inventory: dict[str, Any]) -> dict[str, str]:
        """Return stable Active-Tray serial -> friendly printer/location names."""
        aliases: dict[str, str] = {}
        for printer in inventory.get("printers", []) if isinstance(inventory, dict) else []:
            if not isinstance(printer, dict):
                continue
            name = str(printer.get("name") or "").strip()
            if not name:
                continue
            candidates: list[Any] = [printer.get("prefix"), printer.get("entity_id")]
            for ams in printer.get("ams_units") or []:
                if not isinstance(ams, dict):
                    continue
                for tray in ams.get("trays") or []:
                    if isinstance(tray, dict):
                        candidates.extend([tray.get("unique_id"), tray.get("entity_id")])
            for tray in printer.get("external_spools") or []:
                if isinstance(tray, dict):
                    candidates.extend([tray.get("unique_id"), tray.get("entity_id")])
            serial = ""
            for candidate in candidates:
                match = re.search(r"[A-Z0-9]{12,}", str(candidate or ""), re.IGNORECASE)
                if match:
                    serial = match.group(0).upper()
                    break
            if serial:
                aliases[serial] = name

        for printer in inventory.get("virtual_printers", []) if isinstance(inventory, dict) else []:
            if not isinstance(printer, dict):
                continue
            name = str(printer.get("name") or "").strip()
            if name:
                aliases[f"virtual_{name}"] = name
        return aliases

    async def get_activity_logs(self, *, limit: int = 200, filter_name: str = "all") -> dict[str, Any]:
        selected = filter_name if filter_name in {"all", "actions", "tray_changes", "errors"} else "all"
        payload, source = await self._get_json(
            "/api/logs",
            params={"limit": max(1, min(int(limit), 100)), "filter": selected},
        )
        logs = payload.get("logs", []) if isinstance(payload, dict) else []
        return {
            "available": True,
            "source": source,
            "logs": [item for item in logs if isinstance(item, dict)],
            "pagination": payload.get("pagination", {}) if isinstance(payload, dict) else {},
        }


spoolmansync_client = SpoolmanSyncClient()
