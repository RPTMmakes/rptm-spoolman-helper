from __future__ import annotations

from pathlib import Path

from app.services.helper_settings_service import HelperPreferences

ROOT = Path(__file__).resolve().parents[1]


def test_ingress_qr_url_is_normalized_to_stable_helper_route() -> None:
    preferences = HelperPreferences(
        qr_base_url="http://homeassistant.local:8123/api/hassio_ingress/temporary-token"
    )
    assert preferences.qr_base_url == (
        "http://homeassistant.local:8123/local_rptm_spoolman_helper"
    )


def test_settings_api_builds_stable_public_path_not_ingress_token() -> None:
    routes = (ROOT / "app/api/routes.py").read_text(encoding="utf-8")
    assert 'public_path = f"/local_{settings.slug}"' in routes
    assert 'suggested_public_url = f"{forwarded_proto}://{forwarded_host}{public_path}"' in routes
    assert 'suggested_public_url = f"{forwarded_proto}://{forwarded_host}{ingress_path}"' not in routes


def test_settings_page_is_compact_and_location_write_back_is_explained() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert 'class="card settings-summary-card"' in template
    assert 'data-i18n="location.write_back_help"' in template
    assert '.settings-grid {' in css
    assert 'grid-template-columns: repeat(2, minmax(0, 1fr));' in css
    assert 'input.value = suggestedQrBaseUrl();' in app_js
    assert 'syncLocationWriteControls();' in app_js
