// Checks the setup checklist "Send hello payload" button: when it is enabled,
// what it posts and that the note, toast and button come back after a press.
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

const setupSrc = block("function renderSetup() {", "function renderDashboardStatus() {");
const helloSrc = block("async function sendHelloPayload() {", "/* ---------- install history ---------- */");
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";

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
  const state = {
    config: { host: "192.0.2.10" },
    status: { services: [{ id: "elf", up: true }, { id: "ftp", up: true }] },
    lib: [{}],
    selftest: { running: false, result: null, helloBusy: false },
  };
  const ctx = {
    state, elements, el, toasts, posts,
    $: (sel) => el(sel),
    esc, icon,
    postJSON: async (url, body) => {
      posts.push([url, body]);
      if (ctx.postError) throw new Error(ctx.postError);
      return ctx.postReply;
    },
    postReply: {
      ok: true,
      name: "hello_world.elf",
      size: 72984,
      message: "Sent hello_world.elf (71.3 KB) to the ELF loader at 192.0.2.10:9021. The hello sample prints one line on the console and exits by itself.",
      log: ["old line", "hello from payload", "the payload exited"],
    },
    postError: "",
    toast: (msg, kind) => toasts.push({ msg, kind }),
  };
  vm.createContext(ctx);
  vm.runInContext(setupSrc, ctx);
  vm.runInContext(helloSrc, ctx);
  return ctx;
}

/* No PS5 address: the button is off and says why. */
{
  const env = makeEnv();
  env.state.config = { host: "" };
  vm.runInContext("renderSetup()", env);
  const btn = env.el("#setup-hello");
  assert.equal(btn.disabled, true, "No address: the hello button must be off");
  assert.ok(btn.title.includes("PS5 address"), "No address: the title must say to set the address");
}

/* ELF loader off: the button is off and says why. */
{
  const env = makeEnv();
  env.state.status = { services: [{ id: "elf", up: false }] };
  vm.runInContext("renderSetup()", env);
  const btn = env.el("#setup-hello");
  assert.equal(btn.disabled, true, "ELF loader off: the hello button must be off");
  assert.ok(btn.title.includes("ELF loader"), "ELF loader off: the title must name the ELF loader");
}

/* Address and ELF loader on: the button is on. */
{
  const env = makeEnv();
  vm.runInContext("renderSetup()", env);
  const btn = env.el("#setup-hello");
  assert.equal(btn.disabled, false, "Ready: the hello button must be on");
  assert.ok(btn.title.includes("hello_world.elf"));
}

/* Busy: a live refresh must not turn the button back on. */
{
  const env = makeEnv();
  env.state.selftest.helloBusy = true;
  vm.runInContext("renderSetup()", env);
  assert.equal(env.el("#setup-hello").disabled, true);
}

/* Press: posts /api/selftest/hello, shows the message and kernel log tail, button comes back. */
{
  const env = makeEnv();
  vm.runInContext("renderSetup()", env);
  const btn = env.el("#setup-hello");
  btn.innerHTML = "old label";
  await vm.runInContext("sendHelloPayload()", env);
  assert.equal(env.posts.length, 1, "One request per press");
  assert.equal(env.posts[0][0], "/api/selftest/hello");
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.ok(env.toasts.at(-1).msg.startsWith("Sent hello_world.elf"));
  const note = env.el("#setup-hello-note").textContent;
  assert.ok(note.includes("Sent hello_world.elf"), "Note must show the result message");
  assert.ok(note.includes("Last kernel log: hello from payload | the payload exited"), "Note must show the last kernel log lines");
  assert.equal(btn.disabled, false, "Button must be on again after the request");
  assert.equal(btn.innerHTML, "old label", "Button label must come back");
  assert.equal(env.state.selftest.helloBusy, false);
}

/* Error: the toast and the note show the server message; button comes back. */
{
  const env = makeEnv();
  env.state.selftest.helloBusy = false;
  env.postError = "The ELF loader did not answer on port 9021. Turn the ELF loader on in nexHEN (HEN page), then try again.";
  vm.runInContext("renderSetup()", env);
  const btn = env.el("#setup-hello");
  btn.innerHTML = "old label";
  await vm.runInContext("sendHelloPayload()", env);
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.ok(env.toasts.at(-1).msg.includes("ELF loader did not answer"));
  assert.ok(env.el("#setup-hello-note").textContent.includes("ELF loader did not answer"));
  assert.equal(btn.disabled, false);
  assert.equal(btn.innerHTML, "old label");
}

console.log("Setup hello payload UI checks passed.");
