# RPTM Spoolman Helper 1.1.1

RPTM Spoolman Helper is a Home Assistant companion interface for Spoolman. It keeps Spoolman as the inventory source of truth while presenting filament as **product line → color → physical spool/refill** and adding QR/label and SpoolmanSync workflows around it.

## Setup

1. Configure `spoolman_url` with the base URL of your Spoolman instance. The default `http://homeassistant.local:7912` remains convenient for browser links; inside Home Assistant the Helper automatically prefers the installed Spoolman app's Supervisor-provided internal DNS name, because `.local`/mDNS is not a reliable app-to-app transport. An explicitly configured IP or URL is used unchanged.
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

`active_tray` remains the exact dynamic slot assignment. For real AMS/external targets, the Helper maps the stable technical identity (printer serial plus AMS number, or external target) explicitly to an already existing native Spoolman `location`. Printer and AMS display names are aliases only and may be renamed without silently creating another Spoolman location. Virtual printers continue to use their virtual-location name. Individual tray numbers are never created by the Helper as native locations. Existing test/legacy tray-specific locations are never deleted automatically.

Only one component should own Spoolman's native `location` while a spool is assigned to a real AMS. SpoolmanSync has its own optional **Sync Spoolman location** feature which writes tray-specific names such as `Printer - AMS 1 Tray 4`. The Helper detects that setting and blocks conflicting AMS/location synchronization until it is disabled in SpoolmanSync. The exact slot continues to be tracked through `active_tray`.

A configurable default native location is used when an occupied Sync slot is cleared. From a spool, the destination can also be changed directly to another Sync slot or to any existing native Spoolman location. Normal native-location moves clear `active_tray`.

On the **Locations** page, an existing native Spoolman location can additionally be mapped to a virtual SpoolmanSync printer. New spools at that location and later direct moves to it keep an existing matching slot or use the first free virtual slot. This automatic slot selection applies only to explicitly mapped virtual printers; real AMS and external targets always require an explicit destination. If an existing spool cannot be assigned because SpoolmanSync is unavailable, the mapping is missing or all virtual slots are occupied, the move is rejected without partially changing `location` or `active_tray` and a visible message is shown.

Helper logs use SpoolmanSync's structured activity API for usage, assignment, tray-change and error events, with raw add-on logs only as a fallback.

The public app ships no installation-specific printer serials or aliases.

## Persistent data

The Helper stores local preferences such as aliases, display order, virtual-location mappings, QR base URL and label settings in `/data/helper-settings.json`. Inventory stays in Spoolman. The Helper stores its local preferences in the Home Assistant app data directory.

When deploying a local DEV build through Home Assistant's Samba app, use the current `local_apps` share. The legacy `addons` share currently points to the same directory. No `app_configs` share is required by RPTM Spoolman Helper.

## Backup

Home Assistant app backups include the app's `/data` volume. Back up Spoolman inventory according to your Spoolman installation.
