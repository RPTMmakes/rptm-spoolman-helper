from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"


def test_spoolmansync_trays_are_treated_as_one_based() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    assert "function normalizeAmsSlot" in script
    assert "rawSlot - 1" in script
    assert "SpoolmanSync stores physical AMS trays as 1–4" in script


def test_numeric_search_is_an_exact_spool_id_search() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    assert 'search.match(/^#?(\\d+)$/)' in script
    assert "String(spool.id) === exactId" in script


def test_location_filter_groups_ams_and_printers() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    assert 'value: "assignment:ams"' in script
    assert "value: `printer:${key}`" in script
    assert 'value: `location:${location}`' in script


def test_capture_selects_have_placeholders_and_do_not_auto_scroll() -> None:
    script = (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")

    assert 't("common.please_select")' in script
    assert "scrollIntoView" not in script
    assert 'id="add-spool-carrier" name="carrier_type" required' in template
    assert 'id="add-refill-location" name="location" required' in template


def test_spoolmansync_home_assistant_links_are_discovered_read_only() -> None:
    route_source = (APP_DIR / "api" / "routes.py").read_text(encoding="utf-8")
    service_source = (APP_DIR / "services" / "supervisor_service.py").read_text(encoding="utf-8")
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")

    assert '@router.get("/home-assistant/spoolmansync"' in route_source
    assert 'client.get(' in service_source
    for method in ("client.post(", "client.patch(", "client.put(", "client.delete("):
        assert method not in service_source
    assert "hassio_api: true" in config


def test_unsorted_spools_use_spoolmansync_assignment_as_effective_location() -> None:
    script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    capture = (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")

    assert "function effectiveLocation(spool)" in script
    assert '/^(UNSORTIERT|UNSORTED)$/i' in script
    assert "effectiveLocation(spool)" in capture
    assert "const locations = [...new Set(state.snapshot?.locations || [])]" in script
    assert 'const location = String(spool.location || "UNSORTIERT").trim() || "UNSORTIERT"' in script
