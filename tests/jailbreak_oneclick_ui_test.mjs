// Checks the one-press jailbreak card on the Jailbreak page:
// markup, bindings, waiting and called-in states, polling and start/stop.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const src = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");

for (const id of ["oneclick-start", "oneclick-stop", "oneclick-ip", "oneclick-steps", "oneclick-log", "oneclick-note", "oneclick-preflight", "oneclick-finish"]) {
  assert.ok(html.includes('id="' + id + '"'), "index.html needs #" + id);
}
assert.ok(html.includes("Jailbreak my PS5 in one press"), "Jailbreak page needs the one-press card");
assert.ok(src.includes('$("#oneclick-start")') && src.includes("startOneclick"), "app.js must bind the start button");
assert.ok(src.includes('$("#oneclick-stop")') && src.includes("stopOneclick"), "app.js must bind the stop button");
assert.ok(src.includes('"/api/autoloader/oneclick"'), "app.js must call the oneclick route");
assert.ok(src.includes("stopOneclickPoll();"), "leaving the Jailbreak page must stop the oneclick poll");

const from = src.indexOf("/* ---------- jailbreak (WebKit Autoloader) ---------- */");
const to = src.indexOf("/* ---------- autoload package ---------- */", from);
assert.ok(from >= 0 && to > from, "Cannot find the jailbreak functions");
const code = src.slice(from, to);

function makeEnv() {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = {
        id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: false,
        scrollTop: 0, scrollHeight: 0,
      };
    }
    return elements[id];
  };
  const gets = [];
  const posts = [];
  const toasts = [];
  const timers = [];
  const state = {
    page: "jailbreak",
    jail: {
      info: null, host: null, timer: null, oneclick: null, oneclickError: "",
      oneclickBusy: false, oneclickTimer: null,
    },
  };
  const ctx = {
    state, elements, el, gets, posts, toasts, timers,
    $: (sel) => el(sel),
    esc: (v) => String(v ?? ""),
    icon: () => "",
    fmtBytes: (n) => n + " B",
    toast: (msg, kind) => toasts.push({ msg, kind }),
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
    apiReplies: {},
    postReplies: {},
    postError: "",
    api: async (url, opts) => {
      if (opts && opts.method === "POST") posts.push(url);
      else gets.push(url);
      const reply = ctx.apiReplies[url];
      if (reply === undefined) throw new Error("Unexpected request " + url);
      return reply;
    },
    postJSON: async (url, body) => {
      if (ctx.postError) throw new Error(ctx.postError);
      posts.push(url + " " + JSON.stringify(body));
      const reply = ctx.postReplies[url];
      if (reply === undefined) throw new Error("Unexpected POST " + url);
      return reply;
    },
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  return ctx;
}

const WAITING = {
  ok: true, running: true, waiting: true, called_in: false, lan_ip: "192.168.1.50",
  dns_note: "Set the PS5 DNS to 192.168.1.50 and open Settings > User's Guide on the PS5.",
  log: "",
  message: "Waiting for your PS5. Set the PS5 DNS to the PC address shown above, then open Settings > User's Guide on the PS5.",
  ready: false, console_ready: false, console_port: 9021, finish_message: "",
  preflight: [
    { key: "tool", label: "Host tool file is in data/autoloader", ok: true, detail: "Found webkit-autoloader-host_v0.9.0.py." },
    { key: "running", label: "Host tool is running on this PC", ok: true, detail: "Running." },
    { key: "port53", label: "Port 53 (DNS) is listening on this PC", ok: true, detail: "The host tool answers on port 53." },
    { key: "port443", label: "Port 443 (HTTPS) is listening on this PC", ok: false, detail: "Nothing listens on port 443. Another program may use it, or Windows blocked it." },
    { key: "ps5", label: "PS5 address is set in Settings", ok: true, detail: "The saved PS5 address is ready." },
  ],
  steps: [
    { done: true, text: "Host tool runs on this PC (ports 53, 443 and 80)." },
    { done: false, text: "PS5 DNS is set to this PC." },
    { done: false, text: "User's Guide is open on the PS5 and the console has called in." },
  ],
};
const CALLED = {
  ...WAITING, called_in: true,
  message: "Your PS5 called in. The jailbreak chain is starting on the TV.",
  log: "PS5 is talking to us (DNS).\nOn the PS5: Settings -> User's Guide",
  steps: WAITING.steps.map((s) => ({ ...s, done: true })),
  console_ready: false,
  finish_message: "Jailbreak chain is still running on the TV.",
};
const FINISHED = {
  ...CALLED, console_ready: true, ready: true,
  finish_message: "Jailbreak finished: the PS5 answers on the ELF loader.",
  preflight: WAITING.preflight.map((p) => ({ ...p, ok: true })),
};
const STOPPED = {
  ...WAITING, running: false, waiting: false, called_in: false,
  message: "The host tool is not running. Press Start and wait for my PS5.",
  steps: WAITING.steps.map((s) => ({ ...s, done: false })),
};

/* Waiting state: IP shown, waiting text, start off, stop shown, first step done. */
{
  const env = makeEnv();
  env.state.jail.oneclick = WAITING;
  vm.runInContext("renderOneclick()", env);
  assert.equal(env.el("#oneclick-ip").textContent, "192.168.1.50");
  assert.equal(env.el("#oneclick-note").hidden, false);
  assert.equal(env.el("#oneclick-note").className, "notice soft");
  assert.ok(env.el("#oneclick-note").innerHTML.includes("Waiting for your PS5"));
  assert.equal(env.el("#oneclick-start").disabled, true);
  assert.equal(env.el("#oneclick-stop").hidden, false);
  assert.equal(env.el("#oneclick-log").hidden, true);
  const steps = env.el("#oneclick-steps").innerHTML;
  assert.ok(steps.includes("Host tool runs on this PC"));
  assert.ok(steps.includes("&#10003;") && steps.includes("Waiting."));
  const pre = env.el("#oneclick-preflight");
  assert.equal(pre.hidden, false);
  assert.ok(pre.innerHTML.includes("Host tool file is in data/autoloader"));
  assert.ok(pre.innerHTML.includes("Port 443 (HTTPS) is listening on this PC"));
  assert.ok(pre.innerHTML.includes("Nothing listens on port 443"));
  assert.ok(pre.innerHTML.includes("&#10003;") && pre.innerHTML.includes("&#10007;"));
  assert.equal(env.el("#oneclick-finish").hidden, true, "finish line stays hidden before the PS5 calls in");
}

/* Finished: green finish line when the PS5 ELF loader answers; chain text before that. */
{
  const env = makeEnv();
  env.state.jail.oneclick = FINISHED;
  vm.runInContext("renderOneclick()", env);
  const fin = env.el("#oneclick-finish");
  assert.equal(fin.hidden, false);
  assert.equal(fin.className, "notice soft");
  assert.ok(fin.innerHTML.includes("Jailbreak finished"));
  assert.ok(fin.innerHTML.includes("answers on the ELF loader"));
  assert.equal(env.el("#oneclick-note").hidden, false);
}
{
  const env = makeEnv();
  env.state.jail.oneclick = CALLED;
  vm.runInContext("renderOneclick()", env);
  const fin = env.el("#oneclick-finish");
  assert.equal(fin.hidden, false);
  assert.ok(fin.innerHTML.includes("Jailbreak chain"));
  assert.ok(fin.innerHTML.includes("still running on the TV"));
  assert.ok(!fin.innerHTML.includes("Jailbreak finished"));
}

/* Called in: clear green note, all steps done, new host log lines shown. */
{
  const env = makeEnv();
  env.state.jail.oneclick = CALLED;
  vm.runInContext("renderOneclick()", env);
  const note = env.el("#oneclick-note");
  assert.equal(note.className, "notice soft");
  assert.ok(note.innerHTML.includes("Your PS5 called in."));
  assert.ok(note.innerHTML.includes("#a9f3d8"));
  assert.ok(note.innerHTML.includes("jailbreak chain is starting on the TV"));
  assert.ok(!env.el("#oneclick-steps").innerHTML.includes("Waiting."));
  assert.ok(env.el("#oneclick-steps").innerHTML.includes("Done."));
  const log = env.el("#oneclick-log");
  assert.equal(log.hidden, false);
  assert.equal(log.textContent, CALLED.log);
  assert.equal(env.el("#oneclick-start").disabled, true);
  assert.equal(env.el("#oneclick-stop").hidden, false);
}

/* Error state: the message shows in an error notice. */
{
  const env = makeEnv();
  env.state.jail.oneclickError = "Download the host tool first.";
  vm.runInContext("renderOneclick()", env);
  const note = env.el("#oneclick-note");
  assert.equal(note.className, "notice err");
  assert.ok(note.innerHTML.includes("Download the host tool first."));
  assert.equal(env.el("#oneclick-start").disabled, false);
  assert.equal(env.el("#oneclick-stop").hidden, true);
}

/* Idle: no data yet, default IP text, note and log hidden. */
{
  const env = makeEnv();
  vm.runInContext("renderOneclick()", env);
  assert.equal(env.el("#oneclick-ip").textContent, "this PC");
  assert.equal(env.el("#oneclick-note").hidden, true);
  assert.equal(env.el("#oneclick-log").hidden, true);
  assert.equal(env.el("#oneclick-steps").hidden, true);
  assert.equal(env.el("#oneclick-preflight").hidden, true);
  assert.equal(env.el("#oneclick-finish").hidden, true);
  assert.equal(env.el("#oneclick-start").disabled, false);
  assert.equal(env.el("#oneclick-stop").hidden, true);
}

/* loadOneclick reads the API and polls every 2 s while running on the Jailbreak page. */
{
  const env = makeEnv();
  env.apiReplies["/api/autoloader/oneclick"] = WAITING;
  await vm.runInContext("loadOneclick", env)(true);
  assert.ok(env.gets.includes("/api/autoloader/oneclick"));
  assert.equal(env.state.jail.oneclick.called_in, false);
  assert.equal(env.timers.at(-1).ms, 2000);
  env.state.page = "processes";
  const before = env.timers.length;
  await vm.runInContext("loadOneclick", env)(true);
  assert.equal(env.timers.length, before, "no poll timer off the Jailbreak page");
  env.state.page = "jailbreak";
  env.apiReplies["/api/autoloader/oneclick"] = CALLED;
  const result = await vm.runInContext("loadOneclick", env)(true);
  assert.equal(result, undefined);
  assert.ok(env.el("#oneclick-note").innerHTML.includes("Your PS5 called in."));
}

/* A quiet load keeps the view when the API fails (old backend). */
{
  const env = makeEnv();
  env.state.jail.oneclick = WAITING;
  await vm.runInContext("loadOneclick", env)(true);
  assert.equal(env.state.jail.oneclickError, "");
  assert.ok(env.el("#oneclick-note").innerHTML.includes("Waiting for your PS5"));
}

/* startOneclick posts, shows a toast and starts polling. */
{
  const env = makeEnv();
  env.postReplies["/api/autoloader/oneclick"] = WAITING;
  await vm.runInContext("startOneclick", env)();
  assert.equal(env.posts[0], '/api/autoloader/oneclick {}');
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.toasts.at(-1).msg, "Host tool started. Waiting for your PS5.");
  assert.equal(env.state.jail.oneclickBusy, false);
  assert.equal(env.el("#oneclick-start").disabled, true);
  assert.equal(env.timers.at(-1).ms, 2000);
  assert.ok(env.el("#oneclick-note").innerHTML.includes("Waiting for your PS5"));
}

/* startOneclick error: clear note, no polling. */
{
  const env = makeEnv();
  env.postError = "Download the host tool first.";
  await vm.runInContext("startOneclick", env)();
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.equal(env.state.jail.oneclickError, "Download the host tool first.");
  assert.equal(env.el("#oneclick-note").className, "notice err");
  assert.ok(env.el("#oneclick-note").innerHTML.includes("Download the host tool first."));
  assert.equal(env.el("#oneclick-start").disabled, false);
  assert.equal(env.timers.length, 0);
}

/* stopOneclick stops the host with the existing route and shows the stopped state. */
{
  const env = makeEnv();
  env.state.jail.oneclick = WAITING;
  const hostData = { running: false, downloaded: true, exit: null, lan_ip: "192.168.1.50", log: "" };
  env.apiReplies["/api/autoloader/host/stop"] = hostData;
  env.apiReplies["/api/autoloader/oneclick"] = STOPPED;
  env.apiReplies["/api/autoloader/host"] = hostData;
  await vm.runInContext("stopOneclick", env)();
  assert.ok(env.posts.includes("/api/autoloader/host/stop"));
  assert.equal(env.toasts.at(-1).msg, "Host tool stopped.");
  assert.equal(env.el("#oneclick-stop").hidden, true);
  assert.equal(env.el("#oneclick-start").disabled, false);
  assert.ok(env.el("#oneclick-note").innerHTML.includes("The host tool is not running"));
  assert.equal(env.timers.length, 0, "a stopped host must not poll");
}
