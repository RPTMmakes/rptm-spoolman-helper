from pathlib import Path

from app.services.helper_settings_service import LabelTemplatePreferences
from app.services.label_service import render_label_svg, qr_matrix

ROOT = Path(__file__).resolve().parents[1]


def test_spool_summary_cards_have_real_vertical_spacing() -> None:
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    assert "/* UI refinement */" in css
    assert ".detail-card-grid > div" in css
    assert "min-height: 68px" in css
    assert "gap: 8px" in css
    assert ".detail-card-grid dd" in css
    assert "line-height: 1.35" in css
    assert ".spool-stock-result" in css
    assert "align-items: center" in css


def test_label_editor_can_hide_name_and_scale_title_and_body() -> None:
    capture = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
    settings = (ROOT / "app/services/helper_settings_service.py").read_text(encoding="utf-8")
    assert 'name="show_name"' in capture
    assert 'name="font_scale"' in capture
    assert 'name="title_scale"' in capture
    assert "show_name: bool = True" in settings
    assert "title_scale: int" in settings

    spool = {
        "id": 23,
        "filament_name": "PLA Silk - Copper with a deliberately long name",
        "vendor_name": "Elegoo",
        "material": "PLA",
        "material_variant": "Silk",
        "remaining_weight": 851,
        "effective_location": "Trockner",
        "color_hex": "C87941",
    }
    template = LabelTemplatePreferences(
        width_mm=30,
        height_mm=20,
        qr_percent=58,
        font_scale=88,
        title_scale=88,
        show_name=False,
    )
    rendered = render_label_svg(spool, "http://ha.local/local_rptm_spoolman_helper/s/23", template)
    assert "PLA Silk - Copper" not in rendered.svg
    assert ">#23</text>" in rendered.svg
    assert 'clip-path="url(#labelTextClip)"' in rendered.svg


def test_short_qr_target_reduces_matrix_density_vs_old_deep_link() -> None:
    old = "http://192.0.2.10:8123/local_rptm_spoolman_helper?spool=23#spulen"
    short = "http://192.0.2.10:8765/rptm_sm-helper/s/23"
    assert len(qr_matrix(short)) < len(qr_matrix(old))

    routes = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    main = (ROOT / "app/main.py").read_text(encoding="utf-8")
    assert 'f"/rptm_sm-helper/s/{spool_id}"' in routes
    assert '@app.get("/s/{spool_id}"' in main
    assert '@app.get("/rptm_sm-helper/s/{spool_id}"' in main


def test_language_is_a_real_dropdown_and_header_does_not_clip_it() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")

    assert 'data-language-label>Deutsch</span>' in template
    assert 'data-language="de"' in template
    assert 'data-language="en"' in template
    assert "assets/flags/de.svg" in template
    assert "assets/flags/en.svg" in template
    assert 'label.textContent = lang === "en" ? "English" : "Deutsch"' in app_js
    assert 'menu.hidden = !menu.hidden' in app_js
    assert "overflow: visible" in css
    assert ".language-switch-menu { z-index: 120; }" in css


def test_label_preview_size_is_kept_clear_of_close_button() -> None:
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    assert ".label-preview-head { padding-right: 68px !important; }" in css
    assert "[data-label-size-readout]" in css
