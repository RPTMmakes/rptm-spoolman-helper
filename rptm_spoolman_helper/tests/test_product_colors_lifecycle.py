from __future__ import annotations

from pathlib import Path

import asyncio
import copy
import json

import pytest

from app.models.spoolman import (
    CapturePreviewRequest,
    SpoolFilamentChangePreviewRequest,
    SpoolLifecyclePreviewRequest,
)
from app.services.capture_preview_service import build_capture_preview
from app.services.spool_filament_change_service import SpoolFilamentChangeService, build_spool_filament_change_preview
from app.services.spool_lifecycle_service import SpoolLifecycleError, SpoolLifecycleService, build_spool_lifecycle_preview
from app.services.spoolman_service import SpoolmanClient, SpoolmanOperationError


APP_DIR = Path(__file__).resolve().parents[1] / "app"

def catalog() -> dict:
    vendor = {"id": 1, "name": "Bambu Lab"}
    black = {
        "id": 10,
        "name": "PETG-HF - Black",
        "vendor": vendor,
        "material": "PETG",
        "density": 1.25,
        "diameter": 1.75,
        "weight": 1000,
        "article_number": "BLACK-SKU-MUST-NOT-COPY",
        "external_id": "BLACK-EXTERNAL-MUST-NOT-COPY",
        "settings_extruder_temp": 245,
        "settings_bed_temp": 70,
        "color_hex": "111111",
        "comment": "Produktlinie: PETG-HF",
        "extra": {"material_additives": json.dumps("High Flow"), "finish": json.dumps("Normal")},
    }
    red = {
        **black,
        "id": 11,
        "name": "PETG-HF - Red",
        "article_number": "RED-SKU",
        "external_id": "RED-EXTERNAL",
        "color_hex": "FF0000",
    }
    spool = {
        "id": 100,
        "filament": black,
        "initial_weight": 1000,
        "remaining_weight": 640,
        "spool_weight": 238,
        "location": "Schrank",
        "archived": False,
        "extra": {
            "is_refill": json.dumps(False),
            "carrier_type": json.dumps("Bambu"),
            "spool_form": json.dumps("Originalspule"),
            "core_system": json.dumps("Bambu"),
            "spool_weight_source": json.dumps("Gemessen"),
        },
    }
    return {
        "vendors": [vendor],
        "filaments": [black, red],
        "spools": [spool],
        "locations": ["Schrank"],
        "configured_locations": ["Schrank"],
        "extra_fields": {
            "filament": [
                {"key": "material_additives", "field_type": "text"},
                {"key": "finish", "field_type": "choice", "choices": ["Normal"]},
            ],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {"key": "carrier_type", "field_type": "choice", "choices": ["Bambu"]},
                {"key": "spool_form", "field_type": "choice", "choices": ["Originalspule"]},
                {"key": "core_system", "field_type": "text"},
                {"key": "spool_weight_source", "field_type": "choice", "choices": ["Gemessen"]},
            ],
        },
    }


def new_color_request(*units: dict) -> CapturePreviewRequest:
    return CapturePreviewRequest.model_validate({
        "mode": "add_color",
        "source_filament_id": 10,
        "units": list(units),
    })


def unit(color_name: str, color_hex: str, *, quantity: int = 1, price: float | None = None) -> dict:
    return {
        "color_name": color_name,
        "color_hex": color_hex,
        "quantity": quantity,
        "kind": "original_spool",
        "carrier_type": "Bambu",
        "core_weight": 26,
        "spool_weight_source": "measured",
        "core_system": "Bambu",
        "location": "Schrank",
        "price": price,
    }


def test_add_color_clones_product_line_but_not_color_specific_ids_and_sets_spool_price() -> None:
    preview = build_capture_preview(new_color_request(unit("White", "FFFFFF", quantity=2, price=24.99)), catalog())
    filament = next(op for op in preview["operations"] if op["path"] == "/api/v1/filament")
    spools = [op for op in preview["operations"] if op["path"] == "/api/v1/spool"]

    assert filament["payload"]["name"] == "PETG-HF - White"
    assert filament["payload"]["vendor_id"] == 1
    assert filament["payload"]["material"] == "PETG"
    assert filament["payload"]["density"] == 1.25
    assert filament["payload"]["diameter"] == 1.75
    assert filament["payload"]["weight"] == 1000
    assert filament["payload"]["settings_extruder_temp"] == 245
    assert filament["payload"]["settings_bed_temp"] == 70
    assert filament["payload"]["color_hex"] == "FFFFFF"
    assert json.loads(filament["payload"]["extra"]["material_additives"]) == "High Flow"
    assert "article_number" not in filament["payload"]
    assert "external_id" not in filament["payload"]
    assert len(spools) == 2
    assert all(op["payload"]["price"] == 24.99 for op in spools)


def test_add_color_accepts_multiple_new_colors_in_one_purchase() -> None:
    preview = build_capture_preview(
        new_color_request(
            unit("White", "FFFFFF", quantity=2, price=21.5),
            unit("Gray", "888888", quantity=1, price=22.0),
        ),
        catalog(),
    )
    filaments = [op for op in preview["operations"] if op["path"] == "/api/v1/filament"]
    spools = [op for op in preview["operations"] if op["path"] == "/api/v1/spool"]
    assert [op["payload"]["name"] for op in filaments] == ["PETG-HF - White", "PETG-HF - Gray"]
    assert [op["payload"]["price"] for op in spools] == [21.5, 21.5, 22.0]


def test_add_color_can_create_refill_without_forcing_original_spool() -> None:
    refill = unit("Red", "FF0000", quantity=1, price=19.99)
    refill.update({"kind": "refill_unopened", "carrier_type": None, "core_weight": 26})
    preview = build_capture_preview(new_color_request(refill), catalog())
    spool = next(op for op in preview["operations"] if op["path"] == "/api/v1/spool")
    assert json.loads(spool["payload"]["extra"]["is_refill"]) is True
    assert json.loads(spool["payload"]["extra"]["spool_form"]) == "Ungeöffnetes Refill"
    assert spool["payload"]["price"] == 19.99


def test_archive_preview_can_zero_remaining_stock_and_restore_is_reversible() -> None:
    raw = catalog()
    archive = build_spool_lifecycle_preview(
        SpoolLifecyclePreviewRequest(spool_id=100, action="archive", set_remaining_zero=True), raw
    )
    assert archive["operations"] == [{
        "method": "PATCH",
        "path": "/api/v1/spool/100",
        "payload": {"archived": True, "remaining_weight": 0.0},
        "executed": False,
    }]

    raw["spools"][0]["archived"] = True
    restore = build_spool_lifecycle_preview(
        SpoolLifecyclePreviewRequest(spool_id=100, action="restore"), raw
    )
    assert restore["operations"][0]["payload"] == {"archived": False}


def test_archive_and_delete_are_blocked_while_spoolmansync_assignment_is_active() -> None:
    raw = catalog()
    raw["spools"][0]["extra"]["active_tray"] = json.dumps("printer_ams_1_tray_1")
    for action in ("archive", "delete"):
        with pytest.raises(SpoolLifecycleError) as exc:
            build_spool_lifecycle_preview(SpoolLifecyclePreviewRequest(spool_id=100, action=action), raw)
        assert exc.value.key == "error.spool_lifecycle_assigned"


def test_delete_preview_is_explicit_delete_of_only_the_physical_spool() -> None:
    preview = build_spool_lifecycle_preview(SpoolLifecyclePreviewRequest(spool_id=100, action="delete"), catalog())
    assert preview["operations"] == [{
        "method": "DELETE", "path": "/api/v1/spool/100", "payload": None, "executed": False
    }]


def test_existing_color_correction_only_reassigns_spool_filament_id() -> None:
    preview = build_spool_filament_change_preview(
        SpoolFilamentChangePreviewRequest(spool_id=100, target_filament_id=11), catalog()
    )
    assert preview["operations"] == [{
        "method": "PATCH",
        "path": "/api/v1/spool/100",
        "payload": {"filament_id": 11},
        "executed": False,
    }]


def test_new_color_correction_creates_variant_then_reassigns_existing_spool() -> None:
    preview = build_spool_filament_change_preview(
        SpoolFilamentChangePreviewRequest(
            spool_id=100,
            source_filament_id=10,
            color_name="Gray",
            color_hex="888888",
        ),
        catalog(),
    )
    assert [op["method"] for op in preview["operations"]] == ["POST", "PATCH"]
    filament = preview["operations"][0]["payload"]
    assert filament["name"] == "PETG-HF - Gray"
    assert filament["settings_extruder_temp"] == 245
    assert filament["settings_bed_temp"] == 70
    assert "article_number" not in filament
    assert "external_id" not in filament
    assert preview["operations"][1]["payload"] == {"filament_id": "$filament.id"}



def test_delete_can_explicitly_remove_orphan_filament_but_never_shared_filament() -> None:
    raw = catalog()
    preview = build_spool_lifecycle_preview(
        SpoolLifecyclePreviewRequest(spool_id=100, action="delete", delete_orphan_filament=True), raw
    )
    assert [(op["method"], op["path"]) for op in preview["operations"]] == [
        ("DELETE", "/api/v1/spool/100"),
        ("DELETE", "/api/v1/filament/10"),
    ]

    raw["spools"].append({**raw["spools"][0], "id": 101})
    with pytest.raises(SpoolLifecycleError) as exc:
        build_spool_lifecycle_preview(
            SpoolLifecyclePreviewRequest(spool_id=100, action="delete", delete_orphan_filament=True), raw
        )
    assert exc.value.key == "error.filament_still_in_use"


def test_color_correction_can_cleanup_orphan_source_filament() -> None:
    preview = build_spool_filament_change_preview(
        SpoolFilamentChangePreviewRequest(
            spool_id=100, target_filament_id=11, delete_orphan_source_filament=True
        ),
        catalog(),
    )
    assert [(op["method"], op["path"]) for op in preview["operations"]] == [
        ("PATCH", "/api/v1/spool/100"),
        ("DELETE", "/api/v1/filament/10"),
    ]

def test_write_allowlist_accepts_new_reviewed_spool_actions_but_still_rejects_unrelated_fields() -> None:
    SpoolmanClient._validate_first_write_operation("PATCH", "spool/100", {"archived": True})
    SpoolmanClient._validate_first_write_operation("PATCH", "spool/100", {"filament_id": 11})
    SpoolmanClient._validate_first_write_operation("PATCH", "spool/100", {"price": 19.99})
    SpoolmanClient._validate_first_write_operation("DELETE", "spool/100", None)
    SpoolmanClient._validate_first_write_operation("DELETE", "filament/10", None)
    with pytest.raises(SpoolmanOperationError):
        SpoolmanClient._validate_first_write_operation("PATCH", "spool/100", {"registered": "nope"})
    with pytest.raises(SpoolmanOperationError):
        SpoolmanClient._validate_first_write_operation("DELETE", "vendor/1", None)



class MutableFakeClient:
    def __init__(self, raw: dict) -> None:
        self.raw = copy.deepcopy(raw)

    async def get_raw_catalog(self) -> dict:
        return copy.deepcopy(self.raw)

    async def update_spool_metadata(self, spool_id: int, payload: dict) -> dict:
        spool = next(row for row in self.raw["spools"] if int(row["id"]) == spool_id)
        if "filament_id" in payload:
            filament = next(row for row in self.raw["filaments"] if int(row["id"]) == int(payload["filament_id"]))
            spool["filament"] = copy.deepcopy(filament)
        for key, value in payload.items():
            if key != "filament_id":
                spool[key] = value
        return copy.deepcopy(spool)

    async def delete_spool(self, spool_id: int) -> dict:
        self.raw["spools"] = [row for row in self.raw["spools"] if int(row["id"]) != spool_id]
        return {"message": "Success!"}

    async def delete_filament(self, filament_id: int) -> dict:
        assert all(int((row.get("filament") or {}).get("id") or 0) != filament_id for row in self.raw["spools"])
        self.raw["filaments"] = [row for row in self.raw["filaments"] if int(row["id"]) != filament_id]
        return {"message": "Success!"}

    async def create_filament(self, payload: dict) -> dict:
        new_id = max(int(row["id"]) for row in self.raw["filaments"]) + 1
        vendor = next(row for row in self.raw["vendors"] if int(row["id"]) == int(payload["vendor_id"]))
        created = {"id": new_id, **copy.deepcopy(payload), "vendor": copy.deepcopy(vendor)}
        self.raw["filaments"].append(created)
        return copy.deepcopy(created)


def test_lifecycle_execution_deletes_spool_then_verified_orphan_filament() -> None:
    raw = catalog()
    client = MutableFakeClient(raw)
    service = SpoolLifecycleService(client=client, write_enabled=lambda: True)
    request = SpoolLifecyclePreviewRequest(spool_id=100, action="delete", delete_orphan_filament=True)
    registered = service.register_preview(request, build_spool_lifecycle_preview(request, raw))
    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_SPOOL_LIFECYCLE_TO_SPOOLMAN"))
    assert result["executed_operations"] == 2
    assert [row["id"] for row in client.raw["spools"]] == []
    assert [row["id"] for row in client.raw["filaments"]] == [11]


def test_filament_correction_execution_reassigns_then_cleans_old_orphan() -> None:
    raw = catalog()
    client = MutableFakeClient(raw)
    service = SpoolFilamentChangeService(client=client, write_enabled=lambda: True)
    request = SpoolFilamentChangePreviewRequest(
        spool_id=100, target_filament_id=11, delete_orphan_source_filament=True
    )
    registered = service.register_preview(request, build_spool_filament_change_preview(request, raw))
    result = asyncio.run(service.execute(registered["preview_id"], "WRITE_SPOOL_FILAMENT_TO_SPOOLMAN"))
    assert result["executed_operations"] == 2
    assert int(client.raw["spools"][0]["filament"]["id"]) == 11
    assert [row["id"] for row in client.raw["filaments"]] == [11]

def test_frontend_exposes_product_line_color_flow_lifecycle_and_correction() -> None:
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    capture_js = (APP_DIR / "static" / "js" / "capture.js").read_text(encoding="utf-8")
    app_js = (APP_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")

    assert 'id="add-spool-product-line"' in template
    assert 'id="add-spool-color"' in template
    assert "Produktlinie nicht vorhanden?" in template
    assert 'routeTo("neu-erfassen")' in capture_js
    assert 'const NEW_COLOR_VALUE = "__new_color__"' in capture_js
    assert 'data-dialog-add-color' in capture_js
    assert 'data-lifecycle-preview="archive"' in capture_js
    assert 'data-lifecycle-preview="delete"' in capture_js
    assert 'data-filament-change-toggle' in capture_js
    assert 'data-delete-orphan-filament' in capture_js
    assert 'data-filament-change-cleanup-source' in capture_js
    assert 'value="archived"' in app_js
    assert 'value="all"' in app_js


def test_raw_catalog_requests_archived_spools_for_restore_and_archive_filters() -> None:
    source = (APP_DIR / "services" / "spoolman_service.py").read_text(encoding="utf-8")
    assert 'self._get(client, "spool?allow_archived=true")' in source
