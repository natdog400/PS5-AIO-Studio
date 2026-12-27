// Checks the new UI helpers: Find FTP port, etaHEN/OnionHEN snapshots, Back up all saves,
// and the live cheat card (status, load, turn on/off, turn off all).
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

const ftpSrc = block("async function findFtpPort()", "async function findPs5()");
const snapSrc = block("function renderHenOtherSnaps(hid)", "function renderHenOther()");
const bulkSrc = block("function renderSaveBulk()", "function renderSavesJob()");
const liveSrc = block("/* ---------- live cheats (ps5debug-NG) ---------- */", "function renderCheats()");
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";
const fmtBytes = (n) => String(n) + " B";

function makeEnv(extra = {}) {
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
    cheats: { game: "PPSA01234", index: [], mods: [] },
    live: { status: null, error: "", busy: false, file: "", mods: [], result: "" },
    saves: { bulk: null, bulkNotified: 0, job: {}, data: null },
    hen: { otherSnaps: [], otherSnapsError: "", tab: "etahen", other: { id: "etahen", loading: false, data: null, error: "", plugins: null, pluginsError: "", busy: false } },
  };
  const ctx = {
    state, elements, el, toasts, posts, gets,
    $: (sel) => el(sel),
    $$: () => [],
    esc, icon, fmtBytes,
    confirm: () => true,
    document: { body: { contains: () => true } },
    toast: (msg, kind) => toasts.push({ msg, kind }),
    loadHenOther: async () => {},
    otherHenId: () => state.hen.tab === "etahen" || state.hen.tab === "onionhen" ? state.hen.tab : "",
    otherHenLabel: (id) => (id === "etahen" ? "etaHEN" : "OnionHEN"),
    loadSaves: async () => {},
    fillCheatGameSelect: () => {},
    renderCheatsHen: () => {},
    renderCheatsMatches: () => {},
    renderCheatsSteps: () => {},
    renderCheatsLibrary: () => {},
    renderCheatsPs5: () => {},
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
    ...extra,
  };
  vm.createContext(ctx);
  vm.runInContext(ftpSrc + "\n" + snapSrc + "\n" + bulkSrc + "\n" + liveSrc, ctx);
  return ctx;
}

/* Find FTP port fills the port field and shows the message. */
{
  const env = makeEnv();
  env.postReplies["/api/ftp/find"] = { ok: true, found: true, port: 1337, tried: [{ port: 2121, ok: false, error: "closed" }, { port: 1337, ok: true, error: "" }], message: "FTP answered on port 1337 (etaHEN / OnionHEN FTP plugin default)." };
  await vm.runInContext("findFtpPort()", env);
  assert.equal(env.posts.at(-1).url, "/api/ftp/find");
  assert.equal(env.el("#set-ftp-port").value, 1337);
  assert.ok(env.el("#find-ftp-note").textContent.includes("1337") && env.el("#find-ftp-note").textContent.includes("Save and test"));
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.el("#find-ftp-port").disabled, false);

  env.postReplies["/api/ftp/find"] = { ok: true, found: false, port: 0, tried: [], message: "No FTP port answered." };
  await vm.runInContext("findFtpPort()", env);
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(env.el("#set-ftp-port").value, 1337);
}

/* Other-HEN snapshots render, save and restore with the hen field. */
{
  const env = makeEnv();
  env.state.hen.otherSnaps = [{ id: "20261227-120000", time: "2026-12-27 12:00", note: "", files: { "config.ini": {} } }];
  vm.runInContext("renderHenOtherSnaps('etahen')", env);
  const html = env.el("#hen-other-snapshots").innerHTML;
  assert.ok(html.includes("20261227-120000") && html.includes("data-othersnap-restore") && html.includes("data-othersnap-delete"));
  env.postReplies["/api/hen/snapshots/save"] = { ok: true, snapshot: { id: "20261227-120001" } };
  await vm.runInContext("saveOtherSnap()", env);
  assert.equal(env.posts.at(-1).url, "/api/hen/snapshots/save");
  assert.equal(env.posts.at(-1).body.hen, "etahen");
  assert.equal(env.toasts.at(-1).kind, "ok");
  const btn = env.el("#x"); btn.dataset = { othersnapRestore: "20261227-120000" };
  env.postReplies["/api/hen/snapshots/restore"] = { ok: true, restored: ["config.ini"], before: "" };
  await vm.runInContext("restoreOtherSnap", env)(btn);
  assert.equal(env.posts.at(-1).body.hen, "etahen");
  assert.ok(env.toasts.at(-1).msg.includes("no config file before"));
  const delBtn = env.el("#y"); delBtn.dataset = { othersnapDelete: "20261227-120000" };
  env.postReplies["/api/hen/snapshots/delete"] = { ok: true };
  await vm.runInContext("deleteOtherSnap", env)(delBtn);
  assert.equal(env.posts.at(-1).body.hen, "etahen");
}

/* Back up all saves: start, progress note, finish toast, cancel button. */
{
  const env = makeEnv();
  env.postReplies["/api/saves/bulk/start"] = { ok: true, job: { active: true, state: "running", total: 3, done: 0, skipped: 0, failed: [], current: { user: "u1", platform: "ps5", titleId: "PPSA01234" }, filesTotal: 5, filesDone: 0, bytesDone: 0, bytesTotal: 1000, message: "" } };
  await vm.runInContext("startSaveBulk", env)(false, env.el("#saves-bulk-start"));
  assert.equal(env.posts.at(-1).url, "/api/saves/bulk/start");
  assert.equal(env.posts.at(-1).body.refresh, false);
  assert.equal(env.state.saves.bulk.active, true);
  assert.equal(env.el("#saves-bulk-cancel").hidden, false);
  assert.ok(env.el("#saves-bulk-note").innerHTML.includes("PPSA01234"));

  env.apiReplies["/api/saves/bulk/job"] = { ok: true, job: { active: false, state: "done", total: 3, done: 2, skipped: 1, failed: [{ titleId: "PPSA09999", platform: "ps4", error: "FTP error" }], finished: 111, message: "Saved 2 save(s) to this PC." } };
  await vm.runInContext("refreshSaveBulk()", env);
  assert.equal(env.state.saves.bulk.state, "done");
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.el("#saves-bulk-note").innerHTML.includes("PPSA09999"));
  assert.equal(env.el("#saves-bulk-cancel").hidden, true);

  env.postReplies["/api/saves/bulk/cancel"] = { ok: true, job: { active: false, state: "cancelled" }, message: "Stopping the backup..." };
  await vm.runInContext("cancelSaveBulk", env)(env.el("#saves-bulk-cancel"));
  assert.equal(env.posts.at(-1).url, "/api/saves/bulk/cancel");
}

/* Live cheats: status, file picker, load preview, turn on, turn off all. */
{
  const env = makeEnv();
  env.state.cheats.index = [
    { source: "etahen", sourceName: "etaHEN", format: "json", file: "PPSA01234_01.json", titleId: "PPSA01234" },
    { source: "goldhen", sourceName: "GoldHEN", format: "mc4", file: "PPSA01234_01.mc4", titleId: "PPSA01234" },
    { source: "onionhen", sourceName: "OnionHEN", format: "shn", file: "PPSA01234_01.shn", titleId: "PPSA01234" },
  ];
  env.apiReplies["/api/livecheats/status"] = { ok: true, debugger: { protocol: "1.3", firmware_text: "13.40", branding: "ps5debug-NG v1.3.4" }, game: { pid: 123, name: "eboot.bin", titleId: "PPSA01234" }, running: true, message: "ps5debug-NG is on and a game is running (PPSA01234, pid 123)." };
  await vm.runInContext("loadLiveStatus", env)(false);
  assert.equal(env.el("#live-tag").textContent, "Game running");
  assert.ok(env.el("#live-note").textContent.includes("ps5debug-NG"));
  const selHtml = env.el("#live-file").innerHTML;
  assert.ok(selHtml.includes("PPSA01234_01.json") && selHtml.includes("PPSA01234_01.shn"));
  assert.ok(!selHtml.includes("mc4"));

  env.postReplies["/api/livecheats/preview"] = { ok: true, format: "json", file: "PPSA01234_01.json", name: "Test Game", process: "eboot.bin", mods: [{ index: 0, name: "Infinite Health", description: "Health stays full", steps: 1 }, { index: 1, name: "Money", description: "", steps: 1 }] };
  env.el("#live-file").value = "etahen|json|PPSA01234_01.json";
  await vm.runInContext("loadLiveCheats", env)(env.el("#live-load"));
  assert.equal(env.posts.at(-1).url, "/api/livecheats/preview");
  assert.equal(env.state.live.mods.length, 2);
  assert.ok(env.el("#live-mods").innerHTML.includes("Infinite Health") && env.el("#live-mods").innerHTML.includes("Turn on"));
  assert.equal(env.el("#live-off").disabled, true);

  env.postReplies["/api/livecheats/apply"] = { ok: true, message: "Turned on 1 cheat for PPSA01234 (eboot.bin, pid 123).", mods: [{ index: 0, name: "Infinite Health", description: "Health stays full", steps: 1, on: true }, { index: 1, name: "Money", description: "", steps: 1, on: false }], skipped: [], applied: [{ mod: 0, name: "Infinite Health", writes: 1 }] };
  const btn = env.el("#live-mod-0"); btn.dataset = { liveMod: "0" };
  await vm.runInContext("toggleLiveMod", env)(btn);
  assert.equal(env.posts.at(-1).url, "/api/livecheats/apply");
  assert.equal(env.posts.at(-1).body.mods[0], 0);
  assert.equal(env.posts.at(-1).body.enable, true);
  assert.equal(env.posts.at(-1).body.titleId, "PPSA01234");
  assert.equal(env.state.live.mods[0].on, true);
  assert.equal(env.el("#live-off").disabled, false);
  assert.ok(env.el("#live-mods").innerHTML.includes("Turn off"));

  env.postReplies["/api/livecheats/off"] = { ok: true, message: "Turned off 1 cheat for PPSA01234.", skipped: [], applied: [{ mod: 0, name: "Infinite Health", writes: 1 }] };
  await vm.runInContext("turnOffAllLive", env)(env.el("#live-off"));
  assert.equal(env.posts.at(-1).url, "/api/livecheats/off");
  assert.equal(env.state.live.mods[0].on, false);
  assert.ok(env.el("#live-result").innerHTML.includes("Turned off 1 cheat"));
}

/* Live cheats: debugger off shows the message and keeps the card usable. */
{
  const env = makeEnv();
  env.apiError = "ps5debug-NG did not answer on port 744.";
  await vm.runInContext("loadLiveStatus", env)(true, env.el("#live-check"));
  assert.equal(env.el("#live-tag").textContent, "ps5debug-NG not ready");
  assert.ok(env.el("#live-note").textContent.includes("port 744"));
  assert.equal(env.toasts.at(-1).kind, "err");
}

console.log("FTP port, HEN snapshots, bulk saves and live cheats UI checks passed.");
