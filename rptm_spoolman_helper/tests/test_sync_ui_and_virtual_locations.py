from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.models.spoolman import CapturePreviewRequest
from app.services.capture_execution_service import CaptureExecutionService
from app.services.helper_settings_service import HelperPreferences
from app.services.virtual_location_assignment_service import VirtualLocationAssignmentService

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
    assert ".spool-sync-panel" in css


def test_version_and_qr_dependency_cleanup() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")

    assert "version: 1.0.0.1" in config
    assert "qrcode==8.2" in requirements.lower()
    assert "app.js?v=1.0.0.1" in template
