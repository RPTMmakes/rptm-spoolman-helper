"""Validated request models for Spoolman capture workflows."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


CaptureMode = Literal["new_product_line", "add_color", "add_spool", "add_refill"]
# Legacy values remain accepted so an already open browser tab cannot create an
# invalid request while the app is being upgraded.
UnitKind = Literal[
    "spool",
    "refill",
    "original_spool",
    "refill_mounted",
    "refill_unopened",
    "respooled",
]
ColorMode = Literal["single", "multi"]
MultiColorDirection = Literal["coaxial", "longitudinal"]
CurrentWeightMode = Literal["full", "filament", "gross"]
SpoolWeightSource = Literal["measured", "estimated"]
MaintenanceWeightMode = Literal["keep", "set", "gross", "subtract"]


class ProductLineDraft(BaseModel):
    """Technical master data shared by all colors of a product line."""

    vendor_id: int | None = None
    vendor_name: str = ""
    product_line: str = ""
    material: str = "PLA"
    # Kept for backwards compatibility with legacy capture requests. New clients use
    # material_additives and may send several freely chosen values.
    material_variant: str = ""
    material_additives: list[str] = Field(default_factory=list, max_length=20)
    finish: str = "Normal"
    density: float = Field(default=1.24, gt=0, le=10)
    diameter: float = Field(default=1.75, gt=0, le=10)
    nominal_weight: float = Field(default=1000, gt=0, le=10000)
    article_number: str | None = Field(default=None, max_length=64)
    settings_extruder_temp: int | None = Field(default=None, ge=0, le=1000)
    settings_bed_temp: int | None = Field(default=None, ge=0, le=1000)
    external_id: str | None = Field(default=None, max_length=256)
    comment: str | None = Field(default=None, max_length=900)


class CaptureUnitDraft(BaseModel):
    """One color/filament and the number of physical units to create."""

    filament_id: int | None = None
    color_name: str = ""
    color_mode: ColorMode = "single"
    color_hex: str = "808080"
    secondary_color_hex: str = ""
    multi_color_direction: MultiColorDirection | None = None
    quantity: int = Field(default=1, ge=1, le=50)
    kind: UnitKind = "original_spool"
    carrier_type: str | None = None
    carrier_empty_weight: float | None = Field(default=None, gt=0, le=5000)
    spool_weight_source: SpoolWeightSource | None = None
    core_weight: float = Field(default=0, ge=0, le=2000)
    core_system: str | None = Field(default=None, max_length=128)
    location: str = "UNSORTIERT"
    price: float | None = Field(default=None, ge=0)
    lot_nr: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1024)
    current_weight_mode: CurrentWeightMode = "full"
    current_weight: float | None = Field(default=None, ge=0, le=20000)


class CapturePreviewRequest(BaseModel):
    """A complete capture request used to build a server-side validation plan."""

    mode: CaptureMode
    product_line: ProductLineDraft | None = None
    source_filament_id: int | None = Field(default=None, gt=0)
    units: list[CaptureUnitDraft] = Field(min_length=1, max_length=100)


class CaptureExecuteRequest(BaseModel):
    """Single-use execution token for a validated capture plan."""

    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["WRITE_TO_SPOOLMAN"]


class SpoolMaintenancePreviewRequest(BaseModel):
    """Validated edits for one existing Spoolman spool."""

    spool_id: int = Field(gt=0)
    location: str | None = Field(default=None, min_length=1, max_length=64)
    is_refill: bool
    spool_form: str | None = Field(default=None, max_length=64)
    carrier_type: str | None = None
    spool_weight: float | None = Field(default=None, ge=0, le=5000)
    spool_weight_source: SpoolWeightSource | None = None
    remaining_weight_mode: MaintenanceWeightMode = "keep"
    remaining_weight_value: float | None = Field(default=None, ge=0, le=20000)
    core_system: str | None = Field(default=None, max_length=128)
    lot_nr: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1024)
    filament_id: int | None = Field(default=None, gt=0)
    archived: bool | None = None
    price: float | None = Field(default=None, ge=0)


class SpoolMaintenanceExecuteRequest(BaseModel):
    """Single-use execution token for one validated metadata update."""

    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["WRITE_SPOOL_METADATA_TO_SPOOLMAN"]


SpoolLifecycleAction = Literal["archive", "restore", "delete"]


class SpoolLifecyclePreviewRequest(BaseModel):
    """Validate one lifecycle action for an existing physical spool."""

    spool_id: int = Field(gt=0)
    action: SpoolLifecycleAction
    set_remaining_zero: bool = False
    delete_orphan_filament: bool = False


class SpoolLifecycleExecuteRequest(BaseModel):
    """Execution gate for a reviewed archive/restore/delete action."""

    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["WRITE_SPOOL_LIFECYCLE_TO_SPOOLMAN"]


class SpoolFilamentChangePreviewRequest(BaseModel):
    """Move a physical spool to an existing or newly created color variant."""

    spool_id: int = Field(gt=0)
    target_filament_id: int | None = Field(default=None, gt=0)
    source_filament_id: int | None = Field(default=None, gt=0)
    color_name: str | None = Field(default=None, max_length=64)
    color_mode: ColorMode = "single"
    color_hex: str | None = Field(default=None, max_length=16)
    secondary_color_hex: str | None = Field(default=None, max_length=16)
    multi_color_direction: MultiColorDirection | None = None
    delete_orphan_source_filament: bool = False


class SpoolFilamentChangeExecuteRequest(BaseModel):
    """Execution gate for a reviewed filament reassignment."""

    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["WRITE_SPOOL_FILAMENT_TO_SPOOLMAN"]


AssignmentType = Literal["ams", "external"]
AssignmentDestinationType = Literal["sync", "location"]


class SpoolAssignmentPreviewRequest(BaseModel):
    """Move, assign or clear one Spoolman spool assignment."""

    destination_type: AssignmentDestinationType = "sync"
    printer_serial: str | None = Field(default=None, min_length=3, max_length=128)
    printer_name: str | None = Field(default=None, min_length=1, max_length=128)
    assignment_type: AssignmentType | None = None
    ams_number: int = Field(default=1, ge=1, le=16)
    slot_number: int | None = Field(default=None, ge=1, le=16)
    spool_id: int | None = Field(default=None, gt=0)
    target_location: str | None = Field(default=None, min_length=1, max_length=64)


class SpoolAssignmentExecuteRequest(BaseModel):
    """Single-use execution token for one validated AMS assignment plan."""

    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN"]


class LocationCreatePreviewRequest(BaseModel):
    """Validate adding one native Spoolman storage location."""

    name: str = Field(min_length=1, max_length=64)


class LocationCreateExecuteRequest(BaseModel):
    """Single-use execution token for one validated location creation plan."""

    preview_id: str = Field(min_length=20, max_length=128)
    confirmation: Literal["CREATE_SPOOLMAN_LOCATION"]
