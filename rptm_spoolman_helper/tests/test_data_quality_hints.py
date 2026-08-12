from pathlib import Path
from app.services.spoolman_service import SpoolmanClient


def _spool(extra=None, spool_weight=None):
    return {
        "id": 99,
        "initial_weight": 1000,
        "remaining_weight": 1000,
        "spool_weight": spool_weight,
        "extra": extra or {},
        "filament": {
            "id": 5,
            "name": "Test PLA",
            "material": "PLA",
            "weight": 1000,
            "color_hex": "112233",
            "vendor": {"id": 2, "name": "Test"},
            "extra": {},
        },
    }


def test_legacy_spool_without_helper_metadata_only_needs_carrier_attention():
    result = SpoolmanClient.normalize_spool(_spool())
    assert result["data_quality"]["needs_attention"] is True
    assert result["data_quality"]["missing_fields"] == ["carrier_type"]
    assert result["is_refill"] is False
    assert result["is_refill_known"] is False


def test_unchecked_refill_field_with_existing_carrier_is_a_complete_regular_spool():
    result = SpoolmanClient.normalize_spool(
        _spool(extra={"carrier_type": '"Jayo Plastik"'}, spool_weight=190)
    )
    assert result["is_refill"] is False
    assert result["is_refill_known"] is False
    assert result["data_quality"] == {"needs_attention": False, "missing_fields": []}


def test_existing_carrier_is_enough_even_when_native_empty_weight_is_missing():
    result = SpoolmanClient.normalize_spool(
        _spool(extra={"carrier_type": '"Jayo Plastik"'})
    )
    assert result["data_quality"] == {"needs_attention": False, "missing_fields": []}


def test_complete_regular_spool_has_no_attention_hint():
    result = SpoolmanClient.normalize_spool(
        _spool(
            extra={"is_refill": "false", "carrier_type": '"Bambu"'},
            spool_weight=238,
        )
    )
    assert result["data_quality"] == {"needs_attention": False, "missing_fields": []}
    assert result["is_refill_known"] is True


def test_refill_does_not_require_carrier_or_empty_spool_weight():
    result = SpoolmanClient.normalize_spool(_spool(extra={"is_refill": "true"}))
    assert result["is_refill"] is True
    assert result["data_quality"] == {"needs_attention": False, "missing_fields": []}


def test_frontend_exposes_attention_badge_hint_and_filter():
    script = (Path(__file__).resolve().parents[1] / "app/static/js/app.js").read_text(encoding="utf-8")
    assert 'spool.metadata.badge' in script
    assert 'spool.metadata.hint' in script
    assert 'value="attention"' in script
    assert 'spool.data_quality?.needs_attention' in script
