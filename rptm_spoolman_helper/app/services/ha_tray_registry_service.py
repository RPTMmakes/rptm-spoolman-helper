"""Resolve the exact Home Assistant entity unique_id used by SpoolmanSync.

SpoolmanSync stores the selected tray's HA entity ``unique_id`` in
``spool.extra.active_tray``. Constructing a similar-looking value from printer
serial, AMS number and slot is unsafe because ha-bambulab prefixes the unique_id
with the printer model and may change naming details between integration
versions. This service reads the HA entity/device registries through the
Supervisor-proxied WebSocket API and returns the exact value.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any

from websockets.asyncio.client import connect


class HomeAssistantTrayRegistryError(RuntimeError):
    """Raised when the Home Assistant registry cannot be queried safely."""


@dataclass(frozen=True, slots=True)
class RegistrySnapshot:
    entities: list[dict[str, Any]]
    devices: list[dict[str, Any]]


class HomeAssistantTrayRegistryService:
    """Read and cache HA registry metadata needed for exact tray IDs."""

    def __init__(
        self,
        *,
        token: str | None = None,
        websocket_url: str | None = None,
        timeout: float = 8.0,
        cache_seconds: float = 30.0,
    ) -> None:
        self.token = token if token is not None else os.getenv("SUPERVISOR_TOKEN", "")
        self.websocket_url = (
            websocket_url
            or os.getenv("HOME_ASSISTANT_WEBSOCKET_URL")
            or "ws://supervisor/core/websocket"
        )
        self.timeout = timeout
        self.cache_seconds = max(cache_seconds, 0.0)
        self._snapshot: RegistrySnapshot | None = None
        self._snapshot_at = 0.0
        self._lock = asyncio.Lock()

    @staticmethod
    def _effective_translation_key(entity: dict[str, Any]) -> str | None:
        key = str(entity.get("translation_key") or "").strip()
        unique_id = str(entity.get("unique_id") or "")
        if key:
            if key == "tray":
                placeholders = entity.get("translation_placeholders") or {}
                tray_number = str(placeholders.get("tray_number") or "").strip()
                if tray_number.isdigit():
                    return f"tray_{tray_number}"
                match = re.search(r"_tray_(\d+)$", unique_id, re.IGNORECASE)
                if match:
                    return f"tray_{match.group(1)}"
            return key

        known = (
            "print_status",
            "tray_1",
            "tray_2",
            "tray_3",
            "tray_4",
            "external_spool",
        )
        lowered = unique_id.casefold()
        for candidate in known:
            if lowered.endswith(f"_{candidate}".casefold()):
                return candidate
        return None

    @staticmethod
    def _ams_number(entity: dict[str, Any], devices: dict[str, dict[str, Any]]) -> int:
        device = devices.get(str(entity.get("device_id") or "")) or {}
        name = str(device.get("name") or "")
        match = re.search(r"_AMS_(\d+)$", name, re.IGNORECASE)
        if match:
            return int(match.group(1))
        unique_id = str(entity.get("unique_id") or "")
        match = re.search(r"_AMS_(\d+)_tray_\d+$", unique_id, re.IGNORECASE)
        return int(match.group(1)) if match else 1

    @staticmethod
    def _candidate_rank(entity: dict[str, Any]) -> tuple[int, int, str]:
        """Prefer enabled, non-version-suffixed entities deterministically."""
        disabled = 1 if entity.get("disabled_by") else 0
        entity_id = str(entity.get("entity_id") or "")
        versioned = 1 if re.search(r"_\d+$", entity_id) else 0
        return disabled, versioned, entity_id

    async def _receive_result(
        self,
        websocket: Any,
        expected_ids: set[int],
    ) -> dict[int, Any]:
        results: dict[int, Any] = {}
        while expected_ids - results.keys():
            raw = await asyncio.wait_for(websocket.recv(), timeout=self.timeout)
            message = json.loads(raw)
            message_id = message.get("id")
            if message.get("type") != "result" or message_id not in expected_ids:
                continue
            if not message.get("success"):
                raise HomeAssistantTrayRegistryError(
                    f"Home Assistant registry command failed: {message.get('error')}"
                )
            results[int(message_id)] = message.get("result")
        return results

    async def _load_snapshot(self) -> RegistrySnapshot:
        if not self.token:
            raise HomeAssistantTrayRegistryError("Supervisor token is unavailable.")

        try:
            async with connect(
                self.websocket_url,
                open_timeout=self.timeout,
                close_timeout=1,
                max_size=8 * 1024 * 1024,
            ) as websocket:
                first = json.loads(
                    await asyncio.wait_for(websocket.recv(), timeout=self.timeout)
                )
                if first.get("type") != "auth_required":
                    raise HomeAssistantTrayRegistryError(
                        "Unexpected Home Assistant WebSocket handshake."
                    )
                await websocket.send(
                    json.dumps({"type": "auth", "access_token": self.token})
                )
                auth = json.loads(
                    await asyncio.wait_for(websocket.recv(), timeout=self.timeout)
                )
                if auth.get("type") != "auth_ok":
                    raise HomeAssistantTrayRegistryError(
                        f"Home Assistant WebSocket authentication failed: {auth.get('message', 'unknown error')}"
                    )

                await websocket.send(
                    json.dumps({"id": 1, "type": "config/entity_registry/list"})
                )
                await websocket.send(
                    json.dumps({"id": 2, "type": "config/device_registry/list"})
                )
                results = await self._receive_result(websocket, {1, 2})
        except HomeAssistantTrayRegistryError:
            raise
        except Exception as exc:  # pragma: no cover - network/runtime dependent
            raise HomeAssistantTrayRegistryError(
                f"Home Assistant registry could not be read: {exc}"
            ) from exc

        entities = [item for item in (results.get(1) or []) if isinstance(item, dict)]
        devices = [item for item in (results.get(2) or []) if isinstance(item, dict)]
        return RegistrySnapshot(entities=entities, devices=devices)

    async def snapshot(self, *, force: bool = False) -> RegistrySnapshot:
        now = time.monotonic()
        if (
            not force
            and self._snapshot is not None
            and now - self._snapshot_at <= self.cache_seconds
        ):
            return self._snapshot

        async with self._lock:
            now = time.monotonic()
            if (
                not force
                and self._snapshot is not None
                and now - self._snapshot_at <= self.cache_seconds
            ):
                return self._snapshot
            self._snapshot = await self._load_snapshot()
            self._snapshot_at = time.monotonic()
            return self._snapshot

    @classmethod
    def resolve_from_snapshot(
        cls,
        snapshot: RegistrySnapshot,
        *,
        printer_serial: str,
        assignment_type: str,
        ams_number: int = 1,
        slot_number: int | None = None,
    ) -> str | None:
        serial = str(printer_serial or "").strip()
        if not serial:
            return None
        if serial.casefold().startswith("virtual_"):
            if slot_number is None:
                return None
            return f"{serial}_tray_{slot_number}"

        serial_folded = serial.casefold()
        devices = {
            str(device.get("id") or ""): device
            for device in snapshot.devices
            if isinstance(device, dict)
        }
        candidates: list[dict[str, Any]] = []
        for entity in snapshot.entities:
            if str(entity.get("platform") or "") != "bambu_lab":
                continue
            if entity.get("disabled_by"):
                continue
            unique_id = str(entity.get("unique_id") or "")
            if serial_folded not in unique_id.casefold():
                continue
            key = cls._effective_translation_key(entity)
            if assignment_type == "external":
                if key == "external_spool":
                    candidates.append(entity)
                continue
            if slot_number is None or key != f"tray_{slot_number}":
                continue
            if cls._ams_number(entity, devices) == int(ams_number or 1):
                candidates.append(entity)

        if not candidates:
            return None
        candidates.sort(key=cls._candidate_rank)
        return str(candidates[0].get("unique_id") or "").strip() or None

    async def resolve_active_tray(
        self,
        *,
        printer_serial: str,
        assignment_type: str,
        ams_number: int = 1,
        slot_number: int | None = None,
    ) -> str | None:
        if str(printer_serial or "").casefold().startswith("virtual_"):
            if slot_number is None:
                return None
            return f"{printer_serial}_tray_{slot_number}"
        snapshot = await self.snapshot()
        return self.resolve_from_snapshot(
            snapshot,
            printer_serial=printer_serial,
            assignment_type=assignment_type,
            ams_number=ams_number,
            slot_number=slot_number,
        )


ha_tray_registry_service = HomeAssistantTrayRegistryService()
