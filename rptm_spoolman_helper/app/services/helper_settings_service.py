"""Persist small Helper preferences without creating an inventory database."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.services.assignment_service import DEFAULT_PRINTER_ALIASES


LocationMode = Literal["native", "printer", "printer_ams", "printer_ams_slot", "custom"]
CarrierWeightStatus = Literal["measured", "estimated"]


class LabelTemplatePreferences(BaseModel):
    """Small print template used by the built-in QR/label editor."""

    width_mm: float = Field(default=50.0, ge=15.0, le=100.0)
    height_mm: float = Field(default=30.0, ge=10.0, le=80.0)
    qr_position: Literal["left", "right"] = "right"
    qr_percent: int = Field(default=42, ge=24, le=70)
    font_scale: int = Field(default=100, ge=65, le=160)
    title_scale: int = Field(default=100, ge=65, le=160)
    show_name: bool = True
    show_spool_id: bool = True
    show_vendor: bool = True
    show_material: bool = True
    show_weight: bool = True
    show_location: bool = False
    show_color: bool = True


class CarrierPresetOverride(BaseModel):
    """User-adjustable tare preset layered over the built-in carrier catalog."""

    body_weight: float = Field(ge=0, le=5000)
    default_core_weight: float = Field(default=0, ge=0, le=2000)
    status: CarrierWeightStatus = "measured"


class HelperPreferences(BaseModel):
    """UI preferences only; Spoolman remains the inventory source of truth."""

    location_mode: LocationMode = "printer"
    auto_manage_extra_fields: bool = True
    qr_base_url: str = Field(default="", max_length=512)
    default_unassigned_location: str = Field(default="", max_length=64)
    label_template: LabelTemplatePreferences = Field(default_factory=LabelTemplatePreferences)
    location_mappings: dict[str, str] = Field(default_factory=dict)
    sync_location_mappings: dict[str, str] = Field(default_factory=dict)
    virtual_location_mappings: dict[str, str] = Field(default_factory=dict)
    printer_aliases: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_PRINTER_ALIASES))
    ams_aliases: dict[str, str] = Field(default_factory=dict)
    printer_order: list[str] = Field(default_factory=list, max_length=64)

    # 1.1.0: user-side overrides for carrier tare presets. These are Helper
    # preferences, not a second inventory database. The selected tare continues
    # to be written to the native Spoolman spool_weight field on each spool.
    carrier_overrides: dict[str, CarrierPresetOverride] = Field(default_factory=dict)

    # 1.1.0: when SpoolmanSync changes active_tray outside the Helper, the
    # existing validated location-sync plan may mirror the parent location.
    auto_sync_external_assignments: bool = True

    @field_validator("qr_base_url")
    @classmethod
    def normalize_qr_base_url(cls, value: str) -> str:
        """Store the stable direct Helper address used for printed QR links.

        Home Assistant's ``/local_<slug>`` route is a local app route, not an
        indication that the app was installed from the local add-on folder.
        For labels we normalize HA ingress/local routes to the direct branded
        Helper route so the address shown in settings matches the address that
        is actually encoded into labels.
        """
        raw = str(value or "").strip()
        if not raw:
            return ""
        parsed = urlsplit(raw)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("QR base URL must be a complete HTTP or HTTPS URL.")

        path = parsed.path.rstrip("/")
        local_paths = {
            f"/local_{settings.slug}",
            "/local_rptm_spoolman_helper",
            "/local_rptm_spoolman_helper_dev",
        }
        if path.startswith("/api/hassio_ingress/") or path in local_paths:
            host = parsed.hostname or ""
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            netloc = f"{host}:{settings.port}" if host else parsed.netloc
            return urlunsplit(("http", netloc, "/rptm_sm-helper", "", ""))

        return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


class HelperSettingsService:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings.data_dir / "helper-settings.json"
        self._lock = asyncio.Lock()

    def load(self) -> HelperPreferences:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return HelperPreferences.model_validate(raw)
        except (FileNotFoundError, json.JSONDecodeError, OSError, ValueError):
            return HelperPreferences()

    async def save(self, preferences: HelperPreferences) -> HelperPreferences:
        async with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(preferences.model_dump(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(self.path)
        return preferences


helper_settings_service = HelperSettingsService()
