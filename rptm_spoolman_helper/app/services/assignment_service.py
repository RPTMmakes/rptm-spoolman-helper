"""Translate SpoolmanSync tray assignments into human-readable locations."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any


# No installation-specific aliases are shipped. Friendly names are learned from
# SpoolmanSync/native locations or can be configured in Helper settings.
DEFAULT_PRINTER_ALIASES: dict[str, str] = {}

_UNSORTED = {"", "UNSORTIERT", "UNSORTED"}


@dataclass(frozen=True, slots=True)
class Assignment:
    """Normalized physical assignment from SpoolmanSync's active_tray field."""

    raw: str
    serial: str
    printer: str
    assignment_type: str
    ams_number: int | None
    slot_number: int | None

    @property
    def group_key(self) -> str:
        if self.assignment_type == "external":
            return f"{self.serial}:external"
        return f"{self.serial}:ams:{self.ams_number or 1}"

    @property
    def slot_key(self) -> str:
        if self.assignment_type == "external":
            return self.group_key
        return f"{self.group_key}:slot:{self.slot_number or 1}"

    @property
    def group_label(self) -> str:
        return self.group_label_for()

    @property
    def detailed_label(self) -> str:
        return self.detailed_label_for()

    @property
    def is_virtual(self) -> bool:
        return self.serial.casefold().startswith("virtual_")

    def ams_label_for(self, ams_aliases: dict[str, str] | None = None) -> str:
        custom = str((ams_aliases or {}).get(self.group_key) or "").strip()
        if custom:
            return custom
        if self.assignment_type == "external":
            return "External"
        if self.is_virtual:
            return "Slots"
        return f"AMS {self.ams_number or 1}"

    def group_label_for(self, ams_aliases: dict[str, str] | None = None) -> str:
        if self.is_virtual:
            return self.printer
        return f"{self.printer} - {self.ams_label_for(ams_aliases)}"

    def detailed_label_for(self, ams_aliases: dict[str, str] | None = None) -> str:
        group = self.group_label_for(ams_aliases)
        if self.assignment_type == "external":
            return group
        return f"{group} - Slot {self.slot_number or 1}"

    def to_dict(self, ams_aliases: dict[str, str] | None = None) -> dict[str, Any]:
        payload = asdict(self)
        payload.update(
            {
                "group_key": self.group_key,
                "slot_key": self.slot_key,
                "ams_label": self.ams_label_for(ams_aliases),
                "group_label": self.group_label_for(ams_aliases),
                "detailed_label": self.detailed_label_for(ams_aliases),
            }
        )
        return payload


def has_native_location(value: Any) -> bool:
    """Return true for a meaningful native Spoolman location."""
    return str(value or "").strip().upper() not in _UNSORTED


def _printer_from_native_location(value: Any) -> str:
    """Infer a friendly printer name from a synced location when possible."""
    text = str(value or "").strip()
    if not has_native_location(text):
        return ""
    match = re.match(r"^(.*?)\s*-\s*(?:AMS\s*\d+|External)\b", text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _normalize_slot(raw: str) -> int:
    value = int(raw)
    # Physical Bambu AMS units use 1-4. tray_0 remains a legacy alias for slot 1.
    return 1 if value <= 0 else min(value, 4)


def _normalize_virtual_slot(raw: str) -> int:
    """Virtual printers may expose more than four storage slots."""
    value = int(raw)
    return 1 if value <= 0 else value


def parse_assignment(
    value: Any,
    *,
    native_location: Any = None,
    aliases: dict[str, str] | None = None,
) -> Assignment | None:
    """Parse SpoolmanSync active_tray values from real and friendly formats."""
    text = str(value or "").strip().strip('"')
    if not text:
        return None

    alias_map = {**DEFAULT_PRINTER_ALIASES, **(aliases or {})}
    inferred_name = _printer_from_native_location(native_location)

    external = re.search(r"(?:^|_)([A-Z0-9]{12,})(?:_|$).*external", text, re.IGNORECASE)
    if external:
        serial = external.group(1).upper()
        printer = alias_map.get(serial) or inferred_name or f"Drucker {serial[-6:]}"
        return Assignment(text, serial, printer, "external", None, None)

    virtual = re.match(r"^(virtual_.+)_tray_(\d+)$", text, re.IGNORECASE)
    if virtual:
        serial = virtual.group(1)
        configured_name = serial[len("virtual_"):].replace("_", " ").strip()
        # The virtual-printer key is authoritative for its parent location.
        # A spool may still carry a stale native location from before it was
        # moved into the virtual printer; that old value must never rename the
        # virtual location or feed back into location synchronization.
        printer = alias_map.get(serial) or configured_name or "Virtueller Drucker"
        return Assignment(text, serial, printer, "ams", 1, _normalize_virtual_slot(virtual.group(2)))

    tray = re.search(
        r"(?:^|_)([A-Z0-9]{12,})(?:_AMS_([A-Z0-9]+))?_tray_(\d+)$",
        text,
        re.IGNORECASE,
    )
    if tray:
        serial = tray.group(1).upper()
        ams_raw = tray.group(2) or "1"
        ams_number = int(ams_raw) if str(ams_raw).isdigit() else 1
        printer = alias_map.get(serial) or inferred_name or f"Drucker {serial[-6:]}"
        return Assignment(text, serial, printer, "ams", ams_number, _normalize_slot(tray.group(3)))

    friendly = re.match(
        r"^(.*?)\s*(?:·|-)\s*AMS\s*(\d+)\s*(?:·|-)?\s*(?:Slot|Tray)\s*(\d+)",
        text,
        re.IGNORECASE,
    )
    if friendly:
        printer = friendly.group(1).strip() or "Drucker"
        serial = printer
        return Assignment(text, serial, printer, "ams", int(friendly.group(2)), _normalize_slot(friendly.group(3)))

    if "extern" in text.casefold():
        printer = re.split(r"[·-]", text, maxsplit=1)[0].strip() or "Drucker"
        return Assignment(text, printer, printer, "external", None, None)

    simple = re.search(r"tray[_:\- ]?(\d+)$", text, re.IGNORECASE)
    if simple:
        return Assignment(text, "unknown", "Unbekannter Drucker", "ams", 1, _normalize_slot(simple.group(1)))

    return None


def mapped_location(
    assignment: Assignment,
    *,
    mode: str,
    mappings: dict[str, str] | None = None,
    ams_aliases: dict[str, str] | None = None,
) -> str:
    """Resolve one assignment according to the selected Helper policy."""
    custom = mappings or {}
    if mode == "custom":
        return (
            str(custom.get(assignment.slot_key) or custom.get(assignment.group_key) or "").strip()
            or assignment.group_label_for(ams_aliases)
        )
    if mode == "printer_ams_slot":
        return assignment.detailed_label_for(ams_aliases)
    if mode == "printer":
        return assignment.printer
    # Optional display-only grouping. Native persistence no longer uses this
    # label; exact slots live exclusively in ``active_tray``.
    return assignment.group_label_for(ams_aliases)


def effective_location(
    *,
    native_location: Any,
    active_tray: Any,
    mode: str,
    mappings: dict[str, str] | None = None,
    aliases: dict[str, str] | None = None,
    ams_aliases: dict[str, str] | None = None,
) -> str:
    """Return the location displayed by the Helper without writing anything."""
    native = str(native_location or "").strip() or "UNSORTIERT"
    assignment = parse_assignment(active_tray, native_location=native, aliases=aliases)
    if assignment is None:
        return native
    if mode == "native" and has_native_location(native):
        return native
    return mapped_location(assignment, mode=mode, mappings=mappings, ams_aliases=ams_aliases)
