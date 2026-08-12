"""Preview and execute archive, restore and delete actions for physical spools."""

from __future__ import annotations

import asyncio
import copy
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.core.config import settings
from app.models.spoolman import SpoolLifecyclePreviewRequest
from app.services.spoolman_service import SpoolmanClient, spoolman_client


class SpoolLifecycleError(RuntimeError):
    def __init__(self, key: str, *, params: dict[str, Any] | None = None, results: list[dict[str, Any]] | None = None) -> None:
        self.key = key
        self.params = params or {}
        self.results = results or []
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params, "results": self.results}


@dataclass(slots=True)
class StoredLifecyclePlan:
    preview_id: str
    request: SpoolLifecyclePreviewRequest
    preview: dict[str, Any]
    expires_at: datetime
    state: str = "ready"
    results: list[dict[str, Any]] = field(default_factory=list)


class LifecyclePlanStore:
    def __init__(self, ttl_minutes: int = 30) -> None:
        self.ttl = timedelta(minutes=max(ttl_minutes, 1))
        self._plans: dict[str, StoredLifecyclePlan] = {}
        self._lock = asyncio.Lock()

    def register(self, request: SpoolLifecyclePreviewRequest, preview: dict[str, Any]) -> StoredLifecyclePlan:
        now = datetime.now(UTC)
        self._cleanup(now)
        plan = StoredLifecyclePlan(
            preview_id=secrets.token_urlsafe(24),
            request=request.model_copy(deep=True),
            preview=copy.deepcopy(preview),
            expires_at=now + self.ttl,
        )
        self._plans[plan.preview_id] = plan
        return plan

    def _cleanup(self, now: datetime) -> None:
        for key in [key for key, plan in self._plans.items() if plan.expires_at <= now and plan.state == "ready"]:
            self._plans.pop(key, None)

    async def claim(self, preview_id: str) -> StoredLifecyclePlan:
        async with self._lock:
            now = datetime.now(UTC)
            self._cleanup(now)
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= now:
                raise SpoolLifecycleError("error.preview_expired")
            if plan.state != "ready":
                raise SpoolLifecycleError("error.preview_already_used")
            plan.state = "executing"
            return plan

    async def finish(self, plan: StoredLifecyclePlan, state: str, results: list[dict[str, Any]]) -> None:
        async with self._lock:
            plan.state = state
            plan.results = copy.deepcopy(results)


def _raw_spool(catalog: dict[str, Any], spool_id: int) -> dict[str, Any]:
    spool = next((row for row in catalog.get("spools", []) if isinstance(row, dict) and int(row.get("id") or 0) == spool_id), None)
    if spool is None:
        raise SpoolLifecycleError("error.spool_not_found", params={"spool_id": spool_id})
    return spool


def build_spool_lifecycle_preview(request: SpoolLifecyclePreviewRequest, catalog: dict[str, Any]) -> dict[str, Any]:
    spool = _raw_spool(catalog, request.spool_id)
    normalized = SpoolmanClient.normalize_spool(spool)
    action = request.action
    archived = bool(spool.get("archived"))
    filament_id = int((spool.get("filament") or {}).get("id") or 0)
    other_filament_spools = [
        row for row in catalog.get("spools", [])
        if isinstance(row, dict)
        and int(row.get("id") or 0) != request.spool_id
        and int((row.get("filament") or {}).get("id") or 0) == filament_id
    ]
    orphan_filament_candidate = filament_id > 0 and not other_filament_spools
    if action in {"archive", "delete"} and bool(normalized.get("assigned")):
        raise SpoolLifecycleError("error.spool_lifecycle_assigned")
    if request.delete_orphan_filament and action != "delete":
        raise SpoolLifecycleError("error.operation_not_allowed")
    if request.delete_orphan_filament and not orphan_filament_candidate:
        raise SpoolLifecycleError("error.filament_still_in_use")

    operations: list[dict[str, Any]] = []
    if action == "archive":
        if archived and not request.set_remaining_zero:
            raise SpoolLifecycleError("error.spool_already_archived")
        payload: dict[str, Any] = {"archived": True}
        if request.set_remaining_zero and float(normalized.get("remaining_weight") or 0) != 0:
            payload["remaining_weight"] = 0.0
        operations.append({"method": "PATCH", "path": f"/api/v1/spool/{request.spool_id}", "payload": payload, "executed": False})
    elif action == "restore":
        if not archived:
            raise SpoolLifecycleError("error.spool_not_archived")
        operations.append({"method": "PATCH", "path": f"/api/v1/spool/{request.spool_id}", "payload": {"archived": False}, "executed": False})
    elif action == "delete":
        operations.append({"method": "DELETE", "path": f"/api/v1/spool/{request.spool_id}", "payload": None, "executed": False})
        if request.delete_orphan_filament:
            operations.append({"method": "DELETE", "path": f"/api/v1/filament/{filament_id}", "payload": None, "executed": False})
    else:  # pragma: no cover - protected by pydantic Literal
        raise SpoolLifecycleError("error.operation_not_allowed")

    return {
        "preview_only": True,
        "executed_operations": 0,
        "action": action,
        "spool": {
            "id": normalized.get("id"),
            "filament_name": normalized.get("filament_name"),
            "vendor_name": normalized.get("vendor_name"),
            "remaining_weight": normalized.get("remaining_weight"),
            "location": normalized.get("location"),
            "archived": archived,
            "filament_id": filament_id or None,
            "orphan_filament_candidate": orphan_filament_candidate,
        },
        "operations": operations,
    }


class SpoolLifecycleService:
    def __init__(self, *, client: SpoolmanClient | None = None, plan_store: LifecyclePlanStore | None = None, write_enabled: Callable[[], bool] | None = None) -> None:
        self.client = client or spoolman_client
        self.plan_store = plan_store or LifecyclePlanStore(settings.preview_ttl_minutes)
        self._write_enabled = write_enabled or (lambda: settings.write_enabled)
        self.executed_operations_total = 0

    def register_preview(self, request: SpoolLifecyclePreviewRequest, preview: dict[str, Any]) -> dict[str, Any]:
        plan = self.plan_store.register(request, preview)
        result = copy.deepcopy(preview)
        result.update({
            "preview_id": plan.preview_id,
            "preview_expires_at": plan.expires_at.isoformat(),
            "write_enabled": self._write_enabled(),
            "can_execute": self._write_enabled(),
        })
        return result

    async def execute(self, preview_id: str, confirmation: str) -> dict[str, Any]:
        if not self._write_enabled():
            raise SpoolLifecycleError("error.write_disabled")
        if confirmation != "WRITE_SPOOL_LIFECYCLE_TO_SPOOLMAN":
            raise SpoolLifecycleError("error.lifecycle_confirmation_missing")
        plan = await self.plan_store.claim(preview_id)
        results: list[dict[str, Any]] = []
        try:
            catalog = await self.client.get_raw_catalog()
            preview = build_spool_lifecycle_preview(plan.request, catalog)
            for operation in preview["operations"]:
                path = operation["path"]
                if operation["method"] == "DELETE" and path.startswith("/api/v1/spool/"):
                    await self.client.delete_spool(plan.request.spool_id)
                    result_id = plan.request.spool_id
                    status = "deleted"
                elif operation["method"] == "DELETE" and path.startswith("/api/v1/filament/"):
                    filament_id = int(path.rsplit("/", 1)[-1])
                    await self.client.delete_filament(filament_id)
                    result_id = filament_id
                    status = "deleted"
                else:
                    updated = await self.client.update_spool_metadata(plan.request.spool_id, operation["payload"])
                    if not isinstance(updated, dict):
                        raise SpoolLifecycleError("error.invalid_write_response")
                    expected = plan.request.action == "archive"
                    if bool(updated.get("archived")) != expected:
                        raise SpoolLifecycleError("error.lifecycle_readback_failed")
                    if plan.request.set_remaining_zero and float(SpoolmanClient.normalize_spool(updated).get("remaining_weight") or 0) != 0:
                        raise SpoolLifecycleError("error.lifecycle_readback_failed")
                    result_id = plan.request.spool_id
                    status = "updated"
                results.append({"index": len(results) + 1, "method": operation["method"], "path": path, "status": status, "id": result_id, "verified": True})

            after = await self.client.get_raw_catalog()
            spool_exists = any(isinstance(row, dict) and int(row.get("id") or 0) == plan.request.spool_id for row in after.get("spools", []))
            if plan.request.action == "delete" and spool_exists:
                raise SpoolLifecycleError("error.lifecycle_readback_failed")
            if plan.request.action != "delete" and not spool_exists:
                raise SpoolLifecycleError("error.lifecycle_readback_failed")
            if plan.request.delete_orphan_filament:
                deleted_filament_id = int(preview.get("spool", {}).get("filament_id") or 0)
                filament_exists = any(isinstance(row, dict) and int(row.get("id") or 0) == deleted_filament_id for row in after.get("filaments", []))
                if filament_exists:
                    raise SpoolLifecycleError("error.lifecycle_readback_failed")

            self.executed_operations_total += len(results)
            await self.plan_store.finish(plan, "completed", results)
            return {"status": "completed", "preview_id": preview_id, "action": plan.request.action, "executed_operations": len(results), "readback_verified": True, "results": results}
        except SpoolLifecycleError as exc:
            await self.plan_store.finish(plan, "failed", exc.results or results)
            raise
        except Exception as exc:
            await self.plan_store.finish(plan, "failed", results)
            raise SpoolLifecycleError("error.write_operation_failed", params={"operation": 1, "message": str(exc)}, results=results) from exc


spool_lifecycle_service = SpoolLifecycleService()
