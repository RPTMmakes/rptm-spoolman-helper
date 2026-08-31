from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pytest

from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.helper_settings_service import HelperPreferences, helper_settings_service
from app.services.spool_assignment_service import SpoolAssignmentService
from app.services.spoolman_service import SpoolmanClient
from app.services.spoolmansync_service import SpoolmanSyncClient

ROOT = Path(__file__).resolve().parents[1]
SERIAL = "01P00A460500470"
TRAY = f"P1S_{SERIAL}_AMS_1_tray_4"
PARENT = "redcaps Panda - AMS"


class AssignmentClient:
    _extra_text = staticmethod(SpoolmanClient._extra_text)

    def __init__(self) -> None:
        self.payloads: list[tuple[int, dict]] = []

    async def update_spool_metadata(self, spool_id: int, payload: dict) -> dict:
        self.payloads.append((spool_id, copy.deepcopy(payload)))
        return {"id": spool_id, **copy.deepcopy(payload)}


def _catalog(*, assigned: bool = False) -> dict:
    return {
        "configured_locations": ["UNSORTIERT", PARENT],
        "extra_fields": {"spool": [{"key": "active_tray"}], "filament": []},
        "spools": [
            {
                "id": 24,
                "archived": False,
                "location": PARENT if assigned else "UNSORTIERT",
                "extra": {"active_tray": json.dumps(TRAY)} if assigned else {},
                "filament": {"name": "Matte PLA - Navy Blue", "vendor": {"name": "Elegoo"}},
            }
        ],
    }


def test_real_ams_uses_explicit_serial_mapping_not_transient_discovery_name(monkeypatch: pytest.MonkeyPatch) -> None:
    preferences = HelperPreferences(
        default_unassigned_location="UNSORTIERT",
        printer_aliases={SERIAL: "redcaps Panda"},
        ams_aliases={f"{SERIAL}:ams:1": "AMS"},
        sync_location_mappings={f"{SERIAL}:ams:1": PARENT},
    )
    monkeypatch.setattr(helper_settings_service, "load", lambda: preferences)

    client = AssignmentClient()
    service = SpoolAssignmentService(client=client)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            printer_name="Drucker 500470",  # transient discovery/default name
            assignment_type="ams",
            ams_number=1,
            slot_number=4,
            spool_id=24,
        ),
        _catalog(),
        exact_active_tray=TRAY,
    )

    assert preview["target"]["location"] == PARENT
    assert preview["operations"][-1]["payload"]["location"] == PARENT

    async def fail_save(_preferences):  # pragma: no cover - called only on regression
        raise AssertionError("assignment execution must never persist a discovery name as an alias")

    monkeypatch.setattr(helper_settings_service, "save", fail_save)
    result = asyncio.run(service.execute(preview["preview_id"], "WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN"))
    assert result["executed_operations"] == 1
    assert preferences.printer_aliases[SERIAL] == "redcaps Panda"


def test_clear_slot_uses_configured_default_without_parent_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        helper_settings_service,
        "load",
        lambda: HelperPreferences(default_unassigned_location="UNSORTIERT"),
    )
    service = SpoolAssignmentService(client=AssignmentClient())
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=4,
            spool_id=None,
        ),
        _catalog(assigned=True),
        exact_active_tray=TRAY,
    )
    assert preview["operations"] == [
        {
            "method": "PATCH",
            "path": "/api/v1/spool/24",
            "spool_id": 24,
            "spool_label": "Elegoo · Matte PLA - Navy Blue",
            "action": "unassign",
            "payload": {"extra": {"active_tray": json.dumps("")}, "location": "UNSORTIERT"},
            "expected_active_tray": "",
            "expected_location": "UNSORTIERT",
            "previous_location": PARENT,
            "location_policy": "default_unassigned",
            "executed": False,
        }
    ]


class FakeSyncClient(SpoolmanSyncClient):
    def __init__(self) -> None:
        super().__init__(timeout=0.1, cache_seconds=0)
        self.calls: list[tuple[str, dict | None]] = []

    async def _get_json(self, path: str, *, params: dict | None = None):
        self.calls.append((path, params))
        if path == "/api/printers":
            return {"printers": []}, "http://sync"
        if path == "/api/virtual-printers":
            return {"virtualPrinters": []}, "http://sync"
        if path == "/api/settings":
            return {"syncSpoolmanLocation": True, "unassignedSpoolLocation": "UNSORTIERT"}, "http://sync"
        if path == "/api/logs":
            return {"logs": [{"type": "spool_usage", "message": "Deducted 1g"}], "pagination": {"total": 1}}, "http://sync"
        raise AssertionError(path)


def test_spoolmansync_inventory_exposes_location_write_conflict_state() -> None:
    client = FakeSyncClient()
    inventory = asyncio.run(client.get_inventory(force=True))
    assert inventory["sync_spoolman_location"] is True
    settings = asyncio.run(client.get_settings())
    assert settings == {
        "available": True,
        "source": "http://sync",
        "sync_spoolman_location": True,
        "unassigned_spool_location": "UNSORTIERT",
    }


def test_spoolmansync_activity_log_filter_uses_structured_api() -> None:
    client = FakeSyncClient()
    result = asyncio.run(client.get_activity_logs(limit=50, filter_name="tray_changes"))
    assert result["logs"][0]["type"] == "spool_usage"
    assert ("/api/logs", {"limit": 50, "filter": "tray_changes"}) in client.calls


def test_frontend_preserves_aliases_uses_explicit_mappings_and_structured_logs() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    capture = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    routes = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")

    assert 'const printerAliases = { ...(current.printer_aliases || {}) };' in script
    assert 'const syncMappings = { ...(current.sync_location_mappings || {}) };' in script
    assert 'data-sync-location-map-key=' in script
    assert 'const entries = Array.isArray(data.entries) ? data.entries : [];' in script
    assert 'function structuredSyncLogEntry(raw)' in script
    assert 'id="spoolmansync-location-conflict"' in template
    assert 'share.short_url || share.url' in capture
    assert 'spoolmansync_location_sync_conflict' in routes
