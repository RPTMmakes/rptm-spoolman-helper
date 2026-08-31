"""Prepare and execute SpoolmanSync-compatible slot assignments."""

from __future__ import annotations

import asyncio
import copy
import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import settings
from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.assignment_service import Assignment, parse_assignment
from app.services.helper_settings_service import HelperPreferences, helper_settings_service
from app.services.spoolman_service import SpoolmanClient, spoolman_client


_LOCATION_MAX_LENGTH = 64
class SpoolAssignmentError(RuntimeError):
    """Stable assignment error suitable for translated API responses."""

    def __init__(self, key: str, **params: Any) -> None:
        self.key = key
        self.params = params
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}


@dataclass(slots=True)
class StoredAssignmentPlan:
    preview_id: str
    operations: list[dict[str, Any]]
    target: dict[str, Any]
    expires_at: datetime
    state: str = "ready"
    results: list[dict[str, Any]] = field(default_factory=list)


class SpoolAssignmentService:
    """Keep ``extra.active_tray`` and native ``location`` consistent.

    The write behaviour mirrors SpoolmanSync's own assignment semantics:
    assigning writes the tray key and its human-readable location together;
    unassigning only replaces the location when it still matches the tray label
    that SpoolmanSync would have written. A manually changed location is kept.
    """

    def __init__(
        self,
        *,
        client: SpoolmanClient | None = None,
        ttl_minutes: int | None = None,
    ) -> None:
        self.client = client or spoolman_client
        self.ttl = timedelta(minutes=max(ttl_minutes or settings.plan_ttl_minutes, 1))
        self._plans: dict[str, StoredAssignmentPlan] = {}
        self._lock = asyncio.Lock()
        self.executed_operations_total = 0

    @staticmethod
    def _target(
        request: SpoolAssignmentPreviewRequest,
        *,
        exact_active_tray: str | None = None,
    ) -> dict[str, Any]:
        serial = str(request.printer_serial or "").strip()
        if not serial or request.assignment_type not in {"ams", "external"}:
            raise SpoolAssignmentError("error.assignment_target_missing")
        if request.assignment_type == "external":
            return {
                "destination_type": "sync",
                "serial": serial,
                "assignment_type": "external",
                "ams_number": None,
                "slot_number": None,
                "active_tray": exact_active_tray or f"{serial}_external",
                "slot_key": f"{serial}:external",
            }
        if request.slot_number is None:
            raise SpoolAssignmentError("error.assignment_slot_required")
        active_tray = exact_active_tray or (
            f"{serial}_tray_{request.slot_number}"
            if serial.casefold().startswith("virtual_")
            else f"{serial}_AMS_{request.ams_number}_tray_{request.slot_number}"
        )
        return {
            "destination_type": "sync",
            "serial": serial,
            "assignment_type": "ams",
            "ams_number": request.ams_number,
            "slot_number": request.slot_number,
            "active_tray": active_tray,
            "slot_key": f"{serial}:ams:{request.ams_number}:slot:{request.slot_number}",
        }

    def _infer_exact_active_tray(
        self,
        request: SpoolAssignmentPreviewRequest,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> str | None:
        """Derive a target ID only from an already known exact HA unique_id.

        This fallback exists for temporary HA-registry outages. It preserves the
        model/integration prefix from a SpoolmanSync-written assignment and only
        replaces the final tray number. A serial-only value created by older
        Helper builds is deliberately not trusted.
        """
        serial = str(request.printer_serial or "").strip()
        if not serial:
            return None
        if serial.casefold().startswith("virtual_"):
            if request.slot_number is None:
                return None
            return f"{serial}_tray_{request.slot_number}"

        for raw, assignment, _location in self._iter_assignments(catalog, preferences):
            if assignment.serial.casefold() != serial.casefold():
                continue
            active_tray = self.client._extra_text(raw.get("extra") or {}, "active_tray")
            # Exact ha-bambulab unique IDs include a stable model/integration
            # prefix before the printer serial. Do not recycle the broken
            # Legacy serial-only assignment IDs.
            if active_tray.casefold().find(serial.casefold()) <= 0:
                continue
            if request.assignment_type == "external":
                if assignment.assignment_type == "external":
                    return active_tray
                continue
            if (
                assignment.assignment_type == "ams"
                and assignment.ams_number == request.ams_number
                and request.slot_number is not None
            ):
                return re.sub(
                    r"(_tray_)\d+$",
                    rf"\g<1>{request.slot_number}",
                    active_tray,
                    flags=re.IGNORECASE,
                )
        return None

    @staticmethod
    def _raw_spool(catalog: dict[str, Any], spool_id: int) -> dict[str, Any]:
        spool = next(
            (
                item
                for item in catalog.get("spools", [])
                if isinstance(item, dict) and int(item.get("id") or 0) == spool_id
            ),
            None,
        )
        if spool is None or spool.get("archived"):
            raise SpoolAssignmentError("error.spool_not_found", spool_id=spool_id)
        return spool

    @staticmethod
    def _spool_label(spool: dict[str, Any]) -> str:
        filament = spool.get("filament") or {}
        vendor = filament.get("vendor") or {}
        return " · ".join(
            value
            for value in (
                str(vendor.get("name") or "").strip(),
                str(filament.get("name") or f"Spule #{spool.get('id')}").strip(),
            )
            if value
        )

    @staticmethod
    def _location_text(value: Any) -> str:
        if isinstance(value, dict):
            value = value.get("name") or value.get("location") or ""
        return str(value or "").strip()

    @staticmethod
    def _truncate_location(value: str) -> str:
        return str(value or "").strip()[:_LOCATION_MAX_LENGTH]

    @staticmethod
    def _real_location_parts(value: str) -> tuple[str, str] | None:
        """Return ``(printer, unit)`` from a SpoolmanSync real-tray label."""
        text = str(value or "").strip()
        external = re.match(r"^(.*?)\s*-\s*(External)$", text, re.IGNORECASE)
        if external:
            return external.group(1).strip(), "External"
        tray = re.match(r"^(.*?)\s*-\s*(.*?)\s+Tray\s+\d+$", text, re.IGNORECASE)
        if tray:
            return tray.group(1).strip(), tray.group(2).strip()
        return None

    def _iter_assignments(
        self,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> list[tuple[dict[str, Any], Assignment, str]]:
        parsed: list[tuple[dict[str, Any], Assignment, str]] = []
        for raw in catalog.get("spools", []):
            if not isinstance(raw, dict) or raw.get("archived"):
                continue
            active_tray = self.client._extra_text(raw.get("extra") or {}, "active_tray")
            location = self._location_text(raw.get("location"))
            assignment = parse_assignment(
                active_tray,
                native_location=location,
                aliases=preferences.printer_aliases,
            )
            if assignment is not None:
                parsed.append((raw, assignment, location))
        return parsed

    def _printer_name(
        self,
        assignment: Assignment,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> str:
        alias = str(preferences.printer_aliases.get(assignment.serial) or "").strip()
        if assignment.is_virtual:
            # Virtual slot keys are generated from the virtual printer name. Do
            # not infer that name from a spool's potentially stale/manual native
            # location; the key itself remains the stable source.
            return alias or assignment.serial[len("virtual_") :].replace("_", " ").strip()

        for _raw, candidate, location in self._iter_assignments(catalog, preferences):
            if candidate.serial != assignment.serial or not location:
                continue
            parts = self._real_location_parts(location)
            if parts:
                return parts[0]

        if alias:
            return alias
        return assignment.printer

    def _ams_name(
        self,
        assignment: Assignment,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> str:
        for _raw, candidate, location in self._iter_assignments(catalog, preferences):
            if (
                candidate.serial != assignment.serial
                or candidate.assignment_type != "ams"
                or candidate.ams_number != assignment.ams_number
            ):
                continue
            parts = self._real_location_parts(location)
            if parts and parts[1].casefold() != "external":
                return parts[1]
        return f"AMS {assignment.ams_number or 1}"

    def _location_for_assignment(
        self,
        assignment: Assignment,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
        *,
        preferred_printer_name: str | None = None,
    ) -> str:
        """Return the explicitly configured native parent location.

        ``active_tray`` remains the exact technical slot identity. Real AMS and
        external assignments must be mapped by their stable serial/group key to
        an already existing Spoolman location. Friendly names are presentation
        only and can therefore be renamed without silently creating locations.
        Virtual printers keep using their own location name, but it must already
        exist in Spoolman as well.
        """
        if assignment.is_virtual:
            desired = (
                str(preferred_printer_name or "").strip()
                or self._printer_name(assignment, catalog, preferences)
            )
        else:
            desired = str(
                preferences.sync_location_mappings.get(assignment.group_key)
                or preferences.location_mappings.get(assignment.group_key)
                or ""
            ).strip()
            if not desired:
                raise SpoolAssignmentError(
                    "error.assignment_parent_location_missing",
                    group=assignment.group_label_for(preferences.ams_aliases),
                )

        canonical = self._canonical_target_location(catalog, desired)
        if canonical is None:
            raise SpoolAssignmentError(
                "error.location_not_registered",
                location=desired,
            )
        return canonical

    def _generated_parent_location(
        self,
        assignment: Assignment,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> str:
        """Return the legacy name-derived parent for safe one-time cleanup."""
        printer = self._printer_name(assignment, catalog, preferences)
        if assignment.is_virtual:
            return self._truncate_location(printer)
        if assignment.assignment_type == "external":
            return self._truncate_location(f"{printer} - External")
        ams_name = str(preferences.ams_aliases.get(assignment.group_key) or "").strip()
        if not ams_name:
            ams_name = f"AMS {assignment.ams_number or 1}"
        return self._truncate_location(f"{printer} - {ams_name}")

    def _legacy_location_for_assignment(
        self,
        assignment: Assignment,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> str:
        """Return the 1.0.0 tray-specific label for safe migration/cleanup."""
        printer = self._printer_name(assignment, catalog, preferences)
        if assignment.is_virtual:
            return self._truncate_location(printer)
        if assignment.assignment_type == "external":
            return self._truncate_location(f"{printer} - External")
        ams_name = self._ams_name(assignment, catalog, preferences)
        return self._truncate_location(
            f"{printer} - {ams_name} Tray {assignment.slot_number or 1}"
        )

    def _unassigned_location(
        self,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
    ) -> str | None:
        """Resolve the user-selected default location used when a slot is cleared."""
        desired = str(preferences.default_unassigned_location or "").strip()
        if not desired:
            return None
        configured = [
            self._location_text(value)
            for value in catalog.get("configured_locations", catalog.get("locations", []))
            if self._location_text(value)
        ]
        wanted = desired.casefold()
        return next((value for value in configured if value.casefold() == wanted), None)

    def _canonical_target_location(
        self,
        catalog: dict[str, Any],
        value: str | None,
    ) -> str | None:
        desired = self._location_text(value)
        if not desired:
            return None
        wanted = desired.casefold()
        configured = [
            self._location_text(item)
            for item in catalog.get("configured_locations", catalog.get("locations", []))
            if self._location_text(item)
        ]
        return next((item for item in configured if item.casefold() == wanted), None)

    def _occupants(
        self,
        catalog: dict[str, Any],
        target: dict[str, Any],
        preferences: HelperPreferences,
    ) -> list[dict[str, Any]]:
        """Return every spool that currently claims the target slot."""
        occupants: list[dict[str, Any]] = []
        for raw, assignment, _location in self._iter_assignments(catalog, preferences):
            matches = (
                assignment.serial == target["serial"]
                and assignment.assignment_type == target["assignment_type"]
                and (
                    assignment.assignment_type == "external"
                    or (
                        assignment.ams_number == target["ams_number"]
                        and assignment.slot_number == target["slot_number"]
                    )
                )
            )
            if matches:
                occupants.append(raw)
        return occupants

    @staticmethod
    def _has_active_tray_field(catalog: dict[str, Any]) -> bool:
        definitions = (catalog.get("extra_fields") or {}).get("spool", [])
        if any(
            isinstance(item, dict) and str(item.get("key") or "") == "active_tray"
            for item in definitions
        ):
            return True
        return any(
            isinstance(item, dict) and "active_tray" in (item.get("extra") or {})
            for item in catalog.get("spools", [])
        )

    def _store_plan(
        self,
        operations: list[dict[str, Any]],
        target: dict[str, Any],
    ) -> StoredAssignmentPlan:
        now = datetime.now(UTC)
        self._plans = {
            key: plan
            for key, plan in self._plans.items()
            if plan.expires_at > now and plan.state == "ready"
        }
        preview_id = secrets.token_urlsafe(24)
        plan = StoredAssignmentPlan(
            preview_id=preview_id,
            operations=copy.deepcopy(operations),
            target=copy.deepcopy(target),
            expires_at=now + self.ttl,
        )
        self._plans[preview_id] = plan
        return plan

    def _build_location_move(
        self,
        request: SpoolAssignmentPreviewRequest,
        catalog: dict[str, Any],
    ) -> dict[str, Any]:
        if request.spool_id is None:
            raise SpoolAssignmentError("error.spool_not_found", spool_id=0)
        target_location = self._canonical_target_location(catalog, request.target_location)
        if target_location is None:
            raise SpoolAssignmentError(
                "error.location_not_registered",
                location=str(request.target_location or ""),
            )
        selected = self._raw_spool(catalog, request.spool_id)
        current_active_tray = self.client._extra_text(
            selected.get("extra") or {}, "active_tray"
        )
        current_location = self._location_text(selected.get("location"))
        operations: list[dict[str, Any]] = []
        if current_active_tray or current_location != target_location:
            operations.append(
                {
                    "method": "PATCH",
                    "path": f"/api/v1/spool/{int(selected['id'])}",
                    "spool_id": int(selected["id"]),
                    "spool_label": self._spool_label(selected),
                    "action": "move_to_location",
                    "payload": {
                        "extra": {"active_tray": json.dumps("", ensure_ascii=False)},
                        "location": target_location,
                    },
                    "expected_active_tray": "",
                    "expected_location": target_location,
                    "previous_location": current_location,
                    "location_policy": "explicit_location",
                    "executed": False,
                }
            )
        target = {
            "destination_type": "location",
            "location": target_location,
        }
        plan = self._store_plan(operations, target)
        return {
            "preview_id": plan.preview_id,
            "can_execute": bool(operations),
            "planned_operations": len(operations),
            "target": target,
            "selected_spool_id": request.spool_id,
            "unassigned_location": target_location,
            "operations": operations,
        }

    def build_preview(
        self,
        request: SpoolAssignmentPreviewRequest,
        catalog: dict[str, Any],
        *,
        exact_active_tray: str | None = None,
    ) -> dict[str, Any]:
        """Build a validated move/assign/unassign plan for both fields."""
        if not self._has_active_tray_field(catalog):
            raise SpoolAssignmentError("error.active_tray_field_missing")

        if request.destination_type == "location":
            return self._build_location_move(request, catalog)

        if not request.printer_serial or request.assignment_type not in {"ams", "external"}:
            raise SpoolAssignmentError("error.assignment_target_missing")

        preferences = helper_settings_service.load()
        resolved_active_tray = exact_active_tray
        active_tray_source = "home_assistant_registry" if resolved_active_tray else ""
        if request.printer_serial.casefold().startswith("virtual_"):
            resolved_active_tray = resolved_active_tray or self._infer_exact_active_tray(
                request, catalog, preferences
            )
            active_tray_source = "virtual_printer"
        elif not resolved_active_tray:
            resolved_active_tray = self._infer_exact_active_tray(
                request, catalog, preferences
            )
            active_tray_source = "existing_spoolmansync_assignment" if resolved_active_tray else ""

        if not resolved_active_tray:
            raise SpoolAssignmentError(
                "error.assignment_exact_tray_id_missing",
                printer=request.printer_serial,
                slot=(
                    "External"
                    if request.assignment_type == "external"
                    else f"AMS {request.ams_number} / Slot {request.slot_number}"
                ),
            )

        target = self._target(request, exact_active_tray=resolved_active_tray)
        target["active_tray_source"] = active_tray_source
        target_assignment = parse_assignment(
            target["active_tray"], aliases=preferences.printer_aliases
        )
        if target_assignment is None:
            raise SpoolAssignmentError("error.assignment_slot_required")

        selected = self._raw_spool(catalog, request.spool_id) if request.spool_id else None
        selected_id = int(selected.get("id") or 0) if selected is not None else None
        occupants = self._occupants(catalog, target, preferences)
        displaced_occupants = [
            occupant
            for occupant in occupants
            if selected_id is None or int(occupant.get("id") or 0) != selected_id
        ]
        unassigned_location = self._unassigned_location(catalog, preferences)
        operations: list[dict[str, Any]] = []
        if displaced_occupants and unassigned_location is None:
            raise SpoolAssignmentError("error.assignment_default_location_missing")

        # Clearing a real/virtual slot always parks the previous occupant in the
        # user-selected default location. The exact Sync slot remains solely in
        # active_tray, and once that assignment is removed there is no reason to
        # keep an AMS-derived native location behind.
        for occupant in displaced_occupants:
            occupant_id = int(occupant.get("id") or 0)
            current_location = self._location_text(occupant.get("location"))
            payload: dict[str, Any] = {
                "extra": {"active_tray": json.dumps("", ensure_ascii=False)},
                "location": unassigned_location,
            }
            operations.append(
                {
                    "method": "PATCH",
                    "path": f"/api/v1/spool/{occupant_id}",
                    "spool_id": occupant_id,
                    "spool_label": self._spool_label(occupant),
                    "action": "unassign",
                    "payload": payload,
                    "expected_active_tray": "",
                    "expected_location": unassigned_location,
                    "previous_location": current_location,
                    "location_policy": "default_unassigned",
                    "executed": False,
                }
            )

        target_location = ""
        if selected is not None:
            target_location = self._location_for_assignment(
                target_assignment,
                catalog,
                preferences,
                preferred_printer_name=request.printer_name,
            )
            target["location"] = target_location
            target["printer_name"] = str(request.printer_name or "").strip()
            current_active_tray = self.client._extra_text(
                selected.get("extra") or {}, "active_tray"
            )
            current_location = self._location_text(selected.get("location"))
            if (
                current_active_tray != target["active_tray"]
                or current_location != target_location
            ):
                operations.append(
                    {
                        "method": "PATCH",
                        "path": f"/api/v1/spool/{int(selected['id'])}",
                        "spool_id": int(selected["id"]),
                        "spool_label": self._spool_label(selected),
                        "action": "assign",
                        "payload": {
                            "extra": {
                                "active_tray": json.dumps(
                                    target["active_tray"], ensure_ascii=False
                                )
                            },
                            "location": target_location,
                        },
                        "expected_active_tray": target["active_tray"],
                        "expected_location": target_location,
                        "previous_location": current_location,
                        "location_policy": "mapped_parent",
                        "executed": False,
                    }
                )
        else:
            target["location"] = unassigned_location
            target["printer_name"] = str(request.printer_name or "").strip()

        plan = self._store_plan(operations, target)
        return {
            "preview_id": plan.preview_id,
            "can_execute": bool(operations),
            "planned_operations": len(operations),
            "target": target,
            "selected_spool_id": request.spool_id,
            "unassigned_location": unassigned_location,
            "operations": operations,
        }

    async def execute(self, preview_id: str, confirmation: str) -> dict[str, Any]:
        if confirmation != "WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN":
            raise SpoolAssignmentError("error.assignment_confirmation_missing")

        async with self._lock:
            plan = self._plans.get(preview_id)
            if plan is None or plan.expires_at <= datetime.now(UTC):
                raise SpoolAssignmentError("error.preview_expired")
            if plan.state != "ready":
                raise SpoolAssignmentError("error.preview_already_used")
            if not plan.operations:
                raise SpoolAssignmentError("error.no_changes")
            plan.state = "executing"

        results: list[dict[str, Any]] = []
        try:
            # Sync assignments may only use an already configured native
            # location mapping. Assignment execution never creates locations and
            # never mutates friendly printer aliases as a side effect.

            for operation in plan.operations:
                updated = await self.client.update_spool_metadata(
                    int(operation["spool_id"]),
                    copy.deepcopy(operation["payload"]),
                )
                actual_active_tray = self.client._extra_text(
                    updated.get("extra") or {}, "active_tray"
                )
                expected_active_tray = str(operation.get("expected_active_tray") or "")
                if actual_active_tray != expected_active_tray:
                    raise SpoolAssignmentError(
                        "error.assignment_readback_failed",
                        spool_id=operation["spool_id"],
                        expected=expected_active_tray or "leer",
                        actual=actual_active_tray or "leer",
                    )

                actual_location = self._location_text(updated.get("location"))
                if "expected_location" in operation:
                    expected_raw = operation.get("expected_location")
                    expected_location = self._location_text(expected_raw)
                    if actual_location != expected_location:
                        raise SpoolAssignmentError(
                            "error.assignment_readback_failed",
                            spool_id=operation["spool_id"],
                            expected=expected_location or "kein Lagerort",
                            actual=actual_location or "kein Lagerort",
                        )

                results.append(
                    {
                        "spool_id": operation["spool_id"],
                        "action": operation["action"],
                        "status": "updated",
                        "active_tray": actual_active_tray,
                        "location": actual_location,
                        "location_policy": operation.get("location_policy"),
                    }
                )
            plan.state = "completed"
            plan.results = copy.deepcopy(results)
            self.executed_operations_total += len(results)
            return {
                "status": "completed",
                "preview_id": preview_id,
                "executed_operations": len(results),
                "results": results,
            }
        except SpoolAssignmentError:
            plan.state = "failed"
            plan.results = copy.deepcopy(results)
            raise
        except Exception as exc:
            plan.state = "failed"
            plan.results = copy.deepcopy(results)
            raise SpoolAssignmentError(
                "error.assignment_write_failed",
                operation=len(results) + 1,
                message=str(exc),
            ) from exc


spool_assignment_service = SpoolAssignmentService()
