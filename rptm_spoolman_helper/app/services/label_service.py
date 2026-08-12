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
    """Fit text to a known physical column instead of relying on SVG clipping."""
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    width_factor = 0.60 if bold else 0.54
    max_chars = max(2, int(width_mm / max(0.5, font_size_mm * width_factor)))
    return _shorten(text, max_chars)


def _wrap_title(value: Any, width_mm: float, font_size_mm: float, *, max_lines: int = 2) -> list[str]:
    """Wrap the filament name before the reserved QR column; never draw under it."""
    text = " ".join(str(value or "").split())
    if not text:
        return []
    max_chars = max(4, int(width_mm / max(0.5, font_size_mm * 0.48)))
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
        # One token is wider than the complete column. Split it rather than
        # allowing the browser/printer font metrics to push it into the QR area.
        lines.append(_shorten(word, max_chars))

    if current and len(lines) < max_lines:
        lines.append(current)

    if words and lines:
        # Signal omitted title text on the last allowed line.
        lines[-1] = _shorten(f"{lines[-1]} {' '.join(words)}", max_chars)
    return lines


def render_label_svg(
    spool: dict[str, Any],
    public_url: str,
    template: LabelTemplatePreferences,
) -> LabelRender:
    width = float(template.width_mm)
    height = float(template.height_mm)
    margin = max(0.8, min(width, height) * 0.045)
    gap = max(0.9, min(width, height) * 0.045)

    # Calculate QR density first. This lets physical label size, rather than an
    # arbitrary percentage alone, protect the module size on thermal printers.
    qr = qr_matrix(public_url)
    qr_count = len(qr)
    quiet = 4
    total_modules = qr_count + quiet * 2
    preferred_qr = width * (template.qr_percent / 100)
    min_module_mm = 0.38
    min_qr_for_modules = total_modules * min_module_mm
    max_qr = max(4.0, height - margin * 2)
    qr_size = min(max_qr, max(preferred_qr, min_qr_for_modules))
    qr_x = margin if template.qr_position == "left" else width - margin - qr_size
    qr_y = (height - qr_size) / 2

    # QR and text are two real columns. The quiet zone is inside qr_size, so the
    # text column never includes a single millimetre of QR background.
    content_x = margin if template.qr_position == "right" else qr_x + qr_size + gap
    content_right = qr_x - gap if template.qr_position == "right" else width - margin
    content_width = max(3.0, content_right - content_x)

    body_scale = template.font_scale / 100
    title_scale = template.title_scale / 100
    title_size = max(1.55, min(3.9, height * 0.135) * title_scale)
    meta_size = max(1.25, min(2.35, height * 0.080) * body_scale)
    small_size = max(1.10, min(2.0, height * 0.068) * body_scale)
    row_gap = max(0.40, small_size * 0.27)

    title_lines = _wrap_title(spool.get("filament_name") or "Filament", content_width, title_size, max_lines=2)
    vendor = _fit_single_line(spool.get("vendor_name") or "", content_width, small_size)
    material = " · ".join(
        part for part in [str(spool.get("material") or "").strip(), str(spool.get("material_variant") or "").strip()] if part
    )
    material = _fit_single_line(material, content_width, small_size)
    location = _fit_single_line(spool.get("effective_location") or spool.get("location") or "", content_width, small_size)
    weight = _format_weight(spool.get("remaining_weight"))
    spool_id = str(spool.get("id") or "")
    color = _clean_hex(spool.get("color_hex"))

    # Rows consist of already fitted lines. The title may intentionally consume
    # two lines; metadata stays single-line so the layout remains predictable.
    rows: list[tuple[list[str], float, str]] = []
    if template.show_name and title_lines:
        rows.append((title_lines, title_size, "font-weight:800"))
    if template.show_spool_id and spool_id:
        rows.append(([f"Spule #{spool_id}"], meta_size, "font-weight:700"))
    if template.show_vendor and vendor:
        rows.append(([vendor], small_size, ""))
    if template.show_material and material:
        rows.append(([material], small_size, ""))
    if template.show_weight:
        rows.append(([_fit_single_line(f"Rest: {weight}", content_width, small_size, bold=True)], small_size, "font-weight:700"))
    if template.show_location and location:
        rows.append(([location], small_size, ""))

    swatch_size = max(2.2, min(4.8, height * 0.14)) if template.show_color else 0.0
    text_bottom = height - margin - (swatch_size + gap if swatch_size else 0)
    available_height = max(2.0, text_bottom - margin)
    fitted: list[tuple[list[str], float, str]] = []
    used = 0.0
    for lines, size, style in rows:
        line_height = size * 1.12
        needed = len(lines) * line_height + (row_gap if fitted else 0)
        if used + needed > available_height:
            break
        fitted.append((lines, size, style))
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
    for lines, size, style in rows:
        if not first_row:
            cursor_y += row_gap
        line_height = size * 1.12
        for line in lines:
            cursor_y += size
            safe = escape(line)
            text_parts.append(
                f'<text x="{content_x:.3f}" y="{cursor_y:.3f}" font-size="{size:.3f}" '
                f'font-family="Arial,Helvetica,sans-serif" fill="#111" style="{style}">{safe}</text>'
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

    # Keep the clip as a final printer/browser safety barrier, but normal text
    # fitting and title wrapping now happen before SVG rendering.
    clip_height = max(1.0, height - margin * 2)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}mm" height="{height:g}mm" '
        f'viewBox="0 0 {width:g} {height:g}" role="img" aria-label="Spulenetikett {escape(spool_id)}">'
        '<rect width="100%" height="100%" rx="1.2" fill="#fff"/>'
        f'<defs><clipPath id="labelTextClip"><rect x="{content_x:.3f}" y="{margin:.3f}" width="{content_width:.3f}" height="{clip_height:.3f}"/></clipPath></defs>'
        f'<rect x="{qr_x:.3f}" y="{qr_y:.3f}" width="{qr_size:.3f}" height="{qr_size:.3f}" fill="#fff"/>'
        f'<g fill="#000">{"".join(qr_cells)}</g>'
        f'<g clip-path="url(#labelTextClip)">{"".join(text_parts)}{swatch}</g>'
        '</svg>'
    )
    return LabelRender(svg=svg, filename=f"spule-{spool_id or 'label'}-{width:g}x{height:g}mm.svg")
