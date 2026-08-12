# RPTM Spoolman Helper 1.0.0

RPTM Spoolman Helper is a Home Assistant companion interface for Spoolman. It keeps Spoolman as the inventory source of truth while presenting filament as **product line → color → physical spool/refill** and adding QR/label and SpoolmanSync workflows around it.

## Setup

1. Configure `spoolman_url` with the base URL of your Spoolman instance.
2. Keep `spoolman_timeout` at `8` seconds unless your network needs a different value.
3. Start the app and open the Web UI through Home Assistant Ingress.
4. Open **Settings → Labels & direct links** and verify/save the detected Helper address.
5. If SpoolmanSync is installed, open **Spoolman Sync** to review real AMS units, external positions and virtual locations.

## Capture model

The Helper intentionally presents inventory as **product line → color → physical unit**.

- **New capture** uses two steps: product-line master data, then colors and physical units.
- The final button saves the completed capture directly to Spoolman; there is no separate API-review step in the normal UI.
- **Add spool/refill** first selects the product line, then an existing or new color, and saves directly.
- **+ Spool** on a spool creates another physical unit of the exact same color.
- **+ Other color** derives a new color from the same product line while preserving the physical context (spool/refill/respool).
- The purchase price is stored per physical spool/refill, allowing bulk and later single purchases to have different prices.

Before any supported write is sent, the backend still validates the planned operations against the Helper's server-side allowlist and checks required Helper metadata. This validation is intentionally kept out of the normal capture UI.

## Spool lifecycle and corrections

- Archive is the normal path for consumed, given-away or damaged spools.
- Archived spools remain visible through **Active / Archived / All** filters and can be restored.
- A physical spool can be reassigned to another existing color/filament without deleting/recreating it.
- Permanent deletion is intended for mistakes/test records and always uses a separate confirmation flow.
- An orphaned old filament/color record can optionally be removed only when the server verifies no other spool uses it.
- Assigned SpoolmanSync spools must be unassigned before archive/delete.

## Writing data

The installed LIVE app is write-capable by design. Supported operations are restricted server-side rather than by a user-facing test switch. Critical changes are verified by reading them back from Spoolman after execution, and unrelated existing extra fields are preserved.

Permanent deletion is the exception: because it is irreversible, it keeps a separate explicit confirmation.

## QR and direct links

Stable spool QR links use:

`http://<home-assistant-host>:8765/rptm_sm-helper/s/<spool-id>`

The legacy `/s/<spool-id>` route remains accepted.

The direct port keeps the QR payload compact but does not use Home Assistant Ingress authentication. Only expose port `8765` to a trusted LAN. Do not port-forward it to the Internet.

## SpoolmanSync

When SpoolmanSync is available, the Helper can display real printers/AMS, external spool positions and virtual printers/locations; assign or unassign spools; and keep `active_tray` plus native Spoolman location consistent. SpoolmanSync logs are shown read-only.

Printer and AMS aliases are display preferences only. The public app ships no installation-specific printer serials or aliases.

## Persistent data

The Helper stores local preferences such as aliases, display order, virtual-location mappings, QR base URL and label settings in `/data/helper-settings.json`. Inventory stays in Spoolman. A LIVE app and a separately installed local DEV app have different `/data` volumes because they use different app identities.

When deploying a local DEV build through Home Assistant's Samba app, use the current `local_apps` share. The legacy `addons` share currently points to the same directory. No `app_configs` share is required by RPTM Spoolman Helper.

## Backup

Home Assistant app backups include the app's `/data` volume. Back up Spoolman inventory according to your Spoolman installation.
