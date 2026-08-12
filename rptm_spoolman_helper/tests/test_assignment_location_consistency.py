from __future__ import annotations

import asyncio
import copy
import json

import pytest

from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.spool_assignment_service import SpoolAssignmentService
from app.services.helper_settings_service import HelperPreferences, helper_settings_service
from app.services.spoolman_service import SpoolmanClient

SERIAL = "01P00T000000002"


@pytest.fixture(autouse=True)
def _neutral_printer_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        helper_settings_service,
        "load",
        lambda: HelperPreferences(printer_aliases={SERIAL: "Test Printer"}),
    )


class AssignmentClient:
    _extra_text = staticmethod(SpoolmanClient._extra_text)

    def __init__(self) -> None:
        self.payloads: list[tuple[int, dict]] = []

    async def update_spool_metadata(self, spool_id: int, payload: dict) -> dict:
        self.payloads.append((spool_id, copy.deepcopy(payload)))
        return {"id": spool_id, **copy.deepcopy(payload)}


def catalog() -> dict:
    return {
        "spools": [
            {
                "id": 7,
                "archived": False,
                "location": "Test Printer - AMS 1 Tray 2",
                "extra": {"active_tray": json.dumps(f"P1S_{SERIAL}_AMS_1_tray_2")},
                "filament": {"name": "PLA White", "vendor": {"name": "Bambu Lab"}},
            },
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


def test_move_writes_active_tray_and_location_together() -> None:
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=2,
            spool_id=19,
        ),
        catalog(),
    )

    clear, assign = preview["operations"]
    assert clear["spool_id"] == 7
    assert json.loads(clear["payload"]["extra"]["active_tray"]) == ""
    assert clear["payload"]["location"] == "UNSORTIERT"
    assert assign["spool_id"] == 19
    assert json.loads(assign["payload"]["extra"]["active_tray"]) == f"P1S_{SERIAL}_AMS_1_tray_2"
    assert assign["payload"]["location"] == "Test Printer - AMS 1 Tray 2"


def test_stale_duplicate_active_tray_does_not_destroy_manual_location() -> None:
    data = catalog()
    data["spools"][1]["extra"]["active_tray"] = json.dumps(f"P1S_{SERIAL}_AMS_1_tray_2")
    # The location still says Trockner, so this is a stale duplicate claim rather
    # than a location that belongs to the AMS tray.
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=2,
            spool_id=21,
        ),
        data,
    )

    clear_stale = next(op for op in preview["operations"] if op["spool_id"] == 19)
    assert json.loads(clear_stale["payload"]["extra"]["active_tray"]) == ""
    assert "location" not in clear_stale["payload"]
    assert clear_stale["location_policy"] == "preserve_manual"


def test_virtual_printer_uses_virtual_name_as_location() -> None:
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial="virtual_Trockner",
            assignment_type="ams",
            ams_number=1,
            slot_number=3,
            spool_id=21,
        ),
        catalog(),
    )
    assign = preview["operations"][-1]
    assert assign["payload"]["location"] == "Trockner"
    assert json.loads(assign["payload"]["extra"]["active_tray"]) == "virtual_Trockner_tray_3"


def test_external_spool_uses_spoolmansync_location_format() -> None:
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="external",
            spool_id=21,
        ),
        catalog(),
        exact_active_tray=f"P1S_{SERIAL}_ExternalSpool_external_spool",
    )
    assign = preview["operations"][-1]
    assert assign["payload"]["location"] == "Test Printer - External"
    assert json.loads(assign["payload"]["extra"]["active_tray"]) == f"P1S_{SERIAL}_ExternalSpool_external_spool"


def test_same_active_tray_with_wrong_location_is_repaired() -> None:
    data = catalog()
    data["spools"][0]["location"] = "UNSORTIERT"
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=2,
            spool_id=7,
        ),
        data,
    )
    assert preview["planned_operations"] == 1
    operation = preview["operations"][0]
    assert operation["action"] == "assign"
    assert operation["payload"]["location"] == "Test Printer - AMS 1 Tray 2"


class WrongLocationClient(AssignmentClient):
    async def update_spool_metadata(self, spool_id: int, payload: dict) -> dict:
        self.payloads.append((spool_id, copy.deepcopy(payload)))
        result = {"id": spool_id, **copy.deepcopy(payload)}
        if "location" in result:
            result["location"] = "FALSCH"
        return result


def test_execute_rejects_location_readback_mismatch() -> None:
    client = WrongLocationClient()
    service = SpoolAssignmentService(client=client, write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial="virtual_Trockner",
            assignment_type="ams",
            ams_number=1,
            slot_number=2,
            spool_id=21,
        ),
        catalog(),
    )
    try:
        asyncio.run(
            service.execute(preview["preview_id"], "WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN")
        )
    except Exception as exc:
        assert getattr(exc, "key", "") == "error.assignment_readback_failed"
    else:
        raise AssertionError("A wrong native location must fail the assignment readback")


def test_virtual_location_is_derived_from_key_when_no_slot_is_occupied() -> None:
    data = catalog()
    data["spools"] = [spool for spool in data["spools"] if spool["id"] != 19]
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial="virtual_Filamentschrank_Reihe_1",
            assignment_type="ams",
            ams_number=1,
            slot_number=5,
            spool_id=21,
        ),
        data,
    )
    assert preview["operations"][-1]["payload"]["location"] == "Filamentschrank Reihe 1"


def test_virtual_slot_numbers_are_not_clamped_to_four() -> None:
    data = catalog()
    data["spools"].append(
        {
            "id": 30,
            "archived": False,
            "location": "Filamentschrank Reihe 1",
            "extra": {"active_tray": json.dumps("virtual_Filamentschrank_Reihe_1_tray_5")},
            "filament": {"name": "PLA Grey", "vendor": {"name": "Bambu Lab"}},
        }
    )
    service = SpoolAssignmentService(client=AssignmentClient(), write_enabled=lambda: True)
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial="virtual_Filamentschrank_Reihe_1",
            assignment_type="ams",
            ams_number=1,
            slot_number=5,
            spool_id=21,
        ),
        data,
    )
    clear = next(op for op in preview["operations"] if op["spool_id"] == 30)
    assert clear["action"] == "unassign"
    assert clear["payload"]["location"] == "UNSORTIERT"


def test_frontend_keeps_virtual_slots_above_four() -> None:
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "app/static/js/app.js").read_text(encoding="utf-8")
    assert "function normalizeVirtualSlot" in script
    assert "slot: normalizeVirtualSlot(virtual[2])" in script
    assert "virtual-slot-grid" in script
    assert "module.slots.length" in script
    assert 'parsed.type === "external" || parsed.slot === 4' not in script
