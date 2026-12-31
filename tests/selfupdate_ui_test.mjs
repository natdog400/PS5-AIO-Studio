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
assert.ok(html.includes('id="app-update-banner-dismiss"'), "Banner needs a close button");
assert.ok(src.includes('$("#app-update-banner-dismiss")') && src.includes("dismissAppUpdateBanner"),
  "app.js must bind the banner close button");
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

/* Close button: hides the banner and remembers this update in localStorage. */
const bannerId = "1.14|release|PS5-AIO-Studio-v1.14.exe|" + "a".repeat(64);
function fakeStorage(initial) {
  const data = Object.assign({}, initial || {});
  return { data, getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); }, removeItem: (k) => { delete data[k]; } };
}
{
  const store = fakeStorage();
  const env = makeEnv(async () => release, async () => ({}), { localStorage: store });
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner").hidden, false);
  assert.equal(env.el("#app-update-banner-dismiss").hidden, false);
  vm.runInContext("dismissAppUpdateBanner", env)();
  assert.equal(env.el("#app-update-banner").hidden, true, "close must hide the banner");
  assert.equal(store.data["ps5aio.updateBannerDismissed"], bannerId, "close must store the update identity");
}

/* Same update shown again: the banner stays hidden. */
{
  const store = fakeStorage({ "ps5aio.updateBannerDismissed": bannerId });
  const env = makeEnv(async () => release, async () => ({}), { localStorage: store });
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner").hidden, true, "a dismissed update must stay hidden");
  assert.equal(env.el("#app-update-banner-install").hidden, true);
  assert.equal(env.el("#app-update-banner-dismiss").hidden, true);
}

/* A different version shows the banner again. */
{
  const store = fakeStorage({ "ps5aio.updateBannerDismissed": bannerId });
  const next = Object.assign({}, release, { latest: "1.15", tag: "v1.15" });
  const env = makeEnv(async () => next, async () => ({}), { localStorage: store });
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner").hidden, false, "a new version must show the banner again");
  assert.equal(env.el("#app-update-banner-text").innerHTML, "v1.15 is out - Download and restart");
  assert.equal(env.el("#app-update-banner-dismiss").hidden, false);
}

/* A newer build of the same version counts as a new update. */
{
  const store = fakeStorage({ "ps5aio.updateBannerDismissed": bannerId });
  const rebuilt = Object.assign({}, release, { current: "1.14", rebuilt: true });
  const env = makeEnv(async () => rebuilt, async () => ({}), { localStorage: store });
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(env.el("#app-update-banner").hidden, false, "a rebuilt exe must show the banner again");
}

/* While an update runs, the banner stays and the close button is hidden and off. */
{
  const store = fakeStorage();
  const seen = [];
  const env = makeEnv(async (url) => {
    if (url === "/api/app/update") return release;
    if (url === "/api/app/self-update") return { ok: true, job: { state: "restarting" } };
    if (url === "/api/config") return { version: "1.14" };
    throw new Error("Unexpected GET " + url);
  }, async () => {
    const close = env.el("#app-update-banner-dismiss");
    seen.push({ bannerHidden: env.el("#app-update-banner").hidden, closeHidden: close.hidden, closeDisabled: close.disabled });
    return { ok: true, job: { state: "downloading" } };
  }, { localStorage: store, state: { appUpdate: { current: "1.13", latest: "1.14" }, config: { auto_update_app: true } } });
  const shown = await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  assert.equal(shown.update_available, true);
  await vm.runInContext("startSelfUpdate", env)(null, { auto: true });
  assert.deepEqual(seen[0], { bannerHidden: false, closeHidden: true, closeDisabled: true });
  // startSelfUpdate returns before finishSelfUpdate on a restart loop; the close button stays off while state.selfUpdating is true.
  assert.equal(env.el("#app-update-banner").hidden, false);
  assert.equal(env.el("#app-update-banner-dismiss").hidden, true);
}

/* No localStorage: close still hides the banner and nothing throws. */
{
  const env = makeEnv(async () => release, async () => ({}));
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  vm.runInContext("dismissAppUpdateBanner", env)();
  assert.equal(env.el("#app-update-banner").hidden, true);
  vm.runInContext("renderAppUpdateBanner", env)(release);
  assert.equal(env.el("#app-update-banner").hidden, true, "the dismissal must hold without storage");
}

/* Broken localStorage (private mode): close still works. */
{
  const broken = {
    getItem: () => { throw new Error("storage off"); },
    setItem: () => { throw new Error("storage off"); },
  };
  const env = makeEnv(async () => release, async () => ({}), { localStorage: broken });
  await vm.runInContext("checkAppUpdate", env)(null, { silent: true });
  vm.runInContext("dismissAppUpdateBanner", env)();
  assert.equal(env.el("#app-update-banner").hidden, true);
}

/* Poll misses the restarting step: the old server stops, then the API says idle and the
   new version answers /api/config. The page reloads and drops the old percent. */
{
  let jobCalls = 0;
  let configCalls = 0;
  const env = makeEnv(async (url) => {
    if (url === "/api/app/self-update") {
      jobCalls += 1;
      if (jobCalls === 1) throw new Error("Failed to fetch");   // the old server stopped
      return { ok: true, job: { state: "idle", percent: 47, message: "" } };   // the new app
    }
    if (url === "/api/config") {
      configCalls += 1;
      return { version: configCalls === 1 ? "1.13" : "1.14" };
    }
    throw new Error("Unexpected GET " + url);
  }, async () => ({
    ok: true,
    job: { state: "downloading", percent: 47, total: 100, message: "Downloading PS5-AIO-Studio-v1.14.exe..." },
  }), { state: { appUpdate: { current: "1.13", latest: "1.14" } } });
  const install = env.el("#app-update-install");
  await vm.runInContext("startSelfUpdate", env)(install);
  assert.equal(env.reloads, 1, "the page must reload when the new version answers");
  assert.equal(env.el("#app-update-result").textContent, "Restarting with the new app...",
    "the page must not stay on the old download percent");
  assert.equal(env.el("#app-update-banner-note").textContent, "Restarting with the new app...");
  assert.equal(jobCalls, 1);
}

/* First poll already says idle: the new app started before the first poll. Treated as restart. */
{
  const calls = [];
  const env = makeEnv(async (url) => {
    calls.push(url);
    if (url === "/api/app/self-update") return { ok: true, job: { state: "idle", percent: 47 } };
    if (url === "/api/config") return { version: "1.14" };
    throw new Error("Unexpected GET " + url);
  }, async () => ({ ok: true, job: { state: "downloading", percent: 47, total: 100 } }), {
    state: { appUpdate: { current: "1.13", latest: "1.14" } },
  });
  await vm.runInContext("startSelfUpdate", env)(env.el("#app-update-install"));
  assert.equal(env.reloads, 1, "an idle job after the update start must count as a restart");
  assert.ok(calls.includes("/api/config"));
}

/* The update did not finish: the old version answers again. The page says so, no reload. */
{
  const env = makeEnv(async (url) => {
    if (url === "/api/app/self-update") return { ok: true, job: { state: "idle", percent: 47 } };
    if (url === "/api/config") return { version: "1.13" };
    throw new Error("Unexpected GET " + url);
  }, async () => ({ ok: true, job: { state: "downloading", percent: 47, total: 100 } }), {
    state: { appUpdate: { current: "1.13", latest: "1.14" } },
  });
  const install = env.el("#app-update-install");
  await vm.runInContext("startSelfUpdate", env)(install);
  assert.equal(env.reloads, 0, "the page must not reload while the old version answers");
  assert.ok(env.el("#app-update-result").textContent.includes("did not finish"));
  assert.ok(env.el("#app-update-result").textContent.includes("v1.13"));
  assert.equal(install.disabled, false, "the button must work again");
}

/* The old server stops and the new app answers with version 1.14: wait for it, then reload. */
{
  let configCalls = 0;
  const env = makeEnv(async (url) => {
    if (url === "/api/app/self-update") return { ok: true, job: { state: "restarting" } };
    if (url === "/api/config") {
      configCalls += 1;
      if (configCalls < 3) throw new Error("Failed to fetch");
      return { version: "1.14" };
    }
    throw new Error("Unexpected GET " + url);
  }, async () => ({ ok: true, job: { state: "downloading", percent: 100, total: 100 } }), {
    state: { appUpdate: { current: "1.13", latest: "1.14" } },
  });
  await vm.runInContext("startSelfUpdate", env)(env.el("#app-update-install"));
  assert.equal(env.reloads, 1, "the page must reload when the new version answers");
  assert.equal(configCalls, 3);
}

console.log("Self-update UI checks passed.");
