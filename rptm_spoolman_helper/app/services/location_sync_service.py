"""Prepare and execute narrowly-scoped native Spoolman location updates."""

from __future__ import annotations

import asyncio
import copy
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import settings
from app.services.assignment_service import parse_assignment
from app.services.helper_settings_service import HelperPreferences
from app.services.spoolman_service import SpoolmanClient, spoolman_client


class LocationSyncError(RuntimeError):
    def __init__(self, key: str, **params: Any) -> None:
        self.key = key
        self.params = params
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}


@dataclass(slots=True)
class StoredLocationPlan:
    preview_id: str
    operations: list[dict[str, Any]]
    expires_at: datetime
    state: str = "ready"
    results: list[dict[str, Any]] = field(default_factory=list)


class LocationSyncService:
    def __init__(
        self,
        *,
        client: SpoolmanClient | None = None,
        ttl_minutes: int | None = None,
    ) -> None:
        self.client = client or spoolman_client
        self.ttl = timedelta(minutes=max(ttl_minutes or settings.plan_ttl_minutes, 1))
        self._plans: dict[str, StoredLocationPlan] = {}
        self._lock = asyncio.Lock()
        self.executed_operations_total = 0

    def _register(self, operations: list[dict[str, Any]]) -> StoredLocationPlan:
        now = datetime.now(UTC)
        self._plans = {
            key: plan
            for key, plan in self._plans.items()
            if plan.expires_at > now and plan.state == "ready"
        }
        preview_id = secrets.token_urlsafe(24)
        plan = StoredLocationPlan(preview_id, copy.deepcopy(operations), now + self.ttl)
        self._plans[preview_id] = plan
        return plan

    @staticmethod
    def _configured_locations(catalog: dict[str, Any]) -> set[str]:
        return {
            str(value).strip()
            for value in catalog.get("configured_locations", catalog.get("locations", []))
            if str(value).strip()
        }

    def build_preview(
        self,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> dict[str, Any]:
        configured = self._configured_locations(catalog)
        operations: list[dict[str, Any]] = []
        missing_targets: set[str] = set()
        missing_mappings: set[str] = set()

        for raw in catalog.get("spools", []):
            if not isinstance(raw, dict) or raw.get("archived"):
                continue
            extra = raw.get("extra") or {}
            active_tray = self.client._extra_text(extra, "active_tray")
            native = self.client._native_location_name(raw.get("location")) or ""
            assignment = parse_assignment(
                active_tray,
                native_location=native,
                aliases=preferences.printer_aliases,
            )
            if assignment is None:
                continue

            if assignment.is_virtual:
                target = str(preferences.printer_aliases.get(assignment.serial) or assignment.printer or "").strip()
            else:
                target = str(
                    preferences.sync_location_mappings.get(assignment.group_key)
                    or preferences.location_mappings.get(assignment.group_key)
                    or ""
                ).strip()
                if not target:
                    missing_mappings.add(assignment.group_label_for(preferences.ams_aliases))
                    continue

            if not target or target == native:
                continue
            if target not in configured:
                missing_targets.add(target)
                continue
            operations.append(
                {
                    "method": "PATCH",
                    "path": f"/api/v1/spool/{raw.get('id')}",
                    "spool_id": int(raw.get("id")),
                    "filament_name": str((raw.get("filament") or {}).get("name") or ""),
                    "active_tray": active_tray,
                    "current_location": native,
                    "target_location": target,
                    "allowed": True,
                    "executed": False,
                }
            )

        plan = self._register(operations)
        ready = bool(operations) and not missing_targets and not missing_mappings
        return {
            "preview_id": plan.preview_id,
            "can_execute": ready,
            "planned_operations": len(operations),
            "location_setting_operation": None,
            "executed_operations": 0,
            "missing_targets": sorted(missing_targets, key=str.casefold),
            "missing_mappings": sorted(missing_mappings, key=str.casefold),
            "operations": operations,
        }

    async def execute(self, preview_id: str, confirmation: str) -> dict[str, Any]:
        if confirmation != "WRITE_LOCATIONS_TO_SPOOLMAN":
            raise LocationSyncError("error.location_confirmation_missing")

        async with self._lock:
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= datetime.now(UTC):
                raise LocationSyncError("error.preview_expired")
            if plan.state != "ready":
                raise LocationSyncError("error.preview_already_used")
            plan.state = "executing"

        results: list[dict[str, Any]] = []
        try:
            target_locations = sorted({
                str(operation.get("target_location") or "").strip()
                for operation in plan.operations
                if str(operation.get("target_location") or "").strip()
            })
            catalog = await self.client.get_raw_catalog()
            configured = self._configured_locations(catalog)
            missing_locations = [value for value in target_locations if value not in configured]
            if missing_locations:
                raise LocationSyncError(
                    "error.location_target_missing",
                    locations=", ".join(missing_locations),
                )
            for operation in plan.operations:
                index = len(results) + 1
                updated = await self.client.update_spool_location(
                    int(operation["spool_id"]),
                    str(operation["target_location"]),
                )
                results.append(
                    {
                        "index": index,
                        "spool_id": operation["spool_id"],
                        "status": "updated",
                        "location": updated.get("location") or operation["target_location"],
                    }
                )
            plan.state = "completed"
            plan.results = copy.deepcopy(results)
            self.executed_operations_total += len(results)
            return {
                "status": "completed",
                "preview_id": preview_id,
                "planned_operations": len(plan.operations),
                "executed_operations": len(results),
                "results": results,
            }
        except Exception as exc:
            plan.state = "failed"
            plan.results = copy.deepcopy(results)
            raise LocationSyncError(
                "error.location_write_failed",
                operation=len(results) + 1,
                message=str(exc),
            ) from exc


location_sync_service = LocationSyncService()
