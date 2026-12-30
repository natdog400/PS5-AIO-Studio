// Checks that the Processes page shows the shell watch summary above the sample list.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const src = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");

assert.ok(html.includes('id="shellwatch-summary"'), "Processes page needs the shell watch summary");
assert.ok(html.includes('id="shellwatch-alerts"'), "Processes page needs the shell watch alerts block");
assert.ok(html.includes('id="shellwatch-auto-restart"'), "Processes page needs the auto-restart switch");
const from = src.indexOf("function stopShellWatchPoll");
const to = src.indexOf("async function runShell(", from);
assert.ok(from >= 0 && to > from, "Cannot find the shell watch functions");
const code = src.slice(from, to);

function makeEnv(apiImpl) {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", hidden: false, disabled: false, dataset: {} };
    }
    return elements[id];
  };
  const toasts = [];
  const state = {
    page: "processes",
    config: {},
    shellWatch: { job: null, records: [], summary: null, timer: null, busy: false, file: "", error: "" },
  };
  const ctx = {
    state, elements, el, toasts,
    $: (sel) => el(sel),
    document: { createElement: () => ({ click() {}, remove() {} }), body: { appendChild() {} } },
    api: apiImpl || (async () => ({ ok: true })),
    postJSON: async () => ({ ok: true }),
    toast: (msg, kind) => toasts.push({ msg, kind }),
    confirm: () => true,
    setTimeout: () => 0,
    clearTimeout: () => {},
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return ctx;
}

function sample(ok) {
  return {
    kind: "sample", time: "2026-12-29 21:34:00", ok, ms: 180, error: ok ? "" : "timeout",
    processes: 94, shCount: 1, sh: ["189:SLEEP"], shsrvCount: 1, klog: [],
  };
}

const okSummary = {
  samples: 12, ok: 12, errors: 0, leaks: 0,
  firstTime: "2026-12-29 21:19:48", lastTime: "2026-12-29 21:31:52",
  firstFailure: null,
  shCount: { first: 1, last: 1, max: 1 },
  shGrew: false, shsrvChanged: false, klogHits: 0, klogKeywords: [],
  verdict: "All 12 sample(s) answered. The sh count stayed at 1.",
};

const failSummary = {
  samples: 5, ok: 4, errors: 1, leaks: 0,
  firstTime: "2026-12-29 21:30:00", lastTime: "2026-12-29 21:34:00",
  firstFailure: {
    time: "2026-12-29 21:33:00", error: "The shell server did not answer in time.",
    shCount: 2, processes: 94, sh: ["101:SLEEP", "133:SLEEP"],
    klog: ["[12:05:01] kern.ipc.maxpipekva exceeded; see tuning(7)"],
  },
  shCount: { first: 1, last: 2, max: 2 },
  shGrew: true, shsrvChanged: false, klogHits: 1, klogKeywords: ["maxpipekva"],
  verdict: "1 of 5 sample(s) failed. The first failure was at 2026-12-29 21:33:00: "
    + "The shell server did not answer in time. The sh count grew from 1 to 2 (max 2). "
    + "1 kernel log hit(s) about pipe memory or shsrv. The shell was still failing at the last sample.",
};

/* OK samples: summary shows counts, sh trend and verdict. */
{
  const env = makeEnv();
  env.state.shellWatch.job = { active: true, file: "shell-watch-1.jsonl", message: "Sample 12: shell answered in 180 ms." };
  env.state.shellWatch.records = [sample(true)];
  env.state.shellWatch.summary = okSummary;
  vm.runInContext("renderShellWatch()", env);
  const box = env.el("#shellwatch-summary");
  assert.equal(box.hidden, false, "summary must show when samples exist");
  assert.equal(box.textContent,
    "SUMMARY  12 sample(s), 12 OK, 0 error(s)  2026-12-29 21:19:48 to 2026-12-29 21:31:52\n"
    + "sh count  1 -> 1 (max 1)\n"
    + "VERDICT  All 12 sample(s) answered. The sh count stayed at 1.");
  assert.equal(env.el("#shellwatch-list").hidden, false);
  assert.ok(env.el("#shellwatch-list").textContent.includes("OK  180 ms"));
  assert.equal(env.el("#shellwatch-stop").hidden, false);
  assert.equal(env.el("#shellwatch-start").hidden, true);
  assert.equal(env.el("#shellwatch-download").hidden, false);
}

/* Failure: first failure, sh rows, klog line and a growing sh count show. */
{
  const env = makeEnv();
  env.state.shellWatch.job = { active: true, file: "shell-watch-2.jsonl", message: "Sample 5: the shell server failed." };
  env.state.shellWatch.records = [sample(false)];
  env.state.shellWatch.summary = failSummary;
  vm.runInContext("renderShellWatch()", env);
  const text = env.el("#shellwatch-summary").textContent;
  assert.ok(text.includes("SUMMARY  5 sample(s), 4 OK, 1 error(s)"));
  assert.ok(text.includes("sh count  1 -> 2 (max 2)  GROWING"));
  assert.ok(text.includes("klog hits  1  maxpipekva"));
  assert.ok(text.includes("FIRST FAILURE  2026-12-29 21:33:00  The shell server did not answer in time."));
  assert.ok(text.includes("  sh at failure: 101:SLEEP, 133:SLEEP"));
  assert.ok(text.includes("  klog [12:05:01] kern.ipc.maxpipekva exceeded"));
  assert.ok(text.includes("VERDICT  1 of 5 sample(s) failed."));
  assert.ok(env.el("#shellwatch-list").textContent.includes("FAIL  180 ms  timeout"));
}

/* No samples: summary and record list stay hidden. */
{
  const env = makeEnv();
  env.state.shellWatch.job = { active: false, file: "", message: "Shell watch stopped." };
  env.state.shellWatch.summary = {
    samples: 0, ok: 0, errors: 0, leaks: 0, firstTime: "", lastTime: "", firstFailure: null,
    shCount: { first: null, last: null, max: null }, shGrew: false, shsrvChanged: false,
    klogHits: 0, klogKeywords: [], verdict: "No samples yet. Start the watch to watch the shell server.",
  };
  vm.runInContext("renderShellWatch()", env);
  assert.equal(env.el("#shellwatch-summary").hidden, true);
  assert.equal(env.el("#shellwatch-list").hidden, true);
}

/* loadShellWatch stores the summary from the API and renders it. */
{
  const env = makeEnv(async () => ({
    ok: true, job: { active: false, file: "shell-watch-3.jsonl" }, records: [sample(true)], summary: okSummary,
  }));
  await vm.runInContext("loadShellWatch", env)(true);
  assert.equal(env.state.shellWatch.summary.samples, 12);
  assert.equal(env.el("#shellwatch-summary").hidden, false);
  assert.ok(env.el("#shellwatch-summary").textContent.includes("VERDICT  All 12 sample(s) answered."));
  assert.equal(env.el("#shellwatch-download").hidden, false);
}

/* Stall alert and restart: alert block and record list show the alert details. */
{
  const env = makeEnv();
  env.state.config = { shellwatch_auto_restart: true };
  env.state.shellWatch.job = {
    active: true, file: "shell-watch-5.jsonl", message: "Sample 6: the shell server failed. Stall alert recorded. timeout",
    autoRestart: true, alertCount: 1, restarts: 1,
    lastAlert: {
      time: "2026-12-30 12:00:00", error: "The shell server did not answer in time.",
      processes: 94, shCount: 2, sh: ["101:SLEEP", "133:SLEEP"],
      klog: ["[12:00:00] kern.ipc.maxpipekva exceeded; see tuning(7)"],
      restart: { attempted: true, ok: true, file: "shsrv-ps5.elf", message: "Sent shsrv-ps5.elf (100 bytes) to the ELF loader to start shsrv again." },
    },
    lastRestart: { time: "2026-12-30 12:00:01", ok: true, attempted: true, file: "shsrv-ps5.elf", message: "Sent shsrv-ps5.elf (100 bytes) to the ELF loader to start shsrv again." },
  };
  env.state.shellWatch.records = [
    { kind: "sample", time: "2026-12-30 12:00:00", ok: false, ms: 5000, error: "The shell server did not answer in time.", processes: 94, shCount: 2, sh: [], klog: [] },
    { kind: "alert", time: "2026-12-30 12:00:00", error: "The shell server did not answer in time.", processes: 94, shCount: 2, klog: ["[12:00:00] kern.ipc.maxpipekva exceeded"], restart: { attempted: true, ok: true, message: "Sent shsrv-ps5.elf" } },
    { kind: "restart", time: "2026-12-30 12:00:01", ok: true, attempted: true, message: "Sent shsrv-ps5.elf (100 bytes) to the ELF loader to start shsrv again." },
  ];
  env.state.shellWatch.summary = failSummary;
  vm.runInContext("renderShellWatch()", env);
  const box = env.el("#shellwatch-alerts");
  assert.equal(box.hidden, false, "alert block must show when alerts exist");
  const text = box.textContent;
  assert.ok(text.includes("ALERTS  1 stall alert(s), 1 shsrv restart(s)  auto-restart ON"));
  assert.ok(text.includes("LAST ALERT  2026-12-30 12:00:00  The shell server did not answer in time."));
  assert.ok(text.includes("processes 94  sh 2  (101:SLEEP, 133:SLEEP)"));
  assert.ok(text.includes("  klog [12:00:00] kern.ipc.maxpipekva exceeded"));
  assert.ok(text.includes("  restart: sent - Sent shsrv-ps5.elf (100 bytes) to the ELF loader to start shsrv again."));
  assert.ok(text.includes("LAST RESTART  2026-12-30 12:00:01  OK  Sent shsrv-ps5.elf"));
  assert.equal(env.el("#shellwatch-auto-restart").checked, true, "switch must follow the saved setting");
  assert.equal(env.el("#shellwatch-auto-restart").disabled, true, "switch is locked while the watch runs");
  const list = env.el("#shellwatch-list").textContent;
  assert.ok(list.includes("STALL ALERT  The shell server did not answer in time.  processes 94  sh 2"));
  assert.ok(list.includes("SHSRV RESTART  SENT  Sent shsrv-ps5.elf"));
}

/* No alerts: alert block stays hidden; auto-restart switch off by default. */
{
  const env = makeEnv();
  env.state.shellWatch.job = { active: false, file: "", message: "Shell watch stopped.", autoRestart: false, alertCount: 0, restarts: 0 };
  vm.runInContext("renderShellWatch()", env);
  assert.equal(env.el("#shellwatch-alerts").hidden, true);
  assert.equal(env.el("#shellwatch-auto-restart").checked, false);
}

/* loadShellWatch uses the config loaded at app start; it makes no extra /api/config call. */
{
  let configCalls = 0;
  const env = makeEnv(async (url) => {
    if (url === "/api/config") { configCalls += 1; return { ok: true, shellwatch_auto_restart: false }; }
    return { ok: true, job: { active: false, file: "shell-watch-6.jsonl" }, records: [], summary: null };
  });
  env.state.config = { shellwatch_auto_restart: true };
  await vm.runInContext("loadShellWatch", env)(true);
  assert.equal(env.el("#shellwatch-auto-restart").checked, true);
  assert.equal(configCalls, 0, "no extra config call on page load");
  assert.equal(env.el("#shellwatch-auto-restart").disabled, false, "switch is enabled while the watch is stopped");
  await vm.runInContext("loadShellWatch", env)(true);
  assert.equal(configCalls, 0, "no config call on the poll");
}

/* An older backend answer without summary: the record list still shows, no summary block. */
{
  const env = makeEnv(async () => ({
    ok: true, job: { active: false, file: "shell-watch-4.jsonl" }, records: [sample(true)],
  }));
  await vm.runInContext("loadShellWatch", env)(true);
  assert.equal(env.el("#shellwatch-summary").hidden, true);
  assert.equal(env.el("#shellwatch-list").hidden, false);
}
