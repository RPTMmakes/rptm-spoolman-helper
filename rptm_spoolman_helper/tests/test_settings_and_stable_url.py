from __future__ import annotations

from pathlib import Path

from app.services.helper_settings_service import HelperPreferences, HelperSettingsService

ROOT = Path(__file__).resolve().parents[1]


def test_ingress_qr_url_is_normalized_to_stable_helper_route() -> None:
    preferences = HelperPreferences(
        qr_base_url="http://homeassistant.local:8123/api/hassio_ingress/temporary-token"
    )
    assert preferences.qr_base_url == "http://homeassistant.local:8765/rptm_sm-helper"


def test_settings_api_builds_stable_public_path_not_ingress_token() -> None:
    routes = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    assert 'public_path = f"/local_{settings.slug}"' in routes
    assert 'suggested_public_url = f"{forwarded_proto}://{forwarded_host}{public_path}"' in routes
    assert 'suggested_public_url = f"{forwarded_proto}://{forwarded_host}{ingress_path}"' not in routes


def test_settings_page_explains_parent_location_sync_without_write_mode() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert 'class="card settings-summary-card"' in template
    assert 'data-i18n="location.sync_rule_help"' in template
    assert 'id="sync-location-now"' in template
    assert 'id="location-write-enabled"' not in template
    assert 'id="location-create-missing"' not in template
    assert '.settings-grid {' in css
    assert 'grid-template-columns: repeat(2, minmax(0, 1fr));' in css
    assert 'input.value = suggestedQrBaseUrl();' in app_js
    assert 'syncLocationWriteControls' not in app_js
    assert 'async function syncLocationsNow()' in app_js


def test_invalid_setting_does_not_discard_other_valid_preferences(tmp_path: Path) -> None:
    path = tmp_path / "helper-settings.json"
    path.write_text(
        """{
          "qr_base_url": "http://192.0.2.10:8765/rptm_sm-helper",
          "printer_aliases": {"01P00A": "Panda"},
          "label_template": {"width_mm": 30, "height_mm": 999, "show_vendor": false},
          "carrier_overrides": {
            "Bambu": {"body_weight": 212, "default_core_weight": 26, "status": "measured"},
            "Broken": {"body_weight": 9000, "default_core_weight": 0, "status": "measured"}
          }
        }""",
        encoding="utf-8",
    )

    preferences = HelperSettingsService(path).load()

    assert preferences.qr_base_url == "http://192.0.2.10:8765/rptm_sm-helper"
    assert preferences.printer_aliases == {"01P00A": "Panda"}
    assert preferences.label_template.width_mm == 30
    assert preferences.label_template.height_mm == 30
    assert preferences.label_template.show_vendor is False
    assert set(preferences.carrier_overrides) == {"Bambu"}
    assert preferences.carrier_overrides["Bambu"].body_weight == 212
    assert "Broken" in path.read_text(encoding="utf-8")
