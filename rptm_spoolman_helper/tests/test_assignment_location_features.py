from __future__ import annotations

from pathlib import Path

from app.models.spoolman import CapturePreviewRequest
from app.services.assignment_service import effective_location, parse_assignment
from app.services.capture_preview_service import MATERIAL_VARIANT_GROUPS, TECHNICAL_ADDITIVES, build_capture_preview
from app.services.helper_settings_service import HelperPreferences
from app.services.location_sync_service import LocationSyncService


APP_DIR = Path(__file__).resolve().parents[1] / "app"
TEST_SERIAL = "01P00T000000001"
TEST_ALIASES = {TEST_SERIAL: "Workshop Printer"}


def catalog() -> dict:
    return {
        "vendors": [],
        "filaments": [],
        "spools": [],
        "locations": ["Workshop Printer - AMS 1", "Überschuss-Lager"],
        "configured_locations": ["Workshop Printer - AMS 1", "Überschuss-Lager"],
        "extra_fields": {
            "filament": [
                {"key": "material_additives", "field_type": "text"},
                {"key": "finish", "field_type": "choice", "choices": ["Normal"]},
            ],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {"key": "carrier_type", "field_type": "choice", "choices": ["Bambu"]},
                {"key": "spool_form", "field_type": "choice", "choices": ["Originalspule"]},
            ],
        },
    }


def test_assignment_group_mode_removes_tray_detail() -> None:
    raw = f"{TEST_SERIAL}_AMS_1_tray_2"
    assignment = parse_assignment(raw, aliases=TEST_ALIASES)
    assert assignment is not None
    assert assignment.group_label == "Workshop Printer - AMS 1"
    assert assignment.detailed_label == "Workshop Printer - AMS 1 - Slot 2"
    assert effective_location(
        native_location="Workshop Printer - AMS 1 Tray 2",
        active_tray=raw,
        mode="printer_ams",
        aliases=TEST_ALIASES,
    ) == "Workshop Printer - AMS 1"


def test_custom_location_mapping_uses_existing_target() -> None:
    raw = f"{TEST_SERIAL}_AMS_1_tray_2"
    assignment = parse_assignment(raw, aliases=TEST_ALIASES)
    assert assignment is not None
    assert effective_location(
        native_location="UNSORTIERT",
        active_tray=raw,
        mode="custom",
        mappings={assignment.slot_key: "Überschuss-Lager"},
    ) == "Überschuss-Lager"


def test_location_sync_targets_parent_ams_location() -> None:
    raw_catalog = catalog()
    raw_catalog["spools"] = [
        {
            "id": 7,
            "location": "UNSORTIERT",
            "archived": False,
            "extra": {"active_tray": '"01P00T000000001_AMS_1_tray_2"'},
            "filament": {"name": "PLA Basic - Weiß"},
        }
    ]
    preview = LocationSyncService().build_preview(
        raw_catalog,
        HelperPreferences(
            location_mode="printer_ams",
            printer_aliases=TEST_ALIASES,
            sync_location_mappings={f"{TEST_SERIAL}:ams:1": "Workshop Printer - AMS 1"},
        ),
    )
    assert preview["planned_operations"] == 1
    operation = preview["operations"][0]
    assert operation["method"] == "PATCH"
    assert operation["target_location"] == "Workshop Printer - AMS 1"
    assert operation["allowed"] is True
    assert preview["can_execute"] is True


def test_location_sync_refuses_unconfigured_mapped_target() -> None:
    raw_catalog = catalog()
    raw_catalog["configured_locations"] = ["Überschuss-Lager"]
    raw_catalog["spools"] = [
        {
            "id": 7,
            "location": "UNSORTIERT",
            "archived": False,
            "extra": {"active_tray": '"01P00T000000001_AMS_1_tray_2"'},
            "filament": {"name": "PLA Basic - Weiß"},
        }
    ]
    preview = LocationSyncService().build_preview(
        raw_catalog,
        HelperPreferences(
            location_mode="printer",
            printer_aliases=TEST_ALIASES,
            sync_location_mappings={f"{TEST_SERIAL}:ams:1": "Workshop Printer - AMS 1"},
        ),
    )
    assert preview["missing_targets"] == ["Workshop Printer - AMS 1"]
    assert preview["location_setting_operation"] is None
    assert preview["can_execute"] is False


def test_multicolor_preview_uses_spoolman_native_fields() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_name": "RPTM Test",
                "product_line": "Dual PLA",
                "material": "PLA",
                "material_variant": "PLA-CF",
                "finish": "Normal",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
            },
            "units": [
                {
                    "color_name": "Rot Blau",
                    "color_mode": "multi",
                    "color_hex": "FF0000",
                    "secondary_color_hex": "0000FF",
                    "multi_color_direction": "longitudinal",
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "location": "Überschuss-Lager",
                }
            ],
        }
    )
    preview = build_capture_preview(request, catalog())
    filament = next(op for op in preview["operations"] if op["path"].endswith("/filament"))
    assert "color_hex" not in filament["payload"]
    assert filament["payload"]["multi_color_hexes"] == "FF0000,0000FF"
    assert filament["payload"]["multi_color_direction"] == "longitudinal"
    assert preview["units"][0]["multi_color_hexes"] == ["FF0000", "0000FF"]


def test_technical_additives_are_material_independent_and_written_out() -> None:
    assert "High Temperature" in TECHNICAL_ADDITIVES
    assert "Glass Fiber" in TECHNICAL_ADDITIVES
    assert MATERIAL_VARIANT_GROUPS["PLA"] == TECHNICAL_ADDITIVES
    assert MATERIAL_VARIANT_GROUPS["PETG"] == TECHNICAL_ADDITIVES


def test_frontend_contains_dark_spool_and_multicolor_rendering() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "allDark && !multi" in script
    assert "multi_color_direction" in script
    assert "radialGradient" in script


def test_warning_renders_concrete_missing_fields() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_name": "RPTM",
                "product_line": "Test",
                "material": "PLA",
                "material_variant": "PLA-CF",
                "finish": "Normal",
            },
            "units": [
                {
                    "color_name": "Schwarz",
                    "color_hex": "000000",
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "location": "Überschuss-Lager",
                }
            ],
        }
    )
    empty_catalog = catalog()
    empty_catalog["extra_fields"] = {"filament": [], "spool": []}
    preview = build_capture_preview(request, empty_catalog)
    warning = next(item for item in preview["warnings"] if item["key"] == "preview.warning.missing_extra_fields")
    assert "material_additives" in warning["params"]["fields"]
    assert "is_refill" in warning["params"]["fields"]


def test_location_sync_requires_explicit_parent_mapping_and_never_uses_tray_name() -> None:
    raw_catalog = catalog()
    raw_catalog["configured_locations"] = ["Überschuss-Lager"]
    raw_catalog["spools"] = [{
        "id": 7,
        "location": "UNSORTIERT",
        "archived": False,
        "extra": {"active_tray": '"01P00T000000001_AMS_1_tray_2"'},
        "filament": {"name": "PLA Basic - Weiß"},
    }]
    plan = LocationSyncService().build_preview(
        raw_catalog,
        HelperPreferences(location_mode="printer_ams_slot", printer_aliases=TEST_ALIASES),
    )
    assert plan["missing_mappings"] == ["Workshop Printer - AMS 1"]
    assert plan["location_setting_operation"] is None
    assert plan["operations"] == []
    assert plan["can_execute"] is False
