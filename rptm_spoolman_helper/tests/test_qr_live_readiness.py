from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api import routes
from app.models.spoolman import CapturePreviewRequest
from app.services.capture_preview_service import build_capture_preview
from app.services.helper_settings_service import HelperPreferences, HelperSettingsService

ROOT = Path(__file__).resolve().parents[1]


def _catalog(*, include_source: bool = False) -> dict:
    spool_fields = [
        {"key": "is_refill", "field_type": "boolean"},
        {"key": "carrier_type", "field_type": "choice", "choices": ["Bambu"]},
        {
            "key": "spool_form",
            "field_type": "choice",
            "choices": ["Originalspule", "Refill auf Träger", "Ungeöffnetes Refill", "Umgespulte Rolle"],
        },
        {"key": "core_system", "field_type": "text"},
    ]
    if include_source:
        spool_fields.append(
            {
                "key": "spool_weight_source",
                "field_type": "choice",
                "choices": ["Gemessen", "Geschätzt"],
                "multi_choice": False,
            }
        )
    return {
        "vendors": [{"id": 1, "name": "Bambu Lab"}],
        "filaments": [
            {
                "id": 17,
                "name": "PLA Basic - Black",
                "weight": 1000,
                "material": "PLA",
                "vendor": {"id": 1, "name": "Bambu Lab"},
            }
        ],
        "spools": [],
        "locations": ["UNSORTIERT"],
        "configured_locations": ["UNSORTIERT"],
        "extra_fields": {
            "filament": [
                {"key": "material_additives", "field_type": "text"},
                {"key": "finish", "field_type": "choice", "choices": ["Normal"]},
            ],
            "spool": spool_fields,
        },
    }


def _request(source: str | None) -> CapturePreviewRequest:
    unit = {
        "filament_id": 17,
        "quantity": 1,
        "kind": "original_spool",
        "carrier_type": "Bambu",
        "carrier_empty_weight": 238,
        "location": "UNSORTIERT",
    }
    if source is not None:
        unit["spool_weight_source"] = source
    return CapturePreviewRequest.model_validate({"mode": "add_spool", "units": [unit]})


def test_qr_base_url_is_normalized_and_persisted(tmp_path: Path) -> None:
    preferences = HelperPreferences(
        qr_base_url="http://homeassistant.local:8123/local_rptm_spoolman_helper/?old=1#x"
    )
    assert preferences.qr_base_url == "http://homeassistant.local:8123/local_rptm_spoolman_helper"

    service = HelperSettingsService(tmp_path / "helper-settings.json")
    import asyncio

    asyncio.run(service.save(preferences))
    assert service.load().qr_base_url == preferences.qr_base_url


def test_invalid_qr_base_url_is_rejected() -> None:
    with pytest.raises(ValueError):
        HelperPreferences(qr_base_url="homeassistant.local/helper")


def test_public_spool_link_uses_configured_helper_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        routes.helper_settings_service,
        "load",
        lambda: HelperPreferences(qr_base_url="http://192.0.2.10:8123/local_rptm_spoolman_helper"),
    )
    assert routes._public_spool_link(20) == (
        "http://192.0.2.10:8123/local_rptm_spoolman_helper?spool=20#spulen"
    )


def test_public_spool_link_requires_saved_base_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(routes.helper_settings_service, "load", lambda: HelperPreferences())
    with pytest.raises(HTTPException) as exc:
        routes._public_spool_link(20)
    assert exc.value.status_code == 409


def test_measured_tare_source_is_written_when_explicit() -> None:
    preview = build_capture_preview(_request("measured"), _catalog(include_source=True))
    spool = next(op for op in preview["operations"] if op["path"] == "/api/v1/spool")
    assert json.loads(spool["payload"]["extra"]["spool_weight_source"]) == "Gemessen"


def test_tare_source_field_is_created_only_when_used() -> None:
    preview = build_capture_preview(
        _request("estimated"),
        _catalog(include_source=False),
        auto_manage_extra_fields=True,
    )
    source_field = next(
        op for op in preview["operations"] if op["path"] == "/api/v1/field/spool/spool_weight_source"
    )
    assert source_field["payload"]["choices"] == ["Gemessen", "Geschätzt"]

    legacy_preview = build_capture_preview(_request(None), _catalog(include_source=False))
    legacy_spool = next(op for op in legacy_preview["operations"] if op["path"] == "/api/v1/spool")
    assert "spool_weight_source" not in legacy_spool["payload"]["extra"]


def test_ui_contains_qr_settings_direct_links_and_deep_link_logic() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    capture_js = (ROOT / "app/static/js/capture.js").read_text(encoding="utf-8")
    assert 'id="qr-base-url"' in template
    assert 'id="save-qr-settings"' in template
    assert 'id="add-spool-weight-source"' in template
    assert 'url.searchParams.get("spool")' in app_js
    assert "window.top.location.href" in app_js
    assert "maybeOpenDeepLinkedSpool" in app_js
    assert "/share" in capture_js
    assert "data-open-label-editor" in capture_js
    assert "/qr.svg" in capture_js
    assert "Etikett & QR-Code" in capture_js
    assert "Link kopieren" in capture_js


def test_settings_copy_matches_live_write_state_and_version() -> None:
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    assert "Schreiben &amp; Sicherheit" not in template
    assert "setting-write-mode" not in template
    assert "Etiketten &amp; Direktlinks" in template
    assert "version: 1.0.0.1" in config
    assert "1.0.0.1" in template
