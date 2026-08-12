"""Preview and execute safe filament/color reassignment for one physical spool."""

from __future__ import annotations

import asyncio
import copy
import json
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.core.config import settings
from app.models.spoolman import SpoolFilamentChangePreviewRequest
from app.services.capture_preview_service import (
    _clean_hex,
    _clean_text,
    _decoded_extra_value,
    _existing_filament,
    _product_line_from_filament,
    resolve_extra_field_key,
)
from app.services.spoolman_service import SpoolmanClient, spoolman_client


class SpoolFilamentChangeError(RuntimeError):
    def __init__(self, key: str, *, params: dict[str, Any] | None = None, results: list[dict[str, Any]] | None = None) -> None:
        self.key = key
        self.params = params or {}
        self.results = results or []
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params, "results": self.results}


@dataclass(slots=True)
class StoredFilamentChangePlan:
    preview_id: str
    request: SpoolFilamentChangePreviewRequest
    preview: dict[str, Any]
    expires_at: datetime
    state: str = "ready"
    results: list[dict[str, Any]] = field(default_factory=list)


class FilamentChangePlanStore:
    def __init__(self, ttl_minutes: int = 30) -> None:
        self.ttl = timedelta(minutes=max(ttl_minutes, 1))
        self._plans: dict[str, StoredFilamentChangePlan] = {}
        self._lock = asyncio.Lock()

    def register(self, request: SpoolFilamentChangePreviewRequest, preview: dict[str, Any]) -> StoredFilamentChangePlan:
        now = datetime.now(UTC)
        self._cleanup(now)
        plan = StoredFilamentChangePlan(secrets.token_urlsafe(24), request.model_copy(deep=True), copy.deepcopy(preview), now + self.ttl)
        self._plans[plan.preview_id] = plan
        return plan

    def _cleanup(self, now: datetime) -> None:
        for key in [key for key, plan in self._plans.items() if plan.expires_at <= now and plan.state == "ready"]:
            self._plans.pop(key, None)

    async def claim(self, preview_id: str) -> StoredFilamentChangePlan:
        async with self._lock:
            now = datetime.now(UTC)
            self._cleanup(now)
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= now:
                raise SpoolFilamentChangeError("error.preview_expired")
            if plan.state != "ready":
                raise SpoolFilamentChangeError("error.preview_already_used")
            plan.state = "executing"
            return plan

    async def finish(self, plan: StoredFilamentChangePlan, state: str, results: list[dict[str, Any]]) -> None:
        async with self._lock:
            plan.state = state
            plan.results = copy.deepcopy(results)


def _find_spool(catalog: dict[str, Any], spool_id: int) -> dict[str, Any]:
    spool = next((row for row in catalog.get("spools", []) if isinstance(row, dict) and int(row.get("id") or 0) == spool_id), None)
    if spool is None:
        raise SpoolFilamentChangeError("error.spool_not_found", params={"spool_id": spool_id})
    return spool


def _find_filament(catalog: dict[str, Any], filament_id: int | None) -> dict[str, Any] | None:
    if filament_id is None:
        return None
    return next((row for row in catalog.get("filaments", []) if isinstance(row, dict) and int(row.get("id") or 0) == filament_id), None)


def _new_color_payload(request: SpoolFilamentChangePreviewRequest, source: dict[str, Any], catalog: dict[str, Any]) -> tuple[dict[str, Any] | None, int | str, str]:
    vendor = source.get("vendor") or {}
    vendor_id = vendor.get("id")
    if not isinstance(vendor_id, int) or vendor_id <= 0:
        raise SpoolFilamentChangeError("error.vendor_missing")
    color_name = _clean_text(request.color_name)
    if not color_name:
        raise SpoolFilamentChangeError("error.color_name_missing", params={"index": 1})
    primary = _clean_hex(request.color_hex)
    multi: list[str] = []
    direction: str | None = None
    if request.color_mode == "multi":
        secondary = _clean_hex(request.secondary_color_hex)
        if primary == secondary:
            raise SpoolFilamentChangeError("error.multi_colors_equal")
        direction = _clean_text(request.multi_color_direction)
        if direction not in {"coaxial", "longitudinal"}:
            raise SpoolFilamentChangeError("error.multi_direction_missing")
        multi = [primary, secondary]

    product_line = _product_line_from_filament(source)
    name = f"{product_line} - {color_name}"
    existing = _existing_filament(catalog, vendor_id=vendor_id, name=name, color_hex=primary, multi_color_hexes=multi, multi_color_direction=direction)
    if existing:
        return None, int(existing["id"]), name

    source_extra = source.get("extra") or {}
    additives = _decoded_extra_value(source_extra, "material_additives")
    if additives is None:
        additives = _decoded_extra_value(source_extra, "material_variant", "filament_subtype", "material_subtype")
    if isinstance(additives, list):
        additives = ", ".join(str(value).strip() for value in additives if str(value).strip())
    additives = _clean_text(additives)
    finish = _clean_text(_decoded_extra_value(source_extra, "finish", "surface")) or "Normal"
    material_additives_key = resolve_extra_field_key(catalog, "filament", "material_additives")
    finish_key = resolve_extra_field_key(catalog, "filament", "finish")
    payload: dict[str, Any] = {
        "name": name,
        "vendor_id": vendor_id,
        "material": _clean_text(source.get("material")),
        "density": float(source.get("density") or 1.24),
        "diameter": float(source.get("diameter") or 1.75),
        "weight": float(source.get("weight") or 1000),
        "comment": f"Produktlinie: {product_line}",
        "extra": {
            material_additives_key: json.dumps(additives, ensure_ascii=False),
            finish_key: json.dumps(finish, ensure_ascii=False),
        },
    }
    if source.get("settings_extruder_temp") is not None:
        payload["settings_extruder_temp"] = source.get("settings_extruder_temp")
    if source.get("settings_bed_temp") is not None:
        payload["settings_bed_temp"] = source.get("settings_bed_temp")
    if multi:
        payload["multi_color_hexes"] = ",".join(multi)
        payload["multi_color_direction"] = direction
    else:
        payload["color_hex"] = primary
    return payload, "$filament.id", name


def build_spool_filament_change_preview(request: SpoolFilamentChangePreviewRequest, catalog: dict[str, Any]) -> dict[str, Any]:
    spool = _find_spool(catalog, request.spool_id)
    current = spool.get("filament") or {}
    current_id = int(current.get("id") or 0)
    other_current_spools = [
        row for row in catalog.get("spools", [])
        if isinstance(row, dict)
        and int(row.get("id") or 0) != request.spool_id
        and int((row.get("filament") or {}).get("id") or 0) == current_id
    ]
    if request.delete_orphan_source_filament and (current_id <= 0 or other_current_spools):
        raise SpoolFilamentChangeError("error.filament_still_in_use")
    operations: list[dict[str, Any]] = []

    target_name = ""
    if request.target_filament_id is not None:
        target = _find_filament(catalog, request.target_filament_id)
        if target is None:
            raise SpoolFilamentChangeError("error.filament_missing")
        target_ref: int | str = int(target["id"])
        target_name = _clean_text(target.get("name"))
    else:
        source_id = request.source_filament_id or current_id
        source = _find_filament(catalog, source_id)
        if source is None:
            raise SpoolFilamentChangeError("error.filament_missing")
        payload, target_ref, target_name = _new_color_payload(request, source, catalog)
        if payload is not None:
            operations.append({"method": "POST", "path": "/api/v1/filament", "payload": payload, "result_ref": "$filament", "executed": False})

    if isinstance(target_ref, int) and target_ref == current_id:
        raise SpoolFilamentChangeError("error.no_spool_changes")
    operations.append({"method": "PATCH", "path": f"/api/v1/spool/{request.spool_id}", "payload": {"filament_id": target_ref}, "executed": False})
    if request.delete_orphan_source_filament:
        operations.append({"method": "DELETE", "path": f"/api/v1/filament/{current_id}", "payload": None, "executed": False})
    return {
        "preview_only": True,
        "executed_operations": 0,
        "spool": {"id": request.spool_id, "current_filament_id": current_id, "current_filament_name": current.get("name"), "target_filament_name": target_name, "source_orphan_candidate": not other_current_spools},
        "operations": operations,
    }


class SpoolFilamentChangeService:
    def __init__(self, *, client: SpoolmanClient | None = None, plan_store: FilamentChangePlanStore | None = None, write_enabled: Callable[[], bool] | None = None) -> None:
        self.client = client or spoolman_client
        self.plan_store = plan_store or FilamentChangePlanStore(settings.preview_ttl_minutes)
        self._write_enabled = write_enabled or (lambda: settings.write_enabled)
        self.executed_operations_total = 0

    def register_preview(self, request: SpoolFilamentChangePreviewRequest, preview: dict[str, Any]) -> dict[str, Any]:
        plan = self.plan_store.register(request, preview)
        result = copy.deepcopy(preview)
        result.update({"preview_id": plan.preview_id, "preview_expires_at": plan.expires_at.isoformat(), "write_enabled": self._write_enabled(), "can_execute": self._write_enabled()})
        return result

    async def execute(self, preview_id: str, confirmation: str) -> dict[str, Any]:
        if not self._write_enabled():
            raise SpoolFilamentChangeError("error.write_disabled")
        if confirmation != "WRITE_SPOOL_FILAMENT_TO_SPOOLMAN":
            raise SpoolFilamentChangeError("error.filament_change_confirmation_missing")
        plan = await self.plan_store.claim(preview_id)
        results: list[dict[str, Any]] = []
        try:
            catalog = await self.client.get_raw_catalog()
            preview = build_spool_filament_change_preview(plan.request, catalog)
            target_id: int | None = None
            for operation in preview["operations"]:
                if operation["method"] == "POST":
                    created = await self.client.create_filament(operation["payload"])
                    target_id = int(created.get("id") or 0)
                    if target_id <= 0:
                        raise SpoolFilamentChangeError("error.invalid_write_response")
                    results.append({"index": len(results)+1, "method": "POST", "path": operation["path"], "status": "created", "id": target_id, "verified": True})
                elif operation["method"] == "PATCH":
                    raw_target = operation["payload"]["filament_id"]
                    if isinstance(raw_target, int):
                        target_id = raw_target
                    if not target_id:
                        raise SpoolFilamentChangeError("error.unresolved_operation_reference")
                    updated = await self.client.update_spool_metadata(plan.request.spool_id, {"filament_id": target_id})
                    if int((updated.get("filament") or {}).get("id") or 0) != target_id:
                        raise SpoolFilamentChangeError("error.filament_change_readback_failed")
                    results.append({"index": len(results)+1, "method": "PATCH", "path": operation["path"], "status": "updated", "id": plan.request.spool_id, "verified": True})
                elif operation["method"] == "DELETE":
                    old_filament_id = int(operation["path"].rsplit("/", 1)[-1])
                    await self.client.delete_filament(old_filament_id)
                    results.append({"index": len(results)+1, "method": "DELETE", "path": operation["path"], "status": "deleted", "id": old_filament_id, "verified": True})
            if plan.request.delete_orphan_source_filament:
                after = await self.client.get_raw_catalog()
                old_filament_id = int(preview.get("spool", {}).get("current_filament_id") or 0)
                if any(isinstance(row, dict) and int(row.get("id") or 0) == old_filament_id for row in after.get("filaments", [])):
                    raise SpoolFilamentChangeError("error.filament_change_readback_failed")
            self.executed_operations_total += len(results)
            await self.plan_store.finish(plan, "completed", results)
            return {"status": "completed", "preview_id": preview_id, "executed_operations": len(results), "target_filament_id": target_id, "readback_verified": True, "results": results}
        except SpoolFilamentChangeError:
            await self.plan_store.finish(plan, "failed", results)
            raise
        except Exception as exc:
            await self.plan_store.finish(plan, "failed", results)
            raise SpoolFilamentChangeError("error.write_operation_failed", params={"operation": len(results)+1, "message": str(exc)}, results=results) from exc


spool_filament_change_service = SpoolFilamentChangeService()
