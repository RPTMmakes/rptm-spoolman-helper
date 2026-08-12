from __future__ import annotations

import asyncio
import copy
from typing import Any

import pytest

from app.models.spoolman import CapturePreviewRequest
from app.services.capture_execution_service import (
    CaptureExecutionError,
    CaptureExecutionService,
    CapturePlanStore,
)
from app.services.capture_preview_service import build_capture_preview


class FakeClient:
    def __init__(self, catalog: dict[str, list[Any]], fail_entity: str | None = None) -> None:
        self.catalog = catalog
        self.fail_entity = fail_entity
        self.calls: list[tuple[str, Any]] = []
        self.next_id = 100

    async def get_raw_catalog(self) -> dict[str, Any]:
        return copy.deepcopy(self.catalog)

    async def _create(self, entity: str, payload: dict[str, Any]) -> dict[str, Any]:
        if self.fail_entity == entity:
            raise RuntimeError(f"forced {entity} failure")
        self.calls.append((entity, payload))
        self.next_id += 1
        result = {"id": self.next_id, **payload}
        if entity == "filament":
            vendor_id = payload.get("vendor_id")
            vendor = next(
                (item for item in self.catalog.get("vendors", []) if item.get("id") == vendor_id),
                {"id": vendor_id},
            )
            result["vendor"] = vendor
        return result

    async def create_vendor(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._create("vendor", payload)

    async def create_filament(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._create("filament", payload)

    async def create_spool(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._create("spool", payload)

    async def ensure_locations(self, locations: list[str]) -> dict[str, Any]:
        self.calls.append(("setting_locations", list(locations)))
        return {"status": "updated"}

    async def upsert_extra_field_definition(
        self,
        entity: str,
        key: str,
        definition: dict[str, Any],
    ) -> dict[str, Any]:
        self.calls.append((f"field_{entity}:{key}", copy.deepcopy(definition)))
        rows = self.catalog.setdefault("extra_fields", {}).setdefault(entity, [])
        rows[:] = [item for item in rows if str(item.get("key") or "") != key]
        rows.append({"key": key, "entity_type": entity, **copy.deepcopy(definition)})
        return {"status": "updated", "field": rows[-1]}


CATALOG = {
    "vendors": [{"id": 1, "name": "Bambu Lab"}],
    "filaments": [
        {
            "id": 10,
            "name": "Basic PLA - Black",
            "material": "PLA",
            "weight": 1000,
            "color_hex": "000000",
            "vendor": {"id": 1, "name": "Bambu Lab"},
        }
    ],
    "locations": ["Schrank"],
    "configured_locations": ["Schrank"],
    "spools": [],
    "extra_fields": {
        "filament": [
            {"key": "material_additives", "field_type": "text"},
            {"key": "finish", "field_type": "choice"},
        ],
        "spool": [
            {"key": "is_refill", "field_type": "boolean"},
            {"key": "carrier_type", "field_type": "choice"},
            {"key": "spool_form", "field_type": "choice"},
        ],
    },
}


def add_spool_request() -> CapturePreviewRequest:
    return CapturePreviewRequest.model_validate(
        {
            "mode": "add_spool",
            "units": [
                {
                    "filament_id": 10,
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "core_weight": 26,
                    "location": "Schrank",
                }
            ],
        }
    )


def new_line_request() -> CapturePreviewRequest:
    return CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_name": "Polymaker",
                "product_line": "PolyTerra PLA",
                "material": "PLA",
                "material_variant": "Matte PLA",
                "finish": "Matt",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
            },
            "units": [
                {
                    "color_name": "Purple",
                    "color_hex": "663399",
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Polymaker Pappe",
                    "location": "Schrank",
                }
            ],
        }
    )


def make_service(client: FakeClient, enabled: bool) -> CaptureExecutionService:
    return CaptureExecutionService(
        client=client,  # type: ignore[arg-type]
        plan_store=CapturePlanStore(ttl_minutes=30),
        write_enabled=lambda: enabled,
    )


def test_execution_is_rejected_when_write_gate_is_closed() -> None:
    client = FakeClient(CATALOG)
    service = make_service(client, False)
    request = add_spool_request()
    registered = service.register_preview(request, build_capture_preview(request, CATALOG))

    with pytest.raises(CaptureExecutionError) as exc:
        asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert exc.value.key == "error.write_disabled"
    assert client.calls == []


def test_single_use_preview_creates_one_spool() -> None:
    client = FakeClient(CATALOG)
    service = make_service(client, True)
    request = add_spool_request()
    registered = service.register_preview(request, build_capture_preview(request, CATALOG))

    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert result["executed_operations"] == 1
    assert client.calls[0][0] == "spool"
    assert client.calls[0][1]["extra"]["is_refill"] == "false"
    with pytest.raises(CaptureExecutionError) as exc:
        asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))
    assert exc.value.key == "error.preview_already_used"


def test_duplicate_vendor_and_filament_are_reused_before_post() -> None:
    existing_catalog = {
        **CATALOG,
        "vendors": [{"id": 5, "name": "Polymaker"}],
        "filaments": [
            {
                "id": 20,
                "name": "PolyTerra PLA - Purple",
                "material": "PLA",
                "weight": 1000,
                "color_hex": "663399",
                "vendor": {"id": 5, "name": "Polymaker"},
            }
        ],
    }
    client = FakeClient(existing_catalog)
    service = make_service(client, True)
    request = new_line_request()
    # Register against an older catalog so the plan originally contains vendor and filament POSTs.
    registered = service.register_preview(request, build_capture_preview(request, CATALOG))

    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert [entity for entity, _payload in client.calls] == ["spool"]
    assert result["reused_operations"] == 0
    assert result["executed_operations"] == 1


def test_execution_aborts_at_first_error_and_locks_preview() -> None:
    client = FakeClient(CATALOG, fail_entity="filament")
    service = make_service(client, True)
    request = new_line_request()
    registered = service.register_preview(request, build_capture_preview(request, CATALOG))

    with pytest.raises(CaptureExecutionError) as exc:
        asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert exc.value.key == "error.write_operation_failed"
    assert [entity for entity, _payload in client.calls] == ["vendor"]
    assert exc.value.results[0]["entity"] == "vendor"
    assert exc.value.results[0]["status"] == "created"
    with pytest.raises(CaptureExecutionError) as second:
        asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))
    assert second.value.key == "error.preview_already_used"


def test_new_vendor_filament_and_spool_are_created_in_order() -> None:
    client = FakeClient(CATALOG)
    service = make_service(client, True)
    request = new_line_request()
    registered = service.register_preview(request, build_capture_preview(request, CATALOG))

    assert registered["first_write_allowed"] is True
    assert registered["can_execute"] is True

    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert [entity for entity, _payload in client.calls] == ["vendor", "filament", "spool"]
    vendor_payload = client.calls[0][1]
    filament_payload = client.calls[1][1]
    spool_payload = client.calls[2][1]
    assert vendor_payload == {"name": "Polymaker"}
    assert filament_payload["vendor_id"] == 101
    assert spool_payload["filament_id"] == 102
    assert result["executed_operations"] == 3


def test_two_new_colors_create_two_filaments_and_two_spools() -> None:
    client = FakeClient(CATALOG)
    service = make_service(client, True)
    request = new_line_request()
    second = request.units[0].model_copy(deep=True)
    second.color_name = "Blue"
    second.color_hex = "0055FF"
    request.units.append(second)
    registered = service.register_preview(request, build_capture_preview(request, CATALOG))

    assert registered["can_execute"] is True
    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert [entity for entity, _payload in client.calls] == [
        "vendor", "filament", "spool", "filament", "spool",
    ]
    assert result["executed_operations"] == 5


def test_existing_vendor_new_filament_and_spool_are_created() -> None:
    existing_vendor_catalog = {
        **CATALOG,
        "vendors": [*CATALOG["vendors"], {"id": 5, "name": "Polymaker"}],
    }
    client = FakeClient(existing_vendor_catalog)
    service = make_service(client, True)
    request = new_line_request()
    registered = service.register_preview(
        request,
        build_capture_preview(request, existing_vendor_catalog),
    )

    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    assert [entity for entity, _payload in client.calls] == ["filament", "spool"]
    assert client.calls[0][1]["vendor_id"] == 5
    assert result["executed_operations"] == 2


def test_execution_adds_new_location_before_spool() -> None:
    client = FakeClient(CATALOG)
    service = make_service(client, True)
    request = add_spool_request()
    request.units[0].location = "RPTM Testlager"
    registered = service.register_preview(
        request,
        build_capture_preview(request, CATALOG, create_missing_locations=True),
    )

    assert registered["can_execute"] is True
    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))
    assert client.calls[0][0] == "setting_locations"
    assert client.calls[0][1] == ["RPTM Testlager", "Schrank"]
    assert client.calls[-1][0] == "spool"
    assert result["executed_operations"] >= 2


def test_missing_extra_fields_are_created_via_field_api_before_inventory() -> None:
    missing_catalog = copy.deepcopy(CATALOG)
    missing_catalog["extra_fields"] = {"filament": [], "spool": []}
    client = FakeClient(missing_catalog)
    service = make_service(client, True)
    request = new_line_request()
    preview = build_capture_preview(
        request,
        missing_catalog,
        auto_manage_extra_fields=True,
    )
    registered = service.register_preview(request, preview)

    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_TO_SPOOLMAN"))

    entities = [entity for entity, _payload in client.calls]
    assert entities[:5] == [
        "field_filament:finish",
        "field_filament:material_additives",
        "field_spool:carrier_type",
        "field_spool:is_refill",
        "field_spool:spool_form",
    ]
    assert entities[-3:] == ["vendor", "filament", "spool"]
    assert result["executed_operations"] == 8
