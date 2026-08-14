import asyncio

from app.services.spoolman_service import SpoolmanClient


def test_spoolman_api_url_is_normalized() -> None:
    client = SpoolmanClient("http://spoolman.local:7912/")

    assert (
        client._url("/health")
        == "http://spoolman.local:7912/api/v1/health"
    )


def test_normalize_spool_calculates_remaining_and_status() -> None:
    raw = {
        "id": 7,
        "used_weight": 780,
        "location": "Trockner",
        "filament": {
            "name": "PLA Black",
            "material": "PLA",
            "weight": 1000,
            "color_hex": "000000",
            "vendor": {"name": "Test"},
        },
        "extra": {
            "is_refill": "true",
            "carrier_type": "Bambu normal inkl. Pappkern",
        },
    }

    result = SpoolmanClient.normalize_spool(raw)

    assert result["remaining_weight"] == 220.0
    assert result["percent"] == 22.0
    assert result["stock_status"] == "low"
    assert result["is_refill"] is True


def test_fill_status_boundaries_are_unambiguous() -> None:
    cases = [
        (0, "empty"),
        (1, "critical"),
        (9, "critical"),
        (10, "low"),
        (24, "low"),
        (25, "medium"),
        (49, "medium"),
        (50, "good"),
        (100, "good"),
    ]

    for percent, expected in cases:
        result = SpoolmanClient.normalize_spool(
            {
                "id": percent,
                "remaining_weight": percent * 10,
                "initial_weight": 1000,
                "filament": {"weight": 1000},
            }
        )
        assert result["stock_status"] == expected


def test_extra_fields_decode_json_strings() -> None:
    result = SpoolmanClient.normalize_spool(
        {
            "id": 3,
            "remaining_weight": 500,
            "initial_weight": 1000,
            "filament": {
                "name": "PLA HS",
                "extra": {
                    "filament_subtype": '"PLA-HS"',
                    "finish": '"Matt"',
                },
            },
            "extra": {
                "is_refill": "false",
                "carrier_type": '"Deeplee Plastik"',
                "active_tray": '"01P00T000000002_AMS_1_tray_2"',
            },
        }
    )

    assert result["material_variant"] == "PLA-HS"
    assert result["finish"] == "Matt"
    assert result["carrier_type"] == "Deeplee Plastik"
    assert result["active_tray"] == "01P00T000000002_AMS_1_tray_2"
    assert result["assigned"] is True


def test_inventory_counts_ignore_real_and_virtual_slot_assignments() -> None:
    counts = SpoolmanClient.inventory_counts(
        [
            {"id": 1, "percent": 80, "is_refill": False, "assigned": True, "archived": False},
            {"id": 2, "percent": 45, "is_refill": False, "assigned": False, "archived": False},
            {"id": 3, "percent": 100, "is_refill": True, "assigned": False, "archived": False},
            {"id": 4, "percent": 0, "is_refill": False, "assigned": False, "archived": False},
            {"id": 5, "percent": 100, "is_refill": False, "assigned": False, "archived": True},
        ]
    )

    assert counts == {
        "total": 4,
        "available": 2,
        "refills": 1,
        "assigned": 1,
    }


def test_extra_field_setting_is_decoded_from_spoolman_response() -> None:
    fields = SpoolmanClient._parse_extra_field_setting(
        {
            "value": '[{"key":"is_refill","field_type":"boolean"}]',
            "is_set": True,
            "type": "array",
        }
    )

    assert fields == [{"key": "is_refill", "field_type": "boolean"}]


def test_location_setting_is_decoded_from_spoolman_response() -> None:
    locations = SpoolmanClient._parse_string_list_setting(
        {
            "value": '["Schrank", "Trockner", "Überschuss-Lager", ""]',
            "is_set": True,
            "type": "array",
        }
    )

    assert locations == ["Schrank", "Trockner", "Überschuss-Lager"]


def test_catalog_uses_configured_location_setting_and_keeps_used_locations() -> None:
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / "app/services/spoolman_service.py"
    text = source.read_text(encoding="utf-8")

    assert 'self._get(client, "setting/locations")' in text
    assert 'self._get(client, "location")' not in text
    assert 'locations.add(location)' in text


def test_update_spool_metadata_allows_explicit_location_clear(monkeypatch) -> None:
    client = SpoolmanClient()
    captured = {}

    async def fake_patch(path, payload):
        captured["path"] = path
        captured["payload"] = payload
        return {"id": 9, "location": None, "extra": {}}

    monkeypatch.setattr(client, "_patch", fake_patch)
    result = asyncio.run(client.update_spool_metadata(9, {"location": None, "extra": {"active_tray": '""'}}))
    assert captured["path"] == "spool/9"
    assert captured["payload"]["location"] is None
    assert result["location"] is None


class FakeSupervisor:
    def __init__(self) -> None:
        self.calls = 0

    async def find_spoolman(self):
        self.calls += 1
        return {"slug": "a0d7b954_spoolman", "name": "Spoolman", "version": "1"}

    async def get_addon_info(self, slug: str):
        assert slug == "a0d7b954_spoolman"
        return {"hostname": "a0d7b954-spoolman"}


def test_homeassistant_local_backend_prefers_supervisor_internal_spoolman_dns() -> None:
    supervisor = FakeSupervisor()
    client = SpoolmanClient("http://homeassistant.local:7912", supervisor=supervisor)  # type: ignore[arg-type]

    candidates = asyncio.run(client._candidate_base_urls())

    assert candidates == [
        "http://a0d7b954-spoolman:7912",
        "http://homeassistant.local:7912",
    ]
    assert supervisor.calls == 1


def test_explicit_spoolman_ip_does_not_trigger_supervisor_discovery() -> None:
    supervisor = FakeSupervisor()
    client = SpoolmanClient("http://192.168.178.73:7912", supervisor=supervisor)  # type: ignore[arg-type]

    candidates = asyncio.run(client._candidate_base_urls())

    assert candidates == ["http://192.168.178.73:7912"]
    assert supervisor.calls == 0
