// Checks the ElNino card on the Jailbreak page: info states, host buttons,
// the get-tools request and the start/stop host requests.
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

const elninoSrc = block("/* ---------- elnino (higher firmware jailbreak) ---------- */", "/* ---------- guides (homebrew directory) ---------- */");
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
const icon = () => "";

function makeEnv() {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) {
      elements[id] = { id, innerHTML: "", textContent: "", value: "", checked: false, disabled: false, hidden: false, scrollTop: 0, scrollHeight: 0 };
    }
    return elements[id];
  };
  const toasts = [];
  const posts = [];
  const gets = [];
  const state = { jail: { elnino: null, elninoHost: null, elninoError: "" } };
  const ctx = {
    state, elements, el, toasts, posts, gets,
    $: (sel) => el(sel),
    esc, icon, fmtBytes: (n) => n + " B",
    toast: (msg, kind) => toasts.push({ msg, kind }),
    apiReplies: {},
    apiError: null,
    api: async (url, options) => {
      const method = (options && options.method) || "GET";
      if (ctx.apiError) throw new Error(ctx.apiError);
      if (method === "POST") {
        posts.push(url);
        return ctx.apiReplies[url] || { ok: true };
      }
      gets.push(url);
      const reply = ctx.apiReplies[url];
      if (reply === undefined) throw new Error("Unexpected GET " + url);
      return reply;
    },
  };
  vm.createContext(ctx);
  vm.runInContext(elninoSrc, ctx);
  return ctx;
}

const INFO = {
  ok: true, downloaded: false, supported: ["14.00", "14.10", "14.20", "14.22", "14.23", "14.40", "14.42"],
  dir: "D:/PS5-AIO-Studio/data/elnino", size: 0, page: "https://breadjs.github.io/elnino/",
  publicDns: "45.56.67.85",
};
const HOST = { ok: true, running: false, downloaded: false, lan_ip: "192.168.1.20", log: "" };

/* Not downloaded: tag, buttons and public DNS text. */
{
  const env = makeEnv();
  env.state.jail.elnino = INFO;
  env.state.jail.elninoHost = HOST;
  vm.runInContext("renderElnino()", env);
  assert.equal(env.el("#elnino-tag").textContent, "Not downloaded");
  assert.ok(env.el("#elnino-info").innerHTML.includes("14.42") && env.el("#elnino-info").innerHTML.includes("not saved on this PC yet"));
  assert.ok(env.el("#elnino-host-status").innerHTML.includes("45.56.67.85"));
  assert.equal(env.el("#elnino-host-start").disabled, true, "Start needs the tools");
  assert.equal(env.el("#elnino-download").disabled, false);
  assert.equal(env.el("#elnino-host-stop").hidden, true);
}

/* Downloaded and running. */
{
  const env = makeEnv();
  env.state.jail.elnino = Object.assign({}, INFO, { downloaded: true, size: 2048 });
  env.state.jail.elninoHost = Object.assign({}, HOST, { downloaded: true, running: true, log: "dns start" });
  vm.runInContext("renderElnino()", env);
  assert.equal(env.el("#elnino-tag").textContent, "Tools saved");
  assert.equal(env.el("#elnino-host-ip").textContent, "192.168.1.20");
  assert.ok(env.el("#elnino-host-status").innerHTML.includes("ElNino host is running"));
  assert.ok(env.el("#elnino-host-status").innerHTML.includes("192.168.1.20"));
  assert.equal(env.el("#elnino-download").disabled, true, "No download while the host runs");
  assert.equal(env.el("#elnino-host-start").disabled, true);
  assert.equal(env.el("#elnino-host-stop").hidden, false);
  assert.equal(env.el("#elnino-host-log").hidden, false);
  assert.equal(env.el("#elnino-host-log").textContent, "dns start");
}

/* Info error is shown. */
{
  const env = makeEnv();
  env.state.jail.elninoError = "Server error";
  vm.runInContext("renderElnino()", env);
  assert.equal(env.el("#elnino-tag").textContent, "Check failed");
  assert.ok(env.el("#elnino-info").innerHTML.includes("Server error"));
}

/* Load, download, start and stop use the right routes. */
{
  const env = makeEnv();
  env.apiReplies["/api/elnino/info"] = INFO;
  env.apiReplies["/api/elnino/host"] = HOST;
  await vm.runInContext("loadElnino", env)();
  assert.ok(env.gets.includes("/api/elnino/info") && env.gets.includes("/api/elnino/host"));

  env.apiReplies["/api/elnino/download"] = { ok: true, message: "ElNino tools saved in data/elnino." };
  env.apiReplies["/api/elnino/info"] = Object.assign({}, INFO, { downloaded: true, size: 2048 });
  env.apiReplies["/api/elnino/host"] = Object.assign({}, HOST, { downloaded: true });
  await vm.runInContext("elninoDownload", env)();
  assert.equal(env.posts.at(-1), "/api/elnino/download");
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.el("#elnino-download").disabled, false);

  env.apiReplies["/api/elnino/host/start"] = Object.assign({}, HOST, { downloaded: true, running: true });
  await vm.runInContext("elninoHostAction", env)("start");
  assert.equal(env.posts.at(-1), "/api/elnino/host/start");
  assert.equal(env.toasts.at(-1).kind, "ok");
  assert.equal(env.state.jail.elninoHost.running, true);
  assert.equal(env.el("#elnino-host-start").disabled, true, "Start is off while the host runs");
  assert.equal(env.el("#elnino-host-stop").hidden, false, "Stop shows while the host runs");
  assert.ok(!env.el("#elnino-host-start").innerHTML.includes("Working"), "Spinner label must be gone");

  env.apiReplies["/api/elnino/host/stop"] = Object.assign({}, HOST, { downloaded: true, running: false });
  await vm.runInContext("elninoHostAction", env)("stop");
  assert.equal(env.posts.at(-1), "/api/elnino/host/stop");
  assert.equal(env.state.jail.elninoHost.running, false);

  env.apiError = "Ports 53 and 443 are busy";
  env.apiReplies["/api/elnino/host/start"] = null;
  await vm.runInContext("elninoHostAction", env)("start");
  assert.equal(env.toasts.at(-1).kind, "err");
  assert.ok(env.toasts.at(-1).msg.includes("Ports 53 and 443 are busy"));
}

console.log("ElNino UI checks passed.");
