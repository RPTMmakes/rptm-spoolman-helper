from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
SERVICE = (ROOT / "app/services/spoolman_service.py").read_text(encoding="utf-8")
KPI_DIR = ROOT / "app/static/img/kpi"


def test_legacy_first_write_stage_is_gone_but_allowlist_remains():
    assert "FIRST_WRITE_STAGE" not in SERVICE
    assert "_validate_first_write_operation" not in SERVICE
    assert "_validate_supported_write_operation" in SERVICE
    assert 'normalized_method == "POST" and normalized_path == "spool"' in SERVICE
    assert 're.fullmatch(r"spool/\\d+", normalized_path)' in SERVICE


def test_capture_uses_internal_validated_plan_without_visible_write_gate():
    assert "isControlledCaptureCreate" in SCRIPT
    assert "supported_write_scope" in SCRIPT
    assert "firstWriteBlockedMarkup" not in SCRIPT
    assert "write_enabled" not in SCRIPT


def test_maintenance_uses_direct_save_with_supported_operation_check():
    assert "isSpoolUpdateOperation" in SCRIPT
    assert "isControlledMaintenanceOperation" in SCRIPT
    assert "data-maintenance-save" in SCRIPT
    assert "write-gate" not in SCRIPT


def test_complete_spools_keep_an_edit_button():
    assert 'localText("Spule & Bestand bearbeiten", "Edit spool & stock")' in SCRIPT
    assert 'if (!missing.length) return ""' not in SCRIPT
    assert "data-maintenance-toggle" in SCRIPT


def test_writes_are_confirmed_by_readback():
    assert "verifyCreatedSpools(result)" in SCRIPT
    assert "const reloaded = (state.spools || []).find" in SCRIPT


def test_corrected_kpi_assets_are_packaged():
    for name in ("total", "available", "refills", "low", "empty", "critical"):
        path = KPI_DIR / f"{name}.png"
        assert path.is_file()
        assert path.stat().st_size > 1000
    assert "gesamtgewicht" in SCRIPT
    assert "applyDashboardKpiImages" in SCRIPT


def test_kpi_template_uses_corrected_pngs_directly():
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    for name in ("total", "available", "refills", "low", "empty", "critical"):
        assert f"/img/kpi/{name}.png?v={{{{ version }}}}" in template
    assert "/assets/kpi-weight.svg" in template
    assert 'dashboard-kpi yellow' in template
    assert 'dashboard-kpi salmon' in template
