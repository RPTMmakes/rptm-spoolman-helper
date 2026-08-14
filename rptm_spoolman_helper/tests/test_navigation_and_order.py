from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_deep_link_reads_outer_home_assistant_url_and_opens_spool_page() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert "window.top.location.href" in script
    assert "function publicDeepLinkRequest()" in script
    assert 'url.searchParams.get("spool")' in script
    assert 'pageExists(requestedPage) ? requestedPage : "spulen"' in script
    assert "const request = publicDeepLinkRequest();" in script
    assert 'routeTo("spulen");' in script
    assert "openSpoolDialog(spool);" in script


def test_printer_order_survives_assignment_reload() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert 'const PRINTER_ORDER_STORAGE_KEY = "rptm.printer.order";' in script
    assert "function cachePrinterOrder(order)" in script
    assert "state.locationPreferences = preferences;" in script
    assert "const liveOrder = Array.isArray(livePreferences?.printer_order)" in script
    assert "const printerOrder = liveOrder.length ? liveOrder" in script
    assert "state.catalog.location_preferences = state.locationPreferences;" in script


def test_ams_slot_actions_and_alias_copy_are_unambiguous() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    de = (ROOT / "app/locales/de.json").read_text(encoding="utf-8")
    assert '"slot-clear-button"' in script
    assert 'assignmentButtonMarkup(group, "ams", module.amsNumber, number, spool, false)' in script
    assert 't("printer.alias_only_help")' in script
    assert ".slot-clear-button" in css
    assert "Home Assistant, Entity-IDs und SpoolmanSync bleiben unverändert" in de


def test_version_is_declared() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    core = (ROOT / "app/core/config.py").read_text(encoding="utf-8")
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    assert "version: 1.0.0.1" in config
    assert 'version: str = "1.0.0.1"' in core
    assert "app.js?v=1.0.0.1" in template
