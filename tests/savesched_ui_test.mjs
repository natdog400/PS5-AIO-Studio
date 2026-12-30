// Checks the Scheduled save backup card on the Saves & Media page:
// the HTML elements, the status text, Start/Stop requests and polling.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const src = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");

for (const id of ["savesched-pill", "savesched-hours", "savesched-start", "savesched-stop", "savesched-refresh", "savesched-note"]) {
  assert.ok(html.includes('id="' + id + '"'), "Saves page needs #" + id);
}
assert.ok(html.includes("Scheduled save backup"), "Saves page needs the scheduled backup card title");
assert.ok(src.includes('"/api/saves/schedule"'), "The page must read /api/saves/schedule");
assert.ok(src.includes('"/api/saves/schedule/start"'), "The page must start the schedule");
assert.ok(src.includes('"/api/saves/schedule/stop"'), "The page must stop the schedule");

const from = src.indexOf("async function loadSavesSchedule(");
const to = src.indexOf("async function saveAction(", from);
assert.ok(from >= 0 && to > from, "Cannot find the scheduled save backup functions");
const code = src.slice(from, to);

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const fmtBytes = (n) => {
  let v = Number(n || 0);
  for (const u of ["B", "KB", "MB", "GB", "TB"]) {
    if (v < 1024 || u === "TB") return u === "B" ? Math.round(v) + " B" : v.toFixed(1) + " " + u;
    v /= 1024;
  }
  return v + " B";
};

function makeEnv(apiImpl) {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", hidden: false, disabled: false };
    }
    return elements[id];
  };
  el("#savesched-hours").value = "24";
  const toasts = [];
  const posts = [];
  const state = {
    page: "media",
    saves: { schedule: null, scheduleError: "" },
  };
  const ctx = {
    state, elements, el, toasts, posts,
    $: (sel) => el(sel),
    esc, fmtBytes, icon: () => "",
    document: { body: { contains: () => true }, activeElement: null },
    api: apiImpl || (async () => ({ ok: true, job: {} })),
    postJSON: async (url, body) => { posts.push([url, body]); return { ok: true, job: {} }; },
    toast: (msg, kind) => toasts.push({ msg, kind }),
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return ctx;
}

/* Off state: start shown, stop hidden, hours enabled, last run "No run yet". */
{
  const env = makeEnv();
  env.state.saves.schedule = {
    enabled: false, everyHours: 24, running: false, lastRun: 0, lastRunText: "", lastResult: "",
    nextRun: 0, nextRunText: "", error: "", copied: 0, files: 0, bytes: 0, saves: 0, failed: 0, message: "",
  };
  vm.runInContext("renderSavesSchedule()", env);
  assert.equal(env.el("#savesched-pill").textContent, "Off");
  assert.equal(env.el("#savesched-start").hidden, false);
  assert.equal(env.el("#savesched-stop").hidden, true);
  assert.equal(env.el("#savesched-hours").disabled, false);
  const note = env.el("#savesched-note").innerHTML;
  assert.ok(note.includes("Off: the PS5 is not backed up on a timer."));
  assert.ok(note.includes("No run yet."));
}

/* On state with a good last run and a next run. */
{
  const env = makeEnv();
  env.state.saves.schedule = {
    enabled: true, everyHours: 12, running: false, lastRun: 100, lastRunText: "2026-12-30 12:00:00", lastResult: "ok",
    nextRun: 200, nextRunText: "2026-12-31 00:00:00", error: "", copied: 3, files: 12, bytes: 2048, saves: 3, failed: 0, message: "Done.",
  };
  vm.runInContext("renderSavesSchedule()", env);
  assert.equal(env.el("#savesched-pill").textContent, "On");
  assert.equal(env.el("#savesched-start").hidden, true);
  assert.equal(env.el("#savesched-stop").hidden, false);
  assert.equal(env.el("#savesched-hours").disabled, true);
  assert.equal(env.el("#savesched-hours").value, "12");
  const note = env.el("#savesched-note").innerHTML;
  assert.ok(note.includes("On: backs up all saves every 12 hour(s). Next run: 2026-12-31 00:00:00."));
  assert.ok(note.includes("Last run: 2026-12-30 12:00:00 - Done - 3 save(s) copied, 12 file(s), 2.0 KB, 3 save(s) found."));
}

/* Running state and an error message. */
{
  const env = makeEnv();
  env.state.saves.schedule = {
    enabled: true, everyHours: 24, running: true, lastRun: 100, lastRunText: "2026-12-30 12:00:00", lastResult: "error",
    nextRun: 200, nextRunText: "", error: "The PS5 did not answer.", copied: 0, files: 0, bytes: 0, saves: 0, failed: 1,
    message: "The PS5 did not answer.",
  };
  vm.runInContext("renderSavesSchedule()", env);
  assert.equal(env.el("#savesched-pill").textContent, "Running");
  const note = env.el("#savesched-note").innerHTML;
  assert.ok(note.includes("Error: The PS5 did not answer."));
  assert.ok(note.includes("A backup is running now."));
  assert.ok(note.includes("- Failed - 0 save(s) copied"));
}

/* loadSavesSchedule reads the API, stores the job and renders it. */
{
  const env = makeEnv(async () => ({
    ok: true, job: { enabled: true, everyHours: 6, running: false, lastRunText: "", lastResult: "", error: "" },
  }));
  await vm.runInContext("loadSavesSchedule", env)(false);
  assert.equal(env.state.saves.schedule.everyHours, 6);
  assert.equal(env.el("#savesched-pill").textContent, "On");
  assert.equal(env.el("#savesched-hours").value, "6");
}

/* API error on a non-quiet load shows the error text. */
{
  const env = makeEnv(async () => { throw new Error("Not found."); });
  await vm.runInContext("loadSavesSchedule", env)(false);
  assert.equal(env.el("#savesched-note").textContent, "Not found.");
}

/* Start sends the hours and stops on bad input; Stop posts the stop route. */
{
  const env = makeEnv();
  env.el("#savesched-hours").value = "24";
  await vm.runInContext("startSavesSchedule", env)(env.el("#savesched-start"));
  assert.equal(env.posts.at(-1)[0], "/api/saves/schedule/start");
  assert.equal(env.posts.at(-1)[1].everyHours, 24);
  assert.equal(env.toasts.at(-1).kind, "ok");
  env.el("#savesched-hours").value = "0";
  const before = env.posts.length;
  await vm.runInContext("startSavesSchedule", env)(env.el("#savesched-start"));
  assert.equal(env.posts.length, before, "0 hours must not be sent");
  assert.equal(env.toasts.at(-1).kind, "err");
  await vm.runInContext("stopSavesSchedule", env)(env.el("#savesched-stop"));
  assert.equal(env.posts.at(-1)[0], "/api/saves/schedule/stop");
}

console.log("Scheduled save backup UI checks passed.");
