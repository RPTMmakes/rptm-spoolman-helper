from pathlib import Path

from app.core.config import settings

APP_DIR = Path(__file__).resolve().parents[1] / "app"
ROOT = APP_DIR.parent


def test_legacy_runtime_write_mode_is_removed() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    run_script = (ROOT / "run.sh").read_text(encoding="utf-8")
    core = (APP_DIR / "core" / "config.py").read_text(encoding="utf-8")

    assert "write_enabled" not in config
    assert "RPTM_WRITE_ENABLED" not in run_script
    assert "write_enabled" not in core
    assert "preview_only" not in core


def test_spoolman_client_keeps_a_narrow_supported_write_allowlist() -> None:
    source = (APP_DIR / "services" / "spoolman_service.py").read_text(encoding="utf-8")

    assert "FIRST_WRITE_STAGE" not in source
    assert "_validate_supported_write_operation" in source
    assert 'normalized_method == "POST" and normalized_path == "vendor"' in source
    assert 'normalized_method == "POST" and normalized_path == "filament"' in source
    assert 'normalized_method == "POST" and normalized_path == "spool"' in source
    assert 'normalized_method == "PATCH" and re.fullmatch(r"spool/\\d+"' in source
    assert 'allowed = {"extra", "spool_weight", "remaining_weight", "location", "lot_nr", "comment", "filament_id", "archived", "price"}' in source
    assert r'normalized_method == "DELETE" and re.fullmatch(r"(?:spool|filament)/\d+"' in source
    assert '"PUT"' not in source


def test_execution_service_rejects_operations_outside_controlled_creation_chain() -> None:
    source = (APP_DIR / "services" / "capture_execution_service.py").read_text(encoding="utf-8")

    assert "_controlled_capture_operations_allowed" in source
    assert '"/api/v1/vendor", "/api/v1/filament", "/api/v1/spool"' in source
    assert '"/api/v1/setting/extra_fields_spool"' in source
    assert "preview_already_used" in source
