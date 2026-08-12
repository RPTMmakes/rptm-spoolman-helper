# RPTM Spoolman Helper

RPTM Spoolman Helper is a Home Assistant app for managing Spoolman inventory without exposing Spoolman's internal filament/spool model in everyday workflows.

**Stable version: `1.0.0`**

## Highlights

- Guided **product line → color → physical spool/refill** workflows
- Add another spool of the same color or derive one or more new colors from an existing product line
- Per-spool purchase price, carrier/tare weight, partial stock and location handling
- Correct a spool's filament/color assignment without recreating the physical spool
- Archive, restore or deliberately delete spools with guarded previews and read-back checks
- Separate spool and refill views with search, filters, sorting and card/list layouts
- SpoolmanSync dashboard for real AMS units, external spool positions and virtual locations
- Assign/unassign spools to real, external and virtual SpoolmanSync slots while keeping the native location consistent
- Compact QR/deep links: `http://<home-assistant-host>:8765/rptm_sm-helper/s/<spool-id>`
- Built-in SVG thermal-label editor
- Home Assistant Ingress/sidebar support
- German and English interface

Spoolman remains the inventory source of truth. The Helper stores only its own UI/preferences data in the app's private `/data` directory.

## Requirements

- Home Assistant OS or another installation type with Home Assistant Apps/Supervisor support
- A reachable Spoolman instance
- `amd64` or `aarch64`
- SpoolmanSync is optional; it is required only for AMS/external/virtual-slot assignment features

## Installation

1. In Home Assistant open **Settings → Apps → Install app**.
2. Open repository management and add:

   `https://github.com/RPTMmakes/rptm-spoolman-helper`

3. Refresh the store if required.
4. Install **RPTM Spoolman Helper**.
5. In the app configuration set `spoolman_url` to your Spoolman base URL.
6. Start the app and open its Web UI.
7. In **Settings → Labels & direct links**, verify/save the Helper address before printing QR labels.

The default direct port is **8765** because the compact QR links use it.

## Network/security note

Port `8765` exposes the Helper directly to the local network so phones can open compact QR links without a long Home Assistant Ingress URL. Direct access does **not** pass through Home Assistant Ingress authentication. Use this only on a trusted LAN and do not expose/forward port `8765` to the Internet.

If you do not need compact direct QR links, disable/change the published port in Home Assistant and use Ingress only.

## Configuration

| Option | Default | Purpose |
| --- | --- | --- |
| `spoolman_url` | `http://homeassistant.local:7912` | Spoolman base URL; change for your setup |
| `spoolman_timeout` | `8` | HTTP timeout in seconds |
| `log_level` | `info` | App log verbosity |
| `write_enabled` | `true` | Enables controlled write workflows; destructive/sensitive actions still require preview and confirmation |

## Safety model

The Helper does not expose arbitrary generic Spoolman writes. Supported write operations are server-side allowlisted and use explicit preview/confirmation flows. Critical operations are read back from Spoolman after execution. Assigned spools are protected against archive/delete until their SpoolmanSync assignment is cleared.

## Stable and development channels

This public repository contains the stable LIVE app (`rptm_spoolman_helper`, direct port `8765`). Local development builds use the separate identity `rptm_spoolman_helper_dev` and direct port `8766`, allowing LIVE and DEV to coexist on one Home Assistant installation.

For local development via the Home Assistant Samba app, use the current `local_apps` share (legacy share name: `addons`). A local DEV checkout therefore belongs in `local_apps/rptm_spoolman_helper_dev`; the public Git repository itself keeps the app in the repository folder `rptm_spoolman_helper/`. The Helper does not require the `app_configs` share because its own persistent settings live in the app-private `/data` volume.

After `1.0.0`, new work starts at `1.0.1-dev.N` and is promoted to LIVE only after testing.

## License

The source code is released under the MIT License. RPTM.Makes branding and project artwork are documented separately in `ASSET-LICENSES.md`.
