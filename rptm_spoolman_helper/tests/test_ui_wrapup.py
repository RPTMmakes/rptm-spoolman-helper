from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def test_kpi_art_is_wrapped_and_versioned() -> None:
    template = (BASE / "app/templates/index.html").read_text(encoding="utf-8")
    assert template.count('class="kpi-art-shell') == 7
    assert 'class="kpi-status-mark">!</span>' in template
    assert 'class="kpi-status-mark">0</span>' in template
    for name in ("total", "available", "refills", "critical", "low", "empty"):
        assert f"/img/kpi/{name}.png?v=1.0.0" in template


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
    assert 'requestCapturePreview(payload)' in js
    assert 'requestCaptureExecution(preview.preview_id)' in js
    assert 'verifyCaptureWrite(result)' in js
    assert 'id="save-new-capture"' in template
    assert 'id="new-capture-preview"' not in template


def test_field_operation_label_precedes_spool_patch_label() -> None:
    js = (BASE / "app/static/js/capture.js").read_text(encoding="utf-8")
    field_pos = js.index('operation.path.includes("/setting/extra_fields_")')
    spool_pos = js.index('operation.path.includes("/spool/")')
    assert field_pos < spool_pos
