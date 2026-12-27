// Checks the telemetry history, playtime tracker and trophy backup UI helpers.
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

const code = block("/* ---------- telemetry history ---------- */", "async function sendFanPayload(btn)");
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const fmtBytes = (n) => (Number(n) >= 1024 ? (Number(n) / 1024).toFixed(1) + " KB" : Number(n) + " B");

function makeEnv() {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) elements[id] = { id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: false };
    return elements[id];
  };
  const toasts = [], posts = [], gets = [];
  const state = {
    telemetry: { data: null, hours: 6, busy: false, error: "" },
    playtime: { job: null, history: null, timer: null, busy: false, error: "", loaded: false },
    trophies: { scan: null, backups: [], error: "", note: "", busy: false, loaded: false },
  };
  const ctx = {
    state, elements, toasts, posts, gets, el,
    $: (sel) => el(sel),
    esc, fmtBytes, icon: () => "",
    monCard: (title, value, sub) => `<div class="mon-card">${esc(title)}|${esc(value)}|${esc(sub)}</div>`,
    confirm: () => true,
    document: { body: { contains: () => true } },
    toast: (msg, kind) => toasts.push({ msg, kind }),
    apiReplies: {}, postReplies: {}, apiError: null, postError: null,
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
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return ctx;
}

/* Telemetry: load history, stats tiles, sample, clear. */
{
  const env = makeEnv();
  env.apiReplies["/api/telemetry?hours=6"] = {
    ok: true, count: 2, samples: [
      { t: 1767000000, hottest: 52, fan: 40, cpu: 12, power: 78, fps: 60, game: "PPSA01234" },
      { t: 1767000060, hottest: 58, fan: 44, cpu: 20, power: 82, fps: null, game: "" },
    ],
    stats: { hottest: { min: 52, max: 58, avg: 55 }, fan: { min: 40, max: 44, avg: 42 }, cpu: { min: 12, max: 20, avg: 16 }, power: { min: 78, max: 82, avg: 80 } },
  };
  await vm.runInContext("loadTelemetry()", env);
  assert.equal(env.el("#tel-pill").textContent, "2");
  const statsHtml = env.el("#tel-stats").innerHTML;
  assert.ok(statsHtml.includes("Hottest temp|avg 55.0 °C|min 52.0 °C / max 58.0 °C"));
  assert.ok(statsHtml.includes("Fan|avg 42.0 %"));
  const listHtml = env.el("#tel-list").innerHTML;
  assert.ok(listHtml.includes("hottest 58.0 °C") && listHtml.includes("game PPSA01234") && listHtml.includes("60 fps"));

  env.postReplies["/api/telemetry/sample"] = { ok: true, count: 3, max: 1440, sample: { t: 1767000120, hottest: 57 } };
  env.apiReplies["/api/telemetry?hours=6"] = { ok: true, count: 3, samples: [], stats: {} };
  await vm.runInContext("sampleTelemetry", env)(env.el("#tel-sample"));
  assert.equal(env.posts.at(-1).url, "/api/telemetry/sample");
  assert.ok(env.toasts.at(-1).msg.includes("3 of 1440"));
  assert.equal(env.el("#tel-sample").disabled, false);
  assert.ok(env.el("#tel-stats").innerHTML.includes("No samples yet"));

  env.postReplies["/api/telemetry/clear"] = { ok: true, message: "Telemetry history cleared." };
  await vm.runInContext("clearTelemetry", env)(env.el("#tel-clear"));
  assert.equal(env.posts.at(-1).url, "/api/telemetry/clear");
  assert.equal(env.toasts.at(-1).msg, "Telemetry history cleared.");
}

/* Playtime: history, start, running job, stop, reset. */
{
  const env = makeEnv();
  const jobIdle = { active: false, interval: 30, game: null, tracking: false, elapsed: 0, error: "", message: "" };
  env.apiReplies["/api/playtime"] = { ok: true, job: jobIdle };
  env.apiReplies["/api/playtime/history"] = { ok: true, items: [{ key: "PPSA01234", titleId: "PPSA01234", name: "Test Game", seconds: 3720, sessions: 2, lastPlayed: "2026-12-27 10:00" }], totalSeconds: 3720, games: 1 };
  await vm.runInContext("loadPlaytime()", env);
  assert.equal(env.el("#play-pill").textContent, "Stopped");
  assert.equal(env.el("#play-total").textContent, "1 game(s), 1 h 2 min in total");
  assert.ok(env.el("#play-list").innerHTML.includes("Test Game") && env.el("#play-list").innerHTML.includes("2 session(s)"));
  assert.equal(env.el("#play-stop").hidden, true);

  env.el("#play-interval").value = "15";
  env.postReplies["/api/playtime/start"] = { ok: true, job: Object.assign({}, jobIdle, { active: true, interval: 15, tracking: true, elapsed: 90, game: { titleId: "PPSA01234", name: "Test Game" } }) };
  await vm.runInContext("startPlaytime", env)(env.el("#play-start"));
  assert.equal(JSON.stringify(env.posts.at(-1).body), JSON.stringify({ interval: 15 }));
  assert.ok(env.toasts.at(-1).msg.includes("every 15 s"));
  assert.equal(env.el("#play-pill").textContent, "Tracking");
  assert.equal(env.el("#play-stop").hidden, false);
  assert.ok(env.el("#play-note").textContent.includes("1 min 30 s"));

  env.postReplies["/api/playtime/stop"] = { ok: true, job: jobIdle };
  env.apiReplies["/api/playtime"] = { ok: true, job: jobIdle };
  env.apiReplies["/api/playtime/history"] = { ok: true, items: [{ key: "PPSA01234", titleId: "PPSA01234", name: "Test Game", seconds: 3810, sessions: 2 }], totalSeconds: 3810, games: 1 };
  await vm.runInContext("stopPlaytime", env)(env.el("#play-stop"));
  assert.equal(env.posts.at(-1).url, "/api/playtime/stop");
  assert.equal(env.el("#play-pill").textContent, "Stopped");
  assert.equal(env.el("#play-total").textContent, "1 game(s), 1 h 3 min in total");

  const resetBtn = env.el("#r1"); resetBtn.dataset = { playReset: "PPSA01234" };
  env.postReplies["/api/playtime/reset"] = { ok: true, items: 0, message: "Playtime for PPSA01234 was reset." };
  await vm.runInContext("resetPlaytime", env)(resetBtn);
  assert.equal(JSON.stringify(env.posts.at(-1).body), JSON.stringify({ key: "PPSA01234" }));
  assert.equal(env.toasts.at(-1).msg, "Playtime for PPSA01234 was reset.");

  env.apiError = "No PS5 address is set.";
  await vm.runInContext("loadPlaytime()", env);
  assert.ok(env.el("#play-note").textContent.includes("No PS5 address is set."));
}

/* Trophies: list PC backups, scan, backup all, backup one user, delete. */
{
  const env = makeEnv();
  env.apiReplies["/api/trophies"] = { ok: true, folders: [{ user: "abc123", platform: "ps5", id: "NPWR12345", files: 3, size: 2048 }] };
  await vm.runInContext("loadTrophies()", env);
  assert.equal(env.el("#trophies-pc-count").textContent, "1");
  assert.ok(env.el("#trophies-pc-list").innerHTML.includes("NPWR12345") && env.el("#trophies-pc-list").innerHTML.includes("2.0 KB"));

  env.postReplies["/api/trophies/scan"] = { ok: true, users: [{ user: "abc123", platform: "ps5", trophies: [{ id: "NPWR12345", files: 3, size: 2048 }], size: 2048 }, { user: "abc123", platform: "ps4", trophies: [], size: 0 }] };
  await vm.runInContext("scanTrophies", env)(env.el("#trophies-scan"));
  assert.ok(env.el("#trophies-note").textContent.includes("Found 1 trophy folder(s) for 2 user(s)."));
  const html = env.el("#trophies-list").innerHTML;
  assert.ok(html.includes("User abc123") && html.includes("NPWR12345 (3 files, 2.0 KB)") && html.includes('data-platform="ps4"'));

  env.postReplies["/api/trophies/backup"] = { ok: true, copied: 3, skipped: 0, failed: [], files: 3, bytes: 2048, message: "Backed up 1 trophy folder (3 files, 2.0 KB) to this PC." };
  const oneBtn = env.el("#tb1"); oneBtn.dataset = { user: "abc123", platform: "ps5" };
  await vm.runInContext("backupTrophies", env)(oneBtn, "abc123", "ps5");
  assert.equal(JSON.stringify(env.posts.at(-1).body), JSON.stringify({ user: "abc123", platform: "ps5" }));
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.el("#trophies-note").textContent, "Backed up 1 trophy folder (3 files, 2.0 KB) to this PC.");

  env.postReplies["/api/trophies/backup"] = { ok: true, copied: 0, skipped: 3, failed: [{ user: "u", platform: "ps5", id: "X", file: "a.dat", error: "FTP error" }], message: "Backed up 0 trophy folders." };
  await vm.runInContext("backupTrophies", env)(env.el("#trophies-backup"), "", "");
  assert.equal(JSON.stringify(env.posts.at(-1).body), JSON.stringify({ user: "", platform: "" }));
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.ok(env.el("#trophies-note").textContent.includes("FTP error"));

  const delBtn = env.el("#td1"); delBtn.dataset = { user: "abc123", platform: "ps5", id: "NPWR12345" };
  env.postReplies["/api/trophies/delete"] = { ok: true, message: "Deleted the trophy backup NPWR12345 from this PC." };
  await vm.runInContext("deleteTrophyBackup", env)(delBtn);
  assert.equal(JSON.stringify(env.posts.at(-1).body), JSON.stringify({ user: "abc123", platform: "ps5", id: "NPWR12345" }));
  assert.equal(env.toasts.at(-1).msg, "Deleted the trophy backup NPWR12345 from this PC.");
}

/* Duration formatting. */
{
  const env = makeEnv();
  const fmt = vm.runInContext("fmtDuration", env);
  assert.equal(fmt(45), "45 s");
  assert.equal(fmt(90), "1 min 30 s");
  assert.equal(fmt(3720), "1 h 2 min");
  assert.equal(fmt(0), "0 s");
}

console.log("Telemetry history, playtime tracker and trophy backup UI checks passed.");
