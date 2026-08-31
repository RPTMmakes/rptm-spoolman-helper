from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api import routes
from app.models.spoolman import CapturePreviewRequest
from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.capture_execution_service import CaptureExecutionService
from app.services.helper_settings_service import HelperPreferences
from app.services.virtual_location_assignment_service import (
    VirtualLocationAssignmentError,
    VirtualLocationAssignmentService,
)

ROOT = Path(__file__).resolve().parents[1]


class FakeSyncClient:
    async def get_inventory(self, *, force: bool = False):
        return {
            "available": True,
            "virtual_printers": [
                {
                    "id": "dryer-id",
                    "name": "Trockner",
                    "slots": [{"number": 1}, {"number": 2}, {"number": 3}],
                }
            ],
        }


def test_location_mapping_adds_first_free_virtual_slot_patch() -> None:
    preview = {
        "operations": [
            {
                "method": "POST",
                "path": "/api/v1/spool",
                "payload": {"filament_id": 7, "location": "Trockner"},
                "executed": False,
            }
        ],
        "totals": {"planned_operations": 1},
    }
    catalog = {
        "spools": [
            {"id": 1, "archived": False, "extra": {"active_tray": json.dumps("virtual_Trockner_tray_1")}}
        ]
    }
    preferences = HelperPreferences(virtual_location_mappings={"Trockner": "dryer-id"})
    service = VirtualLocationAssignmentService(sync_client=FakeSyncClient())  # type: ignore[arg-type]

    result = asyncio.run(service.apply(preview, catalog, preferences, force=True))

    assert result["operations"][0]["result_ref"] == "$spool_auto_1"
    patch = result["operations"][1]
    assert patch["method"] == "PATCH"
    assert patch["path"] == "/api/v1/spool/$spool_auto_1.id"
    assert json.loads(patch["payload"]["extra"]["active_tray"]) == "virtual_Trockner_tray_2"
    assert patch["payload"]["location"] == "Trockner"
    assert CaptureExecutionService._controlled_capture_operations_allowed(result) is True


def assignment_catalog() -> dict:
    return {
        "spools": [
            {
                "id": 19,
                "archived": False,
                "location": "Trockner",
                "extra": {"active_tray": json.dumps("virtual_Trockner_tray_1")},
                "filament": {"name": "PLA Blue", "vendor": {"name": "Deeplee"}},
            },
            {
                "id": 21,
                "archived": False,
                "location": "UNSORTIERT",
                "extra": {},
                "filament": {"name": "PLA Red", "vendor": {"name": "Sunlu"}},
            },
        ],
        "extra_fields": {
            "spool": [{"key": "active_tray", "field_type": "text"}],
            "filament": [],
        },
        "configured_locations": ["UNSORTIERT", "Trockner"],
    }


def test_existing_spool_location_mapping_resolves_first_free_virtual_slot() -> None:
    service = VirtualLocationAssignmentService(sync_client=FakeSyncClient())  # type: ignore[arg-type]
    preferences = HelperPreferences(virtual_location_mappings={"Trockner": "dryer-id"})

    target = asyncio.run(
        service.resolve_existing_spool_target(
            "Trockner",
            assignment_catalog(),
            preferences,
            spool_id=21,
            force=True,
        )
    )

    assert target is not None
    assert target["slot_number"] == 2
    assert target["active_tray"] == "virtual_Trockner_tray_2"


def test_existing_spool_location_mapping_keeps_its_current_virtual_slot() -> None:
    service = VirtualLocationAssignmentService(sync_client=FakeSyncClient())  # type: ignore[arg-type]
    preferences = HelperPreferences(virtual_location_mappings={"Trockner": "dryer-id"})

    target = asyncio.run(
        service.resolve_existing_spool_target(
            "Trockner",
            assignment_catalog(),
            preferences,
            spool_id=19,
        )
    )

    assert target is not None
    assert target["slot_number"] == 1
    assert target["active_tray"] == "virtual_Trockner_tray_1"


def test_existing_spool_location_mapping_rejects_a_full_virtual_location() -> None:
    data = assignment_catalog()
    for spool_id, slot_number in ((22, 2), (23, 3)):
        data["spools"].append({
            "id": spool_id,
            "archived": False,
            "location": "Trockner",
            "extra": {
                "active_tray": json.dumps(f"virtual_Trockner_tray_{slot_number}")
            },
        })
    service = VirtualLocationAssignmentService(sync_client=FakeSyncClient())  # type: ignore[arg-type]
    preferences = HelperPreferences(virtual_location_mappings={"Trockner": "dryer-id"})

    with pytest.raises(VirtualLocationAssignmentError) as caught:
        asyncio.run(
            service.resolve_existing_spool_target(
                "Trockner",
                data,
                preferences,
                spool_id=21,
            )
        )

    assert caught.value.key == "error.virtual_location_full"


def test_assignment_preview_maps_native_location_to_virtual_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = assignment_catalog()
    preferences = HelperPreferences(
        virtual_location_mappings={"Trockner": "dryer-id"},
        default_unassigned_location="UNSORTIERT",
    )

    async def fake_catalog() -> dict:
        return data

    async def location_sync_disabled() -> bool:
        return False

    monkeypatch.setattr(routes.spoolman_client, "get_raw_catalog", fake_catalog)
    monkeypatch.setattr(routes.helper_settings_service, "load", lambda: preferences)
    monkeypatch.setattr(
        routes.virtual_location_assignment_service,
        "sync_client",
        FakeSyncClient(),
    )
    monkeypatch.setattr(routes, "_spoolmansync_location_sync_enabled", location_sync_disabled)

    preview = asyncio.run(
        routes.spoolman_assignment_preview(
            SpoolAssignmentPreviewRequest(
                destination_type="location",
                spool_id=21,
                target_location="Trockner",
            )
        )
    )

    operation = preview["operations"][-1]
    assert operation["action"] == "assign"
    assert json.loads(operation["payload"]["extra"]["active_tray"]) == (
        "virtual_Trockner_tray_2"
    )
    assert operation["payload"]["location"] == "Trockner"


def test_assignment_preview_returns_visible_error_when_virtual_location_is_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = assignment_catalog()
    for spool_id, slot_number in ((22, 2), (23, 3)):
        data["spools"].append({
            "id": spool_id,
            "archived": False,
            "location": "Trockner",
            "extra": {
                "active_tray": json.dumps(f"virtual_Trockner_tray_{slot_number}")
            },
        })
    preferences = HelperPreferences(
        virtual_location_mappings={"Trockner": "dryer-id"},
        default_unassigned_location="UNSORTIERT",
    )

    async def fake_catalog() -> dict:
        return data

    monkeypatch.setattr(routes.spoolman_client, "get_raw_catalog", fake_catalog)
    monkeypatch.setattr(routes.helper_settings_service, "load", lambda: preferences)
    monkeypatch.setattr(
        routes.virtual_location_assignment_service,
        "sync_client",
        FakeSyncClient(),
    )

    with pytest.raises(HTTPException) as caught:
        asyncio.run(
            routes.spoolman_assignment_preview(
                SpoolAssignmentPreviewRequest(
                    destination_type="location",
                    spool_id=21,
                    target_location="Trockner",
                )
            )
        )

    assert caught.value.status_code == 422
    assert caught.value.detail["key"] == "error.virtual_location_full"


def test_ui_splits_real_virtual_and_keeps_raw_logs() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    capture = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")

    assert 'data-printer-view="virtual"' in template
    assert 'id="virtual-printer-grid"' in template
    assert 'id="language-switch-button"' in template
    assert "virtual_location_mappings" in script
    assert "first free virtual slot" in script
    assert "classifySyncLogLine" in script
    assert "log-deduction" in css
    assert "log-assignment" in css
    assert "log-unassigned" in css
    assert "entry.raw" in script
    assert "data-open-label-editor" in capture
    assert "/qr.svg" in capture
    assert 'data-open-spool-assignment' in capture
    assert ".virtual-slot-grid" in css
    assert ".quick-assignment" in css


def test_qr_dependency_and_dynamic_asset_versioning() -> None:
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")

    assert "qrcode==8.2" in requirements.lower()
    assert "app.js?v={{ version }}" in template
