// Checks the HEN page Restart button state, its confirm step and that the button
// label comes back after a restart request.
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

const henSrc = block("function henRestartInfo(d) {", "function renderHenOptions() {");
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
  const confirms = [];
  const posts = [];
  const state = { page: "hen", hen: { loaded: true, detected: null, detectError: "" } };
  const ctx = {
    state, elements, el, toasts, confirms, posts,
    $: (sel) => el(sel),
    esc, icon,
    postJSON: async (url, body) => { posts.push([url, body]); return { ok: true, message: "Restart sent to nexHEN." }; },
    toast: (msg, kind) => toasts.push({ msg, kind }),
    confirm: (msg) => { confirms.push(msg); return ctx.confirmAnswer; },
    confirmAnswer: true,
  };
  vm.createContext(ctx);
  vm.runInContext(henSrc, ctx);
  return ctx;
}

function hen(id, label, running, supported = false) {
  return { id, label, running, supported, config: running };
}

function detect(runningIds, shellOk = true) {
  return {
    ok: true, shell_ok: shellOk, running_ids: runningIds, shell_error: shellOk ? "" : "off", ftp_error: "",
    detected: [
      hen("nexhen", "nexHEN", runningIds.includes("nexhen"), true),
      hen("etahen", "etaHEN", runningIds.includes("etahen")),
      hen("onionhen", "OnionHEN", runningIds.includes("onionhen")),
    ],
  };
}

/* nexHEN alone: button enabled and labelled. */
{
  const env = makeEnv();
  env.state.hen.detected = detect(["nexhen"]);
  vm.runInContext("renderHenDetect()", env);
  const btn = env.el("#hen-restart");
  assert.equal(btn.disabled, false, "Restart must be enabled when nexHEN runs alone");
  assert.ok(btn.innerHTML.includes("Restart nexHEN"));
  assert.ok(env.el("#hen-restart-note").textContent.includes("Ready"));
}

/* nexHEN runs alone but nexHEN-PS5.elf is missing from the PC payload library: disabled with a clear note. */
{
  const env = makeEnv();
  const d = detect(["nexhen"]);
  d.restart_ready = false;
  d.restart_file = "nexHEN-PS5.elf";
  env.state.hen.detected = d;
  vm.runInContext("renderHenDetect()", env);
  const btn = env.el("#hen-restart");
  assert.equal(btn.disabled, true, "Restart must be disabled when nexHEN-PS5.elf is missing");
  const note = env.el("#hen-restart-note").textContent;
  assert.ok(note.includes("nexHEN-PS5.elf is not in the PC payload library"), "note must say the file is missing");
  assert.ok(note.includes("data/payloads"));
}

/* etaHEN alone, nexHEN with etaHEN, shell off and no HEN: disabled with a reason. */
for (const [name, d, needle] of [
  ["etaHEN alone", detect(["etahen"]), "etaHEN"],
  ["nexHEN and etaHEN", detect(["nexhen", "etahen"]), "etaHEN"],
  ["shell off", detect(["nexhen"], false), "shell server is off"],
  ["no HEN", detect([]), "No running HEN"],
]) {
  const env = makeEnv();
  env.state.hen.detected = d;
  vm.runInContext("renderHenDetect()", env);
  const btn = env.el("#hen-restart");
  assert.equal(btn.disabled, true, name + ": Restart must be disabled");
  assert.ok(env.el("#hen-restart-note").textContent.includes(needle), name + ": note must say " + needle);
}

/* Detection error: disabled and the error is shown. */
{
  const env = makeEnv();
  env.state.hen.detected = null;
  env.state.hen.detectError = "Cannot read the shell list.";
  vm.runInContext("renderHenDetect()", env);
  assert.equal(env.el("#hen-restart").disabled, true);
  assert.ok(env.el("#hen-restart-note").textContent.includes("Cannot read the shell list."));
}

/* Cancel sends nothing; OK posts /api/hen/restart and the button comes back. */
{
  const env = makeEnv();
  env.state.hen.detected = detect(["nexhen"]);
  vm.runInContext("renderHenDetect()", env);
  env.confirmAnswer = false;
  await vm.runInContext("restartHen()", env);
  assert.equal(env.posts.length, 0, "Cancel must not send a restart");
  env.confirmAnswer = true;
  await vm.runInContext("restartHen()", env);
  assert.equal(env.posts.length, 1, "OK must send one restart request");
  assert.equal(env.posts[0][0], "/api/hen/restart");
  assert.equal(env.toasts.at(-1).kind, "ok");
  const btn = env.el("#hen-restart");
  assert.equal(btn.disabled, false, "Button must be enabled again after the request");
  assert.ok(btn.innerHTML.includes("Restart nexHEN"), "Button label must come back after the request");
  assert.ok(!btn.innerHTML.includes("Restarting"), "Spinner label must be gone after the request");
}

console.log("HEN restart UI checks passed.");
