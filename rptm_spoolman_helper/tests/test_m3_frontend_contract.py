from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[1] / "app"


def test_capture_wizard_and_existing_flows_are_present() -> None:
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")

    assert 'id="new-capture-wizard"' in template
    assert 'id="add-spool-form"' in template
    assert 'id="add-refill-form"' in template
    assert 'id="save-new-capture"' in template
    assert 'data-capture-step-button="3"' not in template
    assert 'id="new-capture-preview"' not in template
    assert "Nachkauf" in template


def test_capture_frontend_keeps_validation_internal_and_saves_in_one_user_action() -> None:
    script = (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")

    assert 'apiUrl("spoolman/capture/preview")' in script
    assert 'apiUrl("spoolman/capture/execute")' in script
    assert 'confirmation: "WRITE_TO_SPOOLMAN"' in script
    assert 'async function saveNewCapture()' in script
    assert 'async function executeCapturePayload(payload)' in script
    assert 'window.confirm' in script
    assert 'apiUrl("spoolman/create")' not in script
    assert 'apiUrl("vendor")' not in script


def test_spools_are_clickable_and_have_detail_dialog() -> None:
    app_script = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")

    assert "article.dataset.spoolId" in app_script
    assert 'id="spool-detail-dialog"' in template
    assert "data-dialog-add-spool" in (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")
