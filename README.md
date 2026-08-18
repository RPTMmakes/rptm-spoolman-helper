# RPTM Spoolman Helper

RPTM Spoolman Helper is a Home Assistant companion app for Spoolman that focuses on the everyday workflow around product lines, colors and physical spools/refills while keeping Spoolman as the inventory source of truth.

**Stable version: `1.1.0`**

> **1.1.0:** adds location list view, prominent spool assignment, improved label editing/zoom/persistence, editable carrier presets, partial-stock capture for additional colors, dashboard KPI filters and external SpoolmanSync location mirroring.

## Why this project exists

RPTM Spoolman Helper started from a simple problem: I liked Spoolman as the
inventory backend, but I wanted a different workflow for actually adding and
managing filament in everyday use.

Instead of thinking primarily in Spoolman's internal filament and spool records,
the Helper follows the way I naturally organize filament:

**product line → color → physical spool or refill**

The goal is not to replace Spoolman. It is to provide a focused companion
interface for faster capture, corrections, refill handling, QR workflows and
SpoolmanSync assignments while keeping Spoolman as the source of truth.

## Preview

### Guided capture

The two-step capture flow starts with the shared product-line data and then adds one or more colors and physical spools/refills.

![Product-line capture in RPTM Spoolman Helper](screenshots/capture-product-line.png)

![Colors and physical units in RPTM Spoolman Helper](screenshots/capture-colors-units.png)

### Dashboard

![RPTM Spoolman Helper dashboard](screenshots/dashboard.png)

### Refills and respooled rolls

![Refill and respooled-roll workflow in RPTM Spoolman Helper](screenshots/refills.png)

## Highlights

- Guided **product line → color → physical spool/refill** workflows
- Two-step new-product capture with direct saving to Spoolman
- Add another spool of the same color or derive one or more new colors from an existing product line
- Per-spool purchase price, carrier/tare weight, partial stock and location handling
- Correct a spool's filament/color assignment without recreating the physical spool
- Archive, restore or deliberately delete spools; permanent deletion keeps an explicit confirmation
- Separate spool and refill views with search, filters, sorting and card/list layouts
- SpoolmanSync dashboard for real AMS units, external spool positions and virtual locations
- Assign/unassign spools to real, external and virtual SpoolmanSync slots while keeping the native location consistent
- Compact QR/deep links: `http://<home-assistant-host>:8765/rptm_sm-helper/s/<spool-id>`
- Built-in SVG thermal-label editor
- Home Assistant Ingress/sidebar support
- German and English interface

Spoolman remains the inventory source of truth. The Helper stores only its own UI/preferences data in the app's private `/data` directory.

## Requirements

- **Spoolman must be installed separately**; the Helper does not bundle or replace Spoolman. See the upstream project: https://github.com/Donkie/Spoolman
- **SpoolmanSync is optional** and is only needed for printer/AMS/external/virtual-slot features. See: https://github.com/gibz104/SpoolmanSync
- Home Assistant OS or another installation type with Home Assistant Apps/Supervisor support
- `amd64` or `aarch64`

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

## Safety model

Normal capture and maintenance actions are presented as normal application actions rather than API test steps. Before a write is sent, the backend still validates the requested operation against the Helper's supported server-side allowlist. Critical changes are read back from Spoolman after execution. Assigned spools are protected against archive/delete until their SpoolmanSync assignment is cleared, and permanent deletion requires an additional explicit confirmation.

## Stable and development channels

This public repository contains the stable LIVE app (`rptm_spoolman_helper`, direct port `8765`). Local development builds use the separate identity `rptm_spoolman_helper_dev` and direct port `8766`, allowing LIVE and DEV to coexist on one Home Assistant installation.

For local development via the Home Assistant Samba app, use the current `local_apps` share (legacy share name: `addons`). A local DEV checkout therefore belongs in `local_apps/rptm_spoolman_helper_dev`; the public Git repository itself keeps the app in the repository folder `rptm_spoolman_helper/`. The Helper does not require the `app_configs` share because its own persistent settings live in the app-private `/data` volume.

Development builds use semantic-versioned pre-releases (for example `1.2.0-dev.N`) and are promoted to LIVE only after testing.

## Upstream projects and integrations

RPTM Spoolman Helper is an independent companion application and is not a fork
of Spoolman or SpoolmanSync. Their source code is not bundled with this project.

- [Spoolman](https://github.com/Donkie/Spoolman) by Daniel Hultgren is used as
  the inventory backend. RPTM Spoolman Helper communicates with Spoolman
  through its REST API. Spoolman is licensed under the MIT License.
- [SpoolmanSync](https://github.com/gibz104/SpoolmanSync) is an optional
  integration used for printer, AMS/CFS and spool-assignment information.
  RPTM Spoolman Helper communicates with SpoolmanSync through its HTTP API.
  SpoolmanSync is licensed under the MIT License.

Spoolman and SpoolmanSync are independent projects. RPTM Spoolman Helper is
not affiliated with or endorsed by their respective maintainers.

## Development note

RPTM Spoolman Helper was designed, directed, tested and maintained by RPTM.Makes
with substantial AI-assisted development support.

AI tools were used during implementation, debugging, documentation and the
creation of selected project artwork. The maintainer reviewed and tested the
released functionality and remains responsible for the published project.

See `ASSET-LICENSES.md` for details about project artwork and branding.

## License

The source code is released under the MIT License. RPTM.Makes branding and
project artwork are documented separately in `ASSET-LICENSES.md`.
