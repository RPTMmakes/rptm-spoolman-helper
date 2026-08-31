"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

class FakeClassList {
  constructor() { this.values = new Set(); }
  add(...names) { names.forEach((name) => this.values.add(name)); }
  remove(...names) { names.forEach((name) => this.values.delete(name)); }
  toggle(name, force) {
    const enabled = force === undefined ? !this.values.has(name) : Boolean(force);
    if (enabled) this.values.add(name);
    else this.values.delete(name);
    return enabled;
  }
  contains(name) { return this.values.has(name); }
}

function fakeElement() {
  return {
    classList: new FakeClassList(),
    dataset: {},
    hidden: true,
    isConnected: true,
    textContent: "",
    attributes: {},
    setAttribute(name, value) { this.attributes[name] = String(value); },
  };
}

const toast = fakeElement();
const spoolFeedback = fakeElement();
const assignmentFeedback = fakeElement();
const testEvents = [];

const spoolDialog = {
  open: true,
  dataset: { spoolId: "34" },
  querySelector(selector) { return selector === "[data-dialog-feedback]" ? spoolFeedback : null; },
};
const assignmentDialog = {
  open: false,
  querySelector(selector) { return selector === "[data-dialog-feedback]" ? assignmentFeedback : null; },
  close() {
    this.open = false;
    testEvents.push("close");
  },
};

const elements = new Map([
  ["toast", toast],
  ["spool-detail-dialog", spoolDialog],
  ["assignment-dialog", assignmentDialog],
]);
let openDialogs = [spoolDialog];

const storage = {
  getItem() { return null; },
  setItem() {},
  removeItem() {},
};
const document = {
  activeElement: null,
  addEventListener() {},
  createElement() { return fakeElement(); },
  getElementById(id) { return elements.get(id) || null; },
  querySelector() { return null; },
  querySelectorAll(selector) {
    return selector === "dialog[open]" ? openDialogs.filter((dialog) => dialog.open) : [];
  },
};
const windowObject = {
  RPTM_I18N_META: { language: "de" },
  addEventListener() {},
  clearTimeout() {},
  location: { hash: "", href: "http://test/", hostname: "test", origin: "http://test" },
  scrollTo() {},
  setTimeout() { return 1; },
  top: null,
};
windowObject.top = windowObject;

const context = vm.createContext({
  URL,
  URLSearchParams,
  CSS: { escape: (value) => String(value) },
  console,
  document,
  fetch: async () => ({}),
  history: { replaceState() {} },
  localStorage: storage,
  sessionStorage: storage,
  structuredClone,
  testEvents,
  window: windowObject,
});

const appRoot = process.env.RPTM_FRONTEND_APP_ROOT
  ? path.resolve(process.env.RPTM_FRONTEND_APP_ROOT)
  : path.resolve(__dirname, "..");
const appSource = fs.readFileSync(path.join(appRoot, "app/static/js/app.js"), "utf8");
const captureSource = fs.readFileSync(path.join(appRoot, "app/static/js/capture.js"), "utf8");
vm.runInContext(`${appSource}\n;\n${captureSource}`, context);

vm.runInContext('showToast("Gespeichert")', context);
assert.equal(spoolFeedback.textContent, "Gespeichert");
assert.equal(spoolFeedback.hidden, false);
assert.equal(spoolFeedback.attributes.role, "status");
assert.equal(toast.classList.contains("visible"), false);

context.refreshedSpool = null;
vm.runInContext(`
  spoolById = (id) => ({ id, location: "Neuer Ort" });
  openSpoolDialog = (spool) => { refreshedSpool = spool; };
`, context);
assert.equal(vm.runInContext("refreshOpenSpoolDialog(34)", context), true);
assert.deepEqual(context.refreshedSpool, { id: 34, location: "Neuer Ort" });

testEvents.length = 0;
assignmentDialog.open = true;
openDialogs = [spoolDialog, assignmentDialog];
vm.runInContext(`
  loadSpoolman = async () => { testEvents.push("load"); };
  refreshOpenSpoolDialog = (id) => { testEvents.push("refresh:" + id); };
`, context);

async function runAssignmentCase(planResponses, expectedToast) {
  testEvents.length = 0;
  assignmentDialog.open = true;
  openDialogs = [spoolDialog, assignmentDialog];
  context.testReadQueue = [...planResponses];
  vm.runInContext(`
    state.assignmentTarget = {
      destination_type: "location",
      fixed_spool_id: 34,
      target_location: "Neuer Ort",
      clear: false,
    };
    readJson = async () => testReadQueue.shift();
    refreshAssignmentPresentation = async (id) => { testEvents.push("refresh:" + id); };
    showToast = (message) => { testEvents.push("toast:" + message); };
    t = (key) => key;
  `, context);
  await vm.runInContext("saveAssignment()", context);
  assert.deepEqual(testEvents, ["refresh:34", `toast:${expectedToast}`]);
}

(async () => {
  await vm.runInContext("refreshAssignmentPresentation(34)", context);
  assert.deepEqual(testEvents, ["close", "load", "refresh:34"]);

  await runAssignmentCase(
    [{ operations: [], can_execute: false }],
    "printer.assignment_no_changes",
  );
  await runAssignmentCase(
    [
      { operations: [{}], can_execute: true, preview_id: "preview" },
      { executed_operations: 1 },
    ],
    "printer.assignment_complete",
  );
  console.log("assignment modal feedback behavior ok");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
