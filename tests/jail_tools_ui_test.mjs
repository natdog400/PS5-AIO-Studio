// Checks the firmware card and the autoload package block on the Jailbreak page:
// render states, the Detect button, the package list, the toggle and Save.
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

const fwSrc = block("/* ---------- firmware detect (jailbreak picker) ---------- */", "/* ---------- autoload package ---------- */");
const pkgSrc = block("/* ---------- autoload package ---------- */", "/* ---------- elnino (higher firmware jailbreak) ---------- */");
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";

function makeEnv() {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: false };
    }
    return elements[id];
  };
  const toasts = [];
  const posts = [];
  const gets = [];
  const state = {
    config: { host: "192.168.1.20" },
    jail: { fw: null, fwError: "", pkg: null, pkgError: "", pkgBusy: false, timer: null },
  };
  const ctx = {
    state, elements, el, toasts, posts, gets,
    $: (sel) => el(sel),
    esc, icon,
    toast: (msg, kind) => toasts.push({ msg, kind }),
    apiReplies: {},
    postReplies: {},
    apiError: null,
    postError: null,
    api: async (url) => {
      if (ctx.apiError) throw new Error(ctx.apiError);
      gets.push(url);
      const reply = ctx.apiReplies[url];
      if (reply === undefined) throw new Error("Unexpected GET " + url);
      return reply;
    },
    postJSON: async (url, body) => {
      if (ctx.postError) throw new Error(ctx.postError);
      posts.push({ url, body });
      const reply = ctx.postReplies[url];
      if (reply === undefined) throw new Error("Unexpected POST " + url);
      return reply;
    },
    loadAutoload: async () => {},
  };
  vm.createContext(ctx);
  vm.runInContext(fwSrc + "\n" + pkgSrc, ctx);
  return ctx;
}

const FW_OK = {
  ok: true, version: "13.40", full: "13.40.001", source: "shsrv", model: "CFI-1216A", serial: "F123",
  jailbreak: { id: "webkit", name: "WebKit Autoloader", note: "Firmware 13.40 fits the WebKit Autoloader." }, notes: [],
};
const FW_ELNINO = {
  ok: true, version: "14.42", full: "14.42.001", source: "ps5-exporter", model: "CFI", serial: "",
  jailbreak: { id: "elnino", name: "ElNino + nexHEN v1.50+", note: "Firmware 14.42 fits ElNino." },
  notes: ["shsrv was not reachable, so the version comes from ps5-exporter."],
};

/* Firmware card: WebKit console. */
{
  const env = makeEnv();
  env.state.jail.fw = FW_OK;
  vm.runInContext("renderFirmware()", env);
  assert.equal(env.el("#fw-tag").textContent, "Firmware 13.40");
  const html = env.el("#fw-info").innerHTML;
  assert.ok(html.includes("WebKit Autoloader") && html.includes("13.40.001") && html.includes("CFI-1216A") && html.includes("shsrv"));
}

/* Firmware card: ElNino console with the fallback note. */
{
  const env = makeEnv();
  env.state.jail.fw = FW_ELNINO;
  vm.runInContext("renderFirmware()", env);
  assert.equal(env.el("#fw-tag").textContent, "Firmware 14.42");
  const html = env.el("#fw-info").innerHTML;
  assert.ok(html.includes("ElNino + nexHEN v1.50+") && html.includes("ps5-exporter") && html.includes("not reachable"));
}

/* Firmware card: error and loading states. */
{
  const env = makeEnv();
  env.state.jail.fwError = "Could not read the firmware version.";
  vm.runInContext("renderFirmware()", env);
  assert.equal(env.el("#fw-tag").textContent, "Not detected");
  assert.ok(env.el("#fw-info").innerHTML.includes("Could not read the firmware version."));
  const env2 = makeEnv();
  vm.runInContext("renderFirmware()", env2);
  assert.equal(env2.el("#fw-tag").textContent, "Checking...");
}

/* Detect button: GET /api/firmware and a toast. */
{
  const env = makeEnv();
  env.apiReplies["/api/firmware"] = FW_OK;
  await vm.runInContext("refreshFirmware", env)(env.el("#fw-refresh"));
  assert.ok(env.gets.includes("/api/firmware"));
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.toasts.at(-1).msg.includes("13.40"));
  assert.equal(env.el("#fw-refresh").disabled, false);
  assert.ok(!env.el("#fw-refresh").innerHTML.includes("spinner"));

  env.apiReplies["/api/firmware"] = undefined;
  env.apiError = "shsrv is off";
  await vm.runInContext("refreshFirmware", env)(env.el("#fw-refresh"));
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(env.state.jail.fwError, "shsrv is off");
}

const PKG_ON = {
  ok: true, enabled: true, found: true, path: "/data/ps5_autoloader/autoload.txt", exists: false,
  entries: [
    { name: "nexHEN.elf", role: "nexHEN", wait: 5000, where: "ps5" },
    { name: "ftpsrv.elf", role: "FTP server", wait: 1000, where: "library" },
  ],
};
const PKG_OFF = Object.assign({}, PKG_ON, { enabled: false });

/* Package block: on with payloads. */
{
  const env = makeEnv();
  env.state.jail.pkg = PKG_ON;
  vm.runInContext("renderAutoPackage()", env);
  assert.equal(env.el("#auto-pkg-toggle").checked, true);
  assert.ok(env.el("#auto-pkg-list").innerHTML.includes("nexHEN.elf !5000"));
  assert.ok(env.el("#auto-pkg-list").innerHTML.includes("ftpsrv.elf !1000"));
  assert.equal(env.el("#auto-pkg-save").hidden, false);
  assert.equal(env.el("#auto-pkg-save").disabled, false);
  assert.ok(env.el("#auto-pkg-note").textContent.includes("On: Save writes autoload.txt with 2 payload(s)"));
}

/* Package block: off hides Save and names the fallback. */
{
  const env = makeEnv();
  env.state.jail.pkg = PKG_OFF;
  vm.runInContext("renderAutoPackage()", env);
  assert.equal(env.el("#auto-pkg-toggle").checked, false);
  assert.equal(env.el("#auto-pkg-save").hidden, true);
  assert.ok(env.el("#auto-pkg-note").textContent.includes("Payload Manager"));
}

/* Package block: nothing found and no PS5 address. */
{
  const env = makeEnv();
  env.state.jail.pkg = Object.assign({}, PKG_ON, { found: false, entries: [] });
  vm.runInContext("renderAutoPackage()", env);
  assert.equal(env.el("#auto-pkg-save").disabled, true);
  assert.ok(env.el("#auto-pkg-list").innerHTML.includes("No nexHEN, Payload Manager or server payloads"));
  const env2 = makeEnv();
  env2.state.config = { host: "" };
  await vm.runInContext("loadAutoPackage", env2)();
  assert.ok(env2.el("#auto-pkg-note").textContent.includes("Set the PS5 address"));
  assert.equal(env2.el("#auto-pkg-save").disabled, true);
}

/* Save autoload package posts enabled:true and reloads the plan. */
{
  const env = makeEnv();
  env.state.jail.pkg = PKG_ON;
  env.apiReplies["/api/autoloader/package"] = PKG_ON;
  env.postReplies["/api/autoloader/package"] = { ok: true, message: "Autoload package saved: nexHEN.elf, ftpsrv.elf." };
  await vm.runInContext("saveAutoPackage", env)();
  assert.equal(env.posts.at(-1).url, "/api/autoloader/package");
  assert.equal(env.posts.at(-1).body.enabled, true);
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.toasts.at(-1).msg.includes("Autoload package saved"));
  assert.equal(env.state.jail.pkgBusy, false);
  assert.equal(env.el("#auto-pkg-save").disabled, false);
}

/* Toggle off posts enabled:false, updates the saved setting and shows the toast. */
{
  const env = makeEnv();
  env.state.jail.pkg = PKG_ON;
  env.apiReplies["/api/autoloader/package"] = PKG_OFF;
  env.postReplies["/api/autoloader/package"] = { ok: true, enabled: false, removed: true, message: "Removed /data/ps5_autoloader/autoload.txt. The autoloader starts Payload Manager instead." };
  await vm.runInContext("setAutoPackage", env)(false);
  assert.equal(env.posts.at(-1).url, "/api/autoloader/package");
  assert.equal(env.posts.at(-1).body.enabled, false);
  assert.equal(env.state.config.autoload_package, false);
  assert.equal(env.state.jail.pkg.enabled, false);
  assert.equal(env.el("#auto-pkg-toggle").checked, false);
  assert.ok(env.toasts.at(-1).msg.includes("Payload Manager"));
  assert.equal(env.state.jail.pkgBusy, false);
}

/* Toggle error: the plan is read again so the checkbox matches the PS5. */
{
  const env = makeEnv();
  env.state.jail.pkg = PKG_ON;
  env.apiReplies["/api/autoloader/package"] = PKG_ON;
  env.postError = "PS5 FTP is off";
  await vm.runInContext("setAutoPackage", env)(false);
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(env.state.jail.pkg.enabled, true);
  assert.equal(env.el("#auto-pkg-toggle").checked, true);
  assert.equal(env.state.jail.pkgBusy, false);
}

console.log("Jailbreak firmware and autoload package UI checks passed.");
