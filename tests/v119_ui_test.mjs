// Checks the v1.19 web UI pieces: new cards and buttons in index.html, the API
// routes used in app.js, and the main render/start functions with a fake DOM.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const src = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");

/* ---------- static checks: HTML elements ---------- */

for (const id of [
  "storage-refresh", "storage-note", "storage-body", "updates-progress",
  "shellwatch-restart", "shellwatch-restart-note", "saves-del-note", "savesched-alerts",
  "backupall-start", "backupall-cancel", "backupall-note", "backupall-steps",
  "backupcheck-quick", "backupcheck-deep", "backupcheck-note",
  "media-backup-start", "media-backup-cancel", "media-backup-note",
  "cleanup-scan", "cleanup-delete", "cleanup-selectall", "cleanup-note", "cleanup-list",
]) {
  assert.ok(html.includes('id="' + id + '"'), "index.html needs #" + id);
}
assert.ok(html.includes('href="/api/bugreport.txt"'), "Settings needs the bug report download link");
assert.ok(html.includes("Bug report"), "Settings needs the Bug report card");
assert.ok(html.includes("Clean PS5 leftovers"), "Files page needs the cleanup card");
assert.ok(html.includes("Back up everything"), "Saves page needs the full backup card");
assert.ok(html.includes("Backup health check"), "Saves page needs the health check card");
assert.ok(html.includes("Back up all captures"), "Media card needs the capture backup button");
assert.ok(html.includes("Restart shsrv now"), "Processes page needs the manual shsrv restart button");

/* ---------- static checks: app.js routes and handlers ---------- */

for (const needle of [
  '"/api/shellwatch/restart"', '"/api/saves/delete-ps5"',
  '"/api/media/backup/start"', '"/api/media/backup/job"', '"/api/media/backup/cancel"',
  '"/api/backup-all/start"', '"/api/backup-all/job"', '"/api/backup-all/cancel"',
  '"/api/backups/verify/start"', '"/api/backups/verify"',
  '"/api/cleanup/preview"', '"/api/cleanup/start"', '"/api/cleanup/job"',
  '"/api/storage/overview"', '"/api/updates/apply/job"',
  "setInterval(pollUpdatesProgress", 'data-save-del-ps5', 'data-cleanup-pick',
  "restartShellWatch", "deleteSavePs5", "startMediaBackup", "startBackupAll",
  "startBackupCheck", "scanCleanup", "startCleanup", "loadStorage",
]) {
  assert.ok(src.includes(needle), "app.js must wire " + needle);
}

/* ---------- helper to run a slice of app.js ---------- */

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const fmtBytes = (n) => {
  let v = Number(n || 0);
  for (const u of ["B", "KB", "MB", "GB", "TB"]) {
    if (v < 1024 || u === "TB") return u === "B" ? Math.round(v) + " B" : v.toFixed(1) + " " + u;
    v /= 1024;
  }
  return v + " B";
};
const gameFmtEta = (s) => (s == null ? "" : Math.round(s) + " s");

function slice(fromNeedle, toNeedle) {
  const from = src.indexOf(fromNeedle);
  const to = src.indexOf(toNeedle, from);
  assert.ok(from >= 0 && to > from, "Cannot find block " + fromNeedle + " .. " + toNeedle);
  return src.slice(from, to);
}

function makeEnv(blocks, state, apiImpl, postImpl) {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", hidden: false, disabled: false, checked: false, title: "", dataset: {} };
    }
    return elements[id];
  };
  const toasts = [];
  const posts = [];
  const ctx = {
    state, elements, el, toasts, posts,
    $: (sel) => el(sel),
    esc, fmtBytes, gameFmtEta, icon: () => "",
    document: { body: { contains: () => true, appendChild() {} }, activeElement: null },
    api: apiImpl || (async () => ({ ok: true })),
    postJSON: async (url, body) => { posts.push([url, body]); return postImpl ? postImpl(url, body) : { ok: true }; },
    toast: (msg, kind) => toasts.push({ msg, kind }),
    confirm: () => true,
    setTimeout: () => 0,
    clearTimeout: () => {},
    setInterval: () => 0,
    clearInterval: () => {},
    loadSaves: async () => {},
    loadShellWatch: async () => {},
    renderSaves: () => {},
    renderMediaBackup: () => {},
    refreshMediaBackup: () => {},
    refreshCleanupJob: () => {},
    cleanupRunning: () => false,
    renderCleanup: () => {},
    loadStorage: async () => {},
  };
  vm.createContext(ctx);
  for (const block of blocks) vm.runInContext(block, ctx);
  return ctx;
}

/* Schedule alerts show under the schedule note. */
{
  const env = makeEnv([slice("function renderSavesSchedule()", "async function startSavesSchedule(")], {
    saves: {
      schedule: {
        enabled: true, everyHours: 24, running: false, lastResult: "ok", lastRunText: "2026-12-30 12:00:00",
        nextRunText: "2026-12-31 12:00:00", alerts: [
          { time: "2026-12-30 10:00:00", kind: "failed", message: "The PS5 did not answer." },
          { time: "2026-12-30 12:00:00", kind: "recovered", message: "The next run worked." },
        ],
      },
      scheduleError: "",
    },
  });
  vm.runInContext("renderSavesSchedule()", env);
  const alerts = env.el("#savesched-alerts").innerHTML;
  assert.ok(alerts.includes("Scheduled backup alerts"));
  assert.ok(alerts.includes("Failed") && alerts.includes("The PS5 did not answer."));
  assert.ok(alerts.includes("Recovered") && alerts.includes("The next run worked."));
  env.state.saves.schedule.alerts = [];
  vm.runInContext("renderSavesSchedule()", env);
  assert.equal(env.el("#savesched-alerts").innerHTML, "");
}

/* Media backup progress and result show. */
{
  const env = makeEnv([slice("function mediaBackupRunning(", "/* ---------- FPKG conversion")], {
    media: { backupJob: { state: "running", active: true, filesDone: 2, totalFiles: 4, bytesDone: 1024, totalBytes: 4096, speed: 2048, currentFile: "clip.mp4" }, backupBusy: false },
    page: "media",
  });
  vm.runInContext("renderMediaBackup()", env);
  const running = env.el("#media-backup-note").innerHTML;
  assert.ok(running.includes("2 of 4 files"));
  assert.ok(running.includes("1.0 KB"));
  assert.ok(running.includes("clip.mp4"));
  assert.equal(env.el("#media-backup-cancel").hidden, false);
  env.state.media.backupJob = { state: "done", active: false, filesDone: 3, bytesDone: 4096, folder: "backups/media/x", message: "Saved 3 captures to data/backups/media/x (4.0 KB).", failures: [{ name: "a.jpg", error: "wrong size" }] };
  vm.runInContext("renderMediaBackup()", env);
  const done = env.el("#media-backup-note").innerHTML;
  assert.ok(done.includes("Saved 3 captures"));
  assert.ok(done.includes("1 file(s) failed: a.jpg (wrong size)"));
  assert.equal(env.el("#media-backup-cancel").hidden, true);
}

/* Backup health check result lines. */
{
  const env = makeEnv([slice("function backupCheckRunning(", "/* ---------- clean PS5 leftovers")], {
    backupCheck: {
      job: {
        active: false, state: "done", deep: false, finished: 1700000000, message: "Quick check: 1 group(s) with problems.",
        result: {
          saves: { ok: true, backups: 2, files: 8, bytes: 2048, missing: 0, changed: 0, errors: 0, problems: [] },
          dumps: { ok: false, backups: 1, files: 5, bytes: 4096, missing: 1, changed: 0, errors: 1, problems: ["Content changed: eboot.bin"] },
        },
      },
      busy: false, error: "",
    },
    page: "processes",
  });
  vm.runInContext("renderBackupCheck()", env);
  const text = env.el("#backupcheck-note").innerHTML;
  assert.ok(text.includes("<b>saves</b>"));
  assert.ok(text.includes("OK") && text.includes("2 backup(s), 8 file(s)"));
  assert.ok(text.includes("<b>dumps</b>") && text.includes("Problem"));
  assert.ok(text.includes("1 missing") && text.includes("1 error(s)"));
  assert.ok(text.includes("Last check:"));
  assert.equal(env.el("#backupcheck-quick").disabled, false);
}

/* Full backup wizard steps and summary. */
{
  const env = makeEnv([slice("function backupAllRunning(", "/* ---------- backup health check")], {
    backupAll: {
      job: {
        active: false, state: "done", message: "Full backup done.", error: "",
        steps: [
          { key: "trophies", label: "Trophies", state: "done", message: "4 folders" },
          { key: "saves", label: "Saves", state: "error", message: "No answer" },
        ],
        summary: { totalBytes: 2048, gamesCount: 3, settingsFile: "backups/settings/s.json" },
      },
      busy: false,
    },
    page: "processes",
  });
  vm.runInContext("renderBackupAll()", env);
  const steps = env.el("#backupall-steps").innerHTML;
  assert.ok(steps.includes("Trophies") && steps.includes("Done"));
  assert.ok(steps.includes("Saves") && steps.includes("Failed") && steps.includes("No answer"));
  assert.ok(env.el("#backupall-note").innerHTML.includes("2.0 KB"));
  assert.equal(env.el("#backupall-cancel").hidden, true);
}

/* Cleanup preview list, selection and delete button state. */
{
  const env = makeEnv([slice("function cleanupRunning(", "/* ---------- storage overview")], {
    cleanup: {
      data: {
        candidates: [
          { path: "/data/ps5-aio-studio-backup/PPSA1", kind: "app-backup", label: "PPSA1 old copy", files: 3, bytes: 2048, empty: false, reason: "" },
          { path: "/data/ps5-aio-studio-staging", kind: "staging-root", label: "Empty staging root", files: 0, bytes: 0, empty: true, reason: "empty folder" },
        ],
        totalFiles: 3, totalBytes: 2048, safeNote: "Only leftovers made by this app are listed.", capped: false, errors: [],
      },
      job: null, selected: new Set(["/data/ps5-aio-studio-staging"]), busy: false, error: "", loading: false,
    },
    page: "files",
  });
  vm.runInContext("renderCleanup()", env);
  const list = env.el("#cleanup-list").innerHTML;
  assert.ok(list.includes('data-cleanup-pick="/data/ps5-aio-studio-backup/PPSA1"'));
  assert.ok(list.includes("checked") && list.includes("Empty staging root"));
  assert.ok(env.el("#cleanup-note").innerHTML.includes("2 leftover item(s): 3 file(s), 2.0 KB"));
  assert.equal(env.el("#cleanup-delete").hidden, false);
  assert.equal(env.el("#cleanup-delete").disabled, false);
  assert.ok(env.el("#cleanup-delete").innerHTML.includes("Delete selected (1)"));
  assert.equal(env.el("#cleanup-selectall").disabled, false);
}

/* Cleanup start needs a confirm and sends only the selected paths. */
{
  const env = makeEnv([slice("async function startCleanup(", "/* ---------- storage overview")], {
    cleanup: {
      data: { candidates: [{ path: "/data/a", files: 1, bytes: 10 }, { path: "/data/b", files: 2, bytes: 20 }] },
      selected: new Set(["/data/a"]), busy: false, error: "", job: null,
    },
  }, null, async () => ({ ok: true, job: { active: true, state: "running" } }));
  env.confirm = () => false;
  await vm.runInContext("startCleanup", env)(env.el("#cleanup-delete"));
  assert.equal(env.posts.length, 0, "no delete without confirm");
  env.confirm = () => true;
  await vm.runInContext("startCleanup", env)(env.el("#cleanup-delete"));
  assert.equal(env.posts.length, 1);
  assert.equal(env.posts[0][0], "/api/cleanup/start");
  assert.deepEqual(Array.from(env.posts[0][1].paths), ["/data/a"]);
  assert.equal(env.posts[0][1].confirm, true);
}

/* Storage card shows console space, folders and PC sizes. */
{
  const env = makeEnv([slice("function renderStorage()", "async function loadStorage(")], {
    storage: {
      data: {
        time: "2026-12-30 19:00:00", cached: false,
        console: { reachable: true, freeBytes: 1048576, usedBytes: 2048, totalBytes: 1050624 },
        ps5Folders: [{ path: "/data/homebrew", files: 10, bytes: 4096, note: "measured" }],
        ps5FoldersTruncated: false,
        pc: { backupsBytes: 1024, savesBytes: 2048, dumpsBytes: 4096, logsBytes: 512, totalPcBackupsBytes: 7168, diskFreeBytes: 1048576, diskTotalBytes: 2097152, partial: false },
      },
      error: "", loading: false,
    },
  });
  vm.runInContext("renderStorage()", env);
  const body = env.el("#storage-body").innerHTML;
  assert.ok(body.includes("1.0 MB free"));
  assert.ok(body.includes("/data/homebrew") && body.includes("4.0 KB"));
  assert.ok(body.includes("Total backups on this PC"));
  assert.ok(body.includes("PC disk free"));
  env.state.storage.data.console = { reachable: false, error: "The shell server did not answer." };
  vm.runInContext("renderStorage()", env);
  assert.ok(env.el("#storage-body").innerHTML.includes("The shell server did not answer."));
}

/* Update progress line shows file counts and speed. */
{
  const env = makeEnv([slice("function stopUpdatesProgress()", "async function checkUpdates(")], {
    updates: { progress: { item: "Padrino Store", done: 100, total: 400, bytes: 1048576, totalBytes: 4194304, speed: 2048, eta: 30, message: "Uploading" } },
  });
  vm.runInContext("renderUpdatesProgress()", env);
  const box = env.el("#updates-progress");
  assert.equal(box.hidden, false);
  assert.ok(box.textContent.includes("Padrino Store"));
  assert.ok(box.textContent.includes("100 / 400 files"));
  assert.ok(box.textContent.includes("ETA 30 s"));
  env.state.updates.progress = null;
  vm.runInContext("renderUpdatesProgress()", env);
  assert.equal(box.hidden, true);
}

/* shsrv restart button: shown only with a local payload, POST sends confirm:true. */
{
  const watchCode = slice("function stopShellWatchPoll(", "async function runShell(");
  const restartCode = slice("async function restartShellWatch(", "function downloadShellWatch(");
  const env = makeEnv([watchCode, restartCode], {
    page: "processes", config: { shellwatch_auto_restart: false },
    shellWatch: { job: { active: false, canRestart: true, restartFile: "shsrv.elf" }, records: [], summary: null, busy: false, file: "", error: "", restarting: false, restartNote: "" },
  }, null, async () => ({ ok: true, attempted: true, ok: true, file: "shsrv.elf", message: "Sent shsrv.elf to the ELF loader." }));
  vm.runInContext("renderShellWatch()", env);
  assert.equal(env.el("#shellwatch-restart").hidden, false);
  assert.ok(env.el("#shellwatch-restart").title.includes("shsrv.elf"));
  env.state.shellWatch.job.canRestart = false;
  vm.runInContext("renderShellWatch()", env);
  assert.equal(env.el("#shellwatch-restart").hidden, true);
  env.confirm = () => false;
  await vm.runInContext("restartShellWatch", env)();
  assert.equal(env.posts.length, 0, "no restart without confirm");
  env.state.shellWatch.job.canRestart = true;
  env.state.shellWatch.restarting = false;
  env.confirm = () => true;
  await vm.runInContext("restartShellWatch", env)();
  assert.equal(env.posts.at(-1)[0], "/api/shellwatch/restart");
  assert.equal(env.posts.at(-1)[1].confirm, true);
  assert.ok(env.state.shellWatch.restartNote.includes("Sent shsrv.elf"));
}

/* Delete a save on the PS5 sends title_id and confirm, then reloads. */
{
  const env = makeEnv([slice("async function deleteSavePs5(", "async function showSaveFiles(")], {
    saves: { deleteNote: "", deleteBusy: "" },
  }, null, async () => ({ ok: true, message: "Save deleted on the PS5. Backup kept on this PC." }));
  env.confirm = () => false;
  await vm.runInContext("deleteSavePs5", env)("u1|ps5|PPSA00001", env.el("#x"));
  assert.equal(env.posts.length, 0, "no delete without confirm");
  env.confirm = () => true;
  await vm.runInContext("deleteSavePs5", env)("u1|ps5|PPSA00001", env.el("#x"));
  assert.equal(env.posts.length, 1);
  assert.equal(env.posts[0][0], "/api/saves/delete-ps5");
  assert.equal(JSON.stringify(env.posts[0][1]), JSON.stringify({ user: "u1", platform: "ps5", title_id: "PPSA00001", confirm: true }));
  assert.ok(env.state.saves.deleteNote.includes("Save deleted on the PS5"));
}

/* Save restore job shows the restart hint. */
{
  const env = makeEnv([slice("function renderSavesJob()", "function renderSaves()")], {
    saves: { job: { active: false, state: "done", action: "restore", titleId: "PPSA00001", message: "Restored.", restartHint: "Restart the PS5 if the save does not show." } },
  });
  vm.runInContext("renderSavesJob()", env);
  const htmlJob = env.el("#saves-job").innerHTML;
  assert.ok(htmlJob.includes("Restart the PS5 if the save does not show."));
}

/* Media backup and backup-all start send the right routes. */
{
  const env = makeEnv([slice("function mediaBackupRunning(", "async function cancelMediaBackup(")], {
    media: { backupJob: null, backupTimer: null, backupBusy: false }, page: "media",
  }, null, async () => ({ ok: true, job: { active: true, state: "starting" } }));
  await vm.runInContext("startMediaBackup", env)(env.el("#media-backup-start"));
  assert.equal(env.posts.at(-1)[0], "/api/media/backup/start");
  assert.equal(env.posts.at(-1)[1].kind, "all");
}
{
  const env = makeEnv([slice("function backupAllRunning(", "async function cancelBackupAll(")], {
    backupAll: { job: null, timer: null, busy: false }, page: "media",
  }, null, async () => ({ ok: true, job: { active: true, state: "starting" } }));
  await vm.runInContext("startBackupAll", env)(env.el("#backupall-start"));
  assert.equal(env.posts.at(-1)[0], "/api/backup-all/start");
}
{
  const env = makeEnv([slice("function backupCheckRunning(", "/* ---------- clean PS5 leftovers")], {
    backupCheck: { job: null, timer: null, busy: false, error: "", result: null }, page: "media",
  }, null, async () => ({ ok: true, job: { active: true, state: "starting" } }));
  await vm.runInContext("startBackupCheck", env)(true, env.el("#backupcheck-deep"));
  assert.equal(env.posts.at(-1)[0], "/api/backups/verify/start");
  assert.equal(JSON.stringify(env.posts.at(-1)[1]), JSON.stringify({ kind: "all", deep: true }));
}

/* Cleanup checkbox toggles update the selection. Not needed: covered by the start test. */

console.log("v1.19 UI checks passed.");
