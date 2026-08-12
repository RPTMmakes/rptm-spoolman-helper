from __future__ import annotations

import json

from app.models.spoolman import CapturePreviewRequest
from app.services.capture_preview_service import build_capture_preview, extra_field_requirements
from app.services.spoolman_service import SpoolmanClient


def catalog(*, complete: bool = True) -> dict:
    extra_fields = {"filament": [], "spool": []}
    if complete:
        extra_fields = {
            "filament": [
                {"key": "material_additives", "field_type": "text"},
                {"key": "finish", "field_type": "choice", "choices": ["Normal", "Matt"]},
            ],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {"key": "carrier_type", "field_type": "choice", "choices": ["Bambu-Engineering"]},
                {
                    "key": "spool_form",
                    "field_type": "choice",
                    "choices": ["Originalspule", "Refill auf Träger", "Ungeöffnetes Refill", "Umgespulte Rolle"],
                },
                {"key": "core_system", "field_type": "text"},
            ],
        }
    return {
        "vendors": [{"id": 1, "name": "Polymaker"}],
        "filaments": [],
        "spools": [],
        "locations": ["UNSORTIERT"],
        "configured_locations": ["UNSORTIERT"],
        "extra_fields": extra_fields,
    }


def request(kind: str = "respooled") -> CapturePreviewRequest:
    return CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_id": 1,
                "vendor_name": "Polymaker",
                "product_line": "Fiberon HT-GF",
                "material": "PLA",
                "material_additives": ["High Temperature", "Glass Fiber", "HT-Pro"],
                "finish": "Matt",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
                "article_number": "PM-HTGF-01",
                "settings_extruder_temp": 230,
                "settings_bed_temp": 60,
                "external_id": "external-test-id",
                "comment": "Filamenthinweis",
            },
            "units": [
                {
                    "color_name": "Black",
                    "color_hex": "111111",
                    "kind": kind,
                    "carrier_type": "Bambu-Engineering" if kind != "refill_unopened" else None,
                    "core_weight": 26,
                    "core_system": "Bambu-kompatibel",
                    "location": "UNSORTIERT",
                    "lot_nr": "LOT-2026-08",
                    "comment": "Spulenhinweis",
                }
            ],
        }
    )


def test_multiple_written_out_and_custom_additives_are_stored_together() -> None:
    preview = build_capture_preview(request(), catalog())
    filament = next(op for op in preview["operations"] if op["path"] == "/api/v1/filament")
    assert json.loads(filament["payload"]["extra"]["material_additives"]) == (
        "High Temperature, Glass Fiber, HT-Pro"
    )
    assert filament["payload"]["article_number"] == "PM-HTGF-01"
    assert filament["payload"]["settings_extruder_temp"] == 230
    assert filament["payload"]["settings_bed_temp"] == 60
    assert filament["payload"]["external_id"] == "external-test-id"
    assert filament["payload"]["comment"] == "Produktlinie: Fiberon HT-GF\nFilamenthinweis"


def test_respooled_roll_separates_vendor_filament_from_current_carrier() -> None:
    preview = build_capture_preview(request("respooled"), catalog())
    spool = next(op for op in preview["operations"] if op["path"] == "/api/v1/spool")
    extra = spool["payload"]["extra"]
    assert json.loads(extra["is_refill"]) is True
    assert json.loads(extra["spool_form"]) == "Umgespulte Rolle"
    assert json.loads(extra["carrier_type"]) == "Bambu-Engineering"
    assert json.loads(extra["core_system"]) == "Bambu-kompatibel"
    assert spool["payload"]["spool_weight"] == 246
    assert spool["payload"]["lot_nr"] == "LOT-2026-08"
    assert spool["payload"]["comment"] == "Spulenhinweis"


def test_unopened_refill_has_no_current_carrier_but_keeps_core_system() -> None:
    preview = build_capture_preview(request("refill_unopened"), catalog())
    spool = next(op for op in preview["operations"] if op["path"] == "/api/v1/spool")
    extra = spool["payload"]["extra"]
    assert json.loads(extra["is_refill"]) is True
    assert json.loads(extra["spool_form"]) == "Ungeöffnetes Refill"
    assert "carrier_type" not in extra
    assert json.loads(extra["core_system"]) == "Bambu-kompatibel"
    assert spool["payload"]["spool_weight"] == 26


def test_required_field_check_detects_new_model_without_modifying_existing_fields() -> None:
    raw = catalog(complete=False)
    raw["extra_fields"]["spool"] = [{"key": "tag", "field_type": "text"}]
    result = extra_field_requirements(raw)
    assert result["ready"] is False
    assert "material_additives" in result["missing"]["filament"]
    assert "spool_form" in result["missing"]["spool"]
    assert "core_system" in result["missing"]["spool"]
    # The returned setup definitions are additive; existing foreign fields are not rewritten here.
    assert all(item["key"] != "tag" for item in result["definitions"]["spool"])


def test_legacy_ht_pro_keeps_the_unknown_pro_part() -> None:
    normalized = SpoolmanClient.normalize_spool(
        {
            "id": 1,
            "initial_weight": 1000,
            "remaining_weight": 1000,
            "filament": {
                "material": "PLA",
                "extra": {"filament_subtype": '"PLA-HT-Pro"'},
            },
            "extra": {},
        }
    )
    assert normalized["material_variant"] == "PLA-HT-Pro"
    assert normalized["material_additives"] == "High Temperature, Pro"
