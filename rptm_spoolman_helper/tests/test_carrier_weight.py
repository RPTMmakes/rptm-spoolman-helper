from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")


def test_maintenance_carrier_change_recalculates_empty_weight():
    assert "function updateMaintenanceCarrierWeight(panel)" in SCRIPT
    assert "Number(preset.body_weight || 0) + Number(preset.default_core_weight || 0)" in SCRIPT
    assert "weight.value = String(total)" in SCRIPT
    assert 'event.target.closest("[data-maintenance-carrier]")' in SCRIPT
    assert "updateMaintenanceCarrierWeight(maintenanceCarrier.closest" in SCRIPT


def test_maintenance_input_changes_invalidate_stale_preview():
    assert "function clearMaintenancePreview(panel)" in SCRIPT
    assert "target.replaceChildren()" in SCRIPT
    assert "clearMaintenancePreview(panel)" in SCRIPT
