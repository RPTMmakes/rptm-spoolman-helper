from __future__ import annotations

from pathlib import Path

import pytest

from app.models.spoolman import SpoolMaintenancePreviewRequest
from app.services.spool_maintenance_service import (
    SpoolMaintenanceError,
    build_spool_maintenance_preview,
)


def _catalog() -> dict:
    return {
        "spools": [
            {
                "id": 19,
                "location": "Fila-Schrank1-R2",
                "initial_weight": 1000,
                "remaining_weight": 644,
                "spool_weight": 185,
                "extra": {
                    "active_tray": '"Test Printer - AMS - Slot 3"',
                    "is_refill": "false",
                    "carrier_type": '"Soleyin Plastik"',
                    "spool_form": '"Originalspule"',
                    "spool_weight_source": '"Gemessen"',
                },
                "filament": {
                    "id": 5,
                    "name": "PLA+ 2.0 - Schwarz",
                    "material": "PLA",
                    "weight": 1000,
                    "color_hex": "000000",
                    "vendor": {"id": 2, "name": "Deeplee"},
                    "extra": {},
                },
            }
        ],
        "locations": ["Fila-Schrank1-R2"],
        "configured_locations": ["Fila-Schrank1-R2"],
        "extra_fields": {
            "filament": [],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {"key": "carrier_type", "field_type": "choice", "choices": ["Soleyin Plastik"]},
                {"key": "spool_form", "field_type": "choice", "choices": ["Originalspule"]},
                {"key": "spool_weight_source", "field_type": "choice", "choices": ["Gemessen", "Geschätzt"]},
            ],
        },
    }


def _request(**overrides) -> SpoolMaintenancePreviewRequest:
    data = {
        "spool_id": 19,
        "location": "Fila-Schrank1-R2",
        "is_refill": False,
        "spool_form": "Originalspule",
        "carrier_type": "Soleyin Plastik",
        "spool_weight": 185,
        "spool_weight_source": "measured",
    }
    data.update(overrides)
    return SpoolMaintenancePreviewRequest(**data)


def test_remaining_weight_can_be_set_directly() -> None:
    preview = build_spool_maintenance_preview(
        _request(remaining_weight_mode="set", remaining_weight_value=500),
        _catalog(),
    )
    assert preview["operations"][-1]["payload"] == {"remaining_weight": 500.0}
    assert preview["spool"]["remaining_weight_before"] == 644
    assert preview["spool"]["remaining_weight"] == 500


def test_gross_weight_uses_current_tare() -> None:
    preview = build_spool_maintenance_preview(
        _request(remaining_weight_mode="gross", remaining_weight_value=735),
        _catalog(),
    )
    assert preview["operations"][-1]["payload"]["remaining_weight"] == 550.0


def test_usage_can_be_subtracted_and_floors_at_zero() -> None:
    preview = build_spool_maintenance_preview(
        _request(remaining_weight_mode="subtract", remaining_weight_value=700),
        _catalog(),
    )
    assert preview["operations"][-1]["payload"]["remaining_weight"] == 0.0


def test_gross_weight_below_tare_is_rejected() -> None:
    with pytest.raises(SpoolMaintenanceError) as exc:
        build_spool_maintenance_preview(
            _request(remaining_weight_mode="gross", remaining_weight_value=100),
            _catalog(),
        )
    assert exc.value.key == "error.gross_weight_below_tare"


def test_spool_dialog_wraps_long_values_and_exposes_stock_correction() -> None:
    root = Path(__file__).resolve().parents[1]
    script = (root / "app/static/js/capture.js").read_text(encoding="utf-8")
    css = (root / "app/static/css/app.css").read_text(encoding="utf-8")
    service = (root / "app/services/spoolman_service.py").read_text(encoding="utf-8")

    assert "data-maintenance-remaining-mode" in script
    assert "Restbestand direkt setzen" in script
    assert "Gesamtgewicht von der Waage" in script
    assert "Verbrauch abziehen" in script
    assert "overflow-wrap: anywhere" in css
    assert ".spool-dialog-copy { min-width: 0; max-width: 100%; overflow: hidden; }" in css
    assert '"remaining_weight"' in service
