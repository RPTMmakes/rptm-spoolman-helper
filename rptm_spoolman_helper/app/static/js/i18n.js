"use strict";

function readEmbeddedJson(id, fallback = {}) {
  const node = document.getElementById(id);
  if (!node) return fallback;
  try { return JSON.parse(node.textContent || "{}"); }
  catch (_error) { return fallback; }
}

let I18N_CATALOG = readEmbeddedJson("rptm-i18n-catalog");
let I18N_META = readEmbeddedJson("rptm-i18n-meta", { language: "de", fallback_language: "en" });
window.RPTM_I18N_META = I18N_META;

function catalogValue(key) {
  return String(key).split(".").reduce((value, part) => value && value[part], I18N_CATALOG);
}

window.t = function t(key, params = {}) {
  const raw = catalogValue(key);
  const text = typeof raw === "string" ? raw : key;
  return text.replace(/\{([a-zA-Z0-9_]+)\}/g, (_match, name) => String(params[name] ?? `{${name}}`));
};

function applyI18n(root = document) {
  root.querySelectorAll("[data-i18n]").forEach((node) => { node.textContent = t(node.dataset.i18n); });
  [["data-i18n-title", "title"], ["data-i18n-aria-label", "aria-label"], ["data-i18n-placeholder", "placeholder"]].forEach(([marker, attr]) => {
    root.querySelectorAll(`[${marker}]`).forEach((node) => node.setAttribute(attr, t(node.getAttribute(marker))));
  });
  document.documentElement.lang = I18N_META.language || "de";
}

window.applyRPTMI18n = applyI18n;
window.setRPTMI18n = function setRPTMI18n(catalog, meta) {
  I18N_CATALOG = catalog && typeof catalog === "object" ? catalog : {};
  I18N_META = meta && typeof meta === "object" ? meta : I18N_META;
  window.RPTM_I18N_META = I18N_META;
  applyI18n(document);
};

document.addEventListener("DOMContentLoaded", () => applyI18n(document));
