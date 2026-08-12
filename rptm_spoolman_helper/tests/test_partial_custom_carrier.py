from __future__ import annotations

import json

import pytest

from app.models.spoolman import CapturePreviewRequest
from app.services.capture_execution_service import CaptureExecutionService
from app.services.capture_preview_service import CapturePreviewError, build_capture_preview


def catalog(*, complete: bool = True) -> dict:
    extra_fields = {"filament": [], "spool": []}
    if complete:
        extra_fields = {
            "filament": [
                {"key": "material_additives", "field_type": "text"},
                {"key": "finish", "field_type": "choice", "choices": ["Normal"]},
            ],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {"key": "carrier_type", "field_type": "choice", "choices": ["Bambu"]},
                {
                    "key": "spool_form",
                    "field_type": "choice",
                    "choices": ["Originalspule", "Refill auf Träger", "Ungeöffnetes Refill", "Umgespulte Rolle"],
                },
                {"key": "core_system", "field_type": "text"},
            ],
        }
    return {
        "vendors": [],
        "filaments": [],
        "spools": [],
        "locations": ["UNSORTIERT"],
        "configured_locations": ["UNSORTIERT"],
        "extra_fields": extra_fields,
    }


def request(*, mode: str = "gross", current: float = 733.0, quantity: int = 1) -> CapturePreviewRequest:
    return CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_name": "Creality",
                "product_line": "Hyper PLA",
                "material": "PLA",
                "material_additives": ["High Speed"],
                "finish": "Normal",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
            },
            "units": [
                {
                    "color_name": "White",
                    "color_hex": "F8FCFB",
                    "quantity": quantity,
                    "kind": "original_spool",
                    "carrier_type": "Creality Pappe",
                    "carrier_empty_weight": 133,
                    "location": "UNSORTIERT",
                    "current_weight_mode": mode,
                    "current_weight": current,
                }
            ],
        }
    )


def test_custom_carrier_and_gross_weight_keep_nominal_but_set_real_remaining() -> None:
    preview = build_capture_preview(request(), catalog())
    spool = next(op for op in preview["operations"] if op["path"] == "/api/v1/spool")
    assert spool["payload"]["initial_weight"] == 1000
    assert spool["payload"]["remaining_weight"] == 600
    assert spool["payload"]["spool_weight"] == 133
    assert json.loads(spool["payload"]["extra"]["carrier_type"]) == "Creality Pappe"
    assert preview["units"][0]["remaining_weight"] == 600


def test_custom_carrier_choice_is_appended_when_extra_field_management_is_confirmed() -> None:
    preview = build_capture_preview(request(mode="filament", current=600), catalog(), auto_manage_extra_fields=True)
    carrier = next(
        op for op in preview["operations"]
        if op["path"] == "/api/v1/field/spool/carrier_type"
    )
    assert "Creality Pappe" in carrier["payload"]["choices"]
    assert preview["extra_field_check"]["ready_after_repair"] is True
    assert CaptureExecutionService._controlled_capture_operations_allowed(preview) is True


def test_partial_spool_must_be_captured_as_one_physical_unit() -> None:
    with pytest.raises(CapturePreviewError) as exc:
        build_capture_preview(request(mode="filament", current=600, quantity=2), catalog())
    assert exc.value.key == "error.partial_quantity_one"


def test_gross_weight_below_tare_is_rejected() -> None:
    with pytest.raises(CapturePreviewError) as exc:
        build_capture_preview(request(mode="gross", current=100), catalog())
    assert exc.value.key == "error.current_weight_below_tare"


def test_frontend_exposes_partial_spool_custom_carrier_and_direct_field_setup() -> None:
    from pathlib import Path

    root = Path(__file__).parents[1]
    script = (root / "app/static/js/capture.js").read_text(encoding="utf-8")
    template = (root / "app/templates/index.html").read_text(encoding="utf-8")
    css = (root / "app/static/css/app.css").read_text(encoding="utf-8")
    assert "CUSTOM_CARRIER_VALUE" in script
    assert "executeCapturePayload" in script
    assert "save-new-capture" in template
    assert 'current_weight_mode' in script
    assert 'data-existing-partial-toggle' in template
    assert '#FF477C' in css
    assert '#FF5D70' in css


def test_custom_carrier_is_discovered_from_existing_spool_without_local_inventory_db() -> None:
    from pathlib import Path

    # The catalog remains derived from Spoolman choices and actual spool data;
    # no separate Helper inventory is introduced for custom carriers.
    source = (Path(__file__).parents[1] / "app/services/spoolman_service.py").read_text(encoding="utf-8")
    assert "observed_carrier_weights" in source
    assert '"status": "observed"' in source
