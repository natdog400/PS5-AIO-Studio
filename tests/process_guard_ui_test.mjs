// Checks that the Processes page never offers Stop for system processes or core nexHEN payloads,
// and that "Stop all my payloads" only sends the user payloads.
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

const procSrc = block("/* ---------- processes (shsrv) ---------- */", "async function runShell(");

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";

function makeEnv() {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = {
        id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: false,
      };
    }
    return elements[id];
  };
  const toasts = [];
  const confirms = [];
  const posts = [];
  const state = {
    procs: { list: [], loaded: true, error: "" },
    ps5Payloads: { list: [], loaded: true, error: "" },
    config: { sh_port: 2323 },
  };
  const ctx = {
    state, elements, el, toasts, confirms, posts,
    $: (sel) => el(sel),
    $$: () => [],
    esc, icon, fmtBytes: (n) => n + " B",
    api: async (url, opts) => {
      if (opts && opts.method === "POST" && url === "/api/processes/stop") {
        posts.push(JSON.parse(opts.body));
      }
      return { ok: true, processes: [] };
    },
    toast: (msg, kind) => toasts.push({ msg, kind }),
    confirm: (msg) => { confirms.push(msg); return true; },
  };
  vm.createContext(ctx);
  vm.runInContext(procSrc, ctx);
  return ctx;
}

const DANGEROUS = [
  [10, "kstuff.elf"],
  [11, "shadowmountplus.elf"],
  [12, "nanodns.elf"],
  [13, "pldmgr.elf"],
  [20, "AgcCompositor.elf"],
  [21, "orbis_audiod.elf"],
  [22, "mini-syscore.elf"],
  [23, "webrtc_daemon.self"],
  [24, "fs_cleaner.elf"],
];

function p(pid, cmd, extra = {}) {
  return { pid, cmd, state: "S", mem_mb: 1, guard: undefined, ...extra };
}

/* The 9 processes from the real nexHEN test + ftpsrv service: no user payload. */
{
  const env = makeEnv();
  env.state.procs.list = [...DANGEROUS.map(([pid, cmd]) => p(pid, cmd)), p(30, "ftpsrv.elf")];
  env.el("#proc-hide-system").checked = false;
  env.el("#proc-search").value = "";
  vm.runInContext("renderProcesses()", env);
  const html = env.el("#proc-list").innerHTML;
  for (const [, cmd] of DANGEROUS) {
    assert.ok(!html.includes('data-stop-cmd="' + cmd + '"'), "Stop button must not exist for " + cmd);
  }
  assert.ok(html.includes('data-stop-cmd="ftpsrv.elf"'), "nexHEN service keeps its warned Stop button");
  assert.equal((html.match(/data-stop-pid=/g) || []).length, 1, "Only the service row has a Stop button");
  assert.equal((html.match(/>Protected</g) || []).length, DANGEROUS.length, "All 9 protected rows show Protected");
  const stopAll = env.el("#proc-stop-all");
  assert.equal(stopAll.disabled, true, "Stop all must be disabled when only protected rows and services run");
  assert.ok(!/\(\d+\)/.test(stopAll.innerHTML), "Stop all must not show a count");
  assert.ok(html.includes(">protected</span>"), "Core payloads carry a protected badge");

  /* Pressing Stop all anyway must not post any PID. */
  vm.runInContext("stopAllPayloads()", env);
  assert.deepEqual(env.posts, []);
}

/* With one user payload running, Stop all counts and stops only that payload. */
{
  const env = makeEnv();
  env.state.procs.list = [...DANGEROUS.map(([pid, cmd]) => p(pid, cmd)), p(30, "ftpsrv.elf"), p(40, "ps5-exporter.elf")];
  env.el("#proc-hide-system").checked = false;
  env.el("#proc-search").value = "";
  vm.runInContext("renderProcesses()", env);
  const html = env.el("#proc-list").innerHTML;
  assert.ok(html.includes('data-stop-cmd="ps5-exporter.elf"'));
  const stopAll = env.el("#proc-stop-all");
  assert.equal(stopAll.disabled, false);
  assert.ok(stopAll.innerHTML.includes("(1)"), "Stop all counts one payload");
  vm.runInContext("stopAllPayloads()", env);
  assert.deepEqual(env.posts, [{ pid: 40 }], "Stop all posts only the user payload PID, without a service confirm");
  const question = env.confirms.at(-1) || "";
  assert.ok(question.includes("ps5-exporter.elf"));
  for (const [, cmd] of DANGEROUS) assert.ok(!question.includes(cmd), "Confirm must not list " + cmd);
  assert.ok(!question.includes("ftpsrv.elf"), "Confirm must not list the nexHEN service");
}

/* Server guard fields win; a forged Stop button on a protected row is refused. */
{
  const env = makeEnv();
  env.state.procs.list = [p(10, "kstuff.elf", { guard: "core" }), p(40, "ps5-exporter.elf", { guard: "payload" })];
  const fakeBtn = { disabled: false, dataset: { stopPid: "10", stopCmd: "kstuff.elf", stopGuard: "payload", stopHen: "0" }, innerHTML: "" };
  vm.runInContext("stopProcess({ disabled: false, dataset: { stopPid: '10', stopCmd: 'kstuff.elf', stopGuard: 'payload', stopHen: '0' }, innerHTML: '' })", env);
  assert.deepEqual(env.posts, [], "Protected row must not get a stop request even with a forged guard");
  assert.ok(env.toasts.at(-1).msg.includes("protected"));
  void fakeBtn;
}

/* Server marks an unknown system path as system; the UI respects it. */
{
  const env = makeEnv();
  env.state.procs.list = [p(50, "/system/priv/custom_daemon2.elf", { guard: "system" }), p(40, "ps5-exporter.elf", { guard: "payload" })];
  env.el("#proc-hide-system").checked = false;
  env.el("#proc-search").value = "";
  vm.runInContext("renderProcesses()", env);
  const html = env.el("#proc-list").innerHTML;
  assert.ok(!html.includes('data-stop-cmd="/system/priv/custom_daemon2.elf"'));
  assert.ok(html.includes('data-stop-cmd="ps5-exporter.elf"'));
}

/* A service Stop sends an explicit confirm; a payload Stop does not. */
{
  const env = makeEnv();
  env.state.procs.list = [p(30, "ftpsrv.elf", { guard: "service" }), p(40, "ps5-exporter.elf", { guard: "payload" })];
  await vm.runInContext("stopProcess({ disabled: false, dataset: { stopPid: '30', stopCmd: 'ftpsrv.elf', stopGuard: 'service', stopHen: '1' }, innerHTML: '' })", env);
  assert.deepEqual(env.posts, [{ pid: 30, confirm: true }], "Service Stop must carry confirm: true");
  assert.ok(env.confirms.at(-1).includes("nexHEN service"), "Service Stop asks with the service warning first");
  env.posts.length = 0;
  await vm.runInContext("stopProcess({ disabled: false, dataset: { stopPid: '40', stopCmd: 'ps5-exporter.elf', stopGuard: 'payload', stopHen: '0' }, innerHTML: '' })", env);
  assert.deepEqual(env.posts, [{ pid: 40 }], "Payload Stop must not send a service confirm");
}

console.log("Process guard UI checks passed.");
