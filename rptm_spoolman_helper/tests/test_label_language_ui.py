from pathlib import Path

from app.services.helper_settings_service import LabelTemplatePreferences
from app.services.label_service import render_label_svg, render_qr_svg

ROOT = Path(__file__).resolve().parents[1]


def test_uses_local_svg_flags_and_dynamic_language_catalog() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    i18n_js = (ROOT / "app/static/js/i18n.js").read_text(encoding="utf-8")
    assert "assets/flags/de.svg" in template
    assert "assets/flags/en.svg" in template
    assert (ROOT / "app/static/assets/flags/de.svg").exists()
    assert (ROOT / "app/static/assets/flags/en.svg").exists()
    assert "setRPTMI18n" in i18n_js
    assert "i18n/${lang}" in app_js
    assert "localStorage.getItem(\"rptm.language\")" in app_js


def test_compact_external_slot_and_svg_chevron() -> None:
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    assert "external-spool-empty-row" in app_js
    assert "external-spool-content is-free" not in app_js
    assert 'viewBox="0 0 20 20"' in app_js
    assert ".printer-collapse-button svg" in css


def test_qr_and_label_svg_are_local_and_printable() -> None:
    qr = render_qr_svg("http://example.local/helper?spool=23#spulen")
    assert qr.startswith("<svg")
    assert "shape-rendering=\"crispEdges\"" in qr
    assert "<rect" in qr

    label = render_label_svg(
        {
            "id": 23,
            "filament_name": "PLA Silk - Copper",
            "vendor_name": "Elegoo",
            "material": "PLA",
            "material_variant": "Silk",
            "remaining_weight": 1000,
            "effective_location": "Trockner",
            "color_hex": "C87941",
        },
        "http://example.local/helper?spool=23#spulen",
        LabelTemplatePreferences(width_mm=50, height_mm=30),
    )
    assert 'width="50mm"' in label.svg
    assert 'height="30mm"' in label.svg
    assert "PLA Silk -" in label.svg
    assert "Copper" in label.svg
    assert ">#23</text>" in label.svg
    assert "#C87941" in label.svg
    assert label.filename.endswith("50x30mm.svg")


def test_label_editor_and_mobile_width_guards_exist() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    capture = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    routes = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    assert 'id="label-editor-dialog"' in template
    assert "Etikett gestalten" in capture
    assert "helper/label-settings" in capture
    assert '/helper/spools/{spool_id}/label.svg' in routes
    assert ".detail-card-grid > div" in css
    assert "grid-template-columns: none" in css
    assert ".spool-stock-result { width: 100%" in css
