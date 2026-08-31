# Changelog

## 1.1.1 - 2026-08-29

### Changed

- Integrate the existing 1.1.0 frontend behavior into the regular application files and remove the late-loaded feature layer, runtime function overrides and broad DOM observer.
- Register the Helper instance endpoint through the normal API router and remove the import-time route patch.
- Use `config.yaml` as the authoritative version source for runtime reporting, asset cache keys, startup logging and Docker builds.
- Move browser-local 1.1.0 development keys to stable names while migrating existing values once without losing user settings.
- Remove the obsolete dashboard block for refill/reusable-spool counters.

### Fixed

- Recover independently valid Helper settings when one persisted field or nested carrier/label value is invalid, without rewriting the damaged source file automatically.
- Use the LIVE direct port for QR fallback links.
- Keep label, carrier and external-assignment preferences when saving other Helper settings.
- Refresh an open spool detail after assignment/location changes and show feedback inside active dialogs instead of behind their modal backdrop.
- Apply mapped virtual-location assignments in both directions: moving an existing spool to a mapped native location now keeps or selects the first free virtual slot instead of clearing `active_tray`.

### CI and tests

- Compile Python sources, validate locale JSON, compare German/English translation keys, verify version consistency, run regression tests and build/inspect the Docker image in CI.
- Cover regular instance-route registration, rendered asset versioning, settings recovery and the absence of runtime override infrastructure with focused regression tests.

## 1.1.0 - 2026-08-18

### Added

- Optional card/list view for locations.
- Prominent assignment controls directly in spool details and a focused spool picker search.
- Persistent label-editor draft settings and 100-400% centered/scrollable preview zoom.
- Compact-label layout improvements for name + spool ID.
- Editable carrier/tare presets with measured/estimated status plus filtering and sorting.
- New finish values directly from capture.
- Partial-stock entry for additional colors, including net filament or measured gross weight.
- Draft carrier and location reuse across multi-color capture before the first save.
- Clickable dashboard KPI filters plus a single reset-all-filters action.
- Optional mirroring of externally changed SpoolmanSync assignments through the existing guarded location-sync path.

### Changed

- Stable label/deep links use `/rptm_sm-helper/s/<spool-id>` without depending on Home Assistant's `/local_<slug>` route.
- App restart now returns to the dashboard while a normal browser reload keeps the current tab.
- Spool details include the filament color code.
- Carrier rows no longer expose a misleading delete button while Spoolman prevents removing existing choice values.
- New 1.1.0 user-facing strings are stored in DE/EN i18n catalogs.

### Fixed

- Preserve label settings when other Helper preferences are saved.
- Keep the external-assignment automation preference across reloads.
- Remove mojibake/encoding corruption from the new German carrier filter/sort labels.
- Do not match assignment searches on printer/location names such as `redcaps Panda`.
- Refresh the dynamic carrier settings section correctly when switching between German and English.

### Documentation

- Clarify that Spoolman must be installed separately and SpoolmanSync is optional.

## 1.0.0.1 - 2026-08-14

### Fixed

- Prevent SpoolmanSync and the Helper from simultaneously owning Spoolman's native `location` field. The Helper detects SpoolmanSync's optional **Sync Spoolman location** writer and blocks conflicting AMS/location changes until it is disabled.
- Keep exact AMS/external slot identity in `active_tray` while mapping each stable printer/AMS identity explicitly to an existing parent Spoolman location. Tray-specific locations are no longer created by the Helper.
- Preserve user-defined printer/AMS aliases across discovery refreshes so temporary/default upstream names cannot silently replace saved labels.
- Add a configurable default native location when a Sync assignment is cleared, plus direct moves from a spool to another Sync slot or any existing native location.
- Prefer Home Assistant's internal app DNS for the default `homeassistant.local` Spoolman configuration while leaving explicitly configured IPs/URLs unchanged.
- Use SpoolmanSync's structured activity API for usage, assignment, tray-change and error logs; raw add-on console output remains fallback-only.
- Use compact stable spool URLs for copy/share and QR workflows instead of long Home Assistant app/Ingress URLs.
- Show global success/error messages as fixed top-right notifications instead of adding status text at the bottom of long pages.

### Cleanup

- Remove remaining user-facing preview/write-enable/first-write test remnants from normal write workflows while keeping server-side allowlists, single-use validation plans and read-back verification.
- Keep destructive deletion and orphan cleanup behind explicit confirmation.
- Existing legacy/test locations are never deleted automatically.

## 1.0.0 - 2026-08-12

- Final UI polish: complete DE/EN rendering for dynamic capture/detail values, classified SpoolmanSync log highlighting, and a cleaner printer/AMS/location settings layout.

First stable public release.

### Added

- Product-line-first capture instead of exposing a long flat list of Spoolman filament/color records.
- Two-step new-product capture: product line, then colors and physical units, with direct saving from the second step.
- Existing-color repeat purchases and creation of additional colors from an existing product line.
- Multiple physical forms: original spool, refill on carrier, unopened refill and respool.
- Per-spool purchase price and carrier/tare-weight handling.
- Partial-spool stock entry and stock correction.
- Filament/color reassignment for an existing physical spool, including optional cleanup of truly orphaned filament/color records.
- Archive, restore and explicit permanent-delete workflows for spools.
- Active / archived / all filtering on dashboard, spool and refill views.
- Refill search, filtering, sorting and card/list parity with the spool view.
- SpoolmanSync views for real AMS, external positions, virtual locations and read-only logs.
- Real/external/virtual slot assignment with native Spoolman location consistency.
- Stable compact QR/deep-link route `/rptm_sm-helper/s/<spool-id>`.
- SVG thermal-label editor with small-label presets and QR quiet-zone protection.
- Persistent main-tab navigation across page reloads while preserving QR/deep-link priority.
- German/English UI with compact language switcher.
- Home Assistant app repository folder aligned with the stable slug: `rptm_spoolman_helper/`.
- Public project documentation covering the motivation, upstream integrations, AI-assisted development note and dashboard preview.

### Release UX cleanup

- Removed the development-style third capture step and API operation table from normal capture workflows.
- Removed user-facing write-mode/debug counters from the stable interface.
- New captures, additional spools and refills now save with a normal **Save to Spoolman** action while backend validation remains automatic.
- Required Helper extra fields and choice values are prepared automatically during capture instead of requiring a separate approval step.

### Safety

- Server-side write allowlist remains active for supported operations.
- Critical changes are verified by read-back from Spoolman after execution.
- Archive/delete protection remains active while a spool is assigned through SpoolmanSync.
- Permanent deletion remains deliberately separated from normal archive workflows and requires explicit confirmation.
