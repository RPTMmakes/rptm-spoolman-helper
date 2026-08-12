# Changelog

## 1.0.0 - 2026-08-12

First stable public release.

### Added

- Product-line-first capture instead of exposing a long flat list of Spoolman filament/color records.
- Existing-color repeat purchases and creation of additional colors from an existing product line.
- Multiple physical forms: original spool, refill on carrier, unopened refill and respool.
- Per-spool purchase price and carrier/tare-weight handling.
- Partial-spool stock entry and guarded stock correction.
- Filament/color reassignment for an existing physical spool, including optional cleanup of truly orphaned filament/color records.
- Archive, restore and explicit permanent-delete workflows for spools.
- Active / archived / all filtering on dashboard, spool and refill views.
- Refill search, filtering, sorting and card/list parity with the spool view.
- SpoolmanSync views for real AMS, external positions, virtual locations and read-only logs.
- Guarded real/external/virtual slot assignment with native Spoolman location consistency.
- Stable compact QR/deep-link route `/rptm_sm-helper/s/<spool-id>`.
- SVG thermal-label editor with small-label presets and QR quiet-zone protection.
- Persistent main-tab navigation across page reloads while preserving QR/deep-link priority.
- German/English UI with compact language switcher.
- Home Assistant app repository folder aligned with the stable slug: `rptm_spoolman_helper/`.

### Safety

- Server-side write allowlist.
- Preview and explicit confirmation for controlled writes.
- Read-back verification for critical changes.
- Archive/delete protection while a spool is assigned through SpoolmanSync.
- Permanent deletion is deliberately separated from normal archive workflows.
