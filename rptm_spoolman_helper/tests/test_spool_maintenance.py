from __future__ import annotations

import json
from pathlib import Path

from app.models.spoolman import SpoolMaintenancePreviewRequest
from app.services.spool_maintenance_service import build_spool_maintenance_preview


def _catalog(extra=None, spool_weight=None, extra_fields=None):
    return {
        "spools": [
            {
                "id": 4,
                "initial_weight": 1000,
                "remaining_weight": 1000,
                "spool_weight": spool_weight,
                "extra": extra or {"active_tray": '"printer_AMS_1_tray_2"'},
                "filament": {
                    "id": 8,
                    "name": "PLA Black",
                    "material": "PLA",
                    "weight": 1000,
                    "color_hex": "000000",
                    "vendor": {"id": 2, "name": "Test"},
                    "extra": {},
                },
            }
        ],
        "extra_fields": {"spool": extra_fields or [], "filament": []},
    }


def test_maintenance_preview_preserves_existing_extra_fields():
    request = SpoolMaintenancePreviewRequest(
        spool_id=4,
        is_refill=False,
        carrier_type="Bambu",
        spool_weight=238,
    )
    preview = build_spool_maintenance_preview(request, _catalog())
    patch = preview["operations"][-1]
    assert patch["method"] == "PATCH"
    assert patch["path"] == "/api/v1/spool/4"
    assert patch["payload"]["spool_weight"] == 238
    assert patch["payload"]["extra"]["active_tray"] == '"printer_AMS_1_tray_2"'
    assert "is_refill" not in patch["payload"]["extra"]
    assert json.loads(patch["payload"]["extra"]["carrier_type"]) == "Bambu"
    assert preview["executed_operations"] == 0


def test_refill_maintenance_does_not_require_carrier_or_weight():
    request = SpoolMaintenancePreviewRequest(spool_id=4, is_refill=True)
    preview = build_spool_maintenance_preview(request, _catalog())
    patch = preview["operations"][-1]
    assert "spool_weight" not in patch["payload"]
    assert "carrier_type" not in patch["payload"]["extra"]
    assert json.loads(patch["payload"]["extra"]["is_refill"]) is True


def test_maintenance_frontend_shows_repair_form_and_material_variant_alignment():
    root = Path(__file__).resolve().parents[1]
    script = (root / "app/static/js/capture.js").read_text(encoding="utf-8")
    template = (root / "app/templates/index.html").read_text(encoding="utf-8")
    css = (root / "app/static/css/app.css").read_text(encoding="utf-8")
    assert "data-maintenance-panel" in script
    assert "spool.metadata.panel_title" in script
    assert "spool.metadata.hint" in script or "metadataAttentionLabel" in script
    assert "/spoolman/spool-maintenance/preview" not in script
    assert 'apiUrl("spoolman/spool-maintenance/preview")' in script
    assert 'id="capture-additive-options"' in template
    assert "material_additives" in script
    assert ".capture-variant-custom { grid-column: 2; }" in css


def test_capture_reuses_legacy_filament_subtype_instead_of_creating_duplicate_field():
    from app.models.spoolman import CapturePreviewRequest
    from app.services.capture_preview_service import build_capture_preview

    request = CapturePreviewRequest.model_validate(
        {
            "mode": "new_product_line",
            "product_line": {
                "vendor_id": 4,
                "vendor_name": "Bambu Lab",
                "product_line": "PLA-CF Test",
                "material": "PLA",
                "material_variant": "PLA-CF-HF-Test",
                "finish": "Matt",
                "density": 1.24,
                "diameter": 1.75,
                "nominal_weight": 1000,
            },
            "units": [
                {
                    "color_name": "Gippy Special",
                    "color_mode": "multi",
                    "color_hex": "808080",
                    "secondary_color_hex": "FFFFFF",
                    "multi_color_direction": "coaxial",
                    "quantity": 1,
                    "kind": "spool",
                    "carrier_type": "Bambu",
                    "core_weight": 26,
                    "location": "RPTM Testlager",
                }
            ],
        }
    )
    catalog = {
        "vendors": [{"id": 4, "name": "Bambu Lab"}],
        "filaments": [],
        "spools": [],
        "locations": ["RPTM Testlager"],
        "configured_locations": ["RPTM Testlager"],
        "extra_fields": {
            "filament": [
                {
                    "key": "filament_subtype",
                    "name": "Filament-Typ",
                    "field_type": "choice",
                    "choices": ["Normal", "PLA-CF"],
                    "multi_choice": False,
                },
                {
                    "key": "finish",
                    "name": "Oberfläche",
                    "field_type": "choice",
                    "choices": ["Normal", "Matt"],
                    "multi_choice": False,
                },
            ],
            "spool": [
                {"key": "is_refill", "name": "Refill", "field_type": "boolean"},
                {
                    "key": "carrier_type",
                    "name": "Spulenträger",
                    "field_type": "choice",
                    "choices": ["Bambu"],
                    "multi_choice": False,
                },
            ],
        },
    }
    preview = build_capture_preview(
        request,
        catalog,
        auto_manage_extra_fields=True,
        create_missing_locations=True,
    )
    filament_op = next(op for op in preview["operations"] if op["path"] == "/api/v1/filament")
    assert "material_additives" in filament_op["payload"]["extra"]
    assert "filament_subtype" not in filament_op["payload"]["extra"]
    field_op = next(
        op for op in preview["operations"]
        if op["path"] == "/api/v1/field/filament/material_additives"
    )
    assert field_op["payload"]["field_type"] == "text"
    assert not any(
        op["path"] == "/api/v1/field/filament/filament_subtype"
        for op in preview["operations"]
    )  # legacy field is preserved and never rewritten or removed


class _MaintenanceClient:
    def __init__(self, catalog):
        import copy

        self.catalog = copy.deepcopy(catalog)
        self.payloads = []

    async def get_raw_catalog(self):
        import copy

        return copy.deepcopy(self.catalog)

    async def ensure_extra_field_definitions(self, entity, definitions):
        import copy
        current = self.catalog.setdefault("extra_fields", {}).setdefault(entity, [])
        existing = {str(item.get("key") or "") for item in current}
        changed = False
        for item in definitions:
            if str(item.get("key") or "") not in existing:
                current.append(copy.deepcopy(item))
                changed = True
        return {"status": "updated"} if changed else None

    async def update_spool_metadata(self, spool_id, payload):
        import copy

        self.payloads.append(copy.deepcopy(payload))
        spool = next(item for item in self.catalog["spools"] if item["id"] == spool_id)
        # Spoolman PATCH semantics: top-level fields are partial, but extra is
        # replaced wholesale when it is included.
        for key, value in payload.items():
            spool[key] = copy.deepcopy(value)
        return copy.deepcopy(spool)


def _complete_maintenance_catalog():
    return {
        "spools": [
            {
                "id": 13,
                "location": "Schrank",
                "initial_weight": 1000,
                "remaining_weight": 850,
                "spool_weight": 185,
                "extra": {
                    "active_tray": '"P1S_AMS_1_tray_1"',
                    "tray_uuid": '"abc-123"',
                    "tag": '"RPTM-013"',
                    "is_refill": "false",
                    "carrier_type": '"Soleyin Plastik"',
                    "spool_form": '"Originalspule"',
                },
                "filament": {
                    "id": 8,
                    "name": "PLA Black",
                    "material": "PLA",
                    "weight": 1000,
                    "color_hex": "000000",
                    "vendor": {"id": 2, "name": "Test"},
                    "extra": {},
                },
            }
        ],
        "locations": ["Schrank", "Trockner"],
        "configured_locations": ["Schrank", "Trockner"],
        "extra_fields": {
            "filament": [],
            "spool": [
                {"key": "is_refill", "field_type": "boolean"},
                {
                    "key": "carrier_type",
                    "field_type": "choice",
                    "choices": ["Soleyin Plastik", "Polymaker Pappe"],
                },
                {
                    "key": "spool_form",
                    "field_type": "choice",
                    "choices": ["Originalspule", "Refill auf Träger", "Ungeöffnetes Refill", "Umgespulte Rolle"],
                },
            ],
        },
    }


def test_spool_edit_preview_is_diff_only_for_location_change():
    request = SpoolMaintenancePreviewRequest(
        spool_id=13,
        location="Trockner",
        is_refill=False,
        carrier_type="Soleyin Plastik",
        spool_weight=185,
    )
    preview = build_spool_maintenance_preview(request, _complete_maintenance_catalog())

    assert preview["operations"] == [
        {
            "method": "PATCH",
            "path": "/api/v1/spool/13",
            "payload": {"location": "Trockner"},
            "executed": False,
        }
    ]
    assert preview["spool"]["preserved_extra_keys"] == [
        "active_tray",
        "tag",
        "tray_uuid",
    ]


def test_spool_edit_copies_all_foreign_extra_fields_when_helper_metadata_changes():
    request = SpoolMaintenancePreviewRequest(
        spool_id=13,
        location="Schrank",
        is_refill=False,
        carrier_type="Polymaker Pappe",
        spool_weight=140,
    )
    preview = build_spool_maintenance_preview(request, _complete_maintenance_catalog())
    payload = preview["operations"][-1]["payload"]

    assert payload["spool_weight"] == 140
    assert payload["extra"]["active_tray"] == '"P1S_AMS_1_tray_1"'
    assert payload["extra"]["tray_uuid"] == '"abc-123"'
    assert payload["extra"]["tag"] == '"RPTM-013"'
    assert json.loads(payload["extra"]["carrier_type"]) == "Polymaker Pappe"


def test_spool_edit_execution_verifies_readback_and_preserved_extra_fields():
    import asyncio

    from app.services.spool_maintenance_service import (
        MaintenancePlanStore,
        SpoolMaintenanceService,
    )

    catalog = _complete_maintenance_catalog()
    client = _MaintenanceClient(catalog)
    service = SpoolMaintenanceService(
        client=client,
        plan_store=MaintenancePlanStore(ttl_minutes=30),
        write_enabled=lambda: True,
    )
    request = SpoolMaintenancePreviewRequest(
        spool_id=13,
        location="Trockner",
        is_refill=False,
        carrier_type="Polymaker Pappe",
        spool_weight=140,
    )
    registered = service.register_preview(
        request,
        build_spool_maintenance_preview(request, catalog),
    )

    result = asyncio.run(
        service.execute(
            registered["preview_id"],
            "WRITE_SPOOL_METADATA_TO_SPOOLMAN",
        )
    )

    assert result["readback_verified"] is True
    assert result["executed_operations"] == 1
    assert result["results"][0]["preserved_extra_keys"] == [
        "active_tray",
        "tag",
        "tray_uuid",
    ]
    assert client.payloads[0]["location"] == "Trockner"
    assert client.payloads[0]["extra"]["active_tray"] == '"P1S_AMS_1_tray_1"'


def test_spool_edit_noop_cannot_be_executed():
    from app.services.spool_maintenance_service import (
        MaintenancePlanStore,
        SpoolMaintenanceService,
    )

    catalog = _complete_maintenance_catalog()
    service = SpoolMaintenanceService(
        client=_MaintenanceClient(catalog),
        plan_store=MaintenancePlanStore(ttl_minutes=30),
        write_enabled=lambda: True,
    )
    request = SpoolMaintenancePreviewRequest(
        spool_id=13,
        location="Schrank",
        is_refill=False,
        carrier_type="Soleyin Plastik",
        spool_weight=185,
    )
    preview = build_spool_maintenance_preview(request, catalog)
    registered = service.register_preview(request, preview)

    assert preview["no_changes"] is True
    assert preview["operations"] == []
    assert registered["can_execute"] is False
