from __future__ import annotations

from pathlib import Path

from app.models.spoolman import CapturePreviewRequest
from app.services.assignment_service import mapped_location, parse_assignment
from app.services.capture_preview_service import build_capture_preview
from app.services.helper_settings_service import HelperPreferences


def _request(variant: str = "PLA-CF") -> CapturePreviewRequest:
    return CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_name": "RPTM Test",
                "product_line": "Test PLA",
                "material": "PLA",
                "material_variant": variant,
                "finish": "Matt",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
            },
            "units": [
                {
                    "color_name": "Black",
                    "color_hex": "000000",
                    "kind": "spool",
                    "quantity": 1,
                    "carrier_type": "Bambu",
                    "location": "UNSORTIERT",
                }
            ],
        }
    )


def test_ams_alias_changes_grouped_location() -> None:
    assignment = parse_assignment('01P00T000000001_AMS_1_tray_2', aliases={'01P00T000000001': 'Workshop Printer'})
    assert assignment is not None
    assert mapped_location(
        assignment,
        mode="printer_ams",
        ams_aliases={assignment.group_key: "Filamentstation"},
    ) == "Workshop Printer - Filamentstation"


def test_helper_preferences_default_to_parent_printer_locations() -> None:
    preferences = HelperPreferences()
    assert preferences.location_mode == "printer"
    assert preferences.auto_manage_extra_fields is True
    assert preferences.ams_aliases == {}
    assert not hasattr(preferences, "location_write_enabled")
    assert not hasattr(preferences, "location_create_missing")


def test_preview_plans_append_only_extra_field_settings() -> None:
    preview = build_capture_preview(
        _request(),
        {
            "vendors": [],
            "filaments": [],
            "spools": [],
            "locations": ["UNSORTIERT"],
            "extra_fields": {"filament": [], "spool": []},
        },
        auto_manage_extra_fields=True,
    )
    field_paths = [
        operation["path"]
        for operation in preview["operations"]
        if "/field/" in operation["path"]
    ]
    assert field_paths == [
        "/api/v1/field/filament/finish",
        "/api/v1/field/filament/material_additives",
        "/api/v1/field/spool/carrier_type",
        "/api/v1/field/spool/is_refill",
        "/api/v1/field/spool/spool_form",
    ]
    assert preview["extra_field_check"]["ready_after_repair"] is True
    assert preview["settings_operations"] == 5


def test_custom_additives_use_a_text_field_without_limiting_values() -> None:
    preview = build_capture_preview(
        _request("PLA-SuperCustom"),
        {
            "vendors": [],
            "filaments": [],
            "spools": [],
            "locations": ["UNSORTIERT"],
            "extra_fields": {
                "filament": [
                    {
                        "key": "finish",
                        "name": "Oberfläche",
                        "field_type": "choice",
                        "choices": ["Normal", "Matt"],
                        "multi_choice": False,
                    },
                ],
                "spool": [
                    {"key": "is_refill", "name": "Refill", "field_type": "boolean"},
                    {
                        "key": "carrier_type",
                        "name": "Spulenträger",
                        "field_type": "choice",
                        "choices": ["Bambu"],
                        "multi_choice": False,
                    },
                ],
            },
        },
        auto_manage_extra_fields=True,
    )
    filament = next(op for op in preview["operations"] if op["path"] == "/api/v1/filament")
    assert filament["payload"]["extra"]["material_additives"] == '"SuperCustom"'
    field = next(
        operation
        for operation in preview["operations"]
        if operation["path"] == "/api/v1/field/filament/material_additives"
    )
    assert field["payload"]["field_type"] == "text"


def test_new_capture_location_is_planned_before_spool_creation() -> None:
    request = _request()
    request.units[0].location = "RPTM Testlager"
    preview = build_capture_preview(
        request,
        {
            "vendors": [],
            "filaments": [],
            "spools": [],
            "locations": ["UNSORTIERT"],
            "configured_locations": ["UNSORTIERT"],
            "extra_fields": {"filament": [], "spool": []},
        },
        auto_manage_extra_fields=True,
        create_missing_locations=True,
    )
    assert preview["missing_locations"] == ["RPTM Testlager"]
    assert preview["operations"][0]["path"] == "/api/v1/setting/locations"
    assert preview["operations"][0]["payload"] == ["RPTM Testlager", "UNSORTIERT"]
    assert any(op["path"] == "/api/v1/spool" for op in preview["operations"][1:])


def test_frontend_offers_custom_location_in_all_capture_flows() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "app/static/js/capture.js").read_text(encoding="utf-8")
    template = (root / "app/templates/index.html").read_text(encoding="utf-8")
    assert 'CUSTOM_LOCATION_VALUE = "__custom_location__"' in script
    assert 't("capture.new_location")' in script
    assert template.count("data-custom-location") >= 2
