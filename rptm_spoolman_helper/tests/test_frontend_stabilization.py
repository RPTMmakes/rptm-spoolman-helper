from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
CAPTURE_JS = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_release_feature_layer_and_runtime_overrides_are_gone() -> None:
    assert not (ROOT / "app/static/js/features110.js").exists()
    assert not (ROOT / "app/static/css/features110.css").exists()
    assert "features110" not in TEMPLATE
    assert "release110" not in APP_JS + CAPTURE_JS + TEMPLATE
    assert "MutationObserver" not in APP_JS + CAPTURE_JS

    protected_functions = (
        "catalogCarriers",
        "carrierPreset",
        "collectLocationPreferences",
        "newColorRow",
        "newRefillColorRow",
        "existingPayload",
        "applyLabelPreset",
        "openLabelEditor",
        "saveLabelEditorSettings",
        "openSpoolDialog",
        "assignmentSpoolOptions",
        "toggleAddSpoolColorMode",
        "toggleAddRefillColorMode",
        "openInlineCapture",
        "filteredSpools",
        "loadSpoolman",
    )
    for name in protected_functions:
        assert not re.search(rf"\b{name}\s*=\s*(?:async\s+)?function\b", APP_JS + CAPTURE_JS)


def test_legacy_browser_keys_are_migrated_to_stable_keys() -> None:
    assert 'const BOOT_SESSION_STORAGE_KEY = "rptm.helper.boot.id"' in APP_JS
    assert 'const CARRIER_FILTER_STORAGE_KEY = "rptm.carriers.filter"' in APP_JS
    assert 'const CARRIER_SORT_STORAGE_KEY = "rptm.carriers.sort"' in APP_JS
    assert 'const LABEL_DRAFT_STORAGE_KEY = "rptm.label.editor.draft"' in CAPTURE_JS
    assert 'const LABEL_ZOOM_STORAGE_KEY = "rptm.label.preview.zoom"' in CAPTURE_JS
    assert "function migrateStoredValue" in APP_JS
    assert "storage.removeItem(legacyKey)" in APP_JS


def test_removed_refill_side_block_has_no_dead_counter_or_translation() -> None:
    german = (ROOT / "app/locales/de.json").read_text(encoding="utf-8")
    english = (ROOT / "app/locales/en.json").read_text(encoding="utf-8")
    combined = TEMPLATE + APP_JS + german + english

    assert "refill-count" not in combined
    assert "wechselspulen" not in combined.lower()
    assert "reusable spools with id" not in combined.lower()


def test_direct_qr_fallback_uses_the_live_port() -> None:
    assert "state.settings?.port || 8765" in APP_JS
    assert "state.settings?.port || 8766" not in APP_JS


def test_partial_new_color_state_is_built_and_serialized_directly() -> None:
    assert CAPTURE_JS.count("data-new-color-partial") >= 4
    assert "function updatePartialColorRow" in CAPTURE_JS
    assert CAPTURE_JS.count('current_weight_mode: partial ?') >= 2
    assert CAPTURE_JS.count('current_weight: partial ?') >= 2


def test_full_preference_save_preserves_independent_feature_settings() -> None:
    assert "label_template: cloneValue(current.label_template || {})" in APP_JS
    assert "carrier_overrides: cloneValue(current.carrier_overrides || {})" in APP_JS
    assert "auto_sync_external_assignments: current.auto_sync_external_assignments !== false" in APP_JS
