from __future__ import annotations

import re
from pathlib import Path

from app.core.config import settings
from app.core.i18n import flatten_keys, get_catalog, load_raw_catalog, resolve_language

APP_DIR = Path(__file__).resolve().parents[1] / "app"


def test_language_policy_is_german_default_english_fallback() -> None:
    assert settings.default_language == "de"
    assert settings.fallback_language == "en"
    assert settings.supported_languages == ("de", "en")
    assert resolve_language(None) == "de"
    assert resolve_language("en-US") == "en"
    assert resolve_language("fr") == "en"
    assert get_catalog("fr") == load_raw_catalog("en")


def test_catalogs_have_identical_complete_keys() -> None:
    assert flatten_keys(load_raw_catalog("de")) == flatten_keys(load_raw_catalog("en"))


def test_catalog_values_are_not_empty() -> None:
    for language in settings.supported_languages:
        stack = [load_raw_catalog(language)]
        while stack:
            current = stack.pop()
            for value in current.values():
                if isinstance(value, dict):
                    stack.append(value)
                else:
                    assert isinstance(value, str)
                    assert value.strip()


def test_all_template_and_javascript_translation_keys_exist() -> None:
    known = flatten_keys(load_raw_catalog("de"))
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    template_keys = set(re.findall(r'data-i18n(?:-title|-aria-label|-placeholder)?="([^"]+)"', template))
    script_keys: set[str] = set()
    for path in (APP_DIR / "static" / "js").glob("*.js"):
        script_keys.update(re.findall(r'\bt\(["\']([^"\']+)["\']', path.read_text(encoding="utf-8")))
    assert template_keys <= known
    assert script_keys <= known


def test_dynamic_capture_waits_for_selected_language_before_first_row() -> None:
    app_js = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    capture_js = (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")
    assert "window.RPTM_LANGUAGE_READY = true" in app_js
    assert 'new CustomEvent("rptm:language-ready")' in app_js
    assert "if (window.RPTM_LANGUAGE_READY) ensureInitialCaptureUnit()" in capture_js
    assert 'document.addEventListener("rptm:language-ready", ensureInitialCaptureUnit' in capture_js


def test_known_stored_values_are_localized_for_display() -> None:
    app_js = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    capture_js = (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")
    assert "function localizedFinish" in app_js
    assert '"Glänzend": "capture.finish_glossy"' in app_js
    assert "function localizedCarrier" in app_js
    assert "function localizedSpoolForm" in app_js
    assert "function localizedWeightSource" in app_js
    assert "visibleFilamentComment" in capture_js
    assert "localizedSpoolForm(spool.spool_form)" in capture_js
    assert "localizedWeightSource(spool.spool_weight_source)" in capture_js
