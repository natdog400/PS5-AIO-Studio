// Checks the Settings "Download and restart" app update flow.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const src = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");

assert.ok(html.includes('id="app-update-install"'), "Settings needs the Download and restart button");
assert.ok(src.includes('$("#app-update-install").addEventListener("click"')
  || (src.includes('$("#app-update-install")') && src.includes("startSelfUpdate(appUpdateInstall)")),
  "app.js must bind the Download and restart button");
assert.ok(html.includes('id="app-update-banner"'), "Dashboard needs the app update banner");
assert.ok(html.includes('id="app-update-banner-install"'), "Banner needs the Download and restart button");
assert.ok(html.includes('id="set-auto-update-app"'), "Settings needs the auto-install app switch");
assert.ok(src.includes("checkAppUpdateOnStart();"), "app.js must check for app updates at start");

const from = src.indexOf("function renderAppUpdateBanner");
const to = src.indexOf("async function findFtpPort", from);
assert.ok(from >= 0 && to > from, "Cannot find the app update functions");
const code = src.slice(from, to);

function makeEnv(apiImpl, postImpl, extra) {
  const elements = {};
  const el = (sel) => {
    if (!elements[sel]) elements[sel] = { id: sel, innerHTML: "", textContent: "", hidden: true, disabled: false };
    return elements[sel];
  };
  const toasts = [];
  const env = {
    state: { appUpdate: null, config: {} },
    elements, el, toasts,
    reloads: 0,
    location: { reload: () => { env.reloads += 1; } },
    $: (sel) => el(sel),
    esc: (v) => String(v ?? ""),
    toast: (msg, kind) => toasts.push({ msg, kind }),
    confirm: () => true,
    setTimeout: (fn) => { Promise.resolve().then(fn); return 0; },
    api: (url) => apiImpl(url),
    postJSON: (url, body) => postImpl(url, body),
    ...(extra || {}),
  };
  vm.createContext(env);
  vm.runInContext(code, env);
  return env;
}

const release = {
  ok: true, current: "1.13", latest: "1.14", tag: "v1.14", update_available: true, rebuilt: false,
  self_update: true, url: "https://example.test/r",
  asset: { name: "PS5-AIO-Studio-v1.14.exe", url: "https://example.test/a.exe", size: 100, sha256: "a".repeat(64) },
};

/* Update found: button shows, message tells about Download and restart. */
{
  const env = makeEnv(async () => release, async () => ({}));
  const btn = env.el("#app-update-check");
  await vm.runInContext("checkAppUpdate", env)(btn);
  assert.equal(env.state.appUpdate.tag, "v1.14");
  assert.ok(env.el("#app-update-result").innerHTML.includes("New version v1.14 is out."));
  assert.ok(env.el("#app-update-result").innerHTML.includes("Download and restart"));
  assert.equal(env.el("#app-update-install").hidden, false);
  assert.equal(btn.disabled, false);
}

/* No update: button stays hidden. */
{
  const env = makeEnv(async () => Object.assign({}, release, { update_available: false, asset: null }), async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(env.el("#app-update-check"));
  assert.equal(env.el("#app-update-install").hidden, true);
  assert.equal(env.el("#app-update-result").textContent, "You have the newest version (v1.13).");
}

/* Source run (no self_update): button stays hidden. */
{
  const env = makeEnv(async () => Object.assign({}, release, { self_update: false }), async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(env.el("#app-update-check"));
  assert.equal(env.el("#app-update-install").hidden, true);
}

/* Download, restart, wait for the new server, then reload the page. */
{
  const jobs = [
    { state: "downloading", percent: 40, total: 100, message: "Downloading PS5-AIO-Studio-v1.14.exe..." },
    { state: "downloading", percent: 100, total: 100, message: "Downloading PS5-AIO-Studio-v1.14.exe..." },
    { state: "restarting", message: "Starting the new app..." },
  ];
  const calls = [];
  let configCalls = 0;
  const env = makeEnv(async (url) => {
    calls.push(url);
    if (url === "/api/app/self-update") {
      return { ok: true, job: jobs.length > 1 ? jobs.shift() : jobs[0] };
    }
    if (url === "/api/config") {
      configCalls += 1;
      if (configCalls === 1) throw new Error("Failed to fetch");
      return { version: "1.14" };
    }
    throw new Error("Unexpected GET " + url);
  }, async (url, body) => {
    calls.push(url + " " + JSON.stringify(body));
    return { ok: true, job: { state: "downloading" } };
  });
  env.state.appUpdate = { current: "1.13" };
  const install = env.el("#app-update-install");
  await vm.runInContext("startSelfUpdate", env)(install);
  assert.equal(calls[0], '/api/app/self-update {"restart":true}');
  assert.ok(calls.includes("/api/app/self-update"));
  assert.equal(env.reloads, 1, "the page must reload when the new server answers");
  assert.equal(install.disabled, true);
}

/* Update error: message shown, button usable again. */
{
  const env = makeEnv(async () => ({ ok: true, job: { state: "error", error: "The downloaded app has a different SHA-256." } }), async () => ({ ok: true, job: { state: "downloading" } }));
  const install = env.el("#app-update-install");
  await vm.runInContext("startSelfUpdate", env)(install);
  assert.equal(env.el("#app-update-result").textContent, "The downloaded app has a different SHA-256.");
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(install.disabled, false);
  assert.equal(env.reloads, 0);
}

/* Start check: banner shows "v1.14 is out - Download and restart", no toast, no confirm. */
{
  const env = makeEnv(async () => release, async () => ({}), { confirm: () => { throw new Error("no confirm at start"); } });
  const res = await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(res.tag, "v1.14");
  assert.equal(env.el("#app-update-banner").hidden, false);
  assert.equal(env.el("#app-update-banner-text").innerHTML, "v1.14 is out - Download and restart");
  assert.equal(env.el("#app-update-banner-install").hidden, false);
  assert.equal(env.toasts.length, 0, "the start check must not toast");
}

/* Rebuilt exe: banner says a newer build is out. */
{
  const env = makeEnv(async () => Object.assign({}, release, { current: "1.14", latest: "1.14", tag: "v1.14", rebuilt: true }), async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner-text").innerHTML, "A newer build of v1.14 is out - Download and restart");
}

/* No update: banner hidden. */
{
  const env = makeEnv(async () => Object.assign({}, release, { update_available: false, asset: null }), async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner").hidden, true);
  assert.equal(env.el("#app-update-banner-install").hidden, true);
}

/* Source run: banner shows the version and the release link, no restart button. */
{
  const env = makeEnv(async () => Object.assign({}, release, { self_update: false }), async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner").hidden, false);
  assert.equal(env.el("#app-update-banner-text").innerHTML, "v1.14 is out");
  assert.equal(env.el("#app-update-banner-install").hidden, true);
}

/* Auto-install at start: switch on starts the update with no confirm. */
{
  const calls = [];
  let configCalls = 0;
  const env = makeEnv(async (url) => {
    calls.push(url);
    if (url === "/api/app/update") return release;
    if (url === "/api/app/self-update") return { ok: true, job: { state: "restarting", message: "Starting the new app..." } };
    if (url === "/api/config") {
      configCalls += 1;
      if (configCalls === 1) throw new Error("Failed to fetch");
      return { version: "1.14" };
    }
    throw new Error("Unexpected GET " + url);
  }, async (url, body) => {
    calls.push(url + " " + JSON.stringify(body));
    return { ok: true, job: { state: "downloading", message: "Downloading PS5-AIO-Studio-v1.14.exe...", total: 100, percent: 10 } };
  }, { state: { appUpdate: null, config: { auto_update_app: true } }, confirm: () => { throw new Error("no confirm for auto update"); } });
  await vm.runInContext("checkAppUpdateOnStart", env)();
  assert.ok(calls.includes('/api/app/self-update {"restart":true}'), "auto-install must start the self-update");
  assert.equal(env.reloads, 1, "the page must reload when the new app answers");
  assert.equal(env.toasts[0].msg, "Updating the app to v1.14...");
}

/* Auto-install off: start check shows the banner only. */
{
  const calls = [];
  const env = makeEnv(async (url) => {
    calls.push(url);
    if (url === "/api/app/update") return release;
    throw new Error("Unexpected GET " + url);
  }, async (url, body) => {
    calls.push(url + " " + JSON.stringify(body));
    return { ok: true, job: { state: "downloading" } };
  }, { state: { appUpdate: null, config: { auto_update_app: false } } });
  await vm.runInContext("checkAppUpdateOnStart", env)();
  assert.deepEqual(calls, ["/api/app/update"]);
  assert.equal(env.el("#app-update-banner").hidden, false);
}

/* Second start while an update runs: no second POST, banner button stays off. */
{
  const posts = [];
  const env = makeEnv(async (url) => {
    if (url === "/api/app/self-update") return { ok: true, job: { state: "restarting" } };
    if (url === "/api/config") { const e = new Error("down"); e.down = true; throw e; }
    throw new Error("Unexpected GET " + url);
  }, async (url, body) => {
    posts.push(url + " " + JSON.stringify(body));
    return { ok: true, job: { state: "downloading" } };
  });
  env.confirm = () => true;
  env.state.selfUpdating = true;
  await vm.runInContext("startSelfUpdate", env)(env.el("#app-update-banner-install"));
  assert.equal(posts.length, 0, "a second start must not post again");
  env.state.selfUpdating = false;
}

/* Auto-install writes progress in the banner before the POST. */
{
  const notes = [];
  const env = makeEnv(async (url) => {
    if (url === "/api/app/update") return release;
    if (url === "/api/app/self-update") return { ok: true, job: { state: "restarting" } };
    if (url === "/api/config") return { version: "1.14" };
    throw new Error("Unexpected GET " + url);
  }, async () => {
    notes.push(env.el("#app-update-banner-note").textContent);
    return { ok: true, job: { state: "downloading" } };
  }, { state: { appUpdate: { current: "1.13", latest: "1.14" }, config: { auto_update_app: true } } });
  env.confirm = () => { throw new Error("no confirm for auto update"); };
  await vm.runInContext("startSelfUpdate", env)(null, { auto: true });
  assert.equal(notes[0], "Updating to v1.14...");
}

/* Manual check asks GitHub again (refresh=1). */
{
  const calls = [];
  const env = makeEnv(async (url) => {
    calls.push(url);
    return Object.assign({}, release, { update_available: false, asset: null });
  }, async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(env.el("#app-update-check"), { refresh: true });
  assert.equal(calls[0], "/api/app/update?refresh=1");
}

console.log("Self-update UI checks passed.");
