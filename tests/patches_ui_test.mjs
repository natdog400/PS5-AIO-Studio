// Checks the Game patches (XML) cards on the Cheats page: index, game picker,
// version badges, send, PS5 patch file list, remove and refresh.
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

const cheatVerSrc = block("function cheatVersionState(", "function cheatRow(");
const patchesSrc = block("/* ---------- game patches (XML) ---------- */", "/* ---------- routing and events ---------- */");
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
    patches: {
      index: [], sources: [], loaded: false, loadingIndex: false, indexError: "", time: 0, stale: false, errors: [],
      ctx: null, ctxLoaded: false, ctxError: "", game: "", target: "auto", busy: false, sent: null,
      ps5: null, ps5Loading: false, ps5Error: "",
    },
  };
  const ctx = {
    state, elements, el, toasts, posts, gets,
    $: (sel) => el(sel),
    esc, icon,
    fmtBytes: (n) => n + " B",
    confirm: () => true,
    toast: (msg, kind) => toasts.push({ msg, kind }),
    apiReplies: {},
    postReplies: {},
    apiError: null,
    api: async (url) => {
      if (ctx.apiError) throw new Error(ctx.apiError);
      gets.push(url);
      const reply = ctx.apiReplies[url];
      if (reply === undefined) throw new Error("Unexpected GET " + url);
      return reply;
    },
    postJSON: async (url, body) => {
      if (ctx.apiError) throw new Error(ctx.apiError);
      posts.push({ url, body });
      const reply = ctx.postReplies[url];
      if (reply === undefined) throw new Error("Unexpected POST " + url);
      return reply;
    },
  };
  vm.createContext(ctx);
  vm.runInContext(cheatVerSrc + "\n" + patchesSrc, ctx);
  return ctx;
}

const INDEX = {
  ok: true, cached: false, errors: [],
  entries: [
    {
      source: "ps-game-patch", sourceName: "PS-Game-Patch", file: "PPSA05389.xml",
      titleIds: ["PPSA05389", "PPSA05684"], versions: ["01.000.000", "01.004.000"],
      patches: [
        { name: "Debug Menu", appVer: ["01.000.000"], lines: 1 },
        { name: "Second Patch", appVer: ["01.004.000"], lines: 2 },
      ],
      size: 900, sha256: "a".repeat(64), url: "https://github.com/illusionyy/PS-Game-Patch",
    },
    {
      source: "vi-patch", sourceName: "VI-Patch", file: "PPSA38500.xml",
      titleIds: ["PPSA38500"], versions: ["mask"],
      patches: [{ name: "Unlock FPS", appVer: ["mask"], lines: 1 }],
      size: 38808, sha256: "b".repeat(64), url: "https://github.com/ZiZc3/VI-Patch",
    },
  ],
  sources: [{ id: "ps-game-patch", name: "PS-Game-Patch" }, { id: "vi-patch", name: "VI-Patch" }],
};
const CTX = {
  ok: true, dumperOnline: true, notes: [],
  titles: [
    { titleId: "PPSA05389", title: "Uncharted 4", version: "01.004.000", isRunning: true, isPs4: false },
    { titleId: "PPSA38500", title: "GTA VI", version: "01.002.001", isRunning: false, isPs4: false },
  ],
  running: [{ titleId: "PPSA05389", title: "Uncharted 4", version: "01.004.000" }],
};
const PS5 = {
  ok: true, error: "", files: [], targets: [
    { id: "onionhen", label: "OnionHEN", root: "/data/OnionHEN/patches/xml", exists: false, files: [] },
    { id: "ps-patch-system", label: "PS Patch System", root: "/data/user/patches/xml_prospero", exists: true, files: [] },
  ],
};

/* Load: GET context, list and index; running game is picked; matches are shown. */
{
  const env = makeEnv();
  env.apiReplies["/api/patches/index"] = INDEX;
  env.apiReplies["/api/patches/context"] = CTX;
  env.apiReplies["/api/patches/ps5"] = PS5;
  await vm.runInContext("loadPatches", env)();
  assert.ok(env.gets.includes("/api/patches/index") && env.gets.includes("/api/patches/context") && env.gets.includes("/api/patches/ps5"));
  assert.equal(env.state.patches.game, "PPSA05389", "The running game is picked");
  const html = env.el("#patches-matches").innerHTML;
  assert.ok(html.includes("PPSA05389.xml") && html.includes("PS-Game-Patch") && html.includes("AppVer 01.000.000, 01.004.000"));
  assert.ok(html.includes("fits installed version"), "Installed 01.004.000 is one of the AppVer values");
  assert.ok(html.includes("Debug Menu") && html.includes("Second Patch"));
  assert.equal(env.el("#patches-count").textContent, "2 files");
  assert.ok(env.el("#patches-ps5").innerHTML.includes("No patch files on the PS5"));
  assert.ok(env.el("#patches-ps5-note").textContent.includes("PS Patch System: 0 files"));
  assert.ok(env.el("#patches-ps5-note").textContent.includes("OnionHEN: folder not found"));
  assert.ok(env.el("#patches-game-select").innerHTML.includes("Uncharted 4 (PPSA05389) 01.004.000 - running"));
}

/* Version badges: mask is any version, a wrong version is flagged but can be sent. */
{
  const env = makeEnv();
  env.state.patches.ctx = CTX;
  env.state.patches.loaded = true;
  env.state.patches.index = INDEX.entries;
  env.state.patches.game = "PPSA38500";
  vm.runInContext("renderPatchesMatches()", env);
  const html = env.el("#patches-matches").innerHTML;
  assert.ok(html.includes("PPSA38500.xml") && html.includes("VI-Patch") && html.includes("any version"));
  assert.ok(html.includes("Send to PS5"));

  env.state.patches.game = "PPSA05389";
  env.state.patches.ctx = Object.assign({}, CTX, { titles: [{ titleId: "PPSA05389", title: "Uncharted 4", version: "01.000.000" }] });
  vm.runInContext("renderPatchesMatches()", env);
  assert.ok(env.el("#patches-matches").innerHTML.includes("fits installed version"));
  env.state.patches.ctx = Object.assign({}, CTX, { titles: [{ titleId: "PPSA05389", title: "Uncharted 4", version: "02.000.000" }] });
  vm.runInContext("renderPatchesMatches()", env);
  assert.ok(env.el("#patches-matches").innerHTML.includes("other version"));
  assert.ok(env.el("#patches-matches").innerHTML.includes("data-patch-send"));
}

/* Send: posts source/file/titleId/version/target, shows the result and the steps. */
{
  const env = makeEnv();
  env.state.patches.ctx = CTX;
  env.state.patches.loaded = true;
  env.state.patches.index = INDEX.entries;
  env.state.patches.game = "PPSA05389";
  env.state.patches.target = "ps-patch-system";
  const SENT = {
    ok: true, titleId: "PPSA05389", version: "01.004.000",
    message: "Sent PPSA05389.xml for PPSA05389 to /data/user/patches/xml_prospero on the PS5.",
    steps: ["Start the game for PPSA05389.", "Open the PS Patch System menu."],
    sent: { file: "PPSA05389.xml", target: "ps-patch-system", targetLabel: "PS Patch System", remote: "/data/user/patches/xml_prospero/PPSA05389.xml" },
  };
  env.postReplies["/api/patches/send"] = SENT;
  env.apiReplies["/api/patches/ps5"] = {
    ok: true, error: "", targets: PS5.targets, files: [
      { name: "PPSA05389.xml", path: "/data/user/patches/xml_prospero/PPSA05389.xml", size: 900, target: "ps-patch-system", targetLabel: "PS Patch System" },
    ],
  };
  const btn = { dataset: { patchSource: "ps-game-patch", patchFile: "PPSA05389.xml" } };
  await vm.runInContext("sendPatch", env)(btn);
  const post = env.posts.at(-1);
  assert.equal(post.url, "/api/patches/send");
  assert.equal(post.body.source, "ps-game-patch");
  assert.equal(post.body.file, "PPSA05389.xml");
  assert.equal(post.body.titleId, "PPSA05389");
  assert.equal(post.body.version, "01.004.000");
  assert.equal(post.body.target, "ps-patch-system");
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.el("#patches-note").innerHTML.includes("Turn the patch on in PS Patch System"));
  assert.ok(env.el("#patches-steps").innerHTML.includes("Start the game for PPSA05389."));
  assert.ok(env.el("#patches-ps5").innerHTML.includes("PPSA05389.xml") && env.el("#patches-ps5").innerHTML.includes("PS Patch System"));
  assert.equal(env.state.patches.busy, false);
}

/* Send error is shown and busy is cleared. */
{
  const env = makeEnv();
  env.state.patches.ctx = CTX;
  env.state.patches.loaded = true;
  env.state.patches.index = INDEX.entries;
  env.state.patches.game = "PPSA05389";
  env.apiError = "The file read back from the PS5 does not match the patch file.";
  await vm.runInContext("sendPatch", env)({ dataset: { patchSource: "ps-game-patch", patchFile: "PPSA05389.xml" } });
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(env.state.patches.busy, false);
  assert.equal(env.state.patches.sent, null);
}

/* Remove: asks for confirm and posts the path. */
{
  const env = makeEnv();
  env.state.patches.ps5 = PS5;
  env.postReplies["/api/patches/delete"] = { ok: true, message: "Removed PPSA05389.xml from /data/OnionHEN/patches/xml on the PS5." };
  env.apiReplies["/api/patches/ps5"] = PS5;
  const btn = { dataset: { patchDel: "/data/OnionHEN/patches/xml/PPSA05389.xml" }, disabled: false };
  await vm.runInContext("removePatchFile", env)(btn);
  assert.equal(env.posts.at(-1).url, "/api/patches/delete");
  assert.equal(env.posts.at(-1).body.path, "/data/OnionHEN/patches/xml/PPSA05389.xml");
  assert.equal(env.toasts.at(-1).kind, "ok");
}

/* Index error and refresh use the right route. */
{
  const env = makeEnv();
  env.apiError = "Could not reach the patch lists on GitHub.";
  await vm.runInContext("loadPatchesIndex", env)(true);
  assert.equal(env.state.patches.loadingIndex, false);
  env.apiError = null;
  env.el("#patches-refresh").innerHTML = "Refresh list";
  env.apiReplies["/api/patches/index?refresh=1"] = INDEX;
  await vm.runInContext("loadPatchesIndex", env)(true);
  assert.ok(env.gets.at(-1) === "/api/patches/index?refresh=1");
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.state.patches.loaded, true);
  assert.equal(env.el("#patches-refresh").disabled, false);
  assert.ok(!env.el("#patches-refresh").innerHTML.includes("spinner"));
}

console.log("Game patches UI checks passed.");
