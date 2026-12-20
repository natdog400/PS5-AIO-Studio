"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const icon = (name) => '<svg class="icon"><use href="#i-' + name + '"></use></svg>';

const FILE_QUICK = [
  ["/", "home", "Root"],
  ["/data", "folder", "/data"],
  ["/data/nexHEN/payloads", "bolt", "payloads"],
  ["/data/nexHEN/pkgs", "pkg", "pkgs"],
  ["/mnt/usb0", "server", "usb0"],
];

const PAGE_META = {
  dashboard: ["Dashboard", "Your PS5 at a glance."],
  jailbreak: ["Jailbreak", "WebKit Autoloader, host tool and autoload.txt."],
  store: ["Store", "PS5 homebrew, one click to install."],
  games: ["Game Dump", "Dump games you own on the PS5, then save them to this PC."],
  installer: ["PKG Installer", "Send a .pkg from this PC to nexHEN's package installer."],
  payloads: ["Payloads", "Your local ELF library. Send one to the ELF loader."],
  processes: ["Processes", "See what runs on your PS5 and stop payloads."],
  hen: ["HEN", "nexHEN services and startup payloads, over FTP."],
  logs: ["Logs", "Live kernel log from your PS5."],
  files: ["Files", "Browse and move files on your PS5 over FTP."],
  guides: ["Guides", "Homebrew, tools and how to get them."],
  settings: ["Settings", "Console address, ports and services."],
};

const PKG_LABELS = {
  uploading: "Uploading",
  waiting: "Queued",
  paused: "Paused",
  installing: "Installing",
  done: "Installed",
  error: "Failed",
};
const PKG_ACTIVE = new Set(["uploading", "waiting", "paused", "installing"]);

const state = {
  config: null,
  status: null,
  catalog: [],
  lib: [],
  payloadQuery: "",
  selftest: { running: false, result: null },
  history: [],
  jail: { info: null, infoError: "", host: null, autoload: null, autoError: "", entries: [], loaded: false, timer: null },
  guides: { items: [], loaded: false, error: "", q: "", cat: "All" },
  files: { path: "/", entries: [], bookmarks: [] },
  page: "dashboard",
  storeFilter: { q: "", cat: "All" },
  storeChecked: null,
  storeLast: {},
  storeLatest: { items: {}, time: 0, loaded: false, loading: false, error: "" },
  storeVersions: {},
  games: {
    data: null, loaded: false, error: "", target: "", replace: false, selected: new Set(), busy: "",
    timer: null, tick: 0, lock: false, copyLock: false, copyHidden: 0, probeUntil: 0, rates: { job: null },
    restore: null,
  },
  pkg: { installer: false, items: [], error: "", deleteAfter: false, loaded: false },
  pkgFiles: [],
  pkgUploading: false,
  pkgUploadName: "",
  pkgUploadIndex: 0,
  pkgUploadTotal: 0,
  procs: { list: [], loaded: false, error: "" },
  hen: { loaded: false, error: "", services: [], entries: [] },
  logs: { lines: [], last: 0, connected: false, error: "", host: "", port: 3232, paused: false, loaded: false, timer: null },
};

/* ---------- helpers ---------- */

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function fmtBytes(size) {
  if (size == null) return "";
  if (size < 1024) return size + " B";
  const units = ["KB", "MB", "GB", "TB"];
  let value = size / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index++;
  }
  return value.toFixed(value >= 100 ? 0 : 1) + " " + units[index];
}

async function api(path, options = {}) {
  const opts = Object.assign({}, options);
  opts.headers = Object.assign({}, options.headers || {}, { "X-Studio": "1" });
  const res = await fetch(path, opts);
  let data = null;
  try {
    data = await res.json();
  } catch (e) {
    data = null;
  }
  if (!res.ok || (data && data.ok === false)) {
    const err = new Error((data && data.error) || "Request failed (" + res.status + ")");
    err.data = data || null;
    err.status = res.status;
    throw err;
  }
  return data;
}

let toastTimer = null;
function toast(message, kind = "ok") {
  const el = $("#toast");
  const duration = kind === "ok" ? 4200 : 7000;
  el.className = "toast show " + kind;
  el.innerHTML =
    '<span class="toast-icon">' + icon(kind === "ok" ? "check" : "alert") + "</span>" +
    '<span class="toast-text">' + esc(message) + "</span>" +
    '<span class="toast-bar" style="animation-duration:' + duration + 'ms"></span>';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = "toast " + kind; }, duration);
}

function animateNumber(el, target) {
  if (!el) return;
  target = Number(target) || 0;
  const from = Number(el.dataset.value || 0);
  el.dataset.value = String(target);
  if (from === target) {
    el.textContent = String(target);
    return;
  }
  const start = performance.now();
  const duration = 550;
  function tick(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = String(Math.round(from + (target - from) * eased));
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

function setSpinning(on) {
  $("#refresh-btn").classList.toggle("spinning", on);
}

function skeletonCards(count, cls) {
  return Array.from({ length: count }, () => '<div class="skeleton ' + (cls || "skeleton-svc") + '"></div>').join("");
}

/* ---------- console status ---------- */

function renderSideConsole() {
  const cfg = state.config || {};
  const services = (state.status && state.status.services) || [];
  const host = cfg.host || "";
  $("#side-host").textContent = host || "Not set";
  $("#side-dots").innerHTML = services.map((s) =>
    '<span class="svc-dot ' + (s.up ? "up" : "down") + '" title="' + esc(s.label) + " (port " + s.port + "): " + (s.up ? "on" : "off") + '"></span>'
  ).join("");

  const on = services.filter((s) => s.up).length;
  const isOn = !!host && on > 0;
  const sidePill = $("#side-state");
  sidePill.textContent = !host ? "Not set" : (isOn ? "Online" : "Offline");
  sidePill.className = "side-pill " + (isOn ? "on" : "off");
  $("#side-console").classList.toggle("online", isOn);

  const top = $("#top-status");
  top.className = "status-pill " + (isOn ? "on" : "off");
  $("#top-status-text").textContent = !host ? "No console set" : (isOn ? "Online - " + on + "/" + services.length : "Offline");

  const stat = $("#stat-console");
  if (stat) stat.textContent = !host ? "Not set" : (isOn ? "Online" : "Offline");
}

async function refreshStatus() {
  setSpinning(true);
  try {
    state.status = await api("/api/status");
  } catch (e) {
    state.status = { host: (state.config && state.config.host) || "", services: [] };
  }
  setSpinning(false);
  renderSideConsole();
  if (state.page === "dashboard") renderDashboardStatus();
  if (state.page === "settings") renderSettingsStatus();
}

function renderServiceCards(host, services) {
  return services.map((s, i) => `
    <div class="svc ${s.up ? "up" : "down"} pop" style="--d:${i * 45}ms">
      <span class="svc-dot ${s.up ? "up" : "down"}"></span>
      <div class="svc-text">
        <div class="svc-name">${esc(s.label)}</div>
        <div class="svc-port">${esc(host)}:${s.port}</div>
      </div>
      <span class="svc-state">${s.up ? "On" : "Off"}</span>
    </div>`).join("");
}

/* ---------- dashboard ---------- */

function renderSetup() {
  const list = $("#setup-list");
  if (!list) return;
  const host = (state.config && state.config.host) || "";
  const services = (state.status && state.status.services) || [];
  const cfg = state.config || {};
  const port = (key, fallback) => cfg[key] || fallback;
  const up = (id) => services.some((s) => s.id === id && s.up);
  const steps = [
    { done: !!host, title: "Set the PS5 address", text: host ? "Using " + host + "." : "Open Settings and enter the IP address of your console, or use Find my PS5." },
    { done: !!host && services.some((s) => s.up), title: "Reach the console", text: "At least one PS5 service answers on the network." },
    { done: up("ftp"), title: "FTP server is on", text: "Needed for the Store, HEN settings and Files (port " + port("ftp_port", 2121) + ")." },
    { done: up("elf"), title: "ELF loader is on", text: "Needed to send payloads (port " + port("elf_port", 9021) + ")." },
    { done: up("installer"), title: "Package installer is on", text: "Needed for the PKG Installer (port " + port("pkg_port", 9090) + ")." },
    { done: up("sh"), title: "Shell server is on", text: "Needed to list and stop payloads on the Processes page (port " + port("sh_port", 2323) + ")." },
    { done: state.lib.length > 0, title: "Add a payload", text: "Add an ELF to your library, or install one from the Store." },
  ];
  const doneCount = steps.filter((s) => s.done).length;
  list.innerHTML = steps.map((s, i) => `
    <li class="setup-item ${s.done ? "done" : ""}">
      <span class="step-num">${s.done ? icon("check") : i + 1}</span>
      <div><b>${esc(s.title)}</b><span>${esc(s.text)}</span></div>
    </li>`).join("");
  const pill = $("#setup-count");
  if (pill) pill.textContent = doneCount + " / " + steps.length + " done";
}

function renderDashboardStatus() {
  const box = $("#dash-services");
  const host = (state.config && state.config.host) || "";
  const hostPill = $("#dash-host");
  if (hostPill) hostPill.textContent = host || "Not set";
  if (!host) {
    box.innerHTML =
      '<div class="notice soft" style="margin:0">' + icon("wifi") +
      "<div><b>No PS5 address is set.</b><span>Open Settings and enter the IP address of your console.</span></div></div>";
    renderSetup();
    return;
  }
  const services = (state.status && state.status.services) || [];
  box.innerHTML = services.length
    ? renderServiceCards(host, services)
    : skeletonCards(6);
  renderSetup();
}

function renderDashboardNumbers() {
  animateNumber($("#stat-payloads"), state.lib.length);
  animateNumber($("#stat-store"), state.catalog.length);
  renderSetup();
}

async function loadDashboard() {
  const results = await Promise.all([
    api("/api/config"),
    api("/api/payloads"),
    api("/api/store"),
  ]);
  state.config = results[0];
  state.lib = results[1].files || [];
  state.catalog = results[2].items || [];
  renderSideConsole();
  renderDashboardStatus();
  renderDashboardNumbers();
  await refreshStatus();
  refreshPkgStatus();
}

/* ---------- store ---------- */

function catClass(cat) {
  const key = String(cat || "").toLowerCase();
  if (key === "hen") return "b-violet";
  if (key === "jailbreak") return "b-amber";
  if (key === "manager") return "b-blue";
  if (key === "tool") return "b-cyan";
  if (key === "server") return "b-green";
  if (key === "store") return "b-pink";
  return "b-gray";
}

function catIcon(cat) {
  const key = String(cat || "").toLowerCase();
  if (key === "hen") return "shield";
  if (key === "jailbreak") return "unlock";
  if (key === "manager") return "dashboard";
  if (key === "tool") return "bolt";
  if (key === "server") return "server";
  if (key === "store") return "store";
  return "pkg";
}

async function loadStore() {
  renderStoreCats();
  const grid = $("#store-grid");
  grid.innerHTML = Array.from({ length: 6 }, () => '<div class="skeleton skeleton-card"></div>').join("");
  try {
    const data = await api("/api/store");
    state.catalog = data.items || [];
  } catch (e) {
    grid.innerHTML = '<div class="empty-state">' + icon("alert") + "<b>Cannot load the store</b><span>" + esc(e.message) + "</span></div>";
    throw e;
  }
  renderStoreCats();
  renderStore();
  loadStoreLatest(false);
}

function renderStoreCats() {
  const order = ["Store", "Jailbreak", "HEN", "Manager", "Server", "Tool"];
  const rank = (c) => (order.includes(c) ? order.indexOf(c) : order.length);
  const cats = ["All", ...Array.from(new Set(state.catalog.map((i) => i.category || "Other")))
    .sort((a, b) => rank(a) - rank(b) || a.localeCompare(b))];
  $("#store-cats").innerHTML = cats.map((c) =>
    `<button class="chip ${state.storeFilter.cat === c ? "active" : ""}" data-cat="${esc(c)}">${esc(c)}</button>`).join("");
}

const STORE_LATEST_TTL = 6 * 60 * 60 * 1000; // the server caches GitHub answers for 30 minutes

async function loadStoreLatest(refresh) {
  const st = state.storeLatest;
  if (st.loading) return;
  if (!refresh && st.loaded && Date.now() - st.time < STORE_LATEST_TTL) { renderStore(); return; }
  const btn = $("#store-latest");
  const info = $("#store-latest-info");
  st.loading = true;
  if (btn) {
    btn.disabled = true;
    btn.dataset.old = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span><span>Checking GitHub...</span>';
  }
  if (info) info.textContent = "";
  try {
    const data = await api("/api/store/latest" + (refresh ? "?refresh=1" : ""));
    st.items = data.items || {};
    st.time = Date.now();
    st.loaded = true;
    st.error = "";
    if (info) {
      info.textContent = data.failed
        ? data.checked + " of " + Object.keys(st.items).length + " latest versions found; " + data.failed + " failed."
        : "Latest versions of " + data.checked + " items.";
    }
  } catch (e) {
    st.error = e.message;
    if (info) info.textContent = "Version check failed: " + e.message;
    if (refresh) toast(e.message, "err");
  }
  st.loading = false;
  if (btn) {
    btn.disabled = false;
    if (btn.dataset.old) btn.innerHTML = btn.dataset.old;
  }
  renderStore();
}

async function toggleVersions(btn) {
  const id = btn.dataset.versions;
  const vp = state.storeVersions[id] || (state.storeVersions[id] = { open: false, loading: false, error: "", releases: [], latest: "" });
  vp.open = !vp.open;
  renderStore();
  if (!vp.open || vp.releases.length || vp.loading) return;
  vp.loading = true;
  vp.error = "";
  renderStore();
  try {
    const data = await api("/api/store/releases?id=" + encodeURIComponent(id));
    vp.releases = data.releases || [];
    vp.latest = data.latest || "";
  } catch (e) {
    vp.error = e.message;
  }
  vp.loading = false;
  renderStore();
}

function versionButtons(i, rel, isApp, hasHost, noHostTip) {
  const id = esc(i.id);
  const tag = esc(rel.tag);
  const lock = hasHost ? ` title="Install ${esc(rel.tag)} from GitHub."` : noHostTip;
  if (isApp) {
    return `<button class="btn btn-soft btn-sm" type="button" data-install="${id}" data-mode="ps5" data-tag="${tag}"${lock}>${icon("download")}<span>Install app</span></button>
      <button class="btn btn-ghost btn-sm" type="button" data-install="${id}" data-mode="library" data-tag="${tag}" title="Download the .zip of this version only.">${icon("download")}<span>Zip</span></button>`;
  }
  return `<button class="btn btn-soft btn-sm" type="button" data-install="${id}" data-mode="run" data-tag="${tag}"${lock}>${icon("play")}<span>Install + Run</span></button>
    <button class="btn btn-ghost btn-sm" type="button" data-install="${id}" data-mode="ps5" data-tag="${tag}"${lock}>${icon("download")}<span>Install</span></button>
    <button class="btn btn-ghost btn-sm" type="button" data-install="${id}" data-mode="library" data-tag="${tag}" title="Download this version to the payload library on this PC.">${icon("download")}<span>Library</span></button>`;
}

function renderStore() {
  const q = state.storeFilter.q.toLowerCase();
  const cat = state.storeFilter.cat;
  const items = state.catalog.filter((i) => {
    if (cat !== "All" && (i.category || "Other") !== cat) return false;
    if (!q) return true;
    return (i.name + " " + i.author + " " + i.description).toLowerCase().includes(q);
  });
  const hasHost = !!(state.config && state.config.host);
  const noHostTip = 'title="Set your PS5 address in Settings first" disabled';
  const grid = $("#store-grid");
  if (!items.length) {
    grid.innerHTML = '<div class="empty-state">' + icon("search") + "<b>No homebrew found</b><span>Try another search or category.</span></div>";
    return;
  }
  grid.innerHTML = items.map((i, idx) => {
    const chk = state.storeChecked && state.storeChecked[i.id];
    let stateBadge = "";
    if (chk && !chk.error && chk.installed) {
      if (String(chk.kind || i.kind || "").toLowerCase() === "app") {
        stateBadge = '<span class="badge b-green" title="eboot.bin is on the PS5. Press Install app to update it to the latest release.">Installed</span>';
      } else {
        stateBadge = chk.update
          ? '<span class="badge b-amber" title="The file on the PS5 is a different size than the latest release. Press Install to update.">Update</span>'
          : '<span class="badge b-green" title="The latest release is on your PS5.">Installed</span>';
      }
    }
    const latest = state.storeLatest.items[i.id];
    const latestOk = latest && !latest.error;
    const last = state.storeLast[i.id];
    const hashHtml = last
      ? `<div class="store-hash"><span class="badge b-green" title="SHA-256 of the file from the last download in this session.">SHA-256</span><code>${esc(last.sha256)}</code><button class="btn btn-soft btn-sm" type="button" data-copy-hash="${esc(last.sha256)}">Copy</button></div>`
      : "";
    const isApp = String(i.kind || "").toLowerCase() === "app";
    const actions = isApp
      ? `<button class="btn btn-primary btn-grow" data-install="${esc(i.id)}" data-mode="ps5" ${hasHost ? "" : noHostTip}>${icon("download")}<span>Install app</span></button>
        <button class="btn btn-soft" data-install="${esc(i.id)}" data-mode="library" title="Download the .zip only. It is saved in data/apps on this PC.">${icon("download")}<span>Zip only</span></button>`
      : `<button class="btn btn-primary btn-grow" data-install="${esc(i.id)}" data-mode="run" ${hasHost ? "" : noHostTip}>${icon("play")}<span>Install + Run</span></button>
        <button class="btn btn-soft" data-install="${esc(i.id)}" data-mode="ps5" ${hasHost ? "" : noHostTip}>${icon("download")}<span>Install</span></button>
        <button class="btn btn-ghost btn-icon" data-install="${esc(i.id)}" data-mode="library" title="Download to payload library">${icon("download")}</button>`;
    const versionsBtn = `<button class="btn btn-ghost btn-sm" type="button" data-versions="${esc(i.id)}" aria-expanded="${state.storeVersions[i.id] && state.storeVersions[i.id].open ? "true" : "false"}">${icon("archive")}<span>${state.storeVersions[i.id] && state.storeVersions[i.id].open ? "Hide versions" : "Versions"}</span></button>`;
    const customBtns = i.custom
      ? `<button class="btn btn-ghost btn-sm" type="button" data-edit-custom="${esc(i.id)}" title="Edit this custom item">${icon("edit")}<span>Edit</span></button>
        <button class="btn btn-ghost btn-sm" type="button" data-delete-custom="${esc(i.id)}" title="Remove this custom item">${icon("trash")}<span>Remove</span></button>`
      : "";
    const customBadge = i.custom
      ? '<span class="badge b-cyan" title="Added on this PC in data/custom_catalog.json.">Custom</span>'
      : "";
    const latestBadge = latestOk
      ? `<span class="badge b-blue" title="Newest release file on GitHub: ${esc(latest.name)}">Latest ${esc(latest.tag)}</span>`
      : "";
    const latestHtml = latestOk
      ? `<div class="store-latest"><span class="muted small">Newest file: <b>${esc(latest.name)}</b>${latest.size ? " &middot; " + fmtBytes(latest.size) : ""}${latest.published ? " &middot; " + esc(String(latest.published).slice(0, 10)) : ""}</span>${latest.prerelease ? '<span class="badge b-amber" title="The project has no stable release with a file yet.">Pre-release</span>' : ""}</div>`
      : (latest && latest.error ? `<div class="store-latest"><span class="muted small">Version check: ${esc(latest.error)}</span></div>` : "");
    const vp = state.storeVersions[i.id];
    let versionsHtml = "";
    if (vp && vp.open) {
      if (vp.loading) {
        versionsHtml = '<div class="store-versions"><div class="skeleton skeleton-row"></div></div>';
      } else if (vp.error) {
        versionsHtml = '<div class="store-versions"><span class="muted small">' + esc(vp.error) + "</span></div>";
      } else {
        const rows = (vp.releases || []).map((r) => `
          <div class="store-ver-row">
            <div class="store-ver-text"><b>${esc(r.tag)}</b>${r.latest ? ' <span class="badge b-green" title="The newest stable release.">Latest</span>' : ""}${r.prerelease ? ' <span class="badge b-amber">Pre-release</span>' : ""}<span class="muted small">${esc(r.name)}${r.size ? " &middot; " + fmtBytes(r.size) : ""}${r.published ? " &middot; " + esc(String(r.published).slice(0, 10)) : ""}</span></div>
            <div class="store-ver-actions">${versionButtons(i, r, isApp, hasHost, noHostTip)}</div>
          </div>`).join("");
        versionsHtml = `<div class="store-versions">
          <div class="store-versions-head"><b>Versions of ${esc(i.name)}</b><span class="muted small">Newest first. Press a button to install that version on this PC or on the PS5.</span></div>
          ${rows || '<span class="muted small">No release with a matching file was found.</span>'}
        </div>`;
      }
    }
    return `
    <article class="card store-card pop" style="--d:${Math.min(idx, 10) * 55}ms">
      <div class="store-top">
        <div class="store-icon ${catClass(i.category)}">${icon(catIcon(i.category))}</div>
        <div class="store-title">
          <h3>${esc(i.name)}</h3>
          <div class="muted small">by ${esc(i.author)}</div>
        </div>
        <div class="store-badges">
          ${customBadge}
          <span class="badge ${catClass(i.category)}">${esc(i.category || "Other")}</span>
          ${latestBadge}
          ${stateBadge}
        </div>
      </div>
      <p class="store-desc">${esc(i.description)}</p>
      <a class="store-repo" href="https://github.com/${esc(i.repo)}" target="_blank" rel="noopener">${icon("link")}<span>${esc(i.repo)}</span></a>
      ${latestHtml}
      <div class="store-actions">${actions}</div>
      <div class="store-more">${customBtns}${versionsBtn}</div>
      ${versionsHtml}
      ${hashHtml}
    </article>`;
  }).join("");
}

async function installItem(btn) {
  if (btn.disabled) return;
  const id = btn.dataset.install;
  const mode = btn.dataset.mode;
  const tag = btn.dataset.tag || "";
  const card = btn.closest(".store-card");
  $$("button", card).forEach((b) => { b.disabled = true; });
  btn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
  try {
    const res = await api("/api/store/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(tag ? { id, mode, tag } : { id, mode }),
    });
    const parts = [res.message];
    if (res.sha256) {
      state.storeLast[id] = { sha256: res.sha256, size: res.size, tag: res.tag };
      parts.push("SHA-256: " + res.sha256.slice(0, 16) + "..." + (res.verified ? " (matches GitHub)" : "") + " Full hash is on the card.");
    }
    toast(parts.join(" "), "ok");
    if (state.storeChecked && mode !== "library") {
      state.storeChecked[id] = {
        tag: res.tag, name: res.asset, size: res.size, installed: true, update: false, size_on_ps5: res.size,
      };
    }
  } catch (e) {
    toast(e.message, "err");
  }
  renderStore();
  try {
    await loadPayloadsData();
    renderDashboardNumbers();
  } catch (e) {
    /* the store result is already shown; ignore a library refresh error */
  }
}

async function checkInstalled() {
  const btn = $("#store-check");
  const info = $("#store-check-info");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  try {
    const data = await api("/api/store/installed");
    state.storeChecked = data.items || {};
    renderStore();
    const vals = Object.values(state.storeChecked).filter((v) => v && !v.error);
    const n = vals.filter((v) => v.installed).length;
    const u = vals.filter((v) => v.update).length;
    info.textContent = n
      ? n + " installed" + (u ? ", " + u + " update" + (u === 1 ? "" : "s") + " available" : "")
      : "No store items found on the PS5 yet.";
    toast(n
      ? "Checked the PS5. " + n + " store item" + (n === 1 ? " is" : "s are") + " installed."
      : "Checked the PS5. No store items are installed yet.", "ok");
  } catch (e) {
    state.storeChecked = null;
    info.textContent = "";
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- custom store items ---------- */

function storeDefaultDir(kind) {
  return kind === "app" ? "/data/homebrew" : "/data/nexHEN/payloads";
}

function syncStoreKind(autoDir) {
  const kind = $("#si-kind").value;
  const appIdField = $("#si-appid-field");
  if (appIdField) appIdField.hidden = kind !== "app";
  const dir = $("#si-install-dir");
  if (dir && autoDir) dir.value = storeDefaultDir(kind);
  const asset = $("#si-asset");
  if (asset) asset.placeholder = kind === "app" ? "\\.zip$" : "\\.elf$";
}

function openStoreEditor(item) {
  const modal = $("#store-item-modal");
  const edit = item && item.custom ? item : null;
  const isApp = edit && String(edit.kind || "").toLowerCase() === "app";
  $("#store-item-title").textContent = edit ? "Edit " + edit.name : "Add a store item";
  $("#si-edit-id").value = edit ? edit.id : "";
  $("#si-name").value = edit ? edit.name : "";
  $("#si-author").value = edit ? edit.author || "" : "";
  $("#si-category").value = edit ? edit.category || "Tool" : "Tool";
  $("#si-kind").value = isApp ? "app" : "elf";
  $("#si-repo").value = edit ? edit.repo : "";
  $("#si-asset").value = edit ? edit.asset || "" : "";
  $("#si-install-dir").value = edit ? edit.install_dir || storeDefaultDir(isApp ? "app" : "elf") : storeDefaultDir("elf");
  $("#si-appid").value = edit ? edit.app_id || "" : "";
  $("#si-desc").value = edit ? edit.description || "" : "";
  $("#si-delete").hidden = !edit;
  const box = $("#si-probe-box");
  box.hidden = true;
  box.innerHTML = "";
  syncStoreKind(false);
  modal.hidden = false;
  setTimeout(() => $("#si-name").focus(), 30);
}

function closeStoreEditor() {
  const modal = $("#store-item-modal");
  if (modal) modal.hidden = true;
}

function assetPatternFor(name) {
  return "^" + String(name).replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "$";
}

function applyProbeAsset(name) {
  const lower = String(name || "").toLowerCase();
  $("#si-asset").value = assetPatternFor(name);
  if (lower.endsWith(".zip")) {
    $("#si-kind").value = "app";
    $("#si-install-dir").value = storeDefaultDir("app");
    const m = String(name).match(/^([A-Za-z]{4}\d{5})\.zip$/);
    if (m) $("#si-appid").value = m[1];
  } else if (lower.endsWith(".elf") || lower.endsWith(".bin")) {
    $("#si-kind").value = "elf";
    $("#si-install-dir").value = storeDefaultDir("elf");
  }
  syncStoreKind(false);
  toast("Release file match set to " + name + ".", "ok");
}

async function probeStoreRepo() {
  const repo = $("#si-repo").value.trim();
  const box = $("#si-probe-box");
  if (!repo) {
    toast("Enter the GitHub repository first.", "err");
    return;
  }
  const btn = $("#si-probe");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  box.hidden = false;
  box.innerHTML = '<div class="muted small">Asking GitHub for the releases of ' + esc(repo) + '...</div>';
  try {
    const data = await api("/api/store/probe?repo=" + encodeURIComponent(repo));
    const releases = data.releases || [];
    if (!releases.length) {
      box.innerHTML = '<div class="notice soft">' + icon("alert") + "<div><b>No releases found</b><span>" + esc(data.repo) + " has no published releases yet. The Store needs a GitHub release with a file.</span></div></div>";
    } else {
      box.innerHTML = releases.map((rel) => {
        const assets = (rel.assets || []).filter((a) => a && a.name).map((a) =>
          `<button class="chip si-asset" type="button" data-probe-asset="${esc(a.name)}" title="Use this file in the release file match">${esc(a.name)}${a.size ? " &middot; " + fmtBytes(a.size) : ""}</button>`).join("");
        return `<div class="si-release">
          <div class="si-release-head"><b>${esc(rel.tag || rel.name)}</b>${rel.prerelease ? ' <span class="badge b-amber">Pre-release</span>' : ""}<span class="muted small">${rel.published ? esc(String(rel.published).slice(0, 10)) : ""}</span></div>
          <div class="si-assets">${assets || '<span class="muted small">No files in this release.</span>'}</div>
        </div>`;
      }).join("");
    }
  } catch (e) {
    box.innerHTML = '<div class="notice err">' + icon("alert") + "<div><b>GitHub check failed</b><span>" + esc(e.message) + "</span></div></div>";
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function saveStoreItem(ev) {
  ev.preventDefault();
  const btn = $("#si-save");
  if (btn.disabled) return;
  const payload = {
    edit_id: $("#si-edit-id").value,
    name: $("#si-name").value.trim(),
    author: $("#si-author").value.trim(),
    category: $("#si-category").value,
    kind: $("#si-kind").value,
    repo: $("#si-repo").value.trim(),
    asset: $("#si-asset").value.trim(),
    install_dir: $("#si-install-dir").value.trim(),
    app_id: $("#si-appid").value.trim(),
    description: $("#si-desc").value.trim(),
  };
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const data = await api("/api/store/custom/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.storeLatest = { items: {}, time: 0, loaded: false, loading: false, error: "" };
    closeStoreEditor();
    toast(data.item.name + " saved to the Store.", "ok");
    await loadStore();
    renderDashboardNumbers();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function deleteCustomItem(id) {
  const item = state.catalog.find((c) => c.id === id);
  if (!confirm("Remove " + (item ? item.name : id) + " from your custom Store items?")) return;
  try {
    await api("/api/store/custom/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    });
    closeStoreEditor();
    delete state.storeVersions[id];
    if (state.storeChecked) delete state.storeChecked[id];
    state.storeLatest = { items: {}, time: 0, loaded: false, loading: false, error: "" };
    toast("Custom item removed.", "ok");
    await loadStore();
    renderDashboardNumbers();
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- payloads ---------- */

async function loadPayloadsData() {
  const data = await api("/api/payloads");
  state.lib = data.files || [];
}

async function loadPayloads() {
  const body = $("#payload-list");
  body.innerHTML = Array.from({ length: 3 }, () =>
    '<tr><td colspan="4" class="empty-cell"><div class="skeleton skeleton-row"></div></td></tr>').join("");
  await loadPayloadsData();
  renderPayloads();
}

function renderPayloads() {
  const body = $("#payload-list");
  const q = (state.payloadQuery || "").trim().toLowerCase();
  const all = state.lib;
  const files = q ? all.filter((f) => f.name.toLowerCase().includes(q)) : all;
  const count = $("#payload-count");
  if (count) count.textContent = all.length ? files.length + " of " + all.length + " payloads" : "";
  if (!all.length) {
    body.innerHTML = '<tr><td colspan="4" class="empty-cell"><div class="empty-state">' + icon("bolt") +
      "<b>No payloads yet</b><span>Add an ELF file with the button above, or drop it on the box. Try <code>hello-world/hello_world.elf</code>.</span></div></td></tr>";
    return;
  }
  if (!files.length) {
    body.innerHTML = '<tr><td colspan="4" class="empty-cell"><div class="empty-state">' + icon("search") +
      "<b>No payloads match</b><span>Clear the search to see all payloads.</span></div></td></tr>";
    return;
  }
  body.innerHTML = files.map((f, idx) => `
    <tr style="--d:${Math.min(idx, 20) * 35}ms">
      <td><span class="fname">${icon("bolt")}<span class="fname-text">${esc(f.name)}</span></span></td>
      <td><span class="pill">${fmtBytes(f.size)}</span></td>
      <td class="muted">${esc(f.modified || "")}</td>
      <td><div class="row-actions">
        <button class="btn btn-primary btn-sm" data-send="${esc(f.name)}">${icon("play")}<span>Send to PS5</span></button>
        <a class="btn btn-ghost btn-icon btn-sm" href="/api/payloads/download?name=${encodeURIComponent(f.name)}" title="Download">${icon("download")}</a>
        <button class="btn btn-ghost btn-icon btn-sm danger" data-del-payload="${esc(f.name)}" title="Delete">${icon("trash")}</button>
      </div></td>
    </tr>`).join("");
}

async function sendPayload(btn) {
  if (btn.disabled) return;
  const name = btn.dataset.send;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Sending...</span>';
  try {
    const res = await api("/api/payloads/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    toast(res.message, "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function uploadPayloads(files) {
  let added = 0;
  for (const file of files) {
    if (!/\.(elf|bin)$/i.test(file.name)) {
      toast(file.name + ": pick an .elf or .bin file.", "err");
      continue;
    }
    try {
      await api("/api/payloads/upload?name=" + encodeURIComponent(file.name), { method: "POST", body: file });
      added++;
    } catch (e) {
      toast(file.name + ": " + e.message, "err");
    }
  }
  if (added) toast(added === 1 ? "Payload added to your library." : added + " payloads added to your library.", "ok");
  await loadPayloads();
  renderDashboardNumbers();
}

/* ---------- PKG installer ---------- */

let pkgTimer = null;

function startPkgPolling() {
  stopPkgPolling();
  pkgTimer = setInterval(() => {
    if (state.page === "installer") refreshPkgStatus();
  }, 1000);
}

function stopPkgPolling() {
  if (pkgTimer) {
    clearInterval(pkgTimer);
    pkgTimer = null;
  }
}

async function refreshPkgStatus() {
  let data;
  try {
    data = await api("/api/pkg/status");
  } catch (e) {
    data = { installer: false, items: [], error: e.message };
  }
  state.pkg = {
    installer: !!data.installer,
    items: data.items || [],
    error: data.error || "",
    deleteAfter: !!data.deleteAfter,
    loaded: true,
  };
  const items = state.pkg.items;
  const active = items.filter((i) => PKG_ACTIVE.has(i.state)).length;
  const badge = $("#nav-installer-badge");
  badge.hidden = active === 0;
  badge.textContent = String(active);
  const queueStat = $("#stat-queue");
  if (state.pkg.installer) {
    animateNumber(queueStat, active);
  } else {
    queueStat.textContent = "0";
    queueStat.dataset.value = "0";
  }
  if (state.page === "installer") renderPkg();
}

function pkgActionsHtml(it, st) {
  const id = it.id;
  const btn = (action, label, iconName, cls) =>
    `<button class="btn btn-soft btn-sm ${cls || ""}" type="button" data-pkg-action="${action}" data-id="${id}">${icon(iconName)}<span>${label}</span></button>`;
  const parts = [];
  if (st === "waiting" || st === "installing") parts.push(btn("pause", "Pause", "pause"));
  if (st === "paused") parts.push(btn("resume", "Resume", "play"));
  if (st === "error") parts.push(btn("retry", "Retry", "refresh"));
  if (PKG_ACTIVE.has(it.state)) parts.push(btn("cancel", "Cancel", "x"));
  if (st === "done" || st === "error") parts.push(btn("remove", "Remove", "trash", "danger"));
  return parts.join("");
}

function pkgItemHtml(it, idx) {
  const st = PKG_LABELS[it.state] ? it.state : "waiting";
  const name = it.label || (it.target || "").split("/").pop() || "package.pkg";
  const iconName = st === "done" ? "check" : st === "error" ? "x" : "pkg";
  return `
    <div class="q-item state-${st} pop" style="--d:${Math.min(idx, 8) * 50}ms" data-item="${it.id}">
      <div class="q-icon">${icon(iconName)}</div>
      <div class="q-info">
        <div class="q-title">
          <span class="q-name">${esc(name)}</span>
          <span class="q-state state-${st}">${esc(PKG_LABELS[st] || st)}</span>
        </div>
        <div class="q-target">${esc(it.target)}</div>
        <div class="bar"><div class="bar-fill" data-fill></div></div>
        <div class="q-meta"><span data-bytes></span><span data-msg class="q-msg"></span></div>
      </div>
      <div class="q-side">
        <div class="q-pct" data-pct>0%</div>
        <div class="q-actions">${pkgActionsHtml(it, st)}</div>
      </div>
    </div>`;
}

function updatePkgQueue() {
  const wrap = $("#pkg-queue");
  const items = state.pkg.items || [];
  if (!items.length) {
    wrap.dataset.sig = "";
    wrap.innerHTML = '<div class="empty-state">' + icon("pkg") + "<b>Nothing in the queue</b><span>Choose a .pkg above. Upload and install progress will show here.</span></div>";
    return;
  }
  const sig = items.map((i) => i.id + "|" + i.state).join(",");
  if (wrap.dataset.sig !== sig) {
    wrap.innerHTML = items.map(pkgItemHtml).join("");
    wrap.dataset.sig = sig;
  }
  for (const it of items) {
    const el = wrap.querySelector('[data-item="' + it.id + '"]');
    if (!el) continue;
    let pct = Number(it.pct) || 0;
    if (it.state === "done") pct = 100;
    pct = Math.max(0, Math.min(100, pct));
    const fill = el.querySelector("[data-fill]");
    if (fill && !fill.dataset.set) {
      fill.dataset.set = "1";
      requestAnimationFrame(() => { fill.style.width = pct.toFixed(1) + "%"; });
    } else if (fill) {
      fill.style.width = pct.toFixed(1) + "%";
    }
    const pctEl = el.querySelector("[data-pct]");
    if (pctEl) pctEl.textContent = Math.round(pct) + "%";
    const bytesEl = el.querySelector("[data-bytes]");
    if (bytesEl) bytesEl.textContent = it.size > 0 ? fmtBytes(it.sent || 0) + " / " + fmtBytes(it.size) : "";
    const msgEl = el.querySelector("[data-msg]");
    if (msgEl) msgEl.textContent = it.msg || "";
  }
}

function updatePkgProgress() {
  const fill = $("#pkg-progress-fill");
  const text = $("#pkg-progress-text");
  const pctEl = $("#pkg-progress-pct");
  const name = state.pkgUploadName || "";
  const prefix = state.pkgUploadTotal > 1 ? "File " + (state.pkgUploadIndex + 1) + " of " + state.pkgUploadTotal + " (" + name + "): " : "";
  const mine = (state.pkg.items || []).find((i) => i.label === name || (i.target || "").endsWith("/" + name));
  let pct = null;
  let label = prefix + "Sending to PS5...";
  if (mine) {
    if (mine.state === "uploading" && mine.size > 0) {
      pct = Math.max(0, Math.min(100, ((mine.sent || 0) / mine.size) * 100));
      label = prefix + "Sending to PS5... " + fmtBytes(mine.sent || 0) + " of " + fmtBytes(mine.size);
    } else if (mine.state !== "uploading") {
      pct = 100;
      label = prefix + "Upload done. The PS5 installer is taking it from here...";
    } else {
      pct = 0;
    }
  }
  if (pct === null) {
    fill.style.width = "";
    fill.classList.add("indeterminate");
    pctEl.textContent = "0%";
  } else {
    fill.classList.remove("indeterminate");
    fill.style.width = pct.toFixed(1) + "%";
    pctEl.textContent = Math.round(pct) + "%";
  }
  text.textContent = label;
}

function renderPkg() {
  const cfg = state.config || {};
  const host = cfg.host || "";
  const port = cfg.pkg_port || 9090;

  const notice = $("#pkg-notice");
  let noticeKind = "";
  let noticeHtml = "";
  if (!host) {
    noticeKind = "warn";
    noticeHtml =
      icon("wifi") +
      "<div><b>No PS5 address is set.</b><span>Open Settings and enter the IP address of your console to install packages.</span></div>" +
      '<button class="btn btn-soft btn-sm" data-goto="settings">Open Settings</button>';
  } else if (state.pkg.loaded && !state.pkg.installer) {
    noticeKind = "err";
    noticeHtml =
      icon("alert") +
      "<div><b>nexHEN's package installer is not answering at " + esc(host) + ":" + port + ".</b>" +
      "<span>Check that the PS5 is on and nexHEN is loaded. Then press Retry.</span></div>" +
      '<button class="btn btn-soft btn-sm" data-pkg-retry>' + icon("refresh") + "<span>Retry</span></button>";
  }
  notice.className = "notice " + noticeKind;
  notice.innerHTML = noticeHtml;
  notice.hidden = !noticeHtml;

  const drop = $("#pkg-drop");
  const idle = $("#pkg-drop-idle");
  const fileBox = $("#pkg-drop-file");
  const prog = $("#pkg-progress");
  const ready = !!host && state.pkg.installer;
  if (state.pkgUploading) {
    drop.classList.add("busy");
    idle.hidden = true;
    fileBox.hidden = true;
    prog.hidden = false;
    updatePkgProgress();
  } else {
    drop.classList.remove("busy");
    prog.hidden = true;
    if (state.pkgFiles.length) {
      idle.hidden = true;
      fileBox.hidden = false;
      const many = state.pkgFiles.length > 1;
      const total = state.pkgFiles.reduce((sum, f) => sum + f.size, 0);
      $("#pkg-file-name").textContent = many ? many + " packages ready" : state.pkgFiles[0].name;
      $("#pkg-file-size").textContent = fmtBytes(total) + (host ? " - goes to " + host + ":" + port : "");
      const send = $("#pkg-send");
      send.disabled = !ready;
      send.title = ready ? "" : "The PS5 package installer is not ready.";
      send.innerHTML = icon("upload") + "<span>" + (many ? "Send all (" + many + ")" : "Send to PS5") + "</span>";
      const list = $("#pkg-file-list");
      list.hidden = !many;
      if (many) {
        list.innerHTML = state.pkgFiles.map((f, i) => `
          <div class="pkg-file-row">
            <span class="fname">${icon("pkg")}<span class="fname-text">${esc(f.name)}</span></span>
            <span class="pill">${fmtBytes(f.size)}</span>
            <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-pkg-remove-file="${i}" title="Remove">${icon("x")}</button>
          </div>`).join("");
      }
    } else {
      idle.hidden = false;
      fileBox.hidden = true;
    }
  }

  const targetGo = $("#pkg-target-go");
  if (targetGo) {
    targetGo.disabled = !ready;
    targetGo.title = ready ? "" : "The PS5 package installer is not ready.";
  }
  const delBtn = $("#pkg-delafter");
  if (delBtn) {
    delBtn.disabled = !state.pkg.installer;
    delBtn.classList.toggle("toggle-on", !!state.pkg.deleteAfter);
    delBtn.innerHTML = icon("trash") + "<span>Delete .pkg after install: " + (state.pkg.deleteAfter ? "On" : "Off") + "</span>";
  }

  updatePkgQueue();
  const hasFinished = (state.pkg.items || []).some((i) => i.state === "done" || i.state === "error");
  $("#pkg-clear").disabled = !hasFinished;
  $("#pkg-live").className = "live-dot" + (host && state.pkg.installer ? " on" : "");
  $("#pkg-live-text").textContent = !host
    ? "Set the PS5 address to see the queue."
    : state.pkg.installer
      ? "Live view of nexHEN's queue, updated every second."
      : "Waiting for nexHEN's package installer...";
}

function handlePkgFiles(files) {
  if (state.pkgUploading) return;
  let added = 0;
  for (const file of files) {
    if (!file) continue;
    if (!/\.pkg$/i.test(file.name)) {
      toast(file.name + ": pick a file whose name ends in .pkg.", "err");
      continue;
    }
    if (!file.size) {
      toast(file.name + ": that file is empty.", "err");
      continue;
    }
    if (state.pkgFiles.some((f) => f.name === file.name && f.size === file.size)) continue;
    state.pkgFiles.push(file);
    added++;
  }
  if (added) renderPkg();
}

async function startPkgUpload() {
  if (state.pkgUploading || !state.pkgFiles.length) return;
  state.pkgUploading = true;
  const queue = state.pkgFiles.slice();
  state.pkgUploadTotal = queue.length;
  let okCount = 0;
  for (let i = 0; i < queue.length; i++) {
    const file = queue[i];
    state.pkgUploadIndex = i;
    state.pkgUploadName = file.name;
    renderPkg();
    try {
      const res = await api("/api/pkg/upload?name=" + encodeURIComponent(file.name), { method: "POST", body: file });
      okCount++;
      state.pkgFiles = state.pkgFiles.filter((f) => f !== file);
      if (queue.length === 1) toast((res && res.message) || "Package sent to the PS5.", "ok");
    } catch (e) {
      let msg = (e && e.message) || "The upload failed.";
      if (msg === "Failed to fetch") msg = "The upload could not be completed. Check that the PS5 is still on, then try again.";
      toast(msg, "err");
      break;
    }
    await refreshPkgStatus();
  }
  state.pkgUploading = false;
  state.pkgUploadName = "";
  state.pkgUploadIndex = 0;
  state.pkgUploadTotal = 0;
  if (queue.length > 1 && okCount > 0) {
    toast(
      okCount === queue.length
        ? "All " + okCount + " packages sent to the PS5."
        : okCount + " of " + queue.length + " packages sent. The rest stay in the list.",
      okCount === queue.length ? "ok" : "err"
    );
  }
  $("#pkg-input").value = "";
  renderPkg();
  refreshStatus();
  await refreshPkgStatus();
}

const PKG_ACTION_TOAST = {
  cancel: "Cancel request sent.",
  pause: "Pause request sent.",
  resume: "Resume request sent.",
  retry: "Install queued again.",
  remove: "Item removed from the queue.",
};

async function pkgAction(action, id) {
  try {
    await api("/api/pkg/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: Number(id), action }),
    });
    toast(PKG_ACTION_TOAST[action] || "Done.", "ok");
    await refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function togglePkgDelete() {
  try {
    const res = await api("/api/pkg/toggle-delete", { method: "POST" });
    toast("Delete .pkg after install: " + (res.deleteAfter ? "On" : "Off") + ".", "ok");
    await refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function addPkgTarget() {
  const input = $("#pkg-target");
  const btn = $("#pkg-target-go");
  const target = input.value.trim();
  if (!target) {
    toast("Enter an http(s) link or a .pkg path on the PS5.", "err");
    return;
  }
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Queuing...</span>';
  try {
    const res = await api("/api/pkg/add", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target }),
    });
    toast(res.message || "Queued on the PS5.", "ok");
    input.value = "";
    await refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function clearPkg() {
  try {
    await api("/api/pkg/clear", { method: "POST" });
    toast("Finished items cleared.", "ok");
    await refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- processes (shsrv) ---------- */

const HEN_SERVICE_RE = /^(ftpsrv|elfldr|shsrv|klogsrv|websrv|gdbsrv|rpcsrv|binsrv)[a-z0-9._-]*\.(elf|bin|self)$/i;

function isHenService(p) {
  return HEN_SERVICE_RE.test(String((p && p.cmd) || "").trim());
}

function isSystemProc(p) {
  const cmd = String((p && p.cmd) || "").trim();
  if (!/\.(elf|bin|self)$/i.test(cmd)) return true;
  return /^(sce|kernel)/i.test(cmd) || /^idle$/i.test(cmd) || /^\d+$/.test(cmd);
}

async function loadProcesses() {
  const body = $("#proc-list");
  $("#proc-notice").innerHTML = "";
  body.innerHTML = Array.from({ length: 5 }, () =>
    '<tr><td colspan="5" class="empty-cell"><div class="skeleton skeleton-row"></div></td></tr>').join("");
  try {
    const data = await api("/api/processes");
    state.procs = { list: data.processes || [], loaded: true, error: "" };
  } catch (e) {
    state.procs = { list: [], loaded: true, error: e.message };
    $("#proc-notice").innerHTML =
      '<div class="notice warn">' + icon("console") +
      "<div><b>Process control is not ready.</b><span>" + esc(e.message) + "</span></div>" +
      '<button class="btn btn-soft btn-sm" type="button" data-goto="hen">' + icon("shield") + "<span>HEN settings</span></button>" +
      '<button class="btn btn-soft btn-sm" type="button" data-goto="store">' + icon("store") + "<span>Get shsrv</span></button></div>";
    body.innerHTML = "";
    $("#proc-count").textContent = "";
    const stopAllBtn = $("#proc-stop-all");
    if (stopAllBtn) {
      stopAllBtn.disabled = true;
      stopAllBtn.innerHTML = icon("stop") + "<span>Stop all my payloads</span>";
    }
    return;
  }
  renderProcesses();
}

function renderProcesses() {
  const search = ($("#proc-search").value || "").trim().toLowerCase();
  const hideSystem = $("#proc-hide-system").checked;
  $("#proc-port").textContent = String((state.config && state.config.sh_port) || 2323);
  const rows = state.procs.list.filter((p) => {
    if (hideSystem && isSystemProc(p)) return false;
    if (!search) return true;
    return (p.cmd + " " + p.pid + " " + p.state).toLowerCase().includes(search);
  });
  const body = $("#proc-list");
  if (!rows.length) {
    const hasAny = state.procs.list.length > 0;
    body.innerHTML = '<tr><td colspan="5" class="empty-cell"><div class="empty-state">' + icon("cpu") +
      "<b>" + (hasAny ? "No processes match the filter" : "No processes listed") + "</b><span>" +
      (hasAny ? "Clear the search or untick \"Hide system processes\"." : "Press Refresh to read the process list from the PS5.") +
      "</span></div></td></tr>";
  } else {
    body.innerHTML = rows.map((p, idx) => {
      const system = isSystemProc(p);
      const hen = !system && isHenService(p);
      const badge = system
        ? ' <span class="badge b-gray">system</span>'
        : (hen ? ' <span class="badge b-amber" title="nexHEN service. Stopping it turns that service off for this toolkit.">nexHEN service</span>' : "");
      return `
      <tr style="--d:${Math.min(idx, 20) * 25}ms">
        <td><span class="pill">${p.pid}</span></td>
        <td><span class="fname">${icon("cpu")}<span class="fname-text">${esc(p.cmd)}</span></span>${badge}</td>
        <td class="muted">${esc(p.state)}</td>
        <td class="muted">${p.mem_mb != null ? Number(p.mem_mb).toFixed(1) + " MB" : "-"}</td>
        <td>${system
          ? '<span class="muted small" title="Only payload files (.elf, .bin, .self) that are not system processes have a Stop button.">Protected</span>'
          : `<button class="btn btn-soft btn-sm danger" type="button" data-stop-pid="${p.pid}" data-stop-cmd="${esc(p.cmd)}" data-stop-hen="${hen ? "1" : "0"}">${icon("stop")}<span>Stop</span></button>`}</td>
      </tr>`;
    }).join("");
  }
  $("#proc-count").textContent = state.procs.list.length
    ? rows.length + " of " + state.procs.list.length + " processes"
    : "";
  const stoppable = state.procs.list.filter((p) => !isSystemProc(p) && !isHenService(p));
  const stopAll = $("#proc-stop-all");
  if (stopAll) {
    stopAll.disabled = stoppable.length === 0;
    stopAll.innerHTML = icon("stop") + "<span>Stop all my payloads" + (stoppable.length ? " (" + stoppable.length + ")" : "") + "</span>";
  }
}

async function stopProcess(btn) {
  const pid = Number(btn.dataset.stopPid);
  const cmd = btn.dataset.stopCmd || ("PID " + pid);
  const warning = btn.dataset.stopHen === "1"
    ? cmd + " is a nexHEN service. If you stop it, that service (FTP, shell or log) stops working until nexHEN is reloaded.\n\n"
    : "";
  if (!confirm(warning + "Stop " + cmd + " (PID " + pid + ")?\nStop only payloads and apps you started. If the PS5 acts strange after this, restart it.")) return;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Stopping...</span>';
  try {
    const res = await api("/api/processes/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pid }),
    });
    toast(res.message || ("Stop signal sent to PID " + pid + "."), "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  await loadProcesses();
}

async function stopAllPayloads() {
  const targets = state.procs.list.filter((p) => !isSystemProc(p) && !isHenService(p));
  if (!targets.length) {
    toast("No payloads to stop. System processes and nexHEN services are left alone.", "err");
    return;
  }
  const names = targets.slice(0, 6).map((p) => p.cmd + " (PID " + p.pid + ")").join("\n");
  const more = targets.length > 6 ? "\n... and " + (targets.length - 6) + " more" : "";
  if (!confirm("Stop " + targets.length + " payload(s)?\n\n" + names + more + "\n\nSystem processes and nexHEN services are not touched.")) return;
  const btn = $("#proc-stop-all");
  btn.disabled = true;
  let ok = 0;
  let lastError = "";
  for (const p of targets) {
    try {
      await api("/api/processes/stop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pid: p.pid }),
      });
      ok++;
    } catch (e) {
      lastError = e.message;
    }
  }
  toast(
    ok === targets.length
      ? "Stop signal sent to " + ok + " payload(s)."
      : "Stopped " + ok + " of " + targets.length + " payload(s)." + (lastError ? " " + lastError : ""),
    ok ? "ok" : "err"
  );
  await loadProcesses();
}

async function runShell(ev) {
  ev.preventDefault();
  const input = $("#shell-cmd");
  const cmd = input.value.trim();
  if (!cmd) return;
  const out = $("#shell-out");
  out.hidden = false;
  out.textContent = "Running...";
  try {
    const res = await api("/api/shell/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command: cmd }),
    });
    out.textContent = (res.output && res.output.trim()) ? res.output : "(no output)";
  } catch (e) {
    out.textContent = e.message;
  }
}

/* ---------- HEN settings ---------- */

async function loadHen() {
  const notice = $("#hen-notice");
  notice.innerHTML = "";
  const svcBox = $("#hen-services");
  const plBox = $("#hen-payloads");
  svcBox.innerHTML = skeletonCards(4, "skeleton-svc");
  plBox.innerHTML = '<div class="skeleton skeleton-row"></div>';
  state.hen.loaded = false;
  let cfgData;
  let plData;
  try {
    [cfgData, plData] = await Promise.all([api("/api/hen/config"), api("/api/hen/payloads")]);
  } catch (e) {
    state.hen = { loaded: false, error: e.message, services: [], entries: [] };
    notice.innerHTML =
      '<div class="notice err">' + icon("alert") +
      "<div><b>Cannot read nexHEN's settings from the PS5.</b><span>" + esc(e.message) + "</span></div>" +
      '<button class="btn btn-soft btn-sm" type="button" data-hen-retry>' + icon("refresh") + "<span>Retry</span></button></div>";
    svcBox.innerHTML = "";
    plBox.innerHTML = "";
    return;
  }
  state.hen = { loaded: true, error: "", services: cfgData.services || [], entries: plData.entries || [] };
  renderHenServices();
  renderHenPayloads();
}

function renderHenServices() {
  const box = $("#hen-services");
  if (!state.hen.services.length) {
    box.innerHTML = '<div class="empty-state">' + icon("shield") + "<b>No service settings found</b><span>nexHEN's config.ini has no [services] entries that Prospero Studio knows.</span></div>";
    return;
  }
  box.innerHTML = state.hen.services.map((s, i) => `
    <label class="svc-toggle ${s.enabled ? "on" : ""}" style="--d:${i * 40}ms">
      <div class="svc-toggle-text">
        <b>${esc(s.label)}</b>
        <span>${esc(s.description)}</span>
        <small>port ${s.port}${s.present === false ? " - not in config.ini yet" : ""}</small>
      </div>
      <input type="checkbox" data-svc-key="${esc(s.key)}" ${s.enabled ? "checked" : ""}>
      <span class="switch" aria-hidden="true"></span>
    </label>`).join("");
}

function renderHenPayloads() {
  const box = $("#hen-payloads");
  const entries = state.hen.entries;
  if (!entries.length) {
    box.innerHTML = '<div class="empty-state">' + icon("bolt") + "<b>No payloads on the PS5 yet</b><span>Install a payload from the Store first, or upload one to <code>/data/nexHEN/payloads</code> with the Files page.</span></div>";
    return;
  }
  box.innerHTML = entries.map((e, i) => `
    <div class="pl-row ${e.autoload ? "on" : ""}">
      <div class="pl-move">
        <button class="btn btn-ghost btn-icon btn-sm" type="button" data-pl-move="-1" data-idx="${i}" ${i === 0 ? "disabled" : ""} title="Move up">${icon("up")}</button>
        <button class="btn btn-ghost btn-icon btn-sm flip" type="button" data-pl-move="1" data-idx="${i}" ${i === entries.length - 1 ? "disabled" : ""} title="Move down">${icon("up")}</button>
      </div>
      <div class="pl-name">
        <span class="fname">${icon("bolt")}<span class="fname-text">${esc(e.name)}</span></span>
        <small class="muted">${e.present === false ? "not in /data/nexHEN/payloads (nexHEN may load it from another folder)" : fmtBytes(e.size || 0)}</small>
      </div>
      <label class="pl-auto"><input type="checkbox" data-pl-auto="${i}" ${e.autoload ? "checked" : ""}><span>Start at boot</span></label>
    </div>`).join("");
}

async function saveHenServices() {
  if (!state.hen.loaded) return;
  const btn = $("#hen-save-services");
  const services = {};
  $$("#hen-services input[data-svc-key]").forEach((el) => {
    const known = state.hen.services.find((s) => s.key === el.dataset.svcKey);
    if (el.checked !== !!(known && known.enabled)) services[el.dataset.svcKey] = el.checked;
  });
  if (!Object.keys(services).length) {
    toast("No service changes to save.", "ok");
    return;
  }
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const res = await api("/api/hen/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ services }),
    });
    state.hen.services = res.services || state.hen.services;
    renderHenServices();
    toast("Services saved. Restart nexHEN (or reload HEN) to apply them.", "ok");
    refreshStatus();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function saveHenPayloads() {
  if (!state.hen.loaded) return;
  const btn = $("#hen-save-payloads");
  const entries = state.hen.entries.map((e) => ({ name: e.name, autoload: !!e.autoload }));
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    await api("/api/hen/payloads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ entries }),
    });
    toast("Startup list saved. It applies the next time nexHEN starts at boot.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- logs (kernel log) ---------- */

function startLogPolling() {
  stopLogPolling();
  state.logs.timer = setInterval(() => {
    if (state.page === "logs") refreshLogs();
  }, 1000);
}

function stopLogPolling() {
  if (state.logs.timer) {
    clearInterval(state.logs.timer);
    state.logs.timer = null;
  }
}

async function refreshLogs() {
  let data;
  try {
    data = await api("/api/klog?since=" + (state.logs.last || 0));
  } catch (e) {
    data = { connected: false, error: e.message, lines: [], last: state.logs.last };
  }
  const log = state.logs;
  log.connected = !!data.connected;
  log.error = data.error || "";
  const newHost = data.host || "";
  const newPort = data.port || log.port;
  const hostChanged = newHost !== log.host || (newHost && newPort !== log.port);
  if (hostChanged) {
    log.lines = [];
    log.last = 0;
    log.paused = false;
    log.host = newHost;
    log.port = newPort;
  } else if (data.lines && data.lines.length) {
    log.lines = log.lines.concat(data.lines);
    if (log.lines.length > 2000) log.lines = log.lines.slice(-2000);
  }
  if (typeof data.last === "number" && !hostChanged) log.last = data.last;
  log.loaded = true;
  renderLogsStatus();
  if (!log.paused) renderLogs();
}

function renderLogsStatus() {
  const log = state.logs;
  const dot = $("#log-live");
  if (!dot) return;
  dot.className = "live-dot" + (log.connected ? " on" : "");
  let text;
  if (!log.host) text = "Set the PS5 address in Settings to see the log.";
  else if (log.connected) text = "Live from " + log.host + ":" + log.port + ". New lines show here each second.";
  else if (log.error) text = log.error;
  else text = "Connecting to " + log.host + ":" + log.port + "...";
  $("#log-live-text").textContent = text;
  $("#log-pause").innerHTML = icon(log.paused ? "play" : "pause") + "<span>" + (log.paused ? "Resume" : "Pause") + "</span>";
}

function renderLogs() {
  const log = state.logs;
  const view = $("#log-view");
  if (!view) return;
  const filter = ($("#log-filter").value || "").trim().toLowerCase();
  const lines = filter ? log.lines.filter((x) => x.text.toLowerCase().includes(filter)) : log.lines;
  $("#log-count").textContent = log.lines.length ? lines.length + " of " + log.lines.length + " lines" : "";
  if (!lines.length) {
    let title = "No log lines yet";
    let sub = log.connected ? "Waiting for the PS5 to send kernel log lines." : (log.error || "Open this page again to reconnect.");
    if (!log.host) {
      title = "No PS5 address";
      sub = "Open Settings and enter the IP address of your console.";
    } else if (filter && log.lines.length) {
      title = "No lines match the filter";
      sub = "Clear the search to see all lines.";
    }
    view.innerHTML = '<div class="empty-state">' + icon("pulse") + "<b>" + esc(title) + "</b><span>" + esc(sub) + "</span></div>";
    return;
  }
  const nearBottom = view.scrollHeight - view.scrollTop - view.clientHeight < 60;
  view.innerHTML = lines.map((x) => {
    const low = x.text.toLowerCase();
    let cls = "";
    if (/(error|fail|panic|fault|critical|crash|exception|assert)/.test(low)) cls = " log-bad";
    else if (/(warn|deprecated|retry)/.test(low)) cls = " log-warn";
    return '<div class="log-line' + cls + '"><span class="log-t">' + esc(x.t) + '</span><span class="log-x">' + esc(x.text) + "</span></div>";
  }).join("");
  if (nearBottom || log.lines.length <= 3) view.scrollTop = view.scrollHeight;
}

async function clearLogs() {
  try {
    await api("/api/klog/clear", { method: "POST" });
    state.logs.lines = [];
    state.logs.last = 0;
    renderLogs();
    await refreshLogs();
    toast("Log cleared.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
}

function saveLogs() {
  const log = state.logs;
  if (!log.lines.length) {
    toast("There are no log lines to save yet.", "err");
    return;
  }
  const text = log.lines.map((x) => "[" + x.t + "] " + x.text).join("\r\n") + "\r\n";
  const blob = new Blob([text], { type: "text/plain" });
  const a = document.createElement("a");
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  a.href = URL.createObjectURL(blob);
  a.download = "prospero-klog-" + now.getFullYear() + pad(now.getMonth() + 1) + pad(now.getDate()) + "-" + pad(now.getHours()) + pad(now.getMinutes()) + ".txt";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  toast("Log saved to your Downloads folder.", "ok");
}

function toggleLogPause() {
  state.logs.paused = !state.logs.paused;
  renderLogsStatus();
  if (!state.logs.paused) renderLogs();
}

/* ---------- files ---------- */

function joinPath(base, name) {
  return (base === "/" ? "" : base) + "/" + name;
}

function loadBookmarks() {
  try {
    const raw = JSON.parse(localStorage.getItem("prospero.fileBookmarks") || "[]");
    state.files.bookmarks = Array.isArray(raw) ? raw.filter((p) => typeof p === "string" && p.startsWith("/")) : [];
  } catch (e) {
    state.files.bookmarks = [];
  }
}

function saveBookmarks() {
  try {
    localStorage.setItem("prospero.fileBookmarks", JSON.stringify(state.files.bookmarks || []));
  } catch (e) {
    /* bookmarks are a convenience; ignore storage errors */
  }
}

function renderBookmarks() {
  const box = $("#file-bookmarks");
  if (!box) return;
  const marks = state.files.bookmarks || [];
  box.hidden = marks.length === 0;
  box.innerHTML = marks.map((p) =>
    `<button class="chip" data-quick="${esc(p)}" title="${esc(p)}">${icon("folder")}<span>${esc(p === "/" ? "Root" : p.split("/").pop() || p)}</span></button>`).join("");
}

function updateBookmarkButton() {
  const btn = $("#file-bookmark");
  if (!btn) return;
  const on = (state.files.bookmarks || []).includes(state.files.path || "/");
  btn.innerHTML = icon(on ? "check" : "plus") + "<span>" + (on ? "Bookmarked" : "Bookmark folder") + "</span>";
  btn.classList.toggle("toggle-on", on);
}

function toggleBookmark() {
  const path = state.files.path || "/";
  const marks = state.files.bookmarks || [];
  const at = marks.indexOf(path);
  if (at >= 0) {
    marks.splice(at, 1);
    toast("Bookmark removed.", "ok");
  } else {
    marks.push(path);
    toast("Folder bookmarked.", "ok");
  }
  state.files.bookmarks = marks;
  saveBookmarks();
  renderBookmarks();
  updateBookmarkButton();
}

function closePreview() {
  const modal = $("#preview-modal");
  if (modal) modal.hidden = true;
  const body = $("#preview-body");
  if (body) body.innerHTML = "";
}

async function previewFile(path) {
  const modal = $("#preview-modal");
  const title = $("#preview-title");
  const body = $("#preview-body");
  title.textContent = path.split("/").pop() || "Preview";
  body.innerHTML = '<div class="empty-state"><span class="spinner"></span><b>Loading preview...</b></div>';
  modal.hidden = false;
  try {
    const data = await api("/api/files/preview?path=" + encodeURIComponent(path));
    if (data.kind === "text") {
      body.innerHTML = '<pre class="term preview-text"></pre>';
      body.querySelector("pre").textContent = data.text || "(empty file)";
    } else if (data.kind === "image") {
      body.innerHTML = '<img class="preview-img" alt="Preview">';
      body.querySelector("img").src = data.url;
    } else {
      body.innerHTML = '<div class="notice soft" style="margin:0">' + icon("file") +
        "<div><b>" + esc(data.name || "File") + "</b><span>" + esc(data.message || "No preview for this file.") + "</span></div></div>";
    }
  } catch (e) {
    body.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") +
      "<div><b>Cannot preview this file.</b><span>" + esc(e.message) + "</span></div></div>";
  }
}

async function downloadFolderZip() {
  const path = state.files.path || "/";
  if (path === "/") {
    toast("Open a folder below the root first. The root folder is too large to zip.", "err");
    return;
  }
  const btn = $("#file-zip");
  if (btn && btn.disabled) return;
  if (btn) btn.disabled = true;
  try {
    const res = await fetch("/api/files/zip?path=" + encodeURIComponent(path));
    if (!res.ok) {
      let msg = "The folder could not be zipped (HTTP " + res.status + ").";
      try {
        const data = await res.json();
        if (data && data.error) msg = data.error;
      } catch (e) { /* not JSON */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const name = path.split("/").filter(Boolean).pop() || "ps5-folder";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = name + ".zip";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
    toast("Folder zipped: " + name + ".zip (" + fmtBytes(blob.size) + ").", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) btn.disabled = false;
}

function parentPath(path) {
  if (!path || path === "/") return "/";
  const index = path.lastIndexOf("/");
  return index <= 0 ? "/" : path.slice(0, index);
}

function renderQuickLinks() {
  $("#file-quick").innerHTML = FILE_QUICK.map((q) =>
    `<button class="chip" data-quick="${esc(q[0])}" title="${esc(q[0])}">${icon(q[1])}<span>${esc(q[2])}</span></button>`).join("");
}

function renderFiles() {
  const path = state.files.path;

  $("#file-path").value = path;
  $("#file-up").disabled = path === "/";
  updateBookmarkButton();
  const zipBtn = $("#file-zip");
  if (zipBtn) zipBtn.disabled = path === "/";
  const rows = [];
  if (path !== "/") {
    rows.push(`
      <tr class="clickable" data-dir="${esc(parentPath(path))}" style="--d:0ms">
        <td><span class="fname dir">${icon("up")}<span class="fname-text">..</span></span></td><td></td><td></td><td></td>
      </tr>`);
  }
  state.files.entries.forEach((entry, idx) => {
    const delay = "--d:" + Math.min(idx, 20) * 30 + "ms";
    if (entry.dir) {
      rows.push(`
        <tr class="clickable" data-dir="${esc(entry.path)}" style="${delay}">
          <td><span class="fname dir">${icon("folder")}<span class="fname-text">${esc(entry.name)}</span></span></td>
          <td class="muted">-</td>
          <td class="muted">${esc(entry.modified || "")}</td>
          <td><div class="row-actions">
            <button class="btn btn-ghost btn-icon btn-sm" data-rename="${esc(entry.path)}" data-name="${esc(entry.name)}" title="Rename">${icon("edit")}</button>
            <button class="btn btn-ghost btn-icon btn-sm danger" data-del-path="${esc(entry.path)}" data-del-dir="1" title="Delete">${icon("trash")}</button>
          </div></td>
        </tr>`);
    } else {
      const href = "/api/files/download?path=" + encodeURIComponent(entry.path);
      rows.push(`
        <tr style="${delay}">
          <td><a class="fname" href="${href}">${icon("file")}<span class="fname-text">${esc(entry.name)}</span></a></td>
          <td class="muted">${fmtBytes(entry.size)}</td>
          <td class="muted">${esc(entry.modified || "")}</td>
          <td><div class="row-actions">
            <button class="btn btn-ghost btn-icon btn-sm" type="button" data-preview="${esc(entry.path)}" title="Preview">${icon("eye")}</button>
            <a class="btn btn-ghost btn-icon btn-sm" href="${href}" title="Download">${icon("download")}</a>
            <button class="btn btn-ghost btn-icon btn-sm" data-rename="${esc(entry.path)}" data-name="${esc(entry.name)}" title="Rename">${icon("edit")}</button>
            <button class="btn btn-ghost btn-icon btn-sm danger" data-del-path="${esc(entry.path)}" title="Delete">${icon("trash")}</button>
          </div></td>
        </tr>`);
    }
  });
  if (!rows.length) {
    rows.push('<tr><td colspan="4" class="empty-cell"><div class="empty-state">' + icon("folder") +
      "<b>This folder is empty</b><span>Upload a file or make a folder with the buttons above.</span></div></td></tr>");
  }
  $("#file-list").innerHTML = rows.join("");
  const count = state.files.entries.length;
  $("#file-count").textContent = count === 1 ? "1 item" : count + " items";
}

async function loadFiles(path) {
  const target = path || "/";
  const body = $("#file-list");
  $("#file-count").textContent = "";
  body.innerHTML = Array.from({ length: 5 }, () =>
    '<tr><td colspan="4" class="empty-cell"><div class="skeleton skeleton-row"></div></td></tr>').join("");
  try {
    const data = await api("/api/files?path=" + encodeURIComponent(target));
    state.files.path = data.path;
    state.files.entries = data.entries || [];
    renderFiles();
  } catch (e) {
    state.files.path = target;
    state.files.entries = [];
    $("#file-path").value = target;
    $("#file-up").disabled = target === "/";
    body.innerHTML = '<tr><td colspan="4" class="empty-cell"><div class="notice soft" style="margin:0">' + icon("alert") +
      "<div><b>Cannot open this folder.</b><span>" + esc(e.message) + "</span></div></div></td></tr>";
  }
}

async function uploadToPs5(files) {
  if (!files.length) return;
  for (const file of files) {
    const target = joinPath(state.files.path, file.name);
    toast("Uploading " + file.name + "...", "ok");
    try {
      await api("/api/files/upload?path=" + encodeURIComponent(target), { method: "POST", body: file });
      toast("Uploaded " + file.name + " to " + target, "ok");
    } catch (e) {
      toast(file.name + ": " + e.message, "err");
    }
  }
  await loadFiles(state.files.path);
  refreshStatus();
}

async function makeFolder() {
  const name = (prompt("New folder name:") || "").trim();
  if (!name) return;
  const path = joinPath(state.files.path, name);
  try {
    await api("/api/files/mkdir", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    toast("Folder created.", "ok");
    await loadFiles(state.files.path);
  } catch (e) {
    toast(e.message, "err");
  }
}

async function renameEntry(from, oldName) {
  const newName = (prompt("New name:", oldName) || "").trim();
  if (!newName || newName === oldName) return;
  const to = joinPath(parentPath(from), newName);
  try {
    await api("/api/files/rename", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ from, to }),
    });
    toast("Renamed.", "ok");
    await loadFiles(state.files.path);
  } catch (e) {
    toast(e.message, "err");
  }
}

async function deleteEntry(path, isDir) {
  const question = isDir
    ? "Delete the folder " + path + "? The folder must be empty."
    : "Delete " + path + "? This cannot be undone.";
  if (!confirm(question)) return;
  try {
    await api("/api/files/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, dir: isDir }),
    });
    toast("Deleted.", "ok");
    await loadFiles(state.files.path);
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- settings ---------- */

function renderSettingsStatus() {
  const box = $("#settings-status");
  const host = (state.config && state.config.host) || "";
  if (!host) {
    box.innerHTML = '<div class="notice soft" style="margin:0">' + icon("wifi") +
      "<div><b>No PS5 address yet.</b><span>Enter the IP address of your console, then press Save and test.</span></div></div>";
    return;
  }
  const services = (state.status && state.status.services) || [];
  box.innerHTML = services.length
    ? '<div class="svc-grid">' + renderServiceCards(host, services) + "</div>"
    : '<div class="svc-grid">' + skeletonCards(6) + "</div>";
}

async function loadSettings() {
  const cfg = await api("/api/config");
  state.config = cfg;
  $("#set-host").value = cfg.host || "";
  $("#set-ftp-port").value = cfg.ftp_port;
  $("#set-elf-port").value = cfg.elf_port;
  $("#set-pkg-port").value = cfg.pkg_port;
  $("#set-sh-port").value = cfg.sh_port;
  $("#set-klog-port").value = cfg.klog_port;
  $("#set-ftp-user").value = cfg.ftp_user || "";
  $("#set-ftp-pass").value = cfg.ftp_pass || "";
  renderSideConsole();
  await refreshStatus();
  renderSettingsStatus();
}

async function saveSettings(ev) {
  ev.preventDefault();
  const btn = $("#save-settings");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const cfg = await api("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        host: $("#set-host").value.trim(),
        ftp_port: Number($("#set-ftp-port").value),
        elf_port: Number($("#set-elf-port").value),
        pkg_port: Number($("#set-pkg-port").value),
        sh_port: Number($("#set-sh-port").value),
        klog_port: Number($("#set-klog-port").value),
        ftp_user: $("#set-ftp-user").value.trim(),
        ftp_pass: $("#set-ftp-pass").value,
      }),
    });
    state.config = cfg;
    renderSideConsole();
    toast("Settings saved. Testing the connection...", "ok");
    await refreshStatus();
    refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function resetSettings() {
  if (!confirm("Reset all settings to defaults? This clears the PS5 address and ports.")) return;
  try {
    const cfg = await api("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        host: "", ftp_port: 2121, elf_port: 9021, pkg_port: 9090, sh_port: 2323, klog_port: 3232,
        ftp_user: "anonymous", ftp_pass: "anonymous",
      }),
    });
    state.config = cfg;
    toast("Settings reset to defaults.", "ok");
    await loadSettings();
    refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function findPs5() {
  const btn = $("#find-ps5");
  const box = $("#find-results");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Scanning...</span>';
  box.hidden = false;
  box.innerHTML = '<div class="find-note">Looking for your PS5 on the local network. This takes a few seconds...</div>';
  try {
    const data = await api("/api/discover");
    const hosts = data.hosts || [];
    const localText = (data.local || []).length ? "This PC: " + data.local.join(", ") + ". " : "";
    if (!hosts.length) {
      box.innerHTML = '<div class="find-note">' + esc(localText) + "No PS5 found. Check that the PS5 is on and on the same network as this PC, then try again.</div>";
    } else {
      box.innerHTML = '<div class="find-note">' + esc(localText) + "Pick your console to fill in the address:</div>" +
        hosts.map((h) => '<button type="button" class="find-item" data-find-host="' + esc(h.host) + '">' +
          '<span class="find-host">' + esc(h.host) + "</span>" +
          '<span class="find-svcs">' + h.services.map((s) => esc(s.label) + " (" + s.port + ")").join(", ") + "</span>" +
          "</button>").join("");
    }
  } catch (e) {
    box.innerHTML = '<div class="find-note">' + esc(e.message) + "</div>";
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- full PS5 test ---------- */

const SELFTEST_ICON = { pass: "check", fail: "x", warn: "alert", skip: "pause" };
const SELFTEST_LABEL = { pass: "Pass", fail: "Fail", warn: "Note", skip: "Skipped" };

function renderSelfTest() {
  const res = state.selftest.result;
  const list = $("#selftest-list");
  const summary = $("#selftest-summary");
  const copy = $("#selftest-copy");
  if (!res) return;
  const parts = [res.passed + " passed"];
  if (res.failed) parts.push(res.failed + " failed");
  if (res.warned) parts.push(res.warned + " note" + (res.warned === 1 ? "" : "s"));
  if (res.skipped) parts.push(res.skipped + " skipped");
  summary.textContent = "Test of " + (res.host || "the console") + " at " + res.time + ": " + parts.join(", ") + " (" + (res.duration_ms / 1000).toFixed(1) + " s).";
  summary.className = "selftest-summary small " + (res.failed ? "has-fail" : "all-pass");
  list.innerHTML = res.results.map((r, i) => `
    <div class="selftest-row st-${esc(r.status)} pop" style="--d:${Math.min(i, 16) * 25}ms">
      <span class="st-badge">${icon(SELFTEST_ICON[r.status] || "alert")}<span>${esc(SELFTEST_LABEL[r.status] || r.status)}</span></span>
      <div class="st-text"><b>${esc(r.label)}</b><span>${esc(r.detail)}</span></div>
    </div>`).join("");
  copy.hidden = false;
}

async function runSelfTest() {
  if (state.selftest.running) return;
  state.selftest.running = true;
  const btn = $("#selftest-run");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Testing...</span>';
  const summary = $("#selftest-summary");
  summary.textContent = "Running the full test. This can take a few seconds...";
  summary.className = "selftest-summary muted small";
  $("#selftest-list").innerHTML = "";
  $("#selftest-copy").hidden = true;
  try {
    state.selftest.result = await api("/api/selftest");
    renderSelfTest();
    const res = state.selftest.result;
    toast(
      res.failed
        ? "Full test finished with " + res.failed + " failed check" + (res.failed === 1 ? "" : "s") + "."
        : "Full test finished. All checks passed.",
      res.failed ? "err" : "ok"
    );
  } catch (e) {
    state.selftest.result = null;
    summary.textContent = "The test could not run: " + e.message;
    summary.className = "selftest-summary small has-fail";
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
  state.selftest.running = false;
}

function copySelfTest() {
  const res = state.selftest.result;
  if (!res) return;
  const lines = ["Prospero Studio full PS5 test", "Console: " + (res.host || "not set"), "Time: " + res.time, ""];
  for (const r of res.results) {
    lines.push("[" + (SELFTEST_LABEL[r.status] || r.status).toUpperCase() + "] " + r.label + ": " + r.detail);
  }
  const text = lines.join("\r\n");
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(
      () => toast("Test report copied.", "ok"),
      () => toast("Could not copy the report.", "err")
    );
  } else {
    toast("Copy is not available in this browser.", "err");
  }
}

/* ---------- install history ---------- */

const HISTORY_KIND = { store: "Store", pkg: "PKG", autoloader: "Autoloader", dump: "Dump", restore: "To PS5" };

async function loadHistory() {
  try {
    const data = await api("/api/history");
    state.history = data.items || [];
  } catch (e) {
    state.history = [];
  }
  renderHistory();
}

function renderHistory() {
  const box = $("#history-list");
  if (!box) return;
  const items = state.history || [];
  if (!items.length) {
    box.innerHTML = '<div class="empty-state">' + icon("clock") + "<b>No installs yet</b><span>Store installs, WebKit Autoloader installs and PKG uploads show here.</span></div>";
    return;
  }
  box.innerHTML = items.slice(0, 12).map((h, i) => `
    <div class="history-row pop" style="--d:${Math.min(i, 10) * 30}ms">
      <span class="badge ${h.kind === "store" ? "b-violet" : h.kind === "pkg" ? "b-cyan" : h.kind === "dump" ? "b-green" : h.kind === "restore" ? "b-blue" : "b-amber"}">${esc(HISTORY_KIND[h.kind] || h.kind)}</span>
      <div class="history-text"><b>${esc(h.name || "")}${h.tag ? " " + esc(h.tag) : ""}</b><span>${esc(h.message || "")}</span></div>
      <span class="history-time muted small">${esc(h.time || "")}</span>
    </div>`).join("");
}

async function clearHistory() {
  try {
    await api("/api/history/clear", { method: "POST" });
    state.history = [];
    renderHistory();
    toast("History cleared.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- jailbreak (WebKit Autoloader) ---------- */

const JAIL_OTHER_IDS = ["y2jb-autoloader", "bdjb-autoloader", "lua-autoloader", "wamphyre-autoloader", "webkit-autoloader-x", "webkit-autoloader-pinky", "bundle-guide"];

function startJailPolling() {
  stopJailPolling();
  state.jail.timer = setInterval(() => {
    if (state.page === "jailbreak") refreshJailHost();
  }, 2500);
}

function stopJailPolling() {
  if (state.jail.timer) {
    clearInterval(state.jail.timer);
    state.jail.timer = null;
  }
}

function renderJailInfo() {
  const info = state.jail.info;
  const tag = $("#jail-tag");
  const box = $("#jail-info");
  if (state.jail.infoError) {
    tag.textContent = "Release check failed";
    box.innerHTML = '<div class="notice warn" style="margin-bottom:14px">' + icon("alert") +
      "<div><b>Cannot read the latest WebKit Autoloader release.</b><span>" + esc(state.jail.infoError) + "</span></div>" +
      '<button class="btn btn-soft btn-sm" type="button" id="jail-retry">' + icon("refresh") + "<span>Retry</span></button></div>";
    return;
  }
  if (!info) {
    tag.textContent = "Checking release...";
    box.innerHTML = "";
    return;
  }
  tag.textContent = info.tag || "Latest release";
  const inst = info.installer || {};
  const hostPy = info.host_py || {};
  const hostExe = info.host_exe || {};
  const hash = (a) => a.sha256 ? '<code title="' + esc(a.sha256) + '">' + esc(a.sha256.slice(0, 16)) + "...</code>" : "no hash";
  box.innerHTML =
    '<div class="jail-meta">' +
      "<span><b>Installer:</b> " + esc(inst.name || "-") + " (" + fmtBytes(inst.size || 0) + ", SHA-256 " + hash(inst) + ")</span>" +
      "<span><b>Host tool:</b> " + esc(hostPy.name || "-") + " (" + fmtBytes(hostPy.size || 0) + ")" + (hostExe.name ? " or " + esc(hostExe.name) + " (" + fmtBytes(hostExe.size || 0) + ")" : "") + "</span>" +
      '<span><a href="' + esc(info.page || "https://github.com/itsPLK/ps5-webkit-autoloader/releases") + '" target="_blank" rel="noopener">Release notes on GitHub</a></span>' +
    "</div>";
}

function renderJailHost() {
  const host = state.jail.host || {};
  const status = $("#jail-host-status");
  const log = $("#jail-host-log");
  const startBtn = $("#jail-host-start");
  const stopBtn = $("#jail-host-stop");
  const ip = host.lan_ip || "this PC";
  const ip1 = $("#jail-host-ip");
  const ip2 = $("#jail-host-ip2");
  if (ip1) ip1.textContent = ip;
  if (ip2) ip2.textContent = ip;
  if (!status) return;
  if (host.running) {
    status.className = "notice soft";
    status.innerHTML = icon("check") + "<div><b>Host tool is running.</b><span>Set the PS5 DNS to <code>" + esc(ip) + "</code>, then open Settings &rarr; User's Guide on the PS5. Keep this PC on.</span></div>";
  } else if (host.exit !== null && host.exit !== undefined) {
    status.className = "notice err";
    status.innerHTML = icon("alert") + "<div><b>The host tool stopped (exit code " + esc(host.exit) + ").</b><span>Read the log below. A common cause is another program using port 53, 443 or 80.</span></div>";
  } else if (host.downloaded) {
    status.className = "notice soft";
    status.innerHTML = icon("unlock") + "<div><b>Host tool ready: " + esc(host.tool || "") + ".</b><span>Press Start host tool. It will use this PC address: <code>" + esc(ip) + "</code>.</span></div>";
  } else {
    status.className = "notice soft";
    status.innerHTML = icon("unlock") + "<div><b>No host tool downloaded yet.</b><span>Press Host tool (.py) to get it. This PC address: <code>" + esc(ip) + "</code>.</span></div>";
  }
  if (log) {
    const text = host.log || "";
    log.hidden = !text;
    log.textContent = text;
    if (text) log.scrollTop = log.scrollHeight;
  }
  if (startBtn) startBtn.disabled = !host.downloaded || !!host.running;
  if (stopBtn) stopBtn.hidden = !host.running;
}

async function refreshJailHost() {
  try {
    state.jail.host = await api("/api/autoloader/host");
  } catch (e) {
    state.jail.host = { running: false, downloaded: false, log: "", lan_ip: "", error: e.message };
  }
  renderJailHost();
}

async function loadJailbreak() {
  state.jail.infoError = "";
  renderJailInfo();
  try {
    state.jail.info = await api("/api/autoloader/info");
  } catch (e) {
    state.jail.info = null;
    state.jail.infoError = e.message;
  }
  renderJailInfo();
  await refreshJailHost();
  await loadAutoload();
  await loadJailOthers();
}

async function loadJailOthers() {
  const box = $("#jail-others");
  if (!box) return;
  if (!state.guides.loaded) {
    try {
      const data = await api("/api/resources");
      state.guides.items = data.items || [];
      state.guides.loaded = true;
    } catch (e) {
      /* the Guides page shows the error */
    }
  }
  const items = (state.guides.items || []).filter((i) => JAIL_OTHER_IDS.includes(i.id));
  box.innerHTML = items.map((i) => `
    <a class="mini-card" href="${esc(i.url)}" target="_blank" rel="noopener">
      <b>${esc(i.name)}</b>
      <span>${esc(i.description)}</span>
      <small>${esc(i.author || "")} &middot; Open page ${icon("arrow")}</small>
    </a>`).join("") || '<div class="muted small">Open the Guides page for more tools.</div>';
}

async function jailInstall(mode) {
  const btn = mode === "install" ? $("#jail-install") : $("#jail-library");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
  try {
    const res = await api("/api/autoloader/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    });
    toast(res.message + (res.verified ? " SHA-256 matches GitHub." : ""), "ok");
    try {
      await loadPayloadsData();
      renderDashboardNumbers();
    } catch (e) {
      /* the install result is already shown */
    }
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function jailGetHost(kind) {
  const btn = kind === "py" ? $("#jail-host-py") : $("#jail-host-exe");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Downloading...</span>';
  try {
    const res = await api("/api/autoloader/host/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind }),
    });
    toast(res.message + (res.verified ? " SHA-256 matches GitHub." : ""), "ok");
    await refreshJailHost();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function jailHostAction(action) {
  const btn = action === "start" ? $("#jail-host-start") : $("#jail-host-stop");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
  try {
    state.jail.host = await api("/api/autoloader/host/" + action, { method: "POST" });
    if (action === "start") {
      toast(
        state.jail.host.running ? "Host tool started." : "The host tool did not stay running. Read the log.",
        state.jail.host.running ? "ok" : "err"
      );
    } else {
      toast("Host tool stopped.", "ok");
    }
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
  renderJailHost();
}

function renderAutoload() {
  const auto = state.jail.autoload;
  const statePill = $("#auto-state");
  const notice = $("#auto-notice");
  const libBox = $("#auto-lib");
  const ps5Box = $("#auto-ps5");
  const listBox = $("#auto-list");
  if (!auto) {
    statePill.textContent = "Not loaded";
    libBox.innerHTML = "";
    ps5Box.innerHTML = "";
    listBox.innerHTML = "";
    return;
  }
  statePill.textContent = auto.exists ? "autoload.txt on PS5" : "No autoload.txt yet";
  notice.innerHTML = state.jail.autoError
    ? '<div class="notice warn">' + icon("alert") + "<div><b>Cannot read the autoload list from the PS5.</b><span>" + esc(state.jail.autoError) + "</span></div></div>"
    : "";
  const entries = state.jail.entries || [];
  const used = new Set(entries.map((e) => e.name));
  const lib = (auto.library || []).filter((n) => !used.has(n));
  const ps5 = (auto.ps5_payloads || []).filter((n) => !used.has(n));
  const pick = (name, where) => `<button class="auto-chip" type="button" data-auto-add="${esc(name)}" title="Add ${esc(name)}">${icon("plus")}<span>${esc(name)}</span><small>${where}</small></button>`;
  libBox.innerHTML = lib.length ? lib.map((n) => pick(n, "library")).join("") : '<span class="muted small">No more payloads in your library.</span>';
  ps5Box.innerHTML = ps5.length ? ps5.map((n) => pick(n, "PS5")).join("") : '<span class="muted small">No more payloads in /data/nexHEN/payloads.</span>';
  if (!entries.length) {
    listBox.innerHTML = '<div class="empty-state">' + icon("bolt") + "<b>The list is empty</b><span>Add payloads above, or save an empty list to let the autoloader start Payload Manager instead.</span></div>";
    return;
  }
  listBox.innerHTML = entries.map((e, i) => `
    <div class="pl-row on">
      <div class="pl-move">
        <button class="btn btn-ghost btn-icon btn-sm" type="button" data-auto-move="-1" data-idx="${i}" ${i === 0 ? "disabled" : ""} title="Move up">${icon("up")}</button>
        <button class="btn btn-ghost btn-icon btn-sm flip" type="button" data-auto-move="1" data-idx="${i}" ${i === entries.length - 1 ? "disabled" : ""} title="Move down">${icon("up")}</button>
      </div>
      <div class="pl-name">
        <span class="fname">${icon("bolt")}<span class="fname-text">${esc(e.name)}</span></span>
        <small class="muted">${(auto.files || []).includes(e.name) ? "in /data/ps5_autoloader" : "will be copied to /data/ps5_autoloader"}</small>
      </div>
      <label class="auto-wait"><span>Wait after (ms)</span><input class="input" type="number" min="0" max="600000" step="500" value="${Number(e.wait) || 0}" data-auto-wait="${i}"></label>
      <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-auto-remove="${i}" title="Remove">${icon("x")}</button>
    </div>`).join("");
}

async function loadAutoload() {
  const cfg = state.config || {};
  const notice = $("#auto-notice");
  if (!cfg.host) {
    state.jail.autoload = null;
    state.jail.autoError = "";
    state.jail.entries = [];
    renderAutoload();
    if (notice) {
      notice.innerHTML = '<div class="notice warn">' + icon("wifi") + "<div><b>No PS5 address is set.</b><span>Open Settings and enter the IP address of your console to read and save autoload.txt.</span></div></div>";
    }
    const pill = $("#auto-state");
    if (pill) pill.textContent = "PS5 not set";
    return;
  }
  try {
    const data = await api("/api/autoloader/autoload");
    state.jail.autoload = data;
    state.jail.entries = (data.entries || []).map((e) => ({ name: e.name, wait: Number(e.wait) || 0 }));
    state.jail.autoError = "";
  } catch (e) {
    state.jail.autoload = { exists: false, files: [], ps5_payloads: [], library: [] };
    state.jail.entries = [];
    state.jail.autoError = e.message;
  }
  renderAutoload();
}

function autoAdd(name) {
  if (!state.jail.entries.some((e) => e.name === name)) {
    state.jail.entries.push({ name, wait: 0 });
  }
  renderAutoload();
}

function applyBootPreset() {
  const auto = state.jail.autoload;
  if (!auto) {
    toast("Open this page with the PS5 address set first.", "err");
    return;
  }
  const names = [...(auto.ps5_payloads || []), ...(auto.library || [])];
  const nex = names.find((n) => /^nexhen\.elf$/i.test(n));
  if (!nex) {
    toast("nexHEN.elf was not found in /data/nexHEN/payloads or your library. Install nexHEN from the Store first.", "err");
    return;
  }
  const entries = state.jail.entries || [];
  const pos = entries.findIndex((e) => e.name.toLowerCase() === nex.toLowerCase());
  if (pos >= 0) {
    const item = entries.splice(pos, 1)[0];
    if (!Number(item.wait)) item.wait = 5000;
    entries.unshift(item);
  } else {
    entries.unshift({ name: nex, wait: 5000 });
  }
  state.jail.entries = entries;
  renderAutoload();
  toast("nexHEN.elf is first with a 5000 ms wait. Press Save autoload.txt to PS5.", "ok");
}

async function saveAutoload() {
  const btn = $("#auto-save");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const entries = (state.jail.entries || []).map((e) => ({ name: e.name, wait: Number(e.wait) || 0 }));
    const res = await api("/api/autoloader/autoload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ entries }),
    });
    toast(res.message || "autoload.txt saved.", "ok");
    await loadAutoload();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- guides (homebrew directory) ---------- */

function guideClass(cat) {
  const key = String(cat || "").toLowerCase();
  if (key === "jailbreak") return "b-amber";
  if (key === "hen") return "b-violet";
  if (key === "manager") return "b-blue";
  if (key === "server") return "b-green";
  if (key === "app") return "b-cyan";
  return "b-gray";
}

async function loadGuides() {
  const grid = $("#guides-grid");
  if (!state.guides.loaded) {
    grid.innerHTML = Array.from({ length: 6 }, () => '<div class="skeleton skeleton-card"></div>').join("");
    try {
      const data = await api("/api/resources");
      state.guides.items = data.items || [];
      state.guides.loaded = true;
      state.guides.error = "";
    } catch (e) {
      state.guides.error = e.message;
      grid.innerHTML = '<div class="empty-state">' + icon("alert") + "<b>Cannot load the guides</b><span>" + esc(e.message) + "</span></div>";
      return;
    }
  }
  renderGuideCats();
  renderGuides();
}

function renderGuideCats() {
  const cats = ["All", ...Array.from(new Set((state.guides.items || []).map((i) => i.category || "Other")))];
  $("#guides-cats").innerHTML = cats.map((c) =>
    `<button class="chip ${state.guides.cat === c ? "active" : ""}" data-guide-cat="${esc(c)}">${esc(c)}</button>`).join("");
}

function renderGuides() {
  const grid = $("#guides-grid");
  const q = (state.guides.q || "").trim().toLowerCase();
  const cat = state.guides.cat || "All";
  const items = (state.guides.items || []).filter((i) => {
    if (cat !== "All" && (i.category || "Other") !== cat) return false;
    if (!q) return true;
    return (i.name + " " + (i.author || "") + " " + (i.description || "") + " " + (i.how || "")).toLowerCase().includes(q);
  });
  $("#guides-count").textContent = items.length + " of " + (state.guides.items || []).length + " entries";
  if (!items.length) {
    grid.innerHTML = '<div class="empty-state">' + icon("search") + "<b>Nothing matches</b><span>Try another search or category.</span></div>";
    return;
  }
  grid.innerHTML = items.map((i, idx) => `
    <article class="card guide-card pop" style="--d:${Math.min(idx, 10) * 40}ms">
      <div class="guide-top">
        <div class="guide-title">
          <h3>${esc(i.name)}</h3>
          <span class="muted small">${esc(i.author || "")}</span>
        </div>
        <span class="badge ${guideClass(i.category)}">${esc(i.category || "Other")}</span>
      </div>
      <p class="guide-desc">${esc(i.description || "")}</p>
      <div class="guide-how"><b>How to get it</b><span>${esc(i.how || "")}</span></div>
      <div class="guide-actions">
        <a class="btn btn-soft btn-sm" href="${esc(i.url)}" target="_blank" rel="noopener">${icon("link")}<span>Open page</span></a>
        ${i.store ? `<button class="btn btn-soft btn-sm" type="button" data-goto-store="${esc(i.store)}">${icon("store")}<span>Open in Store</span></button>` : ""}
        <button class="btn btn-ghost btn-icon btn-sm" type="button" data-copy-link="${esc(i.url)}" title="Copy link">${icon("file")}</button>
      </div>
    </article>`).join("");
}

/* ---------- PKG picker and free space ---------- */

async function pickPkg() {
  const btn = $("#pkg-pick");
  const box = $("#pkg-pick-list");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Reading...</span>';
  try {
    const data = await api("/api/pkg/pick");
    const files = data.files || [];
    box.hidden = false;
    if (!files.length) {
      box.innerHTML = '<div class="find-note">No .pkg files found in /data/nexHEN/pkgs or /mnt/usb0 on the PS5.</div>';
    } else {
      box.innerHTML = '<div class="find-note">Pick a package on the PS5. It fills the box below; then press Install target.</div>' +
        files.map((f) => '<button type="button" class="find-item" data-pkg-target="' + esc(f.path) + '">' +
          '<span class="find-host">' + esc(f.name) + '</span>' +
          '<span class="find-svcs">' + esc(f.path) + " &middot; " + fmtBytes(f.size || 0) + "</span></button>").join("");
    }
  } catch (e) {
    box.hidden = false;
    box.innerHTML = '<div class="find-note">' + esc(e.message) + "</div>";
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function checkSpace() {
  const btn = $("#pkg-space-btn");
  const out = $("#pkg-space-out");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  try {
    const data = await api("/api/space");
    out.hidden = false;
    out.textContent = (data.output && data.output.trim()) ? data.output : "(df printed no output)";
  } catch (e) {
    out.hidden = false;
    out.textContent = e.message;
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- game dumps ---------- */

const GAME_JOB_LABELS = { idle: "Idle", preparing: "Preparing", running: "Dumping", done: "Done", failed: "Failed", aborted: "Stopped" };
const GAME_Q_LABELS = {
  pending: "Waiting", waiting_disc: "Waiting for disc", launching: "Starting game",
  settling: "Loading game", dumping: "Dumping", done: "Done", failed: "Failed", skipped: "Skipped",
};
const GAME_Q_CLASS = {
  pending: "b-gray", waiting_disc: "b-amber", launching: "b-blue", settling: "b-violet",
  dumping: "b-cyan", done: "b-green", failed: "b-red", skipped: "b-gray",
};

function gameFmtSpeed(bytesPerSec) {
  return bytesPerSec > 0 ? fmtBytes(Math.round(bytesPerSec)) + "/s" : "";
}

function gameFmtEta(seconds) {
  if (seconds == null || !isFinite(seconds)) return "";
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return total + " s";
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m < 60) return m + " min" + (s ? " " + s + " s" : "");
  return Math.floor(m / 60) + " h " + (m % 60) + " min";
}

function gameDumpState(state) {
  const s = String(state || "").toLowerCase();
  if (!s || s === "done") return { ok: true, label: "Finished", cls: "b-green" };
  if (s === "running") return { ok: false, label: "Dumping now", cls: "b-amber" };
  return { ok: false, label: "Unfinished (" + s + ")", cls: "b-amber" };
}

function gamesSetBlock(el, sig, html) {
  if (!el || el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  el.innerHTML = html;
}

function gamesSampleRate(prev, key, bytes) {
  const now = performance.now();
  if (!prev || prev.key !== key || bytes < prev.bytes || now - prev.t > 30000) {
    return { key, bytes, t: now, speed: 0 };
  }
  const dt = (now - prev.t) / 1000;
  if (dt < 0.3) return prev;
  return { key, bytes, t: now, speed: Math.max(0, (bytes - prev.bytes) / dt) };
}

function gamesApplyCopy(res) {
  const d = state.games.data;
  if (!d) return;
  if (res.copy) d.copy = res.copy;
  if (Array.isArray(res.pcDumps)) d.pcDumps = res.pcDumps;
  if (typeof res.freeBytes === "number") d.freeBytes = res.freeBytes;
}

function gamesApplyData(data) {
  const g = state.games;
  g.data = data;
  const writable = (data.targets || []).filter((t) => t.writable);
  if (!writable.some((t) => t.mount === g.target)) {
    const usb = writable.filter((t) => !t.internal).sort((a, b) => b.freeBytes - a.freeBytes);
    const inside = writable.filter((t) => t.internal).sort((a, b) => b.freeBytes - a.freeBytes);
    g.target = ((usb[0] || inside[0]) || {}).mount || "";
  }
  const byId = new Map((data.titles || []).map((t) => [t.titleId, t]));
  for (const id of Array.from(g.selected)) {
    const t = byId.get(id);
    if (!t || String(t.mountedFrom || "").trim() || t.installing) g.selected.delete(id);
  }
  if (data.dumper && data.dumper.online) g.probeUntil = 0;
}

async function loadGames(force = false) {
  const g = state.games;
  if (g.lock) return;
  g.lock = true;
  try {
    const data = await api("/api/games" + (force ? "?scan=1" : ""));
    gamesApplyData(data);
  } catch (e) {
    if (!g.data) g.error = e.message;
  }
  g.lock = false;
  g.loaded = true;
  renderGames();
}

function startGamesPolling() {
  stopGamesPolling();
  state.games.timer = setInterval(gamesTick, 1200);
}

function stopGamesPolling() {
  if (state.games.timer) {
    clearInterval(state.games.timer);
    state.games.timer = null;
  }
}

async function gamesTick() {
  const g = state.games;
  if (state.page !== "games" || document.hidden || g.lock) return;
  const d = g.data;
  if (!d) {
    await loadGames();
    return;
  }
  if (g.copyLock) return;
  const copy = d.copy || {};
  const job = d.job || {};
  const queue = d.queue || {};
  const dumpActive = job.state === "preparing" || job.state === "running" || !!queue.active
    || (g.probeUntil && Date.now() < g.probeUntil);
  g.tick++;
  if (copy.active && !dumpActive) {
    let finished = false;
    g.copyLock = true;
    try {
      const res = await api("/api/games/copy");
      gamesApplyCopy(res);
      finished = !(res.copy && res.copy.active);
    } catch (e) {
      /* try again on the next tick */
    }
    g.copyLock = false;
    if (finished && res.copy && res.copy.state === "done" && g.restore) g.restore = null;
    renderGames();
    if (finished) await loadGames();
    return;
  }
  if (dumpActive) {
    await loadGames();
    return;
  }
  if (g.tick % 4 === 0) await loadGames();
}

function gamesActiveHtml(d, g) {
  const parts = [];
  const job = d.job || {};
  const queue = d.queue || {};
  const copy = d.copy || { state: "idle" };
  const jobActive = job.state === "preparing" || job.state === "running";
  const queueItems = Array.isArray(queue.items) ? queue.items : [];
  const jobKey = [job.titleId, job.started, job.copyStarted].join("|");
  g.rates.job = gamesSampleRate(g.rates.job, jobKey, Number(job.copiedBytes || 0));
  if (jobActive) {
    const total = Number(job.totalBytes || 0), done = Number(job.copiedBytes || 0);
    const pct = total > 0 ? Math.max(0, Math.min(100, done / total * 100)) : 0;
    const indet = total <= 0;
    const speed = g.rates.job.key === jobKey ? g.rates.job.speed : 0;
    const eta = speed > 1 && total > 0 ? Math.max(0, (total - done) / speed) : null;
    parts.push(`
      <div class="games-run">
        <div class="games-run-head">
          <div class="head-icon tint-violet">${icon("disc")}</div>
          <div class="head-text">
            <h2>Dumping ${esc(job.title || job.titleId || "game")} <span class="badge b-violet">${esc(GAME_JOB_LABELS[job.state] || job.state)}</span></h2>
            <p class="muted small">${esc(job.message || job.stage || "")}${job.dest ? " &middot; to " + esc(job.dest) : ""}</p>
          </div>
          <div class="queue-head-actions"><button class="btn btn-soft btn-sm danger" type="button" data-gj="abort">${icon("stop")}<span>Stop dump</span></button></div>
        </div>
        <div class="progress-line"><span>${done || total ? fmtBytes(done) + " / " + fmtBytes(total) : "Adding up the game files..."}</span><span class="progress-pct">${indet ? "" : Math.round(pct) + "%"}</span></div>
        <div class="bar big"><div class="bar-fill ${indet ? "indeterminate" : ""}" style="width:${indet ? 35 : pct.toFixed(1)}%"></div></div>
        <div class="q-meta"><span>${speed > 0 ? "Speed " + gameFmtSpeed(speed) + (eta != null ? " &middot; ETA " + gameFmtEta(eta) : "") : ""}</span><span class="q-msg">${esc(job.currentFile || "")}</span></div>
      </div>`);
  }
  if (queueItems.length) {
    const cur = queueItems[queue.current] || null;
    const canSkip = queue.active && cur && ["waiting_disc", "launching", "settling"].includes(cur.state);
    const doneCount = queueItems.filter((i) => ["done", "skipped", "failed"].includes(i.state)).length;
    const itemHtml = queueItems.map((it) => `
      <div class="games-qitem">
        <span class="badge games-qstate ${GAME_Q_CLASS[it.state] || "b-gray"}">${esc(GAME_Q_LABELS[it.state] || it.state || "Waiting")}</span>
        <div class="qi-title"><b>${esc(it.title || it.titleId)}</b>${it.message ? "<span>" + esc(it.message) + "</span>" : ""}</div>
        ${it.isDisc ? '<span class="badge b-gray">Disc</span>' : ""}
      </div>`).join("");
    parts.push(`
      <div class="games-queue">
        <div class="games-queue-head">
          <b>Queue &middot; ${doneCount} of ${queueItems.length} finished${queue.active ? " &middot; runs in the order below" : ""}</b>
          ${canSkip ? '<button class="btn btn-soft btn-sm" type="button" data-gj="skip">' + icon("arrow") + "<span>Skip this title</span></button>" : ""}
          ${queue.active
            ? '<button class="btn btn-soft btn-sm danger" type="button" data-gj="abort">' + icon("stop") + "<span>Stop queue</span></button>"
            : '<button class="btn btn-soft btn-sm" type="button" data-gj="clear">' + icon("trash") + "<span>Clear queue</span></button>"}
        </div>
        ${itemHtml}
      </div>`);
  }
  const copyVisible = copy.state !== "idle" && (copy.active || copy.state === "error" || copy.state === "cancelled"
    || (copy.state === "done" && g.copyHidden !== copy.finishedAt));
  if (copyVisible) {
    const total = Number(copy.totalBytes || 0), done = Number(copy.copiedBytes || 0);
    const pct = total > 0 ? Math.max(0, Math.min(100, done / total * 100)) : 0;
    const running = copy.state === "running";
    const indet = copy.state === "starting" || copy.state === "planning" || (running && total <= 0);
    const upload = copy.direction === "upload";
    const toWhere = upload ? "the PS5" : "this PC";
    const fromWhere = upload ? "this PC" : "the PS5";
    const stateLabel = copy.active
      ? (upload ? "Copying to PS5" : "Copying")
      : copy.state === "done" ? (upload ? "Copied to PS5" : "Saved")
        : copy.state === "cancelled" ? "Cancelled" : "Failed";
    const stateCls = copy.state === "done" ? "b-green" : copy.state === "error" ? "b-red" : copy.state === "cancelled" ? "b-amber" : "b-cyan";
    const speed = running ? Number(copy.speed || 0) : 0;
    const folders = Array.isArray(copy.folders) ? copy.folders : [];
    const chips = folders.map((f) => {
      const fDone = copy.active && (f.state === "done" || f.state === "skipped");
      const kindBadge = (f.kind === "dlc" || /-ac$/.test(f.folder)) ? '<span class="badge b-pink">DLC</span>' : '<span class="badge b-blue">Game</span>';
      return `<span class="games-chip${fDone ? " is-done" : ""}" title="${esc(f.folder)}">${kindBadge}<span>${esc(f.title || f.folder)}</span>${fDone ? " &#10003;" : ""}</span>`;
    }).join("");
    const matchedNote = copy.verified
      ? ` <span class="badge b-green" title="All files were checked against the sizes on ${fromWhere}.">Sizes match</span>`
      : "";
    const skipNote = copy.skippedFiles ? " &middot; " + copy.skippedFiles + " files already on " + toWhere : "";
    const readingText = upload ? "Reading the dump folders on this PC..." : "Reading the folder list from the PS5...";
    parts.push(`
      <div class="games-run">
        <div class="games-run-head">
          <div class="head-icon ${upload ? "tint-blue" : "tint-green"}">${icon(upload ? "upload" : "download")}</div>
          <div class="head-text">
            <h2>${upload ? "Copying" : "Saving"} ${esc(copy.title || copy.folder || "dump")} to ${toWhere} <span class="badge ${stateCls}">${stateLabel}</span>${matchedNote}</h2>
            <p class="muted small">${esc(copy.message || "")}</p>
          </div>
          <div class="queue-head-actions">
            ${copy.active ? '<button class="btn btn-soft btn-sm danger" type="button" data-gj="copy-cancel">' + icon("stop") + "<span>Cancel copy</span></button>" : ""}
            ${copy.state === "done" ? '<button class="btn btn-soft btn-sm" type="button" data-gj="copy-hide">' + icon("x") + "<span>Hide</span></button>" : ""}
          </div>
        </div>
        ${chips ? '<div class="games-chips">' + chips + "</div>" : ""}
        ${copy.state === "error" ? "" : `
        <div class="progress-line"><span>${total > 0 ? fmtBytes(done) + " / " + fmtBytes(total) + (copy.totalFiles ? " &middot; " + copy.filesDone + " / " + copy.totalFiles + " files" : "") : (indet ? readingText : "")}</span><span class="progress-pct">${indet ? "" : Math.round(pct) + "%"}</span></div>
        <div class="bar big"><div class="bar-fill ${indet ? "indeterminate" : ""}" style="width:${indet ? 35 : pct.toFixed(1)}%"></div></div>
        <div class="q-meta"><span>${speed > 0 ? "Speed " + gameFmtSpeed(speed) + (copy.eta != null ? " &middot; ETA " + gameFmtEta(copy.eta) : "") : ""}${skipNote}</span><span class="q-msg">${esc(copy.currentFile || "")}</span></div>`}
      </div>`);
  }
  return parts.join("");
}

function renderGamesDest(d, g, dum, dumperBusy) {
  const el = $("#games-dest");
  if (!el) return;
  const writable = (d.targets || []).filter((t) => t.writable);
  const selected = Array.from(g.selected);
  const hasTitles = (d.titles || []).length > 0;
  let inner = "";
  if (!dum.online) {
    inner = '<span class="muted small">' + (d.host ? "Start the App Dumper to choose a destination and dump a game." : "Set your PS5 address in Settings first.") + "</span>";
  } else if (!writable.length) {
    inner = icon("alert") + '<span class="muted small">The PS5 has no writable destination. Plug in an exFAT USB drive, or free space on console storage (the App Dumper keeps 10 GB free).</span>';
  } else {
    const opts = writable.map((t) => {
      const name = t.internal ? "Console storage (/data)" : "USB drive (" + t.mount + ")";
      return '<option value="' + esc(t.mount) + '"' + (t.mount === g.target ? " selected" : "") + ">" + esc(name) + " &middot; " + fmtBytes(t.freeBytes) + " free</option>";
    }).join("");
    inner = '<label class="games-dest-label" for="games-target">' + icon("archive") + "<span>Destination on the PS5</span></label>"
      + '<select id="games-target" class="input"' + (dumperBusy ? " disabled" : "") + ">" + opts + "</select>"
      + '<label class="check" title="Replace a finished dump of the same game. Leave it off to skip a game that is already dumped."><input id="games-replace" type="checkbox"' + (g.replace ? " checked" : "") + (dumperBusy ? " disabled" : "") + "> Replace existing dumps</label>";
    if (selected.length) {
      const disabled = dumperBusy || !g.target || !hasTitles;
      inner += '<button id="games-queue-btn" class="btn btn-primary btn-sm" type="button"' + (disabled ? " disabled" : "") + ">" + icon("play") + "<span>Dump " + selected.length + " selected</span></button>"
        + '<button id="games-queue-clear-sel" class="btn btn-ghost btn-sm" type="button">Clear</button>';
    }
    const cur = writable.find((t) => t.mount === g.target);
    if (cur && cur.internal) {
      inner += '<span class="games-dest-note">Console storage works without a USB drive. A big game can fill the drive; a USB drive is safer for large dumps.</span>';
    }
  }
  gamesSetBlock(el, JSON.stringify([
    dum.online, d.host, writable.map((t) => [t.mount, t.freeBytes]), g.target, g.replace,
    selected.slice().sort(), dumperBusy, hasTitles,
  ]), '<div class="games-dest">' + inner + "</div>");
}

function renderGameTitles(d, g, dum, dumperBusy) {
  const el = $("#games-titles");
  if (!el) return;
  const titles = (d.titles || []).slice().sort((a, b) => {
    if (a.isRunning !== b.isRunning) return a.isRunning ? -1 : 1;
    return String(a.title || "").localeCompare(String(b.title || ""));
  });
  const count = $("#games-title-count");
  if (count) count.textContent = titles.length ? titles.length + (titles.length === 1 ? " title" : " titles") : "0";
  if (!titles.length) {
    let html = "", sig = "";
    if (!d.host) {
      sig = "nohost";
      html = '<div class="empty-state">' + icon("console") + "<b>No console connected</b><span>Set the PS5 address in Settings, then start the App Dumper.</span></div>";
    } else if (!dum.online) {
      sig = "offline";
      html = '<div class="empty-state">' + icon("disc") + "<b>The App Dumper is off</b><span>Press Start App Dumper above to list the installed games. The game list comes from the dumper, so it is not shown over FTP.</span></div>";
    } else {
      sig = "empty";
      html = '<div class="empty-state">' + icon("search") + "<b>No installed titles found</b><span>The App Dumper did not find any installed games or apps on this PS5.</span></div>";
    }
    gamesSetBlock(el, sig, html);
    return;
  }
  const dumps = d.dumps || [];
  const canQueue = !!dum.canLaunch;
  const rows = titles.map((t) => {
    const done = dumps.filter((x) => x.titleId === t.titleId);
    const mountedFrom = String(t.mountedFrom || "").trim();
    const mounted = !!mountedFrom;
    const badges = [];
    if (t.isRunning) badges.push('<span class="badge b-green">Running</span>');
    if (mounted) badges.push('<span class="badge b-amber" title="Runs from a folder on the PS5 (ShadowMountPlus), not from its installed package. There is nothing to dump.">MOUNT</span>');
    if (t.isPs4) badges.push('<span class="badge b-gray">PS4</span>');
    if (t.media === "disc") badges.push('<span class="badge ' + (t.discIn === false ? "b-amber" : "b-gray") + '">' + (t.discIn === false ? "Disc out" : "Disc") + "</span>");
    if (t.installing) badges.push('<span class="badge b-amber">Installing' + (t.installed ? " " + t.installed + "%" : "") + "</span>");
    if (done.length) {
      const usable = done.some((x) => gameDumpState(x.state).ok);
      badges.push(usable
        ? '<span class="badge b-green" title="A finished dump of this title is on the PS5 already.">Dumped</span>'
        : '<span class="badge b-amber" title="Only an unfinished dump of this title is on the PS5.">Unfinished dump</span>');
    }
    let why = "";
    if (dumperBusy) why = "A dump or queue is running. Wait for it to finish.";
    else if (dum.needsCode) why = "Enter the access code from the PS5 first.";
    else if (mounted) why = "This title is a mount: it runs from " + mountedFrom + " instead of its package (ShadowMountPlus), so there is nothing to dump.";
    else if (!g.target) why = "No writable destination on the PS5.";
    else if (!t.isRunning && !dum.canLaunch) why = "This console build cannot start titles from here. Start this game on the PS5, then press Dump again.";
    else if (t.installing) why = "The game is still installing.";
    const checked = g.selected.has(t.titleId);
    const canPick = canQueue && !dumperBusy && !mounted && !t.installing;
    const pickTitle = mounted
      ? "This title runs from a folder on the PS5 (ShadowMountPlus). There is nothing to dump."
      : (canQueue ? "Tick to dump this title in a queue with others" : "This console build cannot start titles, so a queue is not available.");
    return `
      <div class="games-row ${t.isRunning ? "is-running" : ""}">
        <label class="games-pick" title="${esc(pickTitle)}"><input type="checkbox" data-game-pick="${esc(t.titleId)}"${checked ? " checked" : ""}${canPick ? "" : " disabled"}></label>
        <div class="games-ico">${icon("disc")}${t.hasIcon ? '<img loading="lazy" alt="" src="/api/games/icon?title=' + encodeURIComponent(t.titleId) + '" onerror="this.remove()">' : ""}</div>
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(t.title)}</b>${badges.join("")}</div>
          <div class="games-row-sub muted small">${esc(t.titleId)}${t.version ? " &middot; v" + esc(t.version) : ""}${t.addcont ? " &middot; " + t.addcont + " DLC" : ""}${t.installed && t.installed < 100 && !t.installing ? " &middot; " + t.installed + "% installed" : ""}</div>
        </div>
        <div class="games-row-side">
          <button class="btn btn-primary btn-sm" type="button" data-game-dump="${esc(t.titleId)}"${why ? ' disabled title="' + esc(why) + '"' : ""}>${icon("play")}<span>Dump</span></button>
        </div>
      </div>`;
  }).join("");
  const sig = JSON.stringify([
    dum.online, dum.canLaunch, dum.needsCode, dumperBusy, g.target, Array.from(g.selected).sort(),
    titles.map((t) => [t.titleId, t.title, t.version, t.isRunning, t.installing, t.installed, t.media, t.discIn, t.addcont, t.hasIcon, t.mountedFrom]),
    dumps.map((x) => [x.folder, x.titleId, x.state]).sort(),
  ]);
  gamesSetBlock(el, sig, rows);
}

function renderPs5Dumps(d, g, copyActive) {
  const el = $("#games-ps5-dumps");
  if (!el) return;
  const dum = d.dumper || {};
  const dumps = (d.dumps || []).slice().sort((a, b) => {
    if (a.internal !== b.internal) return a.internal ? 1 : -1;
    if (!!a.onPc !== !!b.onPc) return a.onPc ? 1 : -1;
    return String(a.title || a.folder).localeCompare(String(b.title || b.folder));
  });
  if (!dumps.length) {
    let html = "", sig = "";
    if (!d.host) {
      sig = "nohost";
      html = '<div class="empty-state">' + icon("archive") + "<b>No console connected</b><span>Set the PS5 address in Settings first.</span></div>";
    } else if (!dum.online) {
      const ftpPort = (state.config && state.config.ftp_port) || 2121;
      sig = "offline|" + (d.ftpError || "");
      html = '<div class="empty-state">' + icon("archive") + "<b>No dumps found over FTP</b><span>"
        + (d.ftpError
          ? esc(d.ftpError) + " Check that the FTP server (port " + esc(ftpPort) + ") is on."
          : "There are no dump folders in the default dump folders on the PS5 yet. Start the App Dumper to dump a game, or to see dumps in custom folders.")
        + "</span></div>";
    } else {
      const hidden = dum.needsCode || !d.consoleListed;
      sig = "online|" + (d.dumpsError || "") + "|" + (hidden ? "1" : "0");
      const extra = d.dumpsError
        ? " " + esc(d.dumpsError)
        : (hidden ? " Enter the access code to see dumps on console storage." : "");
      html = '<div class="empty-state">' + icon("archive") + "<b>No dumps on the PS5 yet</b><span>Pick a game above and press Dump." + extra + "</span></div>";
    }
    gamesSetBlock(el, sig, html);
    return;
  }
  const copy = d.copy || {};
  const copyingFolders = new Set(copyActive ? (copy.folders || []).map((f) => f.folder) : []);
  const copyToPs5 = !!(copyActive && copy.direction === "upload");
  const groups = dumpGroups(dumps);
  const rows = groups.map((grp) => {
    const all = grp.loose ? [grp.primary] : [grp.primary, ...grp.subs].filter(Boolean);
    const head = grp.head;
    const okAll = all.filter((x) => gameDumpState(x.state).ok);
    const dlcCount = grp.subs.filter((x) => x.isDlc || x.kind === "dlc").length;
    const totalBytes = okAll.reduce((n, x) => n + Number(x.bytes || 0), 0);
    const onPcAll = okAll.length > 0 && okAll.every((x) => x.onPc);
    const copyingGrp = all.some((x) => copyingFolders.has(x.folder));
    const where = head.internal ? "Console storage" : "USB (" + head.mount + ")";
    const st = gameDumpState(grp.primary ? grp.primary.state : head.state);
    const badges = [];
    if (!grp.loose) {
      badges.push('<span class="badge b-blue" title="Title ID ' + esc(grp.titleId) + '">' + esc(grp.titleId) + "</span>");
      if (dlcCount) badges.push('<span class="badge b-pink" title="DLC dump folders of this game. They are saved together with the game.">' + dlcCount + " DLC</span>");
      const more = grp.subs.length - dlcCount;
      if (more > 0) badges.push('<span class="badge b-gray">' + more + " more folder" + (more === 1 ? "" : "s") + "</span>");
    }
    badges.push('<span class="badge b-gray">' + esc(where) + "</span>");
    if (head.source === "ftp") badges.push('<span class="badge b-gray">Found over FTP</span>');
    if (grp.primary) badges.push('<span class="badge ' + st.cls + '">' + esc(st.label) + "</span>");
    if (onPcAll) badges.push('<span class="badge b-green" title="All finished folders of this title are in data/dumps on this PC.">On this PC</span>');
    let why = "";
    if (copyingGrp) why = copyToPs5 ? "These folders are being copied to the PS5 now." : "These folders are being copied to this PC now.";
    else if (copyActive) why = copyToPs5 ? "A copy to the PS5 is running. Wait for it to finish or cancel it." : "A copy is already running. Wait for it to finish or cancel it.";
    else if (!okAll.length) why = "No finished dump folder for this title yet. Wait for the dump to finish, or dump the game again.";
    let tip = "";
    if (!why) {
      const extra = grp.subs.length
        ? " and its " + grp.subs.length + " other dump folder" + (grp.subs.length === 1 ? "" : "s") + (dlcCount ? " (" + dlcCount + " DLC)" : "")
        : "";
      tip = "Copy the game folder" + extra + " to this PC in one click. Finished folders only.";
    }
    const onPcCount = okAll.filter((x) => x.onPc).length;
    const partialNote = okAll.length && onPcCount && !onPcAll ? " &middot; " + onPcCount + " already on this PC" : "";
    const label = copyingGrp ? (copyToPs5 ? "Copying to PS5..." : "Copying...") : (onPcAll ? "Save to PC again" : "Save to PC");
    const count = all.length;
    const subLine = grp.loose
      ? esc(head.remote || head.folder)
      : esc(grp.titleId) + " &middot; " + okAll.length + " of " + count + " folder" + (count === 1 ? "" : "s") + " finished"
        + (grp.primary ? "" : " (game folder not found)") + " &middot; " + esc(grp.primary ? grp.primary.folder : head.folder) + partialNote;
    const saveBtn = `<button class="btn ${onPcAll && !why ? "btn-soft" : "btn-primary"} btn-sm" type="button" data-game-save data-title-id="${esc(grp.titleId)}" data-mount="${esc(head.mount)}" data-dir="${esc(head.dir || "")}" data-folder="${esc(head.folder)}" data-title="${esc(grp.title)}" data-bytes="${Number(head.bytes || 0)}"${why ? ' disabled title="' + esc(why) + '"' : ' title="' + esc(tip) + '"'}>${icon("download")}<span>${label}</span></button>`;
    const subRows = grp.subs.map((x) => {
      const sst = gameDumpState(x.state);
      const sdlc = !!(x.isDlc || x.kind === "dlc");
      const swhere = x.internal ? "Console storage" : "USB (" + x.mount + ")";
      return `
      <div class="games-row games-sub${copyingFolders.has(x.folder) ? " is-running" : ""}">
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(x.title || x.folder)}</b><span class="badge ${sdlc ? "b-pink" : "b-gray"}">${sdlc ? "DLC" : "Folder"}</span><span class="badge b-gray">${esc(swhere)}</span><span class="badge ${sst.cls}">${esc(sst.label)}</span>${x.inUse ? '<span class="badge b-amber" title="A game is running from this dump folder (ShadowMountPlus).">In use</span>' : ""}${x.onPc ? '<span class="badge b-green" title="A folder with this name is in data/dumps on this PC.">On this PC</span>' : ""}</div>
          <div class="games-row-sub muted small">${esc(x.remote || x.folder)}</div>
        </div>
        <div class="games-row-side"><span class="games-size">${x.bytes ? fmtBytes(x.bytes) : ""}</span></div>
      </div>`;
    }).join("");
    return `
      <div class="games-group">
        <div class="games-row${copyingGrp ? " is-running" : ""}">
          <div class="games-ico">${icon(grp.loose ? "archive" : "disc")}</div>
          <div class="games-row-text">
            <div class="games-row-title"><b>${esc(grp.title)}</b>${badges.join("")}</div>
            <div class="games-row-sub muted small">${subLine}</div>
          </div>
          <div class="games-row-side">
            <span class="games-size">${totalBytes ? fmtBytes(totalBytes) : ""}</span>
            ${saveBtn}
          </div>
        </div>
        ${subRows}
      </div>`;
  }).join("");
  const sig = JSON.stringify([
    dumps.map((x) => [x.folder, x.mount, x.dir, x.title, x.state, x.internal, x.inUse, x.bytes, x.onPc, x.remote, x.source, x.isDlc, x.kind, x.titleId]),
    Array.from(copyingFolders).sort(), copyActive, copy.direction || "",
  ]);
  gamesSetBlock(el, sig, rows);
}
function dumpGroups(items) {
  // Group dump folders by title ID: the game folder plus its DLC folders (and PS4 patch folders).
  const byTitle = new Map();
  const groups = [];
  for (const x of items) {
    const tid = String(x.titleId || "");
    const isDlc = !!(x.isDlc || x.kind === "dlc");
    if (!tid) {
      groups.push({ key: "one|" + x.folder, titleId: "", title: x.title || x.infoTitle || x.folder, primary: x, subs: [], head: x, loose: true });
      continue;
    }
    let grp = byTitle.get(tid);
    if (!grp) {
      grp = { key: tid, titleId: tid, title: tid, primary: null, subs: [], head: null, loose: false };
      byTitle.set(tid, grp);
      groups.push(grp);
    }
    if (isDlc) grp.subs.push(x);
    else if (!grp.primary) grp.primary = x;
    else grp.subs.push(x);
  }
  for (const grp of groups) {
    if (grp.loose) continue;
    grp.head = grp.primary || grp.subs[0];
    if (grp.primary) grp.title = grp.primary.title || grp.primary.infoTitle || grp.titleId;
    grp.subs.sort((a, b) => {
      const ad = (a.isDlc || a.kind === "dlc") ? 1 : 0;
      const bd = (b.isDlc || b.kind === "dlc") ? 1 : 0;
      if (ad !== bd) return ad - bd;
      return String(a.folder).localeCompare(String(b.folder));
    });
  }
  return groups;
}

function renderPcDumps(d, g, copyActive) {
  const el = $("#games-pc-dumps");
  if (!el) return;
  const items = (d.pcDumps || []).slice().sort((a, b) => String(b.modified || "").localeCompare(String(a.modified || "")));
  if (!items.length) {
    gamesSetBlock(el, "empty", '<div class="empty-state">' + icon("folder") + "<b>No dumps on this PC yet</b><span>Press Save to PC on a dump above. The dump folders are copied to <code>data/dumps</code> over FTP, with a progress bar and a size check.</span></div>");
    return;
  }
  const mapped = items.map((x) => Object.assign({}, x, { title: x.infoTitle || x.folder }));
  const groups = dumpGroups(mapped);
  const copy = d.copy || {};
  const copyingFolders = new Set(copyActive ? (copy.folders || []).map((f) => f.folder) : []);
  const rows = groups.map((grp) => {
    const all = grp.loose ? [grp.primary] : [grp.primary, ...grp.subs].filter(Boolean);
    const head = grp.head;
    const totalBytes = all.reduce((n, x) => n + Number(x.bytes || 0), 0);
    const totalFiles = all.reduce((n, x) => n + Number(x.files || 0), 0);
    const dlcCount = grp.subs.filter((x) => x.isDlc || x.kind === "dlc").length;
    const missingEboot = grp.loose ? !head.isDump : (grp.primary ? !grp.primary.isDump : true);
    const copyingGrp = all.some((x) => copyingFolders.has(x.folder));
    const badges = ['<span class="badge b-green">On this PC</span>'];
    if (!grp.loose) {
      badges.push('<span class="badge b-blue" title="Title ID ' + esc(grp.titleId) + '">' + esc(grp.titleId) + "</span>");
      if (dlcCount) badges.push('<span class="badge b-pink" title="DLC dump folders saved with this game.">' + dlcCount + " DLC</span>");
      const more = grp.subs.length - dlcCount;
      if (more > 0) badges.push('<span class="badge b-gray">' + more + " more folder" + (more === 1 ? "" : "s") + "</span>");
      if (!grp.primary) badges.push('<span class="badge b-amber" title="Only DLC folders for this title are on this PC. Save the game folder too to play it from a folder.">Game folder missing</span>');
    }
    if (missingEboot) badges.push('<span class="badge b-amber" title="There is no eboot.bin or sce_sys folder here. The copy may be unfinished.">No eboot.bin</span>');
    if (copyingGrp) badges.push('<span class="badge b-cyan">Copying now</span>');
    const folderLine = grp.loose ? head.folder : (grp.primary ? grp.primary.folder : grp.subs.map((x) => x.folder).join(", "));
    const openFolder = grp.primary ? grp.primary.folder : head.folder;
    const restoreOn = g.restore && g.restore.folder === openFolder;
    let restoreBtn = "";
    if (!grp.loose) {
      const rWhy = copyActive ? "A copy is running. Wait for it to finish or cancel it." : (restoreOn ? "The copy panel for this group is open above." : "Copy this game and its DLC folders back to the PS5 for playing.");
      restoreBtn = '<button class="btn btn-primary btn-sm" type="button" data-game-restore="' + esc(openFolder) + '"' + (copyActive ? " disabled" : "") + ' title="' + esc(rWhy) + '">' + icon("upload") + "<span>Copy to PS5</span></button>";
    }
    const removeBtn = grp.loose
      ? '<button class="btn btn-soft btn-sm danger" type="button" data-game-delete="' + esc(head.folder) + '" title="Delete this folder from this PC">' + icon("trash") + "<span>Remove</span></button>"
      : '<button class="btn btn-soft btn-sm danger" type="button" data-game-delete-group="' + esc(grp.titleId) + '" title="Delete this group from this PC">' + icon("trash") + "<span>Remove</span></button>";
    const subRows = grp.subs.map((x) => {
      const sdlc = !!(x.isDlc || x.kind === "dlc");
      return `
      <div class="games-row games-sub">
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(x.title)}</b><span class="badge ${sdlc ? "b-pink" : "b-gray"}">${sdlc ? "DLC" : "Folder"}</span>${x.isDump ? "" : '<span class="badge b-amber" title="There is no eboot.bin or sce_sys folder here.">No eboot.bin</span>'}</div>
          <div class="games-row-sub muted small">${esc(x.folder)} &middot; ${fmtBytes(x.bytes || 0)} &middot; ${x.files || 0} files</div>
        </div>
        <div class="games-row-side">
          <button class="btn btn-ghost btn-sm" type="button" data-game-open="${esc(x.folder)}" title="Open this folder on this PC">${icon("folder")}<span>Open</span></button>
        </div>
      </div>`;
    }).join("");
    return `
      <div class="games-group${copyingGrp ? " is-running" : ""}">
        <div class="games-row">
          <div class="games-ico">${icon(grp.loose ? "folder" : "disc")}</div>
          <div class="games-row-text">
            <div class="games-row-title"><b>${esc(grp.title)}</b>${badges.join("")}</div>
            <div class="games-row-sub muted small">${esc(folderLine)} &middot; ${fmtBytes(totalBytes)} &middot; ${totalFiles} files${head.modified ? " &middot; " + esc(head.modified) : ""}</div>
          </div>
          <div class="games-row-side">
            <button class="btn btn-soft btn-sm" type="button" data-game-open="${esc(openFolder)}">${icon("folder")}<span>Open</span></button>
            ${restoreBtn}
            ${removeBtn}
          </div>
        </div>
        ${subRows}
      </div>`;
  }).join("");
  const sig = JSON.stringify([
    mapped.map((x) => [x.folder, x.bytes, x.files, x.modified, x.isDump, x.copying, x.isDlc, x.kind, x.titleId, x.infoTitle, x.hasInfo, x.valid]),
    Array.from(copyingFolders).sort(), copyActive, g.restore ? g.restore.folder : "",
  ]);
  gamesSetBlock(el, sig, rows);
}

function renderRestorePanel(d, g, copyActive) {
  const el = $("#games-restore-panel");
  if (!el) return;
  const r = g.restore;
  if (!r) {
    if (el.dataset.sig !== "closed") {
      el.dataset.sig = "closed";
      el.innerHTML = "";
    }
    return;
  }
  const gameCount = r.folders.filter((f) => f.kind !== "dlc").length;
  const dlcCount = r.folders.length - gameCount;
  const bits = [];
  if (gameCount) bits.push(gameCount + " game folder" + (gameCount === 1 ? "" : "s"));
  if (dlcCount) bits.push(dlcCount + " DLC folder" + (dlcCount === 1 ? "" : "s"));
  let body = "";
  if (r.loading) {
    body = '<span class="muted small">Looking for drives on the PS5...</span>';
  } else if (r.error) {
    body = icon("alert") + '<span class="muted small">' + esc(r.error) + "</span>";
  } else {
    const opts = r.targets.map((t) => {
      const name = t.internal ? "Console storage (/data)" : ((t.fs === "usb" || String(t.mount).startsWith("/mnt/usb")) ? "USB drive" : "Extended drive") + " (" + t.mount + ")";
      const free = t.freeBytes ? " &middot; " + fmtBytes(t.freeBytes) + " free" : "";
      return '<option value="' + esc(t.mount) + '"' + (t.mount === r.mount ? " selected" : "") + ">" + esc(name + free) + "</option>";
    }).join("");
    const lock = copyActive || r.busy;
    const disabled = lock || !r.mount || !r.targets.length;
    body = '<label class="games-dest-label" for="games-restore-target">' + icon("archive") + "<span>Drive on the PS5</span></label>"
      + '<select id="games-restore-target" class="input"' + (lock ? " disabled" : "") + ">" + opts + "</select>"
      + '<label class="check" title="Delete the old folder on the PS5 before the copy. Leave it off to be asked before anything is replaced."><input id="games-restore-replace" type="checkbox"' + (r.overwrite ? " checked" : "") + (lock ? " disabled" : "") + "> Replace folders that are already on the PS5</label>"
      + '<button class="btn btn-primary btn-sm" id="games-restore-go" type="button"' + (disabled ? " disabled" : "") + ">" + icon("upload") + "<span>" + (r.busy ? "Starting..." : (copyActive ? "Copy running..." : "Copy to PS5")) + "</span></button>";
    if (r.source === "ftp") {
      body += '<span class="games-dest-note">The App Dumper is off, so the free space on the PS5 is not known and is not checked. Start the App Dumper to see free space.</span>';
    }
  }
  const html = `<div class="games-restore">
    <div class="games-restore-head">
      <div class="head-icon tint-blue">${icon("upload")}</div>
      <div class="head-text">
        <h2>Copy ${esc(r.title || r.folder)} to the PS5 <span class="badge b-blue">${esc(bits.join(" + ") || "1 folder")}</span></h2>
        <p class="muted small">Game folders go to <code>homebrew/</code>, where ShadowMountPlus finds them. DLC folders go to <code>homebrew/ps5-app-dumper/dumps/</code>, out of the game scan paths. Close the game on the PS5 before you replace a folder.</p>
      </div>
      <div class="queue-head-actions"><button class="btn btn-soft btn-sm" type="button" data-game-restore-cancel>${icon("x")}<span>Hide</span></button></div>
    </div>
    <div class="games-dest">${body}</div>
    <p class="games-dest-note muted small">A game started from a folder does not load DLC by itself. To play DLC from folder dumps, the PS5 needs dlc_emu; this app does not set it up.</p>
  </div>`;
  const sig = JSON.stringify([
    r.folder, r.title, r.loading, r.error, r.mount, r.overwrite, r.busy, copyActive, r.source,
    r.targets.map((t) => [t.mount, t.freeBytes, t.internal, t.fs]),
    r.folders.map((f) => [f.folder, f.kind]),
  ]);
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  el.innerHTML = html;
}

function renderGames() {
  const g = state.games;
  const d = g.data;
  if (!d) return;
  const dum = d.dumper || {};
  const copy = d.copy || { state: "idle" };
  const job = d.job || {};
  const queue = d.queue || {};
  const jobActive = job.state === "preparing" || job.state === "running";
  const dumpActive = jobActive || !!queue.active;
  const copyActive = !!copy.active;

  const badge = $("#nav-games-badge");
  if (badge) {
    const n = (copyActive ? 1 : 0) + (dumpActive ? 1 : 0);
    badge.hidden = n === 0;
    badge.textContent = n ? String(n) : "";
  }

  const pill = $("#games-dumper-pill");
  if (pill) {
    if (!d.host) { pill.className = "badge b-gray"; pill.textContent = "No console"; }
    else if (dum.online) { pill.className = "badge b-green"; pill.textContent = "Online · port " + dum.port; }
    else { pill.className = "badge b-gray"; pill.textContent = "Offline"; }
  }

  const notice = $("#games-dumper-notice");
  const actions = $("#games-dumper-actions");
  const codeBox = $("#games-code-box");
  let noticeSig = "", noticeCls = "notice", noticeHtml = "", actionsSig = "", actionsHtml = "";
  if (!d.host) {
    noticeSig = "nohost";
    noticeHtml = icon("wifi") + "<div><b>No PS5 address is set.</b><span>Open Settings and enter the IP address of your console, then come back to this page.</span></div>"
      + '<button class="btn btn-soft btn-sm" type="button" data-goto="settings">' + icon("settings") + "<span>Open Settings</span></button>";
  } else if (!dum.online) {
    noticeSig = "offline";
    noticeCls = "notice warn";
    const elfPort = (state.config && state.config.elf_port) || 9021;
    noticeHtml = icon("alert") + "<div><b>The App Dumper is not running on the PS5.</b><span>Press Start App Dumper. It needs the ELF loader (port " + esc(elfPort) + ") on. The latest release is downloaded from GitHub and sent to the console; the web page then opens on port 8081.</span></div>"
      + '<button id="games-start-dumper" class="btn btn-primary btn-sm" type="button">' + icon("play") + "<span>Start App Dumper</span></button>";
    actionsSig = "offline|" + (d.ftpError || "");
    actionsHtml = '<span class="muted small">Dumps already on the PS5 in the default folders can still be copied to this PC over FTP. FTP: '
      + (d.ftpError ? esc(d.ftpError) : "on") + "</span>";
  } else {
    noticeSig = "online";
    const bits = [];
    if (dum.needsCode) bits.push('<span class="badge b-amber">Access code needed</span>');
    if (dum.error && !dum.needsCode) bits.push('<span class="muted small">' + esc(dum.error) + "</span>");
    if (d.shadowMount) bits.push('<span class="badge b-amber" title="ShadowMountPlus is running. It links dumps back to games, so a game it serves from a folder shows MOUNT and cannot be dumped again.">ShadowMountPlus is on</span>');
    actionsSig = [dum.openUrl, dum.needsCode, dum.error, d.shadowMount, d.dumpsError].join("|");
    actionsHtml = '<a class="btn btn-soft btn-sm" href="' + esc(dum.openUrl) + '" target="_blank" rel="noopener">' + icon("link") + "<span>Open App Dumper page</span></a>" + bits.join("");
  }
  if (notice) {
    notice.hidden = !noticeHtml;
    notice.className = noticeCls;
    gamesSetBlock(notice, noticeSig, noticeHtml);
  }
  if (actions) {
    actions.hidden = !actionsHtml;
    gamesSetBlock(actions, actionsSig, actionsHtml);
  }
  if (codeBox) codeBox.hidden = !(dum.online && dum.needsCode);

  const activeEl = $("#games-active");
  if (activeEl) {
    const activeHtml = gamesActiveHtml(d, g);
    activeEl.hidden = !activeHtml;
    if (activeEl.innerHTML !== activeHtml) activeEl.innerHTML = activeHtml;
  }

  renderGamesDest(d, g, dum, dumpActive);
  renderGameTitles(d, g, dum, dumpActive);
  renderPs5Dumps(d, g, copyActive);
  renderRestorePanel(d, g, copyActive);
  renderPcDumps(d, g, copyActive);
  const pcDir = $("#games-pc-dir");
  if (pcDir) pcDir.textContent = d.dumpsDir || "data/dumps";
  const space = $("#games-pc-space");
  if (space) space.textContent = typeof d.freeBytes === "number" ? fmtBytes(d.freeBytes) + " free on this PC." : "";
  const sub = $("#games-dumps-sub");
  if (sub) {
    sub.textContent = d.dumpsSource === "ftp"
      ? "The App Dumper is off, so these dumps were found over FTP in the default folders (USB drives and console storage), grouped by game. Save to PC copies the game folder and its finished DLC folders together."
      : "Dumps the App Dumper finds on USB drives and console storage, grouped by game. Save to PC copies the game folder and its finished DLC folders together.";
  }
}

async function startDumper(btn) {
  if (btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Downloading and sending...</span>';
  try {
    const res = await api("/api/games/start-dumper", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    toast(res.message, "ok");
    state.games.probeUntil = Date.now() + 25000;
    startGamesPolling();
    setTimeout(() => { if (state.page === "games") loadGames(); }, 2500);
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function unlockDumper(btn) {
  const input = $("#games-code");
  const code = ((input && input.value) || "").replace(/\D/g, "");
  if (code.length !== 6) {
    toast("Enter the 6-digit access code shown on the PS5 screen.", "err");
    return;
  }
  if (btn) {
    btn.disabled = true;
    btn.dataset.old = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  try {
    const res = await api("/api/games/unlock", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) });
    toast(res.message, "ok");
    if (input) input.value = "";
    await loadGames();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) {
    btn.disabled = false;
    if (btn.dataset.old) btn.innerHTML = btn.dataset.old;
  }
}

async function showCodeOnTv(btn) {
  if (btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  try {
    const res = await api("/api/games/show-code", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    toast(res.message, "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function startDump(ids, btn) {
  const g = state.games;
  if (!ids || !ids.length) { toast("Pick at least one game.", "err"); return; }
  if (g.busy) return;
  if (!g.target) { toast("Pick a destination on the PS5 first.", "err"); return; }
  const d = g.data || {};
  const titles = d.titles || [];
  for (const id of ids) {
    const t = titles.find((x) => x.titleId === id);
    if (t && String(t.mountedFrom || "").trim()) {
      toast(t.title + " runs from " + String(t.mountedFrom).trim() + " instead of its package (ShadowMountPlus), so there is nothing to dump.", "err");
      return;
    }
  }
  const running = d.running || [];
  const direct = ids.length === 1 && running.includes(ids[0]);
  if (!direct && running.length) {
    const names = running.map((id) => {
      const t = titles.find((x) => x.titleId === id);
      return t ? t.title : id;
    }).join(", ");
    const lead = ids.length === 1
      ? "Starting " + ((titles.find((x) => x.titleId === ids[0]) || {}).title || ids[0])
      : "Starting the queue";
    if (!confirm(lead + " closes the game that is running now (" + names + "). The App Dumper starts each game to dump it. Continue?")) return;
  }
  g.busy = "dump";
  if (btn) {
    btn.dataset.old = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>';
  }
  try {
    const send = (overwrite) => api("/api/games/dump", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ titleIds: ids, target: g.target, overwrite, launch: true }),
    });
    let res;
    try {
      res = await send(!!g.replace);
    } catch (e) {
      if (e.data && e.data.exists) {
        if (!confirm("A finished dump of this game is already on the PS5. Replace it with a new dump?")) return;
        res = await send(true);
      } else {
        throw e;
      }
    }
    toast(res.message, "ok");
    g.selected.clear();
    g.replace = false;
    await loadGames();
  } catch (e) {
    toast(e.message, "err");
    if (/access code/i.test(e.message || "")) await loadGames();
  } finally {
    g.busy = "";
    renderGames();
  }
}

async function gamesAction(kind, btn) {
  const g = state.games;
  if (!g.data) return;
  if (kind === "copy-hide") {
    g.copyHidden = (g.data.copy && g.data.copy.finishedAt) || 1;
    renderGames();
    return;
  }
  if (btn) btn.disabled = true;
  try {
    let res = null;
    if (kind === "abort") res = await api("/api/games/abort", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    else if (kind === "skip") res = await api("/api/games/queue/skip", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    else if (kind === "clear") res = await api("/api/games/queue/clear", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    else if (kind === "copy-cancel") res = await api("/api/games/copy/cancel", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    if (res) {
      if (kind === "copy-cancel") gamesApplyCopy(res);
      toast(res.message || "Done.", "ok");
    }
    await loadGames();
  } catch (e) {
    toast(e.message, "err");
    if (btn) btn.disabled = false;
  }
}

async function copyGameDump(btn) {
  if (btn.disabled) return;
  const g = state.games;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>';
  // One click saves the whole title: the server gathers every finished folder (game + DLC) of the title ID.
  const titleId = btn.dataset.titleId || "";
  const payload = titleId
    ? { titleId, title: btn.dataset.title || "" }
    : {
      folders: [{
        mount: btn.dataset.mount, dir: btn.dataset.dir || "", folder: btn.dataset.folder,
        title: btn.dataset.title || "", bytes: Number(btn.dataset.bytes || 0),
      }],
    };
  try {
    const res = await api("/api/games/copy", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast(res.message, "ok");
    g.copyHidden = 0;
    if (g.data) g.data.copy = res.copy;
    startGamesPolling();
    renderGames();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function deletePcGroup(titleId) {
  const g = state.games;
  const items = ((g.data && g.data.pcDumps) || []).filter((x) => x.valid && x.titleId === titleId);
  if (!items.length) return;
  const total = items.reduce((n, x) => n + Number(x.bytes || 0), 0);
  const label = items.length === 1
    ? items[0].folder
    : items.length + " dump folders (" + items.slice(0, 2).map((x) => x.folder).join(", ") + (items.length > 2 ? ", ..." : "") + ")";
  if (!confirm("Remove " + label + " (" + fmtBytes(total) + ") from this PC? This deletes the files in data/dumps and cannot be undone.")) return;
  try {
    const res = await api("/api/games/pc/delete", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folders: items.map((x) => x.folder) }),
    });
    toast(res.message, "ok");
    if (g.data && Array.isArray(res.pcDumps)) g.data.pcDumps = res.pcDumps;
    if (g.restore && items.some((x) => x.folder === g.restore.folder)) g.restore = null;
    renderGames();
  } catch (e) {
    toast(e.message, "err");
  }
}

function restoreGroup(folder) {
  const g = state.games;
  const items = (g.data && g.data.pcDumps) || [];
  const item = items.find((x) => x.folder === folder);
  if (!item) return;
  const tid = item.titleId || "";
  const group = tid ? items.filter((x) => x.valid && x.titleId === tid) : [item];
  const game = group.find((x) => x.kind !== "dlc") || item;
  g.restore = {
    folder: item.folder, titleId: tid, title: game.infoTitle || game.folder,
    folders: group.map((x) => ({ folder: x.folder, kind: x.kind || "game" })),
    targets: [], source: "", loading: true, error: "", mount: "", overwrite: false, busy: false,
  };
  renderGames();
  loadRestoreTargets();
}

async function loadRestoreTargets() {
  const g = state.games;
  const r = g.restore;
  if (!r) return;
  try {
    const data = await api("/api/games/restore/targets");
    if (g.restore !== r) return;
    r.targets = data.targets || [];
    r.source = data.source || "";
    r.error = "";
    if (!r.targets.some((t) => t.mount === r.mount)) {
      const usb = r.targets.filter((t) => !t.internal).sort((a, b) => Number(b.freeBytes || 0) - Number(a.freeBytes || 0));
      r.mount = ((usb[0] || r.targets[0]) || {}).mount || "";
    }
  } catch (e) {
    if (g.restore !== r) return;
    r.targets = [];
    r.error = e.message;
  }
  r.loading = false;
  renderGames();
}

function closeRestore() {
  state.games.restore = null;
  renderGames();
}

async function startRestore() {
  const g = state.games;
  const r = g.restore;
  if (!r || !r.folder || r.busy) return;
  if (!r.mount) { toast("Pick a drive on the PS5 first.", "err"); return; }
  r.busy = true;
  r.error = "";
  renderGames();
  try {
    const send = (overwrite) => api("/api/games/restore", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder: r.folder, mount: r.mount, title: r.title, overwrite }),
    });
    let res;
    try {
      res = await send(!!r.overwrite);
    } catch (e) {
      if (e.data && e.data.exists) {
        const names = (e.data.existing || []).map((x) => x.remote || x.folder).join(", ");
        if (!confirm("This is already on the PS5: " + names + ". Replace it with the copy from this PC? The old folder on the PS5 is deleted first.")) {
          r.busy = false;
          renderGames();
          return;
        }
        res = await send(true);
      } else {
        throw e;
      }
    }
    toast(res.message, "ok");
    g.copyHidden = 0;
    if (g.data) g.data.copy = res.copy;
    r.busy = false;
    r.overwrite = false;
    startGamesPolling();
    renderGames();
  } catch (e) {
    toast(e.message, "err");
    r.busy = false;
    renderGames();
  }
}

async function deletePcDump(folder) {
  const g = state.games;
  const item = ((g.data && g.data.pcDumps) || []).find((x) => x.folder === folder);
  const size = item ? fmtBytes(item.bytes || 0) : "this folder";
  if (!confirm("Remove " + folder + " (" + size + ") from this PC? This deletes the files in data/dumps and cannot be undone.")) return;
  try {
    const res = await api("/api/games/pc/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ folder }) });
    toast(res.message, "ok");
    if (g.data && Array.isArray(res.pcDumps)) g.data.pcDumps = res.pcDumps;
    renderGames();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function openLocalFolder(folder) {
  try {
    await api("/api/games/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ folder: folder || "" }) });
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- routing and events ---------- */

function showPage(name) {
  state.page = name;
  $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + name));
  const meta = PAGE_META[name] || [name, ""];
  $("#page-title").textContent = meta[0];
  $("#page-sub").textContent = meta[1];
  if (name === "installer") startPkgPolling();
  else stopPkgPolling();
  if (name === "logs") startLogPolling();
  else stopLogPolling();
  if (name === "jailbreak") startJailPolling();
  else stopJailPolling();
  if (name === "games") startGamesPolling();
  else stopGamesPolling();
  loadPage(name);
}

async function loadPage(name) {
  try {
    if (name === "dashboard") await loadDashboard();
    else if (name === "jailbreak") await loadJailbreak();
    else if (name === "store") await loadStore();
    else if (name === "games") await loadGames();
    else if (name === "installer") { await refreshPkgStatus(); await loadHistory(); }
    else if (name === "payloads") await loadPayloads();
    else if (name === "processes") await loadProcesses();
    else if (name === "hen") await loadHen();
    else if (name === "logs") { renderLogsStatus(); await refreshLogs(); }
    else if (name === "files") await loadFiles(state.files.path || "/");
    else if (name === "guides") await loadGuides();
    else if (name === "settings") await loadSettings();
  } catch (e) {
    toast(e.message, "err");
  }
}

document.addEventListener("click", async (ev) => {
  const nav = ev.target.closest(".nav-item");
  if (nav) {
    showPage(nav.dataset.page);
    return;
  }

  const goto = ev.target.closest("[data-goto]");
  if (goto) {
    showPage(goto.dataset.goto);
    return;
  }

  const gotoStore = ev.target.closest("[data-goto-store]");
  if (gotoStore) {
    const item = (state.catalog || []).find((c) => c.id === gotoStore.dataset.gotoStore);
    state.storeFilter = { q: item ? item.name : "", cat: "All" };
    const input = $("#store-search");
    if (input) input.value = state.storeFilter.q;
    showPage("store");
    return;
  }

  const versBtn = ev.target.closest("[data-versions]");
  if (versBtn) {
    toggleVersions(versBtn);
    return;
  }

  if (ev.target.closest("#store-add")) {
    openStoreEditor(null);
    return;
  }

  const editCustom = ev.target.closest("[data-edit-custom]");
  if (editCustom) {
    const item = state.catalog.find((c) => c.id === editCustom.dataset.editCustom);
    if (item) openStoreEditor(item);
    return;
  }

  const delCustom = ev.target.closest("[data-delete-custom]");
  if (delCustom) {
    deleteCustomItem(delCustom.dataset.deleteCustom);
    return;
  }

  const probeAsset = ev.target.closest("[data-probe-asset]");
  if (probeAsset) {
    applyProbeAsset(probeAsset.dataset.probeAsset);
    return;
  }

  if (ev.target.closest("#store-item-close") || ev.target.closest("#si-cancel")) {
    closeStoreEditor();
    return;
  }

  if (ev.target.closest("#si-probe")) {
    probeStoreRepo();
    return;
  }

  if (ev.target.closest("#si-delete")) {
    const id = $("#si-edit-id").value;
    if (id) deleteCustomItem(id);
    return;
  }

  if (ev.target.id === "store-item-modal") {
    closeStoreEditor();
    return;
  }

  const gAction = ev.target.closest("[data-gj]");
  if (gAction) {
    gamesAction(gAction.dataset.gj, gAction);
    return;
  }

  const gDump = ev.target.closest("[data-game-dump]");
  if (gDump) {
    startDump([gDump.dataset.gameDump], gDump);
    return;
  }

  if (ev.target.closest("#games-queue-btn")) {
    const qBtn = ev.target.closest("#games-queue-btn");
    startDump(Array.from(state.games.selected), qBtn);
    return;
  }

  if (ev.target.closest("#games-queue-clear-sel")) {
    state.games.selected.clear();
    renderGames();
    return;
  }

  const gSave = ev.target.closest("[data-game-save]");
  if (gSave) {
    copyGameDump(gSave);
    return;
  }

  const gOpen = ev.target.closest("[data-game-open]");
  if (gOpen) {
    openLocalFolder(gOpen.dataset.gameOpen);
    return;
  }

  const gRestore = ev.target.closest("[data-game-restore]");
  if (gRestore) {
    restoreGroup(gRestore.dataset.gameRestore);
    return;
  }

  if (ev.target.closest("#games-restore-cancel")) {
    closeRestore();
    return;
  }

  if (ev.target.closest("#games-restore-go")) {
    startRestore();
    return;
  }

  const gDeleteGroup = ev.target.closest("[data-game-delete-group]");
  if (gDeleteGroup) {
    deletePcGroup(gDeleteGroup.dataset.gameDeleteGroup);
    return;
  }

  const gDelete = ev.target.closest("[data-game-delete]");
  if (gDelete) {
    deletePcDump(gDelete.dataset.gameDelete);
    return;
  }

  if (ev.target.closest("#games-open-pc")) {
    openLocalFolder("");
    return;
  }

  if (ev.target.closest("#games-rescan")) {
    loadGames(true);
    return;
  }

  if (ev.target.closest("#games-unlock-btn")) {
    unlockDumper(ev.target.closest("#games-unlock-btn"));
    return;
  }

  if (ev.target.closest("#games-show-code")) {
    showCodeOnTv(ev.target.closest("#games-show-code"));
    return;
  }

  if (ev.target.closest("#games-start-dumper")) {
    startDumper(ev.target.closest("#games-start-dumper"));
    return;
  }

  const guideCat = ev.target.closest("[data-guide-cat]");
  if (guideCat) {
    state.guides.cat = guideCat.dataset.guideCat;
    renderGuideCats();
    renderGuides();
    return;
  }

  const copyLink = ev.target.closest("[data-copy-link]");
  if (copyLink) {
    const value = copyLink.dataset.copyLink;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value).then(
        () => toast("Link copied.", "ok"),
        () => toast("Could not copy the link.", "err")
      );
    } else {
      toast("Copy is not available in this browser.", "err");
    }
    return;
  }

  const autoAddBtn = ev.target.closest("[data-auto-add]");
  if (autoAddBtn) {
    autoAdd(autoAddBtn.dataset.autoAdd);
    return;
  }

  const autoMove = ev.target.closest("[data-auto-move]");
  if (autoMove) {
    const idx = Number(autoMove.dataset.idx);
    const dir = Number(autoMove.dataset.autoMove);
    const entries = state.jail.entries || [];
    const target = idx + dir;
    if (target >= 0 && target < entries.length) {
      const tmp = entries[idx];
      entries[idx] = entries[target];
      entries[target] = tmp;
      renderAutoload();
    }
    return;
  }

  const autoRemove = ev.target.closest("[data-auto-remove]");
  if (autoRemove) {
    state.jail.entries.splice(Number(autoRemove.dataset.autoRemove), 1);
    renderAutoload();
    return;
  }

  const pkgTarget = ev.target.closest("[data-pkg-target]");
  if (pkgTarget) {
    $("#pkg-target").value = pkgTarget.dataset.pkgTarget;
    $("#pkg-pick-list").hidden = true;
    toast("Path filled in. Press Install target.", "ok");
    return;
  }

  const previewBtn = ev.target.closest("[data-preview]");
  if (previewBtn) {
    previewFile(previewBtn.dataset.preview);
    return;
  }

  if (ev.target.closest("#jail-retry")) {
    loadJailbreak();
    return;
  }

  if (ev.target.id === "preview-modal") {
    closePreview();
    return;
  }

  const cat = ev.target.closest("#store-cats .chip");
  if (cat) {
    state.storeFilter.cat = cat.dataset.cat;
    renderStoreCats();
    renderStore();
    return;
  }

  const copyHash = ev.target.closest("[data-copy-hash]");
  if (copyHash) {
    const value = copyHash.dataset.copyHash;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value).then(
        () => toast("SHA-256 copied.", "ok"),
        () => toast("Could not copy. Select the hash and copy it by hand.", "err")
      );
    } else {
      toast("Select the hash and copy it by hand.", "err");
    }
    return;
  }

  const install = ev.target.closest("[data-install]");
  if (install) {
    installItem(install);
    return;
  }

  const sendBtn = ev.target.closest("[data-send]");
  if (sendBtn) {
    sendPayload(sendBtn);
    return;
  }

  const delPayload = ev.target.closest("[data-del-payload]");
  if (delPayload) {
    const name = delPayload.dataset.delPayload;
    if (!confirm("Delete " + name + " from your payload library?")) return;
    try {
      await api("/api/payloads/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      toast("Payload deleted.", "ok");
      await loadPayloads();
      renderDashboardNumbers();
    } catch (e) {
      toast(e.message, "err");
    }
    return;
  }

  const quick = ev.target.closest("[data-quick]");
  if (quick) {
    loadFiles(quick.dataset.quick);
    return;
  }

  const renameBtn = ev.target.closest("[data-rename]");
  if (renameBtn) {
    renameEntry(renameBtn.dataset.rename, renameBtn.dataset.name);
    return;
  }

  const delBtn = ev.target.closest("[data-del-path]");
  if (delBtn) {
    deleteEntry(delBtn.dataset.delPath, delBtn.dataset.delDir === "1");
    return;
  }

  const pkgActBtn = ev.target.closest("[data-pkg-action]");
  if (pkgActBtn) {
    pkgAction(pkgActBtn.dataset.pkgAction, pkgActBtn.dataset.id);
    return;
  }

  const rmFile = ev.target.closest("[data-pkg-remove-file]");
  if (rmFile) {
    state.pkgFiles.splice(Number(rmFile.dataset.pkgRemoveFile), 1);
    renderPkg();
    return;
  }

  const findItem = ev.target.closest("[data-find-host]");
  if (findItem) {
    $("#set-host").value = findItem.dataset.findHost;
    toast("Address filled in. Press Save and test.", "ok");
    return;
  }

  const stopBtn = ev.target.closest("[data-stop-pid]");
  if (stopBtn) {
    stopProcess(stopBtn);
    return;
  }

  const plMove = ev.target.closest("[data-pl-move]");
  if (plMove) {
    const idx = Number(plMove.dataset.idx);
    const dir = Number(plMove.dataset.plMove);
    const entries = state.hen.entries;
    const target = idx + dir;
    if (target >= 0 && target < entries.length) {
      const tmp = entries[idx];
      entries[idx] = entries[target];
      entries[target] = tmp;
      renderHenPayloads();
    }
    return;
  }

  if (ev.target.closest("[data-hen-retry]")) {
    loadHen();
    return;
  }

  const retryBtn = ev.target.closest("[data-pkg-retry]");
  if (retryBtn) {
    retryBtn.disabled = true;
    await refreshStatus();
    await refreshPkgStatus();
    return;
  }

  const drop = ev.target.closest("#pkg-drop");
  if (drop) {
    if (ev.target.closest("button")) return;
    if (!state.pkgUploading) $("#pkg-input").click();
    return;
  }

  const pdrop = ev.target.closest("#payload-drop");
  if (pdrop) {
    $("#payload-upload").click();
    return;
  }

  const row = ev.target.closest("tr[data-dir]");
  if (row && !ev.target.closest("button, a")) {
    loadFiles(row.dataset.dir);
  }
});

document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") {
    const smodal = $("#store-item-modal");
    if (smodal && !smodal.hidden) { closeStoreEditor(); return; }
    const modal = $("#preview-modal");
    if (modal && !modal.hidden) closePreview();
    return;
  }
  if (ev.key !== "Enter" && ev.key !== " ") return;
  const target = ev.target;
  if (target && target.id === "pkg-drop") {
    ev.preventDefault();
    if (!state.pkgUploading) $("#pkg-input").click();
  } else if (target && target.id === "payload-drop") {
    ev.preventDefault();
    $("#payload-upload").click();
  } else if (target && target.id === "pkg-target" && ev.key === "Enter") {
    ev.preventDefault();
    addPkgTarget();
  } else if (target && target.id === "games-code" && ev.key === "Enter") {
    ev.preventDefault();
    unlockDumper($("#games-unlock-btn"));
  }
});

document.addEventListener("change", (ev) => {
  const gPick = ev.target.closest("[data-game-pick]");
  if (gPick) {
    if (gPick.checked) state.games.selected.add(gPick.dataset.gamePick);
    else state.games.selected.delete(gPick.dataset.gamePick);
    renderGames();
    return;
  }
  if (ev.target.id === "games-target") {
    state.games.target = ev.target.value;
    return;
  }
  if (ev.target.id === "games-replace") {
    state.games.replace = ev.target.checked;
    return;
  }
  if (ev.target.id === "games-restore-target" && state.games.restore) {
    state.games.restore.mount = ev.target.value;
    return;
  }
  if (ev.target.id === "games-restore-replace" && state.games.restore) {
    state.games.restore.overwrite = ev.target.checked;
    return;
  }
  const autoWait = ev.target.closest("[data-auto-wait]");
  if (autoWait) {
    const idx = Number(autoWait.dataset.autoWait);
    if (state.jail.entries[idx]) {
      state.jail.entries[idx].wait = Math.max(0, Math.min(600000, Number(autoWait.value) || 0));
    }
    return;
  }
  const auto = ev.target.closest("[data-pl-auto]");
  if (auto) {
    const idx = Number(auto.dataset.plAuto);
    if (state.hen.entries[idx]) state.hen.entries[idx].autoload = auto.checked;
    const row = auto.closest(".pl-row");
    if (row) row.classList.toggle("on", auto.checked);
    return;
  }
  const svc = ev.target.closest("[data-svc-key]");
  if (svc) {
    const card = svc.closest(".svc-toggle");
    if (card) card.classList.toggle("on", svc.checked);
  }
});

function bindDropzone(el, onFile) {
  ["dragenter", "dragover"].forEach((type) => {
    el.addEventListener(type, (ev) => {
      ev.preventDefault();
      el.classList.add("drag");
    });
  });
  el.addEventListener("dragleave", (ev) => {
    if (!el.contains(ev.relatedTarget)) el.classList.remove("drag");
  });
  el.addEventListener("drop", (ev) => {
    ev.preventDefault();
    el.classList.remove("drag");
    const files = Array.from((ev.dataTransfer && ev.dataTransfer.files) || []);
    if (files.length) onFile(files);
  });
}

function bindInputs() {
  $("#refresh-btn").addEventListener("click", async () => {
    await refreshStatus();
    await loadPage(state.page);
  });

  $("#store-search").addEventListener("input", (ev) => {
    state.storeFilter.q = ev.target.value.trim();
    renderStore();
  });

  $("#payload-upload").addEventListener("change", async (ev) => {
    const files = Array.from(ev.target.files || []);
    ev.target.value = "";
    if (files.length) await uploadPayloads(files);
  });

  bindDropzone($("#payload-drop"), (files) => uploadPayloads(files));

  $("#pkg-input").addEventListener("change", (ev) => {
    const files = Array.from(ev.target.files || []);
    ev.target.value = "";
    if (files.length) handlePkgFiles(files);
  });
  $("#pkg-change").addEventListener("click", (ev) => {
    ev.stopPropagation();
    $("#pkg-input").click();
  });
  $("#pkg-send").addEventListener("click", (ev) => {
    ev.stopPropagation();
    startPkgUpload();
  });
  $("#pkg-clear").addEventListener("click", clearPkg);
  $("#pkg-delafter").addEventListener("click", togglePkgDelete);
  $("#pkg-target-go").addEventListener("click", addPkgTarget);
  $("#store-check").addEventListener("click", checkInstalled);
  $("#store-latest").addEventListener("click", () => loadStoreLatest(true));
  $("#store-item-form").addEventListener("submit", saveStoreItem);
  $("#si-kind").addEventListener("change", () => syncStoreKind(true));
  $("#si-repo").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      probeStoreRepo();
    }
  });
  $("#find-ps5").addEventListener("click", findPs5);
  $("#proc-refresh").addEventListener("click", loadProcesses);
  $("#proc-search").addEventListener("input", () => { if (state.procs.loaded) renderProcesses(); });
  $("#proc-hide-system").addEventListener("change", () => { if (state.procs.loaded) renderProcesses(); });
  $("#shell-form").addEventListener("submit", runShell);
  $("#hen-save-services").addEventListener("click", saveHenServices);
  $("#hen-save-payloads").addEventListener("click", saveHenPayloads);
  $("#log-pause").addEventListener("click", toggleLogPause);
  $("#log-clear").addEventListener("click", clearLogs);
  $("#log-save").addEventListener("click", saveLogs);
  $("#log-filter").addEventListener("input", () => { if (state.logs.loaded) renderLogs(); });
  bindDropzone($("#pkg-drop"), (files) => handlePkgFiles(files));

  ["dragover", "drop"].forEach((type) => window.addEventListener(type, (ev) => ev.preventDefault()));

  $("#file-up").addEventListener("click", () => loadFiles(parentPath(state.files.path)));
  $("#file-go").addEventListener("click", () => loadFiles($("#file-path").value.trim() || "/"));
  $("#file-path").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      loadFiles(ev.target.value.trim() || "/");
    }
  });
  $("#file-upload").addEventListener("change", async (ev) => {
    const files = Array.from(ev.target.files || []);
    ev.target.value = "";
    if (files.length) await uploadToPs5(files);
  });
  $("#file-newfolder").addEventListener("click", makeFolder);
  $("#file-bookmark").addEventListener("click", toggleBookmark);
  $("#file-zip").addEventListener("click", downloadFolderZip);
  $("#preview-close").addEventListener("click", closePreview);
  $("#settings-form").addEventListener("submit", saveSettings);
  $("#reset-settings").addEventListener("click", resetSettings);
  $("#selftest-run").addEventListener("click", runSelfTest);
  $("#selftest-copy").addEventListener("click", copySelfTest);
  $("#jail-install").addEventListener("click", () => jailInstall("install"));
  $("#jail-library").addEventListener("click", () => jailInstall("library"));
  $("#jail-host-py").addEventListener("click", () => jailGetHost("py"));
  $("#jail-host-exe").addEventListener("click", () => jailGetHost("exe"));
  $("#jail-host-start").addEventListener("click", () => jailHostAction("start"));
  $("#jail-host-stop").addEventListener("click", () => jailHostAction("stop"));
  $("#auto-refresh").addEventListener("click", loadAutoload);
  $("#auto-save").addEventListener("click", saveAutoload);
  $("#auto-preset").addEventListener("click", applyBootPreset);
  $("#guides-search").addEventListener("input", (ev) => {
    state.guides.q = ev.target.value.trim();
    renderGuides();
  });
  $("#pkg-pick").addEventListener("click", pickPkg);
  $("#pkg-space-btn").addEventListener("click", checkSpace);
  $("#history-clear").addEventListener("click", clearHistory);
  $("#payload-search").addEventListener("input", (ev) => {
    state.payloadQuery = ev.target.value.trim();
    renderPayloads();
  });
  $("#proc-stop-all").addEventListener("click", stopAllPayloads);
}

async function init() {
  renderQuickLinks();
  loadBookmarks();
  renderBookmarks();
  bindInputs();
  try {
    state.config = await api("/api/config");
  } catch (e) {
    state.config = { host: "" };
  }
  renderSideConsole();
  await refreshStatus();
  showPage("dashboard");
  refreshPkgStatus();
  setInterval(() => {
    if (document.hidden) return;
    if (state.page === "dashboard" || state.page === "settings") refreshStatus();
  }, 15000);
}

init();
