from pathlib import Path

import pytest

from app.services.spoolman_service import SpoolmanClient, SpoolmanOperationError

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
SERVICE = (ROOT / "app/services/capture_execution_service.py").read_text(encoding="utf-8")


def valid_filament_payload() -> dict:
    return {
        "name": "Test Line - Purple",
        "vendor_id": 7,
        "material": "PLA",
        "density": 1.24,
        "diameter": 1.75,
        "weight": 1000,
        "comment": "Produktlinie: Test Line",
        "extra": {"material_additives": '"', "finish": '"Normal"'},
        "color_hex": "A970FF",
    }


def test_vendor_payload_is_narrowly_validated() -> None:
    SpoolmanClient._validate_supported_write_operation("POST", "vendor", {"name": "New Vendor"})
    with pytest.raises(SpoolmanOperationError):
        SpoolmanClient._validate_supported_write_operation(
            "POST", "vendor", {"name": "New Vendor", "extra": {}},
        )


def test_filament_payload_is_narrowly_validated() -> None:
    SpoolmanClient._validate_supported_write_operation("POST", "filament", valid_filament_payload())
    invalid = valid_filament_payload()
    invalid["vendor_id"] = "$vendor.id"
    with pytest.raises(SpoolmanOperationError):
        SpoolmanClient._validate_supported_write_operation("POST", "filament", invalid)


def test_location_setting_write_is_narrowly_validated() -> None:
    SpoolmanClient._validate_supported_write_operation(
        "POST", "setting/locations", ["Schrank", "Neu"],
    )
    with pytest.raises(SpoolmanOperationError):
        SpoolmanClient._validate_supported_write_operation(
            "POST", "setting/locations", ["", "Neu"],
        )


def test_frontend_and_backend_share_the_same_creation_scope() -> None:
    assert "isControlledCaptureCreate" in SCRIPT
    assert "setting/extra_fields_filament" in SCRIPT
    assert '"/api/v1/vendor", "/api/v1/filament", "/api/v1/spool"' in SERVICE
    assert '"/api/v1/setting/extra_fields_filament"' in SERVICE
    assert "verifyCreatedMasterData(result)" in SCRIPT
    assert "verifyCaptureWrite(result)" in SCRIPT
