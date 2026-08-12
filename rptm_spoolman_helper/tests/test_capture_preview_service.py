import pytest

from app.models.spoolman import CapturePreviewRequest
from app.services.capture_preview_service import (
    CapturePreviewError,
    build_capture_preview,
)


CATALOG = {
    "vendors": [{"id": 1, "name": "Bambu Lab"}],
    "filaments": [
        {
            "id": 10,
            "name": "Basic PLA - Black",
            "material": "PLA",
            "weight": 1000,
            "color_hex": "000000",
            "vendor": {"id": 1, "name": "Bambu Lab"},
        }
    ],
    "locations": ["Schrank"],
    "spools": [],
}


def test_new_product_line_preview_never_executes_writes() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_name": "Polymaker",
                "product_line": "PolyTerra PLA",
                "material": "PLA",
                "material_variant": "Matte PLA",
                "finish": "Matt",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
            },
            "units": [
                {
                    "color_name": "Purple",
                    "color_hex": "663399",
                    "quantity": 2,
                    "kind": "spool",
                    "carrier_type": "Polymaker Pappe",
                    "core_weight": 0,
                    "location": "Schrank",
                },
                {
                    "color_name": "Blue",
                    "color_hex": "0055FF",
                    "quantity": 1,
                    "kind": "refill",
                    "location": "Schrank",
                },
            ],
        }
    )

    preview = build_capture_preview(request, CATALOG)

    assert preview["preview_only"] is True
    assert preview["write_enabled"] is False
    assert preview["executed_operations"] == 0
    assert preview["totals"] == {
        "normal_spools": 2,
        "refills": 1,
        "physical_units": 3,
        "planned_operations": 6,
    }
    assert all(operation["executed"] is False for operation in preview["operations"])


def test_bambu_spool_automatically_keeps_cardboard_core() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "add_spool",
            "units": [
                {
                    "filament_id": 10,
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "core_weight": 0,
                    "location": "Schrank",
                }
            ],
        }
    )

    preview = build_capture_preview(request, CATALOG)
    spool_payload = preview["operations"][0]["payload"]

    assert spool_payload["spool_weight"] == 238
    assert spool_payload["extra"]["carrier_type"] == '"Bambu"'


def test_refill_preview_has_no_carrier_or_spool_weight() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "add_refill",
            "units": [
                {
                    "filament_id": 10,
                    "quantity": 1,
                    "kind": "refill",
                    "location": "Schrank",
                }
            ],
        }
    )

    preview = build_capture_preview(request, CATALOG)
    payload = preview["operations"][0]["payload"]

    assert payload["extra"] == {
        "is_refill": "true",
        "spool_form": '"Ungeöffnetes Refill"',
    }
    assert "spool_weight" not in payload
    assert preview["warnings"]


def test_invalid_carrier_is_rejected_before_any_operation() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "add_spool",
            "units": [
                {
                    "filament_id": 10,
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Unbekannt",
                }
            ],
        }
    )

    with pytest.raises(CapturePreviewError):
        build_capture_preview(request, CATALOG)


def test_preview_reports_missing_required_extra_fields() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "add_spool",
            "units": [
                {
                    "filament_id": 10,
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "core_weight": 26,
                    "location": "Schrank",
                }
            ],
        }
    )

    preview = build_capture_preview(request, CATALOG)

    assert preview["extra_field_check"]["ready"] is False
    assert preview["extra_field_check"]["missing"] == {
        "spool": ["carrier_type", "is_refill", "spool_form"]
    }


def test_preview_accepts_matching_spool_extra_field_definitions() -> None:
    request = CapturePreviewRequest.model_validate(
        {
            "mode": "add_spool",
            "units": [
                {
                    "filament_id": 10,
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "core_weight": 26,
                    "location": "Schrank",
                }
            ],
        }
    )
    catalog = {
        **CATALOG,
        "extra_fields": {
            "filament": [],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {
                    "key": "carrier_type",
                    "field_type": "choice",
                    "choices": ["Bambu"],
                },
                {
                    "key": "spool_form",
                    "field_type": "choice",
                    "choices": ["Originalspule"],
                },
            ],
        },
    }

    preview = build_capture_preview(request, catalog)

    assert preview["extra_field_check"]["ready"] is True
    assert preview["extra_field_check"]["missing"] == {}
    assert preview["extra_field_check"]["invalid"] == {}
