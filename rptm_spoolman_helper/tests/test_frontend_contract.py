from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1] / "app"


def test_list_view_has_no_redundant_color_column() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "<th>Farbe</th>" not in script
    assert 'data-filter="sort"' in script
    assert "function sortSpools" in script


def test_statistics_are_parked_for_native_rptm_version() -> None:
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    assert "Eigene RPTM-Statistiken folgen" in template
    assert 'id="fill-statistics"' not in template


def test_kpi_spools_are_clean_single_assets() -> None:
    assets = APP_DIR / "static" / "assets"
    for name in ("kpi-total.svg", "kpi-available.svg", "kpi-refills.svg", "kpi-critical.svg", "kpi-low.svg", "kpi-empty.svg"):
        svg = (assets / name).read_text(encoding="utf-8")
        assert 'data-asset="kpi-spool-v2"' in svg
        assert 'translate(0 68)' not in svg


def test_dashboard_uses_refills_instead_of_assigned_kpi() -> None:
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    assert 'id="metric-refills"' in template
    assert 'id="metric-assigned"' not in template
    assert "normale Spulen mit Material" in template
    assert '!spool.is_refill && spool.percent > 0' in script


def test_dark_slot_colors_use_only_an_outer_contrast_ring() -> None:
    stylesheet = (APP_DIR / "static" / "css" / "app.css").read_text(encoding="utf-8")

    assert ".slot-dot.is-occupied::after" not in stylesheet
    assert ".slot-dot.is-occupied.is-dark::after" not in stylesheet
    assert "0 0 0 2px #f4f7ff" in stylesheet


def test_printer_page_has_four_ams_slots_and_separate_external_spool() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")

    assert "inventory?.available" in script
    assert "printer.ams_units" in script
    assert "external_spools" in script
    assert "function externalSpoolPanel" in script
    assert 'id="printer-overview-count"' in template
    assert "AMS-Dashboard" in template
