"""Controlled access to the Spoolman REST API."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.services.assignment_service import effective_location, parse_assignment
from app.services.capture_preview_service import (
    CARRIER_PRESETS,
    FINISH_OPTIONS,
    MATERIAL_OPTIONS,
    MATERIAL_VARIANTS,
    MATERIAL_VARIANT_GROUPS,
    TECHNICAL_ADDITIVES,
    extra_field_requirements,
)
from app.services.helper_settings_service import helper_settings_service
from app.services.supervisor_service import SupervisorClient, SupervisorConnectionError, supervisor_client


class SpoolmanConnectionError(RuntimeError):
    """Raised when Spoolman cannot be reached or returns invalid data."""


# Stable marker used for carriers inferred from existing Spoolman data.
OBSERVED_CARRIER_STATUS = {"status": "observed"}


class SpoolmanOperationError(RuntimeError):
    """Raised when a Spoolman request cannot be completed."""


class SpoolmanClient:
    """Asynchronous client with explicit creation and location-only write methods."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        supervisor: SupervisorClient | None = None,
    ) -> None:
        self.base_url = (base_url or settings.spoolman_url).rstrip("/")
        self.timeout = timeout or settings.spoolman_timeout
        self.supervisor = supervisor or supervisor_client
        self._internal_base_url: str | None = None

    def _url(self, path: str, base_url: str | None = None) -> str:
        target = (base_url or self.base_url).rstrip("/")
        return f"{target}/api/v1/{path.lstrip('/')}"

    async def _discover_internal_base_url(self) -> str | None:
        """Resolve the installed HA Spoolman app through Supervisor DNS.

        ``homeassistant.local`` is a useful browser/LAN address but mDNS is not
        a reliable app-to-app DNS mechanism inside Home Assistant containers.
        When that default is configured, prefer Supervisor's internal app
        hostname for backend traffic while keeping the configured URL available
        to the browser UI.
        """
        if self._internal_base_url:
            return self._internal_base_url
        try:
            addon = await self.supervisor.find_spoolman()
            if not addon:
                return None
            slug = str(addon.get("slug") or addon.get("id") or "").strip()
            info = await self.supervisor.get_addon_info(slug) if slug else {}
        except SupervisorConnectionError:
            return None
        hostname = str(info.get("hostname") or "").strip()
        if not hostname and slug:
            hostname = slug.replace("_", "-")
        if not hostname:
            return None
        configured = urlsplit(self.base_url)
        port = configured.port or 7912
        self._internal_base_url = f"http://{hostname}:{port}"
        return self._internal_base_url

    async def _candidate_base_urls(self) -> list[str]:
        configured = self.base_url.rstrip("/")
        parsed = urlsplit(configured)
        values: list[str] = []
        if (parsed.hostname or "").casefold() == "homeassistant.local":
            internal = await self._discover_internal_base_url()
            if internal:
                values.append(internal)
        if configured:
            values.append(configured)
        return list(dict.fromkeys(values))

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        path: str,
        *,
        json_payload: Any = None,
    ) -> Any:
        last_connection_error: Exception | None = None
        candidates = await self._candidate_base_urls()
        for base_url in candidates:
            try:
                response = await client.request(
                    method,
                    self._url(path, base_url),
                    json=json_payload,
                )
                response.raise_for_status()
                if not response.content:
                    return None
                return response.json()
            except httpx.TimeoutException as exc:
                last_connection_error = exc
                continue
            except httpx.HTTPStatusError as exc:
                # Do not retry writes after Spoolman itself answered: the request
                # reached the intended service and retrying could duplicate work.
                detail = ""
                try:
                    payload = exc.response.json()
                    detail = str(payload.get("detail") or payload)
                except ValueError:
                    detail = exc.response.text.strip()
                suffix = f": {detail}" if detail else ""
                raise SpoolmanOperationError(
                    f"Spoolman meldet HTTP {exc.response.status_code} für {path}{suffix}"
                ) from exc
            except httpx.RequestError as exc:
                last_connection_error = exc
                continue
            except ValueError as exc:
                raise SpoolmanConnectionError(
                    "Spoolman hat keine gültige JSON-Antwort geliefert."
                ) from exc

        if isinstance(last_connection_error, httpx.TimeoutException):
            raise SpoolmanConnectionError(
                f"Spoolman antwortet nicht innerhalb von {self.timeout:g} Sekunden."
            ) from last_connection_error
        raise SpoolmanConnectionError(
            f"Spoolman ist unter {self.base_url} nicht erreichbar."
        ) from last_connection_error

    async def _get(self, client: httpx.AsyncClient, path: str) -> Any:
        return await self._request(client, "GET", path)

    @staticmethod
    def _validate_supported_write_operation(method: str, path: str, payload: Any) -> None:
        """Enforce the controlled write allowlist before HTTP."""
        normalized_method = str(method).upper()
        normalized_path = str(path).strip("/")

        if normalized_method == "POST" and normalized_path == "vendor":
            if not isinstance(payload, dict) or set(payload) != {"name"}:
                raise SpoolmanOperationError("Für einen neuen Hersteller ist nur der Name erlaubt.")
            if not str(payload.get("name") or "").strip():
                raise SpoolmanOperationError("Der Herstellername darf nicht leer sein.")
            return

        if normalized_method == "POST" and normalized_path == "filament":
            allowed = {
                "name", "vendor_id", "material", "density", "diameter", "weight",
                "comment", "extra", "color_hex", "multi_color_hexes",
                "multi_color_direction", "article_number", "settings_extruder_temp",
                "settings_bed_temp", "external_id",
            }
            if not isinstance(payload, dict) or any(key not in allowed for key in payload):
                raise SpoolmanOperationError("Die Filament-Payload enthält nicht freigegebene Felder.")
            vendor_id = payload.get("vendor_id")
            if isinstance(vendor_id, bool) or not isinstance(vendor_id, int) or vendor_id <= 0:
                raise SpoolmanOperationError("Das neue Filament benötigt eine gültige Hersteller-ID.")
            for key in ("name", "material"):
                if not str(payload.get(key) or "").strip():
                    raise SpoolmanOperationError(f"Das Filamentfeld {key} darf nicht leer sein.")
            for key in ("density", "diameter", "weight"):
                value = payload.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                    raise SpoolmanOperationError(f"Das Filamentfeld {key} muss größer als 0 sein.")
            if not isinstance(payload.get("extra"), dict):
                raise SpoolmanOperationError("Die Filament-Zusatzfelder fehlen oder sind ungültig.")
            single = str(payload.get("color_hex") or "").strip()
            multi = str(payload.get("multi_color_hexes") or "").strip()
            if bool(single) == bool(multi):
                raise SpoolmanOperationError("Es muss genau eine ein- oder zweifarbige Farbangabe vorliegen.")
            if single and not re.fullmatch(r"[0-9A-Fa-f]{6}", single):
                raise SpoolmanOperationError("Die Filamentfarbe ist ungültig.")
            if multi:
                colors = [value.strip() for value in multi.split(",") if value.strip()]
                if len(colors) < 2 or any(not re.fullmatch(r"[0-9A-Fa-f]{6}", value) for value in colors):
                    raise SpoolmanOperationError("Die Mehrfarbenangabe ist ungültig.")
                if payload.get("multi_color_direction") not in {"coaxial", "longitudinal"}:
                    raise SpoolmanOperationError("Die Mehrfarbenrichtung ist ungültig.")
            return

        if normalized_method == "POST" and normalized_path == "spool":
            allowed = {
                "filament_id", "initial_weight", "remaining_weight", "location",
                "archived", "extra", "price", "spool_weight", "lot_nr", "comment",
            }
            if not isinstance(payload, dict) or any(key not in allowed for key in payload):
                raise SpoolmanOperationError("Die Spulen-Payload enthält nicht freigegebene Felder.")
            filament_id = payload.get("filament_id")
            if isinstance(filament_id, bool) or not isinstance(filament_id, int) or filament_id <= 0:
                raise SpoolmanOperationError("Die Spule benötigt eine gültige filament_id.")
            for key in ("initial_weight", "remaining_weight"):
                value = payload.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                    raise SpoolmanOperationError(f"Das Spulenfeld {key} muss größer als 0 sein.")
            if not str(payload.get("location") or "").strip():
                raise SpoolmanOperationError("Der Lagerort darf nicht leer sein.")
            if payload.get("archived") is not False:
                raise SpoolmanOperationError("Neue Spulen dürfen nicht archiviert angelegt werden.")
            extra = payload.get("extra")
            if not isinstance(extra, dict) or not extra or any(not isinstance(value, str) for value in extra.values()):
                raise SpoolmanOperationError("Die Spulen-Zusatzfelder fehlen oder sind ungültig.")
            for key in ("price", "spool_weight"):
                if key not in payload:
                    continue
                value = payload.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                    raise SpoolmanOperationError(f"Das Spulenfeld {key} darf nicht negativ sein.")
            return

        if normalized_method == "PATCH" and re.fullmatch(r"spool/\d+", normalized_path):
            allowed = {"extra", "spool_weight", "remaining_weight", "location", "lot_nr", "comment", "filament_id", "archived", "price"}
            if not isinstance(payload, dict) or not payload or any(key not in allowed for key in payload):
                raise SpoolmanOperationError(
                    "Freigegeben sind nur die ausdrücklich unterstützten Spulenfelder."
                )
            if "extra" in payload and not isinstance(payload.get("extra"), dict):
                raise SpoolmanOperationError("Die Spulen-Zusatzfelder sind ungültig.")
            if "location" in payload and not str(payload.get("location") or "").strip():
                raise SpoolmanOperationError("Der Lagerort darf nicht leer sein.")
            if "remaining_weight" in payload:
                value = payload.get("remaining_weight")
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                    raise SpoolmanOperationError("Der Restbestand darf nicht negativ sein.")
            if "filament_id" in payload:
                value = payload.get("filament_id")
                if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                    raise SpoolmanOperationError("Die Ziel-Filament-ID ist ungültig.")
            if "archived" in payload and not isinstance(payload.get("archived"), bool):
                raise SpoolmanOperationError("Der Archivstatus ist ungültig.")
            if "price" in payload:
                value = payload.get("price")
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
                    raise SpoolmanOperationError("Der Spulenpreis darf nicht negativ sein.")
            return

        if normalized_method == "DELETE" and re.fullmatch(r"(?:spool|filament)/\d+", normalized_path):
            if payload not in (None, {}):
                raise SpoolmanOperationError("Bei einer kontrollierten Löschoperation ist keine Payload erlaubt.")
            return

        if normalized_method == "POST" and normalized_path == "setting/locations":
            try:
                decoded = json.loads(payload) if isinstance(payload, str) else payload
            except (json.JSONDecodeError, TypeError) as exc:
                raise SpoolmanOperationError("Die Lagerortliste ist ungültig.") from exc
            if (
                not isinstance(decoded, list)
                or any(
                    not isinstance(item, str)
                    or not item.strip()
                    or len(item.strip()) > 64
                    for item in decoded
                )
            ):
                raise SpoolmanOperationError("Die Lagerortliste ist ungültig.")
            return

        if normalized_method == "POST" and normalized_path in {
            "setting/extra_fields_filament", "setting/extra_fields_spool"
        }:
            try:
                decoded = json.loads(payload) if isinstance(payload, str) else payload
            except (json.JSONDecodeError, TypeError) as exc:
                raise SpoolmanOperationError("Die Zusatzfeld-Definitionen sind ungültig.") from exc
            if not isinstance(decoded, list) or any(not isinstance(item, dict) for item in decoded):
                raise SpoolmanOperationError("Die Zusatzfeld-Definitionen sind ungültig.")
            return

        field_match = re.fullmatch(r"field/(filament|spool)/([a-z0-9_]+)", normalized_path)
        if normalized_method == "POST" and field_match:
            allowed = {
                "name", "order", "unit", "field_type", "default_value",
                "choices", "multi_choice",
            }
            if not isinstance(payload, dict) or any(key not in allowed for key in payload):
                raise SpoolmanOperationError("Die Zusatzfeld-Definition ist ungültig.")
            if not str(payload.get("name") or "").strip():
                raise SpoolmanOperationError("Der Name des Zusatzfelds darf nicht leer sein.")
            if str(payload.get("field_type") or "") not in {
                "text", "integer", "integer_range", "float", "float_range",
                "datetime", "boolean", "choice",
            }:
                raise SpoolmanOperationError("Der Typ des Zusatzfelds ist ungültig.")
            return

        raise SpoolmanOperationError(
            f"Die Schreiboperation {normalized_method} {normalized_path} ist nicht freigegeben."
        )

    async def _write(self, method: str, path: str, payload: Any) -> dict[str, Any]:
        self._validate_supported_write_operation(method, path, payload)
        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
        ) as client:
            result = await self._request(
                client,
                method,
                path,
                json_payload=payload,
            )
        if not isinstance(result, dict):
            raise SpoolmanOperationError(
                f"Spoolman hat für {method} {path} kein Objekt geliefert."
            )
        return result

    async def _post(self, path: str, payload: Any) -> dict[str, Any]:
        return await self._write("POST", path, payload)

    async def _patch(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._write("PATCH", path, payload)

    async def _delete(self, path: str) -> dict[str, Any]:
        return await self._write("DELETE", path, None)

    async def create_vendor(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create one reviewed vendor record."""
        return await self._post("vendor", payload)

    async def create_filament(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create one reviewed filament record."""
        return await self._post("filament", payload)

    async def create_spool(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Create one physical spool or refill for a resolved filament."""
        filament_id = payload.get("filament_id")
        if isinstance(filament_id, bool) or not isinstance(filament_id, int) or filament_id <= 0:
            raise SpoolmanOperationError(
                "Die Spule benötigt eine gültige filament_id."
            )
        return await self._post("spool", payload)

    async def update_spool_location(self, spool_id: int, location: str) -> dict[str, Any]:
        """Update only the native location field of one spool."""
        return await self._patch(f"spool/{int(spool_id)}", {"location": str(location)})

    async def update_spool_metadata(
        self,
        spool_id: int,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Update only reviewed Helper metadata of one existing spool."""
        allowed = {"extra", "spool_weight", "remaining_weight", "location", "lot_nr", "comment", "filament_id", "archived", "price"}
        if not payload or any(key not in allowed for key in payload):
            raise SpoolmanOperationError(
                "Die Spulenänderung enthält nicht freigegebene Felder."
            )
        if "extra" in payload and not isinstance(payload.get("extra"), dict):
            raise SpoolmanOperationError("Die Spulen-Zusatzfelder sind ungültig.")
        if "location" in payload:
            location = payload.get("location")
            if location is not None and not str(location).strip():
                raise SpoolmanOperationError("Der Lagerort darf nicht leer sein.")
        if "remaining_weight" in payload:
            value = payload.get("remaining_weight")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise SpoolmanOperationError("Der Restbestand darf nicht negativ sein.")
        if "filament_id" in payload:
            value = payload.get("filament_id")
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise SpoolmanOperationError("Die Ziel-Filament-ID ist ungültig.")
        if "archived" in payload and not isinstance(payload.get("archived"), bool):
            raise SpoolmanOperationError("Der Archivstatus ist ungültig.")
        if "price" in payload:
            value = payload.get("price")
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0):
                raise SpoolmanOperationError("Der Spulenpreis darf nicht negativ sein.")
        return await self._patch(f"spool/{int(spool_id)}", payload)

    async def delete_spool(self, spool_id: int) -> dict[str, Any]:
        """Delete one reviewed physical spool after a destructive preview."""
        if int(spool_id) <= 0:
            raise SpoolmanOperationError("Die Spulen-ID ist ungültig.")
        return await self._delete(f"spool/{int(spool_id)}")

    async def delete_filament(self, filament_id: int) -> dict[str, Any]:
        """Delete one verified orphan filament after an explicit destructive preview."""
        if int(filament_id) <= 0:
            raise SpoolmanOperationError("Die Filament-ID ist ungültig.")
        return await self._delete(f"filament/{int(filament_id)}")

    async def set_array_setting(self, key: str, values: list[Any]) -> dict[str, Any]:
        """Replace one supported Spoolman array setting using its JSON-string API contract."""
        return await self._post(f"setting/{key}", json.dumps(values, ensure_ascii=False))

    async def upsert_extra_field_definition(
        self,
        entity: str,
        key: str,
        definition: dict[str, Any],
    ) -> dict[str, Any]:
        """Create or extend one extra field through Spoolman's dedicated field API."""
        if entity not in {"filament", "spool"} or not re.fullmatch(r"[a-z0-9_]+", key):
            raise SpoolmanOperationError("Das Zusatzfeld-Ziel ist ungültig.")
        self._validate_supported_write_operation("POST", f"field/{entity}/{key}", definition)
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            result = await self._request(
                client,
                "POST",
                f"field/{entity}/{key}",
                json_payload=definition,
            )
        if not isinstance(result, list):
            raise SpoolmanOperationError(
                f"Spoolman hat für das Zusatzfeld {entity}.{key} keine Feldliste geliefert."
            )
        field = next(
            (
                item for item in result
                if isinstance(item, dict) and str(item.get("key") or "") == key
            ),
            None,
        )
        if field is None:
            raise SpoolmanOperationError(
                f"Spoolman hat das Zusatzfeld {entity}.{key} nicht bestätigt."
            )
        requested_choices = [str(value) for value in (definition.get("choices") or [])]
        stored_choices = [str(value) for value in (field.get("choices") or [])]
        if requested_choices and any(value not in stored_choices for value in requested_choices):
            raise SpoolmanOperationError(
                f"Spoolman hat nicht alle Auswahlwerte für {entity}.{key} übernommen."
            )
        return {"status": "updated", "field": field}

    async def ensure_locations(self, locations: list[str]) -> dict[str, Any] | None:
        """Append missing native locations without removing or renaming existing ones."""
        wanted = {str(value).strip() for value in locations if str(value).strip()}
        if not wanted:
            return None
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            current_payload = await self._get(client, "setting/locations")
        current = self._parse_string_list_setting(current_payload)
        merged = sorted(set(current) | wanted, key=str.casefold)
        if merged == sorted(set(current), key=str.casefold):
            return None
        return await self.set_array_setting("locations", merged)

    async def ensure_extra_field_definitions(
        self,
        entity: str,
        definitions: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Append missing fields/choice values while preserving all existing definitions."""
        if entity not in {"filament", "spool"}:
            raise SpoolmanOperationError(f"Nicht unterstützter Extra-Feld-Typ: {entity}")
        key = f"extra_fields_{entity}"
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            current_payload = await self._get(client, f"setting/{key}")
        current = self._parse_extra_field_setting(current_payload)
        by_key = {str(item.get("key") or ""): item for item in current if item.get("key")}
        changed = False
        for requested in definitions:
            field_key = str(requested.get("key") or "").strip()
            if not field_key:
                continue
            existing = by_key.get(field_key)
            if existing is None:
                clone = json.loads(json.dumps(requested, ensure_ascii=False))
                current.append(clone)
                by_key[field_key] = clone
                changed = True
                continue
            if str(existing.get("field_type") or "") != str(requested.get("field_type") or ""):
                raise SpoolmanOperationError(
                    f"Extra-Feld {field_key} hat einen inkompatiblen Typ."
                )
            if str(existing.get("field_type") or "") == "choice":
                old_choices = [str(value) for value in (existing.get("choices") or [])]
                new_choices = [str(value) for value in (requested.get("choices") or [])]
                merged = old_choices + [value for value in new_choices if value not in old_choices]
                if merged != old_choices:
                    existing["choices"] = merged
                    changed = True
        if not changed:
            return None
        return await self.set_array_setting(key, current)

    @staticmethod
    def _as_number(value: Any, default: float = 0.0) -> float:
        try:
            return float(value) if value is not None else default
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _decode_extra(value: Any) -> Any:
        """Decode Spoolman's JSON-in-a-string extra-field values."""
        current = value
        for _ in range(3):
            if not isinstance(current, str):
                break
            text = current.strip()
            if not text:
                return ""
            try:
                decoded = json.loads(text)
            except (json.JSONDecodeError, TypeError):
                break
            if decoded == current:
                break
            current = decoded
        return current

    @classmethod
    def _extra_text(cls, extra: dict[str, Any], *keys: str) -> str:
        for key in keys:
            value = cls._decode_extra(extra.get(key))
            if value is None:
                continue
            text = str(value).strip().strip('"')
            if text:
                return text
        return ""

    @classmethod
    def _extra_bool(cls, extra: dict[str, Any], key: str) -> bool:
        value = cls._decode_extra(extra.get(key))
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "ja", "on"}

    @classmethod
    def _additive_text(cls, extra: dict[str, Any]) -> str:
        current = cls._extra_text(extra, "material_additives")
        if current:
            return current
        legacy = cls._extra_text(
            extra, "material_variant", "filament_subtype", "material_subtype"
        )
        if not legacy or legacy.casefold() == "normal":
            return ""
        mapping = {
            "HS": "High Speed",
            "HF": "High Flow",
            "HT": "High Temperature",
            "CF": "Carbon Fiber",
            "GF": "Glass Fiber",
        }
        tokens = [part for part in re.split(r"[-+_/ ]+", legacy) if part]
        base_materials = {value.upper() for value in MATERIAL_OPTIONS}
        expanded: list[str] = []
        for token in tokens:
            upper = token.upper()
            if upper in base_materials:
                continue
            expanded.append(mapping.get(upper, token))
        return ", ".join(dict.fromkeys(expanded)) if expanded else legacy

    @staticmethod
    def _clean_color(value: Any) -> str:
        text = re.sub(r"[^0-9a-fA-F]", "", str(value or ""))[:6]
        return text.upper() if len(text) == 6 else "6B7280"

    @classmethod
    def normalize_spool(cls, spool: dict[str, Any]) -> dict[str, Any]:
        """Convert a raw Spoolman spool into a stable frontend shape."""
        filament = spool.get("filament") or {}
        vendor = filament.get("vendor") or {}
        spool_extra = spool.get("extra") or {}
        filament_extra = filament.get("extra") or {}

        initial_weight = cls._as_number(
            spool.get("initial_weight"),
            cls._as_number(filament.get("weight")),
        )
        remaining_weight = spool.get("remaining_weight")
        used_weight = cls._as_number(spool.get("used_weight"))

        if remaining_weight is None:
            remaining = max(initial_weight - used_weight, 0.0)
        else:
            remaining = max(cls._as_number(remaining_weight), 0.0)

        if initial_weight <= 0:
            initial_weight = remaining + used_weight

        percent = (
            round(min(max(remaining / initial_weight * 100, 0), 100), 1)
            if initial_weight > 0
            else 0.0
        )

        if percent <= 0:
            stock_status = "empty"
        elif percent < 10:
            stock_status = "critical"
        elif percent < 25:
            stock_status = "low"
        elif percent < 50:
            stock_status = "medium"
        else:
            stock_status = "good"

        active_tray = cls._extra_text(spool_extra, "active_tray")
        tray_uuid = cls._extra_text(spool_extra, "tray_uuid")
        material_additives = cls._additive_text(filament_extra)
        legacy_material_variant = cls._extra_text(
            filament_extra, "material_variant", "filament_subtype", "material_subtype"
        )
        finish = cls._extra_text(filament_extra, "finish", "surface") or "Normal"
        carrier_type_raw = cls._extra_text(
            spool_extra,
            "carrier_type",
            "spool_carrier",
        )
        carrier_type = carrier_type_raw or "Nicht hinterlegt"
        spool_weight_source = cls._extra_text(
            spool_extra, "spool_weight_source", "tare_weight_source"
        )

        is_refill_decoded = cls._decode_extra(spool_extra.get("is_refill"))
        refill_text = str(is_refill_decoded).strip().lower()
        is_refill_known = isinstance(is_refill_decoded, bool) or refill_text in {
            "0", "1", "false", "true", "no", "yes", "nein", "ja", "off", "on"
        }
        is_refill = cls._extra_bool(spool_extra, "is_refill")
        spool_form = cls._extra_text(spool_extra, "spool_form") or (
            "Ungeöffnetes Refill" if is_refill else "Originalspule"
        )

        spool_weight_value = cls._as_number(
            spool.get("spool_weight"),
            cls._as_number(filament.get("spool_weight")),
        )
        # Refill is opt-in: only an explicitly truthy value marks a refill.
        # A missing/unchecked field is a normal spool and is not itself a
        # data-quality issue. Existing Spoolman entries therefore only need
        # attention when a normal spool has no carrier metadata.
        missing_metadata: list[str] = []
        carrier_required = spool_form in {
            "Originalspule", "Refill auf Träger", "Umgespulte Rolle"
        }
        if carrier_required and not carrier_type_raw:
            missing_metadata.append("carrier_type")

        location_value = spool.get("location")
        if isinstance(location_value, dict):
            location_value = location_value.get("name")
        native_location = str(location_value or "UNSORTIERT")
        preferences = helper_settings_service.load()
        display_location = effective_location(
            native_location=native_location,
            active_tray=active_tray,
            mode=preferences.location_mode,
            mappings=preferences.location_mappings,
            aliases=preferences.printer_aliases,
            ams_aliases=preferences.ams_aliases,
        )
        multi_color_hexes = str(filament.get("multi_color_hexes") or "").strip()
        multi_colors = [
            cls._clean_color(value)
            for value in multi_color_hexes.split(",")
            if str(value).strip()
        ]
        primary_color = cls._clean_color(filament.get("color_hex") or (multi_colors[0] if multi_colors else None))

        return {
            "id": spool.get("id"),
            "registered": spool.get("registered"),
            "last_used": spool.get("last_used"),
            "archived": bool(spool.get("archived")),
            "location": native_location,
            "effective_location": display_location,
            "lot_nr": spool.get("lot_nr"),
            "comment": spool.get("comment"),
            "price": spool.get("price"),
            "remaining_weight": round(remaining, 1),
            "used_weight": round(used_weight, 1),
            "initial_weight": round(initial_weight, 1),
            "spool_weight": round(spool_weight_value, 1),
            "percent": percent,
            "stock_status": stock_status,
            "filament_id": filament.get("id"),
            "filament_name": filament.get("name") or "Unbekanntes Filament",
            "material": filament.get("material") or "–",
            "material_variant": legacy_material_variant or material_additives,
            "material_additives": material_additives,
            "finish": finish,
            "color_hex": primary_color,
            "multi_color_hexes": multi_colors,
            "multi_color_direction": filament.get("multi_color_direction"),
            "vendor_id": vendor.get("id"),
            "vendor_name": vendor.get("name") or "Ohne Hersteller",
            "article_number": filament.get("article_number"),
            "settings_extruder_temp": filament.get("settings_extruder_temp"),
            "settings_bed_temp": filament.get("settings_bed_temp"),
            "external_id": filament.get("external_id"),
            "filament_comment": filament.get("comment"),
            "is_refill": is_refill,
            "is_refill_known": is_refill_known,
            "carrier_type": carrier_type,
            "spool_form": spool_form,
            "spool_weight_source": spool_weight_source,
            "core_system": cls._extra_text(spool_extra, "core_system", "refill_system"),
            "data_quality": {
                "needs_attention": bool(missing_metadata),
                "missing_fields": missing_metadata,
            },
            "active_tray": active_tray,
            "tray_uuid": tray_uuid,
            "assigned": bool(active_tray),
        }

    @staticmethod
    def inventory_counts(spools: list[dict[str, Any]]) -> dict[str, int]:
        """Return stable inventory KPIs independent of slot assignments.

        A normal spool remains available while it has material, regardless of
        whether SpoolmanSync assigns it to a real or virtual slot. Refills are
        counted separately and are not included in the available-spool KPI.
        """
        active = [spool for spool in spools if not spool.get("archived")]
        return {
            "total": len(active),
            "available": sum(
                not bool(spool.get("is_refill"))
                and float(spool.get("percent") or 0) > 0
                for spool in active
            ),
            "refills": sum(bool(spool.get("is_refill")) for spool in active),
            "assigned": sum(bool(spool.get("assigned")) for spool in active),
        }

    @staticmethod
    def _parse_extra_field_setting(payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            return []
        value = payload.get("value", "[]")
        try:
            decoded = json.loads(value) if isinstance(value, str) else value
        except (json.JSONDecodeError, TypeError):
            return []
        return [item for item in decoded if isinstance(item, dict)] if isinstance(decoded, list) else []

    @staticmethod
    def _parse_string_list_setting(payload: Any) -> list[str]:
        """Decode a Spoolman array setting such as ``setting/locations``."""
        if not isinstance(payload, dict):
            return []
        value = payload.get("value", "[]")
        try:
            decoded = json.loads(value) if isinstance(value, str) else value
        except (json.JSONDecodeError, TypeError):
            return []
        if not isinstance(decoded, list):
            return []
        return [
            str(item).strip()
            for item in decoded
            if item is not None and str(item).strip()
        ]

    @staticmethod
    def _native_location_name(value: Any) -> str:
        if isinstance(value, dict):
            value = value.get("name")
        return str(value or "").strip()

    async def get_raw_catalog(self) -> dict[str, Any]:
        """Load inventory plus read-only extra-field definitions in parallel."""
        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
        ) as client:
            (
                vendors,
                filaments,
                spools,
                location_setting,
                filament_extra_fields,
                spool_extra_fields,
            ) = await asyncio.gather(
                self._get(client, "vendor"),
                self._get(client, "filament"),
                self._get(client, "spool?allow_archived=true"),
                self._get(client, "setting/locations"),
                self._get(client, "field/filament"),
                self._get(client, "field/spool"),
            )

        spool_rows = spools if isinstance(spools, list) else []
        configured_locations = self._parse_string_list_setting(location_setting)
        locations = set(configured_locations)
        # Keep locations that are already used by spools even if they are no
        # longer present in the configured Spoolman location list.
        for spool in spool_rows:
            if not isinstance(spool, dict):
                continue
            location = self._native_location_name(spool.get("location"))
            if location:
                locations.add(location)

        return {
            "vendors": vendors if isinstance(vendors, list) else [],
            "filaments": filaments if isinstance(filaments, list) else [],
            "locations": sorted(locations, key=str.casefold),
            "configured_locations": sorted(set(configured_locations), key=str.casefold),
            "spools": spool_rows,
            "extra_fields": {
                "filament": filament_extra_fields if isinstance(filament_extra_fields, list) else [],
                "spool": spool_extra_fields if isinstance(spool_extra_fields, list) else [],
            },
        }

    async def get_spools(self) -> list[dict[str, Any]]:
        """Return all spools normalized for the UI."""
        catalog = await self.get_raw_catalog()
        normalized = [
            self.normalize_spool(spool)
            for spool in catalog["spools"]
            if isinstance(spool, dict)
        ]
        return sorted(
            normalized,
            key=lambda item: (
                item["archived"],
                str(item["vendor_name"]).lower(),
                str(item["filament_name"]).lower(),
                int(item["id"] or 0),
            ),
        )

    async def get_snapshot(self) -> dict[str, Any]:
        """Load system state and dashboard statistics."""
        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=True,
        ) as client:
            health, info = await asyncio.gather(
                self._get(client, "health"),
                self._get(client, "info"),
            )

        catalog = await self.get_raw_catalog()
        normalized_spools = [
            self.normalize_spool(spool)
            for spool in catalog["spools"]
            if isinstance(spool, dict)
        ]
        active_spools = [spool for spool in normalized_spools if not spool["archived"]]
        total_remaining = sum(spool["remaining_weight"] for spool in active_spools)
        status_counts = {
            status_name: sum(
                spool["stock_status"] == status_name for spool in active_spools
            )
            for status_name in ("empty", "critical", "low", "medium", "good")
        }

        locations = {
            self._native_location_name(location)
            for location in catalog["locations"]
            if self._native_location_name(location)
        }

        inventory_counts = self.inventory_counts(active_spools)
        assigned_count = inventory_counts["assigned"]
        refill_count = inventory_counts["refills"]
        available_count = inventory_counts["available"]

        return {
            "connected": True,
            "url": self.base_url,
            "health": health.get("status", "unknown") if isinstance(health, dict) else "unknown",
            "version": info.get("version") if isinstance(info, dict) else None,
            "spool_count": len(active_spools),
            "filament_count": len(catalog["filaments"]),
            "vendor_count": len(catalog["vendors"]),
            "location_count": len(locations),
            "locations": sorted(locations, key=str.casefold),
            "total_remaining": round(total_remaining, 1),
            "status_counts": status_counts,
            "empty_count": status_counts["empty"],
            "critical_count": status_counts["critical"],
            "low_count": status_counts["low"],
            "medium_count": status_counts["medium"],
            "good_count": status_counts["good"],
            "assigned_count": assigned_count,
            "available_count": available_count,
            "refill_count": refill_count,
            "checked_at": datetime.now(UTC).isoformat(),
        }

    async def get_catalog(self) -> dict[str, Any]:
        """Return lightweight lists used by filters."""
        catalog = await self.get_raw_catalog()
        vendors = sorted(
            [
                {"id": item.get("id"), "name": item.get("name")}
                for item in catalog["vendors"]
                if isinstance(item, dict) and item.get("name")
            ],
            key=lambda item: str(item["name"]).lower(),
        )

        locations = {
            self._native_location_name(location)
            for location in catalog["locations"]
            if self._native_location_name(location)
        }

        materials = sorted(
            {
                str(item.get("material"))
                for item in catalog["filaments"]
                if isinstance(item, dict) and item.get("material")
            },
            key=str.casefold,
        )
        filaments = []
        for item in catalog["filaments"]:
            if not isinstance(item, dict) or item.get("id") is None:
                continue
            vendor = item.get("vendor") or {}
            extra = item.get("extra") or {}
            name = str(item.get("name") or f"Filament #{item['id']}")
            comment = str(item.get("comment") or "")
            match = re.search(r"Produktlinie:\s*(.+)", comment, re.IGNORECASE)
            if match:
                product_line = match.group(1).strip()
            elif " - " in name:
                product_line = name.rsplit(" - ", 1)[0].strip()
            else:
                product_line = name
            color_name = name[len(product_line):].lstrip(" -–—") if name.startswith(product_line) else name
            filaments.append({
                "id": item.get("id"),
                "name": name,
                "product_line": product_line,
                "color_name": color_name or name,
                "vendor_id": vendor.get("id"),
                "vendor_name": vendor.get("name") or "Ohne Hersteller",
                "material": item.get("material") or "–",
                "material_variant": self._extra_text(extra, "material_variant", "filament_subtype", "material_subtype") or self._additive_text(extra),
                "material_additives": self._additive_text(extra),
                "finish": self._extra_text(extra, "finish", "surface") or "Normal",
                "density": self._as_number(item.get("density"), 1.24),
                "diameter": self._as_number(item.get("diameter"), 1.75),
                "weight": self._as_number(item.get("weight"), 1000),
                "color_hex": self._clean_color(item.get("color_hex") or str(item.get("multi_color_hexes") or "").split(",")[0]),
                "multi_color_hexes": [
                    self._clean_color(value)
                    for value in str(item.get("multi_color_hexes") or "").split(",")
                    if str(value).strip()
                ],
                "multi_color_direction": item.get("multi_color_direction"),
                "comment": comment,
                "article_number": item.get("article_number"),
                "settings_extruder_temp": item.get("settings_extruder_temp"),
                "settings_bed_temp": item.get("settings_bed_temp"),
                "external_id": item.get("external_id"),
            })
        filaments.sort(
            key=lambda item: (
                str(item["vendor_name"]).casefold(),
                str(item["product_line"]).casefold(),
                str(item["name"]).casefold(),
            )
        )

        product_line_map: dict[tuple[Any, ...], dict[str, Any]] = {}
        for filament in filaments:
            key = (
                filament["vendor_id"],
                filament["product_line"],
                filament["material"],
                filament["material_additives"],
                filament["finish"],
                filament["density"],
                filament["diameter"],
                filament["weight"],
            )
            line = product_line_map.setdefault(
                key,
                {
                    "key": "|".join(str(value) for value in key),
                    "vendor_id": filament["vendor_id"],
                    "vendor_name": filament["vendor_name"],
                    "product_line": filament["product_line"],
                    "material": filament["material"],
                    "material_variant": filament["material_variant"],
                    "material_additives": filament["material_additives"],
                    "finish": filament["finish"],
                    "density": filament["density"],
                    "diameter": filament["diameter"],
                    "weight": filament["weight"],
                    "filaments": [],
                },
            )
            line["filaments"].append({
                "id": filament["id"],
                "name": filament["name"],
                "color_name": filament["color_name"],
                "color_hex": filament["color_hex"],
                "multi_color_hexes": filament["multi_color_hexes"],
                "multi_color_direction": filament["multi_color_direction"],
            })

        extra_fields = catalog.get("extra_fields") or {}

        def extra_choices(entity: str, key: str) -> list[str] | None:
            field = next(
                (
                    item
                    for item in extra_fields.get(entity, [])
                    if isinstance(item, dict) and item.get("key") == key
                ),
                None,
            )
            if not field or field.get("field_type") != "choice":
                return None
            choices = field.get("choices")
            return [str(choice) for choice in choices] if isinstance(choices, list) else []

        finish_choices = extra_choices("filament", "finish")
        carrier_choices = extra_choices("spool", "carrier_type")

        carrier_presets = [
            {"name": name, **values, "custom": False}
            for name, values in CARRIER_PRESETS.items()
            if carrier_choices is None or name in carrier_choices
        ]
        # Custom carrier names are stored in Spoolman's carrier_type choices.
        # Their most recently observed tare weights are inferred from actual
        # spools, so a carrier created in the Helper remains selectable later
        # without introducing a competing inventory database.
        observed_carrier_weights: dict[str, list[float]] = {}
        observed_carrier_sources: dict[str, list[str]] = {}
        for raw_spool in catalog.get("spools", []):
            if not isinstance(raw_spool, dict):
                continue
            carrier_name = self._extra_text(raw_spool.get("extra") or {}, "carrier_type")
            try:
                tare = float(raw_spool.get("spool_weight") or 0)
            except (TypeError, ValueError):
                tare = 0
            if carrier_name and tare > 0:
                observed_carrier_weights.setdefault(carrier_name, []).append(tare)
                source = self._extra_text(
                    raw_spool.get("extra") or {}, "spool_weight_source", "tare_weight_source"
                )
                if source:
                    observed_carrier_sources.setdefault(carrier_name, []).append(source)
        known_names = {item["name"] for item in carrier_presets}
        custom_names = set(carrier_choices or []) | set(observed_carrier_weights)
        for name in sorted(custom_names - known_names, key=str.casefold):
            weights = observed_carrier_weights.get(name, [])
            observed = weights[-1] if weights else 0
            source_values = observed_carrier_sources.get(name, [])
            source = source_values[-1] if source_values else ""
            source_status = {"Gemessen": "measured", "Geschätzt": "estimated"}.get(source, "unknown")
            status_value = "observed" if observed > 0 else "unknown"
            if source_status != "unknown":
                status_value = source_status
            carrier_presets.append({
                "name": name,
                "body_weight": observed,
                "default_core_weight": 0,
                "empty_weight": observed,
                "status": status_value,
                "custom": True,
            })

        all_variants = list(TECHNICAL_ADDITIVES)
        variant_groups: dict[str, list[str]] = {
            material: list(TECHNICAL_ADDITIVES)
            for material in sorted(set(materials) | set(MATERIAL_OPTIONS), key=str.casefold)
        }

        preferences = helper_settings_service.load()
        assignments: dict[str, dict[str, Any]] = {}
        for raw_spool in catalog.get("spools", []):
            if not isinstance(raw_spool, dict):
                continue
            extra = raw_spool.get("extra") or {}
            active_tray = self._extra_text(extra, "active_tray")
            native_location = self._native_location_name(raw_spool.get("location"))
            assignment = parse_assignment(
                active_tray,
                native_location=native_location,
                aliases=preferences.printer_aliases,
            )
            if assignment is not None:
                assignments[assignment.slot_key] = assignment.to_dict(preferences.ams_aliases)

        return {
            "vendors": vendors,
            "locations": sorted(locations, key=str.casefold),
            "materials": sorted(set(materials) | set(MATERIAL_OPTIONS), key=str.casefold),
            "material_variants": all_variants,
            "material_variant_groups": variant_groups,
            "technical_additives": all_variants,
            "material_variant_field": next((item for item in extra_fields.get("filament", []) if isinstance(item, dict) and item.get("key") == "material_additives"), None),
            "finishes": finish_choices or FINISH_OPTIONS,
            "filaments": filaments,
            "product_lines": sorted(
                product_line_map.values(),
                key=lambda item: (str(item["vendor_name"]).casefold(), str(item["product_line"]).casefold()),
            ),
            "carrier_presets": carrier_presets,
            "extra_fields": extra_fields,
            "assignments": sorted(assignments.values(), key=lambda item: (str(item.get("printer", "")).casefold(), int(item.get("ams_number") or 0), int(item.get("slot_number") or 0))),
            "location_preferences": preferences.model_dump(),
            "configured_locations": catalog.get("configured_locations", []),
            "default_refill_core_weight": 26,
            "extra_field_requirements": extra_field_requirements(catalog),
        }


spoolman_client = SpoolmanClient()
