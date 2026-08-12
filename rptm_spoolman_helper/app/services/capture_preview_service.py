"""Build a validated, human-readable Spoolman write preview.

This module deliberately contains no HTTP client and therefore cannot write to
Spoolman. It only translates a draft into operations. Execution is handled by a
separate, explicitly gated service.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.models.spoolman import CapturePreviewRequest, CaptureUnitDraft


CARRIER_PRESETS: dict[str, dict[str, Any]] = {
    "Bambu": {"body_weight": 212, "default_core_weight": 26, "status": "measured"},
    "Bambu-Engineering": {"body_weight": 220, "default_core_weight": 26, "status": "measured"},
    "Deeplee Pappe": {"body_weight": 133, "default_core_weight": 0, "status": "measured"},
    "Deeplee Plastik": {"body_weight": 119, "default_core_weight": 0, "status": "measured"},
    "Elegoo Pappe": {"body_weight": 150, "default_core_weight": 0, "status": "estimated"},
    "Elegoo Plastik": {"body_weight": 200, "default_core_weight": 0, "status": "estimated"},
    "Soleyin Plastik": {"body_weight": 185, "default_core_weight": 0, "status": "measured"},
    "Polymaker Pappe": {"body_weight": 140, "default_core_weight": 0, "status": "measured"},
}

MATERIAL_OPTIONS = ["PLA", "PETG", "ASA", "ABS", "TPU", "PA", "PC"]
TECHNICAL_ADDITIVES = [
    "High Speed",
    "High Flow",
    "High Temperature",
    "Carbon Fiber",
    "Glass Fiber",
    "Flame Retardant",
    "ESD",
    "Impact Modified",
    "Lightweight",
]
# Compatibility exports for older frontend/tests. New records no longer encode
# the base material into the additive value.
MATERIAL_VARIANTS = list(TECHNICAL_ADDITIVES)
MATERIAL_VARIANT_GROUPS: dict[str, list[str]] = {
    material: list(TECHNICAL_ADDITIVES) for material in MATERIAL_OPTIONS
}
FINISH_OPTIONS = [
    "Normal", "Matt", "Silk", "Glänzend", "Transparent", "Glow",
    "Wood", "Marble", "Metallic", "Dual-Colour", "Special",
]

SPOOL_FORMS: dict[str, dict[str, Any]] = {
    "original_spool": {
        "label": "Originalspule",
        "is_refill": False,
        "carrier_required": True,
    },
    "refill_mounted": {
        "label": "Refill auf Träger",
        "is_refill": True,
        "carrier_required": True,
    },
    "refill_unopened": {
        "label": "Ungeöffnetes Refill",
        "is_refill": True,
        "carrier_required": False,
    },
    "respooled": {
        "label": "Umgespulte Rolle",
        "is_refill": True,
        "carrier_required": True,
    },
}

SPOOL_WEIGHT_SOURCES = {
    "measured": "Gemessen",
    "estimated": "Geschätzt",
}

LEGACY_ADDITIVE_MAP = {
    "HS": "High Speed",
    "HF": "High Flow",
    "HT": "High Temperature",
    "CF": "Carbon Fiber",
    "GF": "Glass Fiber",
}


class CapturePreviewError(ValueError):
    """Raised with a stable translation key and optional parameters."""

    def __init__(self, key: str, **params: Any) -> None:
        self.key = key
        self.params = params
        super().__init__(key)

    def as_detail(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _normalized_unit_kind(kind: str) -> str:
    """Map legacy capture values onto the explicit physical spool forms."""
    return {
        "spool": "original_spool",
        "refill": "refill_unopened",
    }.get(str(kind or ""), str(kind or ""))


def _spool_form(kind: str) -> dict[str, Any]:
    normalized = _normalized_unit_kind(kind)
    form = SPOOL_FORMS.get(normalized)
    if form is None:
        raise CapturePreviewError("error.invalid_spool_form")
    return {"key": normalized, **form}


def _clean_additives(values: list[str], legacy_value: str = "") -> list[str]:
    """Return unique, freely chosen technical additives with legacy expansion."""
    rows = [str(value or "").strip() for value in values]
    legacy = str(legacy_value or "").strip()
    if not rows and legacy and legacy.casefold() not in {"normal", "none", "ohne"}:
        # Expand common old values such as PLA-HT-GF or PETG-HF. Unknown text
        # remains valid so no manufacturer-specific designation is lost.
        tokens = [part for part in re.split(r"[-+_/ ]+", legacy) if part]
        base_materials = {value.upper() for value in MATERIAL_OPTIONS}
        expanded: list[str] = []
        for token in tokens:
            upper = token.upper()
            if upper in base_materials:
                continue
            expanded.append(LEGACY_ADDITIVE_MAP.get(upper, token))
        rows = expanded or [legacy]
    result: list[str] = []
    seen: set[str] = set()
    for value in rows:
        if not value:
            continue
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result[:20]


def _clean_hex(value: Any) -> str:
    color = re.sub(r"[^0-9A-Fa-f]", "", _clean_text(value))[:6].upper()
    if len(color) != 6:
        raise CapturePreviewError("error.invalid_hex")
    return color


def _vendor_by_id(catalog: dict[str, list[Any]], vendor_id: int | None) -> dict[str, Any] | None:
    if vendor_id is None:
        return None
    return next(
        (item for item in catalog.get("vendors", []) if isinstance(item, dict) and item.get("id") == vendor_id),
        None,
    )


def _filament_by_id(catalog: dict[str, list[Any]], filament_id: int | None) -> dict[str, Any] | None:
    if filament_id is None:
        return None
    return next(
        (item for item in catalog.get("filaments", []) if isinstance(item, dict) and item.get("id") == filament_id),
        None,
    )


def _decoded_extra_value(extra: dict[str, Any], *keys: str) -> Any:
    """Read a Spoolman extra field regardless of JSON-string/raw representation."""
    for key in keys:
        if key not in extra:
            continue
        value = extra.get(key)
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return value
    return None


def _product_line_from_filament(filament: dict[str, Any]) -> str:
    comment = _clean_text(filament.get("comment"))
    match = re.search(r"Produktlinie:\s*(.+)", comment, re.IGNORECASE)
    if match:
        return match.group(1).splitlines()[0].strip()
    name = _clean_text(filament.get("name"))
    return name.rsplit(" - ", 1)[0].strip() if " - " in name else name


def _existing_vendor(catalog: dict[str, list[Any]], name: str) -> dict[str, Any] | None:
    normalized = name.casefold()
    return next(
        (
            item
            for item in catalog.get("vendors", [])
            if isinstance(item, dict) and _clean_text(item.get("name")).casefold() == normalized
        ),
        None,
    )


def _existing_filament(
    catalog: dict[str, list[Any]],
    *,
    vendor_id: int | None,
    name: str,
    color_hex: str,
    multi_color_hexes: list[str] | None = None,
    multi_color_direction: str | None = None,
) -> dict[str, Any] | None:
    wanted_name = name.casefold()
    wanted_color = color_hex.casefold()
    wanted_multi = [value.casefold() for value in (multi_color_hexes or [])]
    for item in catalog.get("filaments", []):
        if not isinstance(item, dict):
            continue
        vendor = item.get("vendor") or {}
        if vendor_id is not None and vendor.get("id") != vendor_id:
            continue
        if _clean_text(item.get("name")).casefold() != wanted_name:
            continue
        current_color = re.sub(r"[^0-9A-Fa-f]", "", _clean_text(item.get("color_hex")))[:6].casefold()
        current_multi = [
            re.sub(r"[^0-9A-Fa-f]", "", value)[:6].casefold()
            for value in _clean_text(item.get("multi_color_hexes")).split(",")
            if value.strip()
        ]
        if wanted_multi:
            if current_multi == wanted_multi and _clean_text(item.get("multi_color_direction")) == _clean_text(multi_color_direction):
                return item
        elif current_color == wanted_color and not current_multi:
            return item
    return None


def _filament_multi_colors(filament: dict[str, Any]) -> list[str]:
    raw = filament.get("multi_color_hexes")
    values = raw if isinstance(raw, list) else str(raw or "").split(",")
    return [_clean_hex(value) for value in values if str(value).strip()]


def _unit_colors(unit: CaptureUnitDraft) -> tuple[str, list[str], str | None]:
    primary = _clean_hex(unit.color_hex)
    if unit.color_mode != "multi":
        return primary, [], None
    secondary = _clean_hex(unit.secondary_color_hex)
    if primary == secondary:
        raise CapturePreviewError("error.multi_colors_equal")
    direction = _clean_text(unit.multi_color_direction)
    if direction not in {"coaxial", "longitudinal"}:
        raise CapturePreviewError("error.multi_direction_missing")
    return primary, [primary, secondary], direction


def _unit_carrier(unit: CaptureUnitDraft) -> tuple[float | None, dict[str, Any] | None]:
    form = _spool_form(unit.kind)
    core_weight = float(unit.core_weight)
    explicit_empty_weight = float(unit.carrier_empty_weight or 0)
    if not form["carrier_required"]:
        # An unopened refill has no reusable spool body yet. Its cardboard or
        # plastic core is nevertheless part of the physical tare and may be
        # entered independently from any brand-specific carrier.
        if core_weight <= 0:
            return None, None
        return core_weight, {
            "name": None,
            "body_weight": 0,
            "core_weight": core_weight,
            "empty_weight": core_weight,
            "status": unit.spool_weight_source or "measured",
        }
    carrier_name = _clean_text(unit.carrier_type)
    if not carrier_name:
        raise CapturePreviewError("error.invalid_carrier")
    preset = CARRIER_PRESETS.get(carrier_name)
    if preset is None:
        if explicit_empty_weight <= 0:
            raise CapturePreviewError("error.custom_carrier_weight_missing", carrier=carrier_name)
        return explicit_empty_weight, {
            "name": carrier_name,
            "body_weight": max(0, explicit_empty_weight - core_weight),
            "core_weight": core_weight,
            "empty_weight": explicit_empty_weight,
            "status": unit.spool_weight_source or "measured",
            "custom": True,
        }
    # Every carrier preset may define a compatible default core. This is no
    # longer a Bambu-only rule; users can overwrite the value for other systems.
    if core_weight <= 0 and float(preset.get("default_core_weight") or 0) > 0:
        core_weight = float(preset["default_core_weight"])
    calculated = float(preset["body_weight"]) + core_weight
    empty_weight = explicit_empty_weight if explicit_empty_weight > 0 else calculated
    return empty_weight, {
        "name": carrier_name,
        "body_weight": preset["body_weight"],
        "core_weight": core_weight,
        "empty_weight": empty_weight,
        "status": unit.spool_weight_source or ("measured" if explicit_empty_weight > 0 and explicit_empty_weight != calculated else preset["status"]),
        "custom": False,
    }


def _remaining_weight(
    unit: CaptureUnitDraft,
    *,
    nominal_weight: float,
    empty_weight: float | None,
) -> float:
    mode = str(unit.current_weight_mode or "full")
    if mode == "full":
        return float(nominal_weight)
    if unit.quantity != 1:
        raise CapturePreviewError("error.partial_quantity_one")
    if unit.current_weight is None:
        raise CapturePreviewError("error.current_weight_missing")
    entered = float(unit.current_weight)
    if mode == "filament":
        remaining = entered
    elif mode == "gross":
        if empty_weight is None:
            raise CapturePreviewError("error.gross_weight_requires_tare")
        remaining = entered - float(empty_weight)
    else:
        raise CapturePreviewError("error.invalid_current_weight_mode")
    if remaining < 0:
        raise CapturePreviewError("error.current_weight_below_tare")
    if remaining > float(nominal_weight):
        raise CapturePreviewError(
            "error.current_weight_above_nominal",
            remaining=round(remaining, 3),
            nominal=round(float(nominal_weight), 3),
        )
    return round(remaining, 3)


def _spool_operations(
    unit: CaptureUnitDraft,
    *,
    filament_id: int | str,
    nominal_weight: float,
    is_refill_key: str = "is_refill",
    carrier_type_key: str = "carrier_type",
    spool_form_key: str = "spool_form",
    spool_weight_source_key: str = "spool_weight_source",
    core_system_key: str = "core_system",
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    form = _spool_form(unit.kind)
    empty_weight, carrier = _unit_carrier(unit)
    remaining_weight = _remaining_weight(
        unit,
        nominal_weight=nominal_weight,
        empty_weight=empty_weight,
    )
    operations: list[dict[str, Any]] = []
    for index in range(unit.quantity):
        payload: dict[str, Any] = {
            "filament_id": filament_id,
            "initial_weight": nominal_weight,
            "remaining_weight": remaining_weight,
            "location": _clean_text(unit.location) or "UNSORTIERT",
            "archived": False,
            "extra": {
                is_refill_key: json.dumps(bool(form["is_refill"])),
                spool_form_key: json.dumps(form["label"], ensure_ascii=False),
            },
        }
        if unit.price is not None:
            payload["price"] = unit.price
        if unit.lot_nr:
            payload["lot_nr"] = _clean_text(unit.lot_nr)
        if unit.comment:
            payload["comment"] = _clean_text(unit.comment)
        if empty_weight is not None:
            payload["spool_weight"] = empty_weight
        if carrier is not None and carrier.get("name"):
            payload["extra"][carrier_type_key] = json.dumps(carrier["name"], ensure_ascii=False)
        if empty_weight is not None and unit.spool_weight_source:
            source_key = str(unit.spool_weight_source)
            payload["extra"][spool_weight_source_key] = json.dumps(
                SPOOL_WEIGHT_SOURCES[source_key], ensure_ascii=False
            )
        if _clean_text(unit.core_system):
            payload["extra"][core_system_key] = json.dumps(_clean_text(unit.core_system), ensure_ascii=False)
        operations.append({
            "order": index + 1,
            "method": "POST",
            "path": "/api/v1/spool",
            "payload": payload,
            "executed": False,
        })
    return operations, carrier



EXTRA_FIELD_BLUEPRINTS: dict[str, dict[str, dict[str, Any]]] = {
    "filament": {
        "material_additives": {
            "key": "material_additives",
            "name": "Technische Zusätze",
            "field_type": "text",
            "order": 10,
        },
        "finish": {
            "key": "finish",
            "name": "Oberfläche",
            "field_type": "choice",
            "choices": list(FINISH_OPTIONS),
            "multi_choice": False,
            "order": 20,
        },
    },
    "spool": {
        "is_refill": {
            "key": "is_refill",
            "name": "Refill",
            "field_type": "boolean",
            "order": 10,
        },
        "carrier_type": {
            "key": "carrier_type",
            "name": "Spulenträger",
            "field_type": "choice",
            "choices": list(CARRIER_PRESETS),
            "multi_choice": False,
            "order": 20,
        },
        "spool_form": {
            "key": "spool_form",
            "name": "Spulenform",
            "field_type": "choice",
            "choices": [value["label"] for value in SPOOL_FORMS.values()],
            "multi_choice": False,
            "order": 30,
        },
        "core_system": {
            "key": "core_system",
            "name": "Kern-/Refill-System",
            "field_type": "text",
            "order": 40,
        },
        "spool_weight_source": {
            "key": "spool_weight_source",
            "name": "Leergewicht-Quelle",
            "field_type": "choice",
            "choices": list(SPOOL_WEIGHT_SOURCES.values()),
            "multi_choice": False,
            "order": 50,
        },
    },
}


OPTIONAL_EXTRA_FIELDS: dict[str, set[str]] = {
    "spool": {"spool_weight_source"},
}


EXTRA_FIELD_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "filament": {
        "material_additives": ("material_additives",),
        # Read-only legacy aliases are still normalized by SpoolmanClient, but
        # new writes use a text field so combinations such as HT + GF remain
        # possible without creating one choice value per combination.
        "finish": ("finish", "surface"),
    },
    "spool": {
        "is_refill": ("is_refill",),
        "carrier_type": ("carrier_type", "spool_carrier"),
        "spool_form": ("spool_form",),
        "core_system": ("core_system", "refill_system"),
        "spool_weight_source": ("spool_weight_source", "tare_weight_source"),
    },
}


def resolve_extra_field_key(
    catalog: dict[str, Any],
    entity: str,
    canonical_key: str,
) -> str:
    """Reuse a compatible legacy field key before creating a new canonical field."""
    aliases = EXTRA_FIELD_ALIASES.get(entity, {}).get(canonical_key, (canonical_key,))
    available = {
        str(item.get("key") or "")
        for item in (catalog.get("extra_fields") or {}).get(entity, [])
        if isinstance(item, dict)
    }
    return next((key for key in aliases if key in available), canonical_key)


def _canonical_extra_key(entity: str, key: str) -> str:
    for canonical, aliases in EXTRA_FIELD_ALIASES.get(entity, {}).items():
        if key in aliases:
            return canonical
    return key


def _blueprint_for_key(entity: str, key: str) -> dict[str, Any] | None:
    canonical = _canonical_extra_key(entity, key)
    blueprint = EXTRA_FIELD_BLUEPRINTS.get(entity, {}).get(canonical)
    if blueprint is None:
        return None
    clone = json.loads(json.dumps(blueprint, ensure_ascii=False))
    clone["key"] = key
    return clone


def extra_field_requirements(catalog: dict[str, Any]) -> dict[str, Any]:
    """Check the Helper's required Spoolman fields without planning inventory writes."""
    current = catalog.get("extra_fields") or {}
    missing: dict[str, list[str]] = {}
    invalid: dict[str, list[str]] = {}
    definitions: dict[str, list[dict[str, Any]]] = {}
    for entity, blueprints in EXTRA_FIELD_BLUEPRINTS.items():
        rows = [item for item in current.get(entity, []) if isinstance(item, dict)]
        by_key = {str(item.get("key") or ""): item for item in rows}
        required_rows: list[dict[str, Any]] = []
        for canonical, blueprint in blueprints.items():
            if canonical in OPTIONAL_EXTRA_FIELDS.get(entity, set()):
                continue
            key = resolve_extra_field_key(catalog, entity, canonical)
            expected = json.loads(json.dumps(blueprint, ensure_ascii=False))
            expected["key"] = key
            required_rows.append(expected)
            existing = by_key.get(key)
            if existing is None:
                missing.setdefault(entity, []).append(key)
                continue
            if str(existing.get("field_type") or "") != str(expected.get("field_type") or ""):
                invalid.setdefault(entity, []).append(
                    f"{key}: {existing.get('field_type') or 'unknown'} statt {expected.get('field_type')}"
                )
        definitions[entity] = required_rows
    return {
        "ready": not missing and not invalid,
        "missing": missing,
        "invalid": invalid,
        "definitions": definitions,
    }


def _extra_field_check(
    operations: list[dict[str, Any]],
    catalog: dict[str, Any],
) -> dict[str, Any]:
    definitions = catalog.get("extra_fields") or {}
    required: dict[str, set[str]] = {"filament": set(), "spool": set()}
    values: dict[str, dict[str, set[str]]] = {"filament": {}, "spool": {}}

    for operation in operations:
        path = str(operation.get("path") or "")
        entity = "filament" if path.endswith("/filament") else "spool" if path.endswith("/spool") else None
        if entity is None:
            continue
        extra = (operation.get("payload") or {}).get("extra") or {}
        if not isinstance(extra, dict):
            continue
        for key, raw_value in extra.items():
            key_text = str(key)
            required[entity].add(key_text)
            values[entity].setdefault(key_text, set()).add(str(raw_value))

    missing: dict[str, list[str]] = {}
    invalid: dict[str, list[str]] = {}
    repairs: dict[str, list[dict[str, Any]]] = {}

    for entity, keys in required.items():
        current = [
            json.loads(json.dumps(item, ensure_ascii=False))
            for item in definitions.get(entity, [])
            if isinstance(item, dict)
        ]
        available = {
            str(item.get("key")): item
            for item in current
            if item.get("key")
        }
        changed = False

        for key in sorted(keys):
            decoded_values: list[Any] = []
            for raw_value in sorted(values[entity].get(key, set())):
                try:
                    decoded_values.append(json.loads(raw_value))
                except (json.JSONDecodeError, TypeError):
                    invalid.setdefault(entity, []).append(f"{key}: invalid JSON")

            field = available.get(key)
            if field is None:
                missing.setdefault(entity, []).append(key)
                blueprint = _blueprint_for_key(entity, key)
                if blueprint is None:
                    continue
                field = json.loads(json.dumps(blueprint, ensure_ascii=False))
                if field.get("field_type") == "choice":
                    choices = [str(value) for value in (field.get("choices") or [])]
                    for value in decoded_values:
                        if isinstance(value, str) and value not in choices:
                            choices.append(value)
                    field["choices"] = choices
                current.append(field)
                available[key] = field
                changed = True

            field_type = str(field.get("field_type") or "")
            expected_blueprint = _blueprint_for_key(entity, key) or {}
            expected_type = str(expected_blueprint.get("field_type") or field_type)
            if expected_type and field_type != expected_type:
                invalid.setdefault(entity, []).append(f"{key}: {field_type or 'unknown'} statt {expected_type}")
                continue

            for decoded in decoded_values:
                if field_type == "boolean" and not isinstance(decoded, bool):
                    invalid.setdefault(entity, []).append(f"{key}: boolean")
                elif field_type in {"text", "datetime"} and not isinstance(decoded, str):
                    invalid.setdefault(entity, []).append(f"{key}: text")
                elif field_type == "choice":
                    if not isinstance(decoded, str):
                        invalid.setdefault(entity, []).append(f"{key}: choice")
                        continue
                    raw_choices = field.get("choices")
                    if isinstance(raw_choices, list):
                        choices = [str(value) for value in raw_choices]
                        if decoded not in choices:
                            choices.append(decoded)
                            field["choices"] = choices
                            changed = True

        if changed:
            repairs[entity] = current

    repairable_keys = {
        entity: {
            alias
            for aliases in EXTRA_FIELD_ALIASES.get(entity, {}).values()
            for alias in aliases
        }
        for entity in ("filament", "spool")
    }
    unrepairable_missing = {
        entity: [key for key in keys if key not in repairable_keys.get(entity, set())]
        for entity, keys in missing.items()
    }
    unrepairable_missing = {entity: keys for entity, keys in unrepairable_missing.items() if keys}
    return {
        "ready": not missing and not invalid and not repairs,
        "ready_after_repair": not unrepairable_missing and not invalid,
        "required": {entity: sorted(keys) for entity, keys in required.items() if keys},
        "missing": missing,
        "invalid": invalid,
        "repairs": repairs,
    }

def build_capture_preview(
    request: CapturePreviewRequest,
    catalog: dict[str, list[Any]],
    *,
    auto_manage_extra_fields: bool = False,
    create_missing_locations: bool = False,
) -> dict[str, Any]:
    """Validate a draft and return the exact planned operations."""
    operations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    summary_units: list[dict[str, Any]] = []
    material_additives_key = resolve_extra_field_key(catalog, "filament", "material_additives")
    finish_key = resolve_extra_field_key(catalog, "filament", "finish")
    is_refill_key = resolve_extra_field_key(catalog, "spool", "is_refill")
    carrier_type_key = resolve_extra_field_key(catalog, "spool", "carrier_type")
    spool_form_key = resolve_extra_field_key(catalog, "spool", "spool_form")
    spool_weight_source_key = resolve_extra_field_key(catalog, "spool", "spool_weight_source")
    core_system_key = resolve_extra_field_key(catalog, "spool", "core_system")

    requested_locations = sorted({
        _clean_text(unit.location)
        for unit in request.units
        if _clean_text(unit.location)
    }, key=str.casefold)
    configured_locations = {
        _clean_text(value)
        for value in catalog.get("configured_locations", catalog.get("locations", []))
        if _clean_text(value)
    }
    missing_locations = [
        location for location in requested_locations
        if location not in configured_locations
    ]
    location_operations: list[dict[str, Any]] = []
    if missing_locations and create_missing_locations:
        merged_locations = sorted(configured_locations | set(missing_locations), key=str.casefold)
        location_operations.append({
            "method": "POST",
            "path": "/api/v1/setting/locations",
            "payload": merged_locations,
            "requested_additions": missing_locations,
            "setting_key": "locations",
            "executed": False,
        })
        warnings.append({
            "key": "preview.warning.locations_auto_create",
            "params": {"locations": ", ".join(missing_locations)},
        })
    elif missing_locations:
        warnings.append({
            "key": "preview.warning.locations_not_registered",
            "params": {"locations": ", ".join(missing_locations)},
        })

    if request.mode == "new_product_line":
        if request.product_line is None:
            raise CapturePreviewError("error.product_data_missing")
        line = request.product_line
        material_additives = _clean_additives(line.material_additives, line.material_variant)
        vendor_name = _clean_text(line.vendor_name)
        product_line = _clean_text(line.product_line)
        if not vendor_name:
            raise CapturePreviewError("error.vendor_missing")
        if not product_line:
            raise CapturePreviewError("error.product_line_missing")

        vendor = _vendor_by_id(catalog, line.vendor_id) or _existing_vendor(catalog, vendor_name)
        if vendor:
            vendor_ref: int | str = int(vendor["id"])
            vendor_action = {"action": "reuse_vendor", "vendor_id": vendor_ref, "name": vendor.get("name")}
        else:
            vendor_ref = "$vendor.id"
            vendor_action = {"action": "create_vendor", "name": vendor_name}
            operations.append({
                "method": "POST",
                "path": "/api/v1/vendor",
                "payload": {"name": vendor_name},
                "result_ref": "$vendor",
                "executed": False,
            })

        for unit_index, unit in enumerate(request.units, start=1):
            color_name = _clean_text(unit.color_name)
            if not color_name:
                raise CapturePreviewError("error.color_name_missing", index=unit_index)
            color_hex, multi_color_hexes, multi_color_direction = _unit_colors(unit)
            filament_name = f"{product_line} - {color_name}"
            existing = _existing_filament(
                catalog,
                vendor_id=vendor.get("id") if vendor else None,
                name=filament_name,
                color_hex=color_hex,
                multi_color_hexes=multi_color_hexes,
                multi_color_direction=multi_color_direction,
            )
            if existing:
                filament_ref: int | str = int(existing["id"])
                filament_action = "reuse_filament"
            else:
                filament_ref = f"$filament_{unit_index}.id"
                filament_action = "create_filament"
                filament_payload = {
                    "name": filament_name,
                    "vendor_id": vendor_ref,
                    "material": _clean_text(line.material),
                    "density": line.density,
                    "diameter": line.diameter,
                    "weight": line.nominal_weight,
                    "comment": "\n".join(
                        value for value in [f"Produktlinie: {product_line}", _clean_text(line.comment)] if value
                    ),
                    "extra": {
                        material_additives_key: json.dumps(", ".join(material_additives), ensure_ascii=False),
                        finish_key: json.dumps(_clean_text(line.finish) or "Normal", ensure_ascii=False),
                    },
                }
                if line.article_number:
                    filament_payload["article_number"] = _clean_text(line.article_number)
                if line.settings_extruder_temp is not None:
                    filament_payload["settings_extruder_temp"] = line.settings_extruder_temp
                if line.settings_bed_temp is not None:
                    filament_payload["settings_bed_temp"] = line.settings_bed_temp
                if line.external_id:
                    filament_payload["external_id"] = _clean_text(line.external_id)
                if multi_color_hexes:
                    filament_payload["multi_color_hexes"] = ",".join(multi_color_hexes)
                    filament_payload["multi_color_direction"] = multi_color_direction
                else:
                    filament_payload["color_hex"] = color_hex
                operations.append({
                    "method": "POST",
                    "path": "/api/v1/filament",
                    "payload": filament_payload,
                    "result_ref": f"$filament_{unit_index}",
                    "executed": False,
                })

            spool_ops, carrier = _spool_operations(
                unit,
                filament_id=filament_ref,
                nominal_weight=line.nominal_weight,
                is_refill_key=is_refill_key,
                carrier_type_key=carrier_type_key,
                spool_form_key=spool_form_key,
                spool_weight_source_key=spool_weight_source_key,
                core_system_key=core_system_key,
            )
            operations.extend(spool_ops)
            summary_units.append({
                "filament_name": filament_name,
                "filament_action": filament_action,
                "kind": _normalized_unit_kind(unit.kind),
                "quantity": unit.quantity,
                "color_name": color_name,
                "color_hex": color_hex,
                "multi_color_hexes": multi_color_hexes,
                "multi_color_direction": multi_color_direction,
                "location": _clean_text(unit.location) or "UNSORTIERT",
                "carrier": carrier,
                "current_weight_mode": unit.current_weight_mode,
                "remaining_weight": remaining_weight if (remaining_weight := _remaining_weight(unit, nominal_weight=line.nominal_weight, empty_weight=(carrier or {}).get("empty_weight") if carrier else None)) is not None else line.nominal_weight,
            })

        product_summary = {
            "mode": request.mode,
            "vendor": vendor_action,
            "product_line": product_line,
            "material": line.material,
            "material_additives": material_additives,
            "finish": line.finish,
            "density": line.density,
            "diameter": line.diameter,
            "nominal_weight": line.nominal_weight,
        }
    elif request.mode == "add_color":
        source = _filament_by_id(catalog, request.source_filament_id)
        if source is None:
            raise CapturePreviewError("error.filament_missing")
        vendor = source.get("vendor") or {}
        vendor_id = vendor.get("id")
        if not isinstance(vendor_id, int) or vendor_id <= 0:
            raise CapturePreviewError("error.vendor_missing")
        product_line = _product_line_from_filament(source)
        if not product_line:
            raise CapturePreviewError("error.product_line_missing")
        source_extra = source.get("extra") or {}
        additives_value = _decoded_extra_value(source_extra, "material_additives")
        if additives_value is None:
            additives_value = _decoded_extra_value(source_extra, "material_variant", "filament_subtype", "material_subtype")
        if isinstance(additives_value, list):
            additives_text = ", ".join(str(value).strip() for value in additives_value if str(value).strip())
        else:
            additives_text = _clean_text(additives_value)
        finish_value = _clean_text(_decoded_extra_value(source_extra, "finish", "surface")) or "Normal"
        nominal_weight = float(source.get("weight") or 1000)

        for unit_index, unit in enumerate(request.units, start=1):
            # A new colour describes a new filament variant, not a specific
            # physical carrier. Preserve the physical context selected by the
            # user (original spool, mounted/unopened refill or respooled roll).
            if _normalized_unit_kind(unit.kind) not in SPOOL_FORMS:
                raise CapturePreviewError("error.mode_kind_mismatch")
            color_name = _clean_text(unit.color_name)
            if not color_name:
                raise CapturePreviewError("error.color_name_missing", index=unit_index)
            color_hex, multi_color_hexes, multi_color_direction = _unit_colors(unit)
            filament_name = f"{product_line} - {color_name}"
            existing = _existing_filament(
                catalog,
                vendor_id=vendor_id,
                name=filament_name,
                color_hex=color_hex,
                multi_color_hexes=multi_color_hexes,
                multi_color_direction=multi_color_direction,
            )
            if existing:
                filament_ref: int | str = int(existing["id"])
                filament_action = "reuse_filament"
            else:
                filament_ref = f"$filament_{unit_index}.id"
                filament_action = "create_filament"
                filament_payload: dict[str, Any] = {
                    "name": filament_name,
                    "vendor_id": vendor_id,
                    "material": _clean_text(source.get("material")),
                    "density": float(source.get("density") or 1.24),
                    "diameter": float(source.get("diameter") or 1.75),
                    "weight": nominal_weight,
                    "comment": f"Produktlinie: {product_line}",
                    "extra": {
                        material_additives_key: json.dumps(additives_text, ensure_ascii=False),
                        finish_key: json.dumps(finish_value, ensure_ascii=False),
                    },
                }
                # Temperatures are technical product-line data. Article numbers
                # and external IDs are intentionally not cloned because they are
                # commonly color-specific identifiers.
                if source.get("settings_extruder_temp") is not None:
                    filament_payload["settings_extruder_temp"] = source.get("settings_extruder_temp")
                if source.get("settings_bed_temp") is not None:
                    filament_payload["settings_bed_temp"] = source.get("settings_bed_temp")
                if multi_color_hexes:
                    filament_payload["multi_color_hexes"] = ",".join(multi_color_hexes)
                    filament_payload["multi_color_direction"] = multi_color_direction
                else:
                    filament_payload["color_hex"] = color_hex
                operations.append({
                    "method": "POST",
                    "path": "/api/v1/filament",
                    "payload": filament_payload,
                    "result_ref": f"$filament_{unit_index}",
                    "executed": False,
                })

            spool_ops, carrier = _spool_operations(
                unit,
                filament_id=filament_ref,
                nominal_weight=nominal_weight,
                is_refill_key=is_refill_key,
                carrier_type_key=carrier_type_key,
                spool_form_key=spool_form_key,
                spool_weight_source_key=spool_weight_source_key,
                core_system_key=core_system_key,
            )
            operations.extend(spool_ops)
            summary_units.append({
                "filament_name": filament_name,
                "filament_action": filament_action,
                "kind": "original_spool",
                "quantity": unit.quantity,
                "color_name": color_name,
                "color_hex": color_hex,
                "multi_color_hexes": multi_color_hexes,
                "multi_color_direction": multi_color_direction,
                "location": _clean_text(unit.location) or "UNSORTIERT",
                "carrier": carrier,
                "current_weight_mode": unit.current_weight_mode,
                "remaining_weight": _remaining_weight(
                    unit,
                    nominal_weight=nominal_weight,
                    empty_weight=(carrier or {}).get("empty_weight") if carrier else None,
                ),
            })

        product_summary = {
            "mode": request.mode,
            "vendor": {"action": "reuse_vendor", "vendor_id": vendor_id, "name": vendor.get("name")},
            "product_line": product_line,
            "source_filament_id": source.get("id"),
            "material": source.get("material"),
            "material_additives": additives_text,
            "finish": finish_value,
            "density": float(source.get("density") or 1.24),
            "diameter": float(source.get("diameter") or 1.75),
            "nominal_weight": nominal_weight,
        }
    else:
        if len(request.units) != 1:
            raise CapturePreviewError("error.single_unit_required")
        unit = request.units[0]
        normalized_kind = _normalized_unit_kind(unit.kind)
        if request.mode == "add_refill" and normalized_kind not in {"refill_mounted", "refill_unopened", "respooled"}:
            raise CapturePreviewError("error.mode_kind_mismatch")
        if request.mode == "add_spool" and normalized_kind != "original_spool":
            raise CapturePreviewError("error.mode_kind_mismatch")
        filament = _filament_by_id(catalog, unit.filament_id)
        if filament is None:
            raise CapturePreviewError("error.filament_missing")
        nominal_weight = float(filament.get("weight") or 1000)
        spool_ops, carrier = _spool_operations(
            unit,
            filament_id=int(filament["id"]),
            nominal_weight=nominal_weight,
            is_refill_key=is_refill_key,
            carrier_type_key=carrier_type_key,
            spool_form_key=spool_form_key,
            spool_weight_source_key=spool_weight_source_key,
            core_system_key=core_system_key,
        )
        operations.extend(spool_ops)
        vendor = filament.get("vendor") or {}
        summary_units.append({
            "filament_name": filament.get("name") or f"Filament #{filament['id']}",
            "filament_action": "reuse_filament",
            "kind": normalized_kind,
            "quantity": unit.quantity,
            "color_name": "",
            "color_hex": _clean_hex(filament.get("color_hex") or (_filament_multi_colors(filament) or ["808080"])[0]),
            "multi_color_hexes": _filament_multi_colors(filament),
            "multi_color_direction": filament.get("multi_color_direction"),
            "location": _clean_text(unit.location) or "UNSORTIERT",
            "carrier": carrier,
            "current_weight_mode": unit.current_weight_mode,
            "remaining_weight": _remaining_weight(unit, nominal_weight=nominal_weight, empty_weight=(carrier or {}).get("empty_weight") if carrier else None),
        })
        product_summary = {
            "mode": request.mode,
            "vendor": {"action": "reuse_vendor", "vendor_id": vendor.get("id"), "name": vendor.get("name")},
            "filament_id": filament.get("id"),
            "filament_name": filament.get("name"),
            "material": filament.get("material"),
            "nominal_weight": nominal_weight,
        }

    refill_count = sum(item["quantity"] for item in summary_units if item["kind"] != "original_spool")
    spool_count = sum(item["quantity"] for item in summary_units if item["kind"] == "original_spool")
    if any(item["kind"] == "refill_unopened" for item in summary_units):
        warnings.append({"key": "preview.warning.refill_without_carrier", "params": {}})
    if any(item.get("carrier", {}).get("status") == "estimated" for item in summary_units if item.get("carrier")):
        warnings.append({"key": "preview.warning.estimated_carrier", "params": {}})

    extra_field_check = _extra_field_check(operations, catalog)
    repair_operations: list[dict[str, Any]] = []
    if auto_manage_extra_fields and extra_field_check.get("repairs"):
        current_definitions = catalog.get("extra_fields") or {}
        for entity in ("filament", "spool"):
            repaired = extra_field_check["repairs"].get(entity)
            if not repaired:
                continue
            current_by_key = {
                str(item.get("key") or ""): item
                for item in current_definitions.get(entity, [])
                if isinstance(item, dict) and item.get("key")
            }
            for definition in repaired:
                if not isinstance(definition, dict):
                    continue
                field_key = str(definition.get("key") or "").strip()
                if not field_key:
                    continue
                current = current_by_key.get(field_key)
                if current == definition:
                    continue
                payload = {
                    key: value
                    for key, value in definition.items()
                    if key not in {"key", "entity_type"}
                }
                repair_operations.append({
                    "method": "POST",
                    "path": f"/api/v1/field/{entity}/{field_key}",
                    "payload": payload,
                    "field_entity": entity,
                    "field_key": field_key,
                    "executed": False,
                })
        operations = repair_operations + operations
        warnings.append({
            "key": "preview.warning.extra_fields_auto_create",
            "params": {"count": len(repair_operations)},
        })
    if extra_field_check["missing"] and not auto_manage_extra_fields:
        fields = "; ".join(
            f"{entity}: {', '.join(keys)}"
            for entity, keys in extra_field_check["missing"].items()
        )
        warnings.append({"key": "preview.warning.missing_extra_fields", "params": {"fields": fields}})
    if extra_field_check["invalid"]:
        fields = "; ".join(
            f"{entity}: {', '.join(values)}"
            for entity, values in extra_field_check["invalid"].items()
        )
        warnings.append({"key": "preview.warning.invalid_extra_fields", "params": {"fields": fields}})

    operations = location_operations + operations

    return {
        "preview_only": True,
        "write_enabled": False,
        "executed_operations": 0,
        "product": product_summary,
        "units": summary_units,
        "totals": {
            "normal_spools": spool_count,
            "refills": refill_count,
            "physical_units": spool_count + refill_count,
            "planned_operations": len(operations),
        },
        "required_extra_fields": sorted({
            key
            for keys in extra_field_check["required"].values()
            for key in keys
        }),
        "extra_field_check": extra_field_check,
        "auto_manage_extra_fields": auto_manage_extra_fields,
        "settings_operations": len(repair_operations) + len(location_operations),
        "missing_locations": missing_locations,
        "create_missing_locations": create_missing_locations,
        "warnings": warnings,
        "operations": operations,
    }
