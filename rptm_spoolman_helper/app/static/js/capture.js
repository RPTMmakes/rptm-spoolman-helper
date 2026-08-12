"use strict";

const captureState = {
  step: 1,
  initialized: false,
};

const CUSTOM_LOCATION_VALUE = "__custom_location__";
const CUSTOM_CARRIER_VALUE = "__custom_carrier__";
const NEW_COLOR_VALUE = "__new_color__";

function captureEscape(value) {
  return escapeText(value);
}

function captureOption(value, label, selected = false) {
  return `<option value="${captureEscape(value)}"${selected ? " selected" : ""}>${captureEscape(label)}</option>`;
}

function catalogLocations() {
  const locations = state.catalog?.configured_locations || state.catalog?.locations || [];
  return locations.length ? locations : ["UNSORTIERT"];
}

function catalogCarriers() {
  return state.catalog?.carrier_presets || [];
}

function customLocationInput(select) {
  return select?.closest("[data-location-field]")?.querySelector("[data-custom-location]") || null;
}

function toggleCustomLocation(select) {
  if (!select) return;
  const input = customLocationInput(select);
  if (!input) return;
  const custom = select.value === CUSTOM_LOCATION_VALUE;
  input.hidden = !custom;
  input.required = custom;
  if (!custom) input.value = "";
}

function decorateLocationSelect(select) {
  if (!select) return;
  if (![...select.options].some((option) => option.value === CUSTOM_LOCATION_VALUE)) {
    select.insertAdjacentHTML("beforeend", captureOption(CUSTOM_LOCATION_VALUE, t("capture.new_location")));
  }
  toggleCustomLocation(select);
}

function selectedLocation(select) {
  if (!select) return "UNSORTIERT";
  if (select.value === CUSTOM_LOCATION_VALUE) {
    return customLocationInput(select)?.value.trim() || "";
  }
  return select.value || "UNSORTIERT";
}

function catalogFilaments() {
  return state.catalog?.filaments || [];
}

function catalogProductLines() {
  return state.catalog?.product_lines || [];
}

function productLineLabel(line) {
  const details = [line.material, line.material_additives, line.finish && line.finish !== "Normal" ? line.finish : ""].filter(Boolean).join(" · ");
  return `${line.vendor_name} · ${line.product_line}${details ? ` · ${details}` : ""}`;
}

function productLineSearchText(line) {
  return [line.vendor_name, line.product_line, line.material, line.material_additives, line.finish]
    .filter(Boolean).join(" ").toLocaleLowerCase(document.documentElement.lang || "de");
}

function filterProductLineSelect() {
  const select = document.getElementById("add-spool-product-line");
  const input = document.getElementById("add-spool-product-line-search");
  if (!select) return;
  const query = String(input?.value || "").trim().toLocaleLowerCase(document.documentElement.lang || "de");
  const current = select.value;
  const rows = catalogProductLines().filter((line) => !query || productLineSearchText(line).includes(query));
  fillSelect(select, rows, (line) => line.key, productLineLabel, localText("Produktlinie auswählen", "Select product line"));
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  const count = document.getElementById("add-spool-product-line-count");
  if (count) count.textContent = localText(`${rows.length} Produktlinien`, `${rows.length} product lines`);
  fillAddSpoolColors();
}

function selectedProductLine() {
  const key = document.getElementById("add-spool-product-line")?.value || "";
  return catalogProductLines().find((line) => String(line.key) === String(key)) || null;
}

function colorVariantLabel(filament) {
  const color = filament.color_hex ? `#${filament.color_hex}` : (filament.multi_color_hexes || []).map((value) => `#${value}`).join(" / ");
  return `${filament.color_name || filament.name}${color ? ` · ${color}` : ""}`;
}

function fillAddSpoolColors(preferredFilamentId = null) {
  const select = document.getElementById("add-spool-color");
  if (!select) return;
  const line = selectedProductLine();
  const current = preferredFilamentId != null ? String(preferredFilamentId) : select.value;
  if (!line) {
    select.innerHTML = captureOption("", localText("Zuerst Produktlinie auswählen", "Select product line first"));
    toggleAddSpoolColorMode();
    return;
  }
  const rows = line.filaments || [];
  select.innerHTML = [
    captureOption("", localText("Farbe auswählen", "Select color")),
    ...rows.map((filament) => captureOption(filament.id, colorVariantLabel(filament))),
    captureOption(NEW_COLOR_VALUE, localText("＋ Neue Farbe(n) hinzufügen", "＋ Add new color(s)")),
  ].join("");
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  toggleAddSpoolColorMode();
}

function newColorRow(values = {}) {
  const row = document.createElement("article");
  row.className = "add-color-row";
  row.innerHTML = `
    <div class="add-color-row-head"><strong>${captureEscape(localText("Neue Farbe", "New color"))}</strong><button class="remove-unit-button" data-remove-add-color type="button" aria-label="${captureEscape(localText("Farbe entfernen", "Remove color"))}">×</button></div>
    <div class="add-color-row-grid">
      <label><span>${captureEscape(localText("Farbname", "Color name"))}</span><input data-add-color-field="color_name" required maxlength="64" value="${captureEscape(values.color_name || "")}" placeholder="z. B. White"></label>
      <label><span>${captureEscape(localText("Farbtyp", "Color type"))}</span><select data-add-color-field="color_mode"><option value="single">${captureEscape(localText("Einfarbig", "Single color"))}</option><option value="multi">${captureEscape(localText("Zweifarbig", "Two colors"))}</option></select></label>
      <label><span>${captureEscape(localText("Farbe", "Color"))}</span><div class="color-input-pair"><input data-add-color-picker="color_hex" type="color" value="#${captureEscape(values.color_hex || "808080")}"><input data-add-color-field="color_hex" maxlength="7" required value="${captureEscape(values.color_hex || "808080")}" inputmode="text" spellcheck="false" placeholder="808080"></div></label>
      <label data-add-color-secondary hidden><span>${captureEscape(localText("Zweite Farbe", "Second color"))}</span><div class="color-input-pair"><input data-add-color-picker="secondary_color_hex" type="color" value="#${captureEscape(values.secondary_color_hex || "FFFFFF")}"><input data-add-color-field="secondary_color_hex" maxlength="7" value="${captureEscape(values.secondary_color_hex || "FFFFFF")}" inputmode="text" spellcheck="false" placeholder="FFFFFF"></div></label>
      <label data-add-color-direction hidden><span>${captureEscape(localText("Mehrfarbentyp", "Multi-color type"))}</span><select data-add-color-field="multi_color_direction"><option value="coaxial">Coaxial</option><option value="longitudinal">Longitudinal</option></select></label>
      <label><span>${captureEscape(localText("Anzahl", "Quantity"))}</span><input data-add-color-field="quantity" type="number" min="1" max="50" value="${captureEscape(values.quantity || 1)}" required></label>
      <label><span>${captureEscape(localText("Preis je Spule optional", "Price per spool optional"))}</span><input data-add-color-field="price" type="number" min="0" step="0.01" value="${captureEscape(values.price ?? "")}"><small data-add-color-total></small></label>
    </div>`;
  row.querySelector('[data-add-color-field="color_mode"]').value = values.color_mode || "single";
  updateNewColorRow(row);
  return row;
}

function normalizeHexInput(value) {
  return String(value || "").replace(/[^0-9a-f]/gi, "").slice(0, 6).toUpperCase();
}

function syncColorInputPair(container, fieldSelector, pickerSelector, source = null) {
  if (!container) return;
  const field = container.querySelector(fieldSelector);
  const picker = container.querySelector(pickerSelector);
  if (!field || !picker) return;
  if (source === picker) {
    field.value = String(picker.value || "").replace("#", "").toUpperCase();
    return;
  }
  const value = normalizeHexInput(field.value);
  field.value = value;
  if (value.length === 6) picker.value = `#${value}`;
}

function updateNewColorRow(row) {
  if (!row) return;
  const multi = row.querySelector('[data-add-color-field="color_mode"]')?.value === "multi";
  row.querySelector("[data-add-color-secondary]").hidden = !multi;
  row.querySelector("[data-add-color-direction]").hidden = !multi;
  const quantity = Number(row.querySelector('[data-add-color-field="quantity"]')?.value || 0);
  const priceRaw = row.querySelector('[data-add-color-field="price"]')?.value || "";
  const total = row.querySelector("[data-add-color-total]");
  if (total) total.textContent = priceRaw === "" ? "" : localText(`Gesamt: ${formatNumber(quantity * Number(priceRaw), 2)} €`, `Total: €${formatNumber(quantity * Number(priceRaw), 2)}`);
}

function ensureNewColorRow() {
  const list = document.getElementById("add-spool-new-color-list");
  if (list && !list.children.length) list.appendChild(newColorRow());
}

function toggleAddSpoolColorMode() {
  const isNew = document.getElementById("add-spool-color")?.value === NEW_COLOR_VALUE;
  document.querySelectorAll("[data-add-spool-existing-only]").forEach((item) => { item.hidden = isNew; });
  const block = document.querySelector("[data-add-spool-new-colors]");
  if (block) block.hidden = !isNew;
  const quantity = document.querySelector('#add-spool-form [name="quantity"]');
  if (quantity) quantity.required = !isNew;
  const partial = document.querySelector('#add-spool-form [name="partial_spool"]');
  if (partial && isNew) {
    partial.checked = false;
    partial.dispatchEvent(new Event("change"));
  }
  if (isNew) ensureNewColorRow();
}

function selectAddSpoolFilament(filamentId, { newColor = false } = {}) {
  const line = catalogProductLines().find((item) => (item.filaments || []).some((filament) => Number(filament.id) === Number(filamentId)));
  if (!line) return;
  const lineSelect = document.getElementById("add-spool-product-line");
  if (lineSelect) lineSelect.value = String(line.key);
  fillAddSpoolColors(newColor ? NEW_COLOR_VALUE : filamentId);
  if (newColor) document.getElementById("add-spool-color").value = NEW_COLOR_VALUE;
  toggleAddSpoolColorMode();
}


function filterRefillProductLineSelect() {
  const search = document.getElementById("add-refill-product-line-search");
  const select = document.getElementById("add-refill-product-line");
  if (!select) return;
  const previous = select.value;
  const query = String(search?.value || "").trim().toLocaleLowerCase(document.documentElement.lang || "de");
  const rows = catalogProductLines().filter((line) => !query || productLineSearchText(line).includes(query));
  fillSelect(select, rows, (line) => line.key, productLineLabel, localText("Produktlinie auswählen", "Select product line"));
  if ([...select.options].some((option) => option.value === previous)) select.value = previous;
  const count = document.getElementById("add-refill-product-line-count");
  if (count) count.textContent = localText(`${rows.length} Produktlinien`, `${rows.length} product lines`);
  fillAddRefillColors();
}

function selectedRefillProductLine() {
  const key = document.getElementById("add-refill-product-line")?.value || "";
  return catalogProductLines().find((line) => String(line.key) === String(key)) || null;
}

function fillAddRefillColors(preferredFilamentId = null) {
  const select = document.getElementById("add-refill-color");
  if (!select) return;
  const line = selectedRefillProductLine();
  const current = preferredFilamentId != null ? String(preferredFilamentId) : select.value;
  if (!line) {
    select.innerHTML = captureOption("", localText("Zuerst Produktlinie auswählen", "Select product line first"));
    toggleAddRefillColorMode();
    return;
  }
  const rows = line.filaments || [];
  select.innerHTML = [
    captureOption("", localText("Farbe auswählen", "Select color")),
    ...rows.map((filament) => captureOption(filament.id, colorVariantLabel(filament))),
    captureOption(NEW_COLOR_VALUE, localText("＋ Neue Farbe(n) hinzufügen", "＋ Add new color(s)")),
  ].join("");
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  toggleAddRefillColorMode();
}

function newRefillColorRow(values = {}) {
  const row = document.createElement("article");
  row.className = "add-color-row refill-color-row";
  row.innerHTML = `
    <div class="add-color-row-head"><strong>${captureEscape(localText("Neue Farbe", "New color"))}</strong><button class="remove-unit-button" data-remove-add-refill-color type="button" aria-label="${captureEscape(localText("Farbe entfernen", "Remove color"))}">×</button></div>
    <div class="add-color-row-grid">
      <label><span>${captureEscape(localText("Farbname", "Color name"))}</span><input data-add-refill-color-field="color_name" required maxlength="64" value="${captureEscape(values.color_name || "")}" placeholder="z. B. White"></label>
      <label><span>${captureEscape(localText("Farbtyp", "Color type"))}</span><select data-add-refill-color-field="color_mode"><option value="single">${captureEscape(localText("Einfarbig", "Single color"))}</option><option value="multi">${captureEscape(localText("Zweifarbig", "Two colors"))}</option></select></label>
      <label><span>${captureEscape(localText("Farbe", "Color"))}</span><div class="color-input-pair"><input data-add-refill-color-picker="color_hex" type="color" value="#${captureEscape(values.color_hex || "808080")}"><input data-add-refill-color-field="color_hex" maxlength="7" required value="${captureEscape(values.color_hex || "808080")}" inputmode="text" spellcheck="false" placeholder="808080"></div></label>
      <label data-add-refill-color-secondary hidden><span>${captureEscape(localText("Zweite Farbe", "Second color"))}</span><div class="color-input-pair"><input data-add-refill-color-picker="secondary_color_hex" type="color" value="#${captureEscape(values.secondary_color_hex || "FFFFFF")}"><input data-add-refill-color-field="secondary_color_hex" maxlength="7" value="${captureEscape(values.secondary_color_hex || "FFFFFF")}" inputmode="text" spellcheck="false" placeholder="FFFFFF"></div></label>
      <label data-add-refill-color-direction hidden><span>${captureEscape(localText("Mehrfarbentyp", "Multi-color type"))}</span><select data-add-refill-color-field="multi_color_direction"><option value="coaxial">Coaxial</option><option value="longitudinal">Longitudinal</option></select></label>
      <label><span>${captureEscape(localText("Anzahl", "Quantity"))}</span><input data-add-refill-color-field="quantity" type="number" min="1" max="50" value="${captureEscape(values.quantity || 1)}" required></label>
      <label><span>${captureEscape(localText("Preis je Einheit optional", "Price per unit optional"))}</span><input data-add-refill-color-field="price" type="number" min="0" step="0.01" value="${captureEscape(values.price ?? "")}"><small data-add-refill-color-total></small></label>
    </div>`;
  row.querySelector('[data-add-refill-color-field="color_mode"]').value = values.color_mode || "single";
  updateNewRefillColorRow(row);
  return row;
}

function updateNewRefillColorRow(row) {
  if (!row) return;
  const multi = row.querySelector('[data-add-refill-color-field="color_mode"]')?.value === "multi";
  row.querySelector("[data-add-refill-color-secondary]").hidden = !multi;
  row.querySelector("[data-add-refill-color-direction]").hidden = !multi;
  const quantity = Number(row.querySelector('[data-add-refill-color-field="quantity"]')?.value || 0);
  const priceRaw = row.querySelector('[data-add-refill-color-field="price"]')?.value || "";
  const total = row.querySelector("[data-add-refill-color-total]");
  if (total) total.textContent = priceRaw === "" ? "" : localText(`Gesamt: ${formatNumber(quantity * Number(priceRaw), 2)} €`, `Total: €${formatNumber(quantity * Number(priceRaw), 2)}`);
}

function ensureNewRefillColorRow() {
  const list = document.getElementById("add-refill-new-color-list");
  if (list && !list.children.length) list.appendChild(newRefillColorRow());
}

function toggleAddRefillColorMode() {
  const isNew = document.getElementById("add-refill-color")?.value === NEW_COLOR_VALUE;
  document.querySelectorAll("[data-add-refill-existing-only]").forEach((item) => { item.hidden = isNew; });
  const block = document.querySelector("[data-add-refill-new-colors]");
  if (block) block.hidden = !isNew;
  const quantity = document.querySelector('#add-refill-form [name="quantity"]');
  if (quantity) quantity.required = !isNew;
  const partial = document.querySelector('#add-refill-form [name="partial_spool"]');
  if (partial && isNew) {
    partial.checked = false;
    partial.dispatchEvent(new Event("change"));
  }
  if (isNew) ensureNewRefillColorRow();
}

function selectAddRefillFilament(filamentId, { newColor = false } = {}) {
  const line = catalogProductLines().find((item) => (item.filaments || []).some((filament) => Number(filament.id) === Number(filamentId)));
  if (!line) return;
  const lineSelect = document.getElementById("add-refill-product-line");
  if (lineSelect) lineSelect.value = String(line.key);
  fillAddRefillColors(newColor ? NEW_COLOR_VALUE : filamentId);
  if (newColor) document.getElementById("add-refill-color").value = NEW_COLOR_VALUE;
  toggleAddRefillColorMode();
}

function updateExistingSpoolPriceTotal() {
  const form = document.getElementById("add-spool-form");
  if (!form) return;
  const quantity = Number(form.querySelector('[name="quantity"]')?.value || 0);
  const raw = form.querySelector('[name="price"]')?.value || "";
  const target = form.querySelector("[data-add-spool-price-total]");
  if (target) target.textContent = raw === "" ? "" : localText(`Gesamt: ${formatNumber(quantity * Number(raw), 2)} €`, `Total: €${formatNumber(quantity * Number(raw), 2)}`);
}

function toggleCustomMaterial() {
  const select = document.getElementById("capture-material");
  const input = document.getElementById("capture-material-custom");
  const wrap = document.getElementById("capture-material-custom-wrap");
  if (!select || !input || !wrap) return;
  const custom = select.value === "__custom__";
  wrap.hidden = !custom;
  input.required = custom;
  if (!custom) input.value = "";
}

function selectedMaterial() {
  const select = document.getElementById("capture-material");
  if (select?.value === "__custom__") {
    return document.getElementById("capture-material-custom")?.value.trim() || "";
  }
  return select?.value || "";
}

function materialVariantsFor(material) {
  const groups = state.catalog?.material_variant_groups || {};
  return groups[material] || state.catalog?.material_variants || ["Normal"];
}

function updateMaterialVariantOptions() {
  const material = selectedMaterial();
  const select = document.getElementById("capture-material-variant");
  if (!select) return;
  const values = material ? materialVariantsFor(material) : [];
  fillSelect(select, values, (value) => value, (value) => value, t("common.please_select"));
  select.insertAdjacentHTML("beforeend", captureOption("__custom__", t("capture.custom_variant")));
  toggleCustomMaterialVariant();
}

function toggleCustomMaterialVariant() {
  const select = document.getElementById("capture-material-variant");
  const input = document.getElementById("capture-material-variant-custom");
  const wrap = document.getElementById("capture-material-variant-custom-wrap");
  if (!select || !input || !wrap) return;
  const custom = select.value === "__custom__";
  wrap.hidden = !custom;
  input.required = custom;
  if (!custom) input.value = "";
}

function fillSelect(select, rows, valueGetter, labelGetter, placeholder = null) {
  if (!select) return;
  const current = select.value;
  const markup = [];
  if (placeholder !== null) markup.push(captureOption("", placeholder));
  rows.forEach((row) => markup.push(captureOption(valueGetter(row), labelGetter(row))));
  select.innerHTML = markup.join("");
  if ([...select.options].some((option) => option.value === current)) select.value = current;
}

function filamentLabel(filament) {
  const color = filament.color_hex ? ` · #${filament.color_hex}` : "";
  return `${filament.vendor_name} · ${filament.name} · ${filament.material}${color}`;
}

function filamentSearchText(filament) {
  return [
    filament.vendor_name,
    filament.name,
    filament.material,
    filament.material_additives,
    filament.finish,
    filament.color_hex,
  ].filter(Boolean).join(" ").toLocaleLowerCase(document.documentElement.lang || "de");
}

function filterFilamentSelect(selectId) {
  const select = document.getElementById(selectId);
  if (!select) return;
  const input = document.querySelector(`[data-filament-search="${selectId}"]`);
  const query = String(input?.value || "").trim().toLocaleLowerCase(document.documentElement.lang || "de");
  const current = select.value;
  const rows = catalogFilaments().filter((item) => !query || filamentSearchText(item).includes(query));
  fillSelect(select, rows, (item) => item.id, filamentLabel, t("capture.select_filament"));
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  const count = document.querySelector(`[data-filament-search-count="${selectId}"]`);
  if (count) {
    count.textContent = query
      ? t("capture.filament_search_result", { count: rows.length })
      : t("capture.filament_search_total", { count: rows.length });
  }
}

function bindFilamentSearch() {
  document.querySelectorAll("[data-filament-search]").forEach((input) => {
    if (input.dataset.bound === "true") return;
    input.dataset.bound = "true";
    input.addEventListener("input", () => filterFilamentSelect(input.dataset.filamentSearch));
    input.addEventListener("search", () => filterFilamentSelect(input.dataset.filamentSearch));
  });
}

function carrierLabel(carrier) {
  const status = carrier.status === "measured"
    ? t("common.measured")
    : carrier.status === "observed"
      ? localText("aus vorhandener Spule", "from existing spool")
      : carrier.status === "unknown"
        ? localText("Gewicht beim Erfassen angeben", "enter weight during capture")
        : t("common.estimated");
  const core = Number(carrier.default_core_weight || 0);
  const total = Number(carrier.empty_weight || (Number(carrier.body_weight || 0) + core));
  return `${carrier.name} · ${formatNumber(total)} g${core ? ` (${formatNumber(carrier.body_weight)} + ${formatNumber(core)} g Kern)` : ""} · ${status}`;
}

function populateCaptureCatalog() {
  if (!state.catalog) return;

  fillSelect(
    document.getElementById("capture-vendor-select"),
    [{ id: "new", name: t("capture.new_vendor") }, ...(state.catalog.vendors || [])],
    (vendor) => vendor.id,
    (vendor) => vendor.name,
    t("common.please_select"),
  );
  fillSelect(document.getElementById("capture-material"), state.catalog.materials || [], (value) => value, (value) => value, t("common.please_select"));
  document.getElementById("capture-material")?.insertAdjacentHTML("beforeend", captureOption("__custom__", t("capture.custom_material")));
  toggleCustomMaterial();
  const additives = state.catalog?.technical_additives || state.catalog?.material_variants || [];
  const additiveTarget = document.getElementById("capture-additive-options");
  if (additiveTarget) {
    additiveTarget.innerHTML = additives.map((value) => `<label class="additive-option"><input type="checkbox" name="material_additives" value="${captureEscape(value)}"><span>${captureEscape(value)}</span></label>`).join("");
  }
  fillSelect(document.getElementById("capture-finish"), state.catalog.finishes || ["Normal"], (value) => value, (value) => value, t("common.please_select"));

  filterProductLineSelect();
  filterRefillProductLineSelect();
  ["add-spool-location", "add-refill-location"].forEach((id) => {
    const select = document.getElementById(id);
    fillSelect(select, catalogLocations(), (value) => value, (value) => value, t("common.please_select"));
    decorateLocationSelect(select);
  });
  ["add-spool-carrier", "add-refill-carrier"].forEach((id) => {
    const select = document.getElementById(id);
    const current = select?.value || "";
    fillSelect(select, catalogCarriers(), (item) => item.name, carrierLabel, t("common.please_select"));
    select?.insertAdjacentHTML("beforeend", captureOption(CUSTOM_CARRIER_VALUE, localText("＋ Neuen Träger erfassen", "＋ Add new carrier")));
    if (current === CUSTOM_CARRIER_VALUE) select.value = CUSTOM_CARRIER_VALUE;
  });

  document.querySelectorAll("[data-capture-location]").forEach((select) => {
    fillSelect(select, catalogLocations(), (value) => value, (value) => value, t("common.please_select"));
    decorateLocationSelect(select);
  });
  document.querySelectorAll("[data-capture-carrier]").forEach((select) => {
    const current = select.value || "";
    fillSelect(select, catalogCarriers(), (item) => item.name, carrierLabel, t("common.please_select"));
    select.insertAdjacentHTML("beforeend", captureOption(CUSTOM_CARRIER_VALUE, localText("＋ Neuen Träger erfassen", "＋ Add new carrier")));
    if (current === CUSTOM_CARRIER_VALUE) select.value = CUSTOM_CARRIER_VALUE;
    updateUnitCarrier(select.closest(".capture-unit-row"));
  });
  updateExistingCarrierWeight();
  updateExistingRefillFields();
}

function createUnitRow(values = {}) {
  const row = document.createElement("article");
  row.className = "capture-unit-row";
  row.innerHTML = `
    <div class="capture-unit-head">
      <div><span class="eyebrow">${t("capture.color_unit")}</span><strong data-unit-title>${captureEscape(values.color_name || t("capture.new_color"))}</strong></div>
      <button class="remove-unit-button" type="button" data-remove-unit aria-label="${t("capture.remove_color")}">×</button>
    </div>
    <div class="capture-unit-grid">
      <label><span>${t("capture.color_name")}</span><input data-unit-field="color_name" required value="${captureEscape(values.color_name || "")}" placeholder="z. B. Almond Purple"></label>
      <label><span>${t("capture.color_mode")}</span><select data-unit-field="color_mode" required><option value="single">${t("capture.single_color")}</option><option value="multi">${t("capture.two_colors")}</option></select></label>
      <label><span>${t("capture.color_primary")}</span><div class="color-input-pair"><input data-unit-color-picker="primary" type="color" value="#${captureEscape(values.color_hex || "808080")}"><input data-unit-field="color_hex" maxlength="7" required value="${captureEscape(values.color_hex || "808080")}"></div></label>
      <label data-multi-color hidden><span>${t("capture.color_secondary")}</span><div class="color-input-pair"><input data-unit-color-picker="secondary" type="color" value="#${captureEscape(values.secondary_color_hex || "FFFFFF")}"><input data-unit-field="secondary_color_hex" maxlength="7" value="${captureEscape(values.secondary_color_hex || "FFFFFF")}"></div></label>
      <label data-multi-direction hidden><span>${t("capture.multi_direction")}</span><select data-unit-field="multi_color_direction"><option value="">${t("common.please_select")}</option><option value="coaxial">${t("capture.multi_coaxial")}</option><option value="longitudinal">${t("capture.multi_longitudinal")}</option></select></label>
      <label><span>${t("capture.quantity")}</span><input data-unit-field="quantity" type="number" min="1" max="50" value="${captureEscape(values.quantity || 1)}" required></label>
      <label><span>${t("capture.kind")}</span><select data-unit-field="kind" required><option value="">${t("common.please_select")}</option><option value="original_spool">${captureEscape(localText("Originalspule", "Original spool"))}</option><option value="refill_mounted">${captureEscape(localText("Refill auf Träger", "Refill on carrier"))}</option><option value="refill_unopened">${captureEscape(localText("Ungeöffnetes Refill", "Unopened refill"))}</option><option value="respooled">${captureEscape(localText("Umgespulte Rolle", "Respooled roll"))}</option></select></label>
      <label data-location-field><span>${t("capture.location")}</span><select data-unit-field="location" data-capture-location required></select><input data-custom-location hidden maxlength="64" placeholder="${t("capture.new_location_placeholder")}"></label>
      <label data-unit-carrier-block><span>${t("capture.carrier")}</span><select data-unit-field="carrier_type" data-capture-carrier required></select></label>
      <label data-unit-custom-carrier hidden><span>${captureEscape(localText("Neuer Trägername", "New carrier name"))}</span><input data-unit-field="custom_carrier_name" maxlength="128" placeholder="${captureEscape(localText("z. B. Creality Pappe", "e.g. Creality cardboard"))}"></label>
      <label data-unit-custom-carrier hidden><span>${captureEscape(localText("Leergewicht inkl. Kern g", "Tare weight incl. core g"))}</span><input data-unit-field="carrier_empty_weight" type="number" min="0.1" max="5000" step="0.1"></label>
      <label data-unit-core-block><span>${t("capture.core_weight")}</span><input data-unit-field="core_weight" type="number" min="0" max="2000" step="1" value="0"></label>
      <label data-unit-weight-source-block><span>${captureEscape(localText("Leergewicht-Quelle", "Tare weight source"))}</span><select data-unit-field="spool_weight_source" required><option value="measured">${captureEscape(t("common.measured"))}</option><option value="estimated">${captureEscape(t("common.estimated"))}</option></select></label>
      <label><span>${t("capture.optional_price")}</span><input data-unit-field="price" type="number" min="0" step="0.01" placeholder="0,00"></label>
      <label class="checkbox-setting span-2"><input data-unit-field="partial_spool" type="checkbox"><span>${captureEscape(localText("Rolle ist bereits angebrochen", "Spool is already partially used"))}</span></label>
      <div class="partial-weight-grid span-2" data-unit-partial-fields hidden><label><span>${captureEscape(localText("Aktuellen Bestand eingeben als", "Enter current stock as"))}</span><select data-unit-field="current_weight_mode"><option value="filament">${captureEscape(localText("Filamentrest netto", "Net filament remaining"))}</option><option value="gross">${captureEscape(localText("Gemessenes Gesamtgewicht", "Measured gross weight"))}</option></select></label><label><span>${captureEscape(localText("Aktuelles Gewicht g", "Current weight g"))}</span><input data-unit-field="current_weight" type="number" min="0" max="20000" step="0.1"></label></div>
      <details class="span-2 capture-extra-details"><summary>${captureEscape(localText("Zusatzinformationen", "Additional information"))}</summary><div class="capture-unit-grid"><label><span>${captureEscape(localText("Chargennummer", "Lot number"))}</span><input data-unit-field="lot_nr" maxlength="64"></label><label><span>${captureEscape(localText("Kommentar", "Comment"))}</span><input data-unit-field="comment" maxlength="1024"></label><label class="span-2" data-unit-core-system-block><span>${captureEscape(localText("Kern-/Refill-System optional", "Core/refill system optional"))}</span><input data-unit-field="core_system" maxlength="128" placeholder="${captureEscape(localText("z. B. Bambu-kompatibel", "e.g. Bambu-compatible"))}"><small>${captureEscape(localText("Nur eintragen, wenn die Kompatibilität später wichtig ist oder sicher bekannt ist.", "Only enter this if compatibility matters later or is known with confidence."))}</small></label></div></details>
      <div class="carrier-weight-summary span-2" data-unit-weight>${t("capture.empty_weight_pending")}</div>
    </div>`;
  const initialKind = { spool: "original_spool", refill: "refill_unopened" }[values.kind] || values.kind || "";
  row.querySelector('[data-unit-field="kind"]').value = initialKind;
  row.querySelector('[data-unit-field="color_mode"]').value = values.color_mode || "single";
  row.querySelector('[data-unit-field="multi_color_direction"]').value = values.multi_color_direction || "";
  row.querySelector('[data-unit-field="spool_weight_source"]').value = values.spool_weight_source || "measured";
  [["primary", "color_hex"], ["secondary", "secondary_color_hex"]].forEach(([pickerName, fieldName]) => {
    const picker = row.querySelector(`[data-unit-color-picker="${pickerName}"]`);
    const field = row.querySelector(`[data-unit-field="${fieldName}"]`);
    picker.addEventListener("input", (event) => { field.value = event.target.value.slice(1).toUpperCase(); });
    field.addEventListener("input", (event) => {
      const value = event.target.value.replace(/[^0-9a-f]/gi, "").slice(0, 6).toUpperCase();
      event.target.value = value;
      if (value.length === 6) picker.value = `#${value}`;
    });
  });
  row.querySelector('[data-unit-field="color_name"]').addEventListener("input", (event) => {
    row.querySelector("[data-unit-title]").textContent = event.target.value || t("capture.new_color");
  });
  row.querySelector('[data-unit-field="kind"]').addEventListener("change", () => updateUnitCarrier(row));
  row.querySelector('[data-unit-field="location"]').addEventListener("change", (event) => toggleCustomLocation(event.target));
  row.querySelector('[data-unit-field="color_mode"]').addEventListener("change", () => updateUnitColorMode(row));
  row.querySelector('[data-unit-field="carrier_type"]').addEventListener("change", () => updateUnitCarrier(row, true));
  row.querySelector('[data-unit-field="custom_carrier_name"]').addEventListener("input", () => updateUnitCarrier(row));
  row.querySelector('[data-unit-field="carrier_empty_weight"]').addEventListener("input", () => updateUnitCarrier(row));
  row.querySelector('[data-unit-field="core_weight"]').addEventListener("input", () => updateUnitCarrier(row));
  row.querySelector('[data-unit-field="spool_weight_source"]').addEventListener("change", () => updateUnitCarrier(row));
  row.querySelector('[data-unit-field="partial_spool"]').addEventListener("change", (event) => {
    const fields = row.querySelector("[data-unit-partial-fields]");
    fields.hidden = !event.target.checked;
    const input = row.querySelector('[data-unit-field="current_weight"]');
    input.required = event.target.checked;
    if (!event.target.checked) input.value = "";
  });
  row.querySelector("[data-remove-unit]").addEventListener("click", () => {
    if (document.querySelectorAll("#capture-unit-list .capture-unit-row").length <= 1) {
      showToast(t("capture.minimum_color"), true);
      return;
    }
    row.remove();
  });
  document.getElementById("capture-unit-list").appendChild(row);
  populateCaptureCatalog();
  updateUnitCarrier(row, true);
  updateUnitColorMode(row);
  return row;
}

function updateUnitColorMode(row) {
  if (!row) return;
  const multi = row.querySelector('[data-unit-field="color_mode"]')?.value === "multi";
  const secondaryBlock = row.querySelector("[data-multi-color]");
  const directionBlock = row.querySelector("[data-multi-direction]");
  const secondary = row.querySelector('[data-unit-field="secondary_color_hex"]');
  const direction = row.querySelector('[data-unit-field="multi_color_direction"]');
  secondaryBlock.hidden = !multi;
  directionBlock.hidden = !multi;
  secondary.required = multi;
  direction.required = multi;
}

function carrierPreset(name) {
  return catalogCarriers().find((item) => item.name === name) || null;
}

function defaultWeightSource(preset = null) {
  return preset?.status === "estimated" ? "estimated" : "measured";
}

function weightSourceLabel(value) {
  return value === "estimated" ? t("common.estimated") : t("common.measured");
}

function setWeightSource(select, preset = null, force = false) {
  if (!select) return;
  if (force || !select.value) select.value = defaultWeightSource(preset);
}

function updateUnitCarrier(row, setDefaultCore = false) {
  if (!row) return;
  const kind = row.querySelector('[data-unit-field="kind"]')?.value || "";
  const carrierBlock = row.querySelector("[data-unit-carrier-block]");
  const coreBlock = row.querySelector("[data-unit-core-block]");
  const coreSystemBlock = row.querySelector("[data-unit-core-system-block]");
  const summary = row.querySelector("[data-unit-weight]");
  const carrierSelect = row.querySelector('[data-unit-field="carrier_type"]');
  const coreInput = row.querySelector('[data-unit-field="core_weight"]');
  const sourceBlock = row.querySelector("[data-unit-weight-source-block]");
  const sourceSelect = row.querySelector('[data-unit-field="spool_weight_source"]');
  const customBlocks = row.querySelectorAll("[data-unit-custom-carrier]");
  const customName = row.querySelector('[data-unit-field="custom_carrier_name"]');
  const customWeight = row.querySelector('[data-unit-field="carrier_empty_weight"]');
  if (!kind) {
    carrierBlock.hidden = true;
    coreBlock.hidden = true;
    if (sourceBlock) sourceBlock.hidden = true;
    if (coreSystemBlock) coreSystemBlock.hidden = true;
    summary.textContent = t("capture.choose_kind");
    return;
  }
  const needsCarrier = ["original_spool", "refill_mounted", "respooled", "spool"].includes(kind);
  const unopenedRefill = ["refill_unopened", "refill"].includes(kind);
  carrierBlock.hidden = !needsCarrier;
  coreBlock.hidden = false;
  if (sourceBlock) sourceBlock.hidden = false;
  if (coreSystemBlock) coreSystemBlock.hidden = kind === "original_spool" || kind === "spool";
  carrierSelect.required = needsCarrier;
  const customCarrier = needsCarrier && carrierSelect.value === CUSTOM_CARRIER_VALUE;
  customBlocks.forEach((block) => { block.hidden = !customCarrier; });
  if (customName) customName.required = customCarrier;
  if (customWeight) customWeight.required = customCarrier;
  if (unopenedRefill) {
    if (setDefaultCore && !Number(coreInput.value || 0)) coreInput.value = Number(state.catalog?.default_refill_core_weight || 26);
    setWeightSource(sourceSelect, null, setDefaultCore);
    const core = Number(coreInput.value || 0);
    summary.innerHTML = `<strong>${captureEscape(localText(`Leergewicht: ${formatNumber(core)} g`, `Tare weight: ${formatNumber(core)} g`))}</strong><span>${captureEscape(localText("Nur der Kern des ungeöffneten Refills wird berücksichtigt.", "Only the unopened refill core is included."))} · ${captureEscape(weightSourceLabel(sourceSelect?.value))}</span>`;
    return;
  }
  if (customCarrier) {
    setWeightSource(sourceSelect, null, setDefaultCore);
    const name = customName?.value.trim() || localText("Neuer Träger", "New carrier");
    const total = Number(customWeight?.value || 0);
    summary.innerHTML = total > 0
      ? `<strong>${captureEscape(localText(`Leergewicht: ${formatNumber(total)} g`, `Tare weight: ${formatNumber(total)} g`))}</strong><span>${captureEscape(name)} · ${captureEscape(localText("benutzerdefiniert", "custom"))} · ${captureEscape(weightSourceLabel(sourceSelect?.value))}</span>`
      : captureEscape(localText("Bitte das gemessene Leergewicht inklusive Kern eintragen.", "Enter the measured tare weight including core."));
    return;
  }
  const preset = carrierPreset(carrierSelect.value);
  if (!preset) {
    summary.textContent = t("capture.choose_carrier");
    return;
  }
  if (setDefaultCore) coreInput.value = Number(preset.default_core_weight || 0);
  setWeightSource(sourceSelect, preset, setDefaultCore);
  const core = Number(coreInput.value || 0);
  const total = Number(preset.body_weight || 0) + core;
  const status = weightSourceLabel(sourceSelect?.value);
  summary.innerHTML = `<strong>${t("capture.native_empty_weight", { weight: formatNumber(total) })}</strong><span>${t("capture.carrier_details", { name: captureEscape(preset.name), body: formatNumber(preset.body_weight), core: formatNumber(core), status })}</span>`;
}

function updateExistingCarrierWeight() {
  const select = document.getElementById("add-spool-carrier");
  const coreInput = document.getElementById("add-spool-core");
  const summary = document.getElementById("add-spool-weight-summary");
  const source = document.getElementById("add-spool-weight-source");
  if (!select || !coreInput || !summary) return;
  if (select.value === CUSTOM_CARRIER_VALUE) {
    setWeightSource(source, null);
    const name = document.querySelector('#add-spool-form [name="custom_carrier_name"]')?.value.trim() || localText("Neuer Träger", "New carrier");
    const weight = Number(document.querySelector('#add-spool-form [name="carrier_empty_weight"]')?.value || 0);
    summary.innerHTML = weight > 0
      ? `<strong>${captureEscape(localText(`Leergewicht: ${formatNumber(weight)} g`, `Tare weight: ${formatNumber(weight)} g`))}</strong><span>${captureEscape(name)} · ${captureEscape(localText("benutzerdefiniert", "custom"))} · ${captureEscape(weightSourceLabel(source?.value))}</span>`
      : captureEscape(localText("Bitte das gemessene Leergewicht inklusive Kern eintragen.", "Enter the measured tare weight including core."));
    return;
  }
  const preset = carrierPreset(select.value);
  if (!preset) {
    summary.textContent = t("capture.choose_carrier");
    return;
  }
  setWeightSource(source, preset);
  const core = Number(coreInput.value || 0);
  summary.innerHTML = `<strong>${t("capture.native_empty_weight", { weight: formatNumber(Number(preset.body_weight) + core) })}</strong><span>${t("capture.carrier_details_no_status", { name: captureEscape(preset.name), body: formatNumber(preset.body_weight), core: formatNumber(core) })} · ${captureEscape(weightSourceLabel(source?.value))}</span>`;
}

function setCaptureStep(step) {
  captureState.step = Math.min(3, Math.max(1, Number(step)));
  document.querySelectorAll("[data-capture-step-panel]").forEach((panel) => {
    panel.hidden = Number(panel.dataset.captureStepPanel) !== captureState.step;
  });
  document.querySelectorAll("[data-capture-step-button]").forEach((button) => {
    const value = Number(button.dataset.captureStepButton);
    button.classList.toggle("active", value === captureState.step);
    button.classList.toggle("complete", value < captureState.step);
  });
}

function validatePanel(step) {
  const panel = document.querySelector(`[data-capture-step-panel="${step}"]`);
  const controls = [...panel.querySelectorAll("input:not([type=hidden]), select")].filter((control) => !control.closest("[hidden]"));
  const invalid = controls.find((control) => !control.checkValidity());
  if (invalid) {
    invalid.reportValidity();
    return false;
  }
  if (step === 1) {
    const vendorName = document.getElementById("capture-vendor-name");
    if (!vendorName.value.trim()) {
      vendorName.setCustomValidity(t("capture.vendor_required"));
      vendorName.reportValidity();
      vendorName.setCustomValidity("");
      return false;
    }
  }
  return true;
}

function unitPayload(row) {
  const value = (name) => row.querySelector(`[data-unit-field="${name}"]`)?.value ?? "";
  const kind = value("kind");
  const price = value("price");
  const selectedCarrier = value("carrier_type");
  const customCarrier = selectedCarrier === CUSTOM_CARRIER_VALUE;
  const selectedPreset = carrierPreset(selectedCarrier);
  const partial = Boolean(row.querySelector('[data-unit-field="partial_spool"]')?.checked);
  return {
    color_name: value("color_name").trim(),
    color_mode: value("color_mode") || "single",
    color_hex: value("color_hex").replace(/^#/, "").toUpperCase(),
    secondary_color_hex: value("secondary_color_hex").replace(/^#/, "").toUpperCase(),
    multi_color_direction: value("multi_color_direction") || null,
    quantity: Number(value("quantity")),
    kind,
    carrier_type: ["original_spool", "refill_mounted", "respooled", "spool"].includes(kind) ? (customCarrier ? value("custom_carrier_name").trim() : selectedCarrier) : null,
    carrier_empty_weight: customCarrier
      ? Number(value("carrier_empty_weight") || 0)
      : (selectedPreset?.custom ? Number(selectedPreset.empty_weight || selectedPreset.body_weight || 0) : null),
    spool_weight_source: value("spool_weight_source") || defaultWeightSource(selectedPreset),
    core_weight: Number(value("core_weight") || 0),
    core_system: value("core_system").trim() || null,
    location: selectedLocation(row.querySelector('[data-unit-field="location"]')),
    price: price === "" ? null : Number(price),
    lot_nr: value("lot_nr").trim() || null,
    comment: value("comment").trim() || null,
    current_weight_mode: partial ? (value("current_weight_mode") || "filament") : "full",
    current_weight: partial ? Number(value("current_weight") || 0) : null,
  };
}

function newCapturePayload() {
  const form = document.getElementById("new-capture-form");
  const data = new FormData(form);
  const vendorId = data.get("vendor_id");
  const customAdditives = String(data.get("material_additives_custom") || "").split(",").map((value) => value.trim()).filter(Boolean);
  const selectedAdditives = data.getAll("material_additives").map((value) => String(value).trim()).filter(Boolean);
  return {
    mode: "new_product_line",
    product_line: {
      vendor_id: vendorId && vendorId !== "new" ? Number(vendorId) : null,
      vendor_name: String(data.get("vendor_name") || "").trim(),
      product_line: String(data.get("product_line") || "").trim(),
      material: String(data.get("material") === "__custom__" ? data.get("material_custom") : data.get("material") || "PLA").trim(),
      material_variant: "",
      material_additives: [...new Set([...selectedAdditives, ...customAdditives])],
      finish: String(data.get("finish") || "Normal"),
      density: Number(data.get("density")),
      diameter: Number(data.get("diameter")),
      nominal_weight: Number(data.get("nominal_weight")),
      article_number: String(data.get("article_number") || "").trim() || null,
      settings_extruder_temp: data.get("settings_extruder_temp") === "" ? null : Number(data.get("settings_extruder_temp")),
      settings_bed_temp: data.get("settings_bed_temp") === "" ? null : Number(data.get("settings_bed_temp")),
      external_id: String(data.get("external_id") || "").trim() || null,
      comment: String(data.get("filament_comment") || "").trim() || null,
    },
    units: [...document.querySelectorAll("#capture-unit-list .capture-unit-row")].map(unitPayload),
  };
}

async function requestCapturePreview(payload) {
  const response = await fetch(apiUrl("spoolman/capture/preview"), {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return readJson(response);
}

async function requestCaptureExecution(previewId) {
  const response = await fetch(apiUrl("spoolman/capture/execute"), {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      preview_id: previewId,
      confirmation: "WRITE_TO_SPOOLMAN",
    }),
  });
  return readJson(response);
}

function operationLabel(operation) {
  if (operation.path.endsWith("/vendor")) return t("capture.op.vendor");
  if (operation.path.endsWith("/filament")) return t("capture.op.filament");
  if (operation.path.endsWith("/spool")) return t("capture.op.spool");
  if (operation.path.includes("/setting/extra_fields_") || operation.path.includes("/field/")) return t("capture.op.extra_fields");
  if (operation.path.includes("/spool/")) return t("spool.metadata.op_update");
  if (operation.path.endsWith("/setting/locations")) return t("capture.op.locations");
  return operation.path;
}


function localText(de, en) {
  return String(document.documentElement.lang || "de").toLowerCase().startsWith("en") ? en : de;
}

function normalizedOperationPath(operation) {
  return String(operation?.path || "").replace(/^https?:\/\/[^/]+/i, "").replace(/^\/api\/v1\//, "").replace(/^\//, "");
}

function isFirstWriteSpoolCreate(operation) {
  return String(operation?.method || "").toUpperCase() === "POST" && normalizedOperationPath(operation) === "spool";
}

function isControlledCaptureCreate(operation) {
  const method = String(operation?.method || "").toUpperCase();
  const path = normalizedOperationPath(operation);
  if (method === "PATCH" && operation?.virtual_assignment === true) {
    return /^spool\/\$spool_auto_\d+\.id$/.test(path)
      && /^virtual_.+_tray_\d+$/.test(String(operation?.payload?.extra?.active_tray || "").replace(/^"|"$/g, ""));
  }
  if (method !== "POST") return false;
  return [
    "vendor", "filament", "spool",
    "setting/extra_fields_filament", "setting/extra_fields_spool",
  ].includes(path) || /^field\/(filament|spool)\/[a-z0-9_]+$/.test(path);
}

function isFirstWriteSpoolUpdate(operation) {
  return String(operation?.method || "").toUpperCase() === "PATCH" && /^spool\/\d+$/.test(normalizedOperationPath(operation));
}

function isControlledMaintenanceOperation(operation) {
  const method = String(operation?.method || "").toUpperCase();
  const path = normalizedOperationPath(operation);
  return (method === "POST" && (path === "setting/extra_fields_spool" || /^field\/spool\/[a-z0-9_]+$/.test(path))) || isFirstWriteSpoolUpdate(operation);
}

function operationsMatch(preview, predicate) {
  const operations = Array.isArray(preview?.operations) ? preview.operations : [];
  return operations.length > 0 && operations.every(predicate);
}

function firstWriteBlockedMarkup(kind) {
  const description = kind === "maintenance"
    ? localText(
        "Der erste Schreibblock erlaubt hier ausschließlich die geprüfte Aktualisierung einer vorhandenen Spule.",
        "The first write stage only permits the reviewed update of an existing spool here.",
      )
    : localText(
        "Freigegeben sind neue Hersteller, neue Filamente und die dazugehörigen Spulen. Fehlende Helper-Zusatzfelder dürfen nach sichtbarer Vorschau ergänzt werden; neue Lagerorte bleiben noch gesperrt.",
        "New vendors, new filaments and their spools are enabled. Missing Helper extra fields may be added after a visible preview; new locations remain blocked.",
      );
  return `<section class="write-gate is-disabled"><div><strong>${captureEscape(localText("Kontrollierter Schreibblock", "Controlled write stage"))}</strong><p>${captureEscape(description)}</p></div><span class="preview-safety-badge">DEV · blocked</span></section>`;
}

function createdSpoolIds(result) {
  return (result?.results || [])
    .filter((item) => isFirstWriteSpoolCreate(item) && item.id != null && item.status !== "failed")
    .map((item) => Number(item.id))
    .filter(Number.isFinite);
}

function verifyCreatedSpools(result) {
  const ids = createdSpoolIds(result);
  if (!ids.length) return false;
  const loaded = new Set((state.spools || []).map((spool) => Number(spool.id)));
  return ids.every((id) => loaded.has(id));
}

function createdEntityIds(result, entityPath) {
  return (result?.results || [])
    .filter((item) => normalizedOperationPath(item) === entityPath && item.id != null && item.status === "created")
    .map((item) => Number(item.id))
    .filter(Number.isFinite);
}

function verifyCreatedMasterData(result) {
  const vendorIds = createdEntityIds(result, "vendor");
  const filamentIds = createdEntityIds(result, "filament");
  const vendors = new Set((state.catalog?.vendors || []).map((item) => Number(item.id)));
  const filaments = new Set((state.catalog?.filaments || []).map((item) => Number(item.id)));
  return vendorIds.every((id) => vendors.has(id)) && filamentIds.every((id) => filaments.has(id));
}

function verifyCaptureWrite(result) {
  return verifyCreatedSpools(result) && verifyCreatedMasterData(result);
}

function kpiAssetUrl(name) {
  const script = [...document.scripts].find((item) => /\/static\/js\/capture\.js(?:\?|$)/.test(item.src));
  const url = new URL(`../img/kpi/${name}.png`, script?.src || document.baseURI);
  url.searchParams.set("v", "1.0.0");
  return url.href;
}

function dashboardKpiAsset(label) {
  const value = String(label || "").trim().toLowerCase();
  if (!value || value.includes("gesamtgewicht") || value.includes("total weight")) return null;
  if (value === "gesamt" || value === "total" || value.includes("spulen gesamt")) return "total";
  if (value.includes("verfügbar") || value.includes("available")) return "available";
  if (value.includes("refill")) return "refills";
  if (value.includes("kritisch") || value.includes("critical")) return "critical";
  if (value.includes("niedrig") || value.includes("unter 25") || value.includes("low")) return "low";
  if (value === "leer" || value.includes("empty")) return "empty";
  return null;
}

function applyDashboardKpiImages() {
  document.querySelectorAll(".dashboard-kpi").forEach((card) => {
    const label = card.querySelector(".kpi-label")?.textContent || "";
    const asset = dashboardKpiAsset(label);
    const art = card.querySelector(".kpi-art");
    if (!asset || !art || art.dataset.rptmKpiAsset === asset) return;
    art.dataset.rptmKpiAsset = asset;
    const url = kpiAssetUrl(asset);
    if (art.tagName === "IMG") {
      art.src = url;
    } else {
      art.innerHTML = `<img src="${captureEscape(url)}" alt="" aria-hidden="true" style="width:100%;height:100%;object-fit:contain;display:block;mix-blend-mode:normal">`;
    }
  });
}

function previewUnitCard(unit) {
  const carrier = unit.carrier;
  const colors = Array.isArray(unit.multi_color_hexes) && unit.multi_color_hexes.length >= 2 ? unit.multi_color_hexes : [unit.color_hex];
  const colorStyle = colors.length >= 2 ? `background:linear-gradient(90deg,#${captureEscape(colors[0])} 0 50%,#${captureEscape(colors[1])} 50% 100%)` : `--preview-color:#${captureEscape(colors[0])}`;
  const kindLabels = {
    original_spool: localText("Originalspule", "Original spool"),
    refill_mounted: localText("Refill auf Träger", "Refill on carrier"),
    refill_unopened: localText("Ungeöffnetes Refill", "Unopened refill"),
    respooled: localText("Umgespulte Rolle", "Respooled roll"),
  };
  return `<article class="preview-unit-card">
    <span class="preview-color" style="${colorStyle}"></span>
    <div><strong>${captureEscape(unit.filament_name)}</strong><small>${captureEscape(kindLabels[unit.kind] || unit.kind)} · ${unit.quantity}× · ${captureEscape(unit.location)}</small></div>
    <div class="preview-unit-meta"><span>${unit.filament_action === "reuse_filament" ? t("capture.filament_existing") : t("capture.filament_new")}</span><strong>${carrier ? t("capture.empty_weight", { weight: formatNumber(carrier.empty_weight) }) : t("capture.without_carrier")}</strong><small>${captureEscape(localText(`Restbestand: ${formatNumber(unit.remaining_weight)} g`, `Remaining: ${formatNumber(unit.remaining_weight)} g`))}</small></div>
  </article>`;
}

function writeGateMarkup(preview) {
  if (!preview.write_enabled) {
    return `<section class="write-gate is-disabled"><div><strong>${t("capture.write_gate_title")}</strong><p>${t("capture.write_disabled_config")}</p></div><span class="preview-safety-badge">write_enabled: false</span></section>`;
  }
  if (!preview.first_write_allowed || !operationsMatch(preview, isControlledCaptureCreate)) return firstWriteBlockedMarkup("capture");
  if (!preview.can_execute) {
    const missing = Object.entries(preview.extra_field_check?.missing || {}).map(([entity, keys]) => `${entity}: ${keys.join(", ")}`);
    const invalid = Object.entries(preview.extra_field_check?.invalid || {}).map(([entity, values]) => `${entity}: ${values.join(", ")}`);
    const repairs = Object.entries(preview.extra_field_check?.repairs || {}).map(([entity, values]) => `${entity}: ${values.map((item) => item.key).join(", ")}`);
    const fields = [...missing, ...invalid, ...repairs].join(" · ");
    const canCreate = (missing.length > 0 || repairs.length > 0) && invalid.length === 0;
    const explanation = canCreate
      ? localText(`Benötigte Felder oder Auswahlwerte müssen ergänzt werden: ${fields}`, `Required fields or choice values must be added: ${fields}`)
      : t("capture.missing_extra_fields", { fields: captureEscape(fields) });
    return `<section class="write-gate is-disabled"><div><strong>${t("capture.write_gate_title")}</strong><p>${captureEscape(explanation)}</p>${canCreate ? `<button class="secondary-button" type="button" data-enable-extra-fields>${captureEscape(localText("Änderungen prüfen und mit anlegen", "Review and create changes"))}</button>` : ""}</div><span class="preview-safety-badge">write_enabled: true · blocked</span></section>`;
  }
  return `<section class="write-gate is-enabled">
    <div><strong>${t("capture.write_gate_title")}</strong><p>${t("capture.write_gate_description")}</p><small>${t("capture.single_use_preview")}</small></div>
    <label class="write-confirm"><input type="checkbox" data-write-confirm><span>${t("capture.write_confirm_checkbox")}</span></label>
    <button class="primary-button write-execute-button" type="button" data-execute-preview="${captureEscape(preview.preview_id)}" data-operation-count="${Number(preview.totals?.planned_operations || 0)}" disabled>${t("capture.execute_button")}</button>
  </section>`;
}

async function enableMissingExtraFields(button) {
  if (!captureState.lastPreview) return;
  button.disabled = true;
  try {
    const preferences = { ...currentLocationPreferences(), auto_manage_extra_fields: true };
    const response = await fetch(apiUrl("helper/location-settings"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preferences),
    });
    state.locationPreferences = await readJson(response);
    const checkbox = document.getElementById("auto-manage-extra-fields");
    if (checkbox) checkbox.checked = true;
    await loadSpoolman(false);
    const preview = await requestCapturePreview(captureState.lastPreview.payload);
    renderCapturePreview(document.getElementById(captureState.lastPreview.targetId), preview);
    showToast(localText("Fehlende Felder wurden in die Schreibvorschau aufgenommen.", "Missing fields were added to the write preview."));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function executionResultRows(results) {
  return (results || []).map((result) => {
    const label = result.status === "created" ? t("capture.result_created") : result.status === "updated" ? t("capture.result_updated") : result.status === "reused" ? t("capture.result_reused") : t("capture.result_failed");
    return `<tr><td>${captureEscape(result.index)}</td><td><span class="method-badge">${captureEscape(result.method || "POST")}</span></td><td>${captureEscape(operationLabel(result))}</td><td><code>${captureEscape(result.path || "")}</code></td><td><span class="execution-${captureEscape(result.status || "failed")}">${captureEscape(label)}${result.id != null ? ` · #${captureEscape(result.id)}` : ""}</span></td></tr>`;
  }).join("");
}

function renderExecutionResult(target, result, failed = false) {
  const results = result?.results || [];
  const executed = Number(result?.executed_operations || results.filter((item) => item.status !== "failed").length);
  const created = results.filter((item) => item.status === "created").length;
  const updated = results.filter((item) => item.status === "updated").length;
  const reused = Number(result?.reused_operations || results.filter((item) => item.status === "reused").length);
  const box = document.createElement("section");
  box.className = `execution-result${failed ? " is-error" : ""}`;
  box.innerHTML = `
    <header><div><strong>${t("capture.execution_results")}</strong><p>${failed ? t("capture.partial_write_warning") : t("capture.execution_complete")}</p></div></header>
    <div class="preview-summary-grid execution-summary-grid"><article><span>${t("capture.successful_count")}</span><strong>${executed}</strong></article><article><span>${t("capture.created_count")}</span><strong>${created}</strong></article><article><span>${t("capture.updated_count")}</span><strong>${updated}</strong></article><article><span>${t("capture.reused_count")}</span><strong>${reused}</strong></article></div>
    ${results.length ? `<div class="table-wrap"><table><thead><tr><th>#</th><th>${t("capture.method")}</th><th>${t("capture.action")}</th><th>${t("capture.endpoint")}</th><th>${t("capture.status")}</th></tr></thead><tbody>${executionResultRows(results)}</tbody></table></div>` : ""}`;
  target.appendChild(box);
}

async function executeCapturePreview(button) {
  const target = button.closest(".capture-preview");
  const previewId = button.dataset.executePreview;
  const count = Number(button.dataset.operationCount || 0);
  if (!window.confirm(t("capture.final_confirmation", { count }))) return;
  button.disabled = true;
  button.textContent = t("capture.executing");
  try {
    const result = await requestCaptureExecution(previewId);
    target.querySelector(".write-gate")?.remove();
    renderExecutionResult(target, result, false);
    await loadRuntime();
    await loadSpoolman(false);
    if (!verifyCaptureWrite(result)) {
      throw new Error(localText(
        "Spoolman hat den Schreibvorgang beantwortet, aber Hersteller, Filament oder Spule konnten beim anschließenden Rücklesen nicht vollständig bestätigt werden.",
        "Spoolman answered the write request, but the vendor, filament or spool could not be fully confirmed during the following read-back.",
      ));
    }
    showToast(t("capture.execution_complete"));
  } catch (error) {
    const detail = error.detail || {};
    renderExecutionResult(target, detail, true);
    if ((detail.results || []).some((item) => ["created", "updated"].includes(item.status))) {
      await loadRuntime();
      await loadSpoolman(false);
    }
    showToast(error.message, true);
  }
}

function renderCapturePreview(target, preview) {
  const warnings = (preview.warnings || []).map((warning) => {
    const key = typeof warning === "string" ? warning : warning.key;
    const params = typeof warning === "string" ? {} : (warning.params || {});
    return `<li>${captureEscape(t(key, params))}</li>`;
  }).join("");
  const operations = (preview.operations || []).map((operation, index) => `<tr><td>${index + 1}</td><td><span class="method-badge">${captureEscape(operation.method)}</span></td><td>${captureEscape(operationLabel(operation))}</td><td><code>${captureEscape(operation.path)}</code></td><td><span class="not-executed">${t("capture.not_executed")}</span></td></tr>`).join("");
  target.hidden = false;
  target.innerHTML = `
    <section class="preview-summary-grid">
      <article><span>${t("capture.physical_units")}</span><strong>${preview.totals.physical_units}</strong></article>
      <article><span>${t("capture.complete_spools")}</span><strong>${preview.totals.normal_spools}</strong></article>
      <article><span>${t("capture.refills")}</span><strong>${preview.totals.refills}</strong></article>
      <article><span>${t("capture.planned_steps")}</span><strong>${preview.totals.planned_operations}</strong></article>
      <article class="safe"><span>${t("capture.executed")}</span><strong>${preview.executed_operations}</strong></article>
    </section>
    <div class="preview-unit-list">${preview.units.map(previewUnitCard).join("")}</div>
    ${warnings ? `<section class="preview-warning"><strong>${t("capture.notes")}</strong><ul>${warnings}</ul></section>` : ""}
    <section class="preview-operations"><header><div><h3>${t("capture.operations")}</h3><p>${t("capture.safety_table")}</p></div><span class="preview-safety-badge">write_enabled: ${preview.write_enabled ? "true" : "false"}</span></header><div class="table-wrap"><table><thead><tr><th>#</th><th>${t("capture.method")}</th><th>${t("capture.action")}</th><th>${t("capture.endpoint")}</th><th>${t("capture.status")}</th></tr></thead><tbody>${operations}</tbody></table></div><details><summary>${t("capture.show_payloads")}</summary><pre>${captureEscape(JSON.stringify(preview.operations, null, 2))}</pre></details></section>
    ${writeGateMarkup(preview)}`;
}

async function buildNewCapturePreview() {
  if (!validatePanel(2)) return;
  const button = document.getElementById("build-new-preview");
  button.disabled = true;
  button.textContent = t("common.checking");
  try {
    const payload = newCapturePayload();
    captureState.lastPreview = { payload, targetId: "new-capture-preview" };
    const preview = await requestCapturePreview(payload);
    renderCapturePreview(document.getElementById("new-capture-preview"), preview);
    setCaptureStep(3);
    showToast(t("capture.preview_created"));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = t("capture.build_preview");
  }
}

function sharedExistingUnitValues(form, data, kind) {
  const needsCarrier = ["original_spool", "refill_mounted", "respooled"].includes(kind);
  const selectedCarrier = String(data.get("carrier_type") || "");
  const customCarrier = selectedCarrier === CUSTOM_CARRIER_VALUE;
  const selectedPreset = carrierPreset(selectedCarrier);
  return {
    kind,
    carrier_type: needsCarrier ? (customCarrier ? String(data.get("custom_carrier_name") || "").trim() : selectedCarrier) : null,
    carrier_empty_weight: customCarrier
      ? Number(data.get("carrier_empty_weight") || 0)
      : (selectedPreset?.custom ? Number(selectedPreset.empty_weight || selectedPreset.body_weight || 0) : null),
    spool_weight_source: String(data.get("spool_weight_source") || defaultWeightSource(selectedPreset)),
    core_weight: Number(data.get("core_weight") || 0),
    core_system: String(data.get("core_system") || "").trim() || null,
    location: selectedLocation(form.querySelector('[name="location"]')),
    lot_nr: String(data.get("lot_nr") || "").trim() || null,
    comment: null,
  };
}

function existingPayload(form, mode) {
  const data = new FormData(form);
  const kind = mode === "add_refill" ? String(data.get("kind") || "refill_unopened") : "original_spool";
  const shared = sharedExistingUnitValues(form, data, kind);

  if (mode === "add_refill" && document.getElementById("add-refill-color")?.value === NEW_COLOR_VALUE) {
    const line = selectedRefillProductLine();
    if (!line || !(line.filaments || []).length) throw new Error(localText("Bitte zuerst eine vorhandene Produktlinie auswählen.", "Select an existing product line first."));
    const rows = [...document.querySelectorAll("#add-refill-new-color-list .add-color-row")];
    if (!rows.length) throw new Error(localText("Bitte mindestens eine neue Farbe angeben.", "Add at least one new color."));
    return {
      mode: "add_color",
      product_line: null,
      source_filament_id: Number(line.filaments[0].id),
      units: rows.map((row) => {
        const colorMode = row.querySelector('[data-add-refill-color-field="color_mode"]')?.value || "single";
        const priceRaw = row.querySelector('[data-add-refill-color-field="price"]')?.value || "";
        return {
          filament_id: null,
          color_name: row.querySelector('[data-add-refill-color-field="color_name"]')?.value.trim() || "",
          color_mode: colorMode,
          color_hex: String(row.querySelector('[data-add-refill-color-field="color_hex"]')?.value || "#808080").replace("#", ""),
          secondary_color_hex: colorMode === "multi" ? String(row.querySelector('[data-add-refill-color-field="secondary_color_hex"]')?.value || "#FFFFFF").replace("#", "") : "",
          multi_color_direction: colorMode === "multi" ? row.querySelector('[data-add-refill-color-field="multi_color_direction"]')?.value || "coaxial" : null,
          quantity: Number(row.querySelector('[data-add-refill-color-field="quantity"]')?.value || 1),
          ...shared,
          price: priceRaw === "" ? null : Number(priceRaw),
          current_weight_mode: "full",
          current_weight: null,
        };
      }),
    };
  }

  if (mode === "add_spool" && document.getElementById("add-spool-color")?.value === NEW_COLOR_VALUE) {
    const line = selectedProductLine();
    if (!line || !(line.filaments || []).length) throw new Error(localText("Bitte zuerst eine vorhandene Produktlinie auswählen.", "Select an existing product line first."));
    const rows = [...document.querySelectorAll("#add-spool-new-color-list .add-color-row")];
    if (!rows.length) throw new Error(localText("Bitte mindestens eine neue Farbe angeben.", "Add at least one new color."));
    return {
      mode: "add_color",
      product_line: null,
      source_filament_id: Number(line.filaments[0].id),
      units: rows.map((row) => {
        const colorMode = row.querySelector('[data-add-color-field="color_mode"]')?.value || "single";
        const priceRaw = row.querySelector('[data-add-color-field="price"]')?.value || "";
        return {
          filament_id: null,
          color_name: row.querySelector('[data-add-color-field="color_name"]')?.value.trim() || "",
          color_mode: colorMode,
          color_hex: String(row.querySelector('[data-add-color-field="color_hex"]')?.value || "#808080").replace("#", ""),
          secondary_color_hex: colorMode === "multi" ? String(row.querySelector('[data-add-color-field="secondary_color_hex"]')?.value || "#FFFFFF").replace("#", "") : "",
          multi_color_direction: colorMode === "multi" ? row.querySelector('[data-add-color-field="multi_color_direction"]')?.value || "coaxial" : null,
          quantity: Number(row.querySelector('[data-add-color-field="quantity"]')?.value || 1),
          ...shared,
          price: priceRaw === "" ? null : Number(priceRaw),
          current_weight_mode: "full",
          current_weight: null,
        };
      }),
    };
  }

  const price = data.get("price");
  const partial = data.get("partial_spool") === "on";
  return {
    mode,
    product_line: null,
    source_filament_id: null,
    units: [{
      filament_id: Number(data.get("filament_id")),
      color_name: "",
      color_mode: "single",
      color_hex: "808080",
      secondary_color_hex: "",
      multi_color_direction: null,
      quantity: Number(data.get("quantity")),
      ...shared,
      price: price === "" ? null : Number(price),
      current_weight_mode: partial ? String(data.get("current_weight_mode") || "filament") : "full",
      current_weight: partial ? Number(data.get("current_weight") || 0) : null,
    }],
  };
}

function updateExistingRefillFields() {
  const kind = document.getElementById("add-refill-kind")?.value || "refill_unopened";
  const wrap = document.querySelector("[data-refill-carrier-wrap]");
  const carrier = document.getElementById("add-refill-carrier");
  const core = document.getElementById("add-refill-core");
  const source = document.getElementById("add-refill-weight-source");
  const needsCarrier = ["refill_mounted", "respooled"].includes(kind);
  if (wrap) wrap.hidden = !needsCarrier;
  if (carrier) carrier.required = needsCarrier;
  const customCarrier = needsCarrier && carrier?.value === CUSTOM_CARRIER_VALUE;
  document.querySelectorAll("[data-add-refill-custom-carrier]").forEach((block) => { block.hidden = !customCarrier; });
  document.querySelectorAll("[data-add-refill-custom-carrier] input").forEach((input) => { input.required = customCarrier; });
  if (needsCarrier) {
    const preset = carrierPreset(carrier?.value || "");
    if (preset && core) core.value = Number(preset.default_core_weight || 0);
    setWeightSource(source, preset);
  } else if (core && !Number(core.value || 0)) {
    core.value = Number(state.catalog?.default_refill_core_weight || 26);
    setWeightSource(source, null);
  }
}

async function submitExistingPreview(form, mode, targetId) {
  if (!form.reportValidity()) return;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = t("common.checking");
  try {
    const payload = existingPayload(form, mode);
    captureState.lastPreview = { payload, targetId };
    const preview = await requestCapturePreview(payload);
    renderCapturePreview(document.getElementById(targetId), preview);
    showToast(t("capture.preview_created"));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = t("capture.build_write_preview");
  }
}

function openInlineCapture(id, prefill = {}) {
  const panel = document.getElementById(id);
  panel.hidden = false;
  if (id === "add-spool-panel" && prefill.filament_id) {
    const search = document.getElementById("add-spool-product-line-search");
    if (search) search.value = "";
    filterProductLineSelect();
    selectAddSpoolFilament(prefill.filament_id, { newColor: Boolean(prefill.new_color) });
    return;
  }
  if (id === "add-refill-panel" && prefill.filament_id) {
    const search = document.getElementById("add-refill-product-line-search");
    if (search) search.value = "";
    filterRefillProductLineSelect();
    selectAddRefillFilament(prefill.filament_id, { newColor: Boolean(prefill.new_color) });
    if (prefill.kind) {
      const kind = document.getElementById("add-refill-kind");
      if (kind && [...kind.options].some((option) => option.value === prefill.kind)) kind.value = prefill.kind;
      updateExistingRefillFields();
    }
    return;
  }
  if (prefill.filament_id) {
    const select = panel.querySelector('[name="filament_id"]');
    const search = select ? document.querySelector(`[data-filament-search="${select.id}"]`) : null;
    if (search) search.value = "";
    if (select) {
      filterFilamentSelect(select.id);
      select.value = String(prefill.filament_id);
    }
  }
}

function spoolById(id) {
  return state.spools.find((spool) => String(spool.id) === String(id));
}

function maintenanceFieldNames(spool) {
  const keys = Array.isArray(spool?.data_quality?.missing_fields) ? spool.data_quality.missing_fields : [];
  const labels = {
    is_refill: t("spool.metadata.field_is_refill"),
    carrier_type: t("spool.metadata.field_carrier_type"),
    spool_weight: t("spool.metadata.field_spool_weight"),
  };
  return keys.map((key) => labels[key]).filter(Boolean);
}

function maintenanceLocationOptions(spool) {
  const locations = [...new Set([...(state.catalog?.locations || []), spool.location].filter(Boolean))]
    .sort((a, b) => String(a).localeCompare(String(b), document.documentElement.lang || "de"));
  return locations.map((name) => `<option value="${captureEscape(name)}"${name === spool.location ? " selected" : ""}>${captureEscape(name)}</option>`).join("");
}

function maintenanceCarrierOptions(spool) {
  const presets = state.catalog?.carrier_presets || [];
  const names = presets.map((item) => String(item.name || "")).filter(Boolean);
  const current = spool.carrier_type && spool.carrier_type !== "Nicht hinterlegt" ? spool.carrier_type : "";
  if (current && !names.includes(current)) names.unshift(current);
  return `<option value="">${captureEscape(t("common.please_select"))}</option>${names.map((name) => `<option value="${captureEscape(name)}"${name === current ? " selected" : ""}>${captureEscape(name)}</option>`).join("")}`;
}

function maintenancePanelMarkup(spool) {
  const missing = maintenanceFieldNames(spool);
  const formMap = {
    "Originalspule": "original_spool",
    "Refill auf Träger": "refill_mounted",
    "Ungeöffnetes Refill": "refill_unopened",
    "Umgespulte Rolle": "respooled",
  };
  const knownKind = formMap[spool.spool_form] || (spool.is_refill ? "refill_unopened" : "original_spool");
  const weight = Number(spool.spool_weight || 0);
  const sourceValue = spool.spool_weight_source === "Geschätzt" ? "estimated" : "measured";
  const open = false;
  return `<section class="spool-maintenance-panel${missing.length ? " needs-attention" : ""}" data-maintenance-panel data-spool-id="${captureEscape(spool.id)}" data-current-remaining="${captureEscape(Number(spool.remaining_weight || 0))}" data-initial-weight="${captureEscape(Number(spool.initial_weight || 0))}">
    <button class="secondary-button" type="button" data-maintenance-toggle aria-expanded="${open ? "true" : "false"}">${captureEscape(localText("Spule & Bestand bearbeiten", "Edit spool & stock"))}</button>
    <div data-maintenance-body${open ? "" : " hidden"}>
      <header><strong>${captureEscape(t("spool.metadata.panel_title"))}</strong><p>${captureEscape(t("spool.metadata.panel_description"))}</p></header>
      ${missing.length ? `<ul class="spool-maintenance-missing">${missing.map((field) => `<li>${captureEscape(field)}</li>`).join("")}</ul>` : ""}
      <section class="spool-stock-adjustment">
        <header><strong>${captureEscape(localText("Restbestand korrigieren", "Correct remaining stock"))}</strong><p>${captureEscape(localText("Für manuelle Verbrauchsbuchungen oder eine Kontrolle mit der Waage. Die Nennfüllmenge bleibt unverändert.", "For manual usage booking or a scale check. The nominal fill remains unchanged."))}</p></header>
        <div class="spool-stock-adjustment-grid">
          <label><span>${captureEscape(localText("Methode", "Method"))}</span><select data-maintenance-remaining-mode><option value="keep">${captureEscape(localText("Keine Änderung", "No change"))}</option><option value="set">${captureEscape(localText("Restbestand direkt setzen", "Set remaining stock"))}</option><option value="gross">${captureEscape(localText("Gesamtgewicht von der Waage", "Gross weight from scale"))}</option><option value="subtract">${captureEscape(localText("Verbrauch abziehen", "Subtract usage"))}</option></select></label>
          <label data-maintenance-remaining-value-wrap hidden><span data-maintenance-remaining-value-label>${captureEscape(localText("Gewicht", "Weight"))}</span><div class="weight-input-with-unit"><input data-maintenance-remaining-value type="number" min="0" max="20000" step="0.1"><span>g</span></div></label>
        </div>
        <output class="spool-stock-result" data-maintenance-remaining-result>${captureEscape(localText(`Aktuell: ${formatWeight(spool.remaining_weight)}`, `Current: ${formatWeight(spool.remaining_weight)}`))}</output>
      </section>
      <div class="spool-maintenance-form">
        <label><span>${captureEscape(t("spool.location"))}</span><select data-maintenance-location required>${maintenanceLocationOptions(spool)}</select></label>
        <label><span>${captureEscape(localText("Spulenform", "Spool form"))}</span><select data-maintenance-kind required><option value="original_spool"${knownKind === "original_spool" ? " selected" : ""}>${captureEscape(localText("Originalspule", "Original spool"))}</option><option value="refill_mounted"${knownKind === "refill_mounted" ? " selected" : ""}>${captureEscape(localText("Refill auf Träger", "Refill on carrier"))}</option><option value="refill_unopened"${knownKind === "refill_unopened" ? " selected" : ""}>${captureEscape(localText("Ungeöffnetes Refill", "Unopened refill"))}</option><option value="respooled"${knownKind === "respooled" ? " selected" : ""}>${captureEscape(localText("Umgespulte Rolle", "Respooled roll"))}</option></select></label>
        <label data-maintenance-carrier-wrap><span>${captureEscape(t("spool.metadata.field_carrier_type"))}</span><select data-maintenance-carrier>${maintenanceCarrierOptions(spool)}</select></label>
        <label data-maintenance-weight-wrap><span>${captureEscape(t("spool.metadata.field_spool_weight"))}</span><input data-maintenance-weight type="number" min="0" max="5000" step="1" value="${weight > 0 ? captureEscape(weight) : ""}"></label>
        <label data-maintenance-weight-source-wrap><span>${captureEscape(localText("Leergewicht-Quelle", "Tare weight source"))}</span><select data-maintenance-weight-source><option value="measured"${sourceValue === "measured" ? " selected" : ""}>${captureEscape(t("common.measured"))}</option><option value="estimated"${sourceValue === "estimated" ? " selected" : ""}>${captureEscape(t("common.estimated"))}</option></select></label>
        <label><span>${captureEscape(localText("Kern-/Refill-System", "Core/refill system"))}</span><input data-maintenance-core-system maxlength="128" value="${captureEscape(spool.core_system || "")}"></label>
        <label><span>${captureEscape(localText("Chargennummer", "Lot number"))}</span><input data-maintenance-lot maxlength="64" value="${captureEscape(spool.lot_nr || "")}"></label>
        <label><span>${captureEscape(localText("Kommentar", "Comment"))}</span><input data-maintenance-comment maxlength="1024" value="${captureEscape(spool.comment || "")}"></label>
      </div>
      <div class="dialog-actions"><button class="primary-button" type="button" data-maintenance-preview>${captureEscape(t("spool.metadata.preview_button"))}</button></div>
      <div class="spool-maintenance-preview" data-maintenance-preview-target hidden></div>
    </div>
  </section>`;
}

function maintenanceRemainingCalculation(panel) {
  const mode = panel?.querySelector("[data-maintenance-remaining-mode]")?.value || "keep";
  const valueInput = panel?.querySelector("[data-maintenance-remaining-value]");
  const current = Number(panel?.dataset.currentRemaining || 0);
  const initial = Number(panel?.dataset.initialWeight || 0);
  const tare = Number(panel?.querySelector("[data-maintenance-weight]")?.value || 0);
  const value = Number(valueInput?.value || 0);
  if (mode === "keep") return { mode, target: null, valid: true, text: localText(`Aktuell: ${formatWeight(current)}`, `Current: ${formatWeight(current)}`) };
  if (!valueInput?.value.length) return { mode, target: null, valid: false, text: localText("Bitte ein Gewicht eingeben.", "Enter a weight.") };
  let target = value;
  let text = "";
  if (mode === "gross") {
    if (tare <= 0) return { mode, target: null, valid: false, text: localText("Für die Waagenberechnung fehlt das Leergewicht.", "The tare weight is required for the scale calculation.") };
    if (value < tare) return { mode, target: null, valid: false, text: localText("Das Gesamtgewicht darf nicht kleiner als das Leergewicht sein.", "Gross weight cannot be lower than tare weight.") };
    target = value - tare;
    text = localText(`${formatWeight(value)} Gesamt − ${formatWeight(tare)} Leergewicht = ${formatWeight(target)} Filament`, `${formatWeight(value)} gross − ${formatWeight(tare)} tare = ${formatWeight(target)} filament`);
  } else if (mode === "subtract") {
    target = Math.max(0, current - value);
    text = localText(`${formatWeight(current)} − ${formatWeight(value)} = ${formatWeight(target)} Restbestand`, `${formatWeight(current)} − ${formatWeight(value)} = ${formatWeight(target)} remaining`);
  } else {
    text = localText(`Neuer Restbestand: ${formatWeight(target)}`, `New remaining stock: ${formatWeight(target)}`);
  }
  if (initial > 0 && target > initial) return { mode, target, valid: false, text: localText(`Der Restbestand darf die Nennfüllmenge von ${formatWeight(initial)} nicht überschreiten.`, `Remaining stock cannot exceed the nominal fill of ${formatWeight(initial)}.`) };
  return { mode, target, valid: true, text };
}

function updateMaintenanceRemainingFields(panel) {
  if (!panel) return;
  const mode = panel.querySelector("[data-maintenance-remaining-mode]")?.value || "keep";
  const wrap = panel.querySelector("[data-maintenance-remaining-value-wrap]");
  const input = panel.querySelector("[data-maintenance-remaining-value]");
  const label = panel.querySelector("[data-maintenance-remaining-value-label]");
  const result = panel.querySelector("[data-maintenance-remaining-result]");
  const labels = {
    set: localText("Neuer Restbestand", "New remaining stock"),
    gross: localText("Gemessenes Gesamtgewicht", "Measured gross weight"),
    subtract: localText("Verbrauchte Menge", "Used amount"),
  };
  const active = mode !== "keep";
  if (wrap) wrap.hidden = !active;
  if (input) input.required = active;
  if (label) label.textContent = labels[mode] || localText("Gewicht", "Weight");
  const calculation = maintenanceRemainingCalculation(panel);
  if (result) {
    result.textContent = calculation.text;
    result.classList.toggle("is-error", !calculation.valid);
  }
  clearMaintenancePreview(panel);
}

function clearMaintenancePreview(panel) {
  const target = panel?.querySelector("[data-maintenance-preview-target]");
  if (!target) return;
  target.hidden = true;
  target.replaceChildren();
}

function updateMaintenanceCarrierWeight(panel) {
  if (!panel) return;
  const kind = panel.querySelector("[data-maintenance-kind]")?.value || "";
  if (!["original_spool", "refill_mounted", "respooled"].includes(kind)) return;
  const carrier = panel.querySelector("[data-maintenance-carrier]");
  const weight = panel.querySelector("[data-maintenance-weight]");
  const source = panel.querySelector("[data-maintenance-weight-source]");
  const preset = carrierPreset(carrier?.value || "");
  if (!weight || !preset) return;
  const total = Number(preset.body_weight || 0) + Number(preset.default_core_weight || 0);
  weight.value = String(total);
  setWeightSource(source, preset, true);
  updateMaintenanceRemainingFields(panel);
  clearMaintenancePreview(panel);
}

function toggleMaintenanceFields(panel) {
  if (!panel) return;
  const kind = panel.querySelector("[data-maintenance-kind]")?.value || "";
  const needsCarrier = ["original_spool", "refill_mounted", "respooled"].includes(kind);
  panel.querySelector("[data-maintenance-carrier-wrap]").hidden = !needsCarrier;
  panel.querySelector("[data-maintenance-weight-wrap]").hidden = false;
  const carrier = panel.querySelector("[data-maintenance-carrier]");
  const weight = panel.querySelector("[data-maintenance-weight]");
  const source = panel.querySelector("[data-maintenance-weight-source]");
  carrier.required = needsCarrier;
  weight.required = true;
  if (source) source.required = true;
  if (!needsCarrier && !Number(weight.value || 0)) {
    weight.value = String(Number(state.catalog?.default_refill_core_weight || 26));
  }
  updateMaintenanceRemainingFields(panel);
  clearMaintenancePreview(panel);
}

async function requestSpoolMaintenancePreview(payload) {
  const response = await fetch(apiUrl("spoolman/spool-maintenance/preview"), {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return readJson(response);
}

async function requestSpoolMaintenanceExecution(previewId) {
  const response = await fetch(apiUrl("spoolman/spool-maintenance/execute"), {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      preview_id: previewId,
      confirmation: "WRITE_SPOOL_METADATA_TO_SPOOLMAN",
    }),
  });
  return readJson(response);
}

function maintenanceWriteGateMarkup(preview) {
  if (preview.no_changes) {
    return `<section class="write-gate is-disabled"><div><strong>${captureEscape(localText("Keine Änderung", "No change"))}</strong><p>${captureEscape(localText("Die gewählten Werte entsprechen bereits Spoolman.", "The selected values already match Spoolman."))}</p></div><span class="preview-safety-badge">0 operations</span></section>`;
  }
  if (!preview.write_enabled) {
    return `<section class="write-gate is-disabled"><div><strong>${captureEscape(t("spool.metadata.write_title"))}</strong><p>${captureEscape(t("capture.write_disabled_config"))}</p></div><span class="preview-safety-badge">write_enabled: false</span></section>`;
  }
  if (!preview.can_execute || !operationsMatch(preview, isControlledMaintenanceOperation)) return firstWriteBlockedMarkup("maintenance");
  return `<section class="write-gate is-enabled"><div><strong>${captureEscape(t("spool.metadata.write_title"))}</strong><p>${captureEscape(t("spool.metadata.write_description"))}</p></div><label class="write-confirm"><input type="checkbox" data-maintenance-confirm><span>${captureEscape(t("spool.metadata.confirm"))}</span></label><button class="primary-button" type="button" data-maintenance-execute="${captureEscape(preview.preview_id)}" data-maintenance-expected-remaining="${preview.spool?.remaining_weight == null ? "" : captureEscape(preview.spool.remaining_weight)}" disabled>${captureEscape(t("spool.metadata.execute_button"))}</button></section>`;
}

function renderMaintenancePreview(target, preview) {
  const operations = (preview.operations || []).map((operation, index) => `<tr><td>${index + 1}</td><td><span class="method-badge">${captureEscape(operation.method)}</span></td><td>${captureEscape(operationLabel(operation))}</td><td><code>${captureEscape(operation.path)}</code></td><td><span class="not-executed">${captureEscape(t("capture.not_executed"))}</span></td></tr>`).join("");
  target.hidden = false;
  const preserved = preview.spool?.preserved_extra_keys || [];
  const preservation = preserved.length
    ? `<p class="muted small-copy">${captureEscape(localText("Unverändert erhaltene Extra-Felder", "Preserved extra fields"))}: <code>${captureEscape(preserved.join(", "))}</code></p>`
    : "";
  target.innerHTML = `<section class="preview-operations"><header><div><h3>${captureEscape(t("spool.metadata.preview_title"))}</h3><p>${captureEscape(t("spool.metadata.preview_description"))}</p></div><span class="preview-safety-badge">write_enabled: ${preview.write_enabled ? "true" : "false"}</span></header>${preservation}<div class="table-wrap"><table><thead><tr><th>#</th><th>${captureEscape(t("capture.method"))}</th><th>${captureEscape(t("capture.action"))}</th><th>${captureEscape(t("capture.endpoint"))}</th><th>${captureEscape(t("capture.status"))}</th></tr></thead><tbody>${operations}</tbody></table></div><details><summary>${captureEscape(t("capture.show_payloads"))}</summary><pre>${captureEscape(JSON.stringify(preview.operations, null, 2))}</pre></details></section>${maintenanceWriteGateMarkup(preview)}`;
}

async function buildMaintenancePreview(panel) {
  const kind = panel.querySelector("[data-maintenance-kind]")?.value || "";
  if (!kind) {
    panel.querySelector("[data-maintenance-kind]").reportValidity();
    return;
  }
  const location = panel.querySelector("[data-maintenance-location]");
  const carrier = panel.querySelector("[data-maintenance-carrier]");
  const weight = panel.querySelector("[data-maintenance-weight]");
  if (!location?.reportValidity()) return;
  const needsCarrier = ["original_spool", "refill_mounted", "respooled"].includes(kind);
  if (needsCarrier && !carrier.reportValidity()) return;
  if (!weight.reportValidity()) return;
  const remainingMode = panel.querySelector("[data-maintenance-remaining-mode]")?.value || "keep";
  const remainingInput = panel.querySelector("[data-maintenance-remaining-value]");
  const remainingCalculation = maintenanceRemainingCalculation(panel);
  if (remainingMode !== "keep" && !remainingInput?.reportValidity()) return;
  if (!remainingCalculation.valid) {
    showToast(remainingCalculation.text, true);
    return;
  }
  const button = panel.querySelector("[data-maintenance-preview]");
  button.disabled = true;
  try {
    const preview = await requestSpoolMaintenancePreview({
      spool_id: Number(panel.dataset.spoolId),
      location: location.value,
      is_refill: kind !== "original_spool",
      spool_form: {
        original_spool: "Originalspule",
        refill_mounted: "Refill auf Träger",
        refill_unopened: "Ungeöffnetes Refill",
        respooled: "Umgespulte Rolle",
      }[kind],
      carrier_type: needsCarrier ? carrier.value : null,
      spool_weight: Number(weight.value),
      spool_weight_source: panel.querySelector("[data-maintenance-weight-source]")?.value || "measured",
      remaining_weight_mode: remainingMode,
      remaining_weight_value: remainingMode === "keep" ? null : Number(remainingInput.value),
      core_system: panel.querySelector("[data-maintenance-core-system]")?.value.trim() || null,
      lot_nr: panel.querySelector("[data-maintenance-lot]")?.value.trim() || null,
      comment: panel.querySelector("[data-maintenance-comment]")?.value.trim() || null,
    });
    renderMaintenancePreview(panel.querySelector("[data-maintenance-preview-target]"), preview);
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function executeMaintenancePreview(button) {
  if (!window.confirm(t("spool.metadata.final_confirmation"))) return;
  const panel = button.closest("[data-maintenance-panel]");
  const spoolId = Number(panel?.dataset.spoolId);
  const expectedLocation = panel?.querySelector("[data-maintenance-location]")?.value || "";
  const expectedKind = panel?.querySelector("[data-maintenance-kind]")?.value || "original_spool";
  const expectedRefill = expectedKind !== "original_spool";
  const expectedForm = { original_spool: "Originalspule", refill_mounted: "Refill auf Träger", refill_unopened: "Ungeöffnetes Refill", respooled: "Umgespulte Rolle" }[expectedKind];
  const expectedCarrier = panel?.querySelector("[data-maintenance-carrier]")?.value || "";
  const expectedWeight = Number(panel?.querySelector("[data-maintenance-weight]")?.value || 0);
  const expectedWeightSource = panel?.querySelector("[data-maintenance-weight-source]")?.value === "estimated" ? "Geschätzt" : "Gemessen";
  const expectedCoreSystem = panel?.querySelector("[data-maintenance-core-system]")?.value.trim() || "";
  const expectedRemainingRaw = button.dataset.maintenanceExpectedRemaining || "";
  const expectedRemaining = expectedRemainingRaw === "" ? null : Number(expectedRemainingRaw);
  button.disabled = true;
  try {
    await requestSpoolMaintenanceExecution(button.dataset.maintenanceExecute);
    await loadRuntime();
    await loadSpoolman(false);
    const reloaded = (state.spools || []).find((spool) => Number(spool.id) === spoolId);
    const verified = Boolean(reloaded)
      && reloaded.location === expectedLocation
      && Boolean(reloaded.is_refill) === expectedRefill
      && reloaded.spool_form === expectedForm
      && (expectedKind === "refill_unopened" || reloaded.carrier_type === expectedCarrier)
      && Number(reloaded.spool_weight || 0) === expectedWeight
      && String(reloaded.spool_weight_source || "") === expectedWeightSource
      && String(reloaded.core_system || "") === expectedCoreSystem
      && (expectedRemaining == null || Math.abs(Number(reloaded.remaining_weight || 0) - expectedRemaining) < 0.01);
    if (!verified) {
      throw new Error(localText(
        "Spoolman hat die Änderung beantwortet, die gewählten Spulendaten konnten beim anschließenden Rücklesen aber nicht bestätigt werden.",
        "Spoolman answered the update, but the selected spool data could not be confirmed during the following read-back.",
      ));
    }
    showToast(t("spool.metadata.execution_complete"));
    document.getElementById("spool-detail-dialog").close();
  } catch (error) {
    showToast(error.message, true);
    button.disabled = false;
  }
}

async function copySpoolLink(value, input = null) {
  try {
    if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
    await navigator.clipboard.writeText(value);
  } catch (_error) {
    if (!input) throw _error;
    input.focus();
    input.select();
    if (!document.execCommand("copy")) throw _error;
  }
  showToast(localText("Link kopiert", "Link copied"));
}

function labelEditorBoolean(form, name) {
  return Boolean(form?.querySelector(`[name="${name}"]`)?.checked);
}

function labelEditorPayload(form) {
  return {
    width_mm: Number(form.querySelector('[name="width_mm"]').value || 50),
    height_mm: Number(form.querySelector('[name="height_mm"]').value || 30),
    qr_position: form.querySelector('[name="qr_position"]').value === "left" ? "left" : "right",
    qr_percent: Number(form.querySelector('[name="qr_percent"]').value || 42),
    font_scale: Number(form.querySelector('[name="font_scale"]').value || 100),
    title_scale: Number(form.querySelector('[name="title_scale"]').value || 100),
    show_name: labelEditorBoolean(form, "show_name"),
    show_spool_id: labelEditorBoolean(form, "show_spool_id"),
    show_vendor: labelEditorBoolean(form, "show_vendor"),
    show_material: labelEditorBoolean(form, "show_material"),
    show_weight: labelEditorBoolean(form, "show_weight"),
    show_location: labelEditorBoolean(form, "show_location"),
    show_color: labelEditorBoolean(form, "show_color"),
  };
}

function labelEditorUrl(spoolId, form) {
  const payload = labelEditorPayload(form);
  const query = new URLSearchParams();
  Object.entries(payload).forEach(([key, value]) => query.set(key, String(value)));
  return `${apiUrl(`helper/spools/${spoolId}/label.svg`)}?${query.toString()}`;
}

function updateLabelEditorPreview() {
  const dialog = document.getElementById("label-editor-dialog");
  const form = dialog?.querySelector("[data-label-editor-form]");
  const spoolId = Number(dialog?.dataset.spoolId || 0);
  if (!form || !spoolId) return;
  const url = labelEditorUrl(spoolId, form);
  const image = dialog.querySelector("[data-label-preview]");
  const download = dialog.querySelector("[data-download-label]");
  const size = dialog.querySelector("[data-label-size-readout]");
  const fontReadout = dialog.querySelector("[data-font-scale-readout]");
  const titleReadout = dialog.querySelector("[data-title-scale-readout]");
  const qrReadout = dialog.querySelector("[data-qr-scale-readout]");
  if (image) image.src = `${url}&_=${Date.now()}`;
  if (download) {
    download.href = url;
    download.download = `spule-${spoolId}-${form.width_mm.value}x${form.height_mm.value}mm.svg`;
  }
  if (size) size.textContent = `${form.width_mm.value} × ${form.height_mm.value} mm`;
  if (fontReadout) fontReadout.textContent = `${form.font_scale.value} %`;
  if (titleReadout) titleReadout.textContent = `${form.title_scale.value} %`;
  if (qrReadout) qrReadout.textContent = `${form.qr_percent.value} %`;
}

function applyLabelPreset(form, value) {
  const match = String(value || "").match(/^(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)$/);
  if (!match) return;
  form.querySelector('[name="width_mm"]').value = match[1];
  form.querySelector('[name="height_mm"]').value = match[2];
  const key = `${match[1]}x${match[2]}`;
  const compactDefaults = {
    "50x30": { qr: 42, body: 100, title: 100 },
    "30x20": { qr: 56, body: 86, title: 82 },
    "25x15": { qr: 58, body: 74, title: 70 },
  }[key];
  if (compactDefaults) {
    form.querySelector('[name="qr_percent"]').value = compactDefaults.qr;
    form.querySelector('[name="font_scale"]').value = compactDefaults.body;
    form.querySelector('[name="title_scale"]').value = compactDefaults.title;
  }
  updateLabelEditorPreview();
}

async function openLabelEditor(spoolId) {
  const dialog = document.getElementById("label-editor-dialog");
  const content = document.getElementById("label-editor-content");
  if (!dialog || !content) return;
  dialog.dataset.spoolId = String(spoolId);
  content.innerHTML = `<div class="label-editor-loading">${captureEscape(localText("Etikett-Editor wird geladen …", "Loading label editor …"))}</div>`;
  dialog.showModal();
  try {
    const [settingsResponse, shareResponse] = await Promise.all([
      fetch(apiUrl("helper/label-settings"), { cache: "no-store" }),
      fetch(apiUrl(`helper/spools/${spoolId}/share`), { cache: "no-store" }),
    ]);
    const settings = await readJson(settingsResponse);
    const share = await readJson(shareResponse);
    const checked = (name) => settings[name] ? " checked" : "";
    content.innerHTML = `<div class="label-editor-layout">
      <div class="label-editor-controls"><span class="eyebrow">${captureEscape(localText(`Spule #${spoolId}`, `Spool #${spoolId}`))}</span><h2>${captureEscape(localText("Etikett & QR-Code gestalten", "Design label & QR code"))}</h2><p class="muted">${captureEscape(localText("Das Etikett enthält den stabilen Helper-Link. Änderungen an der öffentlichen Adresse wirken damit auf neu erzeugte Etiketten.", "The label contains the stable Helper link. Changes to the public address apply to newly generated labels."))}</p>
      <form data-label-editor-form>
        <label><span>${captureEscape(localText("Format", "Size preset"))}</span><select name="preset"><option value="50x30">50 × 30 mm</option><option value="30x20">30 × 20 mm</option><option value="25x15">25 × 15 mm</option><option value="custom">${captureEscape(localText("Benutzerdefiniert", "Custom"))}</option></select></label>
        <div class="label-size-grid"><label><span>${captureEscape(localText("Breite mm", "Width mm"))}</span><input name="width_mm" type="number" min="15" max="100" step="1" value="${captureEscape(settings.width_mm)}"></label><label><span>${captureEscape(localText("Höhe mm", "Height mm"))}</span><input name="height_mm" type="number" min="10" max="80" step="1" value="${captureEscape(settings.height_mm)}"></label></div>
        <div class="label-size-grid"><label><span>${captureEscape(localText("QR-Position", "QR position"))}</span><select name="qr_position"><option value="right"${settings.qr_position === "right" ? " selected" : ""}>${captureEscape(localText("Rechts", "Right"))}</option><option value="left"${settings.qr_position === "left" ? " selected" : ""}>${captureEscape(localText("Links", "Left"))}</option></select></label><label class="label-range-field"><span>${captureEscape(localText("Textgröße", "Text size"))} <b data-font-scale-readout></b></span><input name="font_scale" type="range" min="65" max="160" step="5" value="${captureEscape(settings.font_scale)}"></label></div>
        <div class="label-size-grid"><label class="label-range-field"><span>${captureEscape(localText("Titelgröße", "Title size"))} <b data-title-scale-readout></b></span><input name="title_scale" type="range" min="65" max="160" step="5" value="${captureEscape(settings.title_scale || 100)}"></label><label class="label-range-field"><span>${captureEscape(localText("QR-Anteil", "QR size"))} <b data-qr-scale-readout></b></span><input name="qr_percent" type="range" min="24" max="70" step="1" value="${captureEscape(settings.qr_percent)}"></label></div>
        <p class="muted label-layout-hint">${captureEscape(localText("Der Name wird automatisch auf maximal zwei Zeilen umgebrochen. Der QR-Bereich inklusive weißer Ruhezone bleibt vollständig reserviert.", "The name wraps automatically to a maximum of two lines. The full QR area, including its white quiet zone, stays reserved."))}</p>
        <fieldset class="label-field-options"><legend>${captureEscape(localText("Inhalt", "Content"))}</legend><label><input name="show_name" type="checkbox"${checked("show_name")}><span>${captureEscape(localText("Name", "Name"))}</span></label><label><input name="show_spool_id" type="checkbox"${checked("show_spool_id")}><span>ID</span></label><label><input name="show_vendor" type="checkbox"${checked("show_vendor")}><span>${captureEscape(localText("Hersteller", "Vendor"))}</span></label><label><input name="show_material" type="checkbox"${checked("show_material")}><span>${captureEscape(localText("Material", "Material"))}</span></label><label><input name="show_weight" type="checkbox"${checked("show_weight")}><span>${captureEscape(localText("Restgewicht", "Remaining weight"))}</span></label><label><input name="show_location" type="checkbox"${checked("show_location")}><span>${captureEscape(localText("Lagerort", "Location"))}</span></label><label><input name="show_color" type="checkbox"${checked("show_color")}><span>${captureEscape(localText("Farbfeld", "Color swatch"))}</span></label></fieldset>
      </form><label class="label-link-field"><span>${captureEscape(localText("Kurzziel des QR-Codes", "Short QR-code target"))}</span><input readonly value="${captureEscape(share.short_url || share.url)}" data-label-link></label></div>
      <div class="label-editor-preview"><div class="label-preview-head"><strong>${captureEscape(localText("Druckvorschau", "Print preview"))}</strong><span data-label-size-readout></span></div><div class="label-preview-stage"><img alt="${captureEscape(localText("Etikettvorschau", "Label preview"))}" data-label-preview></div><p class="muted small-copy">${captureEscape(localText("Die Druckansicht verwendet die gewählte Millimetergröße ohne Seitenrand. Je nach Druckertreiber muss die Skalierung auf 100 % stehen.", "The print view uses the selected millimetre size without page margins. Set the printer driver scale to 100%."))}</p><div class="dialog-actions label-editor-actions"><button class="secondary-button" type="button" data-save-label-settings>${captureEscape(localText("Als Standard speichern", "Save as default"))}</button><a class="secondary-button" data-download-label>${captureEscape(localText("SVG herunterladen", "Download SVG"))}</a><button class="secondary-button" type="button" data-open-label-qr>${captureEscape(localText("QR-Code öffnen", "Open QR code"))}</button><button class="primary-button" type="button" data-print-label>${captureEscape(localText("Etikett drucken", "Print label"))}</button></div></div>
    </div>`;
    const form = content.querySelector("[data-label-editor-form]");
    const preset = form.querySelector('[name="preset"]');
    const storedPreset = `${Number(settings.width_mm)}x${Number(settings.height_mm)}`;
    preset.value = [...preset.options].some((option) => option.value === storedPreset) ? storedPreset : "custom";
    updateLabelEditorPreview();
  } catch (error) {
    content.innerHTML = `<div class="spool-share-error"><strong>${captureEscape(localText("Etikett-Editor nicht verfügbar", "Label editor unavailable"))}</strong><p>${captureEscape(error.message)}</p></div>`;
  }
}

async function saveLabelEditorSettings(button) {
  const dialog = document.getElementById("label-editor-dialog");
  const form = dialog?.querySelector("[data-label-editor-form]");
  if (!form) return;
  button.disabled = true;
  try {
    const response = await fetch(apiUrl("helper/label-settings"), {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(labelEditorPayload(form)),
    });
    await readJson(response);
    showToast(localText("Etikett-Standard gespeichert", "Label default saved"));
  } catch (error) {
    showToast(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function printLabelFromEditor() {
  const dialog = document.getElementById("label-editor-dialog");
  const form = dialog?.querySelector("[data-label-editor-form]");
  const spoolId = Number(dialog?.dataset.spoolId || 0);
  if (!form || !spoolId) return;
  const payload = labelEditorPayload(form);
  const src = new URL(labelEditorUrl(spoolId, form), window.location.href).href;
  const popup = window.open("", "rptm-label-print", "width=720,height=560");
  if (!popup) { showToast(localText("Druckfenster wurde vom Browser blockiert.", "The print window was blocked by the browser."), true); return; }
  popup.document.open();
  popup.document.write(`<!doctype html><html><head><title>Spule #${spoolId}</title><style>@page{size:${payload.width_mm}mm ${payload.height_mm}mm;margin:0}html,body{margin:0;padding:0;width:${payload.width_mm}mm;height:${payload.height_mm}mm;overflow:hidden}img{display:block;width:${payload.width_mm}mm;height:${payload.height_mm}mm}</style></head><body><img src="${src}" onload="setTimeout(()=>window.print(),120)"></body></html>`);
  popup.document.close();
}

async function loadSpoolShare(spoolId) {
  const target = document.querySelector(`[data-spool-share="${spoolId}"]`);
  if (!target) return;
  try {
    const response = await fetch(apiUrl(`helper/spools/${spoolId}/share`), { cache: "no-store" });
    const share = await readJson(response);
    target.innerHTML = `<div class="spool-share-copy"><strong>${captureEscape(localText("Etikett & QR-Code", "Label & QR code"))}</strong><p>${captureEscape(localText("Der Helper erzeugt aus dem stabilen Link ein druckbares SVG-Etikett. Größe, Inhalt und QR-Position kannst du bearbeiten.", "The Helper turns the stable link into a printable SVG label. You can edit its size, content and QR position."))}</p><input readonly value="${captureEscape(share.url)}" data-spool-share-input><div class="dialog-actions"><button class="secondary-button" type="button" data-copy-spool-link="${captureEscape(share.url)}">${captureEscape(localText("Link kopieren", "Copy link"))}</button><a class="secondary-button" href="${captureEscape(apiUrl(share.qr_svg_url))}" target="_blank" rel="noreferrer">${captureEscape(localText("QR-Code öffnen", "Open QR code"))}</a><button class="primary-button" type="button" data-open-label-editor="${captureEscape(spoolId)}">${captureEscape(localText("Etikett gestalten", "Design label"))}</button></div></div>`;
  } catch (error) {
    target.innerHTML = `<div class="spool-share-error"><strong>${captureEscape(localText("Direktlink noch nicht verfügbar", "Direct link not available yet"))}</strong><p>${captureEscape(error.message)}</p><button class="secondary-button" type="button" data-open-qr-settings>${captureEscape(localText("Adresse in Einstellungen festlegen", "Set address in settings"))}</button></div>`;
  }
}

function lifecyclePanelMarkup(spool) {
  const archiveAction = spool.archived
    ? `<button class="secondary-button" type="button" data-lifecycle-preview="restore">${captureEscape(localText("Spule wieder aktivieren", "Restore spool"))}</button>`
    : `<label class="checkbox-setting"><input type="checkbox" data-archive-zero><span>${captureEscape(localText("Beim Archivieren Restbestand auf 0 g setzen", "Set remaining stock to 0 g when archiving"))}</span></label><button class="secondary-button" type="button" data-lifecycle-preview="archive">${captureEscape(localText("Spule archivieren", "Archive spool"))}</button>`;
  const sameFilamentCount = state.spools.filter((item) => Number(item.filament_id) === Number(spool.filament_id)).length;
  const orphanCleanup = sameFilamentCount === 1
    ? `<label class="checkbox-setting danger-option"><input type="checkbox" data-delete-orphan-filament><span>${captureEscape(localText("Wenn danach unbenutzt: Filament-/Farbdatensatz ebenfalls löschen", "If unused afterwards: also delete the filament/color record"))}</span></label>`
    : "";
  return `<section class="spool-lifecycle-panel" data-lifecycle-panel data-spool-id="${captureEscape(spool.id)}">
    <header><strong>${captureEscape(localText("Lebenszyklus", "Lifecycle"))}</strong><p>${captureEscape(localText("Archivieren ist der normale Weg für aufgebrauchte, verschenkte oder beschädigte Rollen. Löschen ist nur für Fehl- und Testeinträge gedacht.", "Archiving is the normal path for empty, given-away or damaged spools. Delete is intended only for mistakes and test entries."))}</p></header>
    <div class="lifecycle-actions">${archiveAction}${orphanCleanup}<button class="secondary-button danger-button" type="button" data-lifecycle-preview="delete">${captureEscape(localText("Spule endgültig löschen", "Delete spool permanently"))}</button></div>
    <div class="capture-preview compact-preview" data-lifecycle-preview-target hidden></div>
  </section>`;
}

async function requestLifecyclePreview(payload) {
  const response = await fetch(apiUrl("spoolman/spool-lifecycle/preview"), {
    method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  return readJson(response);
}

async function requestLifecycleExecution(previewId) {
  const response = await fetch(apiUrl("spoolman/spool-lifecycle/execute"), {
    method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ preview_id: previewId, confirmation: "WRITE_SPOOL_LIFECYCLE_TO_SPOOLMAN" }),
  });
  return readJson(response);
}

function renderLifecyclePreview(target, preview) {
  const destructive = preview.action === "delete";
  const rows = (preview.operations || []).map((operation) => `<tr><td><span class="method-badge">${captureEscape(operation.method)}</span></td><td><code>${captureEscape(operation.path)}</code></td><td><span class="not-executed">${captureEscape(t("capture.not_executed"))}</span></td></tr>`).join("");
  const removesFilament = (preview.operations || []).some((operation) => String(operation.path || "").includes("/filament/"));
  target.hidden = false;
  target.innerHTML = `<section class="preview-operations ${destructive ? "danger-preview" : ""}"><header><div><h3>${captureEscape(destructive ? localText("Endgültiges Löschen prüfen", "Review permanent deletion") : localText("Änderung prüfen", "Review change"))}</h3><p>#${captureEscape(preview.spool.id)} · ${captureEscape(preview.spool.vendor_name)} · ${captureEscape(preview.spool.filament_name)} · ${formatWeight(preview.spool.remaining_weight)}</p></div></header><div class="table-wrap"><table><thead><tr><th>${captureEscape(t("capture.method"))}</th><th>${captureEscape(t("capture.endpoint"))}</th><th>${captureEscape(t("capture.status"))}</th></tr></thead><tbody>${rows}</tbody></table></div>${removesFilament ? `<p class="danger-copy">${captureEscape(localText("Auch der danach unbenutzte Filament-/Farbdatensatz wird gelöscht.", "The filament/color record that becomes unused will also be deleted."))}</p>` : ""}${destructive ? `<p class="danger-copy">${captureEscape(localText("Diese Aktion kann nicht rückgängig gemacht werden.", "This action cannot be undone."))}</p>` : ""}</section>${preview.write_enabled && preview.can_execute ? `<section class="write-gate is-enabled"><label class="write-confirm"><input type="checkbox" data-lifecycle-confirm><span>${captureEscape(destructive ? localText("Ich möchte diese Löschoperation(en) endgültig ausführen.", "I want to permanently execute these delete operation(s).") : localText("Änderung in Spoolman ausführen.", "Apply this change to Spoolman."))}</span></label><button class="${destructive ? "danger-button" : "primary-button"}" type="button" data-lifecycle-execute="${captureEscape(preview.preview_id)}" data-lifecycle-action="${captureEscape(preview.action)}" disabled>${captureEscape(destructive ? localText("Endgültig löschen", "Delete permanently") : localText("Ausführen", "Execute"))}</button></section>` : `<section class="write-gate is-disabled"><strong>${captureEscape(localText("Schreiben deaktiviert", "Write disabled"))}</strong></section>`}`;
}

async function buildLifecyclePreview(button) {
  const panel = button.closest("[data-lifecycle-panel]");
  const action = button.dataset.lifecyclePreview;
  try {
    const preview = await requestLifecyclePreview({
      spool_id: Number(panel.dataset.spoolId), action,
      set_remaining_zero: action === "archive" && Boolean(panel.querySelector("[data-archive-zero]")?.checked),
      delete_orphan_filament: action === "delete" && Boolean(panel.querySelector("[data-delete-orphan-filament]")?.checked),
    });
    renderLifecyclePreview(panel.querySelector("[data-lifecycle-preview-target]"), preview);
  } catch (error) {
    showToast(error.message, true);
  }
}

async function executeLifecycle(button) {
  const action = button.dataset.lifecycleAction;
  if (action === "delete" && !window.confirm(localText("Spule wirklich endgültig löschen?", "Really permanently delete this spool?"))) return;
  button.disabled = true;
  try {
    await requestLifecycleExecution(button.dataset.lifecycleExecute);
    await loadSpoolman(false);
    document.getElementById("spool-detail-dialog").close();
    showToast(action === "delete" ? localText("Spule gelöscht", "Spool deleted") : action === "archive" ? localText("Spule archiviert", "Spool archived") : localText("Spule wieder aktiviert", "Spool restored"));
  } catch (error) {
    showToast(error.message, true);
    button.disabled = false;
  }
}

function correctionLineForSpool(spool) {
  return catalogProductLines().find((line) => (line.filaments || []).some((filament) => Number(filament.id) === Number(spool.filament_id))) || null;
}

function filamentCorrectionPanelMarkup(spool) {
  const currentLine = correctionLineForSpool(spool);
  const lines = catalogProductLines();
  const sameFilamentCount = state.spools.filter((item) => Number(item.filament_id) === Number(spool.filament_id)).length;
  const orphanCleanup = sameFilamentCount === 1
    ? `<label class="checkbox-setting danger-option"><input type="checkbox" data-filament-change-cleanup-source><span>${captureEscape(localText("Alten Filament-/Farbdatensatz löschen, wenn er nach der Korrektur unbenutzt ist", "Delete the old filament/color record if it is unused after correction"))}</span></label>`
    : "";
  return `<section class="spool-filament-correction" data-filament-change-panel data-spool-id="${captureEscape(spool.id)}">
    <button class="secondary-button" type="button" data-filament-change-toggle aria-expanded="false">${captureEscape(localText("Filament / Farbe korrigieren", "Correct filament / color"))}</button>
    <div data-filament-change-body hidden>
      <header><strong>${captureEscape(localText("Zuordnung korrigieren", "Correct assignment"))}</strong><p>${captureEscape(localText("Die physische Spule bleibt erhalten. Sie wird einem anderen vorhandenen Filament zugeordnet oder eine neue Farbe der gewählten Produktlinie wird angelegt.", "The physical spool is preserved. It is assigned to another existing filament or a new color of the selected product line is created."))}</p></header>
      <div class="spool-maintenance-form">
        <label><span>${captureEscape(localText("Produktlinie", "Product line"))}</span><select data-filament-change-line required>${lines.map((line) => `<option value="${captureEscape(line.key)}"${currentLine?.key === line.key ? " selected" : ""}>${captureEscape(productLineLabel(line))}</option>`).join("")}</select></label>
        <label><span>${captureEscape(localText("Farbe", "Color"))}</span><select data-filament-change-color required></select></label>
      </div>
      <div class="filament-change-new-color" data-filament-change-new hidden>
        <label><span>${captureEscape(localText("Farbname", "Color name"))}</span><input data-filament-change-name maxlength="64" placeholder="z. B. White"></label>
        <label><span>${captureEscape(localText("Farbtyp", "Color type"))}</span><select data-filament-change-mode><option value="single">${captureEscape(localText("Einfarbig", "Single color"))}</option><option value="multi">${captureEscape(localText("Zweifarbig", "Two colors"))}</option></select></label>
        <label><span>${captureEscape(localText("Farbe", "Color"))}</span><div class="color-input-pair"><input data-filament-change-primary-picker type="color" value="#808080"><input data-filament-change-primary maxlength="7" value="808080" inputmode="text" spellcheck="false" placeholder="808080"></div></label>
        <label data-filament-change-secondary-wrap hidden><span>${captureEscape(localText("Zweite Farbe", "Second color"))}</span><div class="color-input-pair"><input data-filament-change-secondary-picker type="color" value="#FFFFFF"><input data-filament-change-secondary maxlength="7" value="FFFFFF" inputmode="text" spellcheck="false" placeholder="FFFFFF"></div></label>
        <label data-filament-change-direction-wrap hidden><span>${captureEscape(localText("Mehrfarbentyp", "Multi-color type"))}</span><select data-filament-change-direction><option value="coaxial">Coaxial</option><option value="longitudinal">Longitudinal</option></select></label>
      </div>
      ${orphanCleanup}
      <div class="capture-actions"><span></span><button class="secondary-button" type="button" data-filament-change-preview>${captureEscape(localText("Korrektur prüfen", "Review correction"))}</button></div>
      <div class="capture-preview compact-preview" data-filament-change-preview-target hidden></div>
    </div>
  </section>`;
}

function selectedCorrectionLine(panel) {
  const key = panel?.querySelector("[data-filament-change-line]")?.value || "";
  return catalogProductLines().find((line) => String(line.key) === String(key)) || null;
}

function populateCorrectionColors(panel, currentFilamentId = null) {
  if (!panel) return;
  const select = panel.querySelector("[data-filament-change-color]");
  const line = selectedCorrectionLine(panel);
  if (!select || !line) return;
  const current = currentFilamentId != null ? String(currentFilamentId) : select.value;
  select.innerHTML = [
    ...((line.filaments || []).map((filament) => captureOption(filament.id, colorVariantLabel(filament)))),
    captureOption(NEW_COLOR_VALUE, localText("＋ Neue Farbe anlegen", "＋ Create new color")),
  ].join("");
  if ([...select.options].some((option) => option.value === current)) select.value = current;
  toggleCorrectionNewColor(panel);
}

function toggleCorrectionNewColor(panel) {
  if (!panel) return;
  const isNew = panel.querySelector("[data-filament-change-color]")?.value === NEW_COLOR_VALUE;
  const wrap = panel.querySelector("[data-filament-change-new]");
  if (wrap) wrap.hidden = !isNew;
  const mode = panel.querySelector("[data-filament-change-mode]")?.value || "single";
  const multi = isNew && mode === "multi";
  panel.querySelector("[data-filament-change-secondary-wrap]").hidden = !multi;
  panel.querySelector("[data-filament-change-direction-wrap]").hidden = !multi;
}

async function requestFilamentChangePreview(payload) {
  const response = await fetch(apiUrl("spoolman/spool-filament/preview"), { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  return readJson(response);
}

async function requestFilamentChangeExecution(previewId) {
  const response = await fetch(apiUrl("spoolman/spool-filament/execute"), { method: "POST", cache: "no-store", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preview_id: previewId, confirmation: "WRITE_SPOOL_FILAMENT_TO_SPOOLMAN" }) });
  return readJson(response);
}

function renderFilamentChangePreview(target, preview) {
  const operations = (preview.operations || []).map((operation, index) => `<tr><td>${index + 1}</td><td><span class="method-badge">${captureEscape(operation.method)}</span></td><td><code>${captureEscape(operation.path)}</code></td><td><span class="not-executed">${captureEscape(t("capture.not_executed"))}</span></td></tr>`).join("");
  target.hidden = false;
  target.innerHTML = `<section class="preview-operations"><header><div><h3>${captureEscape(localText("Filament-Korrektur prüfen", "Review filament correction"))}</h3><p>${captureEscape(preview.spool.current_filament_name)} → ${captureEscape(preview.spool.target_filament_name)}</p></div></header><div class="table-wrap"><table><thead><tr><th>#</th><th>${captureEscape(t("capture.method"))}</th><th>${captureEscape(t("capture.endpoint"))}</th><th>${captureEscape(t("capture.status"))}</th></tr></thead><tbody>${operations}</tbody></table></div></section>${preview.write_enabled && preview.can_execute ? `<section class="write-gate is-enabled"><label class="write-confirm"><input type="checkbox" data-filament-change-confirm><span>${captureEscape(localText("Diese Filament-/Farbzuordnung übernehmen.", "Apply this filament/color assignment."))}</span></label><button class="primary-button" type="button" data-filament-change-execute="${captureEscape(preview.preview_id)}" disabled>${captureEscape(localText("Korrektur ausführen", "Apply correction"))}</button></section>` : ""}`;
}

async function buildFilamentChangePreview(panel) {
  const line = selectedCorrectionLine(panel);
  const value = panel.querySelector("[data-filament-change-color]")?.value || "";
  if (!line || !value) return;
  const isNew = value === NEW_COLOR_VALUE;
  const mode = panel.querySelector("[data-filament-change-mode]")?.value || "single";
  const payload = {
    spool_id: Number(panel.dataset.spoolId),
    target_filament_id: isNew ? null : Number(value),
    source_filament_id: isNew ? Number(line.filaments?.[0]?.id || 0) : null,
    color_name: isNew ? panel.querySelector("[data-filament-change-name]")?.value.trim() || "" : null,
    color_mode: mode,
    color_hex: isNew ? String(panel.querySelector("[data-filament-change-primary]")?.value || "#808080").replace("#", "") : null,
    secondary_color_hex: isNew && mode === "multi" ? String(panel.querySelector("[data-filament-change-secondary]")?.value || "#FFFFFF").replace("#", "") : null,
    multi_color_direction: isNew && mode === "multi" ? panel.querySelector("[data-filament-change-direction]")?.value || "coaxial" : null,
    delete_orphan_source_filament: Boolean(panel.querySelector("[data-filament-change-cleanup-source]")?.checked),
  };
  try {
    const preview = await requestFilamentChangePreview(payload);
    renderFilamentChangePreview(panel.querySelector("[data-filament-change-preview-target]"), preview);
  } catch (error) {
    showToast(error.message, true);
  }
}

async function executeFilamentChange(button) {
  button.disabled = true;
  try {
    await requestFilamentChangeExecution(button.dataset.filamentChangeExecute);
    await loadSpoolman(false);
    document.getElementById("spool-detail-dialog").close();
    showToast(localText("Filament/Farbe korrigiert", "Filament/color corrected"));
  } catch (error) {
    showToast(error.message, true);
    button.disabled = false;
  }
}

function physicalKindForSpool(spool) {
  const formMap = {
    "Originalspule": "original_spool",
    "Refill auf Träger": "refill_mounted",
    "Ungeöffnetes Refill": "refill_unopened",
    "Umgespulte Rolle": "respooled",
  };
  return formMap[spool?.spool_form] || (spool?.is_refill ? "refill_unopened" : "original_spool");
}

function openSpoolDialog(spool) {
  const dialog = document.getElementById("spool-detail-dialog");
  const content = document.getElementById("spool-detail-content");
  const link = `${state.settings?.spoolman_url || "#"}/spool/show/${spool.id}`;
  const additives = spool.material_additives || spool.material_variant || "";
  const subtitle = [spool.vendor_name, spool.material, additives, spool.finish && spool.finish !== "Normal" ? spool.finish : ""].filter(Boolean).join(" · ");
  const additionalRows = [
    [localText("Spulenform", "Spool form"), spool.spool_form],
    [localText("Leergewicht-Quelle", "Tare weight source"), spool.spool_weight_source],
    [localText("Kern-/Refill-System", "Core/refill system"), spool.core_system],
    [localText("Chargennummer", "Lot number"), spool.lot_nr],
    [localText("Preis", "Price"), spool.price != null ? `${formatNumber(Number(spool.price), 2)} €` : ""],
    [localText("Artikelnummer", "Article number"), spool.article_number],
    [localText("Düsentemperatur", "Nozzle temperature"), spool.settings_extruder_temp != null ? `${spool.settings_extruder_temp} °C` : ""],
    [localText("Betttemperatur", "Bed temperature"), spool.settings_bed_temp != null ? `${spool.settings_bed_temp} °C` : ""],
    [localText("Externe ID", "External ID"), spool.external_id],
    [localText("Spulenkommentar", "Spool comment"), spool.comment],
    [localText("Filamentkommentar", "Filament comment"), spool.filament_comment],
  ].filter(([, value]) => value !== null && value !== undefined && String(value).trim());
  content.innerHTML = `
    <div class="spool-dialog-layout">
      <div class="spool-dialog-visual">${spoolVisualSvg(spool)}</div>
      <div class="spool-dialog-copy"><span class="eyebrow">Spule #${captureEscape(spool.id)}</span><h2>${captureEscape(spool.filament_name)}</h2><p>${captureEscape(subtitle)}</p>
        <dl class="detail-list detail-card-grid"><div><dt>${t("spool.remaining")}</dt><dd>${formatWeight(spool.remaining_weight)} · ${formatNumber(spool.percent, spool.percent % 1 ? 1 : 0)} %</dd></div><div><dt>${t("spool.location")}</dt><dd>${captureEscape(effectiveLocation(spool))}</dd></div><div><dt>${t("spool.carrier")}</dt><dd>${captureEscape(spool.carrier_type)}</dd></div><div><dt>${t("capture.assignment")}</dt><dd>${captureEscape(friendlyTray(spool.active_tray))}</dd></div></dl>
        <div class="dialog-actions spool-primary-actions"><button class="primary-button" type="button" data-dialog-add-spool="${captureEscape(spool.filament_id)}">${t("capture.add_spool")}</button><button class="secondary-button" type="button" data-dialog-add-color="${captureEscape(spool.filament_id)}" data-dialog-add-color-refill="${spool.is_refill ? "true" : "false"}" data-dialog-add-color-kind="${captureEscape(physicalKindForSpool(spool))}">${captureEscape(localText("＋ Andere Farbe", "＋ Other color"))}</button><button class="primary-button violet-button" type="button" data-dialog-add-refill="${captureEscape(spool.filament_id)}">${t("capture.add_refill")}</button></div>
        ${maintenancePanelMarkup(spool)}
        ${additionalRows.length ? `<details class="spool-extra-information"><summary>${captureEscape(localText("Zusatzinformationen", "Additional information"))}</summary><dl>${additionalRows.map(([label, value]) => `<div><dt>${captureEscape(label)}</dt><dd>${captureEscape(value)}</dd></div>`).join("")}</dl></details>` : ""}
        ${metadataAttentionLabel(spool) ? `<div class="spool-data-hint" role="note">${captureEscape(metadataAttentionLabel(spool))}</div>` : ""}
        <details class="capture-extra-details spool-management-details"><summary>${captureEscape(localText("Etikett, Zuweisung & Verwaltung", "Label, assignment & management"))}</summary><div class="spool-management-stack">
          <section class="spool-share-panel" data-spool-share="${captureEscape(spool.id)}"><span class="muted">${captureEscape(localText("Direktlink wird geladen …", "Loading direct link …"))}</span></section>
          <section class="spool-sync-panel"><div><strong>${captureEscape(localText("SpoolmanSync-Zuweisung", "SpoolmanSync assignment"))}</strong><p>${captureEscape(localText(`Aktuell: ${friendlyTray(spool.active_tray)}`, `Current: ${friendlyTray(spool.active_tray)}`))}</p></div><button class="secondary-button" type="button" data-open-spool-assignment="${captureEscape(spool.id)}">${captureEscape(localText("Sync-Zuweisung ändern", "Change Sync assignment"))}</button></section>
          ${filamentCorrectionPanelMarkup(spool)}
          ${lifecyclePanelMarkup(spool)}
          <div class="dialog-actions spool-management-footer"><a class="secondary-button" href="${captureEscape(link)}" target="_blank" rel="noreferrer">${t("capture.open_spoolman")}</a></div>
        </div></details>
      </div>
    </div>`;
  dialog.showModal();
  const maintenancePanel = content.querySelector("[data-maintenance-panel]");
  toggleMaintenanceFields(maintenancePanel);
  updateMaintenanceRemainingFields(maintenancePanel);
  const filamentChangePanel = content.querySelector("[data-filament-change-panel]");
  populateCorrectionColors(filamentChangePanel, spool.filament_id);
  loadSpoolShare(spool.id);
}

function bindCaptureEvents() {
  if (captureState.initialized) return;
  captureState.initialized = true;
  document.getElementById("capture-unit-list").replaceChildren();
  createUnitRow();

  document.querySelectorAll("[data-capture-next]").forEach((button) => button.addEventListener("click", () => {
    if (validatePanel(captureState.step)) setCaptureStep(captureState.step + 1);
  }));
  document.querySelectorAll("[data-capture-back]").forEach((button) => button.addEventListener("click", () => setCaptureStep(captureState.step - 1)));
  document.querySelectorAll("[data-capture-step-button]").forEach((button) => button.addEventListener("click", () => {
    const target = Number(button.dataset.captureStepButton);
    if (target < captureState.step || (target === 2 && validatePanel(1))) setCaptureStep(target);
  }));
  document.getElementById("add-capture-unit").addEventListener("click", () => createUnitRow());
  document.getElementById("build-new-preview").addEventListener("click", buildNewCapturePreview);

  document.getElementById("capture-material").addEventListener("change", toggleCustomMaterial);
  document.getElementById("capture-vendor-select").addEventListener("change", (event) => {
    const vendorName = document.getElementById("capture-vendor-name");
    const vendor = (state.catalog?.vendors || []).find((item) => String(item.id) === event.target.value);
    if (vendor) vendorName.value = vendor.name;
    else if (event.target.value === "new" || event.target.value === "") vendorName.value = "";
  });
  document.getElementById("add-spool-product-line-search")?.addEventListener("input", filterProductLineSelect);
  document.getElementById("add-spool-product-line")?.addEventListener("change", () => fillAddSpoolColors());
  document.getElementById("add-spool-color")?.addEventListener("change", toggleAddSpoolColorMode);
  document.getElementById("add-refill-product-line-search")?.addEventListener("input", filterRefillProductLineSelect);
  document.getElementById("add-refill-product-line")?.addEventListener("change", () => fillAddRefillColors());
  document.getElementById("add-refill-color")?.addEventListener("change", toggleAddRefillColorMode);
  document.querySelector("[data-add-spool-new-product-line]")?.addEventListener("click", () => {
    document.getElementById("add-spool-panel").hidden = true;
    routeTo("neu-erfassen");
  });
  document.querySelector("[data-add-refill-new-product-line]")?.addEventListener("click", () => {
    document.getElementById("add-refill-panel").hidden = true;
    routeTo("neu-erfassen");
  });
  document.querySelector("[data-add-another-color]")?.addEventListener("click", () => {
    document.getElementById("add-spool-new-color-list")?.appendChild(newColorRow());
  });
  document.querySelector("[data-add-another-refill-color]")?.addEventListener("click", () => {
    document.getElementById("add-refill-new-color-list")?.appendChild(newRefillColorRow());
  });
  document.querySelector('#add-spool-form [name="quantity"]')?.addEventListener("input", updateExistingSpoolPriceTotal);
  document.querySelector('#add-spool-form [name="price"]')?.addEventListener("input", updateExistingSpoolPriceTotal);
  document.getElementById("add-spool-carrier").addEventListener("change", () => {
    const value = document.getElementById("add-spool-carrier").value;
    const preset = carrierPreset(value);
    document.getElementById("add-spool-core").value = Number(preset?.default_core_weight || 0);
    setWeightSource(document.getElementById("add-spool-weight-source"), preset, true);
    document.querySelectorAll("[data-add-spool-custom-carrier]").forEach((block) => { block.hidden = value !== CUSTOM_CARRIER_VALUE; });
    document.querySelectorAll("[data-add-spool-custom-carrier] input").forEach((input) => { input.required = value === CUSTOM_CARRIER_VALUE; });
    updateExistingCarrierWeight();
  });
  document.getElementById("add-spool-core").addEventListener("input", updateExistingCarrierWeight);
  document.getElementById("add-spool-weight-source")?.addEventListener("change", updateExistingCarrierWeight);
  document.querySelectorAll('#add-spool-form [name="custom_carrier_name"], #add-spool-form [name="carrier_empty_weight"]').forEach((input) => input.addEventListener("input", updateExistingCarrierWeight));
  document.getElementById("add-refill-kind")?.addEventListener("change", updateExistingRefillFields);
  document.getElementById("add-refill-carrier")?.addEventListener("change", () => {
    const value = document.getElementById("add-refill-carrier")?.value || "";
    const preset = carrierPreset(value);
    if (preset) document.getElementById("add-refill-core").value = Number(preset.default_core_weight || 0);
    setWeightSource(document.getElementById("add-refill-weight-source"), preset, true);
    document.querySelectorAll("[data-add-refill-custom-carrier]").forEach((block) => { block.hidden = value !== CUSTOM_CARRIER_VALUE; });
    document.querySelectorAll("[data-add-refill-custom-carrier] input").forEach((input) => { input.required = value === CUSTOM_CARRIER_VALUE; });
  });
  document.querySelectorAll("[data-existing-partial-toggle]").forEach((checkbox) => checkbox.addEventListener("change", () => {
    const key = checkbox.dataset.existingPartialToggle;
    const fields = document.querySelector(`[data-existing-partial-fields="${key}"]`);
    if (!fields) return;
    fields.hidden = !checkbox.checked;
    fields.querySelectorAll("input, select").forEach((input) => { input.required = checkbox.checked; });
  }));
  updateExistingRefillFields();
  bindFilamentSearch();

  document.querySelectorAll("[data-toggle-capture]").forEach((button) => button.addEventListener("click", () => openInlineCapture(button.dataset.toggleCapture)));
  document.querySelectorAll("[data-close-capture]").forEach((button) => button.addEventListener("click", () => { document.getElementById(button.dataset.closeCapture).hidden = true; }));
  ["add-spool-location", "add-refill-location"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", (event) => toggleCustomLocation(event.target));
  });
  document.getElementById("add-spool-form").addEventListener("submit", (event) => { event.preventDefault(); submitExistingPreview(event.currentTarget, "add_spool", "add-spool-preview"); });
  document.getElementById("add-refill-form").addEventListener("submit", (event) => { event.preventDefault(); submitExistingPreview(event.currentTarget, "add_refill", "add-refill-preview"); });

  document.addEventListener("change", (event) => {
    const maintenanceKind = event.target.closest("[data-maintenance-kind]");
    if (maintenanceKind) toggleMaintenanceFields(maintenanceKind.closest("[data-maintenance-panel]"));
    const maintenanceCarrier = event.target.closest("[data-maintenance-carrier]");
    if (maintenanceCarrier) updateMaintenanceCarrierWeight(maintenanceCarrier.closest("[data-maintenance-panel]"));
    const maintenanceSource = event.target.closest("[data-maintenance-weight-source]");
    if (maintenanceSource) clearMaintenancePreview(maintenanceSource.closest("[data-maintenance-panel]"));
    const maintenanceRemainingMode = event.target.closest("[data-maintenance-remaining-mode]");
    if (maintenanceRemainingMode) updateMaintenanceRemainingFields(maintenanceRemainingMode.closest("[data-maintenance-panel]"));
    const maintenanceConfirm = event.target.closest("[data-maintenance-confirm]");
    if (maintenanceConfirm) {
      const button = maintenanceConfirm.closest(".write-gate")?.querySelector("[data-maintenance-execute]");
      if (button) button.disabled = !maintenanceConfirm.checked;
    }
    const lifecycleConfirm = event.target.closest("[data-lifecycle-confirm]");
    if (lifecycleConfirm) {
      const button = lifecycleConfirm.closest(".write-gate")?.querySelector("[data-lifecycle-execute]");
      if (button) button.disabled = !lifecycleConfirm.checked;
    }
    const filamentChangeConfirm = event.target.closest("[data-filament-change-confirm]");
    if (filamentChangeConfirm) {
      const button = filamentChangeConfirm.closest(".write-gate")?.querySelector("[data-filament-change-execute]");
      if (button) button.disabled = !filamentChangeConfirm.checked;
    }
    const filamentChangeLine = event.target.closest("[data-filament-change-line]");
    if (filamentChangeLine) populateCorrectionColors(filamentChangeLine.closest("[data-filament-change-panel]"));
    const filamentChangeColor = event.target.closest("[data-filament-change-color]");
    if (filamentChangeColor) toggleCorrectionNewColor(filamentChangeColor.closest("[data-filament-change-panel]"));
    const filamentChangeMode = event.target.closest("[data-filament-change-mode]");
    if (filamentChangeMode) toggleCorrectionNewColor(filamentChangeMode.closest("[data-filament-change-panel]"));
    const checkbox = event.target.closest("[data-write-confirm]");
    if (!checkbox) return;
    const gate = checkbox.closest(".write-gate");
    const button = gate?.querySelector("[data-execute-preview]");
    if (button) button.disabled = !checkbox.checked;
  });

  document.addEventListener("input", (event) => {
    const addColorRow = event.target.closest(".add-color-row:not(.refill-color-row)");
    if (addColorRow) {
      if (event.target.matches("[data-add-color-picker]")) {
        const key = event.target.dataset.addColorPicker;
        syncColorInputPair(addColorRow, `[data-add-color-field="${key}"]`, `[data-add-color-picker="${key}"]`, event.target);
      } else if (event.target.matches('[data-add-color-field="color_hex"], [data-add-color-field="secondary_color_hex"]')) {
        const key = event.target.dataset.addColorField;
        syncColorInputPair(addColorRow, `[data-add-color-field="${key}"]`, `[data-add-color-picker="${key}"]`, event.target);
      }
      updateNewColorRow(addColorRow);
    }
    const addRefillColorRow = event.target.closest(".refill-color-row");
    if (addRefillColorRow) {
      if (event.target.matches("[data-add-refill-color-picker]")) {
        const key = event.target.dataset.addRefillColorPicker;
        syncColorInputPair(addRefillColorRow, `[data-add-refill-color-field="${key}"]`, `[data-add-refill-color-picker="${key}"]`, event.target);
      } else if (event.target.matches('[data-add-refill-color-field="color_hex"], [data-add-refill-color-field="secondary_color_hex"]')) {
        const key = event.target.dataset.addRefillColorField;
        syncColorInputPair(addRefillColorRow, `[data-add-refill-color-field="${key}"]`, `[data-add-refill-color-picker="${key}"]`, event.target);
      }
      updateNewRefillColorRow(addRefillColorRow);
    }
    const correctionPanel = event.target.closest("[data-filament-change-panel]");
    if (correctionPanel) {
      if (event.target.matches("[data-filament-change-primary-picker]")) syncColorInputPair(correctionPanel, "[data-filament-change-primary]", "[data-filament-change-primary-picker]", event.target);
      if (event.target.matches("[data-filament-change-primary]")) syncColorInputPair(correctionPanel, "[data-filament-change-primary]", "[data-filament-change-primary-picker]", event.target);
      if (event.target.matches("[data-filament-change-secondary-picker]")) syncColorInputPair(correctionPanel, "[data-filament-change-secondary]", "[data-filament-change-secondary-picker]", event.target);
      if (event.target.matches("[data-filament-change-secondary]")) syncColorInputPair(correctionPanel, "[data-filament-change-secondary]", "[data-filament-change-secondary-picker]", event.target);
    }
    if (event.target.closest("[data-label-editor-form]")) updateLabelEditorPreview();
    const remainingValue = event.target.closest("[data-maintenance-remaining-value]");
    if (remainingValue) updateMaintenanceRemainingFields(remainingValue.closest("[data-maintenance-panel]"));
    const tareWeight = event.target.closest("[data-maintenance-weight]");
    if (tareWeight) updateMaintenanceRemainingFields(tareWeight.closest("[data-maintenance-panel]"));
  });

  document.addEventListener("change", (event) => {
    const addColorRow = event.target.closest(".add-color-row:not(.refill-color-row)");
    if (addColorRow) updateNewColorRow(addColorRow);
    const addRefillColorRow = event.target.closest(".refill-color-row");
    if (addRefillColorRow) updateNewRefillColorRow(addRefillColorRow);
    const preset = event.target.closest('[data-label-editor-form] [name="preset"]');
    if (preset && preset.value !== "custom") applyLabelPreset(preset.form, preset.value);
    else if (event.target.closest("[data-label-editor-form]")) updateLabelEditorPreview();
  });

  document.addEventListener("click", (event) => {
    const removeAddColor = event.target.closest("[data-remove-add-color]");
    if (removeAddColor) {
      const row = removeAddColor.closest(".add-color-row");
      const list = row?.parentElement;
      row?.remove();
      if (list && !list.children.length) list.appendChild(newColorRow());
      return;
    }
    const removeAddRefillColor = event.target.closest("[data-remove-add-refill-color]");
    if (removeAddRefillColor) {
      const row = removeAddRefillColor.closest(".add-color-row");
      const list = row?.parentElement;
      row?.remove();
      if (list && !list.children.length) list.appendChild(newRefillColorRow());
      return;
    }
    const lifecyclePreview = event.target.closest("[data-lifecycle-preview]");
    if (lifecyclePreview) {
      buildLifecyclePreview(lifecyclePreview);
      return;
    }
    const lifecycleExecute = event.target.closest("[data-lifecycle-execute]");
    if (lifecycleExecute) {
      executeLifecycle(lifecycleExecute);
      return;
    }
    const filamentChangeToggle = event.target.closest("[data-filament-change-toggle]");
    if (filamentChangeToggle) {
      const panel = filamentChangeToggle.closest("[data-filament-change-panel]");
      const body = panel?.querySelector("[data-filament-change-body]");
      if (body) {
        body.hidden = !body.hidden;
        filamentChangeToggle.setAttribute("aria-expanded", String(!body.hidden));
        if (!body.hidden) populateCorrectionColors(panel);
      }
      return;
    }
    const filamentChangePreview = event.target.closest("[data-filament-change-preview]");
    if (filamentChangePreview) {
      buildFilamentChangePreview(filamentChangePreview.closest("[data-filament-change-panel]"));
      return;
    }
    const filamentChangeExecute = event.target.closest("[data-filament-change-execute]");
    if (filamentChangeExecute) {
      executeFilamentChange(filamentChangeExecute);
      return;
    }
    const maintenanceToggle = event.target.closest("[data-maintenance-toggle]");
    if (maintenanceToggle) {
      const panel = maintenanceToggle.closest("[data-maintenance-panel]");
      const body = panel?.querySelector("[data-maintenance-body]");
      if (body) {
        body.hidden = !body.hidden;
        maintenanceToggle.setAttribute("aria-expanded", String(!body.hidden));
      }
      return;
    }
    const maintenancePreview = event.target.closest("[data-maintenance-preview]");
    if (maintenancePreview) {
      buildMaintenancePreview(maintenancePreview.closest("[data-maintenance-panel]"));
      return;
    }
    const maintenanceExecute = event.target.closest("[data-maintenance-execute]");
    if (maintenanceExecute) {
      executeMaintenancePreview(maintenanceExecute);
      return;
    }
    const extraFieldsButton = event.target.closest("[data-enable-extra-fields]");
    if (extraFieldsButton) {
      enableMissingExtraFields(extraFieldsButton);
      return;
    }
    const executeButton = event.target.closest("[data-execute-preview]");
    if (executeButton) {
      executeCapturePreview(executeButton);
      return;
    }
    const copyLink = event.target.closest("[data-copy-spool-link]");
    if (copyLink) {
      const input = copyLink.closest("[data-spool-share]")?.querySelector("[data-spool-share-input]");
      copySpoolLink(copyLink.dataset.copySpoolLink, input).catch((error) => showToast(error.message, true));
      return;
    }
    const openLabelEditorButton = event.target.closest("[data-open-label-editor]");
    if (openLabelEditorButton) {
      openLabelEditor(Number(openLabelEditorButton.dataset.openLabelEditor));
      return;
    }
    const saveLabelSettings = event.target.closest("[data-save-label-settings]");
    if (saveLabelSettings) {
      saveLabelEditorSettings(saveLabelSettings);
      return;
    }
    const printLabel = event.target.closest("[data-print-label]");
    if (printLabel) {
      printLabelFromEditor();
      return;
    }
    const openLabelQr = event.target.closest("[data-open-label-qr]");
    if (openLabelQr) {
      const dialog = document.getElementById("label-editor-dialog");
      const spoolId = Number(dialog?.dataset.spoolId || 0);
      if (spoolId) window.open(apiUrl(`helper/spools/${spoolId}/qr.svg`), "_blank", "noopener");
      return;
    }
    const openQrSettings = event.target.closest("[data-open-qr-settings]");
    if (openQrSettings) {
      document.getElementById("spool-detail-dialog").close();
      routeTo("einstellungen");
      document.getElementById("qr-base-url")?.focus();
      return;
    }
    const card = event.target.closest(".spool-card[data-spool-id]");
    if (card && !event.target.closest("a, button")) {
      const spool = spoolById(card.dataset.spoolId);
      if (spool) openSpoolDialog(spool);
    }
    const row = event.target.closest("tr[data-spool-id]");
    if (row && !event.target.closest("a, button")) {
      const spool = spoolById(row.dataset.spoolId);
      if (spool) openSpoolDialog(spool);
    }
    const addSpool = event.target.closest("[data-dialog-add-spool]");
    if (addSpool) {
      document.getElementById("spool-detail-dialog").close();
      location.hash = "#spulen";
      setTimeout(() => openInlineCapture("add-spool-panel", { filament_id: addSpool.dataset.dialogAddSpool }), 0);
    }
    const addColor = event.target.closest("[data-dialog-add-color]");
    if (addColor) {
      document.getElementById("spool-detail-dialog").close();
      const refillContext = addColor.dataset.dialogAddColorRefill === "true";
      location.hash = refillContext ? "#refills" : "#spulen";
      setTimeout(() => openInlineCapture(refillContext ? "add-refill-panel" : "add-spool-panel", {
        filament_id: addColor.dataset.dialogAddColor,
        new_color: true,
        kind: refillContext ? addColor.dataset.dialogAddColorKind : null,
      }), 0);
      return;
    }
    const addRefill = event.target.closest("[data-dialog-add-refill]");
    if (addRefill) {
      document.getElementById("spool-detail-dialog").close();
      location.hash = "#refills";
      setTimeout(() => openInlineCapture("add-refill-panel", { filament_id: addRefill.dataset.dialogAddRefill }), 0);
    }
  });
  document.querySelector("[data-close-spool-dialog]").addEventListener("click", () => document.getElementById("spool-detail-dialog").close());
  document.querySelector("[data-close-label-editor]")?.addEventListener("click", () => document.getElementById("label-editor-dialog").close());
  document.getElementById("label-editor-dialog")?.addEventListener("click", (event) => { if (event.target === event.currentTarget) event.currentTarget.close(); });
  document.getElementById("spool-detail-dialog").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) event.currentTarget.close();
  });
  document.addEventListener("rptm:data-loaded", () => {
    populateCaptureCatalog();
    applyDashboardKpiImages();
  });
  applyDashboardKpiImages();
}

document.addEventListener("DOMContentLoaded", bindCaptureEvents);
