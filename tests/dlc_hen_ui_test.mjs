// Checks the etaHEN/OnionHEN settings form on the HEN page and the DLC setup card
// on the Game Dump page: render states, tab switch, save payloads, prepare and send.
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

const henSrc = block("function otherHenId()", "function renderHenOptions()");
const dlcSrc = block("/* ---------- DLC from folder dumps (dlc_emu) ---------- */", "async function loadGames(");
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";
const fmtBytes = (n) => String(n) + " B";

function makeEnv(extra = {}) {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: true };
    }
    return elements[id];
  };
  const toasts = [];
  const posts = [];
  const gets = [];
  const state = {
    config: { host: "192.168.1.20" },
    hen: {
      tab: "nexhen",
      other: { id: "", loading: false, data: null, error: "", plugins: null, pluginsError: "", busy: false },
    },
    dlc: { data: null, error: "", game: "", remote: "", job: null, busy: false, result: "" },
  };
  const ctx = {
    state, elements, el, toasts, posts, gets,
    $: (sel) => el(sel),
    $$: () => [],
    esc, icon, fmtBytes,
    confirm: () => true,
    document: { body: { contains: () => true } },
    renderHenDetect: () => {},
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
    ...extra,
  };
  vm.createContext(ctx);
  vm.runInContext(henSrc + "\n" + dlcSrc, ctx);
  return ctx;
}

const ROWS = [
  { key: "FTP", section: "Settings", label: "FTP server (port 1337)", value: "true", original: "1", kind: "bool", choices: [] },
  { key: "StartOption", section: "Settings", label: "Open at start", value: "0", original: "0", kind: "choice", choices: [{ value: "0", label: "None" }, { value: "3", label: "Toolbox" }] },
  { key: "Rest_Mode_Delay_Seconds", section: "Settings", label: "Rest mode delay", value: "10", original: "10", kind: "number", min: 0, max: 255, choices: [] },
];
const HEN_DATA = { ok: true, hen: "etahen", label: "etaHEN", path: "/data/etaHEN/config.ini", rows: ROWS };
const PLUGINS = { ok: true, hen: "etahen", label: "etaHEN", folders: [{ path: "/data/etaHEN/plugins", label: "Plugins", exists: true, files: [{ name: "a.prx", size: 10, path: "/data/etaHEN/plugins/a.prx" }], subfolders: [] }] };

/* Other HEN card stays hidden on the nexHEN tab. */
{
  const env = makeEnv();
  vm.runInContext("renderHenOther()", env);
  assert.equal(env.el("#hen-other-card").hidden, true);
}

/* Tab switch loads the config and the plugins and renders all row kinds. */
{
  const env = makeEnv();
  env.apiReplies["/api/hen/etahen"] = HEN_DATA;
  env.apiReplies["/api/hen/etahen/plugins"] = PLUGINS;
  vm.runInContext("selectHenTab('etahen')", env);
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(env.state.hen.tab, "etahen");
  assert.ok(env.gets.includes("/api/hen/etahen") && env.gets.includes("/api/hen/etahen/plugins"));
  const card = env.el("#hen-other-card");
  assert.equal(card.hidden, false);
  assert.equal(env.el("#hen-other-title").textContent, "etaHEN settings");
  const form = env.el("#hen-other-form").innerHTML;
  assert.ok(form.includes('data-hc-key="FTP"') && form.includes('type="checkbox"') && form.includes("checked"));
  assert.ok(form.includes('data-hc-kind="choice"') && form.includes(">Toolbox</option>"));
  assert.ok(form.includes('data-hc-kind="number"') && form.includes('min="0"') && form.includes('max="255"'));
  assert.ok(env.el("#hen-other-note").textContent.includes("/data/etaHEN/config.ini"));
  assert.ok(env.el("#hen-other-plugins").innerHTML.includes("a.prx"));
  assert.equal(env.el("#hen-other-save").disabled, false);
}

/* Missing config shows the error and disables Save. */
{
  const env = makeEnv();
  env.state.hen.tab = "onionhen";
  env.state.hen.other = { id: "onionhen", loading: false, data: null, error: "OnionHEN config.ini was not found.", plugins: null, pluginsError: "", busy: false };
  vm.runInContext("renderHenOther()", env);
  assert.ok(env.el("#hen-other-form").innerHTML.includes("OnionHEN config.ini was not found."));
  assert.equal(env.el("#hen-other-save").disabled, true);
}

/* Save collects only changed controls and posts changes; no change shows a toast only. */
{
  const inputs = [
    { dataset: { hcIdx: "0", hcKind: "bool" }, checked: false, value: "" },
    { dataset: { hcIdx: "1", hcKind: "choice" }, checked: false, value: "3" },
    { dataset: { hcIdx: "2", hcKind: "number" }, checked: false, value: "10" },
  ];
  const env = makeEnv({ $$: () => inputs });
  env.state.hen.tab = "etahen";
  env.state.hen.other = { id: "etahen", loading: false, data: HEN_DATA, error: "", plugins: PLUGINS, pluginsError: "", busy: false };
  const changes = vm.runInContext("collectHenOtherChanges()", env);
  assert.equal(changes.FTP, "false");
  assert.equal(changes.StartOption, "3");
  assert.equal(changes.Rest_Mode_Delay_Seconds, undefined);

  env.postReplies["/api/hen/etahen"] = { ok: true, message: "Saved 2 settings to /data/etaHEN/config.ini." };
  env.apiReplies["/api/hen/etahen"] = Object.assign({}, HEN_DATA, { rows: ROWS.map((r) => Object.assign({}, r)) });
  env.apiReplies["/api/hen/etahen/plugins"] = PLUGINS;
  await vm.runInContext("saveHenOther()", env);
  assert.equal(env.posts.at(-1).url, "/api/hen/etahen");
  assert.equal(env.posts.at(-1).body.changes.FTP, "false");
  assert.equal(env.posts.at(-1).body.changes.StartOption, "3");
  assert.equal(env.toasts.at(-1).kind, "ok");

  const env2 = makeEnv({ $$: () => [{ dataset: { hcIdx: "0", hcKind: "bool" }, checked: true, value: "" }] });
  env2.state.hen.tab = "etahen";
  env2.state.hen.other = { id: "etahen", loading: false, data: HEN_DATA, error: "", plugins: null, pluginsError: "", busy: false };
  await vm.runInContext("saveHenOther()", env2);
  assert.equal(env2.posts.length, 0);
  assert.ok(env2.toasts.at(-1).msg.includes("No etaHEN setting changes"));
}

const DLC_DATA = {
  ok: true, source: "both", errors: [],
  groups: [
    {
      source: "pc", gameFolder: "PPSA01234-app0_Game", titleId: "PPSA01234", title: "Game",
      path: "D:/data/dumps/PPSA01234-app0_Game",
      dlcs: [
        { folder: "PPSA01234-ac", contentId: "UP0000-PPSA01234_00-DLC0000000000001", missingId: false, hasFiles: true, bytes: 2048, kind: "PSAC" },
        { folder: "PPSA01234-ac2", contentId: "", missingId: true, hasFiles: true, bytes: 10, kind: "PSAC" },
      ],
    },
    {
      source: "ps5", gameFolder: "PPSA01234-app0_Game", titleId: "PPSA01234", title: "Game",
      path: "/mnt/usb0/homebrew/PPSA01234-app0_Game", dlcs: [],
    },
  ],
};

/* DLC card: no game picked, then a game picked with one missing Content ID. */
{
  const env = makeEnv();
  env.state.dlc.data = DLC_DATA;
  vm.runInContext("renderDlcemu()", env);
  assert.ok(env.el("#dlcemu-pc").innerHTML.includes("Pick a game dump on this PC"));
  assert.ok(env.el("#dlcemu-remote").innerHTML.includes("/mnt/usb0/homebrew/PPSA01234-app0_Game"));
  assert.equal(env.el("#dlcemu-prepare").disabled, true);
  assert.equal(env.el("#dlcemu-send").disabled, true);

  env.state.dlc.game = "PPSA01234-app0_Game";
  vm.runInContext("renderDlcemu()", env);
  const list = env.el("#dlcemu-dlcs").innerHTML;
  assert.ok(list.includes("UP0000-PPSA01234_00-DLC0000000000001"));
  assert.ok(list.includes("Content ID missing"));
  assert.equal(env.el("#dlcemu-prepare").disabled, false);
  assert.equal(env.el("#dlcemu-send").disabled, true);
}

/* Prepare stages the files and posts the game folder; Send is enabled after a remote pick. */
{
  const env = makeEnv();
  env.state.dlc.data = DLC_DATA;
  env.state.dlc.game = "PPSA01234-app0_Game";
  env.state.dlc.remote = "/mnt/usb0/homebrew/PPSA01234-app0_Game";
  env.postReplies["/api/dlcemu/prepare"] = {
    ok: true, token: "abc123", gameFolder: "PPSA01234-app0_Game", titleId: "PPSA01234", title: "Game",
    dlcs: [{ contentId: "UP0000-PPSA01234_00-DLC0000000000001", mountPoint: "/app0/addcont0" }],
    skipped: [], fileCount: 3, bytes: 5000,
  };
  await vm.runInContext("prepareDlcemu", env)(env.el("#dlcemu-prepare"));
  assert.equal(env.posts.at(-1).url, "/api/dlcemu/prepare");
  assert.equal(env.posts.at(-1).body.game, "PPSA01234-app0_Game");
  assert.equal(env.state.dlc.job.token, "abc123");
  assert.equal(env.el("#dlcemu-send").disabled, false);
  assert.ok(env.el("#dlcemu-result").innerHTML.includes("/app0/addcont0"));
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.state.dlc.busy, false);

  env.postReplies["/api/dlcemu/send"] = {
    ok: true, token: "abc123", uploadedCount: 3, skipped: 0, verified: true,
    message: "DLC setup sent to /mnt/usb0/homebrew/PPSA01234-app0_Game.",
    nextSteps: ["Start the game."],
  };
  await vm.runInContext("sendDlcemu", env)(env.el("#dlcemu-send"));
  assert.equal(env.posts.at(-1).url, "/api/dlcemu/send");
  assert.equal(env.posts.at(-1).body.token, "abc123");
  assert.equal(env.posts.at(-1).body.remote, "/mnt/usb0/homebrew/PPSA01234-app0_Game");
  assert.ok(env.el("#dlcemu-result").innerHTML.includes("Start the game."));
  assert.ok(env.el("#dlcemu-result").innerHTML.includes("Uploaded 3 file(s)"));
  assert.equal(env.state.dlc.busy, false);
}

/* Prepare error keeps Send off and shows the message. */
{
  const env = makeEnv();
  env.state.dlc.data = DLC_DATA;
  env.state.dlc.game = "PPSA01234-app0_Game";
  env.state.dlc.remote = "/mnt/usb0/homebrew/PPSA01234-app0_Game";
  env.postError = "No DLC folder has a Content ID.";
  await vm.runInContext("prepareDlcemu", env)(env.el("#dlcemu-prepare"));
  assert.equal(env.state.dlc.job, null);
  assert.equal(env.el("#dlcemu-send").disabled, true);
  assert.ok(env.el("#dlcemu-result").innerHTML.includes("No DLC folder has a Content ID."));
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(env.state.dlc.busy, false);
}

console.log("HEN settings tabs and DLC setup UI checks passed.");
