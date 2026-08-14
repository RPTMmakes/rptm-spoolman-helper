from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
APP = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
CAPTURE = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
CSS = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")


def test_refill_addition_uses_product_line_then_color_and_can_create_new_colors() -> None:
    assert 'id="add-refill-product-line-search"' in TEMPLATE
    assert 'id="add-refill-product-line"' in TEMPLATE
    assert 'id="add-refill-color"' in TEMPLATE
    assert 'data-add-refill-new-colors' in TEMPLATE
    assert 'data-add-refill-new-product-line' in TEMPLATE
    assert 'function filterRefillProductLineSelect()' in CAPTURE
    assert 'mode === "add_refill" && document.getElementById("add-refill-color")?.value === NEW_COLOR_VALUE' in CAPTURE
    assert 'mode: "add_color"' in CAPTURE


def test_other_color_keeps_refill_context_and_physical_form() -> None:
    assert 'data-dialog-add-color-refill="${spool.is_refill ? "true" : "false"}"' in CAPTURE
    assert 'data-dialog-add-color-kind="${captureEscape(physicalKindForSpool(spool))}"' in CAPTURE
    assert 'const refillContext = addColor.dataset.dialogAddColorRefill === "true";' in CAPTURE
    assert 'refillContext ? "add-refill-panel" : "add-spool-panel"' in CAPTURE
    assert 'kind: refillContext ? addColor.dataset.dialogAddColorKind : null' in CAPTURE
    assert 'if (prefill.kind)' in CAPTURE


def test_dashboard_spools_and_refills_share_status_filter() -> None:
    assert '["dashboard", "spools", "refills"].includes(scope)' in APP
    assert 'data-lifecycle-value="active"' in APP
    assert 'data-lifecycle-value="archived"' in APP
    assert 'data-lifecycle-value="all"' in APP
    assert '.status-segmented' in CSS
    assert 'const lifecycle = value("lifecycle") || "active";' in APP


def test_refills_have_full_filter_sort_and_card_list_views() -> None:
    assert 'data-filter-scope="refills"' in TEMPLATE
    assert 'data-view-button="refills"' in TEMPLATE
    assert 'id="refill-spool-list"' in TEMPLATE
    assert 'refills: localStorage.getItem("rptm.refills.view") || "cards"' in APP
    assert 'refills: localStorage.getItem("rptm.refills.sort") || "source"' in APP
    assert 'scope === "refills" ? state.spools.filter((spool) => spool.is_refill)' in APP
    assert 'renderCollection("refill-spool-cards", "refill-spool-list", spools, state.views.refills)' in APP


def test_selected_main_tab_survives_reload_without_overriding_deeplinks() -> None:
    assert 'localStorage.setItem("rptm.activePage", target)' in APP
    assert 'const storedPage = localStorage.getItem("rptm.activePage") || "";' in APP
    assert 'deepLink?.page || window.location.hash.slice(1) || (pageExists(storedPage) ? storedPage : "dashboard")' in APP


def test_settings_hide_language_summary_but_header_switch_remains_international() -> None:
    assert 'data-language="de"' in TEMPLATE
    assert 'data-language="en"' in TEMPLATE
    assert 'assets/flags/en.svg' in TEMPLATE
    assert 'data-i18n="settings.languages"' not in TEMPLATE
    assert 'Deutsch ist aktuell aktiv' not in TEMPLATE
    flag = (ROOT / "app/static/assets/flags/en.svg").read_text(encoding="utf-8")
    assert '#012169' in flag  # UK blue
    assert '#3C3B6E' in flag  # US canton blue
    assert '#B22234' in flag  # US red stripes


def test_version_is_consistent() -> None:
    assert '1.0.0.1' in TEMPLATE
    assert '1.0.0.1' in (ROOT / "config.yaml").read_text(encoding="utf-8")
    assert 'version: str = "1.0.0.1"' in (ROOT / "app/core/config.py").read_text(encoding="utf-8")
