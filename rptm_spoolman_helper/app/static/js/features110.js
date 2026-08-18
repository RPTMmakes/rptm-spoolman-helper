"use strict";

/* RPTM Spoolman Helper 1.1.0 feature layer. */
(() => {
  const LABEL_DRAFT_KEY = "rptm.label.editor.draft.v110";
  const LABEL_ZOOM_KEY = "rptm.label.preview.zoom.v110";
  const LOCATION_VIEW_KEY = "rptm.locations.view";
  const LEGACY_KPI_FILTER_KEY = "rptm.spools.kpiFilter.v102";
  const BOOT_SESSION_KEY = "rptm.dev.boot.id.v110";
  const CARRIER_FILTER_KEY = "rptm.dev.carriers.filter.v110";
  const CARRIER_SORT_KEY = "rptm.dev.carriers.sort.v110";
  const devDraftCarriers = new Map();
  const devDraftLocations = new Set();
  let devCarrierSettingsDirty = false;
  let autoSyncRunning = false;
  let autoSyncLastRun = 0;
  let autoSyncLastWarning = "";

  function releaseText(key, params = {}) {
    return t(`release110.${key}`, params);
  }

  function devClone(value) {
    try { return structuredClone(value); } catch (_error) { return JSON.parse(JSON.stringify(value || {})); }
  }

  function devReadStorage(key, fallback = null) {
    try {
      const raw = localStorage.getItem(key);
      return raw == null ? fallback : JSON.parse(raw);
    } catch (_error) { return fallback; }
  }

  function devWriteStorage(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (_error) { /* browser storage optional */ }
  }

  // -------------------------------------------------------------------------
  // Carrier presets: editable Helper-side overrides + unsaved draft carriers.
  // -------------------------------------------------------------------------
  const baseCatalogCarriers = typeof catalogCarriers === "function" ? catalogCarriers : () => [];
  const baseCarrierPreset = typeof carrierPreset === "function" ? carrierPreset : () => null;

  function devCarrierOverrides() {
    return currentLocationPreferences()?.carrier_overrides || {};
  }

  function devMergedCarriers() {
    const byName = new Map();
    (baseCatalogCarriers() || []).forEach((preset) => {
      if (preset?.name) byName.set(String(preset.name), { ...preset });
    });

    Object.entries(devCarrierOverrides()).forEach(([name, override]) => {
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
        // Mark overridden presets custom for the frontend payload builder. This
        // forces the explicit tare into the validated request even if the name
        // is also one of the built-in server presets.
        custom: true,
        dev_override: true,
      });
    });

    devDraftCarriers.forEach((preset, name) => {
      byName.set(name, { ...preset, name, custom: true, draft: true });
    });
    return [...byName.values()].sort((a, b) => String(a.name).localeCompare(String(b.name), document.documentElement.lang || "de"));
  }

  if (typeof catalogCarriers === "function") {
    catalogCarriers = function dev110CatalogCarriers() { return devMergedCarriers(); };
  }
  if (typeof carrierPreset === "function") {
    carrierPreset = function dev110CarrierPreset(name) {
      return devMergedCarriers().find((item) => String(item.name) === String(name)) || baseCarrierPreset(name);
    };
  }

  function devRefreshDraftCarrierOptions() {
    const drafts = [...devDraftCarriers.values()];
    document.querySelectorAll('[data-unit-field="carrier_type"]').forEach((select) => {
      const selectedBefore = select.value;
      select.querySelectorAll("option[data-dev-draft-carrier]").forEach((option) => option.remove());
      drafts.forEach((preset) => {
        if ([...select.options].some((option) => option.value === preset.name)) return;
        const option = document.createElement("option");
        option.value = preset.name;
        option.dataset.devDraftCarrier = "true";
        option.textContent = `${preset.name} · ${releaseText("draft")}`;
        const customOption = [...select.options].find((item) => item.value === CUSTOM_CARRIER_VALUE);
        if (customOption) select.insertBefore(option, customOption);
        else select.appendChild(option);
      });
      if ([...select.options].some((option) => option.value === selectedBefore)) select.value = selectedBefore;
    });
  }

  function devCaptureDraftCarrierFromRow(row) {
    if (!row) return;
    const select = row.querySelector('[data-unit-field="carrier_type"]');
    if (!select || select.value !== CUSTOM_CARRIER_VALUE) return;
    const name = String(row.querySelector('[data-unit-field="custom_carrier_name"]')?.value || "").trim();
    const empty = Number(row.querySelector('[data-unit-field="carrier_empty_weight"]')?.value || 0);
    const core = Number(row.querySelector('[data-unit-field="core_weight"]')?.value || 0);
    const status = row.querySelector('[data-unit-field="spool_weight_source"]')?.value === "estimated" ? "estimated" : "measured";
    if (!name || empty <= 0) return;
    devDraftCarriers.set(name, {
      name,
      body_weight: Math.max(0, empty - core),
      default_core_weight: core,
      empty_weight: empty,
      status,
      custom: true,
      draft: true,
    });
    devRefreshDraftCarrierOptions();
  }

  function devRefreshDraftLocationOptions() {
    const drafts = [...devDraftLocations].sort((a, b) => a.localeCompare(b, document.documentElement.lang || "de"));
    document.querySelectorAll('[data-capture-location], #add-spool-location, #add-refill-location').forEach((select) => {
      if (!select) return;
      const selectedBefore = select.value;
      select.querySelectorAll("option[data-dev-draft-location]").forEach((option) => option.remove());
      drafts.forEach((name) => {
        if ([...select.options].some((option) => option.value === name)) return;
        const option = document.createElement("option");
        option.value = name;
        option.dataset.devDraftLocation = "true";
        option.textContent = `${name} · ${releaseText("draft")}`;
        const customOption = [...select.options].find((item) => item.value === CUSTOM_LOCATION_VALUE);
        if (customOption) select.insertBefore(option, customOption);
        else select.appendChild(option);
      });
      if ([...select.options].some((option) => option.value === selectedBefore)) select.value = selectedBefore;
    });
  }

  function devCaptureDraftLocationFromInput(input) {
    const field = input?.closest("[data-location-field]");
    const select = field?.querySelector("select");
    if (!select || select.value !== CUSTOM_LOCATION_VALUE) return;
    const name = String(input.value || "").trim();
    if (!name) return;
    devDraftLocations.add(name);
    devRefreshDraftLocationOptions();
  }

  function devCarrierRowsMarkup() {
    return devMergedCarriers().filter((item) => !item.draft).map((item) => {
      const total = Number(item.body_weight || 0) + Number(item.default_core_weight || 0);
      const status = item.status === "estimated" ? "estimated" : "measured";
      return `
      <div class="dev-carrier-row" data-dev-carrier-row data-dev-carrier-status="${status}" data-dev-carrier-total-value="${total}">
        <input data-dev-carrier-name value="${escapeText(item.name)}" aria-label="${escapeText(releaseText("carrier_name"))}" data-i18n-aria-label="release110.carrier_name">
        <input data-dev-carrier-body type="number" min="0" max="5000" step="0.1" value="${Number(item.body_weight || 0)}" aria-label="${escapeText(releaseText("carrier_body_g"))}" data-i18n-aria-label="release110.carrier_body_g">
        <input data-dev-carrier-core type="number" min="0" max="2000" step="0.1" value="${Number(item.default_core_weight || 0)}" aria-label="${escapeText(releaseText("carrier_core_g"))}" data-i18n-aria-label="release110.carrier_core_g">
        <select data-dev-carrier-status aria-label="${escapeText(releaseText("source"))}" data-i18n-aria-label="release110.source"><option value="measured" data-i18n="release110.measured"${status === "measured" ? " selected" : ""}>${escapeText(releaseText("measured"))}</option><option value="estimated" data-i18n="release110.estimated"${status === "estimated" ? " selected" : ""}>${escapeText(releaseText("estimated"))}</option></select>
        <output data-dev-carrier-total>${formatNumber(total, 1)} g</output>
      </div>`;
    }).join("");
  }

  function devCarrierFilterValue() {
    return localStorage.getItem(CARRIER_FILTER_KEY) || "all";
  }

  function devCarrierSortValue() {
    return localStorage.getItem(CARRIER_SORT_KEY) || "name-asc";
  }

  function devApplyCarrierView(panel = document.getElementById("dev-carrier-settings")) {
    const rowsTarget = panel?.querySelector("[data-dev-carrier-rows]");
    if (!panel || !rowsTarget) return;
    const filter = panel.querySelector("[data-dev-carrier-filter]")?.value || devCarrierFilterValue();
    const sort = panel.querySelector("[data-dev-carrier-sort]")?.value || devCarrierSortValue();
    const rows = [...rowsTarget.querySelectorAll("[data-dev-carrier-row]")];
    rows.forEach((row) => {
      const status = row.querySelector("[data-dev-carrier-status]")?.value || row.dataset.devCarrierStatus || "measured";
      row.dataset.devCarrierStatus = status;
      row.hidden = filter !== "all" && status !== filter;
    });
    const compareText = (a, b) => String(a || "").localeCompare(String(b || ""), document.documentElement.lang || "de", { sensitivity: "base", numeric: true });
    rows.sort((left, right) => {
      const leftName = left.querySelector("[data-dev-carrier-name]")?.value || "";
      const rightName = right.querySelector("[data-dev-carrier-name]")?.value || "";
      const leftWeight = Number(left.dataset.devCarrierTotalValue || 0);
      const rightWeight = Number(right.dataset.devCarrierTotalValue || 0);
      if (sort === "name-desc") return compareText(rightName, leftName);
      if (sort === "weight-asc") return leftWeight - rightWeight || compareText(leftName, rightName);
      if (sort === "weight-desc") return rightWeight - leftWeight || compareText(leftName, rightName);
      return compareText(leftName, rightName);
    });
    rows.forEach((row) => rowsTarget.appendChild(row));
  }

  function devCarrierSettingsMarkup() {
    const filter = devCarrierFilterValue();
    const sort = devCarrierSortValue();
    return `
      <section class="dev110-settings-card" id="dev-carrier-settings">
        <header><div><h2 data-i18n="release110.carrier_title">${escapeText(releaseText("carrier_title"))}</h2><p data-i18n="release110.carrier_intro">${escapeText(releaseText("carrier_intro"))}</p></div></header>
        <div class="dev-carrier-toolbar">
          <label><span data-i18n="release110.carrier_filter">${escapeText(t("release110.carrier_filter"))}</span><select data-dev-carrier-filter><option value="all" data-i18n="release110.carrier_filter_all"${filter === "all" ? " selected" : ""}>${escapeText(t("release110.carrier_filter_all"))}</option><option value="measured" data-i18n="release110.carrier_filter_measured"${filter === "measured" ? " selected" : ""}>${escapeText(t("release110.carrier_filter_measured"))}</option><option value="estimated" data-i18n="release110.carrier_filter_estimated"${filter === "estimated" ? " selected" : ""}>${escapeText(t("release110.carrier_filter_estimated"))}</option></select></label>
          <label><span data-i18n="release110.carrier_sort">${escapeText(t("release110.carrier_sort"))}</span><select data-dev-carrier-sort><option value="name-asc" data-i18n="release110.carrier_sort_name_asc"${sort === "name-asc" ? " selected" : ""}>${escapeText(t("release110.carrier_sort_name_asc"))}</option><option value="name-desc" data-i18n="release110.carrier_sort_name_desc"${sort === "name-desc" ? " selected" : ""}>${escapeText(t("release110.carrier_sort_name_desc"))}</option><option value="weight-asc" data-i18n="release110.carrier_sort_weight_asc"${sort === "weight-asc" ? " selected" : ""}>${escapeText(t("release110.carrier_sort_weight_asc"))}</option><option value="weight-desc" data-i18n="release110.carrier_sort_weight_desc"${sort === "weight-desc" ? " selected" : ""}>${escapeText(t("release110.carrier_sort_weight_desc"))}</option></select></label>
        </div>
        <div class="dev-carrier-table">
          <div class="dev-carrier-head"><span data-i18n="release110.carrier">${escapeText(releaseText("carrier"))}</span><span data-i18n="release110.body_g">${escapeText(releaseText("body_g"))}</span><span data-i18n="release110.core_g">${escapeText(releaseText("core_g"))}</span><span data-i18n="release110.source">${escapeText(releaseText("source"))}</span><span data-i18n="release110.total_tare">${escapeText(releaseText("total_tare"))}</span></div>
          <div data-dev-carrier-rows></div>
        </div>
        <div class="dev-carrier-add"><button class="secondary-button" data-dev-carrier-add type="button">＋ <span data-i18n="release110.add_carrier">${escapeText(releaseText("add_carrier"))}</span></button></div>
        <label class="checkbox-setting dev-auto-sync-setting"><input type="checkbox" data-dev-auto-sync><span><strong data-i18n="release110.auto_sync_title">${escapeText(releaseText("auto_sync_title"))}</strong><small data-i18n="release110.auto_sync_help">${escapeText(releaseText("auto_sync_help"))}</small></span></label>
        <div class="capture-actions"><button class="primary-button" data-dev-carrier-save type="button" data-i18n="release110.save_carrier_settings">${escapeText(releaseText("save_carrier_settings"))}</button></div>
      </section>`;
  }

  function devCarrierSettingsFingerprint() {
    const prefs = currentLocationPreferences();
    return JSON.stringify({
      carriers: devMergedCarriers().filter((item) => !item.draft).map((item) => [item.name, item.body_weight, item.default_core_weight, item.status]),
      auto: prefs?.auto_sync_external_assignments !== false,
    });
  }

  function devEnsureCarrierSettings() {
    const page = document.querySelector('[data-page-panel="einstellungen"]');
    if (!page) return;
    let panel = page.querySelector("#dev-carrier-settings");
    if (!panel) {
      page.insertAdjacentHTML("beforeend", devCarrierSettingsMarkup());
      panel = page.querySelector("#dev-carrier-settings");
    }
    if (!panel || devCarrierSettingsDirty) return;
    const fingerprint = devCarrierSettingsFingerprint();
    if (panel.dataset.devFingerprint === fingerprint) return;
    const rows = panel.querySelector("[data-dev-carrier-rows]");
    if (rows) rows.innerHTML = devCarrierRowsMarkup();
    const auto = panel.querySelector("[data-dev-auto-sync]");
    if (auto) auto.checked = currentLocationPreferences()?.auto_sync_external_assignments !== false;
    panel.dataset.devFingerprint = fingerprint;
    devApplyCarrierView(panel);
  }

  function devCarrierRowUpdate(row) {
    if (!row) return;
    const body = Number(row.querySelector("[data-dev-carrier-body]")?.value || 0);
    const core = Number(row.querySelector("[data-dev-carrier-core]")?.value || 0);
    const total = row.querySelector("[data-dev-carrier-total]");
    if (total) total.textContent = `${formatNumber(body + core, (body + core) % 1 ? 1 : 0)} g`;
    row.dataset.devCarrierTotalValue = String(body + core);
  }

  async function devSaveCarrierSettings(button) {
    const panel = button.closest("#dev-carrier-settings");
    const overrides = {};
    panel.querySelectorAll("[data-dev-carrier-row]").forEach((row) => {
      const name = String(row.querySelector("[data-dev-carrier-name]")?.value || "").trim();
      if (!name) return;
      overrides[name] = {
        body_weight: Number(row.querySelector("[data-dev-carrier-body]")?.value || 0),
        default_core_weight: Number(row.querySelector("[data-dev-carrier-core]")?.value || 0),
        status: row.querySelector("[data-dev-carrier-status]")?.value === "estimated" ? "estimated" : "measured",
      };
    });
    const preferences = devClone(currentLocationPreferences());
    preferences.carrier_overrides = overrides;
    preferences.auto_sync_external_assignments = Boolean(panel.querySelector("[data-dev-auto-sync]")?.checked);
    button.disabled = true;
    try {
      await persistHelperPreferences(preferences, { notify: false });
      state.locationPreferences = devClone(preferences);
      if (state.catalog) state.catalog.location_preferences = devClone(preferences);
      devCarrierSettingsDirty = false;
      const carrierPanel = document.getElementById("dev-carrier-settings");
      if (carrierPanel) carrierPanel.dataset.devFingerprint = "";
      devEnsureCarrierSettings();
      showToast(releaseText("carrier_settings_saved"));
    } catch (error) {
      showToast(error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  // Preserve the new preference fields when the stable location settings form
  // saves its own values later.
  if (typeof collectLocationPreferences === "function") {
    const baseCollectLocationPreferences = collectLocationPreferences;
    collectLocationPreferences = function dev110CollectLocationPreferences() {
      const result = baseCollectLocationPreferences();
      const current = currentLocationPreferences();
      // Stable 1.0.0.1 location saves did not include label_template. Because
      // HelperPreferences supplies a default for omitted fields, that could
      // silently reset a previously saved label template to 50x30. Preserve it
      // explicitly in every full-preferences save.
      result.label_template = devClone(current?.label_template || {});
      result.carrier_overrides = devClone(current?.carrier_overrides || {});
      result.auto_sync_external_assignments = current?.auto_sync_external_assignments !== false;
      return result;
    };
  }

  // -------------------------------------------------------------------------
  // New finishes directly from the capture form.
  // -------------------------------------------------------------------------
  const CUSTOM_FINISH_SENTINEL = "__rptm_custom_finish__";

  function devEnsureCustomFinish() {
    const select = document.getElementById("capture-finish");
    if (!select) return;
    if (![...select.options].some((option) => option.dataset.devCustomFinishTrigger)) {
      const option = document.createElement("option");
      option.value = CUSTOM_FINISH_SENTINEL;
      option.dataset.devCustomFinishTrigger = "true";
      option.textContent = releaseText("new_finish_option");
      select.appendChild(option);
    }
    if (!document.getElementById("capture-finish-custom")) {
      const wrap = document.createElement("label");
      wrap.id = "capture-finish-custom-wrap";
      wrap.hidden = true;
      wrap.innerHTML = `<span>${escapeText(releaseText("new_finish"))}</span><input id="capture-finish-custom" maxlength="64" placeholder="${escapeText(releaseText("new_finish_placeholder"))}">`;
      select.closest("label")?.insertAdjacentElement("afterend", wrap);
    }
  }

  function devToggleCustomFinish() {
    const select = document.getElementById("capture-finish");
    const wrap = document.getElementById("capture-finish-custom-wrap");
    const input = document.getElementById("capture-finish-custom");
    if (!select || !wrap || !input) return;
    const custom = select.value === CUSTOM_FINISH_SENTINEL || Boolean(select.selectedOptions[0]?.dataset.devCustomFinishValue);
    wrap.hidden = !custom;
    input.required = custom;
    if (custom) {
      select.removeAttribute("name");
      input.name = "finish";
      if (!input.value && select.selectedOptions[0]?.dataset.devCustomFinishValue) input.value = select.value;
    } else {
      select.name = "finish";
      input.removeAttribute("name");
    }
  }

  function devCommitCustomFinishValue() {
    const select = document.getElementById("capture-finish");
    const input = document.getElementById("capture-finish-custom");
    if (!select || !input) return;
    const value = input.value.trim();
    select.querySelectorAll("option[data-dev-custom-finish-value]").forEach((option) => option.remove());
    if (!value) return;
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    option.dataset.devCustomFinishValue = "true";
    const trigger = select.querySelector("option[data-dev-custom-finish-trigger]");
    if (trigger) select.insertBefore(option, trigger);
    else select.appendChild(option);
    option.selected = true;
  }

  // -------------------------------------------------------------------------
  // Add-color: allow partially used spools and per-color current weight.
  // -------------------------------------------------------------------------
  function devAppendPartialFields(row, prefix) {
    if (!row || row.querySelector("[data-dev-new-color-partial]")) return row;
    const grid = row.querySelector(".add-color-row-grid");
    if (!grid) return row;
    grid.insertAdjacentHTML("beforeend", `
      <label class="checkbox-setting span-2 dev-new-color-partial"><input type="checkbox" data-dev-new-color-partial><span>${escapeText(releaseText("partial_spool"))}</span></label>
      <div class="partial-weight-grid span-2" data-dev-new-color-partial-fields hidden>
        <label><span>${escapeText(releaseText("current_stock_as"))}</span><select data-dev-new-color-weight-mode><option value="filament">${escapeText(releaseText("net_filament_remaining"))}</option><option value="gross">${escapeText(releaseText("measured_gross_weight"))}</option></select></label>
        <label><span>${escapeText(releaseText("current_weight_g"))}</span><input data-dev-new-color-weight type="number" min="0" max="20000" step="0.1"></label>
      </div>`);
    row.dataset.devColorPrefix = prefix;
    return row;
  }

  if (typeof newColorRow === "function") {
    const baseNewColorRow = newColorRow;
    newColorRow = function dev110NewColorRow(values = {}) {
      return devAppendPartialFields(baseNewColorRow(values), "spool");
    };
  }
  if (typeof newRefillColorRow === "function") {
    const baseNewRefillColorRow = newRefillColorRow;
    newRefillColorRow = function dev110NewRefillColorRow(values = {}) {
      return devAppendPartialFields(baseNewRefillColorRow(values), "refill");
    };
  }
  if (typeof existingPayload === "function") {
    const baseExistingPayload = existingPayload;
    existingPayload = function dev110ExistingPayload(form, mode) {
      const payload = baseExistingPayload(form, mode);
      if (payload?.mode !== "add_color" || !Array.isArray(payload.units)) return payload;
      const selector = mode === "add_refill" ? "#add-refill-new-color-list .add-color-row" : "#add-spool-new-color-list .add-color-row";
      const rows = [...document.querySelectorAll(selector)];
      payload.units.forEach((unit, index) => {
        const row = rows[index];
        const partial = Boolean(row?.querySelector("[data-dev-new-color-partial]")?.checked);
        unit.current_weight_mode = partial ? (row.querySelector("[data-dev-new-color-weight-mode]")?.value || "filament") : "full";
        unit.current_weight = partial ? Number(row.querySelector("[data-dev-new-color-weight]")?.value || 0) : null;
      });
      return payload;
    };
  }

  // -------------------------------------------------------------------------
  // Label editor: zoom, compact name+ID preset, persistent local draft.
  // -------------------------------------------------------------------------
  function devSaveLabelDraft(form) {
    if (!form || typeof labelEditorPayload !== "function") return;
    devWriteStorage(LABEL_DRAFT_KEY, { saved_at: Date.now(), payload: labelEditorPayload(form) });
  }

  function devApplyLabelPayload(form, payload) {
    if (!form || !payload) return;
    Object.entries(payload).forEach(([name, value]) => {
      const field = form.querySelector(`[name="${name}"]`);
      if (!field) return;
      if (field.type === "checkbox") field.checked = Boolean(value);
      else field.value = String(value);
    });
    const preset = form.querySelector('[name="preset"]');
    const key = `${Number(payload.width_mm)}x${Number(payload.height_mm)}`;
    if (preset) preset.value = [...preset.options].some((option) => option.value === key) ? key : "custom";
  }

  function devCompactNameId(form) {
    if (!form) return;
    const values = { show_name: true, show_spool_id: true, show_vendor: false, show_material: false, show_weight: false, show_location: false, show_color: false };
    Object.entries(values).forEach(([name, checked]) => {
      const field = form.querySelector(`[name="${name}"]`);
      if (field) field.checked = checked;
    });
    const qr = form.querySelector('[name="qr_percent"]');
    const body = form.querySelector('[name="font_scale"]');
    const title = form.querySelector('[name="title_scale"]');
    if (qr) qr.value = "46";
    if (body) body.value = "90";
    if (title) title.value = "100";
  }

  if (typeof applyLabelPreset === "function") {
    const baseApplyLabelPreset = applyLabelPreset;
    applyLabelPreset = function dev110ApplyLabelPreset(form, value) {
      baseApplyLabelPreset(form, value);
      if (["30x20", "25x15"].includes(String(value))) {
        devCompactNameId(form);
        updateLabelEditorPreview();
      }
      devSaveLabelDraft(form);
    };
  }

  function devApplyLabelZoom(dialog, { center = true } = {}) {
    const stage = dialog?.querySelector(".label-preview-stage");
    const canvas = dialog?.querySelector("[data-dev-label-canvas]");
    const image = dialog?.querySelector("[data-label-preview]");
    const slider = dialog?.querySelector("[data-dev-label-zoom]");
    if (!stage || !canvas || !image || !slider) return;
    const zoom = Math.min(400, Math.max(100, Number(slider.value || 100)));
    const scale = zoom / 100;
    const naturalWidth = Math.max(1, Number(image.naturalWidth || 0));
    const naturalHeight = Math.max(1, Number(image.naturalHeight || 0));
    if (naturalWidth <= 1 || naturalHeight <= 1) return;
    const pad = 24;
    const imageWidth = Math.round(naturalWidth * scale);
    const imageHeight = Math.round(naturalHeight * scale);
    const canvasWidth = Math.max(stage.clientWidth, imageWidth + pad * 2);
    const canvasHeight = Math.max(stage.clientHeight, imageHeight + pad * 2);
    canvas.style.width = `${canvasWidth}px`;
    canvas.style.height = `${canvasHeight}px`;
    image.style.width = `${imageWidth}px`;
    image.style.height = `${imageHeight}px`;
    if (center) {
      requestAnimationFrame(() => {
        stage.scrollLeft = Math.max(0, (canvasWidth - stage.clientWidth) / 2);
        stage.scrollTop = Math.max(0, (canvasHeight - stage.clientHeight) / 2);
      });
    }
  }

  function devEnsureLabelZoom(dialog) {
    if (!dialog) return;
    const head = dialog.querySelector(".label-preview-head");
    const stage = dialog.querySelector(".label-preview-stage");
    const image = dialog.querySelector("[data-label-preview]");
    if (!head || !stage || !image) return;
    if (!dialog.querySelector("[data-dev-label-zoom]")) {
      const zoom = Math.min(400, Math.max(100, Number(localStorage.getItem(LABEL_ZOOM_KEY) || 200)));
      head.insertAdjacentHTML("beforeend", `<label class="dev-label-zoom"><span>${escapeText(releaseText("zoom"))}</span><input data-dev-label-zoom type="range" min="100" max="400" step="10" value="${zoom}"><b data-dev-label-zoom-readout>${zoom} %</b></label>`);
    }
    let canvas = stage.querySelector("[data-dev-label-canvas]");
    if (!canvas) {
      canvas = document.createElement("div");
      canvas.className = "dev-label-preview-canvas";
      canvas.dataset.devLabelCanvas = "true";
      stage.replaceChildren(canvas);
      canvas.appendChild(image);
    } else if (image.parentElement !== canvas) {
      canvas.appendChild(image);
    }
    stage.classList.add("dev-label-preview-scroll");
    image.classList.add("dev-label-preview-image");
    if (!image.dataset.devZoomBound) {
      image.dataset.devZoomBound = "true";
      image.addEventListener("load", () => devApplyLabelZoom(dialog, { center: true }));
    }
    if (!stage.dataset.devResizeBound && typeof ResizeObserver !== "undefined") {
      stage.dataset.devResizeBound = "true";
      new ResizeObserver(() => devApplyLabelZoom(dialog, { center: false })).observe(stage);
    }
    requestAnimationFrame(() => devApplyLabelZoom(dialog, { center: true }));
  }

  function devEnhanceLabelEditor() {
    const dialog = document.getElementById("label-editor-dialog");
    const form = dialog?.querySelector("[data-label-editor-form]");
    if (!dialog || !form) return;
    const draft = devReadStorage(LABEL_DRAFT_KEY, null);
    if (draft?.payload) {
      devApplyLabelPayload(form, draft.payload);
    } else if (Number(form.width_mm?.value) === 30 && Number(form.height_mm?.value) === 20) {
      devCompactNameId(form);
    }
    const hint = dialog.querySelector(".label-layout-hint");
    if (hint) hint.textContent = releaseText("small_label_hint");
    devEnsureLabelZoom(dialog);
    const saveDefault = dialog.querySelector("[data-save-label-settings]");
    if (saveDefault) {
      saveDefault.textContent = t("release110.save_default");
      saveDefault.title = releaseText("save_default_help");
    }
    updateLabelEditorPreview();
    devApplyLabelZoom(dialog, { center: true });
    devSaveLabelDraft(form);
  }

  if (typeof openLabelEditor === "function") {
    const baseOpenLabelEditor = openLabelEditor;
    openLabelEditor = async function dev110OpenLabelEditor(spoolId) {
      await baseOpenLabelEditor(spoolId);
      devEnhanceLabelEditor();
    };
  }
  if (typeof saveLabelEditorSettings === "function") {
    const baseSaveLabelEditorSettings = saveLabelEditorSettings;
    saveLabelEditorSettings = async function dev110SaveLabelEditorSettings(button) {
      await baseSaveLabelEditorSettings(button);
      const form = document.getElementById("label-editor-dialog")?.querySelector("[data-label-editor-form]");
      const payload = form && typeof labelEditorPayload === "function" ? labelEditorPayload(form) : null;
      devSaveLabelDraft(form);
      // Keep the in-memory full HelperPreferences object in sync as well. This
      // prevents a later location/settings save in the same browser session
      // from writing an older label_template back to /data.
      if (payload) {
        if (state.locationPreferences) state.locationPreferences.label_template = devClone(payload);
        if (state.catalog?.location_preferences) state.catalog.location_preferences.label_template = devClone(payload);
      }
    };
  }

  // -------------------------------------------------------------------------
  // Spool detail: put assignment directly into the visible top area.
  // -------------------------------------------------------------------------
  function devEnhanceSpoolDetail(spool = null) {
    const dialog = document.getElementById("spool-detail-dialog");
    if (!dialog?.open) return;
    if (!spool) {
      const id = Number(dialog.querySelector("[data-open-label-editor]")?.dataset.openLabelEditor || dialog.querySelector("[data-maintenance-panel]")?.dataset.spoolId || 0);
      if (id) spool = spoolById(id);
    }
    const detailList = dialog.querySelector(".detail-list");
    const oldSyncPanel = dialog.querySelector(".spool-sync-panel");
    const assignmentButton = oldSyncPanel?.querySelector("[data-open-spool-assignment]") || dialog.querySelector("[data-open-spool-assignment]");
    const managementSummary = dialog.querySelector(".spool-management-details > summary");
    if (managementSummary) managementSummary.textContent = releaseText("label_management");
    if (!dialog.querySelector("[data-dev-quick-assignment]") && assignmentButton && detailList) {
      const spoolId = assignmentButton.dataset.openSpoolAssignment;
      const currentAssignment = [...detailList.querySelectorAll("div")].find((item) => /Zuweisung|Assignment/i.test(item.querySelector("dt")?.textContent || ""))?.querySelector("dd")?.textContent || "";
      detailList.insertAdjacentHTML("afterend", `
        <section class="dev-quick-assignment" data-dev-quick-assignment>
          <div><span>${escapeText(releaseText("current_assignment"))}</span><strong>${escapeText(currentAssignment || releaseText("unassigned"))}</strong></div>
          <button class="primary-button" type="button" data-open-spool-assignment="${escapeText(spoolId)}">${escapeText(releaseText("change_assignment"))}</button>
        </section>`);
    }
    oldSyncPanel?.remove();
    if (spool && !dialog.querySelector("[data-dev-color-code]")) {
      const details = dialog.querySelector(".spool-extra-information dl");
      if (details) {
        const colors = Array.isArray(spool.multi_color_hexes) && spool.multi_color_hexes.length
          ? spool.multi_color_hexes.filter(Boolean)
          : [spool.color_hex].filter(Boolean);
        const value = colors.map((color) => `#${safeColor(color)}`).join(" / ");
        if (value) details.insertAdjacentHTML("afterbegin", `<div data-dev-color-code><dt>${escapeText(t("release110.color_code"))}</dt><dd>${escapeText(value)}</dd></div>`);
      }
    }
  }

  if (typeof openSpoolDialog === "function") {
    const baseOpenSpoolDialogDev110 = openSpoolDialog;
    openSpoolDialog = function dev110OpenSpoolDialog(spool) {
      const result = baseOpenSpoolDialogDev110(spool);
      devEnhanceSpoolDetail(spool);
      return result;
    };
  }

  // -------------------------------------------------------------------------
  // Assignment picker search: search the spool itself, not its current place.
  // -------------------------------------------------------------------------
  if (typeof assignmentSpoolOptions === "function") {
    assignmentSpoolOptions = function dev110AssignmentSpoolOptions(filter = "", selectedId = null) {
      const locale = document.documentElement.lang || "de";
      const query = String(filter || "").trim().toLocaleLowerCase(locale);
      return activeSpools()
        .filter((spool) => {
          if (!query) return true;
          const searchValues = [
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
          ];
          return searchValues.some((value) => String(value || "").toLocaleLowerCase(locale).includes(query));
        })
        .sort((a, b) => `${a.vendor_name} ${a.filament_name}`.localeCompare(`${b.vendor_name} ${b.filament_name}`, locale))
        .map((spool) => {
          const assignment = spool.assigned ? ` · ${effectiveLocation(spool)}` : "";
          const label = `#${spool.id} · ${spool.vendor_name} · ${spool.filament_name} · ${formatWeight(spool.remaining_weight)}${assignment}`;
          return `<option value="${spool.id}"${Number(selectedId) === Number(spool.id) ? " selected" : ""}>${escapeText(label)}</option>`;
        }).join("");
    };
  }

  // -------------------------------------------------------------------------
  // Make partial-stock controls deterministic in every add-color entry point.
  // -------------------------------------------------------------------------
  function devRetrofitNewColorRows() {
    document.querySelectorAll("#add-spool-new-color-list .add-color-row").forEach((row) => devAppendPartialFields(row, "spool"));
    document.querySelectorAll("#add-refill-new-color-list .add-color-row").forEach((row) => devAppendPartialFields(row, "refill"));
  }
  if (typeof toggleAddSpoolColorMode === "function") {
    const baseToggleAddSpoolColorModeDev110 = toggleAddSpoolColorMode;
    toggleAddSpoolColorMode = function dev110ToggleAddSpoolColorMode(...args) {
      const result = baseToggleAddSpoolColorModeDev110(...args);
      devRetrofitNewColorRows();
      return result;
    };
  }
  if (typeof toggleAddRefillColorMode === "function") {
    const baseToggleAddRefillColorModeDev110 = toggleAddRefillColorMode;
    toggleAddRefillColorMode = function dev110ToggleAddRefillColorMode(...args) {
      const result = baseToggleAddRefillColorModeDev110(...args);
      devRetrofitNewColorRows();
      return result;
    };
  }
  if (typeof openInlineCapture === "function") {
    const baseOpenInlineCaptureDev110 = openInlineCapture;
    openInlineCapture = function dev110OpenInlineCapture(...args) {
      const result = baseOpenInlineCaptureDev110(...args);
      requestAnimationFrame(devRetrofitNewColorRows);
      return result;
    };
  }

  // -------------------------------------------------------------------------
  // Location cards/list toggle.
  // -------------------------------------------------------------------------
  function devSetLocationView(view) {
    const normalized = view === "list" ? "list" : "cards";
    localStorage.setItem(LOCATION_VIEW_KEY, normalized);
    const grid = document.getElementById("location-grid");
    grid?.classList.toggle("dev-location-list", normalized === "list");
    document.querySelectorAll("[data-dev-location-view]").forEach((button) => button.classList.toggle("active", button.dataset.devLocationView === normalized));
  }

  function devEnsureLocationToggle() {
    const grid = document.getElementById("location-grid");
    if (!grid) return;
    const page = grid.closest('[data-page-panel="lagerorte"]');
    if (!page || page.querySelector("[data-dev-location-toggle]")) {
      devSetLocationView(localStorage.getItem(LOCATION_VIEW_KEY) || "cards");
      return;
    }
    const anchor = grid.previousElementSibling || grid;
    const toggle = document.createElement("div");
    toggle.className = "view-toggle dev-location-toggle";
    toggle.dataset.devLocationToggle = "true";
    toggle.innerHTML = `<button data-dev-location-view="cards" type="button">▦ ${escapeText(releaseText("cards"))}</button><button data-dev-location-view="list" type="button">☷ ${escapeText(releaseText("list"))}</button>`;
    anchor.insertAdjacentElement("beforebegin", toggle);
    devSetLocationView(localStorage.getItem(LOCATION_VIEW_KEY) || "cards");
  }

  // -------------------------------------------------------------------------
  // KPI cards -> real Dashboard filter controls (no hidden badge filters).
  // -------------------------------------------------------------------------
  const KPI_BY_METRIC = {
    "metric-total": "total",
    "metric-available": "available",
    "metric-critical": "critical",
    "metric-low": "low",
    "metric-empty": "empty",
    "metric-refills": "refill",
  };

  function devEnsureAvailableFilterOption(panel) {
    const select = panel?.querySelector('[data-filter="assignment"]');
    if (!select || [...select.options].some((option) => option.value === "available")) return;
    const option = document.createElement("option");
    option.value = "available";
    option.textContent = releaseText("available_filter");
    select.insertBefore(option, select.firstElementChild?.nextSibling || null);
  }

  if (typeof filteredSpools === "function") {
    const baseFilteredSpools = filteredSpools;
    filteredSpools = function dev110FilteredSpools(scope) {
      const panel = document.querySelector(`[data-filter-scope="${scope}"]`);
      const assignmentField = panel?.querySelector('[data-filter="assignment"]');
      if (assignmentField?.value !== "available") return baseFilteredSpools(scope);
      const original = assignmentField.value;
      assignmentField.value = "normal";
      let rows;
      try { rows = baseFilteredSpools(scope); }
      finally { assignmentField.value = original; }
      return rows.filter((spool) => !spool.is_refill && Number(spool.percent || 0) > 0);
    };
  }

  function devResetFilterPanel(panel) {
    if (!panel) return;
    panel.querySelectorAll('input, select:not([data-filter="sort"])').forEach((control) => {
      control.value = control.dataset.filter === "lifecycle" ? "active" : "";
    });
    if (typeof setLifecycleFilter === "function") setLifecycleFilter(panel, "active");
  }

  function devApplyDashboardKpiFilter(filter) {
    const panel = document.querySelector('[data-filter-scope="dashboard"]');
    if (!panel) return;
    devEnsureAvailableFilterOption(panel);
    devResetFilterPanel(panel);
    if (filter === "available") panel.querySelector('[data-filter="assignment"]').value = "available";
    else if (filter === "refill") panel.querySelector('[data-filter="assignment"]').value = "refill";
    else if (["critical", "low", "empty"].includes(filter)) panel.querySelector('[data-filter="fill"]').value = filter;
    renderScope("dashboard");
  }

  function devEnsureKpiClicks() {
    Object.entries(KPI_BY_METRIC).forEach(([id, filter]) => {
      const card = document.getElementById(id)?.closest(".dashboard-kpi");
      if (!card) return;
      card.dataset.devKpiFilter = filter;
      card.tabIndex = 0;
      card.setAttribute("role", "button");
      card.title = releaseText("apply_dashboard_filter");
    });
    ["dashboard", "spools", "refills"].forEach((scope) => {
      const panel = document.querySelector(`[data-filter-scope="${scope}"]`);
      if (!panel) return;
      if (scope === "dashboard") devEnsureAvailableFilterOption(panel);
      const reset = panel.querySelector("[data-reset-filter]");
      if (reset) {
        reset.textContent = releaseText("reset_all_filters");
        reset.classList.add("dev-reset-all-filters");
      }
    });
  }

  // -------------------------------------------------------------------------
  // Public address / homeassistant.local diagnostics.
  // -------------------------------------------------------------------------
  function devSuggestedDirectBase() {
    const host = window.location.hostname;
    const port = Number(state?.settings?.port || 8766);
    if (!host) return "";
    const displayHost = host.includes(":") ? `[${host}]` : host;
    return `http://${displayHost}:${port}/rptm_sm-helper`;
  }

  function devQrHostWarning() {
    const input = document.getElementById("qr-base-url");
    if (!input) return;
    let note = document.getElementById("dev-qr-host-note");
    if (!note) {
      note = document.createElement("div");
      note.id = "dev-qr-host-note";
      note.className = "dev-qr-host-note";
      input.closest("label")?.insertAdjacentElement("afterend", note);
    }
    let hostname = "";
    const direct = devSuggestedDirectBase();
    try {
      const parsed = new URL(input.value || "http://invalid");
      hostname = parsed.hostname.toLowerCase();
      if (parsed.pathname.startsWith("/api/hassio_ingress/") || parsed.pathname.startsWith("/local_rptm_spoolman_helper")) {
        input.value = direct;
        hostname = window.location.hostname.toLowerCase();
      }
    } catch (_error) { hostname = ""; }
    const currentHost = window.location.hostname.toLowerCase();
    if (hostname === "homeassistant.local") {
      const canOffer = currentHost && currentHost !== "homeassistant.local";
      note.innerHTML = `<strong>homeassistant.local</strong><span>${escapeText(releaseText("mdns_help"))}</span>${canOffer ? `<button class="secondary-button compact-button" data-dev-use-direct-base type="button">${escapeText(releaseText("use_device_address"))}: ${escapeText(direct)}</button>` : ""}`;
      note.classList.add("is-warning");
    } else {
      note.innerHTML = `<span>${escapeText(releaseText("local_route_help"))}</span>`;
      note.classList.remove("is-warning");
    }
  }

  async function devUseDirectBase(button) {
    const input = document.getElementById("qr-base-url");
    const direct = devSuggestedDirectBase();
    if (!input || !direct) return;
    input.value = direct;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    const preferences = typeof collectLocationPreferences === "function" ? collectLocationPreferences() : devClone(currentLocationPreferences());
    preferences.qr_base_url = direct;
    button.disabled = true;
    try {
      await persistHelperPreferences(preferences, { notify: false });
      devQrHostWarning();
      showToast(releaseText("direct_address_saved"));
    } catch (error) { showToast(error.message, true); }
    finally { button.disabled = false; }
  }

  function devEnsureValueSourceHint() {
    const page = document.querySelector('[data-page-panel="einstellungen"]');
    if (!page || page.querySelector("#dev-value-source-hint")) return;
    page.insertAdjacentHTML("beforeend", `
      <section class="dev102-settings-card dev-value-source-hint" id="dev-value-source-hint">
        <header><div><h2>${escapeText(releaseText("selection_values_title"))}</h2></div></header>
        <p>${escapeText(releaseText("selection_values_help"))}</p>
        <p><strong>${escapeText(releaseText("important"))}</strong> ${escapeText(releaseText("choices_cannot_remove"))}</p>
      </section>`);
  }

  async function devHandleServerBoot() {
    try {
      const response = await fetch(apiUrl("helper/instance"), { cache: "no-store" });
      const payload = await readJson(response);
      const bootId = String(payload?.boot_id || "");
      if (!bootId) return;
      let previous = "";
      try { previous = sessionStorage.getItem(BOOT_SESSION_KEY) || ""; } catch (_error) { previous = ""; }
      try { sessionStorage.setItem(BOOT_SESSION_KEY, bootId); } catch (_error) { /* optional */ }
      if (previous === bootId) return;
      if (typeof publicDeepLinkRequest === "function" && publicDeepLinkRequest()) return;
      localStorage.setItem("rptm.activePage", "dashboard");
      routeTo("dashboard");
    } catch (_error) {
      // Do not disturb normal navigation if the instance endpoint is unavailable.
    }
  }

  // -------------------------------------------------------------------------
  // Mirror active_tray changes made by SpoolmanSync outside the Helper.
  // -------------------------------------------------------------------------
  async function devAutoSyncExternalAssignments(force = false) {
    const preferences = currentLocationPreferences();
    if (preferences?.auto_sync_external_assignments === false) return;
    if (autoSyncRunning) return;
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
          showToast(releaseText("auto_sync_done", { count: result.executed_operations }));
          if (typeof baseLoadSpoolmanForDev === "function") setTimeout(() => baseLoadSpoolmanForDev(false), 250);
        }
        autoSyncLastWarning = "";
      } else {
        const missing = [...(preview.missing_mappings || []), ...(preview.missing_targets || [])].join(" · ");
        if (missing && missing !== autoSyncLastWarning) {
          autoSyncLastWarning = missing;
          showToast(releaseText("auto_sync_waiting", { missing }), true);
        }
      }
    } catch (error) {
      // 409 is intentionally possible when SpoolmanSync itself owns native
      // location writes. The backend guard remains authoritative.
      const message = String(error?.message || "");
      if (message && message !== autoSyncLastWarning) {
        autoSyncLastWarning = message;
        console.info("[RPTM 1.1.0] Auto location sync skipped:", message);
      }
    } finally {
      autoSyncRunning = false;
    }
  }

  let baseLoadSpoolmanForDev = null;
  if (typeof loadSpoolman === "function") {
    baseLoadSpoolmanForDev = loadSpoolman;
    loadSpoolman = async function dev110LoadSpoolman(...args) {
      const result = await baseLoadSpoolmanForDev(...args);
      devPostRenderEnhancements();
      setTimeout(() => devAutoSyncExternalAssignments(false), 400);
      return result;
    };
  }

  // -------------------------------------------------------------------------
  // Shared post-render enhancements and event delegation.
  // -------------------------------------------------------------------------
  function devPostRenderEnhancements() {
    // Rows can already exist when this 1.1.0 feature layer is attached after the stable
    // capture script. Retrofit them as well as rows created through our wrapped
    // constructors so the feature is deterministic after reload/re-render.
    devRetrofitNewColorRows();
    devEnsureCustomFinish();
    devToggleCustomFinish();
    devEnsureCarrierSettings();
    devEnsureValueSourceHint();
    devEnsureLocationToggle();
    devEnsureKpiClicks();
    devEnhanceSpoolDetail();
    devQrHostWarning();
    devRefreshDraftCarrierOptions();
    devRefreshDraftLocationOptions();
  }

  document.addEventListener("click", (event) => {
    const locationView = event.target.closest("[data-dev-location-view]");
    if (locationView) {
      devSetLocationView(locationView.dataset.devLocationView);
      return;
    }

    const kpi = event.target.closest(".dashboard-kpi[data-dev-kpi-filter]");
    if (kpi) {
      devApplyDashboardKpiFilter(kpi.dataset.devKpiFilter);
      return;
    }

    const addCarrier = event.target.closest("[data-dev-carrier-add]");
    if (addCarrier) {
      const rows = addCarrier.closest("#dev-carrier-settings")?.querySelector("[data-dev-carrier-rows]");
      rows?.insertAdjacentHTML("beforeend", `<div class="dev-carrier-row" data-dev-carrier-row data-dev-carrier-status="measured" data-dev-carrier-total-value="0"><input data-dev-carrier-name placeholder="${escapeText(releaseText("new_carrier"))}" data-i18n-placeholder="release110.new_carrier"><input data-dev-carrier-body type="number" min="0" max="5000" step="0.1" value="0"><input data-dev-carrier-core type="number" min="0" max="2000" step="0.1" value="0"><select data-dev-carrier-status><option value="measured" data-i18n="release110.measured">${escapeText(releaseText("measured"))}</option><option value="estimated" data-i18n="release110.estimated">${escapeText(releaseText("estimated"))}</option></select><output data-dev-carrier-total>0 g</output></div>`);
      devCarrierSettingsDirty = true;
      rows?.lastElementChild?.querySelector("[data-dev-carrier-name]")?.focus();
      return;
    }
    const saveCarriers = event.target.closest("[data-dev-carrier-save]");
    if (saveCarriers) {
      devSaveCarrierSettings(saveCarriers);
      return;
    }
    const directBase = event.target.closest("[data-dev-use-direct-base]");
    if (directBase) {
      devUseDirectBase(directBase);
      return;
    }
  });

  document.addEventListener("keydown", (event) => {
    const kpi = event.target.closest?.(".dashboard-kpi[data-dev-kpi-filter]");
    if (kpi && ["Enter", " "].includes(event.key)) {
      event.preventDefault();
      devApplyDashboardKpiFilter(kpi.dataset.devKpiFilter);
    }
  });

  document.addEventListener("change", (event) => {
    if (event.target.id === "capture-finish") {
      devToggleCustomFinish();
      document.getElementById("capture-finish-custom")?.focus();
    }
    if (event.target.matches("[data-dev-new-color-partial]")) {
      const row = event.target.closest(".add-color-row");
      const fields = row?.querySelector("[data-dev-new-color-partial-fields]");
      const weight = row?.querySelector("[data-dev-new-color-weight]");
      const quantity = row?.querySelector('[data-add-color-field="quantity"], [data-add-refill-color-field="quantity"]');
      const checked = event.target.checked;
      if (fields) fields.hidden = !checked;
      if (weight) weight.required = checked;
      if (quantity) {
        if (checked) { quantity.dataset.devOldMax = quantity.max || "50"; quantity.value = "1"; quantity.max = "1"; }
        else quantity.max = quantity.dataset.devOldMax || "50";
      }
    }
    if (event.target.matches('[data-unit-field="carrier_type"]')) {
      devRefreshDraftCarrierOptions();
    }
    if (event.target.matches('[data-unit-field="location"]')) {
      devRefreshDraftLocationOptions();
    }
    if (event.target.matches("[data-dev-carrier-filter]")) {
      localStorage.setItem(CARRIER_FILTER_KEY, event.target.value || "all");
      devApplyCarrierView(event.target.closest("#dev-carrier-settings"));
      return;
    }
    if (event.target.matches("[data-dev-carrier-sort]")) {
      localStorage.setItem(CARRIER_SORT_KEY, event.target.value || "name-asc");
      devApplyCarrierView(event.target.closest("#dev-carrier-settings"));
      return;
    }
    if (event.target.matches("#dev-carrier-settings input, #dev-carrier-settings select")) {
      devCarrierSettingsDirty = true;
      if (event.target.matches("[data-dev-carrier-status]")) {
        const row = event.target.closest("[data-dev-carrier-row]");
        if (row) row.dataset.devCarrierStatus = event.target.value || "measured";
        devApplyCarrierView(event.target.closest("#dev-carrier-settings"));
      }
    }
    if (event.target.matches('[data-unit-field="spool_weight_source"]')) {
      devCaptureDraftCarrierFromRow(event.target.closest(".capture-unit-row"));
    }
    if (event.target.matches("#qr-base-url")) devQrHostWarning();
  });

  document.addEventListener("input", (event) => {
    if (event.target.id === "capture-finish-custom") {
      devCommitCustomFinishValue();
      devToggleCustomFinish();
    }
    if (event.target.matches('[data-unit-field="custom_carrier_name"], [data-unit-field="carrier_empty_weight"], [data-unit-field="core_weight"]')) {
      devCaptureDraftCarrierFromRow(event.target.closest(".capture-unit-row"));
    }
    if (event.target.matches("[data-custom-location]")) {
      devCaptureDraftLocationFromInput(event.target);
    }
    if (event.target.matches("#dev-carrier-settings input, #dev-carrier-settings select")) {
      devCarrierSettingsDirty = true;
    }
    if (event.target.matches("[data-dev-carrier-body], [data-dev-carrier-core]")) {
      const row = event.target.closest("[data-dev-carrier-row]");
      devCarrierRowUpdate(row);
      if ((event.target.closest("#dev-carrier-settings")?.querySelector("[data-dev-carrier-sort]")?.value || "").startsWith("weight-")) devApplyCarrierView(event.target.closest("#dev-carrier-settings"));
    }
    if (event.target.matches("[data-dev-carrier-name]")) {
      if ((event.target.closest("#dev-carrier-settings")?.querySelector("[data-dev-carrier-sort]")?.value || "").startsWith("name-")) devApplyCarrierView(event.target.closest("#dev-carrier-settings"));
    }
    if (event.target.matches("#qr-base-url")) devQrHostWarning();
    if (event.target.closest("#label-editor-dialog") && event.target.closest("[data-label-editor-form]")) {
      const form = event.target.closest("[data-label-editor-form]");
      window.clearTimeout(devSaveLabelDraft.timeout);
      devSaveLabelDraft.timeout = window.setTimeout(() => devSaveLabelDraft(form), 120);
    }
    if (event.target.matches("[data-dev-label-zoom]")) {
      const zoom = Number(event.target.value || 200);
      const dialog = event.target.closest("#label-editor-dialog");
      const readout = dialog?.querySelector("[data-dev-label-zoom-readout]");
      if (readout) readout.textContent = `${zoom} %`;
      localStorage.setItem(LABEL_ZOOM_KEY, String(zoom));
      devApplyLabelZoom(dialog, { center: true });
    }
  });

  const observer = new MutationObserver(() => {
    window.clearTimeout(observer.devTimer);
    observer.devTimer = window.setTimeout(devPostRenderEnhancements, 60);
  });

  document.addEventListener("DOMContentLoaded", () => {
    try { localStorage.removeItem(LEGACY_KPI_FILTER_KEY); } catch (_error) { /* optional */ }
    observer.observe(document.body, { subtree: true, childList: true });
    const languageObserver = new MutationObserver(() => {
      document.getElementById("dev-carrier-settings")?.remove();
      devCarrierSettingsDirty = false;
      devPostRenderEnhancements();
      if (document.getElementById("label-editor-dialog")?.open) devEnhanceLabelEditor();
    });
    languageObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
    devPostRenderEnhancements();
    setTimeout(devHandleServerBoot, 250);
    setTimeout(() => devAutoSyncExternalAssignments(false), 1500);
  });
})();
