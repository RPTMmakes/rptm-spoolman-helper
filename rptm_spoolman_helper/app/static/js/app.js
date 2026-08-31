"use strict";

const state = {
  settings: null,
  snapshot: null,
  catalog: null,
  locationPreferences: null,
  syncInventory: null,
  spools: [],
  deepLinkOpened: false,
  printerView: "dashboard",
  assignmentTarget: null,
  printerEditMode: false,
  collapsedPrinters: new Set(),
  views: {
    dashboard: localStorage.getItem("rptm.dashboard.view") || "cards",
    spools: localStorage.getItem("rptm.spools.view") || "cards",
    refills: localStorage.getItem("rptm.refills.view") || "cards",
  },
  sorts: {
    dashboard: localStorage.getItem("rptm.dashboard.sort") || "source",
    spools: localStorage.getItem("rptm.spools.sort") || "source",
    refills: localStorage.getItem("rptm.refills.sort") || "source",
  },
};

const PRINTER_ORDER_STORAGE_KEY = "rptm.printer.order";
const LOCATION_VIEW_STORAGE_KEY = "rptm.locations.view";
const BOOT_SESSION_STORAGE_KEY = "rptm.helper.boot.id";
const CARRIER_FILTER_STORAGE_KEY = "rptm.carriers.filter";
const CARRIER_SORT_STORAGE_KEY = "rptm.carriers.sort";
const LEGACY_STORAGE_KEYS = {
  boot: "rptm.dev.boot.id.v110",
  carrierFilter: "rptm.dev.carriers.filter.v110",
  carrierSort: "rptm.dev.carriers.sort.v110",
  kpiFilter: "rptm.spools.kpiFilter.v102",
};

const draftCarrierPresets = new Map();
const draftLocationNames = new Set();
let carrierSettingsDirty = false;
let autoSyncRunning = false;
let autoSyncLastRun = 0;
let autoSyncLastWarning = "";

const PRINTER_ALIASES = {};

const FILL_LABELS = { empty: "fill.empty", critical: "fill.critical", low: "fill.low", medium: "fill.medium", good: "fill.good" };

const FILL_RANGES = {
  empty: "0 %",
  critical: "1–9 %",
  low: "10–24 %",
  medium: "25–49 %",
  good: "50–100 %",
};

function cloneValue(value) {
  try {
    return structuredClone(value);
  } catch (_error) {
    return JSON.parse(JSON.stringify(value || {}));
  }
}

function migrateStoredValue(storage, currentKey, legacyKey) {
  try {
    const current = storage.getItem(currentKey);
    if (current != null) return current;
    const legacy = storage.getItem(legacyKey);
    if (legacy == null) return null;
    storage.setItem(currentKey, legacy);
    if (storage.getItem(currentKey) === legacy) storage.removeItem(legacyKey);
    return legacy;
  } catch (_error) {
    return null;
  }
}

function initializeStorageMigrations() {
  migrateStoredValue(sessionStorage, BOOT_SESSION_STORAGE_KEY, LEGACY_STORAGE_KEYS.boot);
  migrateStoredValue(localStorage, CARRIER_FILTER_STORAGE_KEY, LEGACY_STORAGE_KEYS.carrierFilter);
  migrateStoredValue(localStorage, CARRIER_SORT_STORAGE_KEY, LEGACY_STORAGE_KEYS.carrierSort);
  try {
    localStorage.removeItem(LEGACY_STORAGE_KEYS.kpiFilter);
  } catch (_error) {
    // Browser storage is optional.
  }
}

function apiUrl(path) {
  const base = (document.querySelector('meta[name="rptm-api-base"]')?.content || "/api").replace(/\/$/, "");
  return `${base}/${String(path).replace(/^\//, "")}`;
}

function staticUrl(path) {
  const base = (document.querySelector('meta[name="rptm-static-base"]')?.content || "/static").replace(/\/$/, "");
  return `${base}/${String(path).replace(/^\//, "")}`;
}

async function readJson(response) {
  let data = null;
  try {
    data = await response.json();
  } catch (_error) {
    data = null;
  }
  if (!response.ok) {
    const detail = data?.detail;
    if (detail && typeof detail === "object" && detail.key) {
      const error = new Error(t(detail.key, detail.params || {}));
      error.detail = detail;
      throw error;
    }
    const error = new Error(detail || `HTTP ${response.status}`);
    error.detail = detail;
    throw error;
  }
  return data;
}

function escapeText(value) {
  const span = document.createElement("span");
  span.textContent = String(value ?? "");
  return span.innerHTML;
}

function safeColor(value) {
  const color = String(value || "").replace(/[^0-9a-f]/gi, "").slice(0, 6);
  return color.length === 6 ? color.toUpperCase() : "6B7280";
}

function colorLuminance(value) {
  const color = safeColor(value);
  const channels = [0, 2, 4].map((index) => parseInt(color.slice(index, index + 2), 16) / 255);
  const linear = channels.map((channel) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4);
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function slotDotMarkup(spool, title = t("common.free")) {
  if (!spool) {
    return `<span class="slot-dot is-empty" title="${escapeText(title)}" aria-label="${escapeText(title)}"></span>`;
  }
  const color = safeColor(spool.color_hex);
  const darkClass = colorLuminance(color) < 0.18 ? " is-dark" : "";
  const label = title || spool.filament_name || `${t("common.spool")} ${spool.id}`;
  return `<span class="slot-dot is-occupied${darkClass}" style="--slot:#${color}" title="${escapeText(label)}" aria-label="${escapeText(label)}"></span>`;
}

function localizedFinish(value) {
  const raw = String(value || "Normal").trim() || "Normal";
  const key = {
    "Normal": "capture.finish_normal",
    "Matt": "capture.finish_matt",
    "Matte": "capture.finish_matt",
    "Silk": "capture.finish_silk",
    "Glänzend": "capture.finish_glossy",
    "Glaenzend": "capture.finish_glossy",
    "Glossy": "capture.finish_glossy",
    "Transparent": "capture.finish_transparent",
    "Glow": "capture.finish_glow",
    "Wood": "capture.finish_wood",
    "Marble": "capture.finish_marble",
    "Metallic": "capture.finish_metallic",
    "Dual-Colour": "capture.finish_dual_colour",
    "Dual-Color": "capture.finish_dual_colour",
    "Special": "capture.finish_special",
  }[raw];
  return key ? t(key) : raw;
}

function localizedCarrier(value) {
  const raw = String(value || "").trim();
  if (!raw || raw.toLocaleLowerCase("de-DE") === "nicht hinterlegt") return t("common.not_recorded");
  return raw;
}

function localizedSpoolForm(value) {
  const raw = String(value || "").trim();
  const key = {
    "Originalspule": "capture.original_spool",
    "Original spool": "capture.original_spool",
    "Refill auf Träger": "capture.refill_on_carrier",
    "Refill on carrier": "capture.refill_on_carrier",
    "Ungeöffnetes Refill": "capture.unopened_refill",
    "Unopened refill": "capture.unopened_refill",
    "Umgespulte Rolle": "capture.respooled_roll",
    "Respooled roll": "capture.respooled_roll",
  }[raw];
  return key ? t(key) : raw;
}

function localizedWeightSource(value) {
  const raw = String(value || "").trim();
  if (["Gemessen", "Measured", "measured"].includes(raw)) return t("common.measured");
  if (["Geschätzt", "Geschaetzt", "Estimated", "estimated"].includes(raw)) return t("common.estimated");
  return raw;
}

function formatNumber(value, digits = 0) {
  return Number(value || 0).toLocaleString(window.RPTM_I18N_META?.language === "en" ? "en-US" : "de-DE", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatWeight(grams) {
  const value = Number(grams || 0);
  if (value >= 1000) {
    return `${formatNumber(value / 1000, value % 1000 === 0 ? 1 : 2)} kg`;
  }
  return `${formatNumber(Math.round(value))} g`;
}

function activeDialogFeedback() {
  const dialogs = [...document.querySelectorAll("dialog[open]")];
  const activeDialog = dialogs[dialogs.length - 1];
  return activeDialog?.querySelector("[data-dialog-feedback]") || null;
}

function setFeedbackMessage(target, message, isError) {
  target.textContent = message;
  target.classList.toggle("error", isError);
  target.setAttribute("role", isError ? "alert" : "status");
  target.setAttribute("aria-live", isError ? "assertive" : "polite");
  target.hidden = false;
}

function showToast(message, isError = false) {
  const toast = document.getElementById("toast");
  if (!toast) return;
  const dialogFeedback = activeDialogFeedback();
  window.clearTimeout(showToast.dialogTimeout);
  if (dialogFeedback) {
    toast.classList.remove("visible");
    setFeedbackMessage(dialogFeedback, message, isError);
    showToast.dialogTimeout = window.setTimeout(() => { dialogFeedback.hidden = true; }, isError ? 6000 : 3800);
    return;
  }
  setFeedbackMessage(toast, message, isError);
  toast.classList.add("visible");
  window.clearTimeout(showToast.timeout);
  showToast.timeout = window.setTimeout(() => toast.classList.remove("visible"), isError ? 6000 : 3800);
}

function localizedChangeUnavailable() {
  return window.RPTM_I18N_META?.language === "en"
    ? "The requested change could not be saved."
    : "Die angeforderte Änderung konnte nicht gespeichert werden.";
}

function routeTo(page) {
  const panels = [...document.querySelectorAll("[data-page-panel]")];
  const target = panels.some((panel) => panel.dataset.pagePanel === page) ? page : "dashboard";
  panels.forEach((panel) => { panel.hidden = panel.dataset.pagePanel !== target; });
  document.querySelectorAll("[data-page]").forEach((link) => {
    const active = link.dataset.page === target;
    link.classList.toggle("active", active);
    active ? link.setAttribute("aria-current", "page") : link.removeAttribute("aria-current");
  });
  if (window.location.hash !== `#${target}`) history.replaceState(null, "", `#${target}`);
  localStorage.setItem("rptm.activePage", target);
  window.scrollTo({ top: 0, behavior: "instant" });
}

function accessibleLocationUrls() {
  const urls = [];
  const add = (value) => {
    const text = String(value || "").trim();
    if (text && !urls.includes(text)) urls.push(text);
  };
  try {
    if (window.top) add(window.top.location.href);
  } catch (_error) {
    // Home Assistant may sandbox ingress on another origin. The inner URL is
    // still checked below.
  }
  add(window.location.href);
  return urls;
}

function pageExists(page) {
  return Boolean(page) && [...document.querySelectorAll("[data-page-panel]")]
    .some((panel) => panel.dataset.pagePanel === page);
}

function publicDeepLinkRequest() {
  for (const href of accessibleLocationUrls()) {
    try {
      const url = new URL(href, window.location.origin);
      let spoolId = Number(url.searchParams.get("spool"));
      if (!Number.isFinite(spoolId) || spoolId <= 0) {
        // QR links are intentionally path based so Home Assistant cannot lose a
        // query string while opening an ingress/direct-app route. Both the old
        // /s/<id> form and the branded /rptm_sm-helper/s/<id> form are accepted.
        const match = url.pathname.match(/\/(?:rptm_sm-helper\/)?s\/(\d+)\/?$/i);
        spoolId = Number(match?.[1] || 0);
      }
      if (!Number.isFinite(spoolId) || spoolId <= 0) continue;
      const requestedPage = url.hash.replace(/^#/, "");
      return { spoolId, page: pageExists(requestedPage) ? requestedPage : "spulen" };
    } catch (_error) {
      // Ignore malformed or inaccessible candidate URLs.
    }
  }
  return null;
}

function handleRoute() {
  const deepLink = publicDeepLinkRequest();
  const storedPage = localStorage.getItem("rptm.activePage") || "";
  routeTo(deepLink?.page || window.location.hash.slice(1) || (pageExists(storedPage) ? storedPage : "dashboard"));
}

function setConnectionStatus(online, text) {
  const pill = document.getElementById("global-status");
  pill.classList.toggle("online", online);
  pill.classList.toggle("offline", !online);
  pill.querySelector("span:last-child").textContent = text;
}

function fillBadge(spool) {
  if (!["empty", "critical", "low"].includes(spool.stock_status)) return "";
  const tone = spool.stock_status === "low" ? "pink" : "red";
  return `<span class="badge ${tone}">${escapeText(t(FILL_LABELS[spool.stock_status]))}</span>`;
}

const METADATA_FIELD_LABELS = {
  is_refill: "spool.metadata.field_is_refill",
  carrier_type: "spool.metadata.field_carrier_type",
  spool_weight: "spool.metadata.field_spool_weight",
};

function missingMetadataFields(spool) {
  return Array.isArray(spool?.data_quality?.missing_fields)
    ? spool.data_quality.missing_fields.filter((field) => METADATA_FIELD_LABELS[field])
    : [];
}

function metadataAttentionLabel(spool) {
  const fields = missingMetadataFields(spool).map((field) => t(METADATA_FIELD_LABELS[field]));
  return fields.length ? t("spool.metadata.hint", { fields: fields.join(", ") }) : "";
}

function metadataAttentionBadge(spool) {
  const label = metadataAttentionLabel(spool);
  return label
    ? `<span class="badge orange" title="${escapeText(label)}">${escapeText(t("spool.metadata.badge"))}</span>`
    : "";
}

function normalizeAmsSlot(rawValue) {
  const rawSlot = Number(rawValue);
  if (!Number.isFinite(rawSlot)) return 0;
  // SpoolmanSync stores physical AMS trays as 1–4. Keep tray_0 as a
  // compatibility alias for the first slot, but never shift 1–4 upwards.
  if (rawSlot === 0) return 0;
  return Math.max(0, Math.min(3, rawSlot - 1));
}

function normalizeVirtualSlot(rawValue) {
  const rawSlot = Number(rawValue);
  if (!Number.isFinite(rawSlot)) return 0;
  // Virtual printers model shelves, dry boxes and cabinets and are not limited
  // to the four physical slots of a Bambu AMS.
  if (rawSlot === 0) return 0;
  return Math.max(0, rawSlot - 1);
}

function parseTrayKey(value, nativeLocation = "") {
  const text = String(value || "").trim();
  if (!text) return null;
  const preferences = currentLocationPreferences();
  const printerAliases = { ...PRINTER_ALIASES, ...(preferences.printer_aliases || {}) };
  const amsAliases = preferences.ams_aliases || {};

  const external = text.match(/(?:^|_)([A-Z0-9]{12,})(?:_|$).*external/i);
  if (external) {
    const serial = external[1].toUpperCase();
    const printer = printerAliases[serial] || t("spool.printer_serial", { serial: serial.slice(-6) });
    const groupKey = `${serial}:external`;
    return { serial, printer, type: "external", slot: 4, amsNumber: null, groupKey, amsName: amsAliases[groupKey] || t("spool.external") };
  }

  const virtual = text.match(/^(virtual_.+)_tray_(\d+)$/i);
  if (virtual) {
    const serial = virtual[1];
    const configuredName = serial.slice("virtual_".length).replaceAll("_", " ").trim();
    // The virtual-printer key is authoritative. A stale native location must
    // never rename a virtual location or get fed back into Spoolman.
    const printer = printerAliases[serial] || configuredName || t("printer.virtual_printer");
    const groupKey = `${serial}:ams:1`;
    return { serial, printer, type: "ams", slot: normalizeVirtualSlot(virtual[2]), amsNumber: 1, groupKey, amsName: amsAliases[groupKey] || t("printer.slots"), isVirtual: true };
  }

  const tray = text.match(/(?:^|_)([A-Z0-9]{12,})(?:_AMS_([A-Z0-9]+))?_tray_(\d+)$/i);
  if (tray) {
    const serial = tray[1].toUpperCase();
    const amsNumber = /^\d+$/.test(tray[2] || "") ? Number(tray[2]) : 1;
    const printer = printerAliases[serial] || t("spool.printer_serial", { serial: serial.slice(-6) });
    const groupKey = `${serial}:ams:${amsNumber}`;
    return { serial, printer, type: "ams", slot: normalizeAmsSlot(tray[3]), amsNumber, groupKey, amsName: amsAliases[groupKey] || `AMS ${amsNumber}` };
  }

  const friendlySlot = text.match(/^(.*?)\s*(?:·|-)\s*AMS\s*(\d+)\s*(?:·|-)?\s*(?:Slot|Tray)\s*(\d+)/i);
  if (friendlySlot) {
    const printer = friendlySlot[1].trim();
    const amsNumber = Number(friendlySlot[2]);
    const serial = printer;
    const groupKey = `${serial}:ams:${amsNumber}`;
    return { serial, printer, type: "ams", slot: normalizeAmsSlot(friendlySlot[3]), amsNumber, groupKey, amsName: amsAliases[groupKey] || `AMS ${amsNumber}` };
  }

  if (/extern/i.test(text)) {
    const printer = text.split(/[·-]/)[0].trim() || t("common.printer");
    const groupKey = `${printer}:external`;
    return { serial: printer, printer, type: "external", slot: 4, amsNumber: null, groupKey, amsName: amsAliases[groupKey] || t("spool.external") };
  }

  const simple = text.match(/tray[_:\- ]?(\d+)$/i);
  if (simple) {
    return { serial: "unknown", printer: t("spool.unknown_printer"), type: "ams", slot: normalizeAmsSlot(simple[1]), amsNumber: 1, groupKey: "unknown:ams:1", amsName: amsAliases["unknown:ams:1"] || "AMS 1" };
  }

  return { serial: text, printer: text, type: "unknown", slot: 0, amsNumber: null, groupKey: text, amsName: "" };
}

function friendlyTray(value) {
  const parsed = parseTrayKey(value);
  if (!parsed) return t("spool.not_assigned");
  if (parsed.type === "external") return `${parsed.printer} · ${parsed.amsName}`;
  if (parsed.type === "ams" && parsed.isVirtual) return `${parsed.printer} · Slot ${parsed.slot + 1}`;
  if (parsed.type === "ams") return `${parsed.printer} · ${parsed.amsName} · Slot ${parsed.slot + 1}`;
  return String(value);
}

function hasNativeLocation(value) {
  const location = String(value || "").trim();
  return Boolean(location) && !/^(UNSORTIERT|UNSORTED)$/i.test(location);
}

function effectiveLocation(spool) {
  if (String(spool?.effective_location || "").trim()) return String(spool.effective_location).trim();
  if (hasNativeLocation(spool?.location)) return String(spool.location).trim();
  const assignment = parseTrayKey(spool?.active_tray, spool?.location);
  if (assignment && ["ams", "external"].includes(assignment.type)) return friendlyTray(spool.active_tray);
  return String(spool?.location || "UNSORTIERT").trim() || "UNSORTIERT";
}

function usesLooseRefillVisual(spool) {
  if (!spool?.is_refill) return false;
  const form = String(spool?.spool_form || "").trim().toLocaleLowerCase("de-DE");
  return [
    "ungeöffnetes refill",
    "ungeoeffnetes refill",
    "unopened refill",
    "refill ohne träger",
    "refill ohne traeger",
  ].includes(form);
}

function spoolVisualSvg(spool, compact = false) {
  const colors = (Array.isArray(spool.multi_color_hexes) && spool.multi_color_hexes.length >= 2
    ? spool.multi_color_hexes.slice(0, 2)
    : [spool.color_hex]).map(safeColor);
  const color = colors[0];
  const uid = `s${spool.id}-${Math.random().toString(36).slice(2, 8)}`;
  const winding = Array.from({ length: 10 }, (_, index) => `<circle cx="80" cy="80" r="${31 + index * 3}"/>`).join("");
  const spokes = Array.from({ length: 6 }, (_, index) => `<line x1="80" y1="80" x2="80" y2="23" transform="rotate(${index * 60} 80 80)"/>`).join("");
  const screws = Array.from({ length: 4 }, (_, index) => `<circle cx="80" cy="14" r="2" transform="rotate(${index * 90} 80 80)"/>`).join("");
  const label = spool.is_refill ? "Refill" : t("spool.filament_spool");
  const multi = colors.length > 1;
  const allDark = colors.every((value) => colorLuminance(value) < 0.045);
  const windingOpacity = allDark && !multi ? 0 : 0.28;
  const highlightOpacity = allDark && !multi ? 0 : 0.08;
  const darkOutline = allDark && !multi ? '<circle cx="80" cy="80" r="61" fill="none" stroke="#8993aa" stroke-width="1.8" opacity=".9"/>' : "";
  let colorDefinition = "";
  let filamentFill = `#${color}`;
  if (multi) {
    filamentFill = `url(#filament-${uid})`;
    if (spool.multi_color_direction === "coaxial") {
      colorDefinition = `<radialGradient id="filament-${uid}" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#${colors[0]}"/><stop offset="62%" stop-color="#${colors[0]}"/><stop offset="63%" stop-color="#${colors[1]}"/><stop offset="100%" stop-color="#${colors[1]}"/></radialGradient>`;
    } else {
      colorDefinition = `<linearGradient id="filament-${uid}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#${colors[0]}"/><stop offset="49.5%" stop-color="#${colors[0]}"/><stop offset="50.5%" stop-color="#${colors[1]}"/><stop offset="1" stop-color="#${colors[1]}"/></linearGradient>`;
    }
  }

  if (usesLooseRefillVisual(spool)) {
    return `<svg viewBox="0 0 160 160" role="img" aria-label="${t("aria.spool_color", { kind: label, color: colors.join(" / ") })}">
      <defs>
        <clipPath id="coil-${uid}"><path d="M80 17a63 63 0 1 1 0 126a63 63 0 1 1 0-126Zm0 36a27 27 0 1 0 0 54a27 27 0 1 0 0-54Z" fill-rule="evenodd"/></clipPath>
        ${colorDefinition}
        <filter id="shadow-${uid}" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="8" stdDeviation="8" flood-color="#000" flood-opacity=".42"/></filter>
      </defs>
      <g filter="url(#shadow-${uid})"><circle cx="80" cy="80" r="63" fill="${filamentFill}"/><g clip-path="url(#coil-${uid})" fill="none" stroke="#000" stroke-opacity="${windingOpacity}" stroke-width="1.7">${winding}</g>${darkOutline}<circle cx="80" cy="80" r="28" fill="#b98a55" stroke="#dfb77d" stroke-width="7"/><circle cx="80" cy="80" r="15" fill="#4d3420"/></g>
    </svg>`;
  }

  return `<svg viewBox="0 0 160 160" role="img" aria-label="${t("aria.spool_color", { kind: label, color: colors.join(" / ") })}">
    <defs>
      <clipPath id="ring-${uid}"><path d="M80 21a59 59 0 1 1 0 118a59 59 0 1 1 0-118Zm0 22a37 37 0 1 0 0 74a37 37 0 1 0 0-74Z" fill-rule="evenodd"/></clipPath>
      ${colorDefinition}
      <radialGradient id="body-${uid}" cx="35%" cy="28%" r="75%"><stop offset="0" stop-color="#42485a"/><stop offset=".35" stop-color="#242838"/><stop offset=".72" stop-color="#111523"/><stop offset="1" stop-color="#070a12"/></radialGradient>
      <linearGradient id="rim-${uid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#606881"/><stop offset=".38" stop-color="#2d3346"/><stop offset="1" stop-color="#0a0e19"/></linearGradient>
      <radialGradient id="core-${uid}" cx="35%" cy="30%" r="72%"><stop offset="0" stop-color="#23283a"/><stop offset=".6" stop-color="#0c1020"/><stop offset="1" stop-color="#05070d"/></radialGradient>
      <filter id="shadow-${uid}" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="8" stdDeviation="8" flood-color="#000" flood-opacity=".42"/></filter>
    </defs>
    <g filter="url(#shadow-${uid})"><circle cx="80" cy="80" r="66" fill="url(#body-${uid})" stroke="#4d556b" stroke-width="1.5"/><g clip-path="url(#ring-${uid})"><circle cx="80" cy="80" r="61" fill="${filamentFill}"/><g fill="none" stroke="#000" stroke-opacity="${windingOpacity}" stroke-width="1.6">${winding}</g><ellipse cx="60" cy="51" rx="24" ry="14" fill="#fff" opacity="${highlightOpacity}" transform="rotate(-28 60 51)"/></g>${darkOutline}<circle cx="80" cy="80" r="66" fill="none" stroke="url(#rim-${uid})" stroke-width="6"/><circle cx="80" cy="80" r="52" fill="none" stroke="#0c0f18" stroke-width="2" opacity=".55"/><g stroke="#161b28" stroke-width="10" stroke-linecap="round">${spokes}</g><g stroke="#485067" stroke-width="1.2" stroke-linecap="round" opacity=".85">${spokes}</g><circle cx="80" cy="80" r="25" fill="url(#body-${uid})" stroke="#505771" stroke-width="1.4"/><circle cx="80" cy="80" r="15" fill="url(#core-${uid})" stroke="#69748f" stroke-width="4"/><circle cx="80" cy="80" r="5.8" fill="#02040a"/><g fill="#080b13" stroke="#59627b" stroke-width=".7">${screws}</g></g>
  </svg>`;
}
function spoolCard(spool) {
  const material = [spool.material, spool.material_variant, spool.finish !== "Normal" ? localizedFinish(spool.finish) : ""].filter(Boolean).join(" · ");
  const statusClass = `fill-${spool.stock_status}`;
  const badges = [
    spool.archived ? `<span class="badge archived">${escapeText(window.RPTM_I18N_META?.language === "en" ? "Archived" : "Archiviert")}</span>` : "",
    spool.assigned ? `<span class="badge cyan">${t("spool.assigned")}</span>` : "",
    spool.is_refill ? '<span class="badge pink">Refill</span>' : "",
    metadataAttentionBadge(spool),
    fillBadge(spool),
  ].join("");
  const link = state.settings?.spoolman_url ? `${state.settings.spoolman_url.replace(/\/$/, "")}/spool/${spool.id}` : "#";
  const percent = Math.max(0, Math.min(100, Number(spool.percent || 0)));

  const article = document.createElement("article");
  article.className = `spool-card${spool.archived ? " is-archived" : ""}`;
  article.dataset.spoolId = String(spool.id);
  article.tabIndex = 0;
  article.setAttribute("role", "button");
  article.setAttribute("aria-label", t("aria.open_spool", { id: spool.id }));
  article.innerHTML = `
    <div class="spool-card-top"><a class="spool-id" href="${escapeText(link)}" target="_blank" rel="noreferrer">#${escapeText(spool.id)} ↗</a><div class="spool-badges">${badges}</div></div>
    <div class="spool-card-main"><div class="spool-visual">${spoolVisualSvg(spool)}</div><div class="spool-title"><div class="spool-vendor">${escapeText(spool.vendor_name)}</div><h3>${escapeText(spool.filament_name)}</h3><div class="spool-sub">${escapeText(material || "–")}</div></div></div>
    <div class="assignment-line">${escapeText(friendlyTray(spool.active_tray))}</div>
    <div class="spool-progress"><div class="progress-head"><span>${t("spool.remaining")}</span><strong class="${statusClass}">${formatWeight(spool.remaining_weight)} / ${formatWeight(spool.initial_weight)} · ${formatNumber(percent, percent % 1 ? 1 : 0)} %</strong></div><div class="progress-track"><div class="progress-fill" style="--spool-color:#${safeColor(spool.color_hex)};width:${percent}%"></div></div></div>
    <div class="spool-meta"><div class="meta-chip"><span>${t("spool.location")}</span><strong>${escapeText(effectiveLocation(spool))}</strong></div><div class="meta-chip"><span>${t("spool.carrier")}</span><strong>${escapeText(localizedCarrier(spool.carrier_type))}</strong></div></div>
    ${metadataAttentionLabel(spool) ? `<div class="spool-data-hint" role="note">${escapeText(metadataAttentionLabel(spool))}</div>` : ""}`;
  return article;
}

function spoolTable(spools) {
  if (!spools.length) return `<div class="empty-state">${t("spool.no_spools")}</div>`;
  const rows = spools.map((spool) => {
    const material = [spool.material, spool.material_variant].filter(Boolean).join(" · ");
    return `<tr data-spool-id="${escapeText(spool.id)}"${spool.archived ? ' class="is-archived"' : ""} tabindex="0"><td><div class="list-spool"><div class="list-spool-visual">${spoolVisualSvg(spool, true)}</div><div><strong>#${escapeText(spool.id)} · ${escapeText(spool.filament_name)} ${metadataAttentionBadge(spool)}</strong><small>${escapeText(spool.vendor_name)}</small></div></div></td><td>${escapeText(material || "–")}</td><td>${escapeText(localizedFinish(spool.finish || "Normal"))}</td><td><strong class="fill-${spool.stock_status}">${formatWeight(spool.remaining_weight)} · ${formatNumber(spool.percent, spool.percent % 1 ? 1 : 0)} %</strong></td><td>${escapeText(effectiveLocation(spool))}</td><td>${escapeText(localizedCarrier(spool.carrier_type))}</td><td>${escapeText(friendlyTray(spool.active_tray))}</td></tr>`;
  }).join("");
  return `<table class="spool-table"><thead><tr><th>${t("spool.table.spool")}</th><th>${t("spool.table.material")}</th><th>${t("spool.table.finish")}</th><th>${t("spool.table.remaining")}</th><th>${t("spool.table.location")}</th><th>${t("spool.table.carrier")}</th><th>${t("spool.table.printer_slot")}</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function uniqueValues(spools, key) {
  return [...new Set(spools.map((spool) => String(spool[key] || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, "de"));
}

function options(values, allLabel) {
  return `<option value="">${escapeText(allLabel)}</option>${values.map((value) => `<option value="${escapeText(value)}">${escapeText(value)}</option>`).join("")}`;
}

function optionRows(rows, allLabel) {
  return `<option value="">${escapeText(allLabel)}</option>${rows.map((row) => `<option value="${escapeText(row.value)}">${escapeText(row.label)}</option>`).join("")}`;
}

function assignmentForSpool(spool) {
  const active = parseTrayKey(spool.active_tray, spool.location);
  if (active && ["ams", "external"].includes(active.type)) return active;
  const location = parseTrayKey(spool.location);
  return location && ["ams", "external"].includes(location.type) ? location : null;
}

function locationFilterRows() {
  const rows = [];
  const assignments = activeSpools().map(assignmentForSpool).filter(Boolean);
  if (assignments.some((assignment) => assignment.type === "ams")) {
    rows.push({ value: "assignment:ams", label: t("filter.location_ams_all") });
  }
  if (assignments.some((assignment) => assignment.type === "external")) {
    rows.push({ value: "assignment:external", label: t("filter.location_external_all") });
  }
  const printers = new Map();
  assignments.forEach((assignment) => {
    const key = assignment.serial || assignment.printer;
    if (key && assignment.printer) printers.set(key, assignment.printer);
  });
  [...printers.entries()]
    .sort((left, right) => left[1].localeCompare(right[1], "de"))
    .forEach(([key, label]) => rows.push({ value: `printer:${key}`, label }));

  uniqueValues(state.spools, "location")
    .filter((location) => !assignmentForSpool({ active_tray: "", location }))
    .forEach((location) => rows.push({ value: `location:${location}`, label: location }));
  return rows;
}

function filterTemplate(scope) {
  const lifecycleEnabled = ["dashboard", "spools", "refills"].includes(scope);
  return `<div class="filter-grid${lifecycleEnabled ? " has-lifecycle" : ""}">
    <label><span>${t("filter.search")}</span><input data-filter="search" placeholder="${t("filter.search_placeholder")}"></label>
    <label><span>${t("filter.vendor")}</span><select data-filter="vendor">${options(uniqueValues(state.spools, "vendor_name"), t("common.all"))}</select></label>
    <label><span>${t("filter.material")}</span><select data-filter="material">${options(uniqueValues(state.spools, "material"), t("common.all"))}</select></label>
    <label><span>${t("filter.location")}</span><select data-filter="location">${optionRows(locationFilterRows(), t("common.all"))}</select></label>
    ${lifecycleEnabled ? `<div class="lifecycle-filter"><span>${escapeText(window.RPTM_I18N_META?.language === "en" ? "Status" : "Status")}</span><input type="hidden" data-filter="lifecycle" value="active"><div class="status-segmented" role="group" aria-label="${escapeText(window.RPTM_I18N_META?.language === "en" ? "Spool status" : "Spulenstatus")}"><button type="button" data-lifecycle-value="active" class="active">${escapeText(window.RPTM_I18N_META?.language === "en" ? "Active" : "Aktiv")}</button><button type="button" data-lifecycle-value="archived">${escapeText(window.RPTM_I18N_META?.language === "en" ? "Archived" : "Archiviert")}</button><button type="button" data-lifecycle-value="all">${t("common.all")}</button></div></div>` : ""}
    <div class="filter-more">
      <label><span>${t("filter.subtype")}</span><select data-filter="subtype">${options(uniqueValues(state.spools, "material_variant"), t("common.all"))}</select></label>
      <label><span>${t("filter.finish")}</span><select data-filter="finish">${optionRows(uniqueValues(state.spools, "finish").map((value) => ({ value, label: localizedFinish(value) })), t("common.all"))}</select></label>
      <label><span>${t("filter.carrier")}</span><select data-filter="carrier">${options(uniqueValues(state.spools, "carrier_type"), t("common.all"))}</select></label>
      <label><span>${t("filter.assignment")}</span><select data-filter="assignment"><option value="">${t("common.all")}</option>${scope === "dashboard" ? `<option value="available">${t("helper.available_filter")}</option>` : ""}<option value="assigned">${t("filter.assigned")}</option><option value="stock">${t("filter.stock")}</option><option value="refill">${t("filter.refill")}</option><option value="normal">${t("filter.normal")}</option><option value="attention">${t("filter.needs_attention")}</option></select></label>
      <label><span>${t("filter.fill")}</span><select data-filter="fill"><option value="">${t("common.all")}</option><option value="empty">${t("fill.empty")} · 0 %</option><option value="critical">${t("fill.critical")} · 1–9 %</option><option value="low">${t("fill.low")} · 10–24 %</option><option value="medium">${t("fill.medium")} · 25–49 %</option><option value="good">${t("fill.good")} · 50–100 %</option></select></label>
    </div>
  </div><div class="filter-actions"><span class="result-count" data-result-count>–</span><div class="filter-actions-right"><label class="sort-control"><span>${t("filter.sort_label")}</span><select data-filter="sort"><option value="source">${t("filter.sort.source")}</option><option value="id-desc">${t("filter.sort.id_desc")}</option><option value="id-asc">${t("filter.sort.id_asc")}</option><option value="fill-asc">${t("filter.sort.fill_asc")}</option><option value="fill-desc">${t("filter.sort.fill_desc")}</option><option value="weight-asc">${t("filter.sort.weight_asc")}</option><option value="weight-desc">${t("filter.sort.weight_desc")}</option><option value="name-asc">${t("filter.sort.name_asc")}</option><option value="name-desc">${t("filter.sort.name_desc")}</option><option value="vendor-asc">${t("filter.sort.vendor_asc")}</option><option value="vendor-desc">${t("filter.sort.vendor_desc")}</option></select></label><button class="ghost-button reset-all-filters" type="button" data-reset-filter>${t("helper.reset_all_filters")}</button></div></div>`;
}

function setLifecycleFilter(panel, value = "active") {
  const normalized = ["active", "archived", "all"].includes(value) ? value : "active";
  const field = panel?.querySelector('[data-filter="lifecycle"]');
  if (field) field.value = normalized;
  panel?.querySelectorAll("[data-lifecycle-value]").forEach((button) => {
    const active = button.dataset.lifecycleValue === normalized;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  });
}

function resetFilterPanel(panel) {
  if (!panel) return;
  panel.querySelectorAll('input, select:not([data-filter="sort"])').forEach((control) => {
    control.value = control.dataset.filter === "lifecycle" ? "active" : "";
  });
  setLifecycleFilter(panel, "active");
}

function applyDashboardKpiFilter(filter) {
  const panel = document.querySelector('[data-filter-scope="dashboard"]');
  if (!panel) return;
  resetFilterPanel(panel);
  if (filter === "available") panel.querySelector('[data-filter="assignment"]').value = "available";
  else if (filter === "refill") panel.querySelector('[data-filter="assignment"]').value = "refill";
  else if (["critical", "low", "empty"].includes(filter)) panel.querySelector('[data-filter="fill"]').value = filter;
  renderScope("dashboard");
}

function initializeFilters() {
  document.querySelectorAll("[data-filter-scope]").forEach((panel) => {
    const scope = panel.dataset.filterScope;
    panel.innerHTML = filterTemplate(scope);
    const sortSelect = panel.querySelector('[data-filter="sort"]');
    if (sortSelect) sortSelect.value = state.sorts[scope] || "source";
    panel.querySelectorAll("input, select").forEach((input) => input.addEventListener("input", () => {
      if (input.dataset.filter === "sort") {
        state.sorts[scope] = input.value || "source";
        localStorage.setItem(`rptm.${scope}.sort`, state.sorts[scope]);
      }
      renderScope(scope);
    }));
    panel.querySelectorAll("[data-lifecycle-value]").forEach((button) => button.addEventListener("click", () => {
      setLifecycleFilter(panel, button.dataset.lifecycleValue);
      renderScope(scope);
    }));
    setLifecycleFilter(panel, "active");
    const resetButton = panel.querySelector("[data-reset-filter]");
    if (resetButton) {
      resetButton.addEventListener("click", () => {
        resetFilterPanel(panel);
        renderScope(scope);
      });
    }
  });
}

function sortSpools(spools, sortMode = "source") {
  const sorted = [...spools];
  const compareText = (left, right) => String(left || "").localeCompare(String(right || ""), "de", { sensitivity: "base", numeric: true });
  const compareNumber = (left, right) => Number(left || 0) - Number(right || 0);
  const comparators = {
    "id-desc": (a, b) => compareNumber(b.id, a.id),
    "id-asc": (a, b) => compareNumber(a.id, b.id),
    "fill-asc": (a, b) => compareNumber(a.percent, b.percent) || compareNumber(a.id, b.id),
    "fill-desc": (a, b) => compareNumber(b.percent, a.percent) || compareNumber(b.id, a.id),
    "weight-asc": (a, b) => compareNumber(a.remaining_weight, b.remaining_weight) || compareNumber(a.id, b.id),
    "weight-desc": (a, b) => compareNumber(b.remaining_weight, a.remaining_weight) || compareNumber(b.id, a.id),
    "name-asc": (a, b) => compareText(a.filament_name, b.filament_name) || compareNumber(a.id, b.id),
    "name-desc": (a, b) => compareText(b.filament_name, a.filament_name) || compareNumber(b.id, a.id),
    "vendor-asc": (a, b) => compareText(a.vendor_name, b.vendor_name) || compareText(a.filament_name, b.filament_name),
    "vendor-desc": (a, b) => compareText(b.vendor_name, a.vendor_name) || compareText(b.filament_name, a.filament_name),
  };
  return comparators[sortMode] ? sorted.sort(comparators[sortMode]) : sorted;
}

function filteredSpools(scope) {
  const panel = document.querySelector(`[data-filter-scope="${scope}"]`);
  if (!panel) return state.spools;
  const value = (name) => panel.querySelector(`[data-filter="${name}"]`)?.value || "";
  const search = value("search").trim().toLocaleLowerCase("de-DE");
  const exactId = search.match(/^#?(\d+)$/)?.[1] || null;
  const lifecycle = value("lifecycle") || "active";
  const sourceSpools = scope === "refills" ? state.spools.filter((spool) => spool.is_refill) : state.spools;
  const filtered = sourceSpools.filter((spool) => {
    const searchText = [spool.vendor_name, spool.filament_name, spool.material, spool.material_variant, spool.finish, spool.location, effectiveLocation(spool), spool.carrier_type, spool.active_tray, spool.color_hex].join(" ").toLocaleLowerCase("de-DE");
    const searchMatch = !search || (exactId ? String(spool.id) === exactId : searchText.includes(search));
    const assignment = value("assignment");
    const assignmentMatch = !assignment ||
      (assignment === "available" && !spool.is_refill && Number(spool.percent || 0) > 0) ||
      (assignment === "assigned" && spool.assigned) ||
      (assignment === "stock" && !spool.assigned) ||
      (assignment === "refill" && spool.is_refill) ||
      (assignment === "normal" && !spool.is_refill) ||
      (assignment === "attention" && Boolean(spool.data_quality?.needs_attention));
    const location = value("location");
    const spoolAssignment = assignmentForSpool(spool);
    const locationMatch = !location ||
      (location === "assignment:ams" && spoolAssignment?.type === "ams") ||
      (location === "assignment:external" && spoolAssignment?.type === "external") ||
      (location.startsWith("printer:") && (spoolAssignment?.serial || spoolAssignment?.printer) === location.slice(8)) ||
      (location.startsWith("location:") && spool.location === location.slice(9));
    const lifecycleMatch = lifecycle === "all" || (lifecycle === "archived" ? spool.archived : !spool.archived);
    return lifecycleMatch && searchMatch &&
      (!value("vendor") || spool.vendor_name === value("vendor")) &&
      (!value("material") || spool.material === value("material")) &&
      locationMatch &&
      (!value("subtype") || spool.material_variant === value("subtype")) &&
      (!value("finish") || spool.finish === value("finish")) &&
      (!value("carrier") || spool.carrier_type === value("carrier")) &&
      assignmentMatch &&
      (!value("fill") || spool.stock_status === value("fill"));
  });
  return sortSpools(filtered, value("sort") || state.sorts[scope] || "source");
}

function renderCollection(cardsId, listId, spools, view) {
  const cards = document.getElementById(cardsId);
  const list = document.getElementById(listId);
  cards.replaceChildren();
  if (spools.length) spools.forEach((spool) => cards.appendChild(spoolCard(spool)));
  else cards.innerHTML = `<div class="empty-state">${t("spool.no_spools")}</div>`;
  list.innerHTML = spoolTable(spools);
  cards.classList.toggle("hidden-view", view === "list");
  list.classList.toggle("active", view === "list");
}

function renderScope(scope) {
  const spools = filteredSpools(scope);
  const panel = document.querySelector(`[data-filter-scope="${scope}"]`);
  panel?.querySelector("[data-result-count]")?.replaceChildren(document.createTextNode(t("spool.results", { count: spools.length })));
  if (scope === "dashboard") renderCollection("dashboard-spool-cards", "dashboard-spool-list", spools, state.views.dashboard);
  if (scope === "spools") renderCollection("all-spool-cards", "all-spool-list", spools, state.views.spools);
  if (scope === "refills") renderCollection("refill-spool-cards", "refill-spool-list", spools, state.views.refills);
}

function setView(scope, view) {
  state.views[scope] = view;
  localStorage.setItem(`rptm.${scope}.view`, view);
  document.querySelectorAll(`[data-view-button="${scope}"]`).forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  renderScope(scope);
}

function activeSpools() {
  return state.spools.filter((spool) => !spool.archived);
}

function readCachedPrinterOrder() {
  try {
    const value = JSON.parse(localStorage.getItem(PRINTER_ORDER_STORAGE_KEY) || "[]");
    return Array.isArray(value) ? value.map(String).filter(Boolean) : [];
  } catch (_error) {
    return [];
  }
}

function cachePrinterOrder(order) {
  try {
    localStorage.setItem(PRINTER_ORDER_STORAGE_KEY, JSON.stringify((order || []).map(String).filter(Boolean)));
  } catch (_error) {
    // The persisted Helper preference remains authoritative when storage is unavailable.
  }
}

function effectivePrinterOrder(preferences = currentLocationPreferences()) {
  const configured = Array.isArray(preferences?.printer_order)
    ? preferences.printer_order.map(String).filter(Boolean)
    : [];
  return configured.length ? configured : readCachedPrinterOrder();
}

function decodedActiveTray(value) {
  const raw = String(value || "").trim();
  if (!raw || raw === "null" || raw === '""') return "";
  try {
    const parsed = JSON.parse(raw);
    return typeof parsed === "string" ? parsed : raw;
  } catch (_error) {
    return raw.replace(/^"|"$/g, "");
  }
}

function spoolByTrayKey() {
  const map = new Map();
  activeSpools().forEach((spool) => {
    const key = decodedActiveTray(spool.active_tray);
    if (key) map.set(key, spool);
  });
  return map;
}

function serialFromSyncPrinter(printer) {
  const candidates = [];
  (printer?.ams_units || []).forEach((ams) => (ams.trays || []).forEach((tray) => candidates.push(tray.unique_id, tray.entity_id)));
  (printer?.external_spools || []).forEach((tray) => candidates.push(tray.unique_id, tray.entity_id));
  candidates.push(printer?.prefix, printer?.entity_id);
  for (const candidate of candidates.filter(Boolean)) {
    const match = String(candidate).match(/[A-Z0-9]{12,}/i);
    if (match) return match[0].toUpperCase();
  }
  return String(printer?.prefix || printer?.entity_id || printer?.name || "unknown");
}

function fallbackPrinterGroups(spools = activeSpools()) {
  const preferences = currentLocationPreferences();
  const aliases = { ...PRINTER_ALIASES, ...(preferences.printer_aliases || {}) };
  const groups = new Map(Object.entries(aliases).map(([serial, name]) => [serial, {
    serial, name, isVirtual: serial.toLocaleLowerCase("en").startsWith("virtual_"),
    modules: [{ amsNumber: 1, name: preferences.ams_aliases?.[`${serial}:ams:1`] || "AMS 1", slots: Array(4).fill(null) }],
    externalSlots: [], source: "Spoolman",
  }]));
  spools.filter((spool) => spool.assigned).forEach((spool) => {
    const parsed = parseTrayKey(spool.active_tray, spool.location);
    if (!parsed || parsed.type === "unknown") return;
    const key = parsed.serial || parsed.printer;
    if (!groups.has(key)) groups.set(key, {
      serial: key, name: parsed.printer, isVirtual: Boolean(parsed.isVirtual),
      modules: [{ amsNumber: parsed.amsNumber || 1, name: parsed.amsName || "AMS 1", slots: [] }],
      externalSlots: [], source: "Spoolman",
    });
    const group = groups.get(key);
    if (parsed.type === "external") group.externalSlots = [{ trayNumber: 1, spool }];
    else {
      let module = group.modules.find((item) => item.amsNumber === (parsed.amsNumber || 1));
      if (!module) { module = { amsNumber: parsed.amsNumber || 1, name: parsed.amsName || `AMS ${parsed.amsNumber || 1}`, slots: [] }; group.modules.push(module); }
      while (module.slots.length <= parsed.slot) module.slots.push(null);
      module.slots[parsed.slot] = spool;
    }
  });
  groups.forEach((group) => {
    group.amsSlots = group.modules.flatMap((module) => module.slots);
    group.amsName = group.modules[0]?.name || (group.isVirtual ? t("printer.slots") : "AMS 1");
    group.external = group.externalSlots[0]?.spool || null;
    group.hasExternal = group.externalSlots.length > 0;
  });
  return [...groups.values()];
}

function printerGroups(spools = activeSpools()) {
  const preferences = currentLocationPreferences();
  const trayMap = spoolByTrayKey();
  const inventory = state.syncInventory;
  let groups = [];
  if (inventory?.available && Array.isArray(inventory.printers)) {
    groups = inventory.printers.map((printer) => {
      const isVirtual = Boolean(printer.is_virtual) || String(printer.brand || "").toLowerCase() === "virtual";
      const serial = isVirtual ? `virtual_${printer.name}` : serialFromSyncPrinter(printer);
      const name = preferences.printer_aliases?.[serial] || printer.name || serial;
      const modules = (printer.ams_units || []).map((ams, moduleIndex) => {
        const amsNumber = Number(ams.ams_number || moduleIndex + 1);
        const amsKey = `${serial}:ams:${amsNumber}`;
        const slots = (ams.trays || []).map((tray, slotIndex) => {
          const key = String(tray.unique_id || tray.entity_id || "");
          return {
            trayNumber: Number(tray.tray_number || slotIndex + 1),
            key,
            spool: trayMap.get(key) || (tray.assigned_spool?.id ? spoolById(tray.assigned_spool.id) : null),
          };
        });
        return { amsNumber, name: preferences.ams_aliases?.[amsKey] || ams.name || (isVirtual ? t("printer.slots") : `AMS ${amsNumber}`), slots };
      });
      const externalSlots = isVirtual ? [] : (printer.external_spools || []).map((tray, index) => {
        const key = String(tray.unique_id || tray.entity_id || "");
        return { trayNumber: Number(tray.tray_number || index + 1), key, spool: trayMap.get(key) || (tray.assigned_spool?.id ? spoolById(tray.assigned_spool.id) : null) };
      });
      const group = { serial, name, isVirtual, modules, externalSlots, source: "SpoolmanSync", syncId: printer.entity_id || serial };
      group.amsSlots = modules.flatMap((module) => module.slots.map((slot) => slot.spool));
      group.amsName = modules[0]?.name || (isVirtual ? t("printer.slots") : "AMS 1");
      group.external = externalSlots[0]?.spool || null;
      group.hasExternal = externalSlots.length > 0;
      return group;
    });
  } else {
    groups = fallbackPrinterGroups(spools);
  }
  const order = effectivePrinterOrder(preferences);
  const index = new Map(order.map((serial, position) => [serial, position]));
  return groups.sort((a, b) => {
    const aIndex = index.has(a.serial) ? index.get(a.serial) : Number.MAX_SAFE_INTEGER;
    const bIndex = index.has(b.serial) ? index.get(b.serial) : Number.MAX_SAFE_INTEGER;
    return aIndex - bIndex || a.name.localeCompare(b.name, window.RPTM_I18N_META?.language === "en" ? "en" : "de");
  });
}

function groupsForView(view = state.printerView) {
  const groups = printerGroups();
  return view === "virtual" ? groups.filter((group) => group.isVirtual) : groups.filter((group) => !group.isVirtual);
}

function groupSlotCount(group) {
  return group.modules.reduce((sum, module) => sum + module.slots.length, 0) + group.externalSlots.length;
}

function groupOccupiedCount(group) {
  return group.modules.reduce((sum, module) => sum + module.slots.filter((slot) => Boolean(slot.spool)).length, 0) + group.externalSlots.filter((slot) => Boolean(slot.spool)).length;
}

function renderDashboardSlots() {
  const container = document.getElementById("dashboard-slots");
  const groups = printerGroups();
  if (!groups.length) { container.innerHTML = `<div class="empty-state">${t("printer.no_printers")}</div>`; return; }
  container.innerHTML = groups.map((group) => {
    const allSlots = [...group.modules.flatMap((module) => module.slots.map((slot) => slot.spool)), ...group.externalSlots.map((slot) => slot.spool)];
    const dots = allSlots.map((spool) => slotDotMarkup(spool, spool?.filament_name || t("common.free"))).join("");
    return `<div class="printer-mini"><div><strong>${escapeText(group.name)}</strong><small>${t("printer.slots_occupied", { occupied: allSlots.filter(Boolean).length, total: allSlots.length })}</small></div><div class="slot-dots">${dots}</div></div>`;
  }).join("");
}

function assignmentAttributes(group, type, amsNumber, slotNumber) {
  return `data-assignment-serial="${escapeText(group.serial)}" data-assignment-name="${escapeText(group.name)}" data-assignment-type="${type}" data-assignment-ams="${Number(amsNumber || 1)}"${slotNumber ? ` data-assignment-slot="${slotNumber}"` : ""}`;
}

function clearAssignmentButtonMarkup(group, type, amsNumber, slotNumber, spool, className = "text-button danger-text") {
  if (!spool) return "";
  const attrs = assignmentAttributes(group, type, amsNumber, slotNumber);
  const label = t("printer.unassign_spool");
  return `<button class="${className}" ${attrs} data-current-spool-id="${spool.id}" data-assignment-clear="true" type="button" aria-label="${escapeText(label)}" title="${escapeText(label)}"><span aria-hidden="true">×</span></button>`;
}

function assignmentButtonMarkup(group, type, amsNumber, slotNumber, spool, showClear = true) {
  const attrs = assignmentAttributes(group, type, amsNumber, slotNumber);
  if (spool) {
    const remove = showClear ? `<button class="text-button danger-text" ${attrs} data-current-spool-id="${spool.id}" data-assignment-clear="true" type="button">${escapeText(t("printer.unassign_spool"))}</button>` : "";
    return `<div class="slot-actions"><button class="secondary-button compact-button" data-open-spool-assignment="${escapeText(spool.id)}" type="button">${escapeText(localText("Ziel ändern", "Change destination"))}</button>${remove}</div>`;
  }
  return `<div class="slot-actions"><button class="secondary-button compact-button" ${attrs} type="button">${escapeText(t("printer.assign_spool"))}</button></div>`;
}

function printerSlotCard(group, module, slot) {
  const spool = slot.spool;
  const number = slot.trayNumber;
  if (!spool) return `<article class="ams-slot-card is-free"><div class="ams-slot-top"><span>Slot ${number}</span><strong>${t("common.free")}</strong></div><div class="ams-free-symbol" aria-hidden="true"></div><div class="ams-slot-copy"><strong>${t("printer.slot_free")}</strong><small>${t("printer.no_spool_assigned")}</small></div>${assignmentButtonMarkup(group, "ams", module.amsNumber, number, null)}</article>`;
  const percent = Math.max(0, Math.min(100, Number(spool.percent || 0)));
  return `<article class="ams-slot-card is-occupied"><div class="ams-slot-top"><span>Slot ${number}</span><span class="ams-slot-state"><strong>${t("common.occupied")}</strong>${clearAssignmentButtonMarkup(group, "ams", module.amsNumber, number, spool, "slot-clear-button")}</span></div><div class="ams-slot-spool">${spoolVisualSvg(spool, true)}</div><div class="ams-slot-copy"><strong>${escapeText(spool.vendor_name)} · ${escapeText(spool.filament_name)}</strong><small>Spule #${escapeText(spool.id)} · ${formatWeight(spool.remaining_weight)} · ${formatNumber(percent, percent % 1 ? 1 : 0)} %</small></div>${assignmentButtonMarkup(group, "ams", module.amsNumber, number, spool, false)}</article>`;
}

function externalSpoolPanel(group) {
  if (!group.externalSlots.length) return "";
  return group.externalSlots.map((slot) => {
    const spool = slot.spool;
    if (!spool) return `<section class="external-spool external-spool-compact"><div class="external-spool-empty-row"><div><strong>${t("spool.external")}</strong><small>${t("printer.no_spool_assigned")}</small></div><span class="external-state free">${t("common.free")}</span>${assignmentButtonMarkup(group, "external", 1, null, null)}</div></section>`;
    const percent = Math.max(0, Math.min(100, Number(spool.percent || 0)));
    return `<details class="external-spool" open><summary><span>${t("spool.external")}</span><span class="external-state occupied">${t("common.occupied")}</span></summary><div class="external-spool-content"><div class="external-spool-visual">${spoolVisualSvg(spool, true)}</div><div><strong>#${escapeText(spool.id)} · ${escapeText(spool.filament_name)}</strong><small>${escapeText(spool.vendor_name)} · ${formatWeight(spool.remaining_weight)} · ${formatNumber(percent, percent % 1 ? 1 : 0)} %</small></div>${assignmentButtonMarkup(group, "external", 1, null, spool)}</div></details>`;
  }).join("");
}

function compactSlotLabel(spool) { return spool ? `${spool.vendor_name} · ${spool.filament_name}` : t("common.free"); }

function compactPrinterSummary(group) {
  const slots = [];
  group.modules.forEach((module) => module.slots.forEach((slot) => slots.push(`<span class="printer-compact-slot"><b>${group.modules.length > 1 ? `A${module.amsNumber}/` : ""}S${slot.trayNumber}</b><span>${escapeText(compactSlotLabel(slot.spool))}</span></span>`)));
  group.externalSlots.forEach((slot) => slots.push(`<span class="printer-compact-slot"><b>${escapeText(t("printer.external_short"))}</b><span>${escapeText(compactSlotLabel(slot.spool))}</span></span>`));
  return `<div class="printer-compact-summary" aria-label="${escapeText(t("printer.compact_summary"))}">${slots.join("")}</div>`;
}

function printerMoveControls(group, index, total) {
  if (!state.printerEditMode) return "";
  return `<span class="printer-order-controls"><button class="icon-button" data-move-printer="up" data-move-printer-serial="${escapeText(group.serial)}" type="button" aria-label="${escapeText(t("printer.move_up"))}"${index === 0 ? " disabled" : ""}>↑</button><button class="icon-button" data-move-printer="down" data-move-printer-serial="${escapeText(group.serial)}" type="button" aria-label="${escapeText(t("printer.move_down"))}"${index === total - 1 ? " disabled" : ""}>↓</button><button class="secondary-button compact-button" data-edit-printer="${escapeText(group.serial)}" type="button">${escapeText(t("common.edit"))}</button></span>`;
}

function printerGroupMarkup(group, index, groups) {
  const collapsed = state.collapsedPrinters.has(group.serial);
  const sourceLabel = group.isVirtual ? t("printer.virtual_printer") : "SpoolmanSync";
  const modules = group.modules.map((module) => {
    const occupied = module.slots.filter((slot) => Boolean(slot.spool)).length;
    const slots = module.slots.map((slot) => printerSlotCard(group, module, slot)).join("");
    return `<section class="ams-module"><header class="ams-module-head"><div><h3>${escapeText(module.name)}</h3><span>${t("printer.native_assignments")}</span></div><strong>${t("printer.overview_occupied", { occupied, total: module.slots.length })}</strong></header><div class="ams-slot-grid${group.isVirtual ? " virtual-slot-grid" : ""}">${slots}</div></section>`;
  }).join("");
  const firstModule = group.modules[0];
  const amsKey = `${group.serial}:ams:${firstModule?.amsNumber || 1}`;
  return `<article class="printer-unit${collapsed ? " is-collapsed" : ""}${state.printerEditMode ? " is-editing" : ""}" data-printer-serial="${escapeText(group.serial)}"><header class="printer-unit-head"><div class="printer-heading"><button class="printer-collapse-button" data-toggle-printer-collapse="${escapeText(group.serial)}" type="button" aria-expanded="${String(!collapsed)}"><svg aria-hidden="true" viewBox="0 0 20 20"><path d="m4 7 6 6 6-6"/></svg></button><div><h2>${escapeText(group.name)}</h2><p>${escapeText(group.isVirtual ? t("printer.virtual_slots", { count: groupSlotCount(group) }) : (group.serial || t("printer.no_serial")))}</p></div></div><div class="printer-head-actions"><span class="badge cyan">${escapeText(sourceLabel)}</span>${printerMoveControls(group, index, groups.length)}</div></header>${compactPrinterSummary(group)}<div class="printer-expanded-content"><div class="printer-inline-edit" data-printer-edit-panel="${escapeText(group.serial)}" hidden><label><span>${escapeText(t("printer.display_name"))}</span><input data-inline-printer-name value="${escapeText(group.name)}"></label>${firstModule ? `<label><span>${escapeText(t("printer.ams_display_name"))}</span><input data-inline-ams-name data-ams-key="${escapeText(amsKey)}" value="${escapeText(firstModule.name)}"></label>` : ""}<small class="printer-alias-note">${escapeText(t("printer.alias_only_help"))}</small><div class="capture-actions compact-actions"><button class="secondary-button" data-cancel-printer-edit type="button">${escapeText(t("common.cancel"))}</button><button class="primary-button" data-save-printer-edit type="button">${escapeText(t("common.save"))}</button></div></div>${modules}${externalSpoolPanel(group)}</div></article>`;
}

function renderPrinterPage() {
  const real = groupsForView("dashboard");
  const virtual = groupsForView("virtual");
  [["printer-grid", real, "printer-overview-count"], ["virtual-printer-grid", virtual, "virtual-printer-overview-count"]].forEach(([id, groups, countId]) => {
    const container = document.getElementById(id);
    if (!container) return;
    const count = document.getElementById(countId);
    if (count) count.textContent = t("printer.overview_occupied", { occupied: groups.reduce((sum, group) => sum + groupOccupiedCount(group), 0), total: groups.reduce((sum, group) => sum + groupSlotCount(group), 0) });
    container.innerHTML = groups.length ? groups.map((group, index) => printerGroupMarkup(group, index, groups)).join("") : `<div class="card empty-state">${escapeText(id === "virtual-printer-grid" ? t("printer.no_assignments") : t("printer.no_printers"))}</div>`;
  });
  const current = groupsForView();
  const editModeButton = document.getElementById("toggle-printer-edit-mode");
  if (editModeButton) { editModeButton.textContent = t(state.printerEditMode ? "printer.finish_editing" : "printer.edit_dashboard"); editModeButton.classList.toggle("active", state.printerEditMode); }
  const collapseButton = document.getElementById("toggle-all-printers");
  if (collapseButton) { const allCollapsed = current.length > 0 && current.every((group) => state.collapsedPrinters.has(group.serial)); collapseButton.textContent = t(allCollapsed ? "printer.expand_all" : "printer.collapse_all"); collapseButton.dataset.allCollapsed = String(allCollapsed); }
}


async function persistHelperPreferences(preferences, { notify = true, reload = false } = {}) {
  const response = await fetch(apiUrl("helper/location-settings"), {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(preferences),
  });
  state.locationPreferences = await readJson(response);
  cachePrinterOrder(state.locationPreferences?.printer_order || []);
  if (state.catalog) state.catalog.location_preferences = state.locationPreferences;
  if (notify) showToast(t("location.settings_saved"));
  if (reload) await loadSpoolman(false);
  return state.locationPreferences;
}

function assignmentTargetFromButton(button) {
  return {
    destination_type: "sync",
    printer_serial: button.dataset.assignmentSerial,
    printer_name: button.dataset.assignmentName || null,
    assignment_type: button.dataset.assignmentType,
    ams_number: Number(button.dataset.assignmentAms || 1),
    slot_number: button.dataset.assignmentSlot ? Number(button.dataset.assignmentSlot) : null,
    spool_id: button.dataset.assignmentClear === "true" ? null : Number(button.dataset.currentSpoolId || 0) || null,
    clear: button.dataset.assignmentClear === "true",
  };
}

function assignmentTargetLabel(target) {
  const group = printerGroups().find((item) => item.serial === target.printer_serial);
  const printer = group?.name || target.printer_serial;
  if (target.assignment_type === "external") return `${printer} · ${t("spool.external")}`;
  if (group?.isVirtual) return `${printer} · Slot ${target.slot_number}`;
  const module = group?.modules?.find((item) => Number(item.amsNumber) === Number(target.ams_number));
  return `${printer} · ${module?.name || `AMS ${target.ams_number}`} · Slot ${target.slot_number}`;
}

function assignmentSpoolOptions(filter = "", selectedId = null) {
  const locale = document.documentElement.lang || "de";
  const query = String(filter || "").trim().toLocaleLowerCase(locale);
  return activeSpools()
    .filter((spool) => {
      if (!query) return true;
      return [
        spool.id,
        spool.vendor_name,
        spool.product_line,
        spool.filament_name,
        spool.color_name,
        spool.material,
        spool.material_variant,
        spool.material_additives,
        spool.finish,
        spool.color_hex,
        ...(Array.isArray(spool.multi_color_hexes) ? spool.multi_color_hexes : []),
      ].some((value) => String(value || "").toLocaleLowerCase(locale).includes(query));
    })
    .sort((a, b) => `${a.vendor_name} ${a.filament_name}`.localeCompare(`${b.vendor_name} ${b.filament_name}`, locale))
    .map((spool) => {
      const assignment = spool.assigned ? ` · ${effectiveLocation(spool)}` : "";
      const label = `#${spool.id} · ${spool.vendor_name} · ${spool.filament_name} · ${formatWeight(spool.remaining_weight)}${assignment}`;
      return `<option value="${spool.id}"${Number(selectedId) === Number(spool.id) ? " selected" : ""}>${escapeText(label)}</option>`;
    }).join("");
}

function assignmentDestinationOptions(spool) {
  const current = decodedActiveTray(spool?.active_tray);
  const syncRows = [];
  printerGroups().forEach((group) => {
    group.modules.forEach((module) => module.slots.forEach((slot) => {
      const payload = encodeURIComponent(JSON.stringify({ destination_type: "sync", printer_serial: group.serial, printer_name: group.name, assignment_type: "ams", ams_number: module.amsNumber, slot_number: slot.trayNumber }));
      const label = `${group.name} · ${group.isVirtual ? "" : `${module.name} · `}Slot ${slot.trayNumber}${slot.spool && Number(slot.spool.id) !== Number(spool.id) ? ` · belegt mit #${slot.spool.id}` : ""}`;
      syncRows.push({ payload, label, selected: slot.key === current });
    }));
    group.externalSlots.forEach((slot) => {
      const payload = encodeURIComponent(JSON.stringify({ destination_type: "sync", printer_serial: group.serial, printer_name: group.name, assignment_type: "external", ams_number: 1, slot_number: null }));
      syncRows.push({ payload, label: `${group.name} · ${t("spool.external")}${slot.spool && Number(slot.spool.id) !== Number(spool.id) ? ` · belegt mit #${slot.spool.id}` : ""}`, selected: slot.key === current });
    });
  });
  const nativeRows = [...new Set((state.catalog?.configured_locations || state.catalog?.locations || []).map(String).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, document.documentElement.lang || "de"))
    .map((location) => ({
      payload: encodeURIComponent(JSON.stringify({ destination_type: "location", target_location: location })),
      label: location,
      selected: !current && String(spool?.location || "") === location,
    }));
  const syncOptions = syncRows.map((row) => `<option value="${escapeText(row.payload)}"${row.selected ? " selected" : ""}>${escapeText(row.label)}</option>`).join("");
  const nativeOptions = nativeRows.map((row) => `<option value="${escapeText(row.payload)}"${row.selected ? " selected" : ""}>${escapeText(row.label)}</option>`).join("");
  return `<option value="">${escapeText(localText("Ziel auswählen", "Select destination"))}</option><optgroup label="${escapeText(localText("Spoolman Sync", "Spoolman Sync"))}">${syncOptions}</optgroup><optgroup label="${escapeText(localText("Lagerorte", "Locations"))}">${nativeOptions}</optgroup>`;
}

function openSpoolAssignmentForId(spoolId) {
  const spool = spoolById(spoolId);
  if (!spool) return;
  const dialog = document.getElementById("assignment-dialog");
  const content = document.getElementById("assignment-dialog-content");
  const current = decodedActiveTray(spool.active_tray);
  content.innerHTML = `<span class="eyebrow">${escapeText(t("printer.assignment"))}</span><h2>#${escapeText(spool.id)} · ${escapeText(spool.filament_name)}</h2><p class="muted">${escapeText(localText("Wähle einen realen/virtuellen Sync-Slot oder direkt einen normalen Spoolman-Lagerort.", "Choose a real/virtual Sync slot or a regular Spoolman location directly."))}</p><label><span>${escapeText(localText("Neues Ziel", "New destination"))}</span><select id="fixed-spool-assignment-target">${assignmentDestinationOptions(spool)}</select></label><div class="capture-actions"><button class="secondary-button" data-close-assignment-dialog type="button">${escapeText(t("common.cancel"))}</button>${current ? `<button class="secondary-button danger-text" data-save-fixed-unassign="${escapeText(spool.id)}" type="button">${escapeText(t("printer.unassign_spool"))}</button>` : ""}<button class="primary-button" data-save-fixed-assignment="${escapeText(spool.id)}" type="button">${escapeText(localText("Ziel übernehmen", "Apply destination"))}</button></div>`;
  dialog.showModal();
}

function fixedAssignmentTarget(spoolId, clear = false) {
  const spool = spoolById(spoolId);
  if (!spool) return null;
  if (clear) {
    const parsed = parseTrayKey(spool.active_tray, spool.location);
    if (!parsed || !["ams", "external"].includes(parsed.type)) return null;
    return { destination_type: "sync", printer_serial: parsed.serial, printer_name: parsed.printer || null, assignment_type: parsed.type, ams_number: parsed.amsNumber || 1, slot_number: parsed.type === "ams" ? parsed.slot + 1 : null, spool_id: null, fixed_spool_id: Number(spoolId), clear: true };
  }
  const select = document.getElementById("fixed-spool-assignment-target");
  if (!select?.value) return null;
  try {
    const target = JSON.parse(decodeURIComponent(select.value));
    return { ...target, spool_id: Number(spoolId), fixed_spool_id: Number(spoolId), clear: false };
  } catch (_error) { return null; }
}

function openAssignmentDialog(button) {
  const target = assignmentTargetFromButton(button);
  state.assignmentTarget = target;
  const dialog = document.getElementById("assignment-dialog");
  const content = document.getElementById("assignment-dialog-content");
  const targetLabel = assignmentTargetLabel(target);
  if (target.clear) {
    content.innerHTML = `<span class="eyebrow">${escapeText(t("printer.assignment"))}</span><h2>${escapeText(targetLabel)}</h2><p class="muted">${escapeText(t("printer.unassign_help"))}</p><div class="capture-actions"><button class="secondary-button" data-close-assignment-dialog type="button">${escapeText(t("common.cancel"))}</button><button class="primary-button danger-button" id="save-assignment" type="button">${escapeText(t("printer.unassign_spool"))}</button></div>`;
  } else {
    content.innerHTML = `<span class="eyebrow">${escapeText(t("printer.assignment"))}</span><h2>${escapeText(targetLabel)}</h2><p class="muted">${escapeText(t("printer.assignment_picker_help"))}</p><label><span>${escapeText(t("common.search"))}</span><input id="assignment-spool-search" type="search" placeholder="${escapeText(t("printer.search_spools"))}"></label><label><span>${escapeText(t("common.spool"))}</span><select id="assignment-spool-select" size="10">${assignmentSpoolOptions("", target.spool_id)}</select></label><div class="capture-actions"><button class="secondary-button" data-close-assignment-dialog type="button">${escapeText(t("common.cancel"))}</button><button class="primary-button" id="save-assignment" type="button">${escapeText(t("printer.assign"))}</button></div>`;
  }
  dialog.showModal();
}

function showAssignmentDialogError(message) {
  const content = document.getElementById("assignment-dialog-content");
  if (!content) return;
  let target = content.querySelector("#assignment-dialog-error");
  if (!target) {
    target = document.createElement("div");
    target.id = "assignment-dialog-error";
    target.className = "extra-field-status is-warning";
    content.appendChild(target);
  }
  target.hidden = false;
  target.textContent = String(message || "");
}

async function saveAssignment(button = null) {
  const target = state.assignmentTarget;
  if (!target) return;
  const select = document.getElementById("assignment-spool-select");
  const spoolId = target.clear ? null : Number(target.fixed_spool_id || select?.value || 0);
  const affectedSpoolId = Number(target.fixed_spool_id || target.affected_spool_id || spoolId || 0);
  if (!target.clear && !spoolId) {
    showAssignmentDialogError(t("printer.select_spool"));
    return;
  }
  if (target.clear && !String(currentLocationPreferences().default_unassigned_location || "").trim()) {
    showAssignmentDialogError(t("error.assignment_default_location_missing"));
    return;
  }
  const oldError = document.getElementById("assignment-dialog-error");
  if (oldError) oldError.hidden = true;
  if (button) button.disabled = true;
  try {
    // The server still builds a single-use validated plan, but this is an
    // internal safety step. Normal users get one direct save action.
    const planResponse = await fetch(apiUrl("spoolman/assignments/preview"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(target.destination_type === "location"
        ? {
            destination_type: "location",
            spool_id: spoolId,
            target_location: target.target_location,
          }
        : {
            destination_type: "sync",
            printer_serial: target.printer_serial,
            printer_name: target.printer_name || assignmentTargetLabel(target).split(" · ", 1)[0],
            assignment_type: target.assignment_type,
            ams_number: target.ams_number,
            slot_number: target.slot_number,
            spool_id: spoolId,
          }),
    });
    const plan = await readJson(planResponse);
    if (!plan.operations?.length) {
      await refreshAssignmentPresentation(affectedSpoolId);
      showToast(t("printer.assignment_no_changes"));
      return;
    }
    if (!plan.can_execute) throw new Error(localizedChangeUnavailable());

    const response = await fetch(apiUrl("spoolman/assignments/execute"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        preview_id: plan.preview_id,
        confirmation: "WRITE_AMS_ASSIGNMENT_TO_SPOOLMAN",
      }),
    });
    const result = await readJson(response);
    await refreshAssignmentPresentation(affectedSpoolId);
    showToast(t("printer.assignment_complete", { count: result.executed_operations }));
  } catch (error) {
    showAssignmentDialogError(error.message);
    showToast(error.message, true);
  } finally {
    if (button?.isConnected) button.disabled = false;
  }
}

async function refreshAssignmentPresentation(spoolId) {
  document.getElementById("assignment-dialog")?.close();
  await loadSpoolman(false);
  if (spoolId && typeof refreshOpenSpoolDialog === "function") {
    refreshOpenSpoolDialog(spoolId);
  }
}

function togglePrinterEdit(serial, open) {
  const panel = document.querySelector(`[data-printer-edit-panel="${CSS.escape(serial)}"]`);
  if (panel) panel.hidden = !open;
}

async function saveInlinePrinterEdit(button) {
  const card = button.closest("[data-printer-serial]");
  const serial = card?.dataset.printerSerial;
  if (!serial) return;
  const preferences = structuredClone(currentLocationPreferences());
  preferences.printer_aliases ||= {};
  preferences.ams_aliases ||= {};
  const name = card.querySelector("[data-inline-printer-name]")?.value.trim();
  const amsInput = card.querySelector("[data-inline-ams-name]");
  const amsName = amsInput?.value.trim();
  if (name) preferences.printer_aliases[serial] = name;
  if (amsName && amsInput?.dataset.amsKey) preferences.ams_aliases[amsInput.dataset.amsKey] = amsName;
  try {
    await persistHelperPreferences(preferences, { notify: false });
    showToast(t("printer.alias_saved"));
    renderDashboardSlots();
    renderPrinterPage();
    renderLocationSettings();
  } catch (error) {
    showToast(error.message, true);
  }
}

async function persistPrinterOrder(order) {
  const normalizedOrder = (order || printerGroups().map((group) => group.serial)).map(String).filter(Boolean);
  const preferences = structuredClone(currentLocationPreferences());
  preferences.printer_order = normalizedOrder;
  state.locationPreferences = preferences;
  cachePrinterOrder(normalizedOrder);
  renderDashboardSlots();
  renderPrinterPage();
  try {
    await persistHelperPreferences(preferences, { notify: false });
  } catch (error) {
    showToast(error.message, true);
    await loadSpoolman(false);
  }
}

function movePrinter(serial, direction) {
  const order = printerGroups().map((group) => group.serial);
  const index = order.indexOf(serial);
  const target = direction === "up" ? index - 1 : index + 1;
  if (index < 0 || target < 0 || target >= order.length) return;
  [order[index], order[target]] = [order[target], order[index]];
  persistPrinterOrder(order);
}

function togglePrinterEditMode() {
  state.printerEditMode = !state.printerEditMode;
  renderPrinterPage();
}

function togglePrinterCollapse(serial) {
  if (state.collapsedPrinters.has(serial)) state.collapsedPrinters.delete(serial);
  else state.collapsedPrinters.add(serial);
  renderPrinterPage();
}

function toggleAllPrinters() {
  const groups = groupsForView();
  const allCollapsed = groups.length > 0 && groups.every((group) => state.collapsedPrinters.has(group.serial));
  state.collapsedPrinters = allCollapsed ? new Set() : new Set(groups.map((group) => group.serial));
  renderPrinterPage();
}

function switchPrinterView(view) {
  state.printerView = ["dashboard", "virtual", "logs"].includes(view) ? view : "dashboard";
  document.getElementById("printer-dashboard-panel").hidden = state.printerView !== "dashboard";
  document.getElementById("virtual-printer-panel").hidden = state.printerView !== "virtual";
  document.getElementById("spoolmansync-log-panel").hidden = state.printerView !== "logs";
  document.querySelectorAll("[data-printer-view]").forEach((button) => button.classList.toggle("active", button.dataset.printerView === state.printerView));
  renderPrinterPage();
  if (state.printerView === "logs") loadSpoolmanSyncLogs();
}

function parseLogLine(line) {
  const raw = String(line ?? "");
  let rest = raw.trim();
  let timestamp = "";
  let level = "LOG";

  const timestampMatch = rest.match(/^(?:\[([^\]]*(?:\d{2}:\d{2}:\d{2}|\d{4}-\d{2}-\d{2})[^\]]*)\]|((?:\d{4}-\d{2}-\d{2}[ T])?\d{2}:\d{2}:\d{2}(?:[.,]\d+)?))\s*/);
  if (timestampMatch) {
    timestamp = timestampMatch[1] || timestampMatch[2] || "";
    rest = rest.slice(timestampMatch[0].length);
  }

  const levelMatch = rest.match(/^\[?(TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|CRITICAL|FATAL)\]?[:\s-]+/i);
  if (levelMatch) {
    level = levelMatch[1].toUpperCase();
    rest = rest.slice(levelMatch[0].length);
  }

  return { raw, timestamp, level, message: rest || raw };
}

function classifySyncLogLine(entry) {
  const text = `${entry.level} ${entry.message}`.toLocaleLowerCase("en-US");
  if (/(error|critical|fatal|exception|traceback|failed)/.test(text)) return { kind: "error", label: t("logs.type_error") };
  if (/deducted\s+[\d.,]+g\s+from\s+spool/.test(text)) return { kind: "deduction", label: t("logs.type_deduction") };
  if (/tray change/.test(text) && /(no spool is assigned|no spool assigned|not assigned|without (?:a )?spool|missing spool)/.test(text)) {
    return { kind: "unassigned", label: t("logs.type_unassigned") };
  }
  if (/tray change/.test(text) && /(remains assigned|assigned to|spool #\d+.*assigned)/.test(text)) {
    return { kind: "assignment", label: t("logs.type_assignment") };
  }
  if (/tray change/.test(text)) return { kind: "tray-change", label: t("logs.type_tray_change") };
  if (/(warn|warning)/.test(text)) return { kind: "warning", label: t("logs.type_warning") };
  if (/(connection check|status:\s*200|health check)/.test(text)) return { kind: "system", label: t("logs.type_system") };
  return { kind: "default", label: entry.level === "LOG" ? t("logs.type_log") : entry.level };
}

function structuredSyncLogEntry(raw) {
  const type = String(raw?.type || "").trim();
  const message = String(raw?.message || raw?.raw || "").trim();
  const created = raw?.createdAt || raw?.created_at || raw?.timestamp || "";
  let kind = "default";
  let label = t("logs.type_log");
  if (type === "spool_usage") { kind = "deduction"; label = t("logs.type_deduction"); }
  else if (type === "spool_assign") { kind = "assignment"; label = t("logs.type_assignment"); }
  else if (type === "spool_unassign") { kind = "unassigned"; label = t("logs.type_unassigned"); }
  else if (["spool_change", "tray_change_detected", "tray_empty_detected"].includes(type)) { kind = "tray-change"; label = t("logs.type_tray_change"); }
  else if (type === "error") { kind = "error"; label = t("logs.type_error"); }
  else if (type === "connection") { kind = "system"; label = t("logs.type_system"); }
  else if (type) { label = type.replaceAll("_", " "); }
  return { kind, label, message, created };
}

async function loadSpoolmanSyncLogs() {
  const output = document.getElementById("spoolmansync-log-output");
  if (!output) return;
  output.innerHTML = `<div class="empty-state">${escapeText(t("logs.loading"))}</div>`;
  try {
    const response = await fetch(apiUrl("home-assistant/spoolmansync/logs?lines=500"), { cache: "no-store" });
    const data = await readJson(response);
    if (!data.available) { output.innerHTML = `<div class="empty-state">${escapeText(t("logs.not_found"))}</div>`; return; }

    const entries = Array.isArray(data.entries) ? data.entries : [];
    if (entries.length) {
      output.innerHTML = `<div class="sync-log-list">${entries.map((raw) => {
        const entry = structuredSyncLogEntry(raw);
        return `<article class="sync-log-entry log-${escapeText(entry.kind)}"><div class="sync-log-meta"><span class="sync-log-event">${escapeText(entry.label)}</span>${entry.created ? `<time>${escapeText(String(entry.created))}</time>` : ""}</div><code>${escapeText(entry.message)}</code></article>`;
      }).join("")}</div>`;
      return;
    }

    const lines = String(data.logs || "").split(/\r?\n/).filter((line, index, all) => line.length || index < all.length - 1);
    if (!lines.length) { output.innerHTML = `<div class="empty-state">${escapeText(t("logs.empty"))}</div>`; return; }
    output.innerHTML = `<div class="sync-log-list">${lines.map((line) => {
      const entry = parseLogLine(line);
      const classification = classifySyncLogLine(entry);
      return `<article class="sync-log-entry log-${escapeText(classification.kind)}"><div class="sync-log-meta"><span class="sync-log-event">${escapeText(classification.label)}</span>${entry.timestamp ? `<time>${escapeText(entry.timestamp)}</time>` : ""}</div><code>${escapeText(entry.raw)}</code></article>`;
    }).join("")}</div>`;
  } catch (error) {
    output.innerHTML = `<div class="empty-state is-error">${escapeText(error.message)}</div>`;
    showToast(error.message, true);
  }
}

async function createLocation() {
  const input = document.getElementById("new-location-name");
  const button = document.getElementById("create-location");
  const name = input?.value.trim();
  if (!name) {
    showToast(t("error.location_required"), true);
    input?.focus();
    return;
  }
  if (button) button.disabled = true;
  try {
    // Internal validation plan; normal users get one direct save action.
    const planResponse = await fetch(apiUrl("spoolman/locations/create/preview"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    const plan = await readJson(planResponse);
    if (plan.already_exists) {
      showToast(t("location.already_exists", { location: plan.location }));
      return;
    }
    if (!plan.can_execute) throw new Error(localizedChangeUnavailable());

    const response = await fetch(apiUrl("spoolman/locations/create/execute"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        preview_id: plan.preview_id,
        confirmation: "CREATE_SPOOLMAN_LOCATION",
      }),
    });
    const result = await readJson(response);
    showToast(t("location.created", { location: result.location }));
    if (input) input.value = "";
    const card = document.getElementById("location-create-card");
    if (card) card.hidden = true;
    await loadSpoolman(false);
  } catch (error) {
    showToast(error.message, true);
  } finally {
    if (button) button.disabled = false;
  }
}

function virtualPrinterOptions(selected = "") {
  const printers = Array.isArray(state.syncInventory?.virtual_printers) ? state.syncInventory.virtual_printers : [];
  const none = `<option value="">${escapeText(window.RPTM_I18N_META?.language === "en" ? "No virtual printer" : "Keinen virtuellen Drucker zuordnen")}</option>`;
  return none + printers.map((printer) => `<option value="${escapeText(printer.id)}"${String(selected) === String(printer.id) ? " selected" : ""}>${escapeText(printer.name)} · ${Number(printer.slots?.length || 0)} Slots</option>`).join("");
}

function setLocationView(view) {
  const normalized = view === "list" ? "list" : "cards";
  try {
    localStorage.setItem(LOCATION_VIEW_STORAGE_KEY, normalized);
  } catch (_error) {
    // Browser storage is optional.
  }
  document.getElementById("location-grid")?.classList.toggle("location-list", normalized === "list");
  document.querySelectorAll("[data-location-view]").forEach((button) => {
    button.classList.toggle("active", button.dataset.locationView === normalized);
  });
}

function storedLocationView() {
  try {
    return localStorage.getItem(LOCATION_VIEW_STORAGE_KEY) || "cards";
  } catch (_error) {
    return "cards";
  }
}

function renderLocations() {
  const counts = new Map();
  activeSpools().forEach((spool) => {
    const location = String(spool.location || "UNSORTIERT").trim() || "UNSORTIERT";
    counts.set(location, (counts.get(location) || 0) + 1);
  });
  // The location page is deliberately native-only. Derived AMS groups and
  // slots belong to the SpoolmanSync/Active-Tray view and must not masquerade
  // as persistent Spoolman locations here.
  const locations = [...new Set(state.snapshot?.locations || [])].sort((a, b) => a.localeCompare(b, window.RPTM_I18N_META?.language === "en" ? "en" : "de"));
  const container = document.getElementById("location-grid");
  if (!locations.length) {
    container.innerHTML = `<div class="card empty-state">${t("location.none")}</div>`;
    setLocationView(storedLocationView());
    return;
  }
  const mappings = currentLocationPreferences().virtual_location_mappings || {};
  const virtualById = new Map((state.syncInventory?.virtual_printers || []).map((printer) => [String(printer.id), printer]));
  container.innerHTML = locations.map((location) => {
    const selected = String(mappings[location] || "");
    const mapped = virtualById.get(selected);
    const mappingLabel = mapped ? `${mapped.name} · ${Number(mapped.slots?.length || 0)} Slots` : (window.RPTM_I18N_META?.language === "en" ? "No automatic Sync assignment" : "Keine automatische Sync-Zuweisung");
    return `<article class="location-card" data-location-card="${escapeText(location)}"><div class="location-top"><span class="location-name">${escapeText(location)}</span><span class="location-count">${counts.get(location) || 0}</span></div><div class="location-meta">${escapeText(t("location.native"))}</div><div class="location-virtual-match"><span>${escapeText(window.RPTM_I18N_META?.language === "en" ? "Virtual printer" : "Virtueller Drucker")}</span><strong>${escapeText(mappingLabel)}</strong></div><button class="secondary-button compact-button" data-edit-location-match="${escapeText(location)}" type="button">${escapeText(t("common.edit"))}</button><div class="location-match-editor" hidden><label><span>${escapeText(window.RPTM_I18N_META?.language === "en" ? "Automatically assign spools at this location to" : "Spulen dieses Lagerorts automatisch zuordnen zu")}</span><select data-location-virtual-select>${virtualPrinterOptions(selected)}</select></label><p class="muted small-copy">${escapeText(window.RPTM_I18N_META?.language === "en" ? "New spools and later moves use the first free virtual slot. If a move cannot be assigned, nothing is changed and a message is shown." : "Neue Spulen und spätere Verschiebungen verwenden den ersten freien virtuellen Slot. Kann eine Verschiebung nicht zugeordnet werden, wird nichts geändert und es erscheint ein Hinweis.")}</p><div class="capture-actions compact-actions"><button class="secondary-button" data-cancel-location-match type="button">${escapeText(t("common.cancel"))}</button><button class="primary-button" data-save-location-match type="button">${escapeText(t("common.save"))}</button></div></div></article>`;
  }).join("");
  setLocationView(storedLocationView());
}

async function saveLocationVirtualMatch(card) {
  const location = card?.dataset.locationCard;
  if (!location) return;
  const preferences = structuredClone(currentLocationPreferences());
  preferences.virtual_location_mappings ||= {};
  const value = String(card.querySelector("[data-location-virtual-select]")?.value || "");
  if (value) preferences.virtual_location_mappings[location] = value;
  else delete preferences.virtual_location_mappings[location];
  try {
    await persistHelperPreferences(preferences, { notify: false });
    showToast(window.RPTM_I18N_META?.language === "en" ? "Virtual location mapping saved" : "Zuordnung zum virtuellen Ort gespeichert");
    renderLocations();
  } catch (error) { showToast(error.message, true); }
}


function carrierOverrides() {
  return currentLocationPreferences()?.carrier_overrides || {};
}

function mergedCarrierPresets() {
  const byName = new Map();
  (state.catalog?.carrier_presets || []).forEach((preset) => {
    if (preset?.name) byName.set(String(preset.name), { ...preset });
  });
  Object.entries(carrierOverrides()).forEach(([name, override]) => {
    const base = byName.get(name) || { name, custom: true };
    const body = Number(override?.body_weight ?? base.body_weight ?? base.empty_weight ?? 0);
    const core = Number(override?.default_core_weight ?? base.default_core_weight ?? 0);
    byName.set(name, {
      ...base,
      name,
      body_weight: body,
      default_core_weight: core,
      empty_weight: body + core,
      status: override?.status || base.status || "measured",
      custom: true,
    });
  });
  draftCarrierPresets.forEach((preset, name) => {
    byName.set(name, { ...preset, name, custom: true, draft: true });
  });
  return [...byName.values()].sort((left, right) => String(left.name).localeCompare(
    String(right.name),
    document.documentElement.lang || "de",
  ));
}

function carrierFilterValue() {
  try {
    return localStorage.getItem(CARRIER_FILTER_STORAGE_KEY) || "all";
  } catch (_error) {
    return "all";
  }
}

function carrierSortValue() {
  try {
    return localStorage.getItem(CARRIER_SORT_STORAGE_KEY) || "name-asc";
  } catch (_error) {
    return "name-asc";
  }
}

function carrierRowsMarkup() {
  return mergedCarrierPresets().filter((item) => !item.draft).map((item) => {
    const total = Number(item.body_weight || 0) + Number(item.default_core_weight || 0);
    const status = item.status === "estimated" ? "estimated" : "measured";
    return `<div class="carrier-row" data-carrier-row data-carrier-status="${status}" data-carrier-total-value="${total}">
      <input data-carrier-name value="${escapeText(item.name)}" aria-label="${escapeText(t("helper.carrier_name"))}" data-i18n-aria-label="helper.carrier_name">
      <input data-carrier-body type="number" min="0" max="5000" step="0.1" value="${Number(item.body_weight || 0)}" aria-label="${escapeText(t("helper.carrier_body_g"))}" data-i18n-aria-label="helper.carrier_body_g">
      <input data-carrier-core type="number" min="0" max="2000" step="0.1" value="${Number(item.default_core_weight || 0)}" aria-label="${escapeText(t("helper.carrier_core_g"))}" data-i18n-aria-label="helper.carrier_core_g">
      <select data-carrier-status aria-label="${escapeText(t("helper.source"))}" data-i18n-aria-label="helper.source"><option value="measured"${status === "measured" ? " selected" : ""}>${escapeText(t("helper.measured"))}</option><option value="estimated"${status === "estimated" ? " selected" : ""}>${escapeText(t("helper.estimated"))}</option></select>
      <output data-carrier-total>${formatNumber(total, 1)} g</output>
    </div>`;
  }).join("");
}

function carrierSettingsFingerprint() {
  const preferences = currentLocationPreferences();
  return JSON.stringify({
    carriers: mergedCarrierPresets().filter((item) => !item.draft).map((item) => [item.name, item.body_weight, item.default_core_weight, item.status]),
    auto: preferences?.auto_sync_external_assignments !== false,
  });
}

function applyCarrierView(panel = document.getElementById("carrier-settings")) {
  const rowsTarget = panel?.querySelector("[data-carrier-rows]");
  if (!panel || !rowsTarget) return;
  const filter = panel.querySelector("[data-carrier-filter]")?.value || carrierFilterValue();
  const sort = panel.querySelector("[data-carrier-sort]")?.value || carrierSortValue();
  const rows = [...rowsTarget.querySelectorAll("[data-carrier-row]")];
  const compareText = (left, right) => String(left || "").localeCompare(String(right || ""), document.documentElement.lang || "de", { sensitivity: "base", numeric: true });
  rows.forEach((row) => {
    const status = row.querySelector("[data-carrier-status]")?.value || row.dataset.carrierStatus || "measured";
    row.dataset.carrierStatus = status;
    row.hidden = filter !== "all" && status !== filter;
  });
  rows.sort((left, right) => {
    const leftName = left.querySelector("[data-carrier-name]")?.value || "";
    const rightName = right.querySelector("[data-carrier-name]")?.value || "";
    const leftWeight = Number(left.dataset.carrierTotalValue || 0);
    const rightWeight = Number(right.dataset.carrierTotalValue || 0);
    if (sort === "name-desc") return compareText(rightName, leftName);
    if (sort === "weight-asc") return leftWeight - rightWeight || compareText(leftName, rightName);
    if (sort === "weight-desc") return rightWeight - leftWeight || compareText(leftName, rightName);
    return compareText(leftName, rightName);
  });
  rows.forEach((row) => rowsTarget.appendChild(row));
}

function renderCarrierSettings() {
  const panel = document.getElementById("carrier-settings");
  if (!panel || carrierSettingsDirty) return;
  const fingerprint = carrierSettingsFingerprint();
  if (panel.dataset.fingerprint === fingerprint) return;
  const rows = panel.querySelector("[data-carrier-rows]");
  if (rows) rows.innerHTML = carrierRowsMarkup();
  const filter = panel.querySelector("[data-carrier-filter]");
  const sort = panel.querySelector("[data-carrier-sort]");
  const auto = panel.querySelector("[data-auto-sync]");
  if (filter) filter.value = carrierFilterValue();
  if (sort) sort.value = carrierSortValue();
  if (auto) auto.checked = currentLocationPreferences()?.auto_sync_external_assignments !== false;
  panel.dataset.fingerprint = fingerprint;
  applyCarrierView(panel);
}

function updateCarrierRow(row) {
  if (!row) return;
  const body = Number(row.querySelector("[data-carrier-body]")?.value || 0);
  const core = Number(row.querySelector("[data-carrier-core]")?.value || 0);
  const total = row.querySelector("[data-carrier-total]");
  if (total) total.textContent = `${formatNumber(body + core, (body + core) % 1 ? 1 : 0)} g`;
  row.dataset.carrierTotalValue = String(body + core);
}

async function saveCarrierSettings(button) {
  const panel = button.closest("#carrier-settings");
  const overrides = {};
  panel.querySelectorAll("[data-carrier-row]").forEach((row) => {
    const name = String(row.querySelector("[data-carrier-name]")?.value || "").trim();
    if (!name) return;
    overrides[name] = {
      body_weight: Number(row.querySelector("[data-carrier-body]")?.value || 0),
      default_core_weight: Number(row.querySelector("[data-carrier-core]")?.value || 0),
      status: row.querySelector("[data-carrier-status]")?.value === "estimated" ? "estimated" : "measured",
    };
  });
  const preferences = cloneValue(currentLocationPreferences());
  preferences.carrier_overrides = overrides;
  preferences.auto_sync_external_assignments = Boolean(panel.querySelector("[data-auto-sync]")?.checked);
  button.disabled = true;
  try {
    await persistHelperPreferences(preferences, { notify: false });
    carrierSettingsDirty = false;
    panel.dataset.fingerprint = "";
    renderCarrierSettings();
    showToast(t("helper.carrier_settings_saved"));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function currentLocationPreferences() {
  return state.locationPreferences || state.catalog?.location_preferences || {
    location_mode: "printer",
    auto_manage_extra_fields: true,
    qr_base_url: "",
    default_unassigned_location: "",
    virtual_location_mappings: {},
    location_mappings: {},
    sync_location_mappings: {},
    printer_aliases: {},
    ams_aliases: {},
    printer_order: [],
    label_template: {},
    carrier_overrides: {},
    auto_sync_external_assignments: true,
  };
}

function renderLocationTargetOptions() {
  const list = document.getElementById("location-target-options");
  if (!list) return;
  const rows = state.catalog?.configured_locations || state.catalog?.locations || [];
  list.innerHTML = rows.map((value) => `<option value="${escapeText(value)}"></option>`).join("");
}

function nativeLocationOptions(selected = "", { includeEmpty = false } = {}) {
  const rows = [...new Set((state.catalog?.configured_locations || state.catalog?.locations || []).map(String).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, document.documentElement.lang || "de"));
  const empty = includeEmpty
    ? `<option value="">${escapeText(localText("Bitte auswählen", "Please select"))}</option>`
    : "";
  return empty + rows.map((value) => `<option value="${escapeText(value)}"${value === selected ? " selected" : ""}>${escapeText(value)}</option>`).join("");
}

function toggleLocationMappingVisibility() {
  const mode = document.getElementById("location-mode")?.value || "printer";
  document.querySelectorAll("[data-custom-location-row]").forEach((row) => {
    row.hidden = mode !== "custom";
  });
}

function currentHelperBaseUrl() {
  try {
    const publicPath = String(state.settings?.public_path || "").trim();
    if (publicPath) return `${window.location.origin}${publicPath}`.replace(/\/$/, "");
    return String(state.settings?.suggested_qr_base_url || "").replace(/\/$/, "");
  } catch (_error) {
    return "";
  }
}

function suggestedQrBaseUrl() {
  return String(state.settings?.suggested_qr_base_url || currentHelperBaseUrl()).replace(/\/$/, "");
}

function shortQrPreviewUrl(base, spoolId = 20) {
  try {
    const url = new URL(String(base || "").trim());
    const savedPath = url.pathname.replace(/\/$/, "");
    const publicPath = String(state.settings?.public_path || "").replace(/\/$/, "");
    if (publicPath && savedPath === publicPath) {
      url.protocol = "http:";
      url.port = String(state.settings?.port || 8765);
      url.pathname = `/rptm_sm-helper/s/${spoolId}`;
    } else if (savedPath.endsWith("/rptm_sm-helper")) {
      url.pathname = `${savedPath}/s/${spoolId}`;
    } else if (!savedPath || savedPath === "/") {
      url.pathname = `/rptm_sm-helper/s/${spoolId}`;
    } else {
      url.pathname = `${savedPath}/rptm_sm-helper/s/${spoolId}`;
    }
    url.search = "";
    url.hash = "";
    return url.toString().replace(/\/$/, "");
  } catch (_error) {
    return "";
  }
}

function renderQrSettings(preferences) {
  const input = document.getElementById("qr-base-url");
  const preview = document.getElementById("qr-base-url-preview");
  if (!input) return;
  if (!input.dataset.initialized) {
    input.value = preferences.qr_base_url || suggestedQrBaseUrl();
    input.dataset.initialized = "true";
  }
  updateQrHostNote();
  if (preview) {
    const base = input.value.trim().replace(/\/$/, "");
    preview.textContent = base ? (shortQrPreviewUrl(base) || base) : t("settings.qr_base_missing");
  }
}

function suggestedDirectHelperBase() {
  const host = window.location.hostname;
  const port = Number(state.settings?.port || 8765);
  if (!host) return "";
  const displayHost = host.includes(":") ? `[${host}]` : host;
  return `http://${displayHost}:${port}/rptm_sm-helper`;
}

function updateQrHostNote() {
  const input = document.getElementById("qr-base-url");
  const note = document.getElementById("qr-host-note");
  if (!input || !note) return;
  let hostname = "";
  const direct = suggestedDirectHelperBase();
  try {
    const parsed = new URL(input.value || "http://invalid");
    hostname = parsed.hostname.toLowerCase();
    if (parsed.pathname.startsWith("/api/hassio_ingress/") || parsed.pathname.startsWith("/local_rptm_spoolman_helper")) {
      input.value = direct;
      hostname = window.location.hostname.toLowerCase();
    }
  } catch (_error) {
    hostname = "";
  }
  const currentHost = window.location.hostname.toLowerCase();
  if (hostname === "homeassistant.local") {
    const canOffer = currentHost && currentHost !== "homeassistant.local";
    note.innerHTML = `<strong>homeassistant.local</strong><span>${escapeText(t("helper.mdns_help"))}</span>${canOffer ? `<button class="secondary-button compact-button" data-use-direct-base type="button">${escapeText(t("helper.use_device_address"))}: ${escapeText(direct)}</button>` : ""}`;
    note.classList.add("is-warning");
  } else {
    note.innerHTML = `<span>${escapeText(t("helper.local_route_help"))}</span>`;
    note.classList.remove("is-warning");
  }
}

async function useDirectHelperBase(button) {
  const input = document.getElementById("qr-base-url");
  const direct = suggestedDirectHelperBase();
  if (!input || !direct) return;
  input.value = direct;
  input.dispatchEvent(new Event("input", { bubbles: true }));
  const preferences = collectLocationPreferences();
  preferences.qr_base_url = direct;
  button.disabled = true;
  try {
    await persistHelperPreferences(preferences, { notify: false });
    updateQrHostNote();
    showToast(t("helper.direct_address_saved"));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function renderLocationSettings() {
  const mode = document.getElementById("location-mode");
  const defaultUnassign = document.getElementById("default-unassigned-location");
  const list = document.getElementById("location-mapping-list");
  if (!mode || !list || !state.catalog) return;
  const preferences = currentLocationPreferences();
  renderQrSettings(preferences);
  mode.value = preferences.location_mode || "printer";
  if (defaultUnassign) {
    defaultUnassign.innerHTML = nativeLocationOptions(preferences.default_unassigned_location || "", { includeEmpty: true });
    defaultUnassign.value = preferences.default_unassigned_location || "";
  }

  const conflict = document.getElementById("spoolmansync-location-conflict");
  const syncNow = document.getElementById("sync-location-now");
  const spoolmanSyncWritesLocations = Boolean(state.syncInventory?.sync_spoolman_location);
  if (conflict) conflict.hidden = !spoolmanSyncWritesLocations;
  if (syncNow) syncNow.disabled = spoolmanSyncWritesLocations;

  const requirementTarget = document.getElementById("extra-field-status");
  const requirements = state.catalog?.extra_field_requirements || {};
  if (requirementTarget) {
    const missing = Object.entries(requirements.missing || {}).flatMap(([entity, keys]) => keys.map((key) => `${entity}: ${key}`));
    const invalid = Object.entries(requirements.invalid || {}).flatMap(([entity, values]) => values.map((value) => `${entity}: ${value}`));
    requirementTarget.className = `extra-field-status ${requirements.ready ? "is-ready" : "is-warning"}`;
    requirementTarget.innerHTML = requirements.ready
      ? `<strong>${escapeText(t("capture.extra_fields_ready"))}</strong><span>${escapeText(t("capture.extra_fields_ready_help"))}</span>`
      : `<strong>${escapeText(t("capture.extra_fields_check"))}</strong><span>${escapeText([...missing, ...invalid].join(" · ") || t("capture.extra_fields_missing"))}</span><small>${escapeText(t("capture.extra_fields_auto_help"))}</small>`;
  }
  renderLocationTargetOptions();

  const assignmentsByGroup = new Map();
  (state.catalog.assignments || []).forEach((assignment) => {
    if (!assignmentsByGroup.has(assignment.group_key)) assignmentsByGroup.set(assignment.group_key, []);
    assignmentsByGroup.get(assignment.group_key).push(assignment);
  });

  const groups = printerGroups();
  list.innerHTML = groups.length
    ? groups.map((group) => {
      const printerValue = preferences.printer_aliases?.[group.serial] || group.name || "";
      const moduleRows = group.modules.map((module) => {
        const groupKey = `${group.serial}:ams:${module.amsNumber}`;
        const amsValue = preferences.ams_aliases?.[groupKey] || module.name || `AMS ${module.amsNumber}`;
        const parentLocation = preferences.sync_location_mappings?.[groupKey] || preferences.location_mappings?.[groupKey] || "";
        const parentSelect = group.isVirtual
          ? `<label><span>${escapeText(t("location.parent_location"))}</span><input value="${escapeText(group.name)}" disabled><small>${escapeText(localText("Virtuelle Orte verwenden ihren eigenen Spoolman-Lagerort.", "Virtual locations use their own Spoolman location."))}</small></label>`
          : `<label><span>${escapeText(t("location.parent_location"))}</span><select data-sync-location-map-key="${escapeText(groupKey)}">${nativeLocationOptions(parentLocation, { includeEmpty: true })}</select><small>${escapeText(parentLocation ? t("location.parent_location_help") : t("location.mapping_required"))}</small></label>`;
        const customRows = (assignmentsByGroup.get(groupKey) || []).map((assignment) => {
          const current = preferences.location_mappings?.[assignment.slot_key] || "";
          return `<label class="location-mapping-row location-slot-map" data-custom-location-row><span><strong>${escapeText(assignment.detailed_label)}</strong><small>${escapeText(assignment.raw)}</small></span><input data-location-map-key="${escapeText(assignment.slot_key)}" list="location-target-options" value="${escapeText(current)}" placeholder="${escapeText(t("location.mapping_auto"))}"></label>`;
        }).join("");
        return `<div class="location-alias-grid"><label><span>${escapeText(t("location.ams_name"))}</span><input data-ams-alias-key="${escapeText(groupKey)}" value="${escapeText(amsValue)}"></label>${parentSelect}</div>${customRows}`;
      }).join("");

      const externalKey = `${group.serial}:external`;
      const externalLocation = preferences.sync_location_mappings?.[externalKey] || preferences.location_mappings?.[externalKey] || "";
      const externalRow = !group.isVirtual && group.externalSlots.length
        ? `<div class="location-alias-grid"><label><span>${escapeText(t("spool.external"))}</span><input value="${escapeText(t("spool.external"))}" disabled></label><label><span>${escapeText(t("location.parent_location"))}</span><select data-sync-location-map-key="${escapeText(externalKey)}">${nativeLocationOptions(externalLocation, { includeEmpty: true })}</select><small>${escapeText(externalLocation ? t("location.parent_location_help") : t("location.mapping_required"))}</small></label></div>`
        : "";
      return `<article class="location-alias-card"><header><strong>${escapeText(group.name)}</strong><small>${escapeText(group.serial)}</small></header><div class="location-alias-grid"><label><span>${escapeText(t("location.printer_name"))}</span><input data-printer-alias-key="${escapeText(group.serial)}" value="${escapeText(printerValue)}"></label></div>${moduleRows}${externalRow}</article>`;
    }).join("")
    : `<div class="empty-state">${escapeText(t("location.no_assignments"))}</div>`;
  toggleLocationMappingVisibility();
}

function collectLocationPreferences() {
  const current = currentLocationPreferences();
  const mappings = { ...(current.location_mappings || {}) };
  const syncMappings = { ...(current.sync_location_mappings || {}) };
  const printerAliases = { ...(current.printer_aliases || {}) };
  const amsAliases = { ...(current.ams_aliases || {}) };
  document.querySelectorAll("[data-location-map-key]").forEach((input) => {
    const value = input.value.trim();
    if (value) mappings[input.dataset.locationMapKey] = value;
    else delete mappings[input.dataset.locationMapKey];
  });
  document.querySelectorAll("[data-sync-location-map-key]").forEach((input) => {
    const value = input.value.trim();
    if (value) syncMappings[input.dataset.syncLocationMapKey] = value;
    else delete syncMappings[input.dataset.syncLocationMapKey];
  });
  document.querySelectorAll("[data-printer-alias-key]").forEach((input) => {
    const value = input.value.trim();
    if (value) printerAliases[input.dataset.printerAliasKey] = value;
    else delete printerAliases[input.dataset.printerAliasKey];
  });
  document.querySelectorAll("[data-ams-alias-key]").forEach((input) => {
    const value = input.value.trim();
    if (value) amsAliases[input.dataset.amsAliasKey] = value;
    else delete amsAliases[input.dataset.amsAliasKey];
  });
  return {
    location_mode: document.getElementById("location-mode")?.value || "printer",
    auto_manage_extra_fields: true,
    qr_base_url: String(document.getElementById("qr-base-url")?.value || "").trim(),
    default_unassigned_location: String(document.getElementById("default-unassigned-location")?.value || "").trim(),
    virtual_location_mappings: { ...(current.virtual_location_mappings || {}) },
    location_mappings: mappings,
    sync_location_mappings: syncMappings,
    printer_aliases: printerAliases,
    ams_aliases: amsAliases,
    printer_order: [...(current.printer_order || [])],
    label_template: cloneValue(current.label_template || {}),
    carrier_overrides: cloneValue(current.carrier_overrides || {}),
    auto_sync_external_assignments: current.auto_sync_external_assignments !== false,
  };
}

async function saveLocationSettings({ notify = true, reload = true } = {}) {
  const qrInput = document.getElementById("qr-base-url");
  if (qrInput?.value && !qrInput.reportValidity()) return;
  const buttons = [
    document.getElementById("save-location-settings"),
    document.getElementById("save-qr-settings"),
  ].filter(Boolean);
  buttons.forEach((button) => { button.disabled = true; });
  try {
    const response = await fetch(apiUrl("helper/location-settings"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectLocationPreferences()),
    });
    state.locationPreferences = await readJson(response);
    if (notify) showToast(t("location.settings_saved"));
    if (reload) await loadSpoolman(false);
    return true;
  } catch (error) {
    showToast(error.message, true);
    return false;
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}
async function syncLocationsNow() {
  const button = document.getElementById("sync-location-now");
  button.disabled = true;
  try {
    const saved = await saveLocationSettings({ notify: false, reload: false });
    if (!saved) return;
    // Build and consume the validated single-use plan internally. The UI stays
    // a normal one-click synchronization action.
    const planResponse = await fetch(apiUrl("spoolman/location-sync/preview"), { method: "POST", cache: "no-store" });
    const plan = await readJson(planResponse);
    if (plan.missing_mappings?.length) {
      throw new Error(t("location.missing_mappings", { groups: plan.missing_mappings.join(", ") }));
    }
    if (plan.missing_targets?.length) {
      throw new Error(t("location.missing_targets", { locations: plan.missing_targets.join(", ") }));
    }
    if (!plan.operations?.length) {
      showToast(t("location.no_changes"));
      return;
    }
    if (!plan.can_execute) throw new Error(localizedChangeUnavailable());
    const response = await fetch(apiUrl("spoolman/location-sync/execute"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_id: plan.preview_id, confirmation: "WRITE_LOCATIONS_TO_SPOOLMAN" }),
    });
    const result = await readJson(response);
    showToast(t("location.sync_complete", { count: result.executed_operations }));
    await loadSpoolman(false);
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function countBy(items, getter) {
  const result = new Map();
  items.forEach((item) => {
    const key = String(getter(item) || t("common.unknown"));
    result.set(key, (result.get(key) || 0) + 1);
  });
  return [...result.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "de"));
}

function renderBars(id, rows, labels = null) {
  const container = document.getElementById(id);
  const max = Math.max(1, ...rows.map((row) => row[1]));
  container.innerHTML = rows.length ? rows.map(([label, count]) => `<div class="bar-row"><span class="bar-label">${escapeText(labels?.[label] || label)}</span><span class="bar-track"><span class="bar-fill" style="width:${count / max * 100}%"></span></span><span class="bar-value">${count}</span></div>`).join("") : `<div class="empty-state">${t("data.none")}</div>`;
}

function renderStatistics() {
  // Die Statistikseite bleibt bis zur fachlichen Planung bewusst leer.
}

function renderRefills() {
  const count = document.getElementById("refill-page-count");
  if (count) count.textContent = activeSpools().filter((spool) => spool.is_refill).length;
  renderScope("refills");
}

function updateDashboardMetrics() {
  const spools = activeSpools();
  const count = (status) => spools.filter((spool) => spool.stock_status === status).length;
  const assigned = spools.filter((spool) => spool.assigned).length;
  const refills = spools.filter((spool) => spool.is_refill).length;
  const available = spools.filter((spool) => !spool.is_refill && spool.percent > 0).length;
  document.getElementById("metric-total").textContent = spools.length;
  document.getElementById("metric-available").textContent = available;
  document.getElementById("metric-refills").textContent = refills;
  document.getElementById("metric-critical").textContent = count("critical");
  document.getElementById("metric-low").textContent = count("low");
  document.getElementById("metric-empty").textContent = count("empty");
  document.getElementById("metric-weight").textContent = formatNumber(spools.reduce((sum, spool) => sum + Number(spool.remaining_weight || 0), 0) / 1000, 1);
  document.getElementById("assignment-count").textContent = assigned;
  const sync = document.getElementById("sync-status");
  sync.textContent = assigned ? t("common.connected") : t("sync.no_assignments");
  sync.className = assigned ? "fill-good" : "muted";
}

function renderAll() {
  initializeFilters();
  updateDashboardMetrics();
  setView("dashboard", state.views.dashboard);
  setView("spools", state.views.spools);
  setView("refills", state.views.refills);
  renderDashboardSlots();
  renderPrinterPage();
  switchPrinterView(state.printerView);
  renderLocations();
  renderLocationSettings();
  renderCarrierSettings();
  renderStatistics();
  renderRefills();
}

function maybeOpenDeepLinkedSpool() {
  if (state.deepLinkOpened) return;
  const request = publicDeepLinkRequest();
  const spoolId = Number(request?.spoolId);
  if (!Number.isFinite(spoolId) || spoolId <= 0) return;
  const spool = (state.spools || []).find((item) => Number(item.id) === spoolId);
  if (!spool || typeof openSpoolDialog !== "function") return;
  state.deepLinkOpened = true;
  routeTo("spulen");
  openSpoolDialog(spool);
}

function configureSpoolmanSyncLink(element, url, availableTitle = "") {
  if (!element) return;
  if (!url) {
    element.href = "#";
    element.setAttribute("aria-disabled", "true");
    element.classList.add("disabled");
    if (availableTitle) element.title = availableTitle;
    return;
  }
  element.href = url;
  element.target = "_top";
  element.removeAttribute("aria-disabled");
  element.classList.remove("disabled");
  element.removeAttribute("title");
}

async function loadSpoolmanSyncLinks() {
  try {
    const response = await fetch(apiUrl("home-assistant/spoolmansync"), { cache: "no-store" });
    const data = await readJson(response);
    configureSpoolmanSyncLink(document.getElementById("open-spoolmansync"), data.info_url, t("runtime.spoolmansync_not_found"));
  } catch (error) {
    console.warn("SpoolmanSync link could not be resolved:", error);
    configureSpoolmanSyncLink(document.getElementById("open-spoolmansync"), null, t("runtime.spoolmansync_not_found"));
  }
}

async function loadRuntime() {
  const [healthResponse, settingsResponse] = await Promise.all([
    fetch(apiUrl("health"), { cache: "no-store" }),
    fetch(apiUrl("settings"), { cache: "no-store" }),
  ]);
  const health = await readJson(healthResponse);
  state.settings = await readJson(settingsResponse);
  document.getElementById("setting-helper-version").textContent = health.version || state.settings.version;
  document.getElementById("setting-access-mode").textContent = state.settings.ingress ? "Home Assistant Ingress" : t("runtime.direct");
  document.getElementById("setting-spoolman-url").textContent = state.settings.spoolman_url;
  document.getElementById("open-spoolman").href = state.settings.spoolman_url;
  await loadSpoolmanSyncLinks();
}

async function handleServerBoot() {
  try {
    const response = await fetch(apiUrl("helper/instance"), { cache: "no-store" });
    const payload = await readJson(response);
    const bootId = String(payload?.boot_id || "");
    if (!bootId) return;
    let previous = "";
    try {
      previous = sessionStorage.getItem(BOOT_SESSION_STORAGE_KEY) || "";
      sessionStorage.setItem(BOOT_SESSION_STORAGE_KEY, bootId);
    } catch (_error) {
      previous = "";
    }
    if (previous === bootId || publicDeepLinkRequest()) return;
    localStorage.setItem("rptm.activePage", "dashboard");
    routeTo("dashboard");
  } catch (_error) {
    // Normal navigation must continue if process identity is unavailable.
  }
}

async function autoSyncExternalAssignments(force = false) {
  const preferences = currentLocationPreferences();
  if (preferences?.auto_sync_external_assignments === false || autoSyncRunning) return;
  const now = Date.now();
  if (!force && now - autoSyncLastRun < 10000) return;
  autoSyncLastRun = now;
  autoSyncRunning = true;
  try {
    const previewResponse = await fetch(apiUrl("spoolman/location-sync/preview"), { method: "POST", cache: "no-store" });
    const preview = await readJson(previewResponse);
    if (preview.can_execute && Number(preview.planned_operations || 0) > 0) {
      const executeResponse = await fetch(apiUrl("spoolman/location-sync/execute"), {
        method: "POST",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preview_id: preview.preview_id, confirmation: "WRITE_LOCATIONS_TO_SPOOLMAN" }),
      });
      const result = await readJson(executeResponse);
      if (Number(result.executed_operations || 0) > 0) {
        showToast(t("helper.auto_sync_done", { count: result.executed_operations }));
        window.setTimeout(() => loadSpoolman(false), 250);
      }
      autoSyncLastWarning = "";
    } else {
      const missing = [...(preview.missing_mappings || []), ...(preview.missing_targets || [])].join(" · ");
      if (missing && missing !== autoSyncLastWarning) {
        autoSyncLastWarning = missing;
        showToast(t("helper.auto_sync_waiting", { missing }), true);
      }
    }
  } catch (error) {
    // A conflict is expected when SpoolmanSync owns native location writes.
    const message = String(error?.message || "");
    if (message && message !== autoSyncLastWarning) {
      autoSyncLastWarning = message;
      console.info("[RPTM] Automatic location sync skipped:", message);
    }
  } finally {
    autoSyncRunning = false;
  }
}

async function loadSpoolman(manual = false) {
  const refreshButton = document.getElementById("header-refresh");
  refreshButton.classList.add("loading");
  try {
    const statusRequest = manual
      ? fetch(apiUrl("spoolman/sync"), { method: "POST", cache: "no-store" })
      : fetch(apiUrl("spoolman/status"), { cache: "no-store" });
    const [statusResponse, catalogResponse, spoolsResponse, syncInventoryResponse] = await Promise.all([
      statusRequest,
      fetch(apiUrl("spoolman/catalog"), { cache: "no-store" }),
      fetch(apiUrl("spoolman/spools"), { cache: "no-store" }),
      fetch(apiUrl(`home-assistant/spoolmansync/inventory?force=${manual ? "true" : "false"}`), { cache: "no-store" }),
    ]);
    state.snapshot = await readJson(statusResponse);
    state.syncInventory = await readJson(syncInventoryResponse);
    state.catalog = await readJson(catalogResponse);
    const incomingPreferences = state.catalog.location_preferences || {};
    const livePreferences = state.locationPreferences || null;
    const liveOrder = Array.isArray(livePreferences?.printer_order) ? livePreferences.printer_order : [];
    const incomingOrder = Array.isArray(incomingPreferences?.printer_order) ? incomingPreferences.printer_order : [];
    const printerOrder = liveOrder.length ? liveOrder : (incomingOrder.length ? incomingOrder : readCachedPrinterOrder());
    state.locationPreferences = { ...incomingPreferences, ...(livePreferences || {}), printer_order: printerOrder };
    state.catalog.location_preferences = state.locationPreferences;
    cachePrinterOrder(printerOrder);
    const spoolPayload = await readJson(spoolsResponse);
    state.spools = spoolPayload.spools || [];
    setConnectionStatus(true, t("common.connected"));
    document.getElementById("setting-spoolman-version").textContent = state.snapshot.version || t("common.unknown");
    document.getElementById("setting-spoolman-status").textContent = t("common.connected");
    renderAll();
    document.dispatchEvent(new CustomEvent("rptm:data-loaded", { detail: { catalog: state.catalog, spools: state.spools } }));
    maybeOpenDeepLinkedSpool();
    window.setTimeout(() => autoSyncExternalAssignments(false), 400);
    if (manual) showToast(t("spool.loaded", { count: state.spools.length }));
  } catch (error) {
    console.error(error);
    setConnectionStatus(false, t("runtime.spoolman_unreachable"));
    document.getElementById("setting-spoolman-status").textContent = t("common.not_reachable");
    if (manual) showToast(error.message, true);
  } finally {
    refreshButton.classList.remove("loading");
  }
}

function bindEvents() {
  window.addEventListener("hashchange", handleRoute);
  document.querySelectorAll("[data-page]").forEach((link) => link.addEventListener("click", () => window.setTimeout(handleRoute, 0)));
  document.querySelectorAll("[data-view-button]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.viewButton, button.dataset.view)));
  document.getElementById("header-refresh").addEventListener("click", () => loadSpoolman(true));
  document.getElementById("location-mode")?.addEventListener("change", toggleLocationMappingVisibility);
  document.getElementById("save-location-settings")?.addEventListener("click", saveLocationSettings);
  document.getElementById("save-qr-settings")?.addEventListener("click", saveLocationSettings);
  document.getElementById("use-current-helper-url")?.addEventListener("click", () => {
    const input = document.getElementById("qr-base-url");
    if (input) {
      input.value = suggestedQrBaseUrl();
      renderQrSettings(currentLocationPreferences());
    }
  });
  document.getElementById("qr-base-url")?.addEventListener("input", () => renderQrSettings(currentLocationPreferences()));
  document.querySelectorAll("[data-location-view]").forEach((button) => {
    button.addEventListener("click", () => setLocationView(button.dataset.locationView));
  });
  document.querySelectorAll(".dashboard-kpi[data-kpi-filter]").forEach((card) => {
    const activate = () => applyDashboardKpiFilter(card.dataset.kpiFilter);
    card.addEventListener("click", activate);
    card.addEventListener("keydown", (event) => {
      if (!["Enter", " "].includes(event.key)) return;
      event.preventDefault();
      activate();
    });
  });
  document.getElementById("sync-location-now")?.addEventListener("click", syncLocationsNow);
  document.getElementById("open-spoolmansync")?.addEventListener("click", (event) => {
    if (event.currentTarget.getAttribute("aria-disabled") === "true") event.preventDefault();
  });

  document.getElementById("toggle-location-create")?.addEventListener("click", () => {
    const card = document.getElementById("location-create-card");
    if (!card) return;
    card.hidden = !card.hidden;
    if (!card.hidden) document.getElementById("new-location-name")?.focus();
  });
  document.getElementById("close-location-create")?.addEventListener("click", () => {
    const card = document.getElementById("location-create-card");
    if (card) card.hidden = true;
  });
  document.getElementById("create-location")?.addEventListener("click", createLocation);
  document.getElementById("new-location-name")?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      createLocation();
    }
  });

  document.getElementById("refresh-spoolmansync-logs")?.addEventListener("click", loadSpoolmanSyncLogs);
  document.getElementById("print-spoolmansync-logs")?.addEventListener("click", () => {
    document.body.classList.add("printing-spoolmansync-logs");
    window.print();
    window.setTimeout(() => document.body.classList.remove("printing-spoolmansync-logs"), 100);
  });

  document.addEventListener("change", (event) => {
    if (event.target.matches("[data-carrier-filter]")) {
      try { localStorage.setItem(CARRIER_FILTER_STORAGE_KEY, event.target.value || "all"); } catch (_error) { /* optional */ }
      applyCarrierView(event.target.closest("#carrier-settings"));
      return;
    }
    if (event.target.matches("[data-carrier-sort]")) {
      try { localStorage.setItem(CARRIER_SORT_STORAGE_KEY, event.target.value || "name-asc"); } catch (_error) { /* optional */ }
      applyCarrierView(event.target.closest("#carrier-settings"));
      return;
    }
    if (event.target.matches("#carrier-settings input, #carrier-settings select")) {
      carrierSettingsDirty = true;
      if (event.target.matches("[data-carrier-status]")) {
        const row = event.target.closest("[data-carrier-row]");
        if (row) row.dataset.carrierStatus = event.target.value || "measured";
        applyCarrierView(event.target.closest("#carrier-settings"));
      }
    }
  });

  document.addEventListener("input", (event) => {
    if (event.target.id === "assignment-spool-search") {
      const select = document.getElementById("assignment-spool-select");
      if (select) {
        const selected = Number(select.value || 0) || state.assignmentTarget?.spool_id || null;
        select.innerHTML = assignmentSpoolOptions(event.target.value, selected);
      }
    }
    if (event.target.matches("#carrier-settings input, #carrier-settings select")) carrierSettingsDirty = true;
    if (event.target.matches("[data-carrier-body], [data-carrier-core]")) {
      const panel = event.target.closest("#carrier-settings");
      updateCarrierRow(event.target.closest("[data-carrier-row]"));
      if ((panel?.querySelector("[data-carrier-sort]")?.value || "").startsWith("weight-")) applyCarrierView(panel);
    }
    if (event.target.matches("[data-carrier-name]")) {
      const panel = event.target.closest("#carrier-settings");
      if ((panel?.querySelector("[data-carrier-sort]")?.value || "").startsWith("name-")) applyCarrierView(panel);
    }
  });

  document.addEventListener("click", (event) => {
    const addCarrier = event.target.closest("[data-carrier-add]");
    if (addCarrier) {
      const rows = addCarrier.closest("#carrier-settings")?.querySelector("[data-carrier-rows]");
      rows?.insertAdjacentHTML("beforeend", `<div class="carrier-row" data-carrier-row data-carrier-status="measured" data-carrier-total-value="0"><input data-carrier-name placeholder="${escapeText(t("helper.new_carrier"))}" data-i18n-placeholder="helper.new_carrier"><input data-carrier-body type="number" min="0" max="5000" step="0.1" value="0"><input data-carrier-core type="number" min="0" max="2000" step="0.1" value="0"><select data-carrier-status><option value="measured">${escapeText(t("helper.measured"))}</option><option value="estimated">${escapeText(t("helper.estimated"))}</option></select><output data-carrier-total>0 g</output></div>`);
      carrierSettingsDirty = true;
      rows?.lastElementChild?.querySelector("[data-carrier-name]")?.focus();
      return;
    }
    const saveCarriers = event.target.closest("[data-carrier-save]");
    if (saveCarriers) {
      saveCarrierSettings(saveCarriers);
      return;
    }
    const directBase = event.target.closest("[data-use-direct-base]");
    if (directBase) {
      useDirectHelperBase(directBase);
      return;
    }
    const printerView = event.target.closest("[data-printer-view]");
    if (printerView) {
      switchPrinterView(printerView.dataset.printerView);
      return;
    }

    const editDashboardButton = event.target.closest("#toggle-printer-edit-mode");
    if (editDashboardButton) {
      togglePrinterEditMode();
      return;
    }
    const toggleAllButton = event.target.closest("#toggle-all-printers");
    if (toggleAllButton) {
      toggleAllPrinters();
      return;
    }
    const collapsePrinterButton = event.target.closest("[data-toggle-printer-collapse]");
    if (collapsePrinterButton) {
      togglePrinterCollapse(collapsePrinterButton.dataset.togglePrinterCollapse);
      return;
    }
    const movePrinterButton = event.target.closest("[data-move-printer]");
    if (movePrinterButton) {
      movePrinter(movePrinterButton.dataset.movePrinterSerial, movePrinterButton.dataset.movePrinter);
      return;
    }

    const openSpoolAssignment = event.target.closest("[data-open-spool-assignment]");
    if (openSpoolAssignment) {
      openSpoolAssignmentForId(Number(openSpoolAssignment.dataset.openSpoolAssignment));
      return;
    }
    const saveFixedAssignment = event.target.closest("[data-save-fixed-assignment]");
    if (saveFixedAssignment) {
      const target = fixedAssignmentTarget(Number(saveFixedAssignment.dataset.saveFixedAssignment), false);
      if (!target) { showToast(localText("Bitte ein Ziel wählen", "Select a destination"), true); return; }
      state.assignmentTarget = target;
      saveAssignment(saveFixedAssignment);
      return;
    }
    const saveFixedUnassign = event.target.closest("[data-save-fixed-unassign]");
    if (saveFixedUnassign) {
      const target = fixedAssignmentTarget(Number(saveFixedUnassign.dataset.saveFixedUnassign), true);
      if (!target) return;
      state.assignmentTarget = target;
      saveAssignment(saveFixedUnassign);
      return;
    }

    const assignmentButton = event.target.closest("[data-assignment-serial]");
    if (assignmentButton) {
      openAssignmentDialog(assignmentButton);
      return;
    }

    if (event.target.closest("[data-close-assignment-dialog]")) {
      document.getElementById("assignment-dialog")?.close();
      return;
    }

    const saveAssignmentButton = event.target.closest("#save-assignment");
    if (saveAssignmentButton) {
      saveAssignment(saveAssignmentButton);
      return;
    }

    const editPrinterButton = event.target.closest("[data-edit-printer]");
    if (editPrinterButton) {
      togglePrinterEdit(editPrinterButton.dataset.editPrinter, true);
      return;
    }

    const cancelPrinterEditButton = event.target.closest("[data-cancel-printer-edit]");
    if (cancelPrinterEditButton) {
      const card = cancelPrinterEditButton.closest("[data-printer-serial]");
      if (card) togglePrinterEdit(card.dataset.printerSerial, false);
      return;
    }

    const savePrinterEditButton = event.target.closest("[data-save-printer-edit]");
    if (savePrinterEditButton) {
      saveInlinePrinterEdit(savePrinterEditButton);
      return;
    }

    const editLocationMatch = event.target.closest("[data-edit-location-match]");
    if (editLocationMatch) {
      const card = editLocationMatch.closest("[data-location-card]");
      if (card) card.querySelector(".location-match-editor").hidden = false;
      return;
    }
    const cancelLocationMatch = event.target.closest("[data-cancel-location-match]");
    if (cancelLocationMatch) {
      const editor = cancelLocationMatch.closest(".location-match-editor");
      if (editor) editor.hidden = true;
      return;
    }
    const saveLocationMatch = event.target.closest("[data-save-location-match]");
    if (saveLocationMatch) {
      saveLocationVirtualMatch(saveLocationMatch.closest("[data-location-card]"));
      return;
    }

  });


}

function updateLanguageSwitchDisplay(language) {
  const lang = language === "en" ? "en" : "de";
  const button = document.getElementById("language-switch-button");
  if (!button) return;
  const image = button.querySelector("img");
  const label = button.querySelector("[data-language-label]");
  if (image) image.src = staticUrl(`assets/flags/${lang === "en" ? "en" : "de"}.svg`);
  if (label) label.textContent = lang === "en" ? "English" : "Deutsch";
  button.setAttribute("aria-label", lang === "en" ? "Choose language" : "Sprache wählen");
  document.querySelectorAll("#language-switch-menu [data-language]").forEach((item) => {
    item.setAttribute("aria-current", String(item.dataset.language === lang));
  });
}

async function applyLanguage(language, { persist = true, rerender = true } = {}) {
  const lang = language === "en" ? "en" : "de";
  const response = await fetch(apiUrl(`i18n/${lang}`), { cache: "no-store" });
  const payload = await readJson(response);
  window.setRPTMI18n?.(payload.catalog, {
    language: payload.language,
    default_language: payload.default_language,
    fallback_language: payload.fallback_language,
    supported_languages: state.settings?.supported_languages || ["de", "en"],
  });
  if (persist) localStorage.setItem("rptm.language", lang);
  updateLanguageSwitchDisplay(lang);
  if (rerender && state.spools.length) renderAll();
  if (rerender && state.settings) await loadRuntime();
}

async function setLanguage(language) {
  const lang = language === "en" ? "en" : "de";
  localStorage.setItem("rptm.language", lang);
  window.location.reload();
}

async function initializeLanguageSwitch() {
  const button = document.getElementById("language-switch-button");
  const menu = document.getElementById("language-switch-menu");
  button?.addEventListener("click", () => {
    if (!menu) return;
    menu.hidden = !menu.hidden;
    button.setAttribute("aria-expanded", String(!menu.hidden));
  });
  menu?.querySelectorAll("[data-language]").forEach((item) => item.addEventListener("click", () => setLanguage(item.dataset.language)));
  document.addEventListener("click", (event) => {
    if (menu && !event.target.closest(".language-switch")) {
      menu.hidden = true;
      button?.setAttribute("aria-expanded", "false");
    }
  });

  const stored = localStorage.getItem("rptm.language");
  const current = window.RPTM_I18N_META?.language === "en" ? "en" : "de";
  updateLanguageSwitchDisplay(current);
  if (stored && stored !== current) await applyLanguage(stored, { persist: false, rerender: false });
}

async function start() {
  initializeStorageMigrations();
  bindEvents();
  await initializeLanguageSwitch();
  window.RPTM_LANGUAGE_READY = true;
  document.dispatchEvent(new CustomEvent("rptm:language-ready"));
  handleRoute();
  try {
    await loadRuntime();
    await handleServerBoot();
    await loadSpoolman(false);
  } catch (error) {
    console.error(error);
    setConnectionStatus(false, t("runtime.addon_error"));
    showToast(error.message, true);
  }
}

document.addEventListener("DOMContentLoaded", start);
