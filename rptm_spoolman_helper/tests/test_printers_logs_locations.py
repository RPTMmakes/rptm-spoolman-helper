from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pytest

from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.helper_settings_service import HelperPreferences, HelperSettingsService, helper_settings_service
from app.services.location_catalog_service import LocationCatalogService
from app.services.spool_assignment_service import SpoolAssignmentService
from app.services.spoolman_service import SpoolmanClient

ROOT = Path(__file__).resolve().parents[1]
SERIAL = "01P00T000000002"


@pytest.fixture(autouse=True)
def _assignment_preferences(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        helper_settings_service,
        "load",
        lambda: HelperPreferences(
            printer_aliases={SERIAL: "Test Printer"},
            ams_aliases={f"{SERIAL}:ams:1": "AMS"},
            default_unassigned_location="UNSORTIERT",
            sync_location_mappings={
                f"{SERIAL}:ams:1": "Test Printer - AMS",
                f"{SERIAL}:external": "Test Printer - External",
            },
        ),
    )


class AssignmentClient:
    _extra_text = staticmethod(SpoolmanClient._extra_text)

    def __init__(self) -> None:
        self.payloads: list[tuple[int, dict]] = []

    async def ensure_locations(self, locations: list[str]) -> dict:
        return {"status": "updated", "locations": list(locations)}

    async def update_spool_metadata(self, spool_id: int, payload: dict) -> dict:
        self.payloads.append((spool_id, copy.deepcopy(payload)))
        return {"id": spool_id, **copy.deepcopy(payload)}


class LocationClient:
    def __init__(self) -> None:
        self.locations: list[str] = []

    async def ensure_locations(self, locations: list[str]) -> dict:
        self.locations.extend(locations)
        return {"status": "updated"}


def assignment_catalog() -> dict:
    return {
        "spools": [
            {
                "id": 20,
                "archived": False,
                "location": "Test Printer - AMS 1 Tray 1",
                "extra": {
                    "active_tray": json.dumps(f"P1S_{SERIAL}_AMS_1_tray_1"),
                    "carrier_type": json.dumps("Bambu"),
                    "tag": json.dumps("keep-me"),
                },
                "filament": {"name": "PLA White", "vendor": {"name": "Creality"}},
            },
            {
                "id": 21,
                "archived": False,
                "location": "Schrank",
                "extra": {
                    "carrier_type": json.dumps("Bambu"),
                    "tag": json.dumps("also-keep-me"),
                },
                "filament": {"name": "PLA Black", "vendor": {"name": "Polymaker"}},
            },
        ],
        "extra_fields": {
            "spool": [{"key": "active_tray", "field_type": "text"}],
            "filament": [],
        },
        "configured_locations": ["UNSORTIERT", "Schrank", "Test Printer - AMS", "Test Printer - External"],
    }


def test_printer_order_is_persisted_as_helper_preference(tmp_path: Path) -> None:
    service = HelperSettingsService(tmp_path / "helper-settings.json")
    preferences = HelperPreferences(printer_order=["printer-b", "printer-a"])
    asyncio.run(service.save(preferences))
    assert service.load().printer_order == ["printer-b", "printer-a"]


def test_assignment_preview_moves_spool_with_per_key_extra_patch() -> None:
    service = SpoolAssignmentService(client=AssignmentClient())
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=1,
            spool_id=21,
        ),
        assignment_catalog(),
    )
    assert preview["planned_operations"] == 2
    clear, assign = preview["operations"]
    assert clear["spool_id"] == 20
    assert clear["payload"] == {
        "extra": {"active_tray": json.dumps("")},
        "location": "UNSORTIERT",
    }
    assert clear["expected_location"] == "UNSORTIERT"
    assert clear["expected_active_tray"] == ""
    assert assign["spool_id"] == 21
    assert set(assign["payload"]["extra"]) == {"active_tray"}
    assert json.loads(assign["payload"]["extra"]["active_tray"]) == f"P1S_{SERIAL}_AMS_1_tray_1"
    assert assign["payload"]["location"] == "Test Printer - AMS"
    assert assign["expected_active_tray"] == f"P1S_{SERIAL}_AMS_1_tray_1"
    assert assign["expected_location"] == "Test Printer - AMS"



def test_assignment_preview_repairs_duplicate_slot_claims() -> None:
    catalog = assignment_catalog()
    catalog["spools"][1]["extra"]["active_tray"] = json.dumps(
        f"P1S_{SERIAL}_AMS_1_tray_1"
    )
    service = SpoolAssignmentService(client=AssignmentClient())
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=1,
            spool_id=21,
        ),
        catalog,
    )
    assert preview["planned_operations"] == 2
    clear, repair = preview["operations"]
    assert clear["spool_id"] == 20
    assert clear["action"] == "unassign"
    assert clear["payload"] == {
        "extra": {"active_tray": json.dumps("")},
        "location": "UNSORTIERT",
    }
    assert repair["spool_id"] == 21
    assert repair["action"] == "assign"
    assert repair["payload"]["location"] == "Test Printer - AMS"


class StaleAssignmentClient(AssignmentClient):
    async def update_spool_metadata(self, spool_id: int, payload: dict) -> dict:
        self.payloads.append((spool_id, copy.deepcopy(payload)))
        return {
            "id": spool_id,
            "extra": {"active_tray": json.dumps(f"P1S_{SERIAL}_AMS_1_tray_1")},
        }


def test_assignment_execute_rejects_unpersisted_write() -> None:
    client = StaleAssignmentClient()
    service = SpoolAssignmentService(client=client)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=1,
            spool_id=None,
        ),
        assignment_catalog(),
    )
    try:
        asyncio.run(
            service.execute(preview["preview_id"], "WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN")
        )
    except Exception as exc:
        assert getattr(exc, "key", "") == "error.assignment_readback_failed"
    else:
        raise AssertionError("The assignment write must fail when Spoolman returns the old value")

def test_assignment_execute_is_single_use_and_writes_reviewed_payloads() -> None:
    client = AssignmentClient()
    service = SpoolAssignmentService(client=client)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="external",
            spool_id=21,
        ),
        assignment_catalog(),
        exact_active_tray=f"P1S_{SERIAL}_ExternalSpool_external_spool",
    )
    result = asyncio.run(
        service.execute(preview["preview_id"], "WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN")
    )
    assert result["executed_operations"] == 1
    assert client.payloads[0][0] == 21
    assert json.loads(client.payloads[0][1]["extra"]["active_tray"]) == f"P1S_{SERIAL}_ExternalSpool_external_spool"
    assert client.payloads[0][1]["location"] == "Test Printer - External"


def test_location_catalog_preview_detects_duplicates_case_insensitively() -> None:
    service = LocationCatalogService(client=LocationClient())
    preview = service.build_preview(
        "fila-schrank1-r2",
        {"configured_locations": ["Fila-Schrank1-R2"]},
    )
    assert preview["already_exists"] is True
    assert preview["planned_operations"] == 0
    assert preview["location"] == "Fila-Schrank1-R2"


def test_location_catalog_execute_appends_only_reviewed_location() -> None:
    client = LocationClient()
    service = LocationCatalogService(client=client)
    preview = service.build_preview(
        "Fila-Schrank2-R1",
        {"configured_locations": ["Fila-Schrank1-R2"]},
    )
    result = asyncio.run(
        service.execute(preview["preview_id"], "CREATE_SPOOLMAN_LOCATION")
    )
    assert result["executed_operations"] == 1
    assert client.locations == ["Fila-Schrank2-R1"]


def test_frontend_exposes_printer_assignment_logs_drag_and_location_creation() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    routes = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    assert 'id="assignment-dialog"' in template
    assert 'id="spoolmansync-log-panel"' in template
    assert 'id="toggle-location-create"' in template
    assert 'data-printer-serial=' in script
    assert 'persistPrinterOrder' in script
    assert 'spoolman/assignments/preview' in script
    assert 'home-assistant/spoolmansync/logs?lines=500' in script
    assert '.printer-unit.is-editing' in css
    assert 'addEventListener("dragstart"' not in script
    assert '@media print' in css
    assert '/spoolman/locations/create/execute' in routes


def test_version_and_log_permission_are_declared() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    assert "version: 1.0.0.1" in config
    assert "hassio_role: manager" in config


def test_spoolmansync_inventory_derives_friendly_parent_aliases() -> None:
    from app.services.spoolmansync_service import SpoolmanSyncClient

    inventory = {
        "printers": [
            {
                "name": "Bamboo Beast",
                "ams_units": [
                    {
                        "trays": [
                            {"unique_id": "P1S_01P00T000000002_AMS_1_tray_1"}
                        ]
                    }
                ],
                "external_spools": [],
            }
        ],
        "virtual_printers": [
            {"id": "dryer-id", "name": "Trockner", "slots": [{"number": 1}]}
        ],
    }

    aliases = SpoolmanSyncClient.printer_aliases(inventory)
    assert aliases["01P00T000000002"] == "Bamboo Beast"
    assert aliases["virtual_Trockner"] == "Trockner"
