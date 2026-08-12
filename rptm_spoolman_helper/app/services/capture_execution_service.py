"""Controlled, single-use execution of validated Spoolman capture previews."""

from __future__ import annotations

import asyncio
import copy
import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from app.core.config import settings
from app.models.spoolman import CapturePreviewRequest
from app.services.capture_preview_service import build_capture_preview
from app.services.helper_settings_service import helper_settings_service
from app.services.spoolman_service import SpoolmanClient, spoolman_client
from app.services.virtual_location_assignment_service import virtual_location_assignment_service


class CaptureExecutionError(RuntimeError):
    """Stable execution failure with optional partial operation results."""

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
                result.get("status") == "created" for result in self.results
            ),
        }


@dataclass(slots=True)
class StoredCapturePlan:
    preview_id: str
    request: CapturePreviewRequest
    preview: dict[str, Any]
    expires_at: datetime
    state: str = "ready"
    results: list[dict[str, Any]] = field(default_factory=list)


class CapturePlanStore:
    """Short-lived in-memory previews that cannot be replayed."""

    def __init__(self, ttl_minutes: int = 30) -> None:
        self.ttl = timedelta(minutes=max(ttl_minutes, 1))
        self._plans: dict[str, StoredCapturePlan] = {}
        self._lock = asyncio.Lock()

    def register(
        self,
        request: CapturePreviewRequest,
        preview: dict[str, Any],
    ) -> StoredCapturePlan:
        now = datetime.now(UTC)
        self._cleanup(now)
        preview_id = secrets.token_urlsafe(24)
        plan = StoredCapturePlan(
            preview_id=preview_id,
            request=request.model_copy(deep=True),
            preview=copy.deepcopy(preview),
            expires_at=now + self.ttl,
        )
        self._plans[preview_id] = plan
        return plan

    def _cleanup(self, now: datetime) -> None:
        expired = [
            preview_id
            for preview_id, plan in self._plans.items()
            if plan.expires_at <= now and plan.state == "ready"
        ]
        for preview_id in expired:
            self._plans.pop(preview_id, None)

    async def claim(self, preview_id: str) -> StoredCapturePlan:
        async with self._lock:
            now = datetime.now(UTC)
            self._cleanup(now)
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= now:
                raise CaptureExecutionError("error.preview_expired")
            if plan.state != "ready":
                raise CaptureExecutionError("error.preview_already_used")
            plan.state = "executing"
            return plan

    async def finish(
        self,
        plan: StoredCapturePlan,
        *,
        state: str,
        results: list[dict[str, Any]],
    ) -> None:
        async with self._lock:
            plan.state = state
            plan.results = copy.deepcopy(results)


class CaptureExecutionService:
    """Execute only POST vendor/filament/spool operations, sequentially."""

    ALLOWED_PATHS = {
        "/api/v1/vendor": "vendor",
        "/api/v1/filament": "filament",
        "/api/v1/spool": "spool",
        "/api/v1/setting/extra_fields_filament": "setting_filament",
        "/api/v1/setting/extra_fields_spool": "setting_spool",
        "/api/v1/setting/locations": "setting_locations",
    }
    _REF_PATTERN = re.compile(r"^(\$[A-Za-z0-9_]+)\.id$")
    _FIELD_PATH_PATTERN = re.compile(
        r"^/api/v1/field/(filament|spool)/([a-z0-9_]+)$"
    )
    _VIRTUAL_ASSIGNMENT_PATH_PATTERN = re.compile(
        r"^/api/v1/spool/(\$spool_auto_[A-Za-z0-9_]+)\.id$"
    )

    @classmethod
    def _operation_entity(cls, path: str) -> str | None:
        entity = cls.ALLOWED_PATHS.get(path)
        if entity is not None:
            return entity
        match = cls._FIELD_PATH_PATTERN.fullmatch(path)
        if match:
            return f"field_{match.group(1)}:{match.group(2)}"
        if cls._VIRTUAL_ASSIGNMENT_PATH_PATTERN.fullmatch(path):
            return "virtual_assignment"
        return None

    def __init__(
        self,
        *,
        client: SpoolmanClient | None = None,
        plan_store: CapturePlanStore | None = None,
        write_enabled: Callable[[], bool] | None = None,
    ) -> None:
        self.client = client or spoolman_client
        self.plan_store = plan_store or CapturePlanStore(settings.preview_ttl_minutes)
        self._write_enabled = write_enabled or (lambda: settings.write_enabled)
        self.executed_operations_total = 0

    @classmethod
    def _controlled_capture_operations_allowed(cls, preview: dict[str, Any]) -> bool:
        """Allow reviewed creation plus assignment of newly created spools."""
        operations = preview.get("operations") or []
        if not operations:
            return False

        allowed_post_paths = {
            "/api/v1/vendor", "/api/v1/filament", "/api/v1/spool",
            "/api/v1/setting/extra_fields_filament",
            "/api/v1/setting/extra_fields_spool",
        }
        vendor_ref_available = False
        created_filament_refs: set[str] = set()
        used_filament_refs: set[str] = set()
        created_spool_refs: set[str] = set()
        assigned_spool_refs: set[str] = set()
        spool_count = 0

        for operation in operations:
            method = str(operation.get("method") or "").upper()
            path = str(operation.get("path") or "")
            payload = operation.get("payload")
            result_ref = str(operation.get("result_ref") or "")
            field_match = cls._FIELD_PATH_PATTERN.fullmatch(path)
            assignment_match = cls._VIRTUAL_ASSIGNMENT_PATH_PATTERN.fullmatch(path)

            if path == "/api/v1/setting/locations":
                if (
                    method != "POST"
                    or not isinstance(payload, list)
                    or not payload
                    or any(not isinstance(item, str) or not item.strip() for item in payload)
                    or vendor_ref_available
                    or created_filament_refs
                    or spool_count
                    or result_ref
                ):
                    return False
                continue

            if assignment_match:
                ref = assignment_match.group(1)
                if method != "PATCH" or ref not in created_spool_refs or ref in assigned_spool_refs:
                    return False
                if not isinstance(payload, dict) or set(payload) != {"extra", "location"}:
                    return False
                extra = payload.get("extra")
                if not isinstance(extra, dict) or set(extra) != {"active_tray"}:
                    return False
                try:
                    active_tray = json.loads(str(extra.get("active_tray") or ""))
                except (TypeError, ValueError, json.JSONDecodeError):
                    return False
                location = str(payload.get("location") or "").strip()
                if (
                    not isinstance(active_tray, str)
                    or not re.fullmatch(r"virtual_.+_tray_[1-9]\d*", active_tray)
                    or not location
                    or not active_tray.startswith(f"virtual_{location}_tray_")
                    or result_ref
                ):
                    return False
                assigned_spool_refs.add(ref)
                continue

            if field_match:
                if (
                    method != "POST"
                    or not isinstance(payload, dict)
                    or vendor_ref_available
                    or created_filament_refs
                    or spool_count
                    or result_ref
                ):
                    return False
                continue

            if method != "POST" or path not in allowed_post_paths or not isinstance(payload, dict):
                if (
                    method == "POST"
                    and path in {
                        "/api/v1/setting/extra_fields_filament",
                        "/api/v1/setting/extra_fields_spool",
                    }
                    and isinstance(payload, list)
                    and not vendor_ref_available
                    and not created_filament_refs
                    and not spool_count
                ):
                    continue
                return False

            if path == "/api/v1/vendor":
                if vendor_ref_available or created_filament_refs or spool_count:
                    return False
                if set(payload) != {"name"} or not str(payload.get("name") or "").strip():
                    return False
                if result_ref != "$vendor":
                    return False
                vendor_ref_available = True
                continue

            if path == "/api/v1/filament":
                vendor_id = payload.get("vendor_id")
                valid_vendor = (
                    isinstance(vendor_id, int)
                    and not isinstance(vendor_id, bool)
                    and vendor_id > 0
                ) or (vendor_id == "$vendor.id" and vendor_ref_available)
                if not valid_vendor or not str(payload.get("name") or "").strip():
                    return False
                if not result_ref.startswith("$filament_") or result_ref in created_filament_refs:
                    return False
                created_filament_refs.add(result_ref)
                continue

            filament_id = payload.get("filament_id")
            if isinstance(filament_id, int) and not isinstance(filament_id, bool) and filament_id > 0:
                pass
            elif isinstance(filament_id, str) and filament_id.endswith(".id"):
                filament_ref = filament_id[:-3]
                if filament_ref not in created_filament_refs:
                    return False
                used_filament_refs.add(filament_ref)
            else:
                return False
            spool_count += 1
            if result_ref:
                if not result_ref.startswith("$spool_auto_") or result_ref in created_spool_refs:
                    return False
                created_spool_refs.add(result_ref)

        return spool_count > 0 and created_filament_refs <= used_filament_refs

    def register_preview(
        self,
        request: CapturePreviewRequest,
        preview: dict[str, Any],
    ) -> dict[str, Any]:
        plan = self.plan_store.register(request, preview)
        result = copy.deepcopy(preview)
        check = result.get("extra_field_check", {})
        fields_ready = bool(check.get("ready", False)) or bool(
            result.get("auto_manage_extra_fields") and check.get("ready_after_repair", False)
        )
        first_write_allowed = self._controlled_capture_operations_allowed(result)
        result.update(
            {
                "preview_id": plan.preview_id,
                "preview_expires_at": plan.expires_at.isoformat(),
                "write_enabled": self._write_enabled(),
                "first_write_allowed": first_write_allowed,
                "can_execute": self._write_enabled() and fields_ready and first_write_allowed,
            }
        )
        return result

    @classmethod
    def _resolve_refs(cls, value: Any, refs: dict[str, dict[str, Any]]) -> Any:
        if isinstance(value, dict):
            return {key: cls._resolve_refs(item, refs) for key, item in value.items()}
        if isinstance(value, list):
            return [cls._resolve_refs(item, refs) for item in value]
        if isinstance(value, str):
            match = cls._REF_PATTERN.fullmatch(value)
            if match:
                ref = refs.get(match.group(1))
                if not ref or ref.get("id") is None:
                    raise CaptureExecutionError(
                        "error.unresolved_operation_reference",
                        params={"reference": value},
                    )
                return int(ref["id"])
        return value

    @classmethod
    def _resolve_operation_path(
        cls, path: str, refs: dict[str, dict[str, Any]]
    ) -> str:
        match = cls._VIRTUAL_ASSIGNMENT_PATH_PATTERN.fullmatch(path)
        if not match:
            return path
        ref = refs.get(match.group(1))
        if not ref or ref.get("id") is None:
            raise CaptureExecutionError(
                "error.unresolved_operation_reference",
                params={"reference": f"{match.group(1)}.id"},
            )
        return f"/api/v1/spool/{int(ref['id'])}"

    @staticmethod
    def _clean_text(value: Any) -> str:
        return str(value or "").strip()

    @staticmethod
    def _clean_color(value: Any) -> str:
        return re.sub(r"[^0-9A-Fa-f]", "", str(value or ""))[:8].upper()

    @classmethod
    def _find_vendor(
        cls,
        catalog: dict[str, list[Any]],
        name: str,
    ) -> dict[str, Any] | None:
        wanted = cls._clean_text(name).casefold()
        return next(
            (
                item
                for item in catalog.get("vendors", [])
                if isinstance(item, dict)
                and cls._clean_text(item.get("name")).casefold() == wanted
            ),
            None,
        )

    @classmethod
    def _find_filament(
        cls,
        catalog: dict[str, list[Any]],
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        wanted_vendor = payload.get("vendor_id")
        wanted_name = cls._clean_text(payload.get("name")).casefold()
        wanted_color = cls._clean_color(payload.get("color_hex"))
        wanted_multi = [
            cls._clean_color(value)
            for value in str(payload.get("multi_color_hexes") or "").split(",")
            if str(value).strip()
        ]
        wanted_direction = cls._clean_text(payload.get("multi_color_direction"))
        for item in catalog.get("filaments", []):
            if not isinstance(item, dict):
                continue
            vendor = item.get("vendor") or {}
            if vendor.get("id") != wanted_vendor:
                continue
            if cls._clean_text(item.get("name")).casefold() != wanted_name:
                continue
            current_multi = [
                cls._clean_color(value)
                for value in str(item.get("multi_color_hexes") or "").split(",")
                if str(value).strip()
            ]
            if wanted_multi:
                if current_multi != wanted_multi:
                    continue
                if cls._clean_text(item.get("multi_color_direction")) != wanted_direction:
                    continue
            elif current_multi or cls._clean_color(item.get("color_hex")) != wanted_color:
                continue
            return item
        return None

    @staticmethod
    def _append_created_to_catalog(
        catalog: dict[str, list[Any]],
        entity: str,
        created: dict[str, Any],
    ) -> None:
        if entity == "vendor":
            catalog.setdefault("vendors", []).append(created)
        elif entity == "filament":
            catalog.setdefault("filaments", []).append(created)

    async def _post(self, entity: str, payload: Any) -> dict[str, Any]:
        if entity == "vendor":
            return await self.client.create_vendor(payload)
        if entity == "filament":
            return await self.client.create_filament(payload)
        if entity == "spool":
            return await self.client.create_spool(payload)
        if entity == "setting_filament":
            return await self.client.ensure_extra_field_definitions("filament", payload) or {"status": "unchanged"}
        if entity == "setting_spool":
            return await self.client.ensure_extra_field_definitions("spool", payload) or {"status": "unchanged"}
        if entity == "setting_locations":
            return await self.client.ensure_locations(payload) or {"status": "unchanged"}
        if entity.startswith("field_") and ":" in entity:
            field_entity, field_key = entity.removeprefix("field_").split(":", 1)
            return await self.client.upsert_extra_field_definition(
                field_entity,
                field_key,
                payload,
            )
        raise CaptureExecutionError("error.operation_not_allowed")

    async def execute(
        self,
        preview_id: str,
        confirmation: str,
    ) -> dict[str, Any]:
        if not self._write_enabled():
            raise CaptureExecutionError("error.write_disabled")
        if confirmation != "WRITE_TO_SPOOLMAN":
            raise CaptureExecutionError("error.write_confirmation_missing")

        plan = await self.plan_store.claim(preview_id)
        results: list[dict[str, Any]] = []
        refs: dict[str, dict[str, Any]] = {}

        try:
            preferences = helper_settings_service.load()
            auto_manage_extra_fields = bool(
                plan.preview.get("auto_manage_extra_fields", preferences.auto_manage_extra_fields)
            )
            catalog = await self.client.get_raw_catalog()
            fresh_preview = build_capture_preview(
                plan.request,
                catalog,
                auto_manage_extra_fields=auto_manage_extra_fields,
                create_missing_locations=preferences.location_create_missing,
            )
            fresh_preview = await virtual_location_assignment_service.apply(
                fresh_preview, catalog, preferences, force=True
            )
            extra_field_check = fresh_preview.get("extra_field_check", {})
            fields_ready = bool(extra_field_check.get("ready", False)) or bool(
                auto_manage_extra_fields and extra_field_check.get("ready_after_repair", False)
            )
            if not fields_ready:
                missing = extra_field_check.get("missing", {})
                invalid = extra_field_check.get("invalid", {})
                parts = [
                    f"{entity}: {', '.join(keys)}"
                    for entity, keys in missing.items()
                ]
                parts.extend(
                    f"{entity}: {', '.join(values)}"
                    for entity, values in invalid.items()
                )
                raise CaptureExecutionError(
                    "error.missing_extra_fields",
                    params={"fields": "; ".join(parts)},
                    results=results,
                )
            operations = fresh_preview.get("operations", [])
            if not self._controlled_capture_operations_allowed(fresh_preview):
                blocked = next(
                    (
                        operation
                        for operation in operations
                        if str(operation.get("method") or "").upper() != "POST"
                        or self._operation_entity(str(operation.get("path") or "")) is None
                    ),
                    {},
                )
                raise CaptureExecutionError(
                    "error.operation_not_allowed",
                    params={
                        "method": str(blocked.get("method") or ""),
                        "path": str(blocked.get("path") or ""),
                    },
                    results=results,
                )

            for index, operation in enumerate(operations, start=1):
                method = str(operation.get("method") or "").upper()
                template_path = str(operation.get("path") or "")
                entity = self._operation_entity(template_path)
                if entity is None or method not in {"POST", "PATCH"}:
                    raise CaptureExecutionError(
                        "error.operation_not_allowed",
                        params={"method": method, "path": template_path},
                        results=results,
                    )

                path = self._resolve_operation_path(template_path, refs)
                raw_payload = copy.deepcopy(operation.get("payload"))
                if raw_payload is None:
                    raw_payload = {}
                payload = self._resolve_refs(raw_payload, refs)
                result_ref = str(operation.get("result_ref") or "")

                if entity == "virtual_assignment":
                    if method != "PATCH":
                        raise CaptureExecutionError(
                            "error.operation_not_allowed",
                            params={"method": method, "path": path},
                            results=results,
                        )
                    spool_id = int(path.rsplit("/", 1)[-1])
                    updated = await self.client.update_spool_metadata(spool_id, payload)
                    actual_tray = self.client._extra_text(
                        updated.get("extra") or {}, "active_tray"
                    )
                    expected_tray = json.loads(payload["extra"]["active_tray"])
                    actual_location = self._clean_text(updated.get("location"))
                    expected_location = self._clean_text(payload.get("location"))
                    if actual_tray != expected_tray or actual_location != expected_location:
                        raise CaptureExecutionError(
                            "error.assignment_readback_failed",
                            params={
                                "spool_id": spool_id,
                                "expected": f"{expected_tray} / {expected_location}",
                                "actual": f"{actual_tray} / {actual_location}",
                            },
                            results=results,
                        )
                    results.append({
                        "index": index,
                        "method": method,
                        "path": path,
                        "entity": entity,
                        "status": "updated",
                        "id": spool_id,
                        "active_tray": actual_tray,
                        "location": actual_location,
                        "duplicate_check": "mapped_virtual_location",
                    })
                    continue

                if method != "POST":
                    raise CaptureExecutionError(
                        "error.operation_not_allowed",
                        params={"method": method, "path": path},
                        results=results,
                    )

                if entity.startswith("setting_") or entity.startswith("field_"):
                    updated = await self._post(entity, payload)
                    results.append(
                        {
                            "index": index,
                            "method": method,
                            "path": path,
                            "entity": entity,
                            "status": "updated" if updated.get("status") != "unchanged" else "reused",
                            "duplicate_check": "append_only_setting_merge",
                        }
                    )
                    continue

                existing: dict[str, Any] | None = None
                if entity == "vendor":
                    existing = self._find_vendor(catalog, payload.get("name", ""))
                elif entity == "filament":
                    existing = self._find_filament(catalog, payload)
                elif entity == "spool":
                    filament_id = payload.get("filament_id")
                    if not isinstance(filament_id, int):
                        raise CaptureExecutionError(
                            "error.filament_missing",
                            results=results,
                        )

                if existing is not None:
                    if result_ref:
                        refs[result_ref] = existing
                    results.append(
                        {
                            "index": index,
                            "method": method,
                            "path": path,
                            "entity": entity,
                            "status": "reused",
                            "id": existing.get("id"),
                            "duplicate_check": "exact_match",
                        }
                    )
                    continue

                created = await self._post(entity, payload)
                if not isinstance(created, dict) or created.get("id") is None:
                    raise CaptureExecutionError(
                        "error.invalid_write_response",
                        params={"path": path},
                        results=results,
                    )
                if result_ref:
                    refs[result_ref] = created
                self._append_created_to_catalog(catalog, entity, created)
                results.append(
                    {
                        "index": index,
                        "method": method,
                        "path": path,
                        "entity": entity,
                        "status": "created",
                        "id": created.get("id"),
                        "duplicate_check": (
                            "exact_match" if entity in {"vendor", "filament"}
                            else "single_use_preview"
                        ),
                    }
                )

            executed = sum(result["status"] in {"created", "updated"} for result in results)
            reused = sum(result["status"] == "reused" for result in results)
            self.executed_operations_total += executed
            await self.plan_store.finish(plan, state="completed", results=results)
            return {
                "status": "completed",
                "preview_id": preview_id,
                "preview_only": False,
                "write_enabled": True,
                "planned_operations": len(operations),
                "executed_operations": executed,
                "reused_operations": reused,
                "results": results,
            }
        except CaptureExecutionError as exc:
            combined_results = exc.results or results
            await self.plan_store.finish(plan, state="failed", results=combined_results)
            if exc.results:
                raise
            raise CaptureExecutionError(
                exc.key,
                params=exc.params,
                results=combined_results,
            ) from exc
        except Exception as exc:
            await self.plan_store.finish(plan, state="failed", results=results)
            raise CaptureExecutionError(
                "error.write_operation_failed",
                params={"operation": len(results) + 1, "message": str(exc)},
                results=results,
            ) from exc


capture_execution_service = CaptureExecutionService()
