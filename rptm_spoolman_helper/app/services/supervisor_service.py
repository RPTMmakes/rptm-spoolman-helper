"""Read-only discovery and log access for companion Home Assistant apps."""

from __future__ import annotations

import os
import re
from typing import Any

import httpx


class SupervisorConnectionError(RuntimeError):
    """Raised when the Home Assistant Supervisor cannot be queried."""


class SupervisorClient:
    """Minimal Supervisor client used to discover and read SpoolmanSync logs."""

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 5.0,
    ) -> None:
        self.base_url = (base_url or os.getenv("SUPERVISOR_URL") or "http://supervisor").rstrip("/")
        self.token = token if token is not None else os.getenv("SUPERVISOR_TOKEN", "")
        self.timeout = timeout

    @staticmethod
    def _normalized(value: Any) -> str:
        return re.sub(r"[^a-z0-9]", "", str(value or "").lower())

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    @staticmethod
    def _addon_rows(payload: Any) -> list[dict[str, Any]]:
        data = payload.get("data", payload) if isinstance(payload, dict) else payload
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = data.get("addons") or data.get("apps") or []
        else:
            rows = []
        return [item for item in rows if isinstance(item, dict)]

    async def find_spoolman(self) -> dict[str, Any] | None:
        """Return the installed Spoolman app, excluding SpoolmanSync."""
        if not self.token:
            return None

        payloads: list[Any] = []
        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for endpoint in ("addons", "apps"):
                try:
                    response = await client.get(
                        f"{self.base_url}/{endpoint}",
                        headers=self._headers,
                    )
                    if response.status_code == 404:
                        continue
                    response.raise_for_status()
                    payloads.append(response.json())
                    break
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc

        candidates: list[dict[str, Any]] = []
        for payload in payloads:
            for addon in self._addon_rows(payload):
                name = self._normalized(addon.get("name"))
                slug = self._normalized(addon.get("slug") or addon.get("id"))
                combined = name + slug
                if "spoolman" in combined and "sync" not in combined:
                    candidates.append(addon)

        if not candidates:
            if not payloads and last_error is not None:
                raise SupervisorConnectionError(
                    "Home Assistant Supervisor konnte nicht gelesen werden."
                ) from last_error
            return None

        candidates.sort(
            key=lambda addon: (
                not bool(addon.get("installed", addon.get("version"))),
                self._normalized(addon.get("name")) != "spoolman",
                str(addon.get("name") or addon.get("slug") or ""),
            )
        )
        return candidates[0]


    async def find_spoolmansync(self) -> dict[str, Any] | None:
        """Return the installed SpoolmanSync app, if Supervisor exposes it."""
        if not self.token:
            return None

        payloads: list[Any] = []
        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for endpoint in ("addons", "apps"):
                try:
                    response = await client.get(
                        f"{self.base_url}/{endpoint}",
                        headers=self._headers,
                    )
                    if response.status_code == 404:
                        continue
                    response.raise_for_status()
                    payloads.append(response.json())
                    break
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc

        candidates: list[dict[str, Any]] = []
        for payload in payloads:
            for addon in self._addon_rows(payload):
                name = self._normalized(addon.get("name"))
                slug = self._normalized(addon.get("slug") or addon.get("id"))
                if "spoolman" in name + slug and "sync" in name + slug:
                    candidates.append(addon)

        if not candidates:
            if not payloads and last_error is not None:
                raise SupervisorConnectionError(
                    "Home Assistant Supervisor konnte nicht gelesen werden."
                ) from last_error
            return None

        candidates.sort(
            key=lambda addon: (
                not bool(addon.get("installed", addon.get("version"))),
                self._normalized(addon.get("name")) != "spoolmansync",
                str(addon.get("name") or addon.get("slug") or ""),
            )
        )
        return candidates[0]


    async def get_addon_info(self, slug: str) -> dict[str, Any]:
        """Return detailed app info, including options and exposed ports."""
        if not self.token:
            raise SupervisorConnectionError("Supervisor-Token fehlt.")
        clean_slug = str(slug or "").strip()
        if not clean_slug or not re.fullmatch(r"[a-zA-Z0-9_\-]+", clean_slug):
            raise SupervisorConnectionError("Ungültiger App-Slug.")

        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for prefix in ("addons", "apps"):
                try:
                    response = await client.get(
                        f"{self.base_url}/{prefix}/{clean_slug}/info",
                        headers=self._headers,
                    )
                    if response.status_code == 404:
                        continue
                    response.raise_for_status()
                    payload = response.json()
                    data = payload.get("data", payload) if isinstance(payload, dict) else payload
                    if isinstance(data, dict):
                        return data
                except (httpx.HTTPError, ValueError) as exc:
                    last_error = exc

        raise SupervisorConnectionError(
            "App-Informationen konnten nicht gelesen werden."
        ) from last_error

    async def get_addon_logs(self, slug: str, *, lines: int = 400) -> str:
        """Read recent log output for one installed app without modifying it."""
        if not self.token:
            raise SupervisorConnectionError("Supervisor-Token fehlt.")
        clean_slug = str(slug or "").strip()
        if not clean_slug or not re.fullmatch(r"[a-zA-Z0-9_\-]+", clean_slug):
            raise SupervisorConnectionError("Ungültiger SpoolmanSync-Slug.")

        last_error: Exception | None = None
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for prefix in ("addons", "apps"):
                try:
                    response = await client.get(
                        f"{self.base_url}/{prefix}/{clean_slug}/logs",
                        headers=self._headers,
                    )
                    if response.status_code == 404:
                        continue
                    response.raise_for_status()
                    text = response.text
                    try:
                        payload = response.json()
                    except ValueError:
                        payload = None
                    if isinstance(payload, dict):
                        data = payload.get("data", payload)
                        if isinstance(data, dict):
                            text = str(data.get("logs") or data.get("log") or text)
                        elif isinstance(data, str):
                            text = data
                    rows = text.splitlines()
                    return "\n".join(rows[-max(20, min(int(lines), 2000)):])
                except httpx.HTTPError as exc:
                    last_error = exc

        raise SupervisorConnectionError(
            "SpoolmanSync-Logs konnten nicht gelesen werden."
        ) from last_error


supervisor_client = SupervisorClient()
