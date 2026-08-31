"""Plan automatic virtual-slot assignments for mapped Spoolman locations."""

from __future__ import annotations

import copy
import json
from typing import Any

from app.services.helper_settings_service import HelperPreferences
from app.services.spoolman_service import SpoolmanClient
from app.services.spoolmansync_service import (
    SpoolmanSyncClient,
    SpoolmanSyncConnectionError,
    spoolmansync_client,
)


class VirtualLocationAssignmentError(RuntimeError):
    """Stable error raised when a mapped move cannot stay consistent."""

    def __init__(self, key: str, **params: Any) -> None:
        self.key = key
        self.params = params
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}


class VirtualLocationAssignmentService:
    """Append narrowly-scoped assignment PATCHes to a capture preview."""

    def __init__(
        self,
        *,
        sync_client: SpoolmanSyncClient | None = None,
        spoolman_client: SpoolmanClient | None = None,
    ) -> None:
        self.sync_client = sync_client or spoolmansync_client
        self.spoolman_client = spoolman_client

    @staticmethod
    def _mapping_for_location(
        location: str,
        mappings: dict[str, str],
    ) -> str:
        exact = str(mappings.get(location) or "").strip()
        if exact:
            return exact
        wanted = location.casefold()
        for key, value in mappings.items():
            if str(key).strip().casefold() == wanted:
                return str(value or "").strip()
        return ""

    @staticmethod
    def _active_tray(raw: dict[str, Any]) -> str:
        extra = raw.get("extra") or {}
        value = extra.get("active_tray") if isinstance(extra, dict) else None
        if value is None:
            return ""
        text = str(value).strip()
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, str) else text.strip('"')
        except (TypeError, ValueError, json.JSONDecodeError):
            return text.strip('"')

    @classmethod
    def _occupied_keys(cls, catalog: dict[str, Any]) -> set[str]:
        return {
            key
            for raw in catalog.get("spools", [])
            if isinstance(raw, dict) and not raw.get("archived")
            if (key := cls._active_tray(raw))
        }

    @staticmethod
    def _virtuals(inventory: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {
            str(item.get("id") or ""): item
            for item in inventory.get("virtual_printers", [])
            if isinstance(item, dict) and str(item.get("id") or "")
        }

    @staticmethod
    def _slot_numbers(virtual: dict[str, Any]) -> list[int]:
        return sorted({
            int(slot.get("number"))
            for slot in (virtual.get("slots") or [])
            if isinstance(slot, dict)
            and str(slot.get("number") or "").isdigit()
            and int(slot.get("number")) > 0
        })

    async def resolve_existing_spool_target(
        self,
        location: str,
        catalog: dict[str, Any],
        preferences: HelperPreferences,
        *,
        spool_id: int,
        force: bool = False,
    ) -> dict[str, Any] | None:
        """Resolve a mapped native location to a safe virtual slot target.

        A direct move is atomic from the user's perspective: once a location is
        mapped, the Helper either keeps/assigns a valid virtual slot or rejects
        the preview. It must never report a successful mapped move after only
        clearing ``active_tray``.
        """
        mappings = {
            str(key).strip(): str(value).strip()
            for key, value in preferences.virtual_location_mappings.items()
            if str(key).strip() and str(value).strip()
        }
        virtual_id = self._mapping_for_location(str(location or "").strip(), mappings)
        if not virtual_id:
            return None

        try:
            inventory = await self.sync_client.get_inventory(force=force)
        except SpoolmanSyncConnectionError as exc:
            raise VirtualLocationAssignmentError(
                "error.virtual_location_sync_unavailable",
                location=location,
                message=str(exc),
            ) from exc

        virtual = self._virtuals(inventory).get(virtual_id)
        if not virtual:
            raise VirtualLocationAssignmentError(
                "error.virtual_location_mapping_missing",
                location=location,
            )

        name = str(virtual.get("name") or "").strip()
        if not name:
            raise VirtualLocationAssignmentError(
                "error.virtual_location_mapping_missing",
                location=location,
            )

        slot_numbers = self._slot_numbers(virtual)
        slot_keys = {
            number: f"virtual_{name}_tray_{number}"
            for number in slot_numbers
        }
        selected = next(
            (
                raw
                for raw in catalog.get("spools", [])
                if isinstance(raw, dict)
                and not raw.get("archived")
                and int(raw.get("id") or 0) == int(spool_id)
            ),
            None,
        )
        if selected is None:
            raise VirtualLocationAssignmentError(
                "error.spool_not_found",
                spool_id=spool_id,
            )
        current_key = self._active_tray(selected)
        current_slot = next(
            (number for number, key in slot_keys.items() if key == current_key),
            None,
        )

        occupied = self._occupied_keys(catalog)
        target_slot = current_slot or next(
            (
                number
                for number in slot_numbers
                if slot_keys[number] not in occupied
            ),
            None,
        )
        if target_slot is None:
            raise VirtualLocationAssignmentError(
                "error.virtual_location_full",
                location=location,
                virtual=name,
            )

        target_key = slot_keys[target_slot]
        return {
            "virtual_printer_id": virtual_id,
            "virtual_printer_name": name,
            "printer_serial": target_key.rsplit("_tray_", 1)[0],
            "slot_number": target_slot,
            "active_tray": target_key,
            "location": str(location or "").strip(),
        }

    async def apply(
        self,
        preview: dict[str, Any],
        catalog: dict[str, Any],
        preferences: HelperPreferences,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        result = copy.deepcopy(preview)
        mappings = {
            str(key).strip(): str(value).strip()
            for key, value in preferences.virtual_location_mappings.items()
            if str(key).strip() and str(value).strip()
        }
        if not mappings:
            result["virtual_assignments"] = []
            return result

        try:
            inventory = await self.sync_client.get_inventory(force=force)
        except SpoolmanSyncConnectionError as exc:
            result.setdefault("warnings", []).append({
                "key": "preview.warning.virtual_sync_unavailable",
                "params": {"message": str(exc)},
            })
            result["virtual_assignments"] = []
            return result

        virtuals = self._virtuals(inventory)
        occupied = self._occupied_keys(catalog)
        reserved: set[str] = set()
        original_operations = list(result.get("operations") or [])
        operations: list[dict[str, Any]] = []
        assignments: list[dict[str, Any]] = []
        spool_ref_index = 0

        for operation in original_operations:
            operations.append(operation)
            if (
                str(operation.get("method") or "").upper() != "POST"
                or str(operation.get("path") or "") != "/api/v1/spool"
                or not isinstance(operation.get("payload"), dict)
            ):
                continue

            payload = operation["payload"]
            location = str(payload.get("location") or "").strip()
            virtual_id = self._mapping_for_location(location, mappings)
            if not virtual_id:
                continue
            virtual = virtuals.get(virtual_id)
            if not virtual:
                result.setdefault("warnings", []).append({
                    "key": "preview.warning.virtual_mapping_missing",
                    "params": {"location": location},
                })
                continue

            name = str(virtual.get("name") or "").strip()
            slot_numbers = self._slot_numbers(virtual)
            target_key = next(
                (
                    f"virtual_{name}_tray_{number}"
                    for number in slot_numbers
                    if f"virtual_{name}_tray_{number}" not in occupied
                    and f"virtual_{name}_tray_{number}" not in reserved
                ),
                "",
            )
            if not target_key:
                result.setdefault("warnings", []).append({
                    "key": "preview.warning.virtual_location_full",
                    "params": {"location": location, "virtual": name},
                })
                continue

            spool_ref_index += 1
            result_ref = f"$spool_auto_{spool_ref_index}"
            operation["result_ref"] = result_ref
            patch = {
                "method": "PATCH",
                "path": f"/api/v1/spool/{result_ref}.id",
                "payload": {
                    "extra": {"active_tray": json.dumps(target_key, ensure_ascii=False)},
                    "location": name,
                },
                "virtual_assignment": True,
                "virtual_printer_id": virtual_id,
                "virtual_printer_name": name,
                "slot_number": int(target_key.rsplit("_", 1)[-1]),
                "source_location": location,
                "executed": False,
            }
            operations.append(patch)
            reserved.add(target_key)
            assignments.append({
                "location": location,
                "virtual_printer_id": virtual_id,
                "virtual_printer_name": name,
                "slot_number": patch["slot_number"],
                "active_tray": target_key,
            })

        result["operations"] = operations
        result["virtual_assignments"] = assignments
        totals = dict(result.get("totals") or {})
        totals["planned_operations"] = len(operations)
        result["totals"] = totals
        return result


virtual_location_assignment_service = VirtualLocationAssignmentService()
