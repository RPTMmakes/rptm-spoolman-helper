"""Preview and controlled execution of metadata repairs for existing spools."""

from __future__ import annotations

import asyncio
import copy
import json
import math
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.core.config import settings
from app.models.spoolman import SpoolMaintenancePreviewRequest
from app.services.capture_preview_service import (
    CARRIER_PRESETS,
    EXTRA_FIELD_ALIASES,
    EXTRA_FIELD_BLUEPRINTS,
    SPOOL_FORMS,
    SPOOL_WEIGHT_SOURCES,
    resolve_extra_field_key,
)
from app.services.spoolman_service import SpoolmanClient, spoolman_client


class SpoolMaintenanceError(RuntimeError):
    """Stable maintenance error with optional parameters and partial results."""

    def __init__(
        self,
        key: str,
        *,
        params: dict[str, Any] | None = None,
        results: list[dict[str, Any]] | None = None,
    ) -> None:
        self.key = key
        self.params = params or {}
        self.results = results or []
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "params": self.params,
            "results": self.results,
            "executed_operations": sum(
                item.get("status") in {"updated", "created"}
                for item in self.results
            ),
        }


@dataclass(slots=True)
class StoredMaintenancePlan:
    preview_id: str
    request: SpoolMaintenancePreviewRequest
    preview: dict[str, Any]
    expires_at: datetime
    state: str = "ready"
    results: list[dict[str, Any]] = field(default_factory=list)


class MaintenancePlanStore:
    """Short-lived single-use metadata repair previews."""

    def __init__(self, ttl_minutes: int = 30) -> None:
        self.ttl = timedelta(minutes=max(ttl_minutes, 1))
        self._plans: dict[str, StoredMaintenancePlan] = {}
        self._lock = asyncio.Lock()

    def register(
        self,
        request: SpoolMaintenancePreviewRequest,
        preview: dict[str, Any],
    ) -> StoredMaintenancePlan:
        now = datetime.now(UTC)
        self._cleanup(now)
        plan = StoredMaintenancePlan(
            preview_id=secrets.token_urlsafe(24),
            request=request.model_copy(deep=True),
            preview=copy.deepcopy(preview),
            expires_at=now + self.ttl,
        )
        self._plans[plan.preview_id] = plan
        return plan

    def _cleanup(self, now: datetime) -> None:
        for preview_id in [
            key
            for key, plan in self._plans.items()
            if plan.expires_at <= now and plan.state == "ready"
        ]:
            self._plans.pop(preview_id, None)

    async def claim(self, preview_id: str) -> StoredMaintenancePlan:
        async with self._lock:
            now = datetime.now(UTC)
            self._cleanup(now)
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= now:
                raise SpoolMaintenanceError("error.preview_expired")
            if plan.state != "ready":
                raise SpoolMaintenanceError("error.preview_already_used")
            plan.state = "executing"
            return plan

    async def finish(
        self,
        plan: StoredMaintenancePlan,
        *,
        state: str,
        results: list[dict[str, Any]],
    ) -> None:
        async with self._lock:
            plan.state = state
            plan.results = copy.deepcopy(results)


def _raw_spool(catalog: dict[str, Any], spool_id: int) -> dict[str, Any]:
    spool = next(
        (
            item
            for item in catalog.get("spools", [])
            if isinstance(item, dict) and int(item.get("id") or 0) == spool_id
        ),
        None,
    )
    if spool is None:
        raise SpoolMaintenanceError(
            "error.spool_not_found",
            params={"spool_id": spool_id},
        )
    return spool


def _field_definition_operations(
    catalog: dict[str, Any],
    request: SpoolMaintenancePreviewRequest,
) -> list[dict[str, Any]]:
    """Plan append-safe field upserts through Spoolman's dedicated field API."""
    current = [
        copy.deepcopy(item)
        for item in (catalog.get("extra_fields") or {}).get("spool", [])
        if isinstance(item, dict)
    ]
    lookup = {str(item.get("key") or ""): item for item in current}
    requested_form = request.spool_form or (
        "Ungeöffnetes Refill" if request.is_refill else "Originalspule"
    )
    carrier_required = requested_form in {
        "Originalspule", "Refill auf Träger", "Umgespulte Rolle"
    }
    required = ["is_refill", "spool_form"] + (["carrier_type"] if carrier_required else [])
    if str(request.core_system or "").strip():
        required.append("core_system")
    if request.spool_weight_source:
        required.append("spool_weight_source")

    operations: list[dict[str, Any]] = []
    for canonical_key in required:
        key = resolve_extra_field_key(catalog, "spool", canonical_key)
        blueprint = copy.deepcopy(EXTRA_FIELD_BLUEPRINTS["spool"][canonical_key])
        blueprint["key"] = key
        existing = lookup.get(key)
        if existing is not None and str(existing.get("field_type") or "") != str(blueprint.get("field_type") or ""):
            raise SpoolMaintenanceError(
                "error.incompatible_extra_field",
                params={"field": key},
            )

        desired = copy.deepcopy(existing or blueprint)
        changed = existing is None
        if str(blueprint.get("field_type") or "") == "choice":
            choices = [str(value) for value in (desired.get("choices") or [])]
            required_choices = [str(value) for value in (blueprint.get("choices") or [])]
            if canonical_key == "carrier_type" and request.carrier_type:
                required_choices.append(str(request.carrier_type))
            merged = choices + [value for value in required_choices if value not in choices]
            if merged != choices:
                desired["choices"] = merged
                changed = True
            desired["multi_choice"] = False

        if not changed:
            continue
        payload = {
            k: v for k, v in desired.items()
            if k not in {"key", "entity_type"}
        }
        operations.append({
            "method": "POST",
            "path": f"/api/v1/field/spool/{key}",
            "payload": payload,
            "field_entity": "spool",
            "field_key": key,
            "executed": False,
        })
    return operations


def _native_location(spool: dict[str, Any]) -> str:
    value = spool.get("location")
    if isinstance(value, dict):
        value = value.get("name")
    return str(value or "UNSORTIERT").strip() or "UNSORTIERT"


def _helper_extra_keys() -> set[str]:
    keys: set[str] = set()
    for aliases in EXTRA_FIELD_ALIASES.get("spool", {}).values():
        keys.update(aliases)
    return keys


def _validate_location(
    catalog: dict[str, Any],
    current_location: str,
    requested_location: str,
) -> str:
    location = str(requested_location or "").strip()
    if not location:
        raise SpoolMaintenanceError("error.location_required")
    allowed = {
        str(value).strip()
        for value in catalog.get("locations", [])
        if str(value).strip()
    }
    allowed.add(current_location)
    if location not in allowed:
        raise SpoolMaintenanceError(
            "error.location_not_registered",
            params={"location": location},
        )
    return location




def _remaining_weight_target(
    request: SpoolMaintenancePreviewRequest,
    spool: dict[str, Any],
    normalized: dict[str, Any],
) -> float | None:
    """Resolve one explicit stock correction without changing the nominal fill."""
    mode = str(request.remaining_weight_mode or "keep")
    if mode == "keep":
        return None
    value = request.remaining_weight_value
    if value is None:
        raise SpoolMaintenanceError("error.remaining_weight_value_required")

    current = float(normalized.get("remaining_weight") or 0)
    initial = float(normalized.get("initial_weight") or spool.get("initial_weight") or 0)
    numeric = float(value)
    if mode == "set":
        target = numeric
    elif mode == "gross":
        tare = float(request.spool_weight if request.spool_weight is not None else normalized.get("spool_weight") or 0)
        if tare <= 0:
            raise SpoolMaintenanceError("error.gross_weight_requires_tare")
        if numeric < tare:
            raise SpoolMaintenanceError(
                "error.gross_weight_below_tare",
                params={"gross": numeric, "tare": tare},
            )
        target = numeric - tare
    elif mode == "subtract":
        target = max(0.0, current - numeric)
    else:
        raise SpoolMaintenanceError(
            "error.invalid_remaining_weight_mode",
            params={"mode": mode},
        )

    if initial > 0 and target > initial + 0.001:
        raise SpoolMaintenanceError(
            "error.remaining_weight_exceeds_initial",
            params={"remaining": target, "initial": initial},
        )
    return round(max(0.0, target), 3)

def build_spool_maintenance_preview(
    request: SpoolMaintenancePreviewRequest,
    catalog: dict[str, Any],
) -> dict[str, Any]:
    """Build a diff-only, append-safe spool edit preview without writing."""
    spool = _raw_spool(catalog, request.spool_id)
    normalized = SpoolmanClient.normalize_spool(spool)
    missing_before = list(normalized.get("data_quality", {}).get("missing_fields", []))
    current_location = _native_location(spool)
    requested_location = _validate_location(
        catalog, current_location, request.location or current_location
    )

    payload: dict[str, Any] = {}
    if requested_location != current_location:
        payload["location"] = requested_location

    original_extra = copy.deepcopy(spool.get("extra") or {})
    desired_extra = copy.deepcopy(original_extra)
    is_refill_key = resolve_extra_field_key(catalog, "spool", "is_refill")
    carrier_type_key = resolve_extra_field_key(catalog, "spool", "carrier_type")
    spool_form_key = resolve_extra_field_key(catalog, "spool", "spool_form")
    spool_weight_source_key = resolve_extra_field_key(catalog, "spool", "spool_weight_source")
    core_system_key = resolve_extra_field_key(catalog, "spool", "core_system")
    current_is_refill = bool(normalized.get("is_refill"))
    requested_form = str(request.spool_form or "").strip() or (
        "Ungeöffnetes Refill" if request.is_refill else "Originalspule"
    )
    valid_form_labels = {str(value["label"]) for value in SPOOL_FORMS.values()}
    if requested_form not in valid_form_labels:
        raise SpoolMaintenanceError(
            "error.invalid_spool_form",
            params={"spool_form": requested_form},
        )
    requested_is_refill = requested_form != "Originalspule"
    carrier_required = requested_form in {
        "Originalspule", "Refill auf Träger", "Umgespulte Rolle"
    }

    # Missing/false remains a normal spool. Only write the boolean when the
    # requested kind actually changes, so a harmless location edit does not
    # create unrelated metadata.
    if requested_is_refill != current_is_refill:
        desired_extra[is_refill_key] = json.dumps(requested_is_refill)
    if requested_form != str(normalized.get("spool_form") or ""):
        desired_extra[spool_form_key] = json.dumps(requested_form, ensure_ascii=False)

    carrier_aliases = EXTRA_FIELD_ALIASES.get("spool", {}).get(
        "carrier_type", (carrier_type_key,)
    )
    if not carrier_required:
        for key in carrier_aliases:
            desired_extra.pop(key, None)
        requested_weight = float(request.spool_weight or 0)
        current_weight_number = float(normalized.get("spool_weight") or 0)
        if requested_weight != current_weight_number:
            payload["spool_weight"] = requested_weight or None
    else:
        carrier = str(request.carrier_type or "").strip()
        if not carrier:
            raise SpoolMaintenanceError(
                "error.invalid_carrier",
                params={"carrier": carrier},
            )
        weight = float(request.spool_weight or 0)
        if weight <= 0:
            raise SpoolMaintenanceError("error.spool_weight_required")
        current_carrier = str(normalized.get("carrier_type") or "").strip()
        if current_carrier == "Nicht hinterlegt":
            current_carrier = ""
        if carrier != current_carrier:
            desired_extra[carrier_type_key] = json.dumps(carrier, ensure_ascii=False)
            for key in carrier_aliases:
                if key != carrier_type_key:
                    desired_extra.pop(key, None)
        current_weight_number = float(normalized.get("spool_weight") or 0)
        if current_weight_number != weight:
            payload["spool_weight"] = weight

    requested_source_key = str(request.spool_weight_source or "").strip()
    requested_source = SPOOL_WEIGHT_SOURCES.get(requested_source_key, "")
    current_source = str(normalized.get("spool_weight_source") or "").strip()
    source_aliases = EXTRA_FIELD_ALIASES.get("spool", {}).get(
        "spool_weight_source", (spool_weight_source_key,)
    )
    if requested_source and requested_source != current_source:
        for key in source_aliases:
            desired_extra.pop(key, None)
        desired_extra[spool_weight_source_key] = json.dumps(requested_source, ensure_ascii=False)

    target_remaining_weight = _remaining_weight_target(request, spool, normalized)
    current_remaining_weight = float(normalized.get("remaining_weight") or 0)
    if target_remaining_weight is not None and not math.isclose(
        target_remaining_weight, current_remaining_weight, abs_tol=0.001
    ):
        payload["remaining_weight"] = target_remaining_weight

    requested_core_system = str(request.core_system or "").strip()
    current_core_system = str(normalized.get("core_system") or "").strip()
    core_aliases = EXTRA_FIELD_ALIASES.get("spool", {}).get("core_system", (core_system_key,))
    if requested_core_system != current_core_system:
        for key in core_aliases:
            desired_extra.pop(key, None)
        if requested_core_system:
            desired_extra[core_system_key] = json.dumps(requested_core_system, ensure_ascii=False)

    current_lot = str(spool.get("lot_nr") or "")
    requested_lot = str(request.lot_nr or "")
    if requested_lot != current_lot:
        payload["lot_nr"] = requested_lot or None
    current_comment = str(spool.get("comment") or "")
    requested_comment = str(request.comment or "")
    if requested_comment != current_comment:
        payload["comment"] = requested_comment or None

    if desired_extra != original_extra:
        # Spoolman replaces the whole extra object on PATCH. Therefore the
        # complete original object is copied first and only Helper-owned keys
        # are changed or removed.
        payload["extra"] = desired_extra

    operations: list[dict[str, Any]] = []
    field_operations: list[dict[str, Any]] = []
    if "extra" in payload:
        field_operations = _field_definition_operations(catalog, request)
        operations.extend(field_operations)
    if payload:
        operations.append(
            {
                "method": "PATCH",
                "path": f"/api/v1/spool/{request.spool_id}",
                "payload": payload,
                "executed": False,
            }
        )

    helper_keys = _helper_extra_keys()
    preserved_extra_keys = sorted(
        key for key in original_extra if key not in helper_keys
    )
    return {
        "preview_only": True,
        "executed_operations": 0,
        "no_changes": not operations,
        "spool": {
            "id": normalized.get("id"),
            "filament_name": normalized.get("filament_name"),
            "missing_before": missing_before,
            "location_before": current_location,
            "location": requested_location,
            "is_refill": requested_is_refill,
            "spool_form": requested_form,
            "carrier_type": request.carrier_type if carrier_required else None,
            "spool_weight": request.spool_weight,
            "spool_weight_source": requested_source,
            "remaining_weight_before": current_remaining_weight,
            "remaining_weight": target_remaining_weight,
            "remaining_weight_mode": request.remaining_weight_mode,
            "remaining_weight_value": request.remaining_weight_value,
            "lot_nr": requested_lot,
            "comment": requested_comment,
            "core_system": requested_core_system,
            "preserved_extra_keys": preserved_extra_keys,
        },
        "operations": operations,
        "totals": {
            "planned_operations": len(operations),
            "settings_operations": len(field_operations),
            "spool_updates": int(bool(payload)),
        },
    }


class SpoolMaintenanceService:
    """Register and execute one reviewed, diff-only spool PATCH."""

    def __init__(
        self,
        *,
        client: SpoolmanClient | None = None,
        plan_store: MaintenancePlanStore | None = None,
        write_enabled: Callable[[], bool] | None = None,
    ) -> None:
        self.client = client or spoolman_client
        self.plan_store = plan_store or MaintenancePlanStore(settings.preview_ttl_minutes)
        self._write_enabled = write_enabled or (lambda: settings.write_enabled)
        self.executed_operations_total = 0

    @staticmethod
    def _is_allowed_preview(preview: dict[str, Any]) -> bool:
        operations = preview.get("operations") or []
        if not 1 <= len(operations) <= 8:
            return False
        operation = operations[-1]
        method = str(operation.get("method") or "").upper()
        path = str(operation.get("path") or "")
        payload = operation.get("payload")
        if not (
            method == "PATCH"
            and path.startswith("/api/v1/spool/")
            and isinstance(payload, dict)
            and bool(payload)
        ):
            return False
        for field_op in operations[:-1]:
            if not (
                str(field_op.get("method") or "").upper() == "POST"
                and str(field_op.get("path") or "").startswith("/api/v1/field/spool/")
                and isinstance(field_op.get("payload"), dict)
            ):
                return False
        return True


    def register_preview(
        self,
        request: SpoolMaintenancePreviewRequest,
        preview: dict[str, Any],
    ) -> dict[str, Any]:
        plan = self.plan_store.register(request, preview)
        allowed = self._is_allowed_preview(preview)
        result = copy.deepcopy(preview)
        result.update(
            {
                "preview_id": plan.preview_id,
                "preview_expires_at": plan.expires_at.isoformat(),
                "write_enabled": self._write_enabled(),
                "first_write_allowed": allowed,
                "can_execute": self._write_enabled() and allowed,
            }
        )
        return result

    @staticmethod
    def _verify_update(
        request: SpoolMaintenancePreviewRequest,
        before: dict[str, Any],
        updated: dict[str, Any],
    ) -> list[str]:
        normalized = SpoolmanClient.normalize_spool(updated)
        if _native_location(updated) != str(request.location or _native_location(before)).strip():
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        requested_form = str(request.spool_form or "").strip() or (
            "Ungeöffnetes Refill" if request.is_refill else "Originalspule"
        )
        requested_is_refill = requested_form != "Originalspule"
        carrier_required = requested_form in {
            "Originalspule", "Refill auf Träger", "Umgespulte Rolle"
        }
        if bool(normalized.get("is_refill")) != requested_is_refill:
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        if str(normalized.get("spool_form") or "") != requested_form:
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        if carrier_required:
            if str(normalized.get("carrier_type") or "") != str(request.carrier_type or ""):
                raise SpoolMaintenanceError("error.maintenance_readback_failed")
        if float(normalized.get("spool_weight") or 0) != float(request.spool_weight or 0):
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        expected_remaining = _remaining_weight_target(
            request, before, SpoolmanClient.normalize_spool(before)
        )
        if expected_remaining is not None and not math.isclose(
            float(normalized.get("remaining_weight") or 0),
            expected_remaining,
            abs_tol=0.001,
        ):
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        requested_source = SPOOL_WEIGHT_SOURCES.get(str(request.spool_weight_source or ""), "")
        if requested_source and str(normalized.get("spool_weight_source") or "") != requested_source:
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        if str(updated.get("lot_nr") or "") != str(request.lot_nr or ""):
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        if str(updated.get("comment") or "") != str(request.comment or ""):
            raise SpoolMaintenanceError("error.maintenance_readback_failed")
        if str(normalized.get("core_system") or "") != str(request.core_system or ""):
            raise SpoolMaintenanceError("error.maintenance_readback_failed")

        before_extra = before.get("extra") or {}
        after_extra = updated.get("extra") or {}
        helper_keys = _helper_extra_keys()
        preserved = sorted(key for key in before_extra if key not in helper_keys)
        for key in preserved:
            if key not in after_extra or after_extra.get(key) != before_extra.get(key):
                raise SpoolMaintenanceError(
                    "error.maintenance_preservation_failed",
                    params={"field": key},
                )
        return preserved

    async def execute(self, preview_id: str, confirmation: str) -> dict[str, Any]:
        if not self._write_enabled():
            raise SpoolMaintenanceError("error.write_disabled")
        if confirmation != "WRITE_SPOOL_METADATA_TO_SPOOLMAN":
            raise SpoolMaintenanceError("error.maintenance_confirmation_missing")

        plan = await self.plan_store.claim(preview_id)
        results: list[dict[str, Any]] = []
        try:
            catalog = await self.client.get_raw_catalog()
            before = _raw_spool(catalog, plan.request.spool_id)
            preview = build_spool_maintenance_preview(plan.request, catalog)
            if not self._is_allowed_preview(preview):
                key = (
                    "error.no_spool_changes"
                    if preview.get("no_changes")
                    else "error.operation_not_allowed"
                )
                raise SpoolMaintenanceError(key, results=results)

            operations = preview["operations"]
            for field_op in operations[:-1]:
                entity = str(field_op.get("field_entity") or "spool")
                key = str(field_op.get("field_key") or field_op["path"].rsplit("/", 1)[-1])
                if hasattr(self.client, "upsert_extra_field_definition"):
                    changed = await self.client.upsert_extra_field_definition(
                        entity, key, field_op.get("payload") or {}
                    )
                else:
                    definition = {
                        **(field_op.get("payload") or {}),
                        "key": key,
                        "entity_type": entity,
                    }
                    fallback = await self.client.ensure_extra_field_definitions(entity, [definition])
                    changed = {"status": "updated" if fallback else "unchanged"}
                results.append({
                    "index": len(results) + 1,
                    "method": "POST",
                    "path": field_op["path"],
                    "status": str(changed.get("status") or "updated"),
                    "verified": True,
                })
            operation = operations[-1]
            updated = await self.client.update_spool_metadata(
                plan.request.spool_id,
                operation.get("payload") or {},
            )
            if not isinstance(updated, dict):
                raise SpoolMaintenanceError("error.invalid_write_response")
            preserved = self._verify_update(plan.request, before, updated)
            for result in results:
                result["preserved_extra_keys"] = preserved
            results.append(
                {
                    "index": len(results) + 1,
                    "method": "PATCH",
                    "path": operation["path"],
                    "status": "updated",
                    "id": updated.get("id", plan.request.spool_id),
                    "verified": True,
                    "preserved_extra_keys": preserved,
                }
            )

            executed_count = sum(item["status"] == "updated" for item in results)
            self.executed_operations_total += executed_count
            await self.plan_store.finish(plan, state="completed", results=results)
            return {
                "status": "completed",
                "preview_id": preview_id,
                "preview_only": False,
                "write_enabled": True,
                "planned_operations": len(operations),
                "executed_operations": executed_count,
                "reused_operations": sum(item["status"] == "reused" for item in results),
                "readback_verified": True,
                "results": results,
            }
        except SpoolMaintenanceError as exc:
            combined = exc.results or results
            await self.plan_store.finish(plan, state="failed", results=combined)
            if exc.results:
                raise
            raise SpoolMaintenanceError(
                exc.key,
                params=exc.params,
                results=combined,
            ) from exc
        except Exception as exc:
            await self.plan_store.finish(plan, state="failed", results=results)
            raise SpoolMaintenanceError(
                "error.write_operation_failed",
                params={"operation": len(results) + 1, "message": str(exc)},
                results=results,
            ) from exc


spool_maintenance_service = SpoolMaintenanceService()
