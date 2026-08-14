from __future__ import annotations

from pathlib import Path

from app.models.spoolman import SpoolAssignmentPreviewRequest
from app.services.assignment_service import parse_assignment
from app.services.spool_assignment_service import SpoolAssignmentService

ROOT = Path(__file__).resolve().parents[1]


def test_virtual_printer_assignment_is_parsed_with_native_name() -> None:
    assignment = parse_assignment(
        "virtual_Trockner_tray_1",
        native_location="Trockner",
    )
    assert assignment is not None
    assert assignment.serial == "virtual_Trockner"
    assert assignment.printer == "Trockner"
    assert assignment.assignment_type == "ams"
    assert assignment.slot_number == 1
    assert assignment.group_label == "Trockner"
    assert assignment.detailed_label == "Trockner - Slot 1"


def test_virtual_printer_write_uses_spoolmansync_native_format() -> None:
    target = SpoolAssignmentService._target(
        SpoolAssignmentPreviewRequest(
            printer_serial="virtual_Trockner",
            assignment_type="ams",
            ams_number=1,
            slot_number=3,
            spool_id=19,
        )
    )
    assert target["active_tray"] == "virtual_Trockner_tray_3"


def test_dashboard_has_guarded_editing_collapse_and_no_drag_drop() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")

    assert 'id="toggle-printer-edit-mode"' in template
    assert 'id="toggle-all-printers"' in template
    assert "function movePrinter(serial, direction)" in script
    assert "function toggleAllPrinters()" in script
    assert "printer-compact-summary" in script
    assert 'draggable="true"' not in script
    assert 'addEventListener("dragstart"' not in script
    assert ".printer-unit.is-collapsed .printer-expanded-content" in css


def test_external_panel_is_not_hardcoded_and_clear_x_is_centered() -> None:
    script = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")

    assert 'if (!group.externalSlots.length) return "";' in script
    assert 'external_spools || []' in script
    assert 'external-state free' in script
    assert ".slot-clear-button::before" in css
    assert ".slot-clear-button::after" in css


def test_version_is_declared() -> None:
    config = (ROOT / "config.yaml").read_text(encoding="utf-8")
    core = (ROOT / "app/core/config.py").read_text(encoding="utf-8")
    template = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
    assert "version: 1.0.0.1" in config
    assert 'version: str = "1.0.0.1"' in core
    assert "app.js?v=1.0.0.1" in template
