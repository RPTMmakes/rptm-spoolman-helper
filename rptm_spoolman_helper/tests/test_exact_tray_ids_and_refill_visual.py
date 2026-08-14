from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.helper_settings_service import HelperPreferences, helper_settings_service
from app.services.ha_tray_registry_service import (
    HomeAssistantTrayRegistryService,
    RegistrySnapshot,
)
from app.services.spool_assignment_service import (
    SpoolAssignmentError,
    SpoolAssignmentService,
)
from app.services.spoolman_service import SpoolmanClient

ROOT = Path(__file__).resolve().parents[1]
SERIAL = "01P00T000000001"


@pytest.fixture(autouse=True)
def _assignment_preferences(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        helper_settings_service,
        "load",
        lambda: HelperPreferences(
            default_unassigned_location="UNSORTIERT",
            sync_location_mappings={f"{SERIAL}:ams:1": "Workshop Printer - AMS"},
        ),
    )


class AssignmentClient:
    _extra_text = staticmethod(SpoolmanClient._extra_text)


def snapshot() -> RegistrySnapshot:
    return RegistrySnapshot(
        entities=[
            {
                "entity_id": "sensor.bamboo_beast_ams_1_tray_1",
                "platform": "bambu_lab",
                "device_id": "ams-1",
                "translation_key": "tray",
                "translation_placeholders": {"tray_number": "1"},
                "disabled_by": None,
                "unique_id": f"P1S_{SERIAL}_AMS_1_tray_1",
            },
            {
                "entity_id": "sensor.bamboo_beast_ams_1_tray_2",
                "platform": "bambu_lab",
                "device_id": "ams-1",
                "translation_key": "tray_2",
                "translation_placeholders": None,
                "disabled_by": None,
                "unique_id": f"P1S_{SERIAL}_AMS_1_tray_2",
            },
            {
                "entity_id": "sensor.bamboo_beast_external_spool",
                "platform": "bambu_lab",
                "device_id": "external-1",
                "translation_key": "external_spool",
                "translation_placeholders": None,
                "disabled_by": None,
                "unique_id": f"P1S_{SERIAL}_ExternalSpool_external_spool",
            },
        ],
        devices=[
            {"id": "ams-1", "name": f"P1S_{SERIAL}_AMS_1"},
            {"id": "external-1", "name": f"P1S_{SERIAL}_ExternalSpool"},
        ],
    )


def catalog_with_known_exact_slot() -> dict:
    return {
        "spools": [
            {
                "id": 7,
                "archived": False,
                "location": "Workshop Printer - AMS 1 Tray 2",
                "extra": {
                    "active_tray": json.dumps(f"P1S_{SERIAL}_AMS_1_tray_2")
                },
                "filament": {"name": "PLA White", "vendor": {"name": "Bambu Lab"}},
            },
            {
                "id": 21,
                "archived": False,
                "location": "UNSORTIERT",
                "extra": {},
                "filament": {"name": "PETG Black", "vendor": {"name": "Bambu Lab"}},
            },
        ],
        "extra_fields": {"spool": [{"key": "active_tray"}], "filament": []},
        "configured_locations": ["UNSORTIERT", "Workshop Printer - AMS"],
    }


def test_registry_resolves_exact_ha_unique_ids() -> None:
    registry = snapshot()
    assert HomeAssistantTrayRegistryService.resolve_from_snapshot(
        registry,
        printer_serial=SERIAL,
        assignment_type="ams",
        ams_number=1,
        slot_number=1,
    ) == f"P1S_{SERIAL}_AMS_1_tray_1"
    assert HomeAssistantTrayRegistryService.resolve_from_snapshot(
        registry,
        printer_serial=SERIAL,
        assignment_type="external",
    ) == f"P1S_{SERIAL}_ExternalSpool_external_spool"


def test_assignment_uses_registry_value_verbatim() -> None:
    service = SpoolAssignmentService(client=AssignmentClient())
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=1,
            spool_id=21,
        ),
        catalog_with_known_exact_slot(),
        exact_active_tray=f"P1S_{SERIAL}_AMS_1_tray_1",
    )
    operation = preview["operations"][-1]
    assert json.loads(operation["payload"]["extra"]["active_tray"]) == f"P1S_{SERIAL}_AMS_1_tray_1"
    assert preview["target"]["active_tray_source"] == "home_assistant_registry"


def test_existing_exact_assignment_can_seed_another_slot() -> None:
    service = SpoolAssignmentService(client=AssignmentClient())
    preview = service.build_preview(
        SpoolAssignmentPreviewRequest(
            printer_serial=SERIAL,
            assignment_type="ams",
            ams_number=1,
            slot_number=1,
            spool_id=21,
        ),
        catalog_with_known_exact_slot(),
    )
    assert preview["target"]["active_tray"] == f"P1S_{SERIAL}_AMS_1_tray_1"
    assert preview["target"]["active_tray_source"] == "existing_spoolmansync_assignment"


def test_serial_only_guess_is_rejected() -> None:
    data = catalog_with_known_exact_slot()
    data["spools"][0]["extra"]["active_tray"] = json.dumps(
        f"{SERIAL}_AMS_1_tray_2"
    )
    service = SpoolAssignmentService(client=AssignmentClient())
    with pytest.raises(SpoolAssignmentError) as exc_info:
        service.build_preview(
            SpoolAssignmentPreviewRequest(
                printer_serial=SERIAL,
                assignment_type="ams",
                ams_number=1,
                slot_number=1,
                spool_id=21,
            ),
            data,
        )
    assert exc_info.value.key == "error.assignment_exact_tray_id_missing"


def test_refill_on_carrier_uses_normal_spool_visual() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert "function usesLooseRefillVisual" in script
    assert '"ungeöffnetes refill"' in script
    assert "if (usesLooseRefillVisual(spool))" in script
    assert "if (spool.is_refill) {" not in script


def test_addon_has_home_assistant_api_access_and_correct_websocket_proxy() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    service = (ROOT / "app/services/ha_tray_registry_service.py").read_text(encoding="utf-8")
    assert "homeassistant_api: true" in config
    assert 'ws://supervisor/core/websocket' in service
    assert 'ws://supervisor/core/api/websocket' not in service
