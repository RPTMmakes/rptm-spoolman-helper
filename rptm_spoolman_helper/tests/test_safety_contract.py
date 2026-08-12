from pathlib import Path

from app.core.config import settings

APP_DIR = Path(__file__).resolve().parents[1] / "app"
ROOT = APP_DIR.parent


def test_runtime_still_defaults_to_a_closed_write_gate_without_addon_env() -> None:
    assert settings.write_enabled is False
    assert settings.preview_only is True


def test_addon_configuration_exposes_explicit_write_gate() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    run_script = (ROOT / "run.sh").read_text(encoding="utf-8")

    assert "write_enabled: true" in config
    assert "write_enabled: bool" in config
    assert "RPTM_WRITE_ENABLED" in run_script


def test_spoolman_client_scopes_writes_to_master_data_spool_create_and_reviewed_patch() -> None:
    source = (APP_DIR / "services" / "spoolman_service.py").read_text(encoding="utf-8")

    assert "FIRST_WRITE_STAGE = True" in source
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
