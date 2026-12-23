// Checks that a busy Store card cannot start a second install, even after a re-render.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(here, "..", "web", "app.js"), "utf8");

function block(start, end) {
  const from = src.indexOf(start);
  const to = src.indexOf(end, from + start.length);
  assert.ok(from >= 0 && to > from, "Cannot find " + start + " .. " + end);
  return src.slice(from, to);
}

const versionButtonsSrc = block("function versionButtons(", "function renderStore(");
const renderStoreSrc = block("function renderStore(", "async function installItem(");
const installItemSrc = block("async function installItem(", "async function checkInstalled(");

const esc = (value) => String(value ?? "");
const icon = () => "";
const fmtBytes = (n) => n + " B";
const catClass = () => "";
const catIcon = () => "";
const item = {
  id: "demo", name: "Demo", author: "Author", category: "Tool", description: "Test item",
  repo: "owner/demo", kind: "elf", install_dir: "/data/nexHEN/payloads", custom: true,
};

function buttonsIn(html) {
  return [...html.matchAll(/<button\b[^>]*>/g)].map((match) => match[0]);
}

/* renderStore: every button in a busy card is disabled; a free card keeps its actions. */
{
  const grid = { innerHTML: "" };
  const state = {
    storeFilter: { q: "", cat: "All" },
    catalog: [item],
    config: { host: "192.0.2.18" },
    storeChecked: null,
    storeLatest: { items: {} },
    storeLast: {},
    storeVersions: {},
    storeBusy: { demo: { mode: "ps5", tag: "" } },
    storeLimit: 60,
  };
  const ctx = { state, $: () => grid, esc, icon, fmtBytes, catClass, catIcon };
  vm.createContext(ctx);
  vm.runInContext(versionButtonsSrc + "\n" + renderStoreSrc, ctx);

  state.storeVersions = {
    demo: {
      open: true, loading: false, error: "", latest: "v1",
      releases: [{ tag: "v1", name: "demo.elf", size: 10, latest: true, sha256: "a".repeat(64), notes: "" }],
      installs: [{ backup: "old.elf", backup_tag: "v0", asset: "demo.elf" }],
      installsLoaded: true,
    },
  };
  state.storeLast = { demo: { sha256: "a".repeat(64), size: 10, tag: "v1" } };

  ctx.renderStore();
  let html = grid.innerHTML;
  assert.ok(html.includes('data-store-id="demo"'));
  assert.ok(html.includes('class="store-progress"'));
  let buttons = buttonsIn(html);
  assert.ok(buttons.length >= 8, "Expected action, version, custom and hash buttons");
  for (const button of buttons) {
    assert.match(button, /\sdisabled(?:\s|>|=)/, "Button not disabled while busy: " + button);
  }

  state.storeBusy = {};
  ctx.renderStore();
  html = grid.innerHTML;
  buttons = buttonsIn(html);
  const runButton = buttons.find((button) => button.includes('data-mode="run"'));
  assert.ok(runButton && !/\sdisabled(?:\s|>|=)/.test(runButton), "Free card should allow install");
}

/* installItem: a re-enabled button for a busy item cannot start a second request. */
{
  const grid = { innerHTML: "" };
  const elements = [];
  const card = { appendChild() {} };
  let apiCalls = 0;
  let finishApi;
  const pending = new Promise((resolve) => { finishApi = resolve; });
  const state = {
    storeBusy: {}, storeChecked: null, catalog: [], storeLast: {}, storeVersions: {},
    storeFilter: { q: "", cat: "All" }, storeLatest: { items: {} }, config: { host: "192.0.2.18" },
  };
  const ctx = {
    state, $: () => grid, $$: () => elements,
    document: {
      createElement: () => ({
        className: "", textContent: "", children: [],
        setAttribute() {}, appendChild(child) { this.children.push(child); },
      }),
    },
    api: () => { apiCalls += 1; return pending; },
    toast: () => {}, renderStore: () => {}, loadPayloadsData: async () => {},
    renderDashboardNumbers: () => {}, checkInstalled: () => {},
    esc, icon, fmtBytes, catClass, catIcon,
  };
  vm.createContext(ctx);
  vm.runInContext(installItemSrc, ctx);

  const firstBtn = {
    disabled: false, dataset: { install: "demo", mode: "ps5", tag: "" },
    closest: () => card, innerHTML: "",
  };
  const first = ctx.installItem(firstBtn);
  assert.ok(state.storeBusy.demo, "Install should mark the item busy");
  assert.equal(apiCalls, 1);

  const secondBtn = {
    disabled: false, dataset: { install: "demo", mode: "ps5", tag: "" },
    closest: () => { throw new Error("A busy install must not touch the card"); },
  };
  await ctx.installItem(secondBtn);
  assert.equal(apiCalls, 1, "Second install must not call the API");

  const disabledBtn = {
    disabled: true, dataset: { install: "demo", mode: "library", tag: "" },
    closest: () => { throw new Error("A disabled button must not touch the card"); },
  };
  await ctx.installItem(disabledBtn);
  assert.equal(apiCalls, 1);

  finishApi({ message: "ok", tag: "v1", asset: "demo.elf", size: 10, sha256: "a".repeat(64), verified: true });
  await first;
  assert.equal(state.storeBusy.demo, undefined, "Busy state should clear after the install");
  assert.equal(apiCalls, 1);
}

console.log("Store UI busy checks passed.");
