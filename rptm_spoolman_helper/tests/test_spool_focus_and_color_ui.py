from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
APP = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
CSS = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_new_color_fields_match_new_capture_picker_plus_hex_pattern() -> None:
    assert 'data-add-color-picker="color_hex" type="color"' in CAPTURE
    assert 'data-add-color-field="color_hex" maxlength="7" required' in CAPTURE
    assert 'data-filament-change-primary-picker type="color"' in CAPTURE
    assert 'data-filament-change-primary maxlength="7" value="808080"' in CAPTURE
    assert 'syncColorInputPair' in CAPTURE
    assert '.filament-change-new-color .color-input-pair' in CSS


def test_archive_filter_is_visible_in_primary_spool_filter_row() -> None:
    lifecycle = APP.index('class="lifecycle-filter"')
    more = APP.index('<div class="filter-more">')
    assert lifecycle < more
    assert 'data-filter="lifecycle" value="active"' in APP
    assert 'data-lifecycle-value="active"' in APP
    assert 'data-lifecycle-value="archived"' in APP
    assert 'data-lifecycle-value="all"' in APP
    assert '"Archived" : "Archiviert"' in APP
    assert '["dashboard", "spools", "refills"].includes(scope)' in APP


def test_spool_dialog_prioritizes_physical_spool_actions() -> None:
    primary = CAPTURE.index('class="dialog-actions spool-primary-actions"')
    maintenance = CAPTURE.index('${maintenancePanelMarkup(spool)}', primary)
    management = CAPTURE.index('class="capture-extra-details spool-management-details"', maintenance)
    share = CAPTURE.index('class="spool-share-panel"', management)
    lifecycle = CAPTURE.index('${lifecyclePanelMarkup(spool)}', management)
    assert primary < maintenance < management < share < lifecycle
    assert 'Etikett, Zuweisung & Verwaltung' in CAPTURE
    assert '.spool-primary-actions' in CSS
    assert '.spool-management-stack' in CSS


def test_routine_maintenance_is_neutral_unless_metadata_needs_attention() -> None:
    assert 'spool-maintenance-panel${missing.length ? " needs-attention" : ""}' in CAPTURE
    assert '.spool-maintenance-panel.needs-attention' in CSS


def test_version_and_deeplink_contract_are_kept() -> None:
    assert '1.0.0.1' in TEMPLATE
    assert '/rptm_sm-helper/s/' in TEMPLATE
