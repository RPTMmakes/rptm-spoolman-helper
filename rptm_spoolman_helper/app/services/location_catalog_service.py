"""Controlled creation of native Spoolman storage locations."""

from __future__ import annotations

import asyncio
import copy
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.core.config import settings
from app.services.spoolman_service import SpoolmanClient, spoolman_client


class LocationCatalogError(RuntimeError):
    def __init__(self, key: str, **params: Any) -> None:
        self.key = key
        self.params = params
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}


@dataclass(slots=True)
class StoredLocationCreatePlan:
    preview_id: str
    location: str
    merged_locations: list[str]
    expires_at: datetime
    state: str = "ready"


class LocationCatalogService:
    def __init__(
        self,
        *,
        client: SpoolmanClient | None = None,
        write_enabled: Callable[[], bool] | None = None,
        ttl_minutes: int | None = None,
    ) -> None:
        self.client = client or spoolman_client
        self._write_enabled = write_enabled or (lambda: settings.write_enabled)
        self.ttl = timedelta(minutes=max(ttl_minutes or settings.preview_ttl_minutes, 1))
        self._plans: dict[str, StoredLocationCreatePlan] = {}
        self._lock = asyncio.Lock()
        self.executed_operations_total = 0

    @staticmethod
    def _normalize(value: str) -> str:
        location = " ".join(str(value or "").strip().split())
        if not location:
            raise LocationCatalogError("error.location_required")
        if len(location) > 64:
            raise LocationCatalogError("error.location_too_long")
        return location

    def build_preview(self, name: str, catalog: dict[str, Any]) -> dict[str, Any]:
        location = self._normalize(name)
        current = sorted({
            str(value).strip()
            for value in catalog.get("configured_locations", catalog.get("locations", []))
            if str(value).strip()
        }, key=str.casefold)
        existing = next((value for value in current if value.casefold() == location.casefold()), None)
        merged = current if existing else sorted([*current, location], key=str.casefold)

        now = datetime.now(UTC)
        self._plans = {
            key: plan for key, plan in self._plans.items()
            if plan.expires_at > now and plan.state == "ready"
        }
        preview_id = secrets.token_urlsafe(24)
        self._plans[preview_id] = StoredLocationCreatePlan(
            preview_id=preview_id,
            location=existing or location,
            merged_locations=copy.deepcopy(merged),
            expires_at=now + self.ttl,
        )
        return {
            "preview_id": preview_id,
            "preview_only": True,
            "write_enabled": self._write_enabled(),
            "can_execute": self._write_enabled() and existing is None,
            "already_exists": existing is not None,
            "location": existing or location,
            "planned_operations": 0 if existing else 1,
            "operation": None if existing else {
                "method": "POST",
                "path": "/api/v1/setting/locations",
                "payload": merged,
                "executed": False,
            },
        }

    async def execute(self, preview_id: str, confirmation: str) -> dict[str, Any]:
        if not self._write_enabled():
            raise LocationCatalogError("error.write_disabled")
        if confirmation != "CREATE_SPOOLMAN_LOCATION":
            raise LocationCatalogError("error.location_create_confirmation_missing")
        async with self._lock:
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= datetime.now(UTC):
                raise LocationCatalogError("error.preview_expired")
            if plan.state != "ready":
                raise LocationCatalogError("error.preview_already_used")
            plan.state = "executing"
        try:
            result = await self.client.ensure_locations([plan.location])
            plan.state = "completed"
            executed = 1 if result is not None else 0
            self.executed_operations_total += executed
            return {
                "status": "completed",
                "preview_id": preview_id,
                "executed_operations": executed,
                "location": plan.location,
                "already_existed": result is None,
            }
        except Exception as exc:
            plan.state = "failed"
            raise LocationCatalogError("error.location_create_failed", message=str(exc)) from exc


location_catalog_service = LocationCatalogService()
