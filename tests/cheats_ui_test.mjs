// Checks the Cheats page logic in web/app.js: version matching for the running
// game, the cheat library search and picked files, the send request, the
// "What's inside" panel, the PS5 cheat folder list and Remove.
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

const cheatsSrc = block("/* ---------- cheats ---------- */", "/* ---------- routing and events ---------- */");

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";

const INDEX = [
  { source: "etahen", sourceName: "etaHEN", format: "json", file: "PPSA01284_03.000.005.json", titleId: "PPSA01284", version: "03.000.005", extra: "", game: "Returnal" },
  { source: "onionhen", sourceName: "OnionHEN", format: "json", file: "PPSA01284_02.000.000_abc12345.json", titleId: "PPSA01284", version: "02.000.000", extra: "abc12345", game: "Returnal" },
  { source: "goldhen", sourceName: "GoldHEN", format: "shn", file: "CUSA09999_01.20.shn", titleId: "CUSA09999", version: "01.20", extra: "", game: "Gold Game" },
];
const SOURCES = [
  { id: "etahen", name: "etaHEN" },
  { id: "goldhen", name: "GoldHEN" },
  { id: "onionhen", name: "OnionHEN" },
];
const CTX = {
  ok: true,
  hen: { id: "nexhen", label: "nexHEN", how: "process", root: "/data/nexHEN/cheats" },
  titles: [
    { titleId: "PPSA01284", title: "Returnal", version: "03.000.005", isPs4: false, isRunning: true },
    { titleId: "PPSA09999", title: "No Cheats Game", version: "01.000.000", isPs4: false, isRunning: false },
  ],
  running: [{ titleId: "PPSA01284", title: "Returnal", version: "03.000.005" }],
  dumperOnline: true,
  notes: [],
  steps: ["If the game for PPSA01284 is already running, close it and start it again.", "Open the nexHEN Toolbox and pick Cheats."],
};

function makeEnv() {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: false, title: "" };
    }
    return elements[id];
  };
  const toasts = [];
  const posts = [];
  const gets = [];
  const state = {
    cheats: {
      index: [], sources: [], loaded: false, loadingIndex: false, indexError: "", time: 0, stale: false, errors: [],
      source: "all", q: "", limit: 40, pick: "",
      ctx: null, ctxLoaded: false, ctxError: "", game: "", force: false, busy: false, sent: null,
      ps5: null, ps5Loading: false, ps5Error: "", ps5q: "",
    },
  };
  const ctx = {
    state, elements, el, toasts, posts, gets,
    $: (sel) => el(sel),
    esc, icon,
    fmtBytes: (n) => n + " B",
    encodeURIComponent,
    confirm: () => ctx.confirmValue !== false,
    confirmValue: true,
    toast: (msg, kind) => toasts.push({ msg, kind }),
    postJSON: async (url, body) => {
      posts.push([url, body]);
      if (ctx.postError) throw new Error(ctx.postError);
      return ctx.postReply;
    },
    api: async (url) => {
      gets.push(url);
      if (ctx.apiError && url.startsWith(ctx.apiError.url)) throw new Error(ctx.apiError.message);
      for (const prefix of Object.keys(ctx.apiReplies || {})) {
        if (url.startsWith(prefix)) return ctx.apiReplies[prefix];
      }
      throw new Error("Unexpected GET " + url);
    },
    apiReplies: {},
    postReply: null,
    postError: "",
  };
  vm.createContext(ctx);
  vm.runInContext(cheatsSrc, ctx);
  return ctx;
}

function loadedEnv(ctx) {
  const env = ctx || makeEnv();
  Object.assign(env.state.cheats, {
    index: INDEX, sources: SOURCES, loaded: true, time: 1766600000, ctx: CTX, ctxLoaded: true, game: "PPSA01284",
  });
  return env;
}

function fakeButton(source, format, file) {
  return { dataset: { cheatSource: source, cheatFormat: format, cheatFile: file }, disabled: false };
}

/* Version matching must follow the server and nexHEN: numeric parts must match. */
{
  const env = makeEnv();
  const cases = [
    ["03.000.005", "3.000.005", "match"],
    ["03.000.005", "03.000.005", "match"],
    ["03.000.005", "02.000.000", "other"],
    ["01.004", "01.004.000", "other"],
    ["", "03.000.005", "any"],
    ["03.000.005", "", "unknown"],
  ];
  for (const [a, b, want] of cases) {
    const got = vm.runInContext("cheatVersionState", env)(a, b);
    assert.equal(got, want, a + " vs " + b);
  }
}

/* Running game: only the matching-version file shows, and its Send button is on. */
{
  const env = loadedEnv();
  vm.runInContext("renderCheatsHen()", env);
  assert.ok(env.el("#cheats-hen").innerHTML.includes("nexHEN runs on the PS5"));
  assert.ok(env.el("#cheats-hen").innerHTML.includes("Running: Returnal (PPSA01284) 03.000.005"));
  assert.ok(env.el("#cheats-hen").innerHTML.includes("/data/nexHEN/cheats"));

  vm.runInContext("renderCheatsMatches()", env);
  const html = env.el("#cheats-matches").innerHTML;
  assert.ok(html.includes("installed version 03.000.005"), "Matches must show the installed version");
  assert.ok(html.includes("1 matching file, 1 for other versions"));
  assert.ok(html.includes('data-cheat-file="PPSA01284_03.000.005.json"'), "The matching file must be listed");
  assert.ok(html.includes('<button class="btn btn-primary btn-sm" type="button" data-cheat-send="1" data-cheat-source="etahen" data-cheat-format="json" data-cheat-file="PPSA01284_03.000.005.json">'), "Matching Send button must be on");
  assert.ok(!html.includes('data-cheat-file="PPSA01284_02.000.000_abc12345.json"'), "Other-version file must be hidden");
  assert.ok(html.includes("1 file is for other game versions and hidden"));
  assert.ok(!html.includes('<div class="notice warn"'), "No version warning when a match exists");

  env.state.cheats.force = true;
  vm.runInContext("renderCheatsMatches()", env);
  const forced = env.el("#cheats-matches").innerHTML;
  assert.ok(forced.includes("Other versions (only send these if you are sure):"));
  assert.ok(forced.includes('data-cheat-file="PPSA01284_02.000.000_abc12345.json"'), "Force shows other-version files");
  assert.ok(!forced.includes('data-cheat-file="PPSA01284_02.000.000_abc12345.json" disabled'), "Force turns the other-version Send button on");

  env.state.cheats.sent = { message: "Sent 1 cheat file for Returnal (PPSA01284 03.000.005) to /data/nexHEN/cheats on the PS5.", hen: { label: "nexHEN" }, steps: ["Step sent one", "Step sent two"] };
  vm.runInContext("renderCheatsMatches()", env);
  assert.ok(env.el("#cheats-result-note").innerHTML.includes("Sent 1 cheat file for Returnal"));
  assert.ok(env.el("#cheats-result-note").innerHTML.includes("Turn the cheat on in nexHEN on the PS5"));
  vm.runInContext("renderCheatsSteps()", env);
  const steps = env.el("#cheats-steps").innerHTML;
  assert.ok(steps.includes("How to turn the cheats on in the PS5 menu"));
  assert.ok(steps.includes("1. Step sent one"));
  assert.ok(steps.includes("2. Step sent two"));
}

/* No matching version: warn and hide the other versions until force is on. */
{
  const env = loadedEnv();
  env.state.cheats.game = "PPSA09999";
  vm.runInContext("renderCheatsMatches()", env);
  assert.ok(env.el("#cheats-matches").innerHTML.includes("No cheat files for PPSA09999"));
  env.state.cheats.index = INDEX.concat([{ source: "etahen", sourceName: "etaHEN", format: "json", file: "PPSA09999_09.000.000.json", titleId: "PPSA09999", version: "09.000.000", extra: "", game: "No Cheats Game" }]);
  vm.runInContext("renderCheatsMatches()", env);
  const html = env.el("#cheats-matches").innerHTML;
  assert.ok(html.includes("No cheat file matches version 01.000.000"));
  assert.ok(html.includes("1 matching file") === false);
  assert.ok(html.includes("0 matching files, 1 for other versions"));
  assert.ok(!html.includes('data-cheat-file="PPSA09999_09.000.000.json"'));
}

/* No HEN: Send buttons are off and say why. */
{
  const env = loadedEnv();
  env.state.cheats.ctx = Object.assign({}, CTX, { hen: { id: "", label: "", how: "", root: "" } });
  vm.runInContext("renderCheatsMatches()", env);
  const html = env.el("#cheats-matches").innerHTML;
  assert.ok(html.includes('data-cheat-file="PPSA01284_03.000.005.json" disabled title="No known HEN is running on the PS5."'));
  vm.runInContext("renderCheatsHen()", env);
  assert.ok(env.el("#cheats-hen").innerHTML.includes("No known HEN seen"));
}

/* Library: source chips with counts, search by name or title ID, Show files. */
{
  const env = loadedEnv();
  vm.runInContext("renderCheatsLibrary()", env);
  assert.equal(env.el("#cheats-count").textContent, "3 files");
  const chips = env.el("#cheats-sources").innerHTML;
  assert.ok(chips.includes('data-cheat-filter="all"'), "All sources chip");
  assert.ok(chips.includes('data-cheat-filter="etahen"') && chips.includes("etaHEN<small>1</small>"));
  assert.ok(chips.includes('data-cheat-filter="onionhen"'), "OnionHEN chip");
  assert.ok(!chips.includes("data-cheat-source="), "Filter chips must not use the row file attribute data-cheat-source");
  const all = env.el("#cheats-results").innerHTML;
  assert.ok(all.includes("Returnal") && all.includes("Gold Game") && all.includes(">PS5<") && all.includes(">PS4<"));
  assert.ok(all.includes("2 games found"));

  env.state.cheats.q = "returnal";
  env.state.cheats.source = "onionhen";
  vm.runInContext("renderCheatsLibrary()", env);
  const filtered = env.el("#cheats-results").innerHTML;
  assert.ok(filtered.includes("Returnal"));
  assert.ok(!filtered.includes("Gold Game"), "Source and search filters must apply");
  assert.ok(filtered.includes("1 game found for this search"));

  env.state.cheats.source = "etahen";
  env.state.cheats.pick = "PPSA01284";
  vm.runInContext("renderCheatsLibrary()", env);
  const picked = env.el("#cheats-picked").innerHTML;
  assert.ok(picked.includes("Cheat files for Returnal (PPSA01284) - installed version 03.000.005"));
  assert.ok(picked.includes('data-cheat-file="PPSA01284_03.000.005.json"'));
  assert.ok(picked.includes("other version"));

  env.state.cheats.q = "";
  env.state.cheats.source = "all";
  env.state.cheats.pick = "CUSA09999";
  vm.runInContext("renderCheatsLibrary()", env);
  const otherGame = env.el("#cheats-picked").innerHTML;
  assert.ok(otherGame.includes("not installed on the PS5, or version unknown"));
  assert.ok(otherGame.includes('data-cheat-file="CUSA09999_01.20.shn" disabled'), "A library file for a game that is not selected must be off");
  assert.ok(otherGame.includes("This file is for another game version"));

  env.state.cheats.force = true;
  vm.runInContext("renderCheatsLibrary()", env);
  assert.ok(!env.el("#cheats-picked").innerHTML.includes('data-cheat-file="CUSA09999_01.20.shn" disabled'), "Force turns the library Send button on");
}

/* Index error: clear message instead of an empty library. */
{
  const env = makeEnv();
  env.state.cheats.loaded = true;
  env.state.cheats.indexError = "Could not reach the cheat lists on GitHub.";
  vm.runInContext("renderCheatsLibrary()", env);
  assert.ok(env.el("#cheats-results").innerHTML.includes("The cheat list is not loaded."));
  vm.runInContext("renderCheatsMatches()", env);
  assert.ok(env.el("#cheats-matches").innerHTML.includes("The cheat list is not loaded."));
}

/* Send: posts the file with the selected game and installed version, shows the result. */
{
  const env = loadedEnv();
  env.postReply = { ok: true, message: "Sent 1 cheat file for Returnal (PPSA01284 03.000.005) to /data/nexHEN/cheats on the PS5.", hen: { id: "nexhen", label: "nexHEN", root: "/data/nexHEN/cheats" }, steps: ["Sent step one", "Sent step two"] };
  env.apiReplies["/api/cheats/ps5"] = {
    ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "",
    files: [{ path: "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json", name: "PPSA01284_03.000.005.json", size: 2048, modified: "2026-12-25 10:00" }],
  };
  const btn = fakeButton("etahen", "json", "PPSA01284_03.000.005.json");
  await vm.runInContext("sendCheat", env)(btn);
  assert.equal(env.posts.length, 1, "One request per press");
  assert.equal(env.posts[0][0], "/api/cheats/send");
  assert.equal(JSON.stringify(env.posts[0][1].files), JSON.stringify([{ source: "etahen", format: "json", file: "PPSA01284_03.000.005.json" }]));
  assert.equal(env.posts[0][1].titleId, "PPSA01284");
  assert.equal(env.posts[0][1].version, "03.000.005");
  assert.equal(env.posts[0][1].force, false);
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.toasts.at(-1).msg.startsWith("Sent 1 cheat file for Returnal"));
  assert.equal(env.state.cheats.sent.hen.label, "nexHEN");
  assert.equal(env.state.cheats.busy, false);
  assert.ok(env.el("#cheats-result-note").innerHTML.includes("Sent 1 cheat file for Returnal"));
  assert.ok(env.el("#cheats-steps").innerHTML.includes("1. Sent step one"));
  const ps5 = env.el("#cheats-ps5").innerHTML;
  assert.ok(ps5.includes("PPSA01284_03.000.005.json") && ps5.includes("/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json") && ps5.includes("2048 B"));
  assert.ok(ps5.includes('data-cheat-del="/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json"'));
  assert.ok(env.el("#cheats-ps5-note").textContent.includes("Folder: /data/nexHEN/cheats"));
}

/* Send error: toast shows the server message, no result note, button comes back. */
{
  const env = loadedEnv();
  env.postError = "PPSA01284_03.000.005.json is for game version 03.000.005, but the installed version is 01.000.000. Pick a file for the installed version, or tick Show and allow other versions.";
  await vm.runInContext("sendCheat", env)(fakeButton("etahen", "json", "PPSA01284_03.000.005.json"));
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.ok(env.toasts.at(-1).msg.includes("tick Show and allow other versions"));
  assert.equal(env.state.cheats.sent, null);
  assert.equal(env.state.cheats.busy, false);
  assert.equal(env.el("#cheats-result-note").innerHTML, "");
}

/* Unknown file is refused before any request. */
{
  const env = loadedEnv();
  await vm.runInContext("sendCheat", env)(fakeButton("etahen", "json", "PPSA99999_01.000.000.json"));
  assert.equal(env.posts.length, 0);
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.ok(env.toasts.at(-1).msg.includes("not in the loaded list"));
}

/* "What's inside": shows cheat names and descriptions; MC4 shows the locked note. */
{
  const env = loadedEnv();
  env.apiReplies["/api/cheats/info"] = {
    ok: true,
    info: {
      locked: false, game: "Returnal", titleId: "PPSA01284", version: "03.000.005", process: "eboot.bin",
      sourceName: "etaHEN", credits: ["Someone"],
      mods: [{ name: "Infinite Health", description: "Never lose health" }, { name: "Max Money", description: "" }],
    },
  };
  await vm.runInContext("showCheatInfo", env)(fakeButton("etahen", "json", "PPSA01284_03.000.005.json"));
  assert.equal(env.el("#preview-modal").hidden, false);
  assert.equal(env.el("#preview-title").textContent, "PPSA01284_03.000.005.json");
  const body = env.el("#preview-body").innerHTML;
  assert.ok(body.includes("<b>Returnal</b> (PPSA01284)"));
  assert.ok(body.includes("Infinite Health") && body.includes("Never lose health") && body.includes("Max Money"));
  assert.ok(body.includes("Credits: Someone"));
  assert.ok(body.includes("2 cheats in this file"));
  assert.ok(env.gets.at(-1).startsWith("/api/cheats/info?source=etahen&format=json&file=PPSA01284_03.000.005.json"));

  env.apiReplies["/api/cheats/info"] = { ok: true, info: { locked: true, game: "MC4 Game", message: "MC4 cheat files are encrypted, so the cheat names cannot be read on this PC." } };
  await vm.runInContext("showCheatInfo", env)(fakeButton("etahen", "mc4", "CUSA05555_01.05.mc4"));
  assert.ok(env.el("#preview-body").innerHTML.includes("MC4 cheat files are encrypted"));

  env.apiReplies["/api/cheats/info"] = null;
  env.apiError = { url: "/api/cheats/info", message: "Cannot download CUSA05555_01.05.mc4 from GitHub." };
  await vm.runInContext("showCheatInfo", env)(fakeButton("etahen", "mc4", "CUSA05555_01.05.mc4"));
  assert.ok(env.el("#preview-body").innerHTML.includes("Cannot read the cheat file."));
  assert.ok(env.el("#preview-body").innerHTML.includes("Cannot download CUSA05555_01.05.mc4 from GitHub."));
}

/* PS5 cheat folder: empty state, list with Remove, Remove posts the path and refreshes. */
{
  const env = loadedEnv();
  env.apiReplies["/api/cheats/ps5"] = { ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "", files: [] };
  await vm.runInContext("loadCheatsPs5", env)();
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("No cheat files yet"));
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("/data/nexHEN/cheats"));

  env.apiReplies["/api/cheats/ps5"] = {
    ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "",
    files: [{ path: "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json", name: "PPSA01284_03.000.005.json", size: 10, modified: "" }],
  };
  await vm.runInContext("loadCheatsPs5", env)();
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("PPSA01284_03.000.005.json"));

  env.postReply = { ok: true, message: "Removed PPSA01284_03.000.005.json from the PS5 cheats folder. A copy stays on this PC in data/backups/cheats." };
  env.apiReplies["/api/cheats/ps5"] = { ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "", files: [] };
  const delBtn = { dataset: { cheatDel: "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json" }, disabled: false };
  await vm.runInContext("removeCheatFile", env)(delBtn);
  assert.equal(env.posts.at(-1)[0], "/api/cheats/delete");
  assert.equal(JSON.stringify(env.posts.at(-1)[1]), JSON.stringify({ path: "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json" }));
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.toasts.at(-1).msg.startsWith("Removed PPSA01284_03.000.005.json"));
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("No cheat files yet"));

  const before = env.posts.length;
  env.confirmValue = false;
  const keepBtn = { dataset: { cheatDel: "/data/nexHEN/cheats/etaHEN/PPSA01284_03.000.005.json" }, disabled: false };
  await vm.runInContext("removeCheatFile", env)(keepBtn);
  assert.equal(env.posts.length, before, "Cancel must send nothing");
  assert.equal(keepBtn.disabled, false);
}

/* PS5 folder with many files: filter, 200-row cap and truncation note. */
{
  const env = loadedEnv();
  const many = Array.from({ length: 250 }, (_, i) => ({
    path: "/data/nexHEN/cheats/CUSA00001_01.00_" + String(i).padStart(3, "0") + ".json",
    name: "CUSA00001_01.00_" + String(i).padStart(3, "0") + ".json", size: 100, modified: "",
  }));
  env.state.cheats.ps5 = { ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "", files: many, total: 5000, truncated: true };
  vm.runInContext("renderCheatsPs5()", env);
  const html = env.el("#cheats-ps5").innerHTML;
  assert.ok(html.includes("CUSA00001_01.00_000.json") && html.includes("CUSA00001_01.00_199.json"));
  assert.ok(!html.includes("CUSA00001_01.00_200.json"), "Only 200 rows render");
  const note = env.el("#cheats-ps5-note").textContent;
  assert.ok(note.includes("Showing the first 250 of 5,000 files on the PS5"));
  assert.ok(note.includes("Showing the first 200 of 250 files."));

  env.state.cheats.ps5 = { ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "", files: many.slice(0, 3), total: 3, truncated: false };
  env.state.cheats.ps5q = "001.json";
  vm.runInContext("renderCheatsPs5()", env);
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("_001.json"));
  assert.ok(!env.el("#cheats-ps5").innerHTML.includes("_000.json"));
  assert.ok(env.el("#cheats-ps5-note").textContent.includes("1 of 3 files match."));
  env.state.cheats.ps5q = "zzz";
  vm.runInContext("renderCheatsPs5()", env);
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("No cheat file matches"));
}

/* Page load: index + context together, the running game is picked automatically. */
{
  const env = makeEnv();
  env.apiReplies["/api/cheats/index"] = { ok: true, entries: INDEX, sources: SOURCES, time: 1766600000, cached: false, stale: false, errors: [] };
  env.apiReplies["/api/cheats/context"] = CTX;
  env.apiReplies["/api/cheats/ps5"] = { ok: true, hen: CTX.hen, root: "/data/nexHEN/cheats", error: "", files: [] };
  await vm.runInContext("loadCheats", env)();
  assert.equal(env.state.cheats.loaded, true);
  assert.equal(env.state.cheats.index.length, 3);
  assert.equal(env.state.cheats.game, "PPSA01284", "The running game is picked");
  assert.equal(env.el("#cheats-game-select").value, "PPSA01284");
  assert.ok(env.el("#cheats-index-note").textContent.includes("List from"));
  assert.ok(env.el("#cheats-matches").innerHTML.includes("installed version 03.000.005"));
  assert.ok(env.el("#cheats-steps").innerHTML.includes("1. If the game for PPSA01284 is already running"));
  assert.ok(env.gets.some((url) => url === "/api/cheats/index"));
  assert.ok(env.gets.some((url) => url === "/api/cheats/context"));
  assert.ok(env.gets.some((url) => url === "/api/cheats/ps5"));
}

/* Refresh list asks for fresh data and reports the result count. */
{
  const env = makeEnv();
  env.apiReplies["/api/cheats/index?refresh=1"] = { ok: true, entries: INDEX, sources: SOURCES, time: 1766600000, cached: false, stale: false, errors: ["etaHEN shn list: GitHub answered HTTP 500."] };
  await vm.runInContext("loadCheatsIndex", env)(true);
  assert.ok(env.gets.includes("/api/cheats/index?refresh=1"));
  assert.equal(env.state.cheats.loaded, true);
  assert.equal(env.state.cheats.errors.length, 1);
  assert.ok(env.el("#cheats-index-note").textContent.includes("Some lists did not load: etaHEN shn list"));
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.toasts.at(-1).msg.startsWith("Loaded 3 cheat files"));
  assert.equal(env.el("#cheats-refresh").disabled, false);
}

/* Context error: shown instead of the HEN chips. */
{
  const env = makeEnv();
  env.apiError = { url: "/api/cheats/context", message: "PS5 FTP error: timed out" };
  env.apiReplies["/api/cheats/ps5"] = { ok: true, hen: { id: "", label: "", root: "" }, root: "", error: "No known HEN was found on the PS5.", files: [] };
  await vm.runInContext("loadCheatsContext", env)();
  assert.ok(env.el("#cheats-now").textContent.includes("PS5 FTP error: timed out"));
  assert.ok(env.el("#cheats-ps5").innerHTML.includes("No known HEN was found on the PS5."));

  env.state.cheats.ctx = CTX;
  env.state.cheats.ctxError = "PS5 FTP error: timed out";
  vm.runInContext("renderCheatsHen()", env);
  assert.ok(env.el("#cheats-now").innerHTML.includes("PS5 check failed: PS5 FTP error: timed out"));
}

console.log("cheats UI tests passed");
