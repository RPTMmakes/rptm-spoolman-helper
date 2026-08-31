from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def test_kpi_art_is_wrapped_and_versioned() -> None:
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    assert template.count('class="kpi-art-shell') == 7
    assert 'class="kpi-status-mark">!</span>' in template
    assert 'class="kpi-status-mark">0</span>' in template
    for name in ("total", "available", "refills", "critical", "low", "empty"):
        assert f"/img/kpi/{name}.png?v={{{{ version }}}}" in template


def test_existing_filament_picker_is_searchable() -> None:
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    js = (BASE / "app/static/js/capture.js").read_text(encoding="utf-8")
    # Spool and refill capture are both grouped by product line first, then color.
    assert 'id="add-spool-product-line-search"' in template
    assert 'id="add-spool-product-line"' in template
    assert 'id="add-spool-color"' in template
    assert 'id="add-refill-product-line-search"' in template
    assert 'id="add-refill-product-line"' in template
    assert 'id="add-refill-color"' in template
    assert "function filterProductLineSelect()" in js
    assert "function fillAddSpoolColors(preferredFilamentId = null)" in js
    assert "function filterRefillProductLineSelect()" in js
    assert "function fillAddRefillColors(preferredFilamentId = null)" in js


def test_core_system_is_optional_and_collapsed() -> None:
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    assert 'data-i18n="capture.compatibility_optional"' in template
    assert 'name="core_system"' in template
    assert "core_refill_system_help" in template


def test_normal_capture_uses_one_save_action_with_backend_readback() -> None:
    js = (BASE / "app/static/js/capture.js").read_text(encoding="utf-8")
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    assert 'async function executeCapturePayload(payload)' in js
    assert 'requestCapturePlan(payload)' in js
    assert 'requestCaptureExecution(plan.preview_id)' in js
    assert 'verifyCaptureWrite(result)' in js
    assert 'id="save-new-capture"' in template
    assert 'id="new-capture-preview"' not in template


def test_no_user_facing_api_preview_tables_remain() -> None:
    js = (BASE / "app/static/js/capture.js").read_text(encoding="utf-8")
    app_js = (BASE / "app/static/js/app.js").read_text(encoding="utf-8")
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    assert "preview-operations" not in js
    assert "write-gate" not in js
    assert "preview-operations" not in app_js
    assert "write-gate" not in app_js
    assert 'id="location-sync-preview"' not in template


def test_release_ui_has_no_legacy_preview_or_write_gate_controls() -> None:
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    app_js = (BASE / "app/static/js/app.js").read_text(encoding="utf-8")
    capture_js = (BASE / "app/static/js/capture.js").read_text(encoding="utf-8")
    css = (BASE / "app/static/css/app.css").read_text(encoding="utf-8")
    de = (BASE / "app/locales/de.json").read_text(encoding="utf-8")
    en = (BASE / "app/locales/en.json").read_text(encoding="utf-8")

    for marker in (
        'id="preview-location-sync"',
        'id="preview-location-create"',
        'id="location-write-enabled"',
        'id="location-create-missing"',
        'id="location-sync-preview"',
        'id="location-create-preview"',
    ):
        assert marker not in template
    assert 'id="sync-location-now"' in template
    assert 'id="create-location"' in template

    for marker in (
        "renderLocationSyncPreview",
        "previewLocationSync",
        "renderLocationCreatePreview",
        "previewLocationCreate",
        "write_enabled",
        "preview-safety-badge",
        "write-gate",
        "not-executed",
        "clearMaintenancePreview",
    ):
        assert marker not in app_js
    assert "write_enabled" not in capture_js
    assert "write-gate" not in capture_js
    assert "preview-safety-badge" not in css
    assert "write-gate" not in css
    assert "Schreibvorgänge werden vor dem Speichern als Vorschau angezeigt" not in de
    assert "Writes are shown as a preview before saving" not in en
