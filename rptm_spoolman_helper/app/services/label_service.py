"""Generate local, printable SVG QR codes and spool labels."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Any

import qrcode

from app.services.helper_settings_service import LabelTemplatePreferences


@dataclass(frozen=True, slots=True)
class LabelRender:
    svg: str
    filename: str


def _clean_hex(value: Any) -> str:
    text = "".join(char for char in str(value or "") if char.lower() in "0123456789abcdef")[:6]
    return text.upper() if len(text) == 6 else "6B7280"


def _format_weight(value: Any) -> str:
    try:
        grams = float(value or 0)
    except (TypeError, ValueError):
        grams = 0.0
    if grams >= 1000:
        return f"{grams / 1000:.2f}".rstrip("0").rstrip(".") + " kg"
    return f"{grams:.0f} g"


def _shorten(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def qr_matrix(value: str) -> list[list[bool]]:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=0,
    )
    qr.add_data(value)
    qr.make(fit=True)
    return [[bool(cell) for cell in row] for row in qr.get_matrix()]


def render_qr_svg(value: str, *, border: int = 2) -> str:
    matrix = qr_matrix(value)
    size = len(matrix)
    view_size = size + border * 2
    cells: list[str] = []
    for y, row in enumerate(matrix):
        for x, enabled in enumerate(row):
            if enabled:
                cells.append(f'<rect x="{x + border}" y="{y + border}" width="1" height="1"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view_size} {view_size}" '
        'shape-rendering="crispEdges" role="img" aria-label="QR-Code">'
        '<rect width="100%" height="100%" fill="#fff"/>'
        f'<g fill="#000">{"".join(cells)}</g></svg>'
    )


def _fit_single_line(value: Any, width_mm: float, font_size_mm: float, *, bold: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    width_factor = 0.60 if bold else 0.54
    max_chars = max(2, int(width_mm / max(0.5, font_size_mm * width_factor)))
    return _shorten(text, max_chars)


def _wrap_title(value: Any, width_mm: float, font_size_mm: float, *, max_lines: int = 2) -> list[str]:
    """Wrap the filament name before the reserved QR column."""
    text = " ".join(str(value or "").split())
    if not text:
        return []
    max_chars = max(4, int(width_mm / max(0.5, font_size_mm * 0.47)))
    words = text.split(" ")
    lines: list[str] = []
    current = ""

    while words and len(lines) < max_lines:
        word = words.pop(0)
        candidate = word if not current else f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
            words.insert(0, word)
            continue
        # Very long single tokens are split instead of entering the QR column.
        lines.append(_shorten(word, max_chars))

    if current and len(lines) < max_lines:
        lines.append(current)

    if words and lines:
        lines[-1] = _shorten(f"{lines[-1]} {' '.join(words)}", max_chars)
    return lines


def render_label_svg(
    spool: dict[str, Any],
    public_url: str,
    template: LabelTemplatePreferences,
) -> LabelRender:
    width = float(template.width_mm)
    height = float(template.height_mm)
    margin = max(0.65, min(width, height) * 0.040)
    gap = max(0.65, min(width, height) * 0.038)

    qr = qr_matrix(public_url)
    qr_count = len(qr)
    quiet = 4
    total_modules = qr_count + quiet * 2
    preferred_qr = width * (template.qr_percent / 100)
    # About three 203-dpi dots per module remains a useful target for small
    # thermal labels. The compact /rptm_sm-helper/s/<id> route keeps the QR matrix smaller than
    # long Home Assistant ingress/local-app URLs.
    min_module_mm = 0.38
    min_qr_for_modules = total_modules * min_module_mm
    max_qr = max(4.0, height - margin * 2)
    qr_size = min(max_qr, max(preferred_qr, min_qr_for_modules))
    qr_x = margin if template.qr_position == "left" else width - margin - qr_size
    qr_y = (height - qr_size) / 2

    content_x = margin if template.qr_position == "right" else qr_x + qr_size + gap
    content_right = qr_x - gap if template.qr_position == "right" else width - margin
    content_width = max(3.0, content_right - content_x)

    body_scale = template.font_scale / 100
    title_scale = template.title_scale / 100
    compact = width <= 32 and height <= 22
    name_id_only = (
        template.show_name
        and template.show_spool_id
        and not template.show_vendor
        and not template.show_material
        and not template.show_weight
        and not template.show_location
        and not template.show_color
    )

    title_size = max(1.45, min(3.9, height * (0.145 if compact else 0.135)) * title_scale)
    meta_size = max(1.20, min(2.35, height * 0.080) * body_scale)
    small_size = max(1.05, min(2.0, height * 0.068) * body_scale)
    row_gap = max(0.32, small_size * 0.24)

    # Compact labels that contain only name + ID deliberately devote the freed
    # vertical space to the name. This is especially useful on compact 30x20 labels.
    max_title_lines = 4 if compact and name_id_only else 2
    title_lines = _wrap_title(
        spool.get("filament_name") or "Filament",
        content_width,
        title_size,
        max_lines=max_title_lines,
    )
    vendor = _fit_single_line(spool.get("vendor_name") or "", content_width, small_size)
    material = " · ".join(
        part
        for part in [
            str(spool.get("material") or "").strip(),
            str(spool.get("material_variant") or "").strip(),
        ]
        if part
    )
    material = _fit_single_line(material, content_width, small_size)
    location = _fit_single_line(
        spool.get("effective_location") or spool.get("location") or "",
        content_width,
        small_size,
    )
    weight = _format_weight(spool.get("remaining_weight"))
    spool_id = str(spool.get("id") or "")
    color = _clean_hex(spool.get("color_hex"))

    rows: list[tuple[list[str], float, str, str]] = []
    if template.show_name and title_lines:
        rows.append((title_lines, title_size, "font-weight:800", "title"))
    if template.show_spool_id and spool_id:
        rows.append(([f"#{spool_id}"], meta_size, "font-weight:700", "id"))
    if template.show_vendor and vendor:
        rows.append(([vendor], small_size, "", "vendor"))
    if template.show_material and material:
        rows.append(([material], small_size, "", "material"))
    if template.show_weight:
        rows.append(([_fit_single_line(weight, content_width, small_size, bold=True)], small_size, "font-weight:700", "weight"))
    if template.show_location and location:
        rows.append(([location], small_size, "", "location"))

    swatch_size = max(2.2, min(4.8, height * 0.14)) if template.show_color else 0.0
    text_bottom = height - margin - (swatch_size + gap if swatch_size else 0)
    available_height = max(2.0, text_bottom - margin)

    # Keep the ID when name+ID is requested, even if a very long name has to
    # lose one wrapped line. This prevents the useful spool identifier from
    # disappearing on tiny formats.
    if name_id_only and rows and len(rows[0][0]) > 1:
        id_need = meta_size * 1.12 + row_gap
        while len(rows[0][0]) > 1:
            title_need = len(rows[0][0]) * title_size * 1.12
            if title_need + id_need <= available_height:
                break
            rows[0] = (rows[0][0][:-1], rows[0][1], rows[0][2], rows[0][3])

    fitted: list[tuple[list[str], float, str, str]] = []
    used = 0.0
    for lines, size, style, kind in rows:
        line_height = size * 1.12
        needed = len(lines) * line_height + (row_gap if fitted else 0)
        if used + needed > available_height:
            # ID is more valuable than a fourth title line on compact labels.
            if kind == "id" and fitted and fitted[-1][3] == "title" and len(fitted[-1][0]) > 1:
                previous = fitted[-1]
                fitted[-1] = (previous[0][:-1], previous[1], previous[2], previous[3])
                used -= previous[1] * 1.12
                if used + needed <= available_height:
                    fitted.append((lines, size, style, kind))
                    used += needed
            continue
        fitted.append((lines, size, style, kind))
        used += needed
    rows = fitted

    cell = qr_size / total_modules
    qr_cells: list[str] = []
    for row_index, row in enumerate(qr):
        for column_index, enabled in enumerate(row):
            if enabled:
                x = qr_x + (column_index + quiet) * cell
                y_cell = qr_y + (row_index + quiet) * cell
                qr_cells.append(
                    f'<rect x="{x:.4f}" y="{y_cell:.4f}" width="{cell + 0.002:.4f}" height="{cell + 0.002:.4f}"/>'
                )

    text_parts: list[str] = []
    cursor_y = margin
    first_row = True
    for lines, size, style, _kind in rows:
        if not first_row:
            cursor_y += row_gap
        line_height = size * 1.12
        for line in lines:
            cursor_y += size
            text_parts.append(
                f'<text x="{content_x:.3f}" y="{cursor_y:.3f}" font-size="{size:.3f}" '
                f'font-family="Arial,Helvetica,sans-serif" fill="#111" style="{style}">{escape(line)}</text>'
            )
            cursor_y += max(0.0, line_height - size)
        first_row = False

    swatch = ""
    if template.show_color:
        swatch_y = height - margin - swatch_size
        swatch = (
            f'<rect x="{content_x:.3f}" y="{swatch_y:.3f}" width="{swatch_size:.3f}" height="{swatch_size:.3f}" '
            f'rx="{swatch_size * 0.22:.3f}" fill="#{color}" stroke="#111" stroke-width="0.25"/>'
        )

    clip_height = max(1.0, height - margin * 2)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}mm" height="{height:g}mm" '
        f'viewBox="0 0 {width:g} {height:g}" role="img" aria-label="Label {escape(spool_id)}">'
        '<rect width="100%" height="100%" rx="1.2" fill="#fff"/>'
        f'<defs><clipPath id="labelTextClip"><rect x="{content_x:.3f}" y="{margin:.3f}" width="{content_width:.3f}" height="{clip_height:.3f}"/></clipPath></defs>'
        f'<rect x="{qr_x:.3f}" y="{qr_y:.3f}" width="{qr_size:.3f}" height="{qr_size:.3f}" fill="#fff"/>'
        f'<g fill="#000">{"".join(qr_cells)}</g>'
        f'<g clip-path="url(#labelTextClip)">{"".join(text_parts)}{swatch}</g>'
        '</svg>'
    )
    return LabelRender(svg=svg, filename=f"spool-{spool_id or 'label'}-{width:g}x{height:g}mm.svg")
