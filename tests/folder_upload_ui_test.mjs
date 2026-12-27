// Checks the Upload folder button and nested target paths for folder uploads.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..");
const src = fs.readFileSync(path.join(root, "web", "app.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web", "index.html"), "utf8");

/* The page has a folder picker beside the file picker. */
assert.ok(/<input id="folder-upload" type="file" webkitdirectory multiple hidden>/.test(html),
  "index.html needs the folder-upload input with webkitdirectory");
assert.ok(html.includes('id="file-upload"'), "the single file upload input must stay");
assert.ok(src.includes('$("#folder-upload")')
  && src.includes("uploadToPs5(files, true)"), "app.js must bind the folder picker");

/* Load the upload helpers from app.js. */
const from = src.indexOf("const UPLOAD_CHUNK");
const to = src.indexOf("async function fileBulk", from);
assert.ok(from >= 0 && to > from, "Cannot find the upload helpers");
const code = src.slice(from, to);

function makeEnv(basePath) {
  const elements = {};
  const el = (id) => {
    if (!elements[id]) elements[id] = { id, innerHTML: "", textContent: "", value: "", checked: false, hidden: false };
    return elements[id];
  };
  const toasts = [], processed = [];
  const state = { files: { path: basePath, uploads: [], selected: new Set(), entries: [] } };
  const ctx = {
    state, elements, toasts, processed, el,
    $: (sel) => el(sel),
    esc: (v) => String(v ?? ""),
    icon: () => "",
    fmtBytes: (n) => String(n) + " B",
    ARCHIVE_EXTS_RE: /\.(zip|7z|rar)$/i,
    joinPath: (a, b) => String(a || "/").replace(/\/+$/, "") + "/" + String(b || "").replace(/^\/+/, ""),
    toast: (msg, kind) => toasts.push({ msg, kind }),
    loadFiles: async () => {},
    refreshStatus: () => {},
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  ctx.processUpload = async (item) => { processed.push(item); item.status = "done"; };
  return ctx;
}

/* Relative paths are cleaned: no empty, dot or parent parts. */
{
  const env = makeEnv("/data/homebrew");
  const rel = vm.runInContext("folderRelPath", env);
  assert.equal(rel({ webkitRelativePath: "MyHomebrew/eboot.bin" }), "MyHomebrew/eboot.bin");
  assert.equal(rel({ webkitRelativePath: "MyHomebrew\\sce_sys\\param.sfo" }), "MyHomebrew/sce_sys/param.sfo");
  assert.equal(rel({ webkitRelativePath: "../evil/x.bin" }), "evil/x.bin");
  assert.equal(rel({ webkitRelativePath: "./a//b.txt" }), "a/b.txt");
  assert.equal(rel({}), "");
}

/* Folder upload keeps the folder tree under the current PS5 folder. */
{
  const env = makeEnv("/data/homebrew");
  env.el("#file-unpack").checked = true;
  const files = [
    { name: "eboot.bin", webkitRelativePath: "MyHomebrew/eboot.bin", size: 10 },
    { name: "param.sfo", webkitRelativePath: "MyHomebrew/sce_sys/param.sfo", size: 20 },
    { name: "pack.zip", webkitRelativePath: "MyHomebrew/pack.zip", size: 30 },
    { name: "x.bin", webkitRelativePath: "../x.bin", size: 5 },
  ];
  const upload = vm.runInContext("uploadToPs5", env);
  await upload(files, true);
  const targets = env.processed.map((u) => u.target);
  assert.deepEqual(targets, [
    "/data/homebrew/MyHomebrew/eboot.bin",
    "/data/homebrew/MyHomebrew/sce_sys/param.sfo",
    "/data/homebrew/MyHomebrew/pack.zip",
    "/data/homebrew/x.bin",
  ]);
  assert.ok(env.processed.every((u) => u.unpack === false), "folder uploads must not unpack archives");
  assert.equal(env.state.files.uploads.length, 4);
  assert.equal(env.toasts.at(-1).msg, "4 uploads finished.");
  assert.equal(env.toasts.at(-1).kind, "ok");
}

/* Single file upload still uses the file name and the unpack switch. */
{
  const env = makeEnv("/data/homebrew");
  env.el("#file-unpack").checked = true;
  const files = [
    { name: "tool.elf", size: 10 },
    { name: "app.zip", size: 30 },
  ];
  const upload = vm.runInContext("uploadToPs5", env);
  await upload(files);
  assert.deepEqual(env.processed.map((u) => u.target), ["/data/homebrew/tool.elf", "/data/homebrew/app.zip"]);
  assert.deepEqual(env.processed.map((u) => u.unpack), [false, true]);
  assert.equal(env.toasts.at(-1).msg, "2 uploads finished.");
}

console.log("Folder upload UI checks passed.");
