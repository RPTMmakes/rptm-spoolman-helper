# RPTM Spoolman Helper

Home Assistant companion app for guided Spoolman inventory management.

Version: **1.0.0**

## What it is

RPTM Spoolman Helper keeps **Spoolman as the inventory backend and source of truth**, but provides a workflow that is centered on how filament is handled in everyday use:

**product line → color → physical spool or refill**

Instead of working directly with Spoolman's internal filament/spool structure for every task, the Helper provides a focused interface for creating and correcting filament records, managing physical spools and refills, working with locations, assigning SpoolmanSync slots and creating compact QR/label links.

## Why it exists

The project started because the Spoolman backend already covered the inventory side well, while the desired day-to-day capture workflow was different. RPTM Spoolman Helper therefore acts as a companion UI rather than a replacement or fork of Spoolman.

New product lines are captured in two steps: first the shared product-line data, then colors and physical units. Saving is a normal application action; technical API validation remains in the backend instead of being exposed as a separate test/review screen.

Permanent deletion remains deliberately separated from normal archive/correction workflows and requires an additional confirmation.

See `DOCS.md` for setup, direct-link security notes and workflow details.
