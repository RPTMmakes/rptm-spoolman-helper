import asyncio
from pathlib import Path

import httpx

from app.services.helper_settings_service import HelperPreferences, LabelTemplatePreferences
from app.services.label_service import qr_matrix, render_label_svg

ROOT = Path(__file__).resolve().parents[1]


def test_branded_direct_link_is_less_dense_than_ingress_link() -> None:
    ingress = "http://192.0.2.10:8123/local_rptm_spoolman_helper/s/23"
    direct = "http://192.0.2.10:8765/rptm_sm-helper/s/23"
    assert len(qr_matrix(direct)) < len(qr_matrix(ingress))
    assert len(qr_matrix(direct)) == 29


def test_deep_link_is_recognized_from_path_not_only_query() -> None:
    main = (ROOT / "app/main.py").read_text(encoding="utf-8")
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert '@app.get("/rptm_sm-helper/s/{spool_id}"' in main
    assert 'return _render_index(request)' in main
    assert 'rptm_sm-helper\\/)?s\\/(\\d+)' in app_js


def test_long_name_wraps_before_qr_column() -> None:
    spool = {
        "id": 23,
        "filament_name": "PLA Silk - Copper Bronze Extra Long Material Name",
        "vendor_name": "Elegoo",
        "material": "PLA",
        "material_variant": "Silk",
        "remaining_weight": 851,
        "effective_location": "Trockner",
        "color_hex": "C87941",
    }
    template = LabelTemplatePreferences(width_mm=50, height_mm=30, qr_percent=42)
    svg = render_label_svg(spool, "http://192.0.2.10:8765/rptm_sm-helper/s/23", template).svg
    # The long title must be rendered as multiple fitted text elements rather than
    # one over-wide text element that gets visually hidden by the QR clip.
    assert "PLA Silk - Copper Bronze Extra Long Material Name" not in svg
    assert svg.count("font-weight:800") >= 2
    assert 'clip-path="url(#labelTextClip)"' in svg


def test_known_local_base_is_normalized_to_direct_helper_route() -> None:
    pref = HelperPreferences(qr_base_url="http://192.0.2.10:8123/local_rptm_spoolman_helper")
    assert pref.qr_base_url == "http://192.0.2.10:8765/rptm_sm-helper"


def test_legacy_dev_base_is_normalized_without_losing_compatibility() -> None:
    pref = HelperPreferences(qr_base_url="http://192.0.2.10:8123/local_rptm_spoolman_helper_dev")
    assert pref.qr_base_url == "http://192.0.2.10:8765/rptm_sm-helper"


def test_short_link_builder_converts_local_ha_route_to_direct_port(monkeypatch) -> None:
    from app.api import routes
    monkeypatch.setattr(
        routes.helper_settings_service,
        "load",
        lambda: HelperPreferences(qr_base_url="http://192.0.2.10:8123/local_rptm_spoolman_helper"),
    )
    assert routes._public_spool_short_link(23) == "http://192.0.2.10:8765/rptm_sm-helper/s/23"


def test_branded_route_serves_the_app_without_redirect() -> None:
    from app.main import app

    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/rptm_sm-helper/s/23", follow_redirects=False)

    response = asyncio.run(request())
    assert response.status_code == 200
    assert "RPTM Spoolman Helper" in response.text
