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
  cheats: ["Cheats", "Find cheats for your games and send them to the PS5."],
  installer: ["PKG Installer", "Send a .pkg from this PC to nexHEN's package installer."],
  payloads: ["Payloads", "Your local ELF library. Send one to the ELF loader."],
  processes: ["Processes", "See what runs on your PS5 and stop payloads."],
  monitor: ["Monitor", "Temperatures, fan, CPU, memory and storage from ps5-exporter."],
  hen: ["HEN", "HEN detection, nexHEN services, startup payloads, options and plugins."],
  services: ["Services", "Companion payloads, ShadowMountPlus, nanoDNS and HEN plugins."],
  logs: ["Logs", "Live kernel log from your PS5."],
  files: ["Files", "Browse and move files on your PS5 over FTP."],
  media: ["Saves & Media", "Back up saves, and browse screenshots and video clips."],
  guides: ["Guides", "Homebrew, tools and how to get them."],
  help: ["Help", "Quick start, safety rules, page map and links."],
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
  appUpdate: null,
  catalog: [],
  lib: [],
  payloadQuery: "",
  selftest: { running: false, result: null, helloBusy: false },
  history: [],
  jail: { info: null, infoError: "", host: null, autoload: null, autoError: "", entries: [], loaded: false, timer: null, elnino: null, elninoHost: null, elninoError: "", fw: null, fwError: "", pkg: null, pkgError: "", pkgBusy: false, oneclick: null, oneclickError: "", oneclickBusy: false, oneclickTimer: null },
  guides: { items: [], loaded: false, error: "", q: "", cat: "All", pinned: false, check: { loading: false, results: {}, error: "" } },
  files: { path: "/", entries: [], bookmarks: [], selected: new Set(), sizes: {}, uploads: [] },
  monitor: { data: null, fan: null, timer: null, busy: false, time: 0 },
  telemetry: { data: null, hours: 6, busy: false, error: "" },
  playtime: { job: null, history: null, timer: null, busy: false, error: "", loaded: false },
  trophies: { scan: null, backups: [], error: "", note: "", busy: false, loaded: false },
  saves: { data: null, job: null, timer: null, loaded: false, error: "", busy: "", notified: 0, bulk: null, bulkNotified: 0, schedule: null, schedTimer: null, scheduleError: "", deleteNote: "", deleteBusy: "" },
  media: { items: [], total: 0, counts: {}, truncated: false, loaded: false, error: "", loading: false, backupJob: null, backupTimer: null, backupBusy: false },
  launch: { titles: [], loaded: false, error: "", sources: [] },
  updates: { items: [], loaded: false, loading: false, applying: false, error: "", time: 0, progress: null, progressTimer: null },
  repos: { items: [], loaded: false, open: null, releases: {}, busy: "" },
  dumpcheck: { timer: null, active: false, state: "idle", result: null },
  dumpcompare: { timer: null, active: false, state: "idle", result: null, folder: "" },
  forge: { data: null, timer: null, folder: "", format: "pkg" },
  page: "dashboard",
  storeFilter: { q: "", cat: "All" },
  storeLimit: 60,
  storeChecked: null,
  storeLast: {},
  storeLatest: { items: {}, time: 0, loaded: false, loading: false, error: "" },
  storeVersions: {},
  storeBusy: {},
  backups: { items: [], total: 0, path: "", error: "" },
  backupsBusy: null,
  autoUpdating: false,
  autoTried: {},
  games: {
    data: null, loaded: false, error: "", target: "", replace: false, selected: new Set(), busy: "",
    timer: null, tick: 0, lock: false, copyLock: false, copyHidden: 0, probeUntil: 0, rates: { job: null },
    restore: null,
  },
  pkg: { installer: false, items: [], error: "", deleteAfter: false, loaded: false },
  pkgPreflight: null,
  pkgSig: "",
  services: { data: null, nanodns: null, plugins: null, loaded: false, loading: false, error: "", ndLogOpen: false, smLogOpen: false },
  pkgFiles: [],
  pkgUploading: false,
  pkgUploadName: "",
  pkgUploadIndex: 0,
  pkgUploadTotal: 0,
  procs: { list: [], loaded: false, error: "" },
  shellWatch: { job: null, records: [], summary: null, timer: null, busy: false, file: "", error: "", restarting: false, restartNote: "" },
  ps5Payloads: { list: [], loaded: false, error: "" },
  appusb: { data: null, job: null, timer: null, busy: false, loading: false, error: "" },
  usbcopy: { job: null, timer: null, busy: false },
  backupAll: { job: null, timer: null, busy: false },
  backupCheck: { job: null, timer: null, busy: false, loaded: false, error: "", result: null },
  cleanup: { data: null, job: null, timer: null, selected: new Set(), busy: false, error: "", loading: false },
  storage: { data: null, error: "", loading: false, time: 0 },
  cheats: {
    index: [], sources: [], loaded: false, loadingIndex: false, indexError: "", time: 0, stale: false, errors: [],
    source: "all", q: "", limit: 40, pick: "",
    ctx: null, ctxLoaded: false, ctxError: "", game: "", force: false, busy: false, sent: null,
    ps5: null, ps5Loading: false, ps5Error: "", ps5q: "",
  },
  patches: {
    index: [], sources: [], loaded: false, loadingIndex: false, indexError: "", time: 0, stale: false, errors: [],
    ctx: null, ctxLoaded: false, ctxError: "", game: "", target: "auto", busy: false, sent: null,
    ps5: null, ps5Loading: false, ps5Error: "",
  },
  hen: {
    loaded: false, error: "", services: [], entries: [], options: null, optionsError: "",
    plugins: null, pluginsError: "", detected: null, detectError: "",
    snapshots: [], snapshotsError: "",
    tab: "nexhen",
    other: { id: "", loading: false, data: null, error: "", plugins: null, pluginsError: "", busy: false },
    otherSnaps: [], otherSnapsError: "",
  },
  dlc: { data: null, error: "", game: "", remote: "", job: null, busy: false, result: "" },
  live: { status: null, error: "", busy: false, file: "", mods: [], result: "" },
  logs: { lines: [], last: 0, connected: false, error: "", host: "", port: 3232, paused: false, loaded: false, timer: null, debug: false },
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

async function postJSON(url, body) {
  return api(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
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
      <span class="svc-state">${s.up ? "On" : (s.checked === false ? "Not checked" : "Off")}</span>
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
    { done: up("sh"), title: "Shell server is on", text: "Needed to list and stop payloads on the Processes page (port " + port("sh_port", 2323) + "). Open Processes or press Run full test to check it." },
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
  const hello = $("#setup-hello");
  if (hello) {
    hello.disabled = !(host && up("elf") && !state.selftest.helloBusy);
    hello.title = !host
      ? "Set the PS5 address first."
      : (!up("elf") ? "Turn the ELF loader on (port 9021) first." : "Sends hello_world.elf from the PS5 Payload SDK to the ELF loader (port 9021). The sample prints one line and exits by itself.");
  }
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
  renderUpdates();
  await refreshStatus();
  refreshPkgStatus();
  if (state.config && state.config.host && state.config.check_updates_startup !== false
      && !state.updates.loaded && !state.updates.loading) {
    checkUpdates(null, true);
  }
}

/* ---------- store ---------- */

function catClass(cat) {
  const key = String(cat || "").toLowerCase();
  if (key === "hen" || key === "emulator") return "b-violet";
  if (key === "jailbreak" || key === "game port") return "b-amber";
  if (key === "manager" || key === "ai") return "b-blue";
  if (key === "tool" || key === "media") return "b-cyan";
  if (key === "server") return "b-green";
  if (key === "store" || key === "game") return "b-pink";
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
  if (key === "emulator") return "play";
  if (key === "game") return "sparkles";
  if (key === "game port") return "disc";
  if (key === "media") return "pulse";
  if (key === "ai") return "cpu";
  return "pkg";
}

async function loadStore() {
  const betaBox = $("#store-betas");
  if (betaBox) betaBox.checked = !!(state.config && state.config.store_betas);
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
  if (state.config && state.config.host && state.storeChecked === null) checkInstalled(true);
}

function renderStoreCats() {
  const order = ["Store", "Jailbreak", "HEN", "Manager", "Server", "Tool", "Emulator", "Game", "Game port", "Media", "AI"];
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

async function refreshRemoteCatalog(kind, btn) {
  if (btn && btn.disabled) return;
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  try {
    const res = await api("/api/catalog/remote?kind=" + encodeURIComponent(kind) + "&refresh=1");
    if (kind === "store") {
      const data = await api("/api/store");
      state.catalog = data.items || [];
      renderStoreCats();
      renderStore();
    } else {
      const data = await api("/api/resources");
      state.guides.items = data.items || [];
      state.guides.loaded = true;
      renderGuideCats();
      renderGuides();
    }
    toast(res.message || "Online catalog checked.", "ok");
  } catch (e) {
    toast(e.message, "err");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = old;
    }
  }
}

async function toggleVersions(btn) {
  const id = btn.dataset.versions;
  const vp = state.storeVersions[id] || (state.storeVersions[id] = { open: false, loading: false, error: "", releases: [], latest: "", installs: [], installsLoaded: false });
  vp.open = !vp.open;
  renderStore();
  if (!vp.open || vp.loading) return;
  if (vp.releases.length && vp.installsLoaded) return;
  vp.loading = true;
  vp.error = "";
  renderStore();
  try {
    const [data, hist] = await Promise.all([
      api("/api/store/releases?id=" + encodeURIComponent(id)),
      api("/api/store/installs?id=" + encodeURIComponent(id)).catch(() => ({ items: [] })),
    ]);
    vp.releases = data.releases || [];
    vp.latest = data.latest || "";
    vp.installs = hist.items || [];
    vp.installsLoaded = true;
  } catch (e) {
    vp.error = e.message;
  }
  vp.loading = false;
  renderStore();
}

function versionButtons(i, rel, isApp, hasHost, noHostTip, busy) {
  const id = esc(i.id);
  const tag = esc(rel.tag);
  const busyLock = busy ? ' title="An install is already running for this item." disabled' : "";
  const lock = busy ? busyLock : (hasHost ? ` title="Install ${esc(rel.tag)} from GitHub."` : noHostTip);
  if (isApp) {
    return `<button class="btn btn-soft btn-sm" type="button" data-install="${id}" data-mode="ps5" data-tag="${tag}"${lock}>${icon("download")}<span>Install app</span></button>
      <button class="btn btn-ghost btn-sm" type="button" data-install="${id}" data-mode="library" data-tag="${tag}" title="Download the .zip of this version only."${busy ? " disabled" : ""}>${icon("download")}<span>Zip</span></button>`;
  }
  return `<button class="btn btn-soft btn-sm" type="button" data-install="${id}" data-mode="run" data-tag="${tag}"${lock}>${icon("play")}<span>Install + Run</span></button>
    <button class="btn btn-ghost btn-sm" type="button" data-install="${id}" data-mode="ps5" data-tag="${tag}"${lock}>${icon("download")}<span>Install</span></button>
    <button class="btn btn-ghost btn-sm" type="button" data-install="${id}" data-mode="library" data-tag="${tag}" title="Download this version to the payload library on this PC."${busy ? " disabled" : ""}>${icon("download")}<span>Library</span></button>`;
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
  const limit = state.storeLimit || 60;
  const shown = items.slice(0, limit);
  const moreBtn = items.length > shown.length
    ? `<div class="store-more-wrap"><button id="store-more" class="btn btn-soft" type="button">Show more apps (${items.length - shown.length} left)</button></div>`
    : "";
  grid.innerHTML = shown.map((i, idx) => {
    const busy = state.storeBusy[i.id];
    const busyOnly = busy ? " disabled" : "";
    const busyLock = busy ? ' title="An install is already running for this item." disabled' : "";
    const hostLock = busy ? busyLock : (hasHost ? "" : noHostTip);
    const chk = state.storeChecked && state.storeChecked[i.id];
    let stateBadge = "";
    if (chk && !chk.error && chk.installed) {
      if (String(chk.kind || i.kind || "").toLowerCase() === "app") {
        if (chk.update === true) {
          stateBadge = '<span class="badge b-amber" title="Installed ' + esc(chk.installed_version || "") + ", latest is " + esc(chk.latest_version || chk.tag) + '. Press Update app.">Update available</span>';
        } else if (chk.installed_version) {
          stateBadge = '<span class="badge b-green" title="Version ' + esc(chk.installed_version) + ' is the latest release on GitHub.">Up to date ' + esc(chk.installed_version) + '</span>';
        } else {
          stateBadge = '<span class="badge b-green" title="eboot.bin is on the PS5. Press Install app to update it to the latest release.">Installed</span>';
        }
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
      ? `<div class="store-hash"><span class="badge b-green" title="SHA-256 of the file from the last download in this session.">SHA-256</span><code>${esc(last.sha256)}</code><button class="btn btn-soft btn-sm" type="button" data-copy-hash="${esc(last.sha256)}"${busyOnly}>Copy</button></div>`
      : "";
    const isApp = String(i.kind || "").toLowerCase() === "app";
    const updateReady = isApp && chk && !chk.error && chk.update === true;
    let installedLine = "";
    if (isApp && chk && !chk.error && chk.installed) {
      if (chk.installed_version) {
        installedLine = `<div class="store-latest"><span class="muted small">On your PS5: <b>${esc(chk.installed_version)}</b>${chk.latest_version ? " &middot; Latest on GitHub: <b>" + esc(chk.latest_version) + "</b>" : ""}${chk.update === true ? ' &middot; <span class="badge b-amber">Update needed</span>' : (chk.update === false ? ' &middot; <span class="badge b-green">Up to date</span>' : "")}</span></div>`;
      } else if (chk.install_type === "image") {
        installedLine = `<div class="store-latest"><span class="muted small">${esc(chk.note || "Installed from an image file.")}</span></div>`;
      }
    }
    const actions = isApp
      ? `<button class="btn btn-primary btn-grow" type="button" data-install="${esc(i.id)}" data-mode="ps5"${hostLock}${!busy && updateReady ? ' title="Download the latest release, back up the old version on the PS5, then swap the new one in."' : ""}>${icon("download")}<span>${updateReady ? "Update app" : "Install app"}</span></button>
        <button class="btn btn-soft" type="button" data-install="${esc(i.id)}" data-mode="library" title="Download the .zip only. It is saved in data/apps on this PC."${busyOnly}>${icon("download")}<span>Zip only</span></button>`
      : `<button class="btn btn-primary btn-grow" type="button" data-install="${esc(i.id)}" data-mode="run"${hostLock}>${icon("play")}<span>Install + Run</span></button>
        <button class="btn btn-soft" type="button" data-install="${esc(i.id)}" data-mode="ps5"${hostLock}>${icon("download")}<span>Install</span></button>
        <button class="btn btn-ghost btn-icon" type="button" data-install="${esc(i.id)}" data-mode="library" title="Download to payload library"${busyOnly}>${icon("download")}</button>`;
    const versionsBtn = `<button class="btn btn-ghost btn-sm" type="button" data-versions="${esc(i.id)}" aria-expanded="${state.storeVersions[i.id] && state.storeVersions[i.id].open ? "true" : "false"}"${busyOnly}>${icon("archive")}<span>${state.storeVersions[i.id] && state.storeVersions[i.id].open ? "Hide versions" : "Versions"}</span></button>`;
    const customBtns = i.custom
      ? `<button class="btn btn-ghost btn-sm" type="button" data-edit-custom="${esc(i.id)}" title="Edit this custom item"${busyOnly}>${icon("edit")}<span>Edit</span></button>
        <button class="btn btn-ghost btn-sm" type="button" data-share-custom="${esc(i.id)}" title="Copy this item as JSON to share"${busyOnly}>${icon("link")}<span>Share</span></button>
        <button class="btn btn-ghost btn-sm" type="button" data-delete-custom="${esc(i.id)}" title="Remove this custom item"${busyOnly}>${icon("trash")}<span>Remove</span></button>`
      : "";
    const customBadge = i.custom
      ? '<span class="badge b-cyan" title="Added on this PC in data/custom_catalog.json.">Custom</span>'
      : "";
    const remoteBadge = i.remote
      ? `<span class="badge b-cyan" title="${i.direct && i.direct.sha256 ? "From the PS5 Homebrew Catalog (prosperostore.net). Installs the release file listed there with its pinned SHA-256." : "From the PS5 Homebrew Catalog (prosperostore.net). Installs the release file listed there. No SHA-256 is listed, so the download is not hash-checked."}">Catalog</span>`
      : "";
    const latestBadge = latestOk
      ? `<span class="badge b-blue" title="${latest.name ? "Newest release file on GitHub: " + esc(latest.name) : "Newest release from the GitHub release feed."}">Latest ${esc(latest.tag)}</span>`
      : "";
    const latestSource = latestOk
      ? (latest.feed ? " from the release feed" : ((latest.stale || latest.saved) ? " from a saved result" : ""))
      : "";
    const latestPin = latestOk && i.direct
      ? (latest.sha256
        ? " &middot; SHA-256 pinned <code>" + esc(String(latest.sha256).slice(0, 16)) + "...</code>"
        : " &middot; no SHA-256 listed")
      : "";
    const latestHtml = latestOk
      ? `<div class="store-latest"><span class="muted small">${latest.name ? "Newest file: <b>" + esc(latest.name) + "</b>" + (latest.size ? " &middot; " + fmtBytes(latest.size) : "") : "Newest release: <b>" + esc(latest.tag) + "</b>"}${latest.published ? " &middot; " + esc(String(latest.published).slice(0, 10)) : ""}${latestSource}${latestPin}</span>${latest.prerelease ? '<span class="badge b-amber" title="The project has no stable release with a file yet.">Pre-release</span>' : ""}</div>`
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
            <div class="store-ver-text"><b>${esc(r.tag)}</b>${r.latest ? ' <span class="badge b-green" title="The newest release the Store picks now.">Latest</span>' : ""}${r.prerelease ? ' <span class="badge b-amber">Pre-release</span>' : ""}<span class="muted small">${esc(r.name)}${r.size ? " &middot; " + fmtBytes(r.size) : ""}${r.published ? " &middot; " + esc(String(r.published).slice(0, 10)) : ""}</span>${r.sha256 ? `<span class="muted small">SHA-256 <code>${esc(r.sha256.slice(0, 16))}...</code> <button class="btn btn-ghost btn-sm" type="button" data-copy-hash="${esc(r.sha256)}"${busyOnly}>Copy</button></span>` : ""}</div>
            ${r.notes ? `<details class="store-notes"><summary>Release notes</summary><div class="store-notes-body">${esc(r.notes)}</div></details>` : ""}
            <div class="store-ver-actions">${versionButtons(i, r, isApp, hasHost, noHostTip, busy)}</div>
          </div>`).join("");
        let historyHtml = "";
        if (!isApp) {
          const old = (vp.installs || []).filter((x) => x && x.backup);
          const pastRows = old.map((x) => `
            <div class="store-ver-row">
              <div class="store-ver-text"><b>${esc(x.backup_tag || "Old copy")}</b><span class="muted small">${esc(x.backup_asset || x.asset || "")}${x.size ? " &middot; " + fmtBytes(x.size) : ""}${x.time ? " &middot; " + esc(x.time) : ""}</span></div>
              <div class="store-ver-actions"><button class="btn btn-soft btn-sm" type="button" data-rollback="${esc(x.backup)}" data-rollback-id="${esc(i.id)}" data-rollback-asset="${esc(x.backup_asset || x.asset || "")}"${busyOnly}>${icon("refresh")}<span>Put this copy back</span></button></div>
            </div>`).join("");
          historyHtml = `<div class="store-versions-head"><b>Old copies kept on this PC (data/backups)</b><span class="muted small">Put back sends the old file to the PS5 and keeps the current one first. ELF payloads only.</span></div>` +
            (pastRows || '<span class="muted small">No old file is kept for this item yet. Install a newer version on the PS5 once; the replaced file is then kept in data/backups for rollback.</span>');
        }
        versionsHtml = `<div class="store-versions">
          <div class="store-versions-head"><b>Versions of ${esc(i.name)}</b><span class="muted small">Newest first. Press a button to install that version on this PC or on the PS5.</span></div>
          ${rows || '<span class="muted small">No release with a matching file was found.</span>'}
          ${historyHtml}
        </div>`;
      }
    }
    const busyHtml = busy
      ? `<div class="store-progress" role="progressbar" aria-label="Store install in progress"><div class="progress-line"><span>${busy.mode === "library" ? "Downloading" : "Downloading and installing"}${busy.tag ? " " + esc(busy.tag) : " latest"}...</span></div><div class="bar"><div class="bar-fill indeterminate"></div></div></div>`
      : "";
    return `
    <article class="card store-card pop" data-store-id="${esc(i.id)}" style="--d:${Math.min(idx, 10) * 55}ms">
      <div class="store-top">
        <div class="store-icon ${catClass(i.category)}">${icon(catIcon(i.category))}</div>
        <div class="store-title">
          <h3>${esc(i.name)}</h3>
          <div class="muted small">by ${esc(i.author)}</div>
        </div>
        <div class="store-badges">
          ${customBadge}
          ${remoteBadge}
          <span class="badge ${catClass(i.category)}">${esc(i.category || "Other")}</span>
          ${latestBadge}
          ${stateBadge}
        </div>
      </div>
      <p class="store-desc">${esc(i.description)}</p>
      <a class="store-repo" href="https://github.com/${esc(i.repo)}" target="_blank" rel="noopener">${icon("link")}<span>${esc(i.repo)}</span></a>
      ${latestHtml}
      ${installedLine}
      ${chk && !chk.error && chk.warning ? `<div class="store-warning"><span class="badge b-red">Two copies</span><span>${esc(chk.warning)}</span></div>` : ""}
      <div class="store-actions">${actions}</div>
      ${busyHtml}
      <div class="store-more">${customBtns}${versionsBtn}</div>
      ${versionsHtml}
      ${hashHtml}
    </article>`;
  }).join("") + moreBtn;
}

async function installItem(btn) {
  const id = btn.dataset.install;
  if (btn.disabled || state.storeBusy[id]) return;
  const mode = btn.dataset.mode;
  const tag = btn.dataset.tag || "";
  const card = btn.closest(".store-card");
  $$("button", card).forEach((b) => { b.disabled = true; });
  btn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
  state.storeBusy[id] = { mode, tag };
  if (card) {
    const prog = document.createElement("div");
    prog.className = "store-progress";
    prog.setAttribute("role", "progressbar");
    prog.setAttribute("aria-label", "Store install in progress");
    const line = document.createElement("div");
    line.className = "progress-line";
    const label = document.createElement("span");
    label.textContent = (mode === "library" ? "Downloading" : "Downloading and installing") + (tag ? " " + tag : " latest") + "...";
    line.appendChild(label);
    const bar = document.createElement("div");
    bar.className = "bar";
    const fill = document.createElement("div");
    fill.className = "bar-fill indeterminate";
    bar.appendChild(fill);
    prog.appendChild(line);
    prog.appendChild(bar);
    card.appendChild(prog);
  }
  let refreshAppCheck = false;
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
      const item = (state.catalog || []).find((c) => c.id === id);
      const isApp = item && String(item.kind || "").toLowerCase() === "app";
      if (isApp) {
        refreshAppCheck = true;
        state.storeChecked[id] = {
          kind: "app", tag: res.tag, name: res.asset, size: res.size, installed: true,
          update: !!res.update_available, size_on_ps5: res.size,
          installed_version: res.installed_version || "", latest_version: res.tag || "",
        };
      } else {
        state.storeChecked[id] = {
          tag: res.tag, name: res.asset, size: res.size, installed: true, update: false, size_on_ps5: res.size,
        };
      }
    }
  } catch (e) {
    toast(e.message, "err");
  }
  delete state.storeBusy[id];
  renderStore();
  if (refreshAppCheck) checkInstalled(true);
  try {
    await loadPayloadsData();
    renderDashboardNumbers();
  } catch (e) {
    /* the store result is already shown; ignore a library refresh error */
  }
}

async function checkInstalled(silent) {
  const btn = $("#store-check");
  const info = $("#store-check-info");
  if (!btn || btn.disabled) return;
  const quiet = silent === true;
  const old = btn.innerHTML;
  if (!quiet) {
    state.autoTried = {};
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  try {
    const data = await api("/api/store/installed");
    state.storeChecked = data.items || {};
    renderStore();
    const vals = Object.values(state.storeChecked).filter((v) => v && !v.error);
    const n = vals.filter((v) => v.installed).length;
    const u = vals.filter((v) => v.update === true).length;
    if (info) info.textContent = n
      ? n + " installed" + (u ? ", " + u + " update" + (u === 1 ? "" : "s") + " available" : "")
      : "No store items found on the PS5 yet.";
    if (!quiet) toast(n
      ? "Checked the PS5. " + n + " store item" + (n === 1 ? " is" : "s are") + " installed."
      : "Checked the PS5. No store items are installed yet.", "ok");
    autoUpdateApps();
  } catch (e) {
    if (!quiet) {
      state.storeChecked = null;
      if (info) info.textContent = "";
      toast(e.message, "err");
    }
  }
  if (!quiet) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

/* ---------- opt-in automatic app updates ---------- */

async function autoUpdateApps() {
  if (!state.config || !state.config.auto_update_apps) return;
  if (state.autoUpdating || !state.storeChecked) return;
  const pending = (state.catalog || []).filter((item) => {
    const chk = state.storeChecked[item.id];
    return String(item.kind || "").toLowerCase() === "app"
      && chk && !chk.error && chk.installed && chk.update === true && !state.autoTried[item.id];
  });
  if (!pending.length) return;
  state.autoUpdating = true;
  const info = $("#store-check-info");
  try {
    for (let idx = 0; idx < pending.length; idx++) {
      const item = pending[idx];
      const chk = state.storeChecked[item.id] || {};
      state.autoTried[item.id] = true;
      if (info) {
        info.textContent = "Auto-update " + (idx + 1) + " of " + pending.length + ": " + item.name
          + " " + (chk.installed_version || "") + " to " + (chk.latest_version || "latest") + "...";
      }
      toast("Auto-update started for " + item.name + ". Keep the PS5 on until it finishes.", "ok");
      try {
        const res = await api("/api/store/install", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: item.id, mode: "ps5" }),
        });
        toast(res.message, "ok");
      } catch (e) {
        toast("Auto-update of " + item.name + " failed: " + e.message, "err");
      }
    }
  } finally {
    state.autoUpdating = false;
  }
  await checkInstalled(true);
}

/* ---------- PS5 app backups ---------- */

function renderBackups() {
  const list = $("#backups-list");
  const total = $("#backups-total");
  const delAll = $("#backups-delete-all");
  if (!list) return;
  const b = state.backups;
  const busy = state.backupsBusy;
  const setDelAll = (enabled, label) => {
    if (!delAll) return;
    delAll.disabled = !enabled || !!busy;
    delAll.innerHTML = busy && busy.all
      ? '<span class="spinner"></span><span>Deleting...</span>'
      : icon("trash") + "<span>" + label + "</span>";
  };
  if (b.error) {
    list.innerHTML = '<div class="muted small">Cannot read backups: ' + esc(b.error) + "</div>";
    if (total) total.textContent = "?";
    setDelAll(false, "Delete all backups");
    return;
  }
  const n = b.items.length;
  if (total) total.textContent = n ? fmtBytes(b.total) + " in " + n + " backup" + (n === 1 ? "" : "s") : "No backups";
  setDelAll(n > 0, "Delete all backups");
  if (!n) {
    list.innerHTML = '<div class="empty-state small-empty">' + icon("check")
      + "<b>No app backups on the PS5</b><span>The backup folder is empty or does not exist yet.</span></div>";
    return;
  }
  list.innerHTML = b.items.map((item) => {
    const mine = busy && !busy.all && busy.name === item.name;
    return `
    <div class="backup-row">
      <div class="backup-text">
        <b>${esc(item.title || item.name)}${item.version ? ' <span class="badge b-gray">' + esc(item.version) + "</span>" : ""}</b>
        <span class="muted small">${esc(item.path)} &middot; ${fmtBytes(item.size)} &middot; ${item.files} files</span>
      </div>
      <button class="btn btn-ghost btn-sm danger" type="button" data-delete-backup="${esc(item.name)}"${busy ? " disabled" : ""}>${mine ? '<span class="spinner"></span><span>Deleting...</span>' : icon("trash") + "<span>Delete</span>"}</button>
    </div>`;
  }).join("");
}

async function loadBackups() {
  const list = $("#backups-list");
  const total = $("#backups-total");
  const delAll = $("#backups-delete-all");
  if (!list) return;
  if (!state.config || !state.config.host) {
    state.backups = { items: [], total: 0, path: "", error: "" };
    list.innerHTML = '<div class="muted small">Set the PS5 address first.</div>';
    if (total) total.textContent = "-";
    if (delAll) delAll.disabled = true;
    return;
  }
  list.innerHTML = '<div class="skeleton skeleton-row"></div><div class="skeleton skeleton-row"></div>';
  if (delAll) delAll.disabled = true;
  try {
    const data = await api("/api/store/backups");
    state.backups = { items: data.backups || [], total: data.total_size || 0, path: data.root || "", error: "" };
  } catch (e) {
    state.backups = { items: [], total: 0, path: "", error: e.message };
  }
  renderBackups();
}

async function deleteBackup(name, all) {
  if (state.backupsBusy) return;
  const msg = all
    ? "Delete all app backups on the PS5? Installed apps stay as they are."
    : "Delete the backup " + name + " from the PS5? The installed app stays as it is.";
  if (!confirm(msg)) return;
  state.backupsBusy = all ? { all: true, name: "" } : { all: false, name };
  renderBackups();
  try {
    const res = await api("/api/store/backups/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(all ? { all: true } : { name }),
    });
    toast("Deleted " + res.deleted + " backup" + (res.deleted === 1 ? "" : "s") + " (" + fmtBytes(res.freed) + " freed).", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  state.backupsBusy = null;
  await loadBackups();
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

async function exportCustomItems() {
  try {
    const data = await api("/api/store/custom/export");
    const items = data.items || [];
    if (!items.length) {
      toast("No custom items to export yet.", "err");
      return;
    }
    const blob = new Blob([JSON.stringify({ version: 1, items }, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "ps5-aio-studio-custom-items.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("Exported " + items.length + " custom item" + (items.length === 1 ? "" : "s") + ".", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
}

function triggerStoreImport() {
  const input = $("#store-import-file");
  if (!input) return;
  input.value = "";
  input.click();
}

async function importStoreItems(file) {
  if (!file) return;
  if (file.size > 1024 * 1024) {
    toast("The import file is too large (1 MB at most).", "err");
    return;
  }
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch (e) {
    toast("That file is not valid JSON.", "err");
    return;
  }
  const items = data && Array.isArray(data.items) ? data.items : (data && data.repo ? [data] : []);
  if (!items.length) {
    toast("The file has no custom Store items.", "err");
    return;
  }
  const replace = confirm(
    "Import " + items.length + " custom item" + (items.length === 1 ? "" : "s") + "?\n\n"
    + "Press OK to replace custom items with the same id.\nPress Cancel to keep them and skip duplicates."
  );
  try {
    const res = await api("/api/store/custom/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version: 1, items, replace }),
    });
    const summary = "Imported " + res.imported + ", updated " + res.updated + ", skipped " + res.skipped + ".";
    state.storeLatest = { items: {}, time: 0, loaded: false, loading: false, error: "" };
    await loadStore();
    renderDashboardNumbers();
    if (res.errors && res.errors.length) {
      toast(summary + " " + res.errors.length + " problem" + (res.errors.length === 1 ? "" : "s") + ": " + res.errors[0], "err");
    } else {
      toast(summary, "ok");
    }
  } catch (e) {
    toast(e.message, "err");
  }
}

function shareCustomItem(id) {
  const item = state.catalog.find((c) => c.id === id && c.custom);
  if (!item) return;
  const clean = {
    id: item.id, name: item.name, author: item.author || "", category: item.category || "Tool",
    kind: String(item.kind || "").toLowerCase() === "app" ? "app" : "elf",
    repo: item.repo, asset: item.asset || "", install_dir: item.install_dir || "",
    app_id: item.app_id || "", description: item.description || "",
  };
  const text = JSON.stringify({ version: 1, items: [clean] }, null, 2);
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(
      () => toast("Share JSON for " + item.name + " copied. Paste it in a message or save it as a .json file.", "ok"),
      () => toast("Could not copy. Use Export custom to get a JSON file.", "err")
    );
  } else {
    toast("Copy is not available in this browser. Use Export custom instead.", "err");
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
  const files = q
    ? all.filter((f) => (f.name + " " + (f.tags || []).join(" ")).toLowerCase().includes(q))
    : all;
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
  body.innerHTML = files.map((f, idx) => {
    const tags = f.tags || [];
    const tagHtml = tags.length
      ? '<div class="payload-tags">' + tags.map((t) => '<span class="badge b-gray">' + esc(t) + "</span>").join("") + "</div>"
      : "";
    const sentHtml = f.last_sent ? '<small class="muted payload-sent">Last sent ' + esc(f.last_sent) + "</small>" : "";
    return `
    <tr style="--d:${Math.min(idx, 20) * 35}ms">
      <td><span class="fname">${icon("bolt")}<span class="fname-text">${esc(f.name)}</span></span>${tagHtml}${sentHtml}</td>
      <td><span class="pill">${fmtBytes(f.size)}</span></td>
      <td class="muted">${esc(f.modified || "")}</td>
      <td><div class="row-actions">
        <button class="btn btn-primary btn-sm" data-send="${esc(f.name)}">${icon("play")}<span>Send to PS5</span></button>
        <button class="btn btn-ghost btn-icon btn-sm ${f.favorite ? "toggle-on" : ""}" type="button" data-fav-payload="${esc(f.name)}" data-fav="${f.favorite ? "1" : "0"}" title="${f.favorite ? "Remove favorite" : "Favorite"}">${icon("star")}</button>
        <button class="btn btn-ghost btn-icon btn-sm" type="button" data-tag-payload="${esc(f.name)}" title="Edit tags">${icon("tag")}</button>
        <a class="btn btn-ghost btn-icon btn-sm" href="/api/payloads/download?name=${encodeURIComponent(f.name)}" title="Download">${icon("download")}</a>
        <button class="btn btn-ghost btn-icon btn-sm danger" data-del-payload="${esc(f.name)}" title="Delete">${icon("trash")}</button>
      </div></td>
    </tr>`;
  }).join("");
}

function showSendLog(message, lines) {
  const box = $("#send-log");
  const body = $("#send-log-body");
  if (!box || !body) return;
  const rows = (lines || []).filter((line) => String(line || "").trim());
  body.innerHTML =
    (message ? '<div class="send-log-msg">' + esc(message) + "</div>" : "") +
    (rows.length
      ? '<pre class="send-log-lines">' + esc(rows.join("\n")) + "</pre>"
      : '<div class="muted small">No kernel log lines arrived. Turn on the kernel log (klogsrv, port 3232) on the PS5, or check the Logs page, to see what the console said.</div>');
  box.hidden = false;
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
    showSendLog(res.message, res.log);
    await loadPayloadsData();
    renderPayloads();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function togglePayloadFavorite(btn) {
  if (btn.disabled) return;
  const name = btn.dataset.favPayload;
  const next = btn.dataset.fav !== "1";
  btn.disabled = true;
  try {
    const res = await postJSON("/api/payloads/meta", { name, favorite: next });
    const item = state.lib.find((f) => f.name === name);
    if (item) item.favorite = !!res.favorite;
    renderPayloads();
    toast(res.favorite ? name + " is a favorite." : name + " is no longer a favorite.", "ok");
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

async function editPayloadTags(name) {
  const item = state.lib.find((f) => f.name === name);
  if (!item) return;
  const raw = prompt("Tags for " + name + " (comma separated, up to 8):", (item.tags || []).join(", "));
  if (raw === null) return;
  try {
    const res = await postJSON("/api/payloads/meta", { name, tags: raw });
    item.tags = res.tags || [];
    renderPayloads();
    toast(item.tags.length ? "Tags saved." : "Tags cleared.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
}

async function uploadPayloads(files) {
  let added = 0;
  let sent = 0;
  const sendErrors = [];
  const autoSend = !!($("#payload-autosend") && $("#payload-autosend").checked);
  for (const file of files) {
    if (!/\.(elf|bin)$/i.test(file.name)) {
      toast(file.name + ": pick an .elf or .bin file.", "err");
      continue;
    }
    try {
      const res = await api(
        "/api/payloads/upload?name=" + encodeURIComponent(file.name) + (autoSend ? "&send=1" : ""),
        { method: "POST", body: file }
      );
      added++;
      if (autoSend) {
        if (res.sent) { sent++; showSendLog(res.message, res.log); }
        else if (res.send_error) sendErrors.push(file.name + ": " + res.send_error);
      }
    } catch (e) {
      toast(file.name + ": " + e.message, "err");
    }
  }
  if (sendErrors.length) {
    toast(added + " payload(s) saved to the library. Not sent: " + sendErrors[0], "err");
  } else if (added) {
    const verb = added === 1 ? "Payload" : added + " payloads";
    toast(autoSend ? verb + " added and sent to the PS5." : verb + " added to your library.", "ok");
  }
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
  const sig = items.map((i) => i.id + "|" + i.state).join(",");
  if (sig !== state.pkgSig) {
    state.pkgSig = sig;
    state.pkgPreflight = null;
  }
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
  renderPkgPreflight();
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
const CORE_PAYLOAD_RE = /^(nexhen|etahen|onion[-_]?hen|kstuff|lite|kstuff[-_]?ng|kstuff[-_]?lite|shadowmount(plus)?|nanodns|pldmgrx?|payload[-_]?manager|elf[-_]?arsenal)[a-z0-9._-]*\.(elf|bin|self)$/i;
const SYSTEM_NAME_RE = /^(agc[a-z0-9._-]*|orbis_.*|sce.*|mini-.*|webrtc.*|fs_cleaner.*|kernel.*|idle|eboot\.bin|.*syscore.*|.*compositor.*|.*daemon.*|system.*|preinst.*|sflash.*|shellui.*|mms.*|appdb.*|playgo.*|crash.*|nvsrv.*)$/i;
const PAYLOAD_PATH_RE = /^(\/data\/|\/mnt\/usb[0-7]\/|\/mnt\/ext[0-7]\/|\/mnt\/shadowmnt\/)/i;
const GUARD_REASONS = {
  system: "System process. It must keep running, so it has no Stop button.",
  core: "Core nexHEN payload (nexHEN, kstuff, ShadowMountPlus, nanoDNS or Payload Manager). It must keep running, so it has no Stop button.",
  service: "nexHEN service. Stopping it turns that service off until nexHEN is reloaded.",
  payload: "",
};

function processGuard(p) {
  const given = p && p.guard;
  if (given === "system" || given === "core" || given === "service" || given === "payload") return given;
  const cmd = String((p && p.cmd) || "").trim();
  const path = cmd.replace(/\\/g, "/");
  const base = path.split("/").pop().toLowerCase();
  if (!/\.(elf|bin|self)$/i.test(base)) return "system";
  if (path.includes("/") && !PAYLOAD_PATH_RE.test(path)) return "system";
  if (CORE_PAYLOAD_RE.test(base)) return "core";
  if (HEN_SERVICE_RE.test(base)) return "service";
  if (SYSTEM_NAME_RE.test(base)) return "system";
  return "payload";
}

function guardReason(p) {
  const given = p && p.guardReason;
  if (given) return String(given);
  return GUARD_REASONS[processGuard(p)] || "";
}

function isSystemProc(p) {
  return processGuard(p) === "system";
}

function isProtectedProc(p) {
  const guard = processGuard(p);
  return guard === "system" || guard === "core";
}

function isHenService(p) {
  return processGuard(p) === "service";
}

function payloadProcs(list) {
  return (list || []).filter((p) => processGuard(p) === "payload");
}

async function loadPs5Payloads() {
  const body = $("#ps5-payload-list");
  if (!body) return;
  body.innerHTML = Array.from({ length: 2 }, () =>
    '<tr><td colspan="3" class="empty-cell"><div class="skeleton skeleton-row"></div></td></tr>').join("");
  try {
    const data = await api("/api/hen/payloads");
    state.ps5Payloads = {
      list: (data.entries || []).filter((e) => e.present),
      loaded: true, error: "",
    };
  } catch (e) {
    state.ps5Payloads = { list: [], loaded: true, error: e.message };
  }
  renderPs5Payloads();
}

function renderPs5Payloads() {
  const body = $("#ps5-payload-list");
  if (!body) return;
  const d = state.ps5Payloads;
  if (d.error) {
    body.innerHTML = '<tr><td colspan="3" class="empty-cell"><div class="notice soft" style="margin:0">' + icon("alert") +
      "<div><b>Cannot read saved payloads.</b><span>" + esc(d.error) + "</span></div></div></td></tr>";
    return;
  }
  if (!d.list.length) {
    body.innerHTML = '<tr><td colspan="3" class="empty-cell"><div class="empty-state">' + icon("bolt") +
      "<b>No saved payloads yet</b><span>Put payload files in <code>/data/nexHEN/payloads</code> with the Files page, or install one from the Store.</span></div></td></tr>";
    return;
  }
  body.innerHTML = d.list.map((e, idx) => `
    <tr style="--d:${Math.min(idx, 20) * 30}ms">
      <td><span class="fname">${icon("bolt")}<span class="fname-text">${esc(e.name)}</span></span>${e.autoload ? ' <span class="badge b-gray">start at boot</span>' : ""}</td>
      <td><span class="pill">${fmtBytes(e.size || 0)}</span></td>
      <td><button class="btn btn-primary btn-sm" type="button" data-start-saved="${esc(e.name)}">${icon("play")}<span>Start</span></button></td>
    </tr>`).join("");
}

async function startSavedPayload(btn) {
  if (btn.disabled) return;
  const name = btn.dataset.startSaved;
  if (!confirm("Start " + name + " from /data/nexHEN/payloads on the PS5?\nIt is sent to the ELF loader (port 9021).")) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>';
  try {
    const res = await postJSON("/api/payloads/start", { name });
    toast(res.message || ("Started " + name + "."), "ok");
    showSendLog(res.message || ("Started " + name + "."), res.log);
    setTimeout(loadProcesses, 1200);
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function loadProcesses() {
  loadPs5Payloads();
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
      const guard = processGuard(p);
      const system = guard === "system";
      const core = guard === "core";
      const hen = guard === "service";
      const badge = system
        ? ' <span class="badge b-gray">system</span>'
        : (core
          ? ' <span class="badge b-amber" title="' + esc(guardReason(p)) + '">protected</span>'
          : (hen ? ' <span class="badge b-amber" title="nexHEN service. Stopping it turns that service off for this toolkit.">nexHEN service</span>' : ""));
      return `
      <tr style="--d:${Math.min(idx, 20) * 25}ms">
        <td><span class="pill">${p.pid}</span></td>
        <td><span class="fname">${icon("cpu")}<span class="fname-text">${esc(p.cmd)}</span></span>${badge}</td>
        <td class="muted">${esc(p.state)}</td>
        <td class="muted">${p.mem_mb != null ? Number(p.mem_mb).toFixed(1) + " MB" : "-"}</td>
        <td>${(system || core)
          ? '<span class="muted small" title="' + esc(guardReason(p)) + '">Protected</span>'
          : `<button class="btn btn-soft btn-sm danger" type="button" data-stop-pid="${p.pid}" data-stop-cmd="${esc(p.cmd)}" data-stop-guard="${guard}" data-stop-hen="${hen ? "1" : "0"}">${icon("stop")}<span>Stop</span></button>`}</td>
      </tr>`;
    }).join("");
  }
  $("#proc-count").textContent = state.procs.list.length
    ? rows.length + " of " + state.procs.list.length + " processes"
    : "";
  const stoppable = payloadProcs(state.procs.list);
  const stopAll = $("#proc-stop-all");
  if (stopAll) {
    stopAll.disabled = stoppable.length === 0;
    stopAll.innerHTML = icon("stop") + "<span>Stop all my payloads" + (stoppable.length ? " (" + stoppable.length + ")" : "") + "</span>";
  }
}

async function stopProcess(btn) {
  const pid = Number(btn.dataset.stopPid);
  const cmd = btn.dataset.stopCmd || ("PID " + pid);
  const row = (state.procs.list || []).find((p) => Number(p.pid) === pid);
  const guard = row ? processGuard(row) : (btn.dataset.stopGuard || "");
  if (guard === "system" || guard === "core") {
    toast(cmd + " is protected and was not stopped.", "err");
    return;
  }
  const warning = guard === "service" || btn.dataset.stopHen === "1"
    ? cmd + " is a nexHEN service. If you stop it, that service (FTP, shell or log) stops working until nexHEN is reloaded.\n\n"
    : "";
  if (!confirm(warning + "Stop " + cmd + " (PID " + pid + ")?\nStop only payloads and apps you started. If the PS5 acts strange after this, restart it.")) return;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Stopping...</span>';
  try {
    const payload = { pid };
    if (guard === "service") payload.confirm = true;
    const res = await api("/api/processes/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast(res.message || ("Stop signal sent to PID " + pid + "."), "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  await loadProcesses();
}

async function stopAllPayloads() {
  const targets = payloadProcs(state.procs.list);
  if (!targets.length) {
    toast("No payloads to stop. System processes, core payloads and nexHEN services are left alone.", "err");
    return;
  }
  const names = targets.slice(0, 6).map((p) => p.cmd + " (PID " + p.pid + ")").join("\n");
  const more = targets.length > 6 ? "\n... and " + (targets.length - 6) + " more" : "";
  if (!confirm("Stop " + targets.length + " payload(s)?\n\n" + names + more + "\n\nSystem processes, core payloads and nexHEN services are not touched.")) return;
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

/* ---------- shell server watch (find the shsrv stall) ---------- */

function stopShellWatchPoll() {
  if (state.shellWatch.timer) {
    clearTimeout(state.shellWatch.timer);
    state.shellWatch.timer = null;
  }
}

function scheduleShellWatchPoll() {
  stopShellWatchPoll();
  if (state.page !== "processes") return;
  state.shellWatch.timer = setTimeout(() => { loadShellWatch(true); }, 2000);
}

async function loadShellWatch(quiet) {
  try {
    const data = await api("/api/shellwatch");
    state.shellWatch.job = data.job || null;
    state.shellWatch.records = data.records || [];
    state.shellWatch.summary = data.summary || null;
    if (data.job && data.job.file) state.shellWatch.file = data.job.file;
    state.shellWatch.error = "";
  } catch (e) {
    if (!quiet) state.shellWatch.error = e.message;
  }
  renderShellWatch();
  if (state.shellWatch.job && state.shellWatch.job.active) scheduleShellWatchPoll();
}

function renderShellWatch() {
  const sw = state.shellWatch;
  const job = sw.job;
  const list = $("#shellwatch-list");
  if (!list) return;
  const active = !!(job && job.active);
  const startBtn = $("#shellwatch-start");
  const stopBtn = $("#shellwatch-stop");
  const interval = $("#shellwatch-interval");
  if (startBtn) startBtn.hidden = active;
  if (stopBtn) stopBtn.hidden = !active;
  if (interval) interval.disabled = active;
  const file = (job && job.file) || sw.file || "";
  const dl = $("#shellwatch-download");
  if (dl) {
    dl.hidden = !file;
    dl.dataset.file = file;
  }
  const autoBox = $("#shellwatch-auto-restart");
  if (autoBox) {
    autoBox.checked = !!(state.config && state.config.shellwatch_auto_restart);
    // The watch reads this setting at start, so change it while stopped only.
    autoBox.disabled = active || !!(sw.busy);
  }
  const restartBtn = $("#shellwatch-restart");
  if (restartBtn) {
    const can = !!(job && job.canRestart);
    restartBtn.hidden = !can;
    restartBtn.disabled = !!(sw.restarting || sw.busy);
    if (can && job.restartFile) {
      restartBtn.title = "Send " + job.restartFile + " from data/payloads to the ELF loader to start shsrv again. Shares a 10 minute cooldown with auto-restart.";
    }
  }
  const restartNote = $("#shellwatch-restart-note");
  if (restartNote) {
    restartNote.hidden = !sw.restartNote;
    restartNote.textContent = sw.restartNote || "";
  }
  const note = $("#shellwatch-note");
  if (note) {
    if (sw.error) note.textContent = sw.error;
    else if (job && job.message) note.textContent = job.message + (file ? " Log: data/logs/" + file : "");
    else note.textContent = "Each check opens one shell connection. On nexHEN that can start a sh process, so do not use a short interval for a long time. The leak test opens 10 bare connections on purpose and can stop shsrv until a PS5 reboot.";
  }
  renderShellWatchAlerts(job, sw.summary);
  renderShellWatchSummary(sw.summary);
  const records = sw.records || [];
  if (!records.length) {
    list.hidden = true;
    list.textContent = "";
    return;
  }
  list.hidden = false;
  const lines = [];
  records.slice().reverse().forEach((r) => {
    if (r.kind === "leak") {
      const before = r.beforeSh == null ? "?" : r.beforeSh;
      const after = r.afterSh == null ? "no answer" : r.afterSh;
      const delta = r.delta ? " (" + (r.delta > 0 ? "+" : "") + r.delta + ")" : "";
      lines.push(r.time + "  LEAK TEST  " + r.connects + " connect(s)  sh " + before + " -> " + after + delta);
      if (r.error) lines.push("    " + r.error);
      (r.klog || []).forEach((k) => lines.push("    klog " + k));
      return;
    }
    if (r.kind === "alert") {
      lines.push(r.time + "  STALL ALERT  " + (r.error || "no answer") + "  processes " + r.processes + "  sh " + r.shCount);
      (r.klog || []).forEach((k) => lines.push("    klog " + k));
      if (r.restart) lines.push("    restart: " + (r.restart.message || ""));
      return;
    }
    if (r.kind === "restart") {
      lines.push(r.time + "  SHSRV RESTART  " + (r.attempted ? (r.ok ? "SENT" : "FAILED") : "NOT SENT") + "  " + (r.message || ""));
      return;
    }
    lines.push(r.time + "  " + (r.ok
      ? "OK  " + r.ms + " ms  processes " + r.processes + "  sh " + r.shCount
      : "FAIL  " + r.ms + " ms  " + (r.error || "no answer")));
    if (r.ok && r.sh && r.sh.length) lines.push("    sh: " + r.sh.slice(0, 12).join(", "));
    (r.klog || []).forEach((k) => lines.push("    klog " + k));
  });
  list.textContent = lines.join("\n");
}

function renderShellWatchAlerts(job, summary) {
  const box = $("#shellwatch-alerts");
  if (!box) return;
  const alerts = Number((job && job.alertCount) || (summary && summary.alerts) || 0);
  const restarts = Number((job && job.restarts) || (summary && summary.restarts) || 0);
  const lastAlert = job && job.lastAlert;
  const lastRestart = job && job.lastRestart;
  if (!alerts && !restarts && !lastAlert && !lastRestart) {
    box.hidden = true;
    box.textContent = "";
    return;
  }
  const lines = [];
  lines.push("ALERTS  " + alerts + " stall alert(s), " + restarts + " shsrv restart(s)  auto-restart " + ((job && job.autoRestart) ? "ON" : "OFF"));
  if (lastAlert) {
    lines.push("LAST ALERT  " + (lastAlert.time || "?") + "  " + (lastAlert.error || "no error text"));
    lines.push("  processes " + (lastAlert.processes || 0) + "  sh " + (lastAlert.shCount || 0) + (lastAlert.sh && lastAlert.sh.length ? "  (" + lastAlert.sh.slice(0, 12).join(", ") + ")" : ""));
    (lastAlert.klog || []).forEach((k) => lines.push("  klog " + k));
    if (lastAlert.restart) {
      lines.push("  restart: " + (lastAlert.restart.attempted ? (lastAlert.restart.ok ? "sent" : "failed") : "not sent") + " - " + (lastAlert.restart.message || ""));
    }
  }
  if (lastRestart) {
    lines.push("LAST RESTART  " + (lastRestart.time || "?") + "  " + (lastRestart.ok ? "OK" : "FAILED") + "  " + (lastRestart.message || ""));
  }
  box.hidden = false;
  box.textContent = lines.join("\n");
}

function renderShellWatchSummary(s) {
  const box = $("#shellwatch-summary");
  if (!box) return;
  if (!s || !s.samples) {
    box.hidden = true;
    box.textContent = "";
    return;
  }
  const lines = [];
  lines.push("SUMMARY  " + s.samples + " sample(s), " + s.ok + " OK, " + s.errors + " error(s)  " + (s.firstTime || "") + " to " + (s.lastTime || ""));
  const sh = s.shCount || {};
  if (sh.first != null) {
    lines.push("sh count  " + sh.first + " -> " + sh.last + " (max " + sh.max + ")" + (s.shGrew ? "  GROWING" : ""));
  }
  if (s.klogHits) {
    const words = (s.klogKeywords || []).join(", ");
    lines.push("klog hits  " + s.klogHits + (words ? "  " + words : ""));
  }
  const f = s.firstFailure;
  if (f) {
    lines.push("FIRST FAILURE  " + (f.time || "?") + "  " + (f.error || "no error text"));
    if (f.sh && f.sh.length) lines.push("  sh at failure: " + f.sh.slice(0, 12).join(", "));
    (f.klog || []).forEach((k) => lines.push("  klog " + k));
  }
  lines.push("VERDICT  " + (s.verdict || ""));
  box.hidden = false;
  box.textContent = lines.join("\n");
}

async function startShellWatch() {
  const sel = $("#shellwatch-interval");
  const interval = Number(sel ? sel.value : 60);
  const btn = $("#shellwatch-start");
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/shellwatch/start", { interval });
    toast(res.message || "Shell watch started.", "ok");
    await loadShellWatch();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) btn.disabled = false;
}

async function stopShellWatch() {
  try {
    const res = await postJSON("/api/shellwatch/stop", {});
    toast(res.message || "Shell watch stopped.", "ok");
    stopShellWatchPoll();
    await loadShellWatch();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function leakTest() {
  const btn = $("#shellwatch-leak");
  if (btn && btn.disabled) return;
  const ok = confirm(
    "Leak test: open 10 bare connections to shsrv (port 2323), close them, then count the sh processes again.\n\n" +
    "On nexHEN this can leave 10 more sh processes on the PS5 and stop the shell server from answering until a PS5 reboot.\n\n" +
    "Run it only if you accept a PS5 reboot. Continue?"
  );
  if (!ok) return;
  if (btn) {
    btn.disabled = true;
    btn.dataset.old = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span><span>Testing...</span>';
  }
  try {
    const res = await postJSON("/api/shellwatch/leak", { count: 10, confirm: true });
    if (res.file) state.shellWatch.file = res.file;
    toast(res.message || "Leak test done.", res.ok ? "ok" : "err");
    await loadShellWatch();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) {
    btn.disabled = false;
    if (btn.dataset.old) btn.innerHTML = btn.dataset.old;
  }
}

async function restartShellWatch() {
  const sw = state.shellWatch;
  const btn = $("#shellwatch-restart");
  if (sw.restarting || (btn && btn.disabled)) return;
  const file = (sw.job && sw.job.restartFile) || "";
  if (!confirm("Restart the shell server (shsrv) now?\n\nThis sends " + (file || "a local shsrv*.elf from data/payloads") + " to the ELF loader (port 9021). A restart in the last 10 minutes is refused. Continue?")) return;
  sw.restarting = true;
  sw.restartNote = "";
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/shellwatch/restart", { confirm: true });
    sw.restartNote = res.message || (res.ok ? "shsrv was sent to the ELF loader." : "shsrv was not sent.");
    toast(sw.restartNote, res.ok ? "ok" : "err");
  } catch (e) {
    sw.restartNote = e.message;
    toast(e.message, "err");
  }
  sw.restarting = false;
  renderShellWatch();
  await loadShellWatch();
}

function downloadShellWatch() {
  const file = state.shellWatch.file || ((state.shellWatch.job && state.shellWatch.job.file) || "");
  if (!file) {
    toast("No shell watch log yet. Start the watch first.", "err");
    return;
  }
  const a = document.createElement("a");
  a.href = "/api/shellwatch/file?name=" + encodeURIComponent(file);
  a.download = file;
  document.body.appendChild(a);
  a.click();
  a.remove();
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
  const optBox = $("#hen-options");
  const plugBox = $("#hen-plugins-list");
  const snapBox = $("#hen-snapshots-list");
  svcBox.innerHTML = skeletonCards(4, "skeleton-svc");
  plBox.innerHTML = '<div class="skeleton skeleton-row"></div>';
  if (optBox) optBox.innerHTML = '<div class="skeleton skeleton-row"></div>';
  if (plugBox) plugBox.innerHTML = '<div class="skeleton skeleton-row"></div>';
  if (snapBox) snapBox.innerHTML = '<div class="skeleton skeleton-row"></div>';
  state.hen.loaded = false;
  const [cfgR, plR, optR, plugR, detR, snapR] = await Promise.allSettled([
    api("/api/hen/config"), api("/api/hen/payloads"), api("/api/hen/options"),
    api("/api/hen/plugins/nex"), api("/api/hen/detect"), api("/api/hen/snapshots"),
  ]);
  if (cfgR.status !== "fulfilled" || plR.status !== "fulfilled") {
    const e = (cfgR.status !== "fulfilled" ? cfgR.reason : plR.reason) || new Error("Cannot read nexHEN settings.");
    state.hen = {
      loaded: false, error: e.message, services: [], entries: [], options: null, optionsError: e.message,
      plugins: null, pluginsError: e.message, detected: null, detectError: e.message,
      snapshots: snapR.status === "fulfilled" ? (snapR.value.snapshots || []) : [],
      snapshotsError: snapR.status === "fulfilled" ? "" : snapR.reason.message,
    };
    notice.innerHTML =
      '<div class="notice err">' + icon("alert") +
      "<div><b>Cannot read nexHEN's settings from the PS5.</b><span>" + esc(e.message) + "</span></div>" +
      '<button class="btn btn-soft btn-sm" type="button" data-hen-retry>' + icon("refresh") + "<span>Retry</span></button></div>";
    svcBox.innerHTML = "";
    plBox.innerHTML = "";
    if (optBox) optBox.innerHTML = "";
    if (plugBox) plugBox.innerHTML = "";
    renderHenDetect();
    renderHenSnapshots();
    return;
  }
  state.hen = {
    loaded: true, error: "",
    services: cfgR.value.services || [], entries: plR.value.entries || [],
    options: optR.status === "fulfilled" ? optR.value.options : null,
    optionsError: optR.status === "fulfilled" ? "" : optR.reason.message,
    plugins: plugR.status === "fulfilled" ? plugR.value : null,
    pluginsError: plugR.status === "fulfilled" ? "" : plugR.reason.message,
    detected: detR.status === "fulfilled" ? detR.value : null,
    detectError: detR.status === "fulfilled" ? "" : detR.reason.message,
    snapshots: snapR.status === "fulfilled" ? (snapR.value.snapshots || []) : [],
    snapshotsError: snapR.status === "fulfilled" ? "" : snapR.reason.message,
  };
  renderHenDetect();
  renderHenServices();
  renderHenPayloads();
  renderHenOptions();
  renderHenPlugins();
  renderHenSnapshots();
  if (otherHenId()) loadHenOther(otherHenId());
}

function renderHenSnapshots() {
  const box = $("#hen-snapshots-list");
  if (!box) return;
  if (state.hen.snapshotsError) {
    box.innerHTML = '<div class="notice soft" style="margin:0">' + icon("alert") +
      "<div><b>Cannot read snapshots on this PC.</b><span>" + esc(state.hen.snapshotsError) + "</span></div></div>";
    return;
  }
  const list = state.hen.snapshots || [];
  if (!list.length) {
    box.innerHTML = '<div class="empty-state">' + icon("archive") +
      "<b>No snapshots yet</b><span>Press <b>Save snapshot</b> to keep the nexHEN config files from the PS5 on this PC.</span></div>";
    return;
  }
  box.innerHTML = list.map((s) => {
    const names = Object.keys(s.files || {});
    return `
    <div class="snap-row">
      <div class="snap-main">
        <b>${esc(s.id)}</b>
        <span class="muted small">${esc(s.time || "")}${s.note ? " · " + esc(s.note) : ""}</span>
        <span>${names.length ? names.map((n) => '<span class="badge b-gray">' + esc(n) + "</span>").join("") : '<span class="muted small">No files listed</span>'}</span>
      </div>
      <div class="snap-actions">
        <button class="btn btn-soft btn-sm" type="button" data-snapshot-restore="${esc(s.id)}">${icon("refresh")}<span>Restore</span></button>
        <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-snapshot-delete="${esc(s.id)}" title="Delete snapshot on this PC">${icon("trash")}</button>
      </div>
    </div>`;
  }).join("");
}

async function reloadHenSnapshots() {
  const data = await api("/api/hen/snapshots");
  state.hen.snapshots = data.snapshots || [];
  state.hen.snapshotsError = "";
  renderHenSnapshots();
}

async function saveHenSnapshot() {
  const btn = $("#hen-snapshot-save");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const res = await postJSON("/api/hen/snapshots/save", {});
    const snap = res.snapshot || {};
    const count = Object.keys(snap.files || {}).length;
    toast("Snapshot " + (snap.id || "") + " saved on this PC (" + count + " file" + (count === 1 ? "" : "s") + ").", "ok");
    await reloadHenSnapshots();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function restoreHenSnapshot(btn) {
  if (btn.disabled) return;
  const id = btn.dataset.snapshotRestore;
  if (!confirm("Put snapshot " + id + " back on the PS5?\nconfig.ini, payloads.ini and plugins.ini in the snapshot are written to /data/nexHEN. The console files of that moment are saved to this PC first.")) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Restoring...</span>';
  try {
    const res = await postJSON("/api/hen/snapshots/restore", { id });
    toast("Restored " + (res.restored || []).join(", ") + " from snapshot " + id + ". The files from before are kept as snapshot " + (res.before || "") + ".", "ok");
    await loadHen();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function deleteHenSnapshot(btn) {
  if (btn.disabled) return;
  const id = btn.dataset.snapshotDelete;
  if (!confirm("Delete snapshot " + id + " from this PC? The PS5 is not changed.")) return;
  btn.disabled = true;
  try {
    await postJSON("/api/hen/snapshots/delete", { id });
    toast("Snapshot " + id + " deleted.", "ok");
    await reloadHenSnapshots();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

function henRestartInfo(d) {
  if (!d) return { enabled: false, text: state.hen.detectError || "The running HEN was not read." };
  if (!d.shell_ok) return { enabled: false, text: "The shell server is off, so the running HEN cannot be read or restarted from here." };
  const other = (d.detected || []).find((h) => h.running && h.id !== "nexhen");
  if (other) return { enabled: false, text: other.label + " is running now. Only nexHEN, running alone, can be restarted from the PC; use the toolbox on the PS5." };
  if ((d.running_ids || []).indexOf("nexhen") < 0) return { enabled: false, text: "No running HEN was found. Restart works when nexHEN runs." };
  if (d.restart_ready === false) return { enabled: false, text: (d.restart_file || "nexHEN-PS5.elf") + " is not in the PC payload library (data/payloads). Add it on the Payloads page, or install nexHEN from the Store, and press Refresh." };
  return { enabled: true, text: "Ready. Press Restart nexHEN to send nexHEN-PS5.elf to the ELF loader (port 9021). Wait about 30 seconds after a restart, then press Refresh." };
}

function renderHenRestart() {
  const info = henRestartInfo(state.hen.detected);
  const note = $("#hen-restart-note");
  if (note) note.textContent = info.text;
  const btn = $("#hen-restart");
  if (!btn) return;
  btn.disabled = !info.enabled;
  btn.title = info.enabled ? "Reload nexHEN from the PC with nexHEN-PS5.elf from your payload library." : info.text;
  btn.innerHTML = icon("refresh") + "<span>Restart nexHEN</span>";
}

async function restartHen() {
  const btn = $("#hen-restart");
  if (!btn || btn.disabled) return;
  if (!confirm("Restart nexHEN on the PS5?\nPS5-AIO-Studio sends nexHEN-PS5.elf to the ELF loader (port 9021). nexHEN replaces its daemon and keeps ShellUI and its services on. The PS5 home screen stays the same.")) return;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Restarting...</span>';
  try {
    const res = await postJSON("/api/hen/restart", {});
    toast(res.message || "Restart sent to nexHEN.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  renderHenRestart();
}

function renderHenDetect() {
  const box = $("#hen-detect");
  const tabs = $("#hen-tabs");
  const note = $("#hen-detect-note");
  if (!box || !tabs || !note) return;
  const d = state.hen.detected;
  if (!d) {
    box.innerHTML = "";
    tabs.innerHTML = "";
    note.textContent = state.hen.detectError || "";
    renderHenRestart();
    return;
  }
  const items = d.detected || [];
  box.innerHTML = items.map((h) => {
    const cls = h.running ? "b-green" : (h.config ? "b-amber" : "b-gray");
    const text = h.running ? "running now" : (h.config ? "config found" : "not seen");
    return `<span class="badge ${cls}">${esc(h.label)}: ${esc(text)}</span>`;
  }).join("");
  const tabId = state.hen.tab || "nexhen";
  if (!items.some((h) => h.id === tabId)) state.hen.tab = "nexhen";
  tabs.innerHTML = items.map((h) => {
    const active = h.id === state.hen.tab;
    const text = h.label + " settings";
    return `<button class="chip${active ? " toggle-on" : ""}" type="button" data-hen-tab="${esc(h.id)}" title="${h.running ? "Running now" : "Not running now"}">${icon("shield")}<span>${esc(text)}</span></button>`;
  }).join("");
  const lines = [];
  if (!d.shell_ok) lines.push("Shell server is off, so the running HEN was not read from processes. " + (d.shell_error || ""));
  const other = items.find((h) => h.running && !h.supported);
  if (other) lines.push(other.label + " is running now. nexHEN settings are disabled until you switch to nexHEN.");
  if (d.ftp_error) lines.push("FTP check failed: " + d.ftp_error);
  note.textContent = lines.join(" ");
  const guard = !!other;
  ["#hen-save-services", "#hen-save-options", "#hen-save-plugins"].forEach((id) => {
    const btn = $(id);
    if (btn) {
      btn.disabled = guard || !state.hen.loaded;
      btn.title = guard ? other.label + " is running now. Switch to nexHEN first." : "";
    }
  });
  renderHenRestart();
  renderHenOther();
}

function otherHenId() {
  return state.hen.tab === "etahen" || state.hen.tab === "onionhen" ? state.hen.tab : "";
}

function otherHenLabel(id) {
  return id === "etahen" ? "etaHEN" : "OnionHEN";
}

async function loadHenOther(id, force) {
  const hid = id || otherHenId();
  if (!hid) return;
  const cur = state.hen.other;
  if (!force && cur.id === hid && (cur.data || cur.loading)) return;
  state.hen.other = { id: hid, loading: true, data: null, error: "", plugins: null, pluginsError: "", busy: false };
  const [cfgR, plugR, snapR] = await Promise.allSettled([
    api("/api/hen/" + hid), api("/api/hen/" + hid + "/plugins"), api("/api/hen/snapshots?hen=" + hid),
  ]);
  if (state.hen.other.id !== hid) return;
  const next = { id: hid, loading: false, data: null, error: "", plugins: null, pluginsError: "", busy: false };
  if (cfgR.status === "fulfilled") next.data = cfgR.value;
  else next.error = cfgR.reason.message;
  if (plugR.status === "fulfilled") next.plugins = plugR.value;
  else next.pluginsError = plugR.reason.message;
  if (snapR.status === "fulfilled") {
    state.hen.otherSnaps = snapR.value.snapshots || [];
    state.hen.otherSnapsError = "";
  } else {
    state.hen.otherSnaps = [];
    state.hen.otherSnapsError = snapR.reason.message;
  }
  state.hen.other = next;
  renderHenOther();
}

function selectHenTab(id) {
  if (!id) return;
  state.hen.tab = id;
  renderHenDetect();
  if (id === "nexhen") renderHenOther();
  else loadHenOther(id);
}

function henOtherRow(row, idx) {
  const val = row.value == null ? "" : String(row.value);
  const key = esc(row.key);
  if (row.kind === "bool") {
    return `<label class="check"><input type="checkbox" data-hc-key="${key}" data-hc-kind="bool" data-hc-idx="${idx}" ${val === "true" ? "checked" : ""}><span>${esc(row.label || row.key)}</span></label>`;
  }
  if (row.kind === "choice") {
    const opts = (row.choices || []).map((c) => `<option value="${esc(c.value)}" ${String(c.value) === val ? "selected" : ""}>${esc(c.label || c.value)}</option>`).join("");
    return `<label class="field"><span>${esc(row.label || row.key)}</span><select class="input" data-hc-key="${key}" data-hc-kind="choice" data-hc-idx="${idx}">${opts}</select></label>`;
  }
  if (row.kind === "number") {
    const min = row.min == null ? "" : ` min="${esc(row.min)}"`;
    const max = row.max == null ? "" : ` max="${esc(row.max)}"`;
    return `<label class="field"><span>${esc(row.label || row.key)}</span><input class="input" type="number" data-hc-key="${key}" data-hc-kind="number" data-hc-idx="${idx}" value="${esc(val)}"${min}${max}></label>`;
  }
  return `<label class="field"><span>${esc(row.label || row.key)}</span><input class="input" type="text" data-hc-key="${key}" data-hc-kind="text" data-hc-idx="${idx}" value="${esc(val)}" autocomplete="off" spellcheck="false"></label>`;
}

function renderHenOtherSnaps(hid) {
  const box = $("#hen-other-snapshots");
  const btn = $("#hen-other-snap-save");
  if (!box) return;
  const label = otherHenLabel(hid);
  if (btn) btn.disabled = !hid;
  if (state.hen.otherSnapsError) {
    box.innerHTML = '<div class="muted small">Cannot read snapshots: ' + esc(state.hen.otherSnapsError) + "</div>";
    return;
  }
  const list = state.hen.otherSnaps || [];
  if (!list.length) {
    box.innerHTML = '<div class="muted small">No ' + esc(label) + " snapshot on this PC yet. Press Save snapshot to keep its config.ini.</div>";
    return;
  }
  box.innerHTML = list.map((s) => {
    const names = Object.keys(s.files || {});
    return `
    <div class="snap-row">
      <div class="snap-main">
        <b>${esc(s.id)}</b>
        <span class="muted small">${esc(s.time || "")}${s.note ? " · " + esc(s.note) : ""}</span>
        <span>${names.length ? names.map((n) => '<span class="badge b-gray">' + esc(n) + "</span>").join("") : '<span class="muted small">No files listed</span>'}</span>
      </div>
      <div class="snap-actions">
        <button class="btn btn-soft btn-sm" type="button" data-othersnap-restore="${esc(s.id)}">${icon("refresh")}<span>Restore</span></button>
        <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-othersnap-delete="${esc(s.id)}" title="Delete snapshot on this PC">${icon("trash")}</button>
      </div>
    </div>`;
  }).join("");
}

async function saveOtherSnap() {
  const hid = otherHenId();
  if (!hid) return;
  const btn = $("#hen-other-snap-save");
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>'; }
  try {
    const res = await postJSON("/api/hen/snapshots/save", { hen: hid });
    toast("Snapshot " + ((res.snapshot && res.snapshot.id) || "") + " saved on this PC for " + otherHenLabel(hid) + ".", "ok");
    await loadHenOther(hid, true);
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = icon("download") + "<span>Save snapshot</span>"; }
}

async function restoreOtherSnap(btn) {
  const hid = otherHenId();
  const id = btn.dataset.othersnapRestore;
  if (!hid || btn.disabled) return;
  if (!confirm("Put snapshot " + id + " back for " + otherHenLabel(hid) + "?\nIts config.ini is written to the PS5. The console file of that moment is saved to this PC first.")) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/hen/snapshots/restore", { id, hen: hid });
    const before = res.before ? " The file from before is kept as snapshot " + res.before + "." : " The console had no config file before.";
    toast("Restored " + (res.restored || []).join(", ") + " for " + otherHenLabel(hid) + "." + before, "ok");
    await loadHenOther(hid, true);
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

async function deleteOtherSnap(btn) {
  const hid = otherHenId();
  const id = btn.dataset.othersnapDelete;
  if (!hid || btn.disabled) return;
  if (!confirm("Delete snapshot " + id + " from this PC? The PS5 is not changed.")) return;
  btn.disabled = true;
  try {
    await postJSON("/api/hen/snapshots/delete", { id, hen: hid });
    toast("Snapshot " + id + " deleted.", "ok");
    await loadHenOther(hid, true);
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

function renderHenOther() {
  const card = $("#hen-other-card");
  if (!card) return;
  const hid = otherHenId();
  if (!hid) { card.hidden = true; return; }
  card.hidden = false;
  const label = otherHenLabel(hid);
  const title = $("#hen-other-title");
  if (title) title.textContent = label + " settings";
  const note = $("#hen-other-note");
  const form = $("#hen-other-form");
  const plugBox = $("#hen-other-plugins");
  const saveBtn = $("#hen-other-save");
  const o = state.hen.other || {};
  const data = o.id === hid ? o.data : null;
  const error = o.id === hid ? o.error : "";
  if (o.id === hid && o.loading) {
    note.textContent = "Reading " + label + " files from the PS5...";
    form.innerHTML = '<div class="skeleton skeleton-row"></div><div class="skeleton skeleton-row"></div>';
    if (plugBox) plugBox.innerHTML = "";
    if (saveBtn) saveBtn.disabled = true;
    const snaps = $("#hen-other-snapshots");
    if (snaps) snaps.innerHTML = "";
    return;
  }
  if (error || !data) {
    note.textContent = "";
    form.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") +
      "<div><b>Cannot read " + esc(label) + " settings.</b><span>" + esc(error || "The config.ini file was not found.") + "</span></div></div>";
    if (plugBox) plugBox.innerHTML = "";
    if (saveBtn) saveBtn.disabled = true;
    renderHenOtherSnaps(hid);
    return;
  }
  const rows = data.rows || [];
  note.textContent = (data.path ? "File: " + data.path + ". " : "") + "Only changed settings are written. The old file is saved on this PC first, and the file is read back to check the change.";
  form.innerHTML = rows.length ? rows.map((r, i) => henOtherRow(r, i)).join("") : '<div class="empty-state">' + icon("settings") + "<b>No settings in the file</b><span>" + esc(data.path || "") + " has no settings that this app can show.</span></div>";
  if (saveBtn) { saveBtn.disabled = !rows.length || !!o.busy; saveBtn.innerHTML = icon("check") + "<span>Save " + esc(label) + " settings</span>"; }
  if (plugBox) {
    if (o.pluginsError) {
      plugBox.innerHTML = '<div class="muted small">Cannot read plugin files: ' + esc(o.pluginsError) + "</div>";
    } else {
      const folders = (o.plugins && o.plugins.folders) || [];
      plugBox.innerHTML = folders.map((f) => {
        const files = f.files || [];
        const chips = files.length
          ? files.map((x) => `<span class="chip" title="${esc(x.path || "")}">${icon("file")}<span>${esc(x.name)}</span></span>`).join("")
          : '<span class="muted small">No files</span>';
        const subs = (f.subfolders || []).map((s) => `<div class="muted small">${esc(s.name)}: ${(s.files || []).length} file(s)</div>`).join("");
        return `<div class="snap-row"><div class="snap-main"><b>${esc(f.label || f.path)}</b><span class="muted small">${esc(f.path)}${f.exists === false ? " - folder not found" : ""}</span><div class="chips">${chips}</div>${subs}</div></div>`;
      }).join("");
    }
  }
  renderHenOtherSnaps(hid);
}

function collectHenOtherChanges() {
  const o = state.hen.other;
  const data = o && o.data;
  if (!data) return {};
  const rows = data.rows || [];
  const changes = {};
  $$("#hen-other-form [data-hc-idx]").forEach((el) => {
    const idx = Number(el.dataset.hcIdx);
    const row = rows[idx];
    if (!row) return;
    let value = String(el.value == null ? "" : el.value);
    if (el.dataset.hcKind === "bool") value = el.checked ? "true" : "false";
    const orig = String(row.value == null ? "" : row.value);
    if (el.dataset.hcKind === "bool") {
      if ((value === "true") !== (orig === "true")) changes[row.key] = value;
    } else if (value !== orig) {
      changes[row.key] = value;
    }
  });
  return changes;
}

async function saveHenOther() {
  const hid = otherHenId();
  const o = state.hen.other;
  if (!hid || !o || !o.data || o.busy) return;
  const btn = $("#hen-other-save");
  const changes = collectHenOtherChanges();
  if (!Object.keys(changes).length) { toast("No " + otherHenLabel(hid) + " setting changes to save.", "ok"); return; }
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>'; }
  o.busy = true;
  try {
    const res = await postJSON("/api/hen/" + hid, { changes });
    toast(res.message || "Settings saved.", "ok");
    await loadHenOther(hid, true);
  } catch (e) {
    toast(e.message, "err");
    if (btn) { btn.disabled = false; btn.innerHTML = icon("check") + "<span>Save " + esc(otherHenLabel(hid)) + " settings</span>"; }
  }
  o.busy = false;
}

function renderHenOptions() {
  const box = $("#hen-options");
  if (!box) return;
  if (!state.hen.options) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") +
      "<div><b>Cannot read nexHEN options.</b><span>" + esc(state.hen.optionsError || "nexHEN config.ini was not found.") + "</span></div></div>";
    return;
  }
  const o = state.hen.options;
  const chk = (group, key, label) => `<label class="check"><input type="checkbox" data-opt-group="${group}" data-opt-key="${esc(key)}" ${o[group] && o[group][key] ? "checked" : ""}><span>${esc(label)}</span></label>`;
  const overlayLabels = [
    ["enable", "Show overlay"], ["fps", "FPS"], ["frame_time", "Frame time"],
    ["fps_min", "Lowest FPS"], ["fps_average", "Average FPS"], ["uptime", "Console uptime"],
    ["runtime", "Play time"], ["cpu_freq", "CPU frequency"], ["cpu_average", "CPU usage"],
    ["threads", "Thread count"], ["ram", "RAM usage"], ["vram", "VRAM usage"],
    ["ram_size", "RAM used / total"], ["vram_size", "VRAM used / total"],
    ["ram_percent", "RAM and VRAM percent"], ["ip", "IP address"], ["fan", "Fan speed"], ["background", "Background"],
  ];
  const pos = o.position || {};
  const posValue = (pos.bottom ? "bottom" : "top") + "-" + (pos.right ? "right" : (pos.center ? "center" : "left"));
  box.innerHTML = `
    <h3 class="subhead">Overlay (on-screen display)</h3>
    <div class="toggle-grid">${overlayLabels.map((x) => chk("overlay", x[0], x[1])).join("")}</div>
    <h3 class="subhead">Overlay extras</h3>
    <div class="toggle-grid">
      ${chk("temperatures", "cpu", "CPU temperature")}
      ${chk("temperatures", "soc", "SoC temperature")}
      ${chk("temperatures", "fahrenheit", "Use Fahrenheit")}
      <label class="field"><span>Position</span>
        <select class="input" data-opt-value="position">
          <option value="top-left">Top left</option><option value="top-center">Top center</option><option value="top-right">Top right</option>
          <option value="bottom-left">Bottom left</option><option value="bottom-center">Bottom center</option><option value="bottom-right">Bottom right</option>
        </select>
      </label>
      <label class="field"><span>Text size</span>
        <select class="input" data-opt-value="text_size">
          <option value="0">Small</option><option value="1">Medium</option><option value="2">Large</option>
        </select>
      </label>
    </div>
    <h3 class="subhead">Fan and general</h3>
    <div class="toggle-grid">
      <label class="field"><span>Fan target temperature (0 = console own, up to 100 C)</span><input class="input" type="number" min="0" max="100" step="1" data-opt-value="fan_target" value="${Number(o.fan_target) || 0}"></label>
      ${chk("general", "mounts.external", "Mount USB and external drives")}
      ${chk("general", "disc.close_player", "Close Disc Player on load")}
      ${chk("general", "disc.eject", "Eject disc on load")}
      ${chk("general", "pkg.delete_after", "Delete packages after install")}
      ${chk("home_screen", "show_title_ids", "Show title IDs on home screen")}
      ${chk("home_screen", "dev_panel", "Console info overlay")}
      <label class="field"><span>Cheat source</span>
        <select class="input" data-opt-value="cheats_source"><option value="0">etaHEN</option><option value="1">GoldHEN</option><option value="2">OnionHEN</option></select>
      </label>
      <label class="field"><span>Date and time source</span>
        <select class="input" data-opt-value="datetime_source"><option value="0">Network</option><option value="1">Fake date</option></select>
      </label>
      <label class="field"><span>Update date at startup</span>
        <select class="input" data-opt-value="datetime_auto"><option value="0">Off</option><option value="1">On</option></select>
      </label>
    </div>`;
  const setSelect = (name, value) => {
    const el = box.querySelector('[data-opt-value="' + name + '"]');
    if (el) el.value = String(value);
  };
  setSelect("position", posValue);
  setSelect("text_size", o.text_size);
  setSelect("cheats_source", o.cheats_source);
  setSelect("datetime_source", o.datetime && o.datetime.source);
  setSelect("datetime_auto", o.datetime && o.datetime.auto);
}

function collectHenOptions() {
  const out = { overlay: {}, temperatures: {}, position: {}, general: {}, home_screen: {}, datetime: {} };
  $$("#hen-options input[data-opt-group]").forEach((el) => {
    if (out[el.dataset.optGroup]) out[el.dataset.optGroup][el.dataset.optKey] = !!el.checked;
  });
  const posEl = $("#hen-options [data-opt-value='position']");
  if (posEl) {
    const parts = posEl.value.split("-");
    out.position = { bottom: parts[0] === "bottom", center: parts[1] === "center", right: parts[1] === "right" };
  }
  const val = (name) => {
    const el = $("#hen-options [data-opt-value='" + name + "']");
    return el ? el.value : null;
  };
  out.text_size = Number(val("text_size"));
  out.fan_target = Number(val("fan_target"));
  out.cheats_source = Number(val("cheats_source"));
  out.datetime = { source: Number(val("datetime_source")), auto: Number(val("datetime_auto")) };
  return out;
}

async function saveHenOptions() {
  if (!state.hen.loaded || !state.hen.options) return;
  const btn = $("#hen-save-options");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const res = await postJSON("/api/hen/options", collectHenOptions());
    state.hen.options = res.options || state.hen.options;
    renderHenOptions();
    toast(res.message || "nexHEN settings saved to config.ini.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

function renderHenPlugins() {
  const filesBox = $("#hen-plugins-files");
  const listBox = $("#hen-plugins-list");
  const sel = $("#hen-plugin-file");
  if (!filesBox || !listBox || !sel) return;
  if (!state.hen.plugins) {
    filesBox.innerHTML = "";
    sel.innerHTML = '<option value="">No plugin folder</option>';
    listBox.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") +
      "<div><b>Cannot read nexHEN plugins.</b><span>" + esc(state.hen.pluginsError || "plugins.ini was not found.") + "</span></div></div>";
    return;
  }
  const p = state.hen.plugins;
  const files = p.files || [];
  filesBox.innerHTML = files.length
    ? files.map((f) => `<span class="chip" title="${esc(f.path)}">${icon("file")}<span>${esc(f.name)}</span></span>`).join("")
    : '<span class="muted small">No plugin files in ' + esc(p.dir || "/data/nexHEN/plugins") + '. Put .prx, .sprx, .elf or .self files there with the Files page.</span>';
  sel.innerHTML = files.length
    ? files.map((f) => `<option value="${esc(f.path)}">${esc(f.name)}</option>`).join("")
    : '<option value="">No plugin files</option>';
  const entries = p.entries || [];
  listBox.innerHTML = entries.length ? entries.map((e, i) => `
    <div class="pl-row ${e.autoload ? "on" : ""}">
      <div class="pl-name">
        <span class="badge b-gray">${esc(e.section)}</span>
        <span class="fname">${icon("bolt")}<span class="fname-text">${esc(e.name || e.path)}</span></span>
        <small class="muted">${esc(e.path)}${e.present === false ? " - not in /data/nexHEN/plugins" : ""}</small>
      </div>
      <label class="pl-auto"><input type="checkbox" data-nexplug-auto="${i}" ${e.autoload ? "checked" : ""}><span>Autoload</span></label>
      <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-nexplug-remove="${i}" title="Remove rule">${icon("trash")}</button>
    </div>`).join("") : '<div class="empty-state">' + icon("bolt") + "<b>No plugin rules yet</b><span>Pick a plugin file above, enter DEFAULT or a title ID, then press Add rule.</span></div>";
  const addBtn = $("#hen-plugin-add");
  if (addBtn) addBtn.disabled = !files.length;
}

async function saveHenPlugins() {
  if (!state.hen.loaded || !state.hen.plugins) return;
  const btn = $("#hen-save-plugins");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const entries = (state.hen.plugins.entries || []).map((e) => ({ section: e.section, path: e.path, autoload: !!e.autoload }));
    const res = await postJSON("/api/hen/plugins/nex", { entries });
    state.hen.plugins.entries = res.entries || [];
    const fresh = await api("/api/hen/plugins/nex").catch(() => state.hen.plugins);
    state.hen.plugins = fresh;
    renderHenPlugins();
    toast("Plugin rules saved to /data/nexHEN/plugins.ini.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

function addHenPluginRule() {
  if (!state.hen.plugins) return;
  const sel = $("#hen-plugin-file");
  const path = sel ? sel.value : "";
  if (!path) {
    toast("Put a plugin file in /data/nexHEN/plugins first.", "err");
    return;
  }
  const sectionInput = $("#hen-plugin-section");
  const section = ((sectionInput && sectionInput.value) || "DEFAULT").trim().replace(/^\[|\]$/g, "") || "DEFAULT";
  if (!/^[A-Za-z0-9_]{1,40}$/.test(section)) {
    toast("Use DEFAULT or a title ID like CUSA00001.", "err");
    return;
  }
  const norm = section.toUpperCase();
  const entries = state.hen.plugins.entries || [];
  if (entries.some((e) => e.section.toUpperCase() === norm && e.path === path)) {
    toast("That rule is already in the list.", "err");
    return;
  }
  entries.push({
    section: norm, path, name: path.split("/").pop() || path,
    autoload: !!($("#hen-plugin-autoload") && $("#hen-plugin-autoload").checked), present: true,
  });
  state.hen.plugins.entries = entries;
  if (sectionInput) sectionInput.value = "";
  renderHenPlugins();
  toast("Rule added to the list. Press Save plugin rules to write plugins.ini.", "ok");
}

function renderHenServices() {
  const box = $("#hen-services");
  if (!state.hen.services.length) {
    box.innerHTML = '<div class="empty-state">' + icon("shield") + "<b>No service settings found</b><span>nexHEN's config.ini has no [services] entries that PS5-AIO-Studio knows.</span></div>";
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
  const dbg = $("#log-debug");
  if (dbg) dbg.classList.toggle("toggle-on", !!log.debug);
}

const LOG_DEBUG_RE = /(panic|trap|fault|exception|assert|debug|watchdog|timeout|error|fail|critical|crash|segv|abort)/i;

function toggleLogDebug() {
  state.logs.debug = !state.logs.debug;
  renderLogsStatus();
  renderLogs();
}

function renderLogs() {
  const log = state.logs;
  const view = $("#log-view");
  if (!view) return;
  const filter = ($("#log-filter").value || "").trim().toLowerCase();
  let lines = filter ? log.lines.filter((x) => x.text.toLowerCase().includes(filter)) : log.lines;
  if (log.debug) lines = lines.filter((x) => LOG_DEBUG_RE.test(x.text));
  $("#log-count").textContent = log.lines.length
    ? lines.length + " of " + log.lines.length + " lines" + (log.debug ? " - debug view" : "")
    : "";
  if (!lines.length) {
    let title = "No log lines yet";
    let sub = log.connected ? "Waiting for the PS5 to send kernel log lines." : (log.error || "Open this page again to reconnect.");
    if (!log.host) {
      title = "No PS5 address";
      sub = "Open Settings and enter the IP address of your console.";
    } else if (log.debug && log.lines.length) {
      title = "No debug, trap or fault lines";
      sub = "Press Debug view again to see every line, or clear the search.";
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

async function saveLogs(btn) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    const res = await postJSON("/api/klog/save", {});
    toast(res.message, "ok");
    const a = document.createElement("a");
    a.href = "/api/klog/file?name=" + encodeURIComponent(res.name);
    a.download = res.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) btn.disabled = false;
}

async function snapshotLogs(btn) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.dataset.old = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span><span>Saving snapshot...</span>';
  }
  try {
    const res = await postJSON("/api/klog/snapshot", {});
    toast(res.message, "ok");
    const a = document.createElement("a");
    a.href = "/api/klog/file?name=" + encodeURIComponent(res.name);
    a.download = res.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) {
    btn.disabled = false;
    if (btn.dataset.old) btn.innerHTML = btn.dataset.old;
  }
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
    const raw = JSON.parse(localStorage.getItem("ps5aio.fileBookmarks") || "[]");
    state.files.bookmarks = Array.isArray(raw) ? raw.filter((p) => typeof p === "string" && p.startsWith("/")) : [];
  } catch (e) {
    state.files.bookmarks = [];
  }
}

function saveBookmarks() {
  try {
    localStorage.setItem("ps5aio.fileBookmarks", JSON.stringify(state.files.bookmarks || []));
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
    } else if (data.kind === "video") {
      body.innerHTML = '<video class="preview-img" controls autoplay playsinline preload="metadata"></video>';
      body.querySelector("video").src = data.url;
    } else {
      body.innerHTML = '<div class="notice soft" style="margin:0">' + icon("file") +
        "<div><b>" + esc(data.name || "File") + "</b><span>" + esc(data.message || "No preview for this file.") + "</span></div></div>";
    }
  } catch (e) {
    body.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") +
      "<div><b>Cannot preview this file.</b><span>" + esc(e.message) + "</span></div></div>";
  }
}

async function previewHex(path) {
  const modal = $("#preview-modal");
  const title = $("#preview-title");
  const body = $("#preview-body");
  title.textContent = (path.split("/").pop() || "File") + " - hex";
  body.innerHTML = '<div class="empty-state"><span class="spinner"></span><b>Loading hex view...</b></div>';
  modal.hidden = false;
  try {
    const data = await api("/api/files/hex?path=" + encodeURIComponent(path));
    const head = '<div class="muted small" style="margin-bottom:8px">' + esc(data.name) + " - " + fmtBytes(data.size) +
      " - showing " + fmtBytes(data.length) + " from offset 0" + (data.truncated ? " (first 4 KB)" : "") + "</div>";
    body.innerHTML = head + '<pre class="term preview-text"></pre>';
    body.querySelector("pre").textContent = data.text || "(empty file)";
  } catch (e) {
    body.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") +
      "<div><b>Cannot show hex view.</b><span>" + esc(e.message) + "</span></div></div>";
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

function updateFileSelection() {
  const sel = state.files.selected;
  const bar = $("#filesel-bar");
  if (!bar) return;
  bar.hidden = sel.size === 0;
  const count = $("#filesel-count");
  if (count) count.textContent = sel.size + " selected";
  const all = $("#file-select-all");
  if (all) {
    const n = state.files.entries.length;
    all.checked = n > 0 && state.files.entries.every((e) => sel.has(e.path));
    all.indeterminate = sel.size > 0 && !all.checked;
  }
}

const ARCHIVE_EXTS_RE = /\.(zip|7z|rar)$/i;

function renderFiles() {
  const path = state.files.path;

  $("#file-path").value = path;
  $("#file-up").disabled = path === "/";
  updateBookmarkButton();
  const zipBtn = $("#file-zip");
  if (zipBtn) zipBtn.disabled = path === "/";
  const sel = state.files.selected;
  const rows = [];
  if (path !== "/") {
    rows.push(`
      <tr class="clickable" data-dir="${esc(parentPath(path))}" style="--d:0ms">
        <td class="td-check"></td><td><span class="fname dir">${icon("up")}<span class="fname-text">..</span></span></td><td></td><td></td><td></td>
      </tr>`);
  }
  state.files.entries.forEach((entry, idx) => {
    const delay = "--d:" + Math.min(idx, 20) * 30 + "ms";
    const checked = sel.has(entry.path) ? " checked" : "";
    if (entry.dir) {
      const sizeText = state.files.sizes[entry.path] || "";
      rows.push(`
        <tr class="clickable" data-dir="${esc(entry.path)}" style="${delay}">
          <td class="td-check"><input type="checkbox" data-file-pick="${esc(entry.path)}"${checked} title="Select for copy, move or delete"></td>
          <td><span class="fname dir">${icon("folder")}<span class="fname-text">${esc(entry.name)}</span></span></td>
          <td class="muted">${sizeText ? esc(sizeText) : "-"}</td>
          <td class="muted">${esc(entry.modified || "")}</td>
          <td><div class="row-actions">
            <button class="btn btn-ghost btn-icon btn-sm" type="button" data-folder-size="${esc(entry.path)}" title="Add up the folder size">${icon("server")}</button>
            <button class="btn btn-ghost btn-icon btn-sm" data-rename="${esc(entry.path)}" data-name="${esc(entry.name)}" title="Rename">${icon("edit")}</button>
            <button class="btn btn-ghost btn-icon btn-sm danger" data-del-path="${esc(entry.path)}" data-del-dir="1" title="Delete">${icon("trash")}</button>
          </div></td>
        </tr>`);
    } else {
      const href = "/api/files/download?path=" + encodeURIComponent(entry.path);
      const isArchive = ARCHIVE_EXTS_RE.test(entry.name);
      rows.push(`
        <tr style="${delay}">
          <td class="td-check"><input type="checkbox" data-file-pick="${esc(entry.path)}"${checked} title="Select for copy, move or delete"></td>
          <td><a class="fname" href="${href}">${icon("file")}<span class="fname-text">${esc(entry.name)}</span></a></td>
          <td class="muted">${fmtBytes(entry.size)}</td>
          <td class="muted">${esc(entry.modified || "")}</td>
          <td><div class="row-actions">
            ${isArchive ? `<button class="btn btn-ghost btn-icon btn-sm" type="button" data-extract="${esc(entry.path)}" title="Unpack this archive on the PS5">${icon("archive")}</button>` : ""}
            <button class="btn btn-ghost btn-icon btn-sm" type="button" data-hex="${esc(entry.path)}" title="Hex view (files up to 2 MB)">${icon("hex")}</button>
            <button class="btn btn-ghost btn-icon btn-sm" type="button" data-preview="${esc(entry.path)}" title="Preview">${icon("eye")}</button>
            <a class="btn btn-ghost btn-icon btn-sm" href="${href}" title="Download">${icon("download")}</a>
            <button class="btn btn-ghost btn-icon btn-sm" data-rename="${esc(entry.path)}" data-name="${esc(entry.name)}" title="Rename">${icon("edit")}</button>
            <button class="btn btn-ghost btn-icon btn-sm danger" data-del-path="${esc(entry.path)}" title="Delete">${icon("trash")}</button>
          </div></td>
        </tr>`);
    }
  });
  if (!rows.length) {
    rows.push('<tr><td colspan="5" class="empty-cell"><div class="empty-state">' + icon("folder") +
      "<b>This folder is empty</b><span>Upload a file or make a folder with the buttons above.</span></div></td></tr>");
  }
  $("#file-list").innerHTML = rows.join("");
  const count = state.files.entries.length;
  $("#file-count").textContent = count === 1 ? "1 item" : count + " items";
  updateFileSelection();
}

async function loadFiles(path) {
  const target = path || "/";
  const body = $("#file-list");
  state.files.selected.clear();
  $("#file-count").textContent = "";
  updateFileSelection();
  body.innerHTML = Array.from({ length: 5 }, () =>
    '<tr><td colspan="5" class="empty-cell"><div class="skeleton skeleton-row"></div></td></tr>').join("");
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
    body.innerHTML = '<tr><td colspan="5" class="empty-cell"><div class="notice soft" style="margin:0">' + icon("alert") +
      "<div><b>Cannot open this folder.</b><span>" + esc(e.message) + "</span></div></div></td></tr>";
  }
}

const UPLOAD_CHUNK = 4 * 1024 * 1024;

function newUploadId() {
  try {
    const bytes = new Uint8Array(12);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  } catch (e) {
    return (Date.now().toString(16) + Math.random().toString(16).slice(2, 14)).slice(0, 24);
  }
}

function renderUploads() {
  const box = $("#file-uploads");
  if (!box) return;
  const items = state.files.uploads || [];
  box.hidden = items.length === 0;
  if (!items.length) { box.innerHTML = ""; return; }
  box.innerHTML = items.map((u) => {
    const pct = u.total > 0 ? Math.min(100, Math.round((u.sent || 0) / u.total * 100)) : 0;
    const running = u.status === "uploading" || u.status === "waiting";
    let statusText;
    if (u.status === "done") statusText = u.message || "Uploaded.";
    else if (u.status === "error" || u.status === "retry") statusText = u.message || "Upload failed.";
    else if (u.status === "cancelled") statusText = "Cancelled.";
    else if (u.status === "waiting") statusText = "Waiting...";
    else statusText = "Uploading " + fmtBytes(u.sent || 0) + " of " + fmtBytes(u.total);
    return `<div class="upload-row upload-${esc(u.status)}">
      <div class="upload-head"><span class="fname">${icon("upload")}<span class="fname-text">${esc(u.file.name)}</span></span><span class="muted small">${esc(u.target)}${u.unpack ? " - unpack on PS5" : ""}</span></div>
      <div class="bar"><div class="bar-fill${running && u.total > 0 && u.status === "uploading" ? "" : (u.status === "done" ? "" : " indeterminate")}" style="width:${u.status === "done" ? 100 : pct}%"></div></div>
      <div class="upload-foot"><span class="muted small">${esc(statusText)}</span><span class="row-actions">
        ${u.status === "error" || u.status === "retry" ? '<button class="btn btn-soft btn-sm" type="button" data-up-retry="' + esc(u.id) + '">' + icon("refresh") + "<span>Retry</span></button>" : ""}
        ${running ? '<button class="btn btn-soft btn-sm danger" type="button" data-up-cancel="' + esc(u.id) + '">' + icon("stop") + "<span>Cancel</span></button>" : ""}
        ${!running ? '<button class="btn btn-ghost btn-icon btn-sm" type="button" data-up-dismiss="' + esc(u.id) + '" title="Remove from list">' + icon("x") + "</button>" : ""}
      </span></div>
    </div>`;
  }).join("");
}

async function sendUploadChunk(u) {
  const blob = u.file.slice(u.offset, u.offset + UPLOAD_CHUNK);
  const url = "/api/files/upload-chunk?id=" + encodeURIComponent(u.id) + "&path=" + encodeURIComponent(u.target)
    + "&offset=" + u.offset + "&total=" + u.total + "&unpack=" + (u.unpack ? "1" : "0");
  const res = await fetch(url, {
    method: "POST", headers: { "X-Studio": "1", "Content-Type": "application/octet-stream" }, body: blob,
  });
  let data = null;
  try { data = await res.json(); } catch (e) { data = null; }
  if (res.status === 409 && data && typeof data.offset === "number") {
    u.offset = data.offset;
    u.sent = data.offset;
    return;
  }
  if (!res.ok || !data || data.ok === false) {
    const err = new Error((data && data.error) || "Upload failed (HTTP " + res.status + ").");
    err.status = res.status;
    throw err;
  }
  u.offset = typeof data.offset === "number" ? data.offset : u.offset + blob.size;
  u.sent = u.offset;
  if (data.done) {
    u.status = "done";
    u.message = data.unpacked
      ? "Unpacked to " + data.path + " (" + data.files + " files)."
      : "Uploaded to " + data.path + (data.mode === "resumed" ? " (resumed)." : data.mode === "skipped" ? " (already on the PS5)." : ".");
  }
}

async function finishUpload(u) {
  const res = await postJSON("/api/files/upload-finish", { id: u.id });
  u.status = "done";
  u.message = res.unpacked
    ? "Unpacked to " + res.path + " (" + res.files + " files)."
    : "Uploaded to " + res.path + (res.mode === "resumed" ? " (resumed)." : res.mode === "skipped" ? " (already on the PS5)." : ".");
  renderUploads();
}

async function processUpload(u) {
  if (u.status === "uploading") return;
  u.status = "uploading";
  renderUploads();
  try {
    if (u.total === 0) {
      await api("/api/files/upload?path=" + encodeURIComponent(u.target), { method: "POST", body: u.file });
      u.status = "done";
      u.message = "Uploaded an empty file to " + u.target + ".";
      renderUploads();
      return;
    }
    while (u.offset < u.total) {
      if (u.cancelled) {
        u.status = "cancelled";
        try { await postJSON("/api/files/upload-cancel", { id: u.id }); } catch (e) { /* ignore */ }
        renderUploads();
        return;
      }
      await sendUploadChunk(u);
      renderUploads();
      if (u.status === "done") return;
    }
    await finishUpload(u);
  } catch (e) {
    if (u.status !== "done") {
      u.status = e.status === 404 ? "error" : "retry";
      u.message = e.message;
      renderUploads();
    }
  }
}

function cancelUpload(id) {
  const u = (state.files.uploads || []).find((x) => x.id === id);
  if (!u) return;
  if (u.status === "waiting") {
    u.status = "cancelled";
    u.cancelled = true;
    postJSON("/api/files/upload-cancel", { id: u.id }).catch(() => {});
    renderUploads();
  } else if (u.status === "uploading") {
    u.cancelled = true;
    toast("Stopping after the current chunk...", "ok");
  }
}

async function retryUpload(id) {
  const u = (state.files.uploads || []).find((x) => x.id === id);
  if (!u) return;
  u.status = "uploading";
  renderUploads();
  try {
    if (u.total > 0 && u.offset >= u.total) {
      await finishUpload(u);
      return;
    }
    const st = await api("/api/files/upload-status?id=" + encodeURIComponent(u.id));
    if (!st.exists) throw new Error("That upload is not on this PC now. Remove it and upload the file again.");
    if (st.total) u.total = st.total;
    u.offset = st.offset || 0;
    u.sent = u.offset;
    u.status = "waiting";
    await processUpload(u);
  } catch (e) {
    u.status = "error";
    u.message = e.message;
    renderUploads();
  }
}

function dismissUpload(id) {
  state.files.uploads = (state.files.uploads || []).filter((x) => x.id !== id);
  renderUploads();
}

function folderRelPath(file) {
  return String(file.webkitRelativePath || "").replace(/\\/g, "/").split("/")
    .filter((part) => part && part !== "." && part !== "..").join("/");
}

async function uploadToPs5(files, fromFolder) {
  if (!files.length) return;
  const unpackAll = !fromFolder && !!($("#file-unpack") && $("#file-unpack").checked);
  const queue = [];
  for (const file of files) {
    const rel = fromFolder ? (folderRelPath(file) || file.name) : file.name;
    const target = joinPath(state.files.path, rel);
    const item = {
      id: newUploadId(), file, target, unpack: unpackAll && ARCHIVE_EXTS_RE.test(file.name),
      total: file.size || 0, offset: 0, sent: 0, status: "waiting", message: "", cancelled: false,
    };
    state.files.uploads.push(item);
    queue.push(item);
  }
  // keep the list short: drop the oldest finished rows
  if (state.files.uploads.length > 15) {
    const done = state.files.uploads.filter((u) => u.status === "done" || u.status === "cancelled");
    const drop = new Set(done.slice(0, state.files.uploads.length - 15).map((u) => u.id));
    state.files.uploads = state.files.uploads.filter((u) => !drop.has(u.id));
  }
  renderUploads();
  for (const item of queue) {
    if (item.cancelled) continue;
    await processUpload(item);
  }
  const failed = queue.filter((u) => u.status !== "done").length;
  if (!failed) {
    toast(queue.length === 1 ? "Upload finished." : queue.length + " uploads finished.", "ok");
  } else if (failed < queue.length) {
    toast((queue.length - failed) + " of " + queue.length + " uploads finished. Press Retry for the others.", "err");
  }
  await loadFiles(state.files.path);
  refreshStatus();
}

async function fileBulk(action) {
  const paths = Array.from(state.files.selected || []);
  if (!paths.length) return;
  let dest = "";
  if (action === "move" || action === "copy") {
    dest = (prompt((action === "move" ? "Move " : "Copy ") + paths.length + " item(s) to this folder on the PS5:", state.files.path) || "").trim();
    if (!dest) return;
  }
  if (action === "delete") {
    if (!confirm("Delete " + paths.length + " item(s) from the PS5? Folders must be empty. This cannot be undone.")) return;
  }
  if (action === "copy") {
    toast("Copying through this PC. Keep the PS5 on until it finishes...", "ok");
  }
  try {
    const res = await postJSON("/api/files/bulk", { action, paths, dest });
    toast(res.message, "ok");
    state.files.selected.clear();
    await loadFiles(state.files.path);
  } catch (e) {
    toast(e.message, "err");
    if (e.data && e.data.done) await loadFiles(state.files.path);
  }
}

async function extractFile(path, btn) {
  const name = path.split("/").pop() || path;
  if (!confirm("Unpack " + name + " on the PS5? The files go into a folder with the same name next to the archive.")) return;
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    const res = await postJSON("/api/files/extract", { path });
    toast(res.message, "ok");
    await loadFiles(state.files.path);
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) btn.disabled = false;
}

async function folderSizeAction(path, btn) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    const data = await api("/api/files/size?path=" + encodeURIComponent(path));
    state.files.sizes[path] = data.sizeText + (data.truncated ? "+" : "");
    renderFiles();
    toast(path.split("/").pop() + ": " + data.files + " files, " + data.sizeText + (data.truncated ? " (stopped at 30,000 items)" : ""), "ok");
  } catch (e) {
    toast(e.message, "err");
    if (btn) btn.disabled = false;
  }
}

async function ejectDrive(btn) {
  const sel = $("#file-eject-mount");
  const mount = sel ? sel.value : "";
  if (!mount) return;
  if (!confirm("Sync and unmount " + mount + "? Close games, dumps and transfers that use this drive first.")) return;
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    const res = await postJSON("/api/files/eject", { mount });
    toast(res.message, "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) btn.disabled = false;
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
  $("#set-github-token").value = cfg.github_token || "";
  $("#set-keep-app-backup").checked = cfg.keep_app_backup !== false;
  $("#set-auto-update-apps").checked = !!cfg.auto_update_apps;
  $("#set-auto-update-app").checked = !!cfg.auto_update_app;
  $("#set-check-updates").checked = cfg.check_updates_startup !== false;
  $("#set-store-betas").checked = !!cfg.store_betas;
  loadBackups();
  loadConsoles();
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
        github_token: $("#set-github-token").value.trim(),
        keep_app_backup: $("#set-keep-app-backup").checked,
        auto_update_apps: $("#set-auto-update-apps").checked,
        auto_update_app: $("#set-auto-update-app").checked,
        check_updates_startup: $("#set-check-updates").checked,
        store_betas: $("#set-store-betas").checked,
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
        ftp_user: "anonymous", ftp_pass: "anonymous", github_token: "",
        keep_app_backup: true, auto_update_apps: false, auto_update_app: false, check_updates_startup: true, store_betas: false,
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

async function exportSettings() {
  try {
    const data = await api("/api/settings/export");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "ps5-aio-studio-settings.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    const info = $("#settings-file-info");
    if (info) info.textContent = "Settings file saved. It does not include the GitHub token.";
    toast("Settings exported.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
}

function triggerSettingsImport() {
  const input = $("#settings-import-file");
  if (!input) return;
  input.value = "";
  input.click();
}

async function importSettingsFile(file) {
  if (!file) return;
  if (file.size > 64 * 1024) {
    toast("The settings file is too large (64 KB at most).", "err");
    return;
  }
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch (e) {
    toast("That file is not JSON.", "err");
    return;
  }
  if (!data || data.kind !== "ps5-aio-studio-settings") {
    toast("That file is not a PS5-AIO-Studio settings file.", "err");
    return;
  }
  if (!confirm("Replace the settings on this PC with the file?\nYour GitHub token stays as it is.")) return;
  try {
    const cfg = await api("/api/settings/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    state.config = cfg;
    renderSideConsole();
    toast("Settings imported. Testing the connection...", "ok");
    await loadSettings();
    refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
}

function renderAppUpdateBanner(res) {
  const banner = $("#app-update-banner");
  if (!banner) return;
  const id = updateBannerId(res);
  const dismissed = !state.selfUpdating && !!id && dismissedUpdateBannerId() === id;
  const show = !!(res && res.update_available) && !dismissed;
  banner.hidden = !show;
  const install = $("#app-update-banner-install");
  updateBannerCloseState();
  if (!show) {
    if (install) install.hidden = true;
    return;
  }
  const text = $("#app-update-banner-text");
  const note = $("#app-update-banner-note");
  const can = !!(res.self_update && res.asset);
  const lead = res.rebuilt
    ? "A newer build of v" + res.latest + " is out"
    : "v" + res.latest + " is out";
  if (text) text.innerHTML = esc(lead) + (can ? " - Download and restart" : "");
  if (note) {
    const link = res.url ? ' <a href="' + esc(res.url) + '" target="_blank" rel="noopener">Open the release page</a>' : "";
    const extra = can
      ? "You have v" + esc(res.current) + ". Running jobs stop during the restart."
      : (res.self_update ? "GitHub has no .exe file for this release." : "Download the new version from the release page.");
    note.innerHTML = extra + link;
  }
  if (install) install.hidden = !can;
}

const UPDATE_BANNER_KEY = "ps5aio.updateBannerDismissed";
let updateBannerDismissed = "";

/* Which update this is: version, build type and the release file. */
function updateBannerId(res) {
  if (!res) return "";
  const asset = res.asset || {};
  const version = res.latest || res.tag || "";
  if (!version) return "";
  return [version, res.rebuilt ? "rebuilt" : "release", asset.name || "", asset.sha256 || ""].join("|");
}

function dismissedUpdateBannerId() {
  if (updateBannerDismissed) return updateBannerDismissed;
  try {
    return localStorage.getItem(UPDATE_BANNER_KEY) || "";
  } catch (e) {
    return "";
  }
}

function updateBannerCloseState() {
  const close = $("#app-update-banner-dismiss");
  if (!close) return;
  const res = state.appUpdate || {};
  const id = updateBannerId(res);
  const show = !!res.update_available && !(id && dismissedUpdateBannerId() === id);
  const running = !!state.selfUpdating;
  close.hidden = !show || running;
  close.disabled = running;
}

function dismissAppUpdateBanner() {
  if (state.selfUpdating) return;
  const res = state.appUpdate || {};
  const id = updateBannerId(res);
  if (!id) return;
  updateBannerDismissed = id;
  try {
    localStorage.setItem(UPDATE_BANNER_KEY, id);
  } catch (e) {
    /* No storage (private mode): the banner stays hidden for this view only. */
  }
  renderAppUpdateBanner(res);
}

/* After an update stops or fails: turn the buttons back on. */
function finishSelfUpdate(btn, old) {
  state.selfUpdating = false;
  const bannerBtn = $("#app-update-banner-install");
  const settingsBtn = $("#app-update-install");
  [bannerBtn, settingsBtn].forEach((b) => { if (b) b.disabled = false; });
  updateBannerCloseState();
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function checkAppUpdate(btn, opts) {
  const silent = !!(opts && opts.silent);
  if (state.selfUpdating) return null;
  if (btn && btn.disabled) return null;
  const box = $("#app-update-result");
  const install = $("#app-update-install");
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  if (box && !silent) box.textContent = "Asking GitHub Releases...";
  try {
    const res = await api("/api/app/update" + (opts && opts.refresh ? "?refresh=1" : ""));
    state.appUpdate = res;
    renderAppUpdateBanner(res);
    if (res.update_available) {
      const link = res.url ? '<a href="' + esc(res.url) + '" target="_blank" rel="noopener">Open the release page</a>' : "";
      const lead = res.rebuilt
        ? '<b>A newer build of v' + esc(res.latest) + " is out.</b> You have an older v" + esc(res.current) + " build. "
        : '<b>New version ' + esc(res.tag || res.latest) + " is out.</b> You have v" + esc(res.current) + ". ";
      const hint = res.self_update && res.asset ? "Press <b>Download and restart</b> to update this app. " : "";
      if (box) box.innerHTML = lead + hint + link;
      if (!silent) toast(res.rebuilt ? "A newer build of v" + res.latest + " is out." : "New app version " + (res.tag || res.latest) + " is out.", "ok");
    } else {
      if (box && !silent) box.textContent = "You have the newest version (v" + res.current + ").";
      if (!silent) toast("PS5-AIO-Studio is up to date (v" + res.current + ").", "ok");
    }
    if (install) install.hidden = !(res.update_available && res.asset && res.self_update);
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = old;
    }
    return res;
  } catch (e) {
    if (box && !silent) box.textContent = e.message;
    if (!silent) toast(e.message, "err");
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = old;
    }
    return null;
  }
}

async function checkAppUpdateOnStart() {
  const res = await checkAppUpdate(null, { silent: true });
  if (!res || !res.update_available) return;
  const can = !!(res.self_update && res.asset);
  const cfg = state.config || {};
  if (can && cfg.auto_update_app) {
    await startSelfUpdate(null, { auto: true });
  }
}

async function startSelfUpdate(btn, opts) {
  const auto = !!(opts && opts.auto);
  if (state.selfUpdating) return;
  if (btn && btn.disabled) return;
  if (!auto && !confirm("Download the new app next to this one, stop PS5-AIO-Studio and start the new app? Running jobs stop.")) return;
  state.selfUpdating = true;
  updateBannerCloseState();
  const box = $("#app-update-result");
  const note = $("#app-update-banner-note");
  const bannerBtn = $("#app-update-banner-install");
  const settingsBtn = $("#app-update-install");
  [bannerBtn, settingsBtn].forEach((b) => { if (b) b.disabled = true; });
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>';
  }
  const latest = (state.appUpdate && state.appUpdate.latest) || "";
  if (auto && note) note.textContent = latest ? "Updating to v" + latest + "..." : "Updating the app...";
  try {
    const res = await postJSON("/api/app/self-update", { restart: true });
    if (auto) {
      toast(latest ? "Updating the app to v" + latest + "..." : "Updating the app...", "ok");
    }
    await watchSelfUpdate(btn, old, res.job || {});
  } catch (e) {
    finishSelfUpdate(btn, old);
    if (box) box.textContent = e.message;
    if (note) note.textContent = e.message;
    toast(e.message, "err");
  }
}

async function watchSelfUpdate(btn, old, first) {
  const box = $("#app-update-result");
  const note = $("#app-update-banner-note");
  const info = state.appUpdate || {};
  const current = info.current || "";
  const latest = info.latest || "";
  // A new version number is the proof that the new app answers. A rebuilt exe of the
  // same version has no new number, so any answer after the old server stopped counts.
  const wantVersion = latest && current && latest !== current ? latest : "";
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const say = (text) => {
    if (box) box.textContent = text;
    if (note) note.textContent = text;
  };
  let job = first || {};
  let restarting = job.state === "restarting";
  let sawDown = false;
  let restartWaited = 0;
  let oldAnswered = false;
  for (let i = 0; i < 1200; i++) {
    await sleep(700);
    if (!restarting) {
      try {
        job = (await api("/api/app/self-update")).job || {};
      } catch (e) {
        // The old server stopped: the update is at the restart step.
        sawDown = true;
        job = { state: "restarting" };
      }
      if (job.state === "error") {
        const msg = job.error || job.message || "The update failed.";
        say(msg);
        toast(msg, "err");
        finishSelfUpdate(btn, old);
        return;
      }
      if (job.state === "checking" || job.state === "downloading") {
        say((job.message || "Downloading...") + (job.total ? " " + job.percent + "%" : ""));
        continue;
      }
      if (job.state === "verifying") {
        say("Checking the downloaded app...");
        continue;
      }
      if (job.state === "restarting" || job.state === "idle" || job.state === "done" || !job.state) {
        // "restarting" is the normal step. "idle" or a missing job means the old server
        // stopped and the new app answers with a fresh job. That is also a restart.
        restarting = true;
        restartWaited = 0;
        say("Restarting with the new app...");
      } else {
        continue;
      }
    }
    restartWaited += 1;
    if (restartWaited > 180) break;   // about 2 minutes for the new .exe to start
    try {
      const cfg = await api("/api/config");
      const version = (cfg && cfg.version) || "";
      const isNew = wantVersion
        ? version === wantVersion
        : (sawDown || (!!version && !!current && version !== current));
      if (isNew) {
        location.reload();
        return;
      }
      if (version && version === current) oldAnswered = true;
    } catch (e) {
      sawDown = true;   // the server is down for the restart
    }
  }
  const stuck = oldAnswered
    ? "The app answered with v" + current + " again. The update did not finish. Press Download and restart to try again."
    : "The app did not answer after the restart. Start it again from the exe or the shortcut.";
  say(stuck);
  finishSelfUpdate(btn, old);
}

async function findFtpPort() {
  const btn = $("#find-ftp-port");
  const note = $("#find-ftp-note");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  if (note) note.textContent = "Checking the FTP ports on the PS5 (2121 and 1337, and the saved port)...";
  try {
    const res = await postJSON("/api/ftp/find", {});
    if (res.found) {
      const input = $("#set-ftp-port");
      if (input) input.value = res.port;
      if (note) note.textContent = res.message + " Press Save and test to keep it.";
      toast(res.message, "ok");
    } else {
      if (note) note.textContent = res.message || "No FTP port answered.";
      toast(res.message || "No FTP port answered.", "err");
    }
  } catch (e) {
    if (note) note.textContent = e.message;
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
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
  summary.textContent = (res.title || "Test") + " of " + (res.host || "the console") + " at " + res.time + ": " + parts.join(", ") + " (" + (res.duration_ms / 1000).toFixed(1) + " s).";
  summary.className = "selftest-summary small " + (res.failed ? "has-fail" : "all-pass");
  list.innerHTML = res.results.map((r, i) => `
    <div class="selftest-row st-${esc(r.status)} pop" style="--d:${Math.min(i, 16) * 25}ms">
      <span class="st-badge">${icon(SELFTEST_ICON[r.status] || "alert")}<span>${esc(SELFTEST_LABEL[r.status] || r.status)}</span></span>
      <div class="st-text"><b>${esc(r.label)}</b><span>${esc(r.detail)}</span></div>
    </div>`).join("");
  copy.hidden = false;
}

async function runSelfTest(kind) {
  if (state.selftest.running) return;
  const safe = kind === "safe";
  state.selftest.running = true;
  const btn = $(safe ? "#selftest-safe" : "#selftest-run");
  const other = $(safe ? "#selftest-run" : "#selftest-safe");
  const old = btn.innerHTML;
  btn.disabled = true;
  if (other) other.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Testing...</span>';
  const summary = $("#selftest-summary");
  summary.textContent = safe
    ? "Running the safe write test. It adds one small test file in /data and removes it again..."
    : "Running the full test. This can take a few seconds...";
  summary.className = "selftest-summary muted small";
  $("#selftest-list").innerHTML = "";
  $("#selftest-copy").hidden = true;
  try {
    state.selftest.result = await api(safe ? "/api/selftest/write" : "/api/selftest");
    renderSelfTest();
    const res = state.selftest.result;
    let msg;
    if (res.failed) {
      msg = (safe ? "Safe write test" : "Full test") + " finished with " + res.failed + " failed check" + (res.failed === 1 ? "" : "s") + ".";
    } else if (safe) {
      msg = res.clean
        ? "Safe write test finished. The test file is removed and /data is the same as before."
        : "Safe write test finished. Check the rows below.";
    } else {
      msg = "Full test finished. All checks passed.";
    }
    toast(msg, res.failed || (safe && !res.clean) ? "err" : "ok");
  } catch (e) {
    state.selftest.result = null;
    summary.textContent = "The test could not run: " + e.message;
    summary.className = "selftest-summary small has-fail";
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
  if (other) other.disabled = false;
  state.selftest.running = false;
}

function copySelfTest() {
  const res = state.selftest.result;
  if (!res) return;
  const lines = ["PS5-AIO-Studio " + (res.title || "Full PS5 test"), "Console: " + (res.host || "not set"), "Time: " + res.time, ""];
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

async function sendHelloPayload() {
  const btn = $("#setup-hello");
  if (!btn || btn.disabled || state.selftest.helloBusy) return;
  const note = $("#setup-hello-note");
  const old = btn.innerHTML;
  state.selftest.helloBusy = true;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Sending...</span>';
  try {
    const res = await postJSON("/api/selftest/hello", {});
    const tail = (res.log || []).map((line) => String(line || "").trim()).filter(Boolean).slice(-2).join(" | ");
    const text = (res.message || "Sent hello_world.elf to the ELF loader.") + (tail ? " Last kernel log: " + tail : "");
    if (note) note.textContent = text;
    toast(res.message || "Sent hello_world.elf to the ELF loader.", "ok");
  } catch (e) {
    if (note) note.textContent = e.message;
    toast(e.message, "err");
  }
  state.selftest.helloBusy = false;
  btn.innerHTML = old;
  renderSetup();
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
    if (state.page !== "jailbreak") return;
    refreshJailHost();
    refreshElninoHost();
  }, 2500);
}

function stopJailPolling() {
  if (state.jail.timer) {
    clearInterval(state.jail.timer);
    state.jail.timer = null;
  }
  stopOneclickPoll();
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

/* one-press jailbreak: start the host tool and watch for the console */

function stopOneclickPoll() {
  if (state.jail.oneclickTimer) {
    clearTimeout(state.jail.oneclickTimer);
    state.jail.oneclickTimer = null;
  }
}

function scheduleOneclickPoll() {
  stopOneclickPoll();
  if (state.page !== "jailbreak") return;
  const d = state.jail.oneclick || {};
  if (d.running || d.waiting) state.jail.oneclickTimer = setTimeout(() => { loadOneclick(true); }, 2000);
}

async function loadOneclick(quiet) {
  try {
    state.jail.oneclick = await api("/api/autoloader/oneclick");
    state.jail.oneclickError = "";
  } catch (e) {
    if (!quiet) state.jail.oneclickError = e.message;
  }
  renderOneclick();
  scheduleOneclickPoll();
}

function renderOneclick() {
  const d = state.jail.oneclick || {};
  const ipEl = $("#oneclick-ip");
  const steps = $("#oneclick-steps");
  const preflightBox = $("#oneclick-preflight");
  const finishEl = $("#oneclick-finish");
  const note = $("#oneclick-note");
  const log = $("#oneclick-log");
  const startBtn = $("#oneclick-start");
  const stopBtn = $("#oneclick-stop");
  const running = !!d.running;
  if (ipEl) ipEl.textContent = d.lan_ip || "this PC";
  if (startBtn) startBtn.disabled = !!state.jail.oneclickBusy || running;
  if (stopBtn) stopBtn.hidden = !running;
  if (steps) {
    const list = d.steps || [];
    steps.hidden = !list.length;
    steps.innerHTML = list.map((st, i) =>
      '<li><span class="step-num">' + (st.done ? "&#10003;" : (i + 1)) + '</span><div><b>' + esc(st.text || "") +
      '</b><span>' + (st.done ? "Done." : "Waiting.") + "</span></div></li>"
    ).join("");
  }
  if (preflightBox) {
    const items = d.preflight || [];
    preflightBox.hidden = !items.length;
    preflightBox.innerHTML = items.map((it) =>
      '<li style="display:flex;gap:6px;align-items:baseline;margin:2px 0"><span style="color:' + (it.ok ? "#a9f3d8" : "#ffb4a8") + '">' +
      (it.ok ? "&#10003;" : "&#10007;") + '</span><span><b>' + esc(it.label || "") + '</b>' +
      (it.detail ? ' <span class="muted small">' + esc(it.detail) + '</span>' : "") + '</span></li>'
    ).join("");
  }
  if (finishEl) {
    const showFinish = !!d.called_in && !!d.finish_message;
    finishEl.hidden = !showFinish;
    if (showFinish) {
      finishEl.className = "notice soft";
      finishEl.innerHTML = icon(d.console_ready ? "check" : "clock") + "<div><b>" +
        (d.console_ready ? "Jailbreak finished" : "Jailbreak chain") + "</b><span>" +
        esc(d.finish_message) + "</span></div>";
    } else {
      finishEl.innerHTML = "";
    }
  }
  if (note) {
    const err = state.jail.oneclickError;
    note.hidden = false;
    if (err) {
      note.className = "notice err";
      note.innerHTML = icon("alert") + "<div><b>One-press jailbreak</b><span>" + esc(err) + "</span></div>";
    } else if (d.called_in) {
      note.className = "notice soft";
      note.innerHTML = icon("check") + '<div><b style="color:#a9f3d8">Your PS5 called in.</b><span>The jailbreak chain is starting on the TV. Keep the PS5 on User\'s Guide until it finishes.</span></div>';
    } else if (d.message) {
      note.className = "notice soft";
      note.innerHTML = icon("unlock") + "<div><b>One-press jailbreak</b><span>" + esc(d.message) + "</span></div>";
    } else {
      note.hidden = true;
      note.innerHTML = "";
    }
  }
  if (log) {
    const text = d.log || "";
    log.hidden = !text;
    log.textContent = text;
    if (text) log.scrollTop = log.scrollHeight;
  }
}

async function startOneclick() {
  if (state.jail.oneclickBusy) return;
  const btn = $("#oneclick-start");
  if (btn && btn.disabled) return;
  state.jail.oneclickBusy = true;
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>';
  }
  try {
    state.jail.oneclick = await postJSON("/api/autoloader/oneclick", {});
    state.jail.oneclickError = "";
    const d = state.jail.oneclick || {};
    if (d.running) {
      toast("Host tool started. Waiting for your PS5.", "ok");
    } else {
      toast(d.message || "The host tool did not stay running. Read the log.", "err");
    }
  } catch (e) {
    state.jail.oneclickError = e.message;
    toast(e.message, "err");
  }
  state.jail.oneclickBusy = false;
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
  renderOneclick();
  scheduleOneclickPoll();
}

async function stopOneclick() {
  try {
    await api("/api/autoloader/host/stop", { method: "POST" });
    toast("Host tool stopped.", "ok");
    stopOneclickPoll();
    await loadOneclick(true);
    await refreshJailHost();
  } catch (e) {
    toast(e.message, "err");
  }
  renderOneclick();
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
  await loadOneclick(true);
  await loadElnino();
  await loadFirmware();
  await loadAutoPackage();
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

async function loadAutoUsbDrives() {
  const sel = $("#auto-usb-mount");
  if (!sel) return;
  const old = sel.value;
  sel.innerHTML = '<option value="">Looking for USB drives...</option>';
  try {
    const data = await api("/api/usb/drives");
    const drives = data.drives || [];
    sel.innerHTML = drives.length
      ? drives.map((d) => `<option value="${esc(d.mount)}">${esc(d.name)}${d.space_known ? " - " + fmtBytes(d.free) + " free" : ""}</option>`).join("")
      : '<option value="">No USB drive seen</option>';
    if (drives.some((d) => d.mount === old)) sel.value = old;
  } catch (e) {
    sel.innerHTML = '<option value="">' + esc(e.message) + "</option>";
  }
}

function updateAutoDest() {
  const dest = ($("#auto-dest") && $("#auto-dest").value) || "ps5";
  const sel = $("#auto-usb-mount");
  const btn = $("#auto-save");
  if (sel) sel.hidden = dest !== "usb";
  if (btn) {
    const span = btn.querySelector("span");
    if (span) span.textContent = dest === "usb" ? "Save autoload.txt to USB" : "Save autoload.txt to PS5";
  }
  if (dest === "usb") loadAutoUsbDrives();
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
  const dest = ($("#auto-dest") && $("#auto-dest").value) || "ps5";
  const mount = ($("#auto-usb-mount") && $("#auto-usb-mount").value) || "";
  if (dest === "usb" && !mount) {
    toast("No USB drive is selected. Plug in a drive and pick it in the USB list.", "err");
    return;
  }
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const entries = (state.jail.entries || []).map((e) => ({ name: e.name, wait: Number(e.wait) || 0 }));
    const body = dest === "usb" ? { entries, destination: "usb", mount } : { entries };
    const res = await api("/api/autoloader/autoload", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    toast(res.message || "autoload.txt saved.", "ok");
    await loadAutoload();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- firmware detect (jailbreak picker) ---------- */

async function loadFirmware() {
  state.jail.fwError = "";
  try {
    state.jail.fw = await api("/api/firmware");
  } catch (e) {
    state.jail.fw = null;
    state.jail.fwError = e.message;
  }
  renderFirmware();
}

function renderFirmware() {
  const tag = $("#fw-tag");
  const box = $("#fw-info");
  if (!tag || !box) return;
  if (state.jail.fwError) {
    tag.textContent = "Not detected";
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>The firmware version was not read.</b><span>" + esc(state.jail.fwError) + "</span></div></div>";
    return;
  }
  const fw = state.jail.fw;
  if (!fw) {
    tag.textContent = "Checking...";
    box.innerHTML = "";
    return;
  }
  const jb = fw.jailbreak || {};
  const cls = jb.id === "elnino" ? "b-amber" : (jb.id === "webkit" || jb.id === "webkit-pinky") ? "b-green" : "b-gray";
  tag.textContent = "Firmware " + fw.version;
  const parts = [
    fw.model ? "<span><b>Model:</b> " + esc(fw.model) + "</span>" : "",
    fw.serial ? "<span><b>S/N:</b> " + esc(fw.serial) + "</span>" : "",
    "<span><b>Source:</b> " + esc(fw.source || "-") + "</span>",
  ].join("");
  const layers = [
    jb.chain ? '<span class="badge b-gray">Chain: ' + esc(jb.chain) + "</span>" : "",
    jb.kstuff ? '<span class="badge b-gray">kstuff: ' + esc(jb.kstuff) + "</span>" : "",
    jb.hen ? '<span class="badge b-gray">HEN: ' + esc(jb.hen) + "</span>" : "",
  ].join("");
  const link = (url) => (url ? ' <a href="' + esc(url) + '" target="_blank" rel="noopener">Open</a>' : "");
  const tools = (jb.tools || []).length
    ? '<div class="hint-list" style="margin-top:8px">' + jb.tools.map((t) =>
        "<div><b>" + esc(t.name) + (t.version ? " " + esc(t.version) : "") + ":</b> " + esc(t.note || "") + link(t.url) + "</div>"
      ).join("") + "</div>"
    : "";
  const options = (jb.options || []).length
    ? '<div class="muted small" style="margin-top:8px">' + jb.options.map((o) =>
        "<b>Other way: " + esc(o.name) + ".</b> " + esc(o.note || "") + link(o.url)
      ).join("<br>") + "</div>"
    : "";
  box.innerHTML =
    '<div class="chips" style="margin-bottom:8px">' +
      '<span class="badge b-cyan">Firmware ' + esc(fw.version) + (fw.full ? " (" + esc(fw.full) + ")" : "") + "</span>" +
      '<span class="badge ' + cls + '">' + icon("unlock") + " " + esc(jb.name || "Jailbreak unknown") + "</span>" +
    "</div>" +
    '<div class="jail-meta">' + parts + "</div>" +
    (layers ? '<div class="chips" style="margin-top:8px">' + layers + "</div>" : "") +
    '<div class="notice soft" style="margin-top:10px">' + icon("unlock") + "<div><b>" + esc(jb.name || "") + "</b><span>" + esc(jb.note || "") + "</span></div></div>" +
    tools + options +
    ((fw.notes || []).length ? '<div class="muted small" style="margin-top:8px">' + fw.notes.map(esc).join("<br>") + "</div>" : "");
}

async function refreshFirmware(btn) {
  if (btn && btn.disabled) return;
  const old = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Reading...</span>'; }
  await loadFirmware();
  if (state.jail.fwError) toast(state.jail.fwError, "err");
  else if (state.jail.fw) toast("PS5 firmware: " + state.jail.fw.version + " (" + ((state.jail.fw.jailbreak && state.jail.fw.jailbreak.name) || "jailbreak unknown") + ").", "ok");
  if (btn) { btn.disabled = false; btn.innerHTML = old; }
}

/* ---------- autoload package ---------- */

async function loadAutoPackage() {
  state.jail.pkgError = "";
  if (!(state.config && state.config.host)) {
    state.jail.pkg = null;
    renderAutoPackage();
    return;
  }
  try {
    state.jail.pkg = await api("/api/autoloader/package");
  } catch (e) {
    state.jail.pkg = null;
    state.jail.pkgError = e.message;
  }
  renderAutoPackage();
}

function renderAutoPackage() {
  const list = $("#auto-pkg-list");
  const toggle = $("#auto-pkg-toggle");
  const note = $("#auto-pkg-note");
  const btn = $("#auto-pkg-save");
  if (!list || !toggle) return;
  const pkg = state.jail.pkg;
  toggle.disabled = !!state.jail.pkgBusy;
  if (!pkg) {
    list.innerHTML = "";
    if (note) note.textContent = state.jail.pkgError || (state.config && state.config.host ? "" : "Set the PS5 address in Settings to see the package payloads.");
    if (btn) btn.disabled = true;
    return;
  }
  toggle.checked = !!pkg.enabled;
  const entries = pkg.entries || [];
  list.innerHTML = entries.length
    ? entries.map((e) => '<span class="badge ' + (e.role === "nexHEN" ? "b-green" : "b-gray") + '" title="' + esc(e.role + " from " + (e.where === "ps5" ? "/data/nexHEN/payloads" : "your library")) + '">' + esc(e.name) + (e.wait ? " !" + e.wait : "") + "</span>").join("")
    : '<span class="muted small">No nexHEN, Payload Manager or server payloads were found in /data/nexHEN/payloads or your library.</span>';
  if (note) {
    note.textContent = pkg.enabled
      ? "On: Save writes autoload.txt with " + entries.length + " payload(s) in this order."
      : "Off: autoload.txt is removed, so the autoloader starts Payload Manager instead.";
  }
  if (btn) {
    btn.disabled = !!state.jail.pkgBusy || !pkg.enabled || !entries.length;
    btn.hidden = !pkg.enabled;
  }
}

async function saveAutoPackage() {
  if (state.jail.pkgBusy) return;
  const btn = $("#auto-pkg-save");
  const old = btn ? btn.innerHTML : "";
  state.jail.pkgBusy = true;
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>'; }
  renderAutoPackage();
  try {
    const res = await postJSON("/api/autoloader/package", { enabled: true });
    toast(res.message || "Autoload package saved.", "ok");
    await loadAutoPackage();
    await loadAutoload();
  } catch (e) {
    toast(e.message, "err");
  }
  state.jail.pkgBusy = false;
  if (btn) btn.innerHTML = old;
  renderAutoPackage();
}

async function setAutoPackage(enabled) {
  if (state.jail.pkgBusy) return;
  state.jail.pkgBusy = true;
  renderAutoPackage();
  try {
    const res = await postJSON("/api/autoloader/package", { enabled: !!enabled });
    state.config = Object.assign({}, state.config || {}, { autoload_package: !!enabled });
    toast(res.message || (enabled ? "Autoload package is on. Press Save autoload package." : "Autoload package is off."), "ok");
    await loadAutoPackage();
    await loadAutoload();
  } catch (e) {
    toast(e.message, "err");
    await loadAutoPackage();
  }
  state.jail.pkgBusy = false;
  renderAutoPackage();
}

/* ---------- elnino (higher firmware jailbreak) ---------- */

async function loadElnino() {
  state.jail.elninoError = "";
  try {
    state.jail.elnino = await api("/api/elnino/info");
  } catch (e) {
    state.jail.elnino = null;
    state.jail.elninoError = e.message;
  }
  try {
    state.jail.elninoHost = await api("/api/elnino/host");
  } catch (e) {
    state.jail.elninoHost = null;
  }
  renderElnino();
}

async function refreshElninoHost() {
  try {
    state.jail.elninoHost = await api("/api/elnino/host");
  } catch (e) {
    return;
  }
  renderElnino();
}

function renderElnino() {
  const tag = $("#elnino-tag");
  const infoBox = $("#elnino-info");
  const status = $("#elnino-host-status");
  const log = $("#elnino-host-log");
  const ipEl = $("#elnino-host-ip");
  const dlBtn = $("#elnino-download");
  const startBtn = $("#elnino-host-start");
  const stopBtn = $("#elnino-host-stop");
  if (!tag || !infoBox || !status) return;
  const info = state.jail.elnino;
  const host = state.jail.elninoHost || {};
  if (state.jail.elninoError) {
    tag.textContent = "Check failed";
    infoBox.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot read the ElNino tools state.</b><span>" + esc(state.jail.elninoError) + "</span></div></div>";
  } else if (!info) {
    tag.textContent = "Checking...";
    infoBox.innerHTML = "";
  } else {
    tag.textContent = info.downloaded ? "Tools saved" : "Not downloaded";
    const fw = (info.supported || []).map((v) => '<span class="badge b-gray">' + esc(v) + "</span>").join(" ");
    infoBox.innerHTML =
      '<div class="jail-meta">' +
        "<span><b>Firmware:</b> " + fw + "</span>" +
        "<span><b>Tools:</b> " + (info.downloaded ? esc(info.dir) + " (" + fmtBytes(info.size || 0) + ")" : "not saved on this PC yet") + "</span>" +
        '<span><a href="' + esc(info.page || "https://breadjs.github.io/elnino/") + '" target="_blank" rel="noopener">ElNino page on GitHub</a></span>' +
      "</div>";
  }
  const ip = host.lan_ip || "this PC";
  if (ipEl) ipEl.textContent = ip;
  if (host.running) {
    status.className = "notice soft";
    status.innerHTML = icon("check") + "<div><b>ElNino host is running.</b><span>Set the PS5 Primary DNS to <code>" + esc(ip) + "</code>, leave Secondary DNS empty, then open Settings &rarr; User's Guide on the PS5. Keep this PC on.</span></div>";
  } else if (host.downloaded) {
    status.className = "notice soft";
    status.innerHTML = icon("unlock") + "<div><b>ElNino tools are saved.</b><span>Press Start ElNino host. It serves the ElNino page to the PS5 at <code>" + esc(ip) + "</code>. Ports 53 and 443 can need administrator rights.</span></div>";
  } else {
    status.className = "notice soft";
    status.innerHTML = icon("unlock") + "<div><b>No ElNino tools saved yet.</b><span>Press Get ElNino tools to download them from GitHub. Or use the public DNS 45.56.67.85 below.</span></div>";
  }
  if (log) {
    const text = host.log || "";
    log.hidden = !text;
    log.textContent = text;
    if (text) log.scrollTop = log.scrollHeight;
  }
  if (dlBtn) dlBtn.disabled = !!host.running;
  if (startBtn) startBtn.disabled = !host.downloaded || !!host.running;
  if (stopBtn) stopBtn.hidden = !host.running;
}

async function elninoDownload() {
  const btn = $("#elnino-download");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Downloading...</span>';
  try {
    const res = await api("/api/elnino/download", { method: "POST" });
    toast(res.message || "ElNino tools saved.", "ok");
    await loadElnino();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function elninoHostAction(action) {
  const btn = action === "start" ? $("#elnino-host-start") : $("#elnino-host-stop");
  if (!btn || btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
  try {
    state.jail.elninoHost = await api("/api/elnino/host/" + action, { method: "POST" });
    toast(action === "start" ? "ElNino host started." : "ElNino host stopped.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
  renderElnino();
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
  const all = state.guides.items || [];
  const pinnedCount = all.filter((i) => i.favorite).length;
  const cats = ["All", ...Array.from(new Set(all.map((i) => i.category || "Other")))];
  const catButtons = cats.map((c) =>
    `<button class="chip ${!state.guides.pinned && state.guides.cat === c ? "active" : ""}" data-guide-cat="${esc(c)}">${esc(c)}</button>`).join("");
  $("#guides-cats").innerHTML = `<button class="chip ${state.guides.pinned ? "active" : ""}" data-guide-pinned="1" title="Guides pinned on this PC">Pinned${pinnedCount ? " (" + pinnedCount + ")" : ""}</button>` + catButtons;
}

function renderGuides() {
  const grid = $("#guides-grid");
  const q = (state.guides.q || "").trim().toLowerCase();
  const cat = state.guides.cat || "All";
  const pinnedOnly = !!state.guides.pinned;
  const all = state.guides.items || [];
  const pinnedCount = all.filter((i) => i.favorite).length;
  const items = all.filter((i) => {
    if (pinnedOnly && !i.favorite) return false;
    if (!pinnedOnly && cat !== "All" && (i.category || "Other") !== cat) return false;
    if (!q) return true;
    return (i.name + " " + (i.author || "") + " " + (i.category || "") + " " + (i.description || "") + " " + (i.how || "")).toLowerCase().includes(q);
  }).sort((a, b) => Number(!!b.favorite) - Number(!!a.favorite));
  $("#guides-count").textContent = items.length + " of " + all.length + " entries" + (pinnedCount ? " \u00b7 " + pinnedCount + " pinned" : "");
  if (!items.length) {
    const pinHint = pinnedOnly
      ? '<div class="empty-state">' + icon("star") + "<b>No pinned guides yet</b><span>Press the star on a guide card to pin it on this PC.</span></div>"
      : '<div class="empty-state">' + icon("search") + "<b>Nothing matches</b><span>Try another search or category.</span></div>";
    grid.innerHTML = pinHint;
    return;
  }
  const checkResults = (state.guides.check && state.guides.check.results) || {};
  grid.innerHTML = items.map((i, idx) => {
    const chk = checkResults[i.url];
    const linkBadge = chk
      ? `<span class="badge ${chk.state === "ok" ? "b-green" : (chk.state === "blocked" ? "b-amber" : "b-red")}" title="${esc(chk.error || ("HTTP " + chk.status))}">${chk.state === "ok" ? "Link OK" : (chk.state === "blocked" ? "Link blocked" : "Link broken")}</span>`
      : "";
    return `
    <article class="card guide-card pop${i.favorite ? " pinned" : ""}" style="--d:${Math.min(idx, 10) * 40}ms">
      <div class="guide-top">
        <div class="guide-title">
          <h3>${esc(i.name)}</h3>
          <span class="muted small">${esc(i.author || "")}</span>
        </div>
        <div class="guide-badges">
          <span class="badge ${guideClass(i.category)}">${esc(i.category || "Other")}</span>
          ${linkBadge}
        </div>
      </div>
      <p class="guide-desc">${esc(i.description || "")}</p>
      <div class="guide-how"><b>How to get it</b><span>${esc(i.how || "")}</span></div>
      <div class="guide-actions">
        <a class="btn btn-soft btn-sm" href="${esc(i.url)}" target="_blank" rel="noopener">${icon("link")}<span>Open page</span></a>
        ${i.store ? `<button class="btn btn-soft btn-sm" type="button" data-goto-store="${esc(i.store)}">${icon("store")}<span>Open in Store</span></button>` : ""}
        <button class="btn btn-ghost btn-icon btn-sm ${i.favorite ? "toggle-on" : ""}" type="button" data-guide-pin="${esc(i.id)}" data-pin="${i.favorite ? "1" : "0"}" title="${i.favorite ? "Unpin this guide" : "Pin this guide"}">${icon("star")}</button>
        <button class="btn btn-ghost btn-icon btn-sm" type="button" data-copy-link="${esc(i.url)}" title="Copy link">${icon("file")}</button>
      </div>
    </article>`;
  }).join("");
}

async function toggleGuidePin(btn) {
  const id = btn.dataset.guidePin;
  const item = (state.guides.items || []).find((i) => i.id === id);
  if (!item || btn.disabled) return;
  const next = !item.favorite;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/resources/favorite", { id, favorite: next });
    item.favorite = !!res.favorite;
    toast(res.favorite ? item.name + " is pinned." : item.name + " is no longer pinned.", "ok");
    renderGuideCats();
    renderGuides();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

async function checkGuideLinks() {
  const btn = $("#guides-check");
  const info = $("#guides-check-info");
  const check = state.guides.check;
  if (check.loading) return;
  check.loading = true;
  check.error = "";
  if (btn) {
    btn.disabled = true;
    btn.dataset.old = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span><span>Checking links...</span>';
  }
  if (info) info.textContent = "Checking guide links from this PC...";
  try {
    const data = await api("/api/resources/check");
    check.results = data.results || {};
    const c = data.counts || {};
    const summary = (c.ok || 0) + " OK, " + (c.blocked || 0) + " blocked, " + (c.broken || 0) + " broken";
    if (info) info.textContent = summary + (data.time ? " \u00b7 " + data.time : "");
    toast("Checked " + data.checked + " guide links: " + summary + ".", c.broken ? "err" : "ok");
  } catch (e) {
    check.error = e.message;
    if (info) info.textContent = "Link check failed: " + e.message;
    toast(e.message, "err");
  }
  check.loading = false;
  if (btn) {
    btn.disabled = false;
    if (btn.dataset.old) btn.innerHTML = btn.dataset.old;
  }
  renderGuides();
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

/* ---------- DLC from folder dumps (dlc_emu) ---------- */

async function loadDlcemu() {
  const d = state.dlc;
  d.error = "";
  try {
    d.data = await api("/api/dlcemu");
  } catch (e) {
    d.error = e.message;
  }
  if (d.game && !dlcemuPcGroup(d.game)) d.game = "";
  if (d.remote && !dlcemuRemoteGroup(d.remote)) d.remote = "";
  renderDlcemu();
}

function dlcemuPcGroup(folder) {
  const groups = (state.dlc.data && state.dlc.data.groups) || [];
  return groups.find((g) => g.source === "pc" && g.gameFolder === folder) || null;
}

function dlcemuRemoteGroup(path) {
  const groups = (state.dlc.data && state.dlc.data.groups) || [];
  return groups.find((g) => g.source === "ps5" && g.path === path) || null;
}

function renderDlcemu() {
  const pc = $("#dlcemu-pc");
  const remote = $("#dlcemu-remote");
  const dlcBox = $("#dlcemu-dlcs");
  const note = $("#dlcemu-note");
  const result = $("#dlcemu-result");
  const prepBtn = $("#dlcemu-prepare");
  const sendBtn = $("#dlcemu-send");
  if (!pc || !dlcBox) return;
  const d = state.dlc;
  const data = d.data;
  if (d.error) {
    note.textContent = "";
    pc.innerHTML = '<option value="">PC dumps not read</option>';
    if (remote) remote.innerHTML = '<option value="">Game folders on the PS5 not read</option>';
    dlcBox.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot read dump folders.</b><span>" + esc(d.error) + "</span></div></div>";
    if (prepBtn) prepBtn.disabled = true;
    if (sendBtn) sendBtn.disabled = true;
    return;
  }
  if (!data) {
    note.textContent = "Reading dump folders...";
    return;
  }
  const groups = data.groups || [];
  const pcGroups = groups.filter((g) => g.source === "pc");
  const ps5Groups = groups.filter((g) => g.source === "ps5");
  pc.innerHTML = '<option value="">' + (pcGroups.length ? "Pick a game dump on this PC" : "No DLC in the PC dumps") + "</option>" +
    pcGroups.map((g) => `<option value="${esc(g.gameFolder)}" ${g.gameFolder === d.game ? "selected" : ""}>${esc(g.title || g.titleId || g.gameFolder)} (${esc(g.titleId || "")}, ${(g.dlcs || []).length} DLC)</option>`).join("");
  if (remote) {
    remote.innerHTML = '<option value="">' + (ps5Groups.length ? "Pick the game folder on the PS5" : "No game folder with DLC on the PS5") + "</option>" +
      ps5Groups.map((g) => `<option value="${esc(g.path)}" ${g.path === d.remote ? "selected" : ""}>${esc(g.gameFolder)} - ${esc(g.path)}</option>`).join("");
  }
  const lines = [];
  if ((data.errors || []).length) lines.push(data.errors.join(" "));
  if (!pcGroups.length) lines.push("No PC dump in data/dumps has DLC folders yet. Save a game dump and its DLC to this PC first.");
  if (!ps5Groups.length) lines.push("No game folder on the PS5 has DLC dump folders. Look for the game folder under /data/homebrew or /mnt/usbN/homebrew.");
  note.textContent = lines.join(" ");
  const grp = d.game ? dlcemuPcGroup(d.game) : null;
  if (result) result.innerHTML = d.result || "Pick a game dump on this PC to see its DLC folders.";
  if (!grp) {
    dlcBox.innerHTML = "";
    if (prepBtn) prepBtn.disabled = true;
    if (sendBtn) sendBtn.disabled = true;
    return;
  }
  dlcBox.innerHTML = (grp.dlcs || []).map((x) => {
    const idBadge = x.missingId
      ? '<span class="badge b-amber">Content ID missing</span>'
      : '<span class="badge b-green">' + esc(x.contentId || "") + "</span>";
    return `<div class="games-row"><div class="games-ico">${icon("archive")}</div><div class="games-row-text"><div class="games-row-title"><b>${esc(x.folder)}</b>${idBadge}</div><div class="games-row-sub muted small">${esc(x.folder)} - ${esc(x.kind || "")}${x.bytes ? " - " + esc(fmtBytes(x.bytes)) : ""}${x.missingId ? " - has no Content ID, so it is left out" : ""}</div></div></div>`;
  }).join("");
  if (prepBtn) prepBtn.disabled = !(grp.dlcs || []).some((x) => !x.missingId && x.hasFiles) || !!d.busy;
  if (sendBtn) sendBtn.disabled = !(d.job && d.job.token) || !d.remote || !!d.busy;
}

async function prepareDlcemu(btn) {
  const d = state.dlc;
  const grp = d.game ? dlcemuPcGroup(d.game) : null;
  if (!grp) { toast("Pick a game dump on this PC first.", "err"); return; }
  if (d.busy) return;
  d.busy = true;
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Preparing...</span>'; }
  try {
    const res = await postJSON("/api/dlcemu/prepare", { game: d.game });
    d.job = res;
    const list = (res.dlcs || []).map((x) => esc(x.contentId) + " -> " + esc(x.mountPoint)).join(", ");
    d.result = '<div class="notice soft" style="margin:0">' + icon("archive") + "<div><b>Prepared " + (res.fileCount || 0) + " files (" + esc(fmtBytes(res.bytes || 0)) + ") for " + esc(res.title || res.titleId || d.game) + ".</b><span>" +
      (res.dlcs || []).length + " DLC(s): " + list +
      ((res.skipped || []).length ? " Skipped: " + esc(res.skipped.join(", ")) + "." : "") +
      " Now pick the game folder on the PS5 and press Send to PS5. Nothing was written to the PS5 yet.</span></div></div>";
    toast("DLC setup prepared for " + (res.title || d.game) + ".", "ok");
  } catch (e) {
    d.job = null;
    d.result = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Prepare did not run.</b><span>" + esc(e.message) + "</span></div></div>";
    toast(e.message, "err");
  }
  d.busy = false;
  if (btn && document.body.contains(btn)) btn.innerHTML = icon("check") + "<span>Prepare</span>";
  renderDlcemu();
}

async function sendDlcemu(btn) {
  const d = state.dlc;
  if (!d.job || !d.job.token || !d.remote || d.busy) return;
  if (!confirm("Send the dlc_emu files to " + d.remote + " on the PS5?\nThe DLC files go to addcontN folders inside the game folder, plus dlc_emu.ini and fakelib modules. Old files with the same name are saved on this PC first; every file is checked by size and SHA-256.")) return;
  d.busy = true;
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Sending...</span>'; }
  try {
    const res = await postJSON("/api/dlcemu/send", { token: d.job.token, remote: d.remote });
    d.result = '<div class="notice ok" style="margin:0">' + icon("check") + "<div><b>" + esc(res.message || "DLC setup sent.") + "</b><span>" +
      ((res.nextSteps || []).map(esc).join(" ")) + " Uploaded " + (res.uploadedCount || 0) + " file(s)" + (res.skipped ? ", skipped " + res.skipped + " already there" : "") + ".</span></div></div>";
    toast(res.message || "DLC setup sent to the PS5.", "ok");
  } catch (e) {
    d.result = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Send did not finish.</b><span>" + esc(e.message) + " The old files on the PS5 were put back when a check failed.</span></div></div>";
    toast(e.message, "err");
  }
  d.busy = false;
  if (btn && document.body.contains(btn)) btn.innerHTML = icon("upload") + "<span>Send to PS5</span>";
  renderDlcemu();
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
    let res = null;
    g.copyLock = true;
    try {
      res = await api("/api/games/copy");
      gamesApplyCopy(res);
      finished = !(res.copy && res.copy.active);
    } catch (e) {
      /* try again on the next tick */
    }
    g.copyLock = false;
    if (finished && res && res.copy && res.copy.state === "done" && g.restore) g.restore = null;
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
    const total = Number(copy.totalBytes || 0), done = Number(copy.copiedBytes != null ? copy.copiedBytes : (copy.doneBytes || 0));
    const pct = copy.percent != null ? Math.max(0, Math.min(100, Number(copy.percent) || 0)) : (total > 0 ? Math.max(0, Math.min(100, done / total * 100)) : 0);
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
        <div class="progress-line"><span>${total > 0 ? fmtBytes(done) + " / " + fmtBytes(total) + (copy.totalFiles ? " &middot; " + (copy.doneFiles != null ? copy.doneFiles : copy.filesDone) + " / " + copy.totalFiles + " files" : "") : (indet ? readingText : "")}</span><span class="progress-pct">${indet ? "" : Math.round(pct) + "%"}</span></div>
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
  const pcs = d.pcDumps || [];
  const canQueue = !!dum.canLaunch;
  const discOut = titles.some((t) => t.media === "disc" && t.discIn === false);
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
    if (pcs.some((x) => x.valid !== false && (x.titleId === t.titleId || String(x.folder || "").startsWith(t.titleId)))) {
      badges.push('<span class="badge b-green" title="A dump of this title is saved on this PC in data/dumps.">On PC</span>');
    }
    const dlcList = Array.isArray(t.addcontList) ? t.addcontList : [];
    const canDlc = t.isRunning && dlcList.length > 0 && !mounted && !t.installing;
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
          ${canDlc ? `<button class="btn btn-soft btn-sm" type="button" data-game-dlc="${esc(t.titleId)}"${dumperBusy || !g.target ? " disabled" : ""} title="Dump only the DLC folders of this running game">${icon("archive")}<span>DLC (${dlcList.length})</span></button>` : ""}
          <button class="btn btn-primary btn-sm" type="button" data-game-dump="${esc(t.titleId)}"${why ? ' disabled title="' + esc(why) + '"' : ""}>${icon("play")}<span>Dump</span></button>
        </div>
      </div>`;
  }).join("");
  const sig = JSON.stringify([
    dum.online, dum.canLaunch, dum.needsCode, dumperBusy, g.target, Array.from(g.selected).sort(), g.replace,
    titles.map((t) => [t.titleId, t.title, t.version, t.isRunning, t.installing, t.installed, t.media, t.discIn, t.addcont, t.addcontList, t.hasIcon, t.mountedFrom]),
    dumps.map((x) => [x.folder, x.titleId, x.state]).sort(),
    pcs.map((x) => [x.folder, x.titleId, x.valid]),
  ]);
  const note = discOut
    ? '<div class="games-disc-note">' + icon("disc") + "<span>Insert the game disc for titles marked <b>Disc out</b> before you dump them. Digital titles do not need a disc.</span></div>"
    : "";
  gamesSetBlock(el, sig, note + rows);
}

function renderDiscGuide(d) {
  const el = $("#disc-guide-live");
  if (!el) return;
  const dum = d.dumper || {};
  const titles = d.titles || [];
  if (!d.host) {
    el.textContent = "Set the PS5 address in Settings to see your disc titles.";
    return;
  }
  if (!dum.online) {
    el.textContent = "Start the App Dumper to see your disc titles and whether each disc is in the drive.";
    return;
  }
  const discs = titles.filter((t) => t.media === "disc");
  if (!discs.length) {
    el.textContent = "The App Dumper found no disc titles on the PS5 now. Insert a disc, install the game, then press Refresh above.";
    return;
  }
  const out = discs.filter((t) => t.discIn === false);
  const ready = discs.filter((t) => t.discIn !== false);
  let text = "App Dumper: " + discs.length + " disc title" + (discs.length === 1 ? "" : "s") + " found.";
  if (out.length) {
    text += " " + out.length + " waits for its disc: " + out.slice(0, 3).map((t) => t.title || t.titleId).join(", ") + (out.length > 3 ? " and more" : "") + ".";
  }
  if (ready.length) {
    text += " Disc in the drive for: " + ready.slice(0, 3).map((t) => t.title || t.titleId).join(", ") + (ready.length > 3 ? " and more" : "") + ".";
  }
  if (out.length && !ready.length) {
    text += " If the disc is in the drive and the title still shows Disc out, the drive is not reading it. Read the disc drive notes above.";
  }
  el.textContent = text;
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
    const compareBtn = '<button class="btn btn-soft btn-sm" type="button" data-game-compare="' + esc(openFolder) + '" title="Compare this folder with its copy on the PS5 file by file by SHA-256.">' + icon("shield") + "<span>Compare</span></button>";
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
          <button class="btn btn-soft btn-sm" type="button" data-game-compare="${esc(x.folder)}" title="Compare this folder with its copy on the PS5 file by file by SHA-256.">${icon("shield")}<span>Compare</span></button>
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
            ${compareBtn}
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
      body += '<span class="games-dest-note">The App Dumper is off, so the free space on the PS5 is not known and is not checked, and the game files stay plain ELF files. Start the App Dumper before the copy to see free space and turn the game files into FSELF files.</span>';
    }
  }
  const html = `<div class="games-restore">
    <div class="games-restore-head">
      <div class="head-icon tint-blue">${icon("upload")}</div>
      <div class="head-text">
        <h2>Copy ${esc(r.title || r.folder)} to the PS5 <span class="badge b-blue">${esc(bits.join(" + ") || "1 folder")}</span></h2>
        <p class="muted small">Game folders go to <code>homebrew/</code>, where ShadowMountPlus finds them. The App Dumper then turns their executables into FSELF files, so a PS5 game folder starts from its folder. A PS4 game folder still stops before it starts with a trophy error on the tested console. DLC folders go to <code>homebrew/ps5-app-dumper/dumps/</code>, out of the game scan paths. Close the game on the PS5 before you replace a folder.</p>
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

  renderDiscGuide(d);
  renderGamesDest(d, g, dum, dumpActive);
  renderGameTitles(d, g, dum, dumpActive);
  renderPs5Dumps(d, g, copyActive);
  renderRestorePanel(d, g, copyActive);
  renderPcDumps(d, g, copyActive);
  renderForge();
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

/* ---------- updates for apps, payloads and HEN ---------- */

async function installAndSend(itemId, btn) {
  if (!state.config || !state.config.host) {
    toast("Set the PS5 address in Settings first.", "err");
    return;
  }
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Downloading...</span>';
  }
  try {
    const res = await postJSON("/api/store/install", { id: itemId, mode: "run" });
    toast(res.message, "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

function renderUpdates() {
  const box = $("#updates-list");
  const allBtn = $("#updates-all");
  if (!box) return;
  const u = state.updates;
  if (u.loading) {
    box.innerHTML = '<span class="muted small">Checking GitHub for newer releases. Installed apps and payloads on the PS5 are read over FTP...</span>';
    if (allBtn) allBtn.hidden = true;
    return;
  }
  if (u.error) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot check for updates.</b><span>" + esc(u.error) + "</span></div></div>";
    if (allBtn) allBtn.hidden = true;
    return;
  }
  if (!u.loaded) {
    box.innerHTML = '<span class="muted small">Press Check for updates with the PS5 on.</span>';
    if (allBtn) allBtn.hidden = true;
    return;
  }
  const items = u.items || [];
  if (!items.length) {
    box.innerHTML = '<span class="muted small">Installed apps, payloads and HEN tools on the PS5 and in your library are up to date.</span>';
    if (allBtn) allBtn.hidden = true;
    return;
  }
  if (allBtn) allBtn.hidden = false;
  box.innerHTML = items.map((it) => `
    <div class="update-row">
      <div class="qi-title"><b>${esc(it.name)} <span class="badge ${it.scope === "ps5" ? "b-blue" : "b-violet"}">${it.scope === "ps5" ? "On PS5" : "On PC"}</span></b>
        <span>${esc(it.current)} &rarr; ${esc(it.latest)}</span></div>
      <button class="btn btn-soft btn-sm" type="button" data-update-key="${esc(it.key)}"${u.applying ? " disabled" : ""}>${icon("download")}<span>Update</span></button>
    </div>`).join("");
}

function stopUpdatesProgress() {
  if (state.updates.progressTimer) {
    clearInterval(state.updates.progressTimer);
    state.updates.progressTimer = null;
  }
}

function renderUpdatesProgress() {
  const box = $("#updates-progress");
  if (!box) return;
  const p = state.updates.progress;
  if (!p) {
    box.hidden = true;
    box.textContent = "";
    return;
  }
  const parts = [];
  if (p.item || p.itemId) parts.push(p.item || p.itemId);
  if (p.total) parts.push((p.done || 0) + " / " + p.total + " files");
  else if (p.done) parts.push(p.done + " files");
  if (p.bytes != null || p.totalBytes) parts.push(fmtBytes(p.bytes || 0) + (p.totalBytes ? " / " + fmtBytes(p.totalBytes) : ""));
  if (p.speed > 0) parts.push(fmtBytes(Math.round(p.speed)) + "/s");
  if (p.eta != null) parts.push("ETA " + gameFmtEta(p.eta));
  else if (p.percent > 0) parts.push(p.percent + "%");
  if (p.message) parts.push(p.message);
  box.hidden = !parts.length;
  box.textContent = parts.length ? "Updating: " + parts.join(" | ") : "";
}

async function pollUpdatesProgress() {
  try {
    const res = await api("/api/updates/apply/job");
    state.updates.progress = res.job || null;
  } catch (e) { /* keep the last line */ }
  renderUpdatesProgress();
}

async function checkUpdates(btn, silent) {
  const u = state.updates;
  if (u.loading) return;
  u.loading = true;
  u.error = "";
  renderUpdates();
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  try {
    const res = await api("/api/updates?refresh=1");
    u.items = res.items || [];
    u.loaded = true;
    u.time = Date.now();
    if (!silent) {
      toast(u.items.length ? "Found " + u.items.length + " update" + (u.items.length === 1 ? "" : "s") + "." : "Everything is up to date.", "ok");
    }
  } catch (e) {
    u.error = e.message;
    if (!silent) toast(e.message, "err");
  }
  u.loading = false;
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
  renderUpdates();
}

async function applyUpdates(keys) {
  const u = state.updates;
  if (u.applying) return;
  const what = keys && keys.length ? keys.length + " selected update" + (keys.length === 1 ? "" : "s") : "all updates";
  if (!confirm("Download and install " + what + "? The PS5 must stay on until it finishes. Apps and payloads that run now are replaced.")) return;
  u.applying = true;
  renderUpdates();
  u.progress = { state: "starting", message: "Preparing the update..." };
  stopUpdatesProgress();
  renderUpdatesProgress();
  u.progressTimer = setInterval(pollUpdatesProgress, 1000);
  try {
    const res = await postJSON("/api/updates/apply", keys && keys.length ? { keys } : {});
    toast(res.message, "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  stopUpdatesProgress();
  u.progress = null;
  renderUpdatesProgress();
  u.applying = false;
  state.storeChecked = null;
  await checkUpdates(null, true);
  try { await loadPayloadsData(); renderDashboardNumbers(); } catch (e) { /* ignore */ }
}

/* ---------- launch installed titles ---------- */

async function loadLaunch() {
  const box = $("#launch-list");
  if (!box) return;
  box.innerHTML = '<div class="skeleton skeleton-row"></div><div class="skeleton skeleton-row"></div>';
  try {
    const data = await api("/api/launch/titles");
    state.launch = { titles: data.titles || [], loaded: true, error: "", sources: data.sources || [], dumperOnline: !!data.dumperOnline };
  } catch (e) {
    state.launch = { titles: [], loaded: true, error: e.message, sources: [], dumperOnline: false };
  }
  renderLaunch();
}

function renderLaunch() {
  const box = $("#launch-list");
  if (!box) return;
  const l = state.launch;
  const count = $("#launch-count");
  if (l.error) {
    count.textContent = "";
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot list installed titles.</b><span>" + esc(l.error) + "</span></div></div>";
    return;
  }
  const all = l.titles || [];
  const q = (($("#launch-search") || {}).value || "").trim().toLowerCase();
  const rows = q ? all.filter((t) => (t.title + " " + t.titleId).toLowerCase().includes(q)) : all;
  if (count) count.textContent = all.length ? rows.length + " of " + all.length + " titles" : "";
  if (!rows.length) {
    box.innerHTML = '<div class="empty-state">' + icon("console") + "<b>" + (all.length ? "No titles match" : "No installed titles found") + "</b><span>" +
      (all.length ? "Clear the search." : "Turn the PS5 on and check the FTP connection. Titles come from /user/appmeta over FTP.") + "</span></div>";
    return;
  }
  box.innerHTML = rows.map((t) => {
    const needsDumper = t.isPs4 && !l.dumperOnline;
    return `
    <div class="games-row ${t.isRunning ? "is-running" : ""}">
      <div class="games-ico">${icon(t.isPs4 ? "disc" : "console")}${t.hasIcon ? '<img loading="lazy" alt="" src="/api/launch/icon?title=' + encodeURIComponent(t.titleId) + '" onerror="this.remove()">' : ""}</div>
      <div class="games-row-text">
        <div class="games-row-title"><b>${esc(t.title)}</b>${t.isRunning ? '<span class="badge b-green">Running</span>' : ""}${t.isPs4 ? '<span class="badge b-gray">PS4</span>' : ""}${t.mountedFrom ? '<span class="badge b-amber" title="Runs from a folder (ShadowMountPlus).">MOUNT</span>' : ""}</div>
        <div class="games-row-sub muted small">${esc(t.titleId)}${t.version ? " &middot; v" + esc(t.version) : ""}${t.mountedFrom ? " &middot; from " + esc(t.mountedFrom) : ""}${needsDumper ? " &middot; needs App Dumper" : ""}</div>
      </div>
      <div class="games-row-side">
        <button class="btn btn-primary btn-sm" type="button" data-launch="${esc(t.titleId)}" data-launch-title="${esc(t.title)}"${t.isRunning || needsDumper ? " disabled" : ""}${needsDumper ? ' title="PS4 titles launch through App Dumper. Start it on the Game Dump page first."' : ""}>${icon("play")}<span>${t.isRunning ? "Running" : "Launch"}</span></button>
      </div>
    </div>`;
  }).join("");
}

async function launchTitle(btn) {
  const titleId = btn.dataset.launch;
  const title = btn.dataset.launchTitle || titleId;
  if (!confirm("Launch " + title + " on the PS5? The game or app that runs now closes.")) return;
  if (btn.disabled) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/launch/start", { titleId, title });
    toast(res.message, "ok");
    setTimeout(() => { if (state.page === "processes") loadLaunch(); }, 4000);
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

/* ---------- payload repositories ---------- */

async function loadRepos() {
  const box = $("#repo-list");
  if (!box) return;
  if (!state.repos.loaded) box.innerHTML = '<div class="skeleton skeleton-row"></div><div class="skeleton skeleton-row"></div>';
  try {
    const data = await api("/api/payload-repos");
    state.repos.items = data.items || [];
    state.repos.loaded = true;
  } catch (e) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot load repositories.</b><span>" + esc(e.message) + "</span></div></div>";
    return;
  }
  renderRepos();
}

function renderRepos() {
  const box = $("#repo-list");
  if (!box) return;
  const r = state.repos;
  box.innerHTML = (r.items || []).map((it) => {
    const open = r.open === it.repo;
    const rr = r.releases[it.repo] || { loading: false, error: "", items: [], loaded: false };
    let inner = "";
    if (open) {
      if (rr.loading) inner = '<div class="repo-rel muted small"><span class="spinner"></span> Reading releases from GitHub...</div>';
      else if (rr.error) inner = '<div class="repo-rel"><div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot read releases.</b><span>" + esc(rr.error) + "</span></div></div></div>";
      else if (!rr.items.length) inner = '<div class="repo-rel muted small">This repository has no releases with files.</div>';
      else inner = rr.items.map((rel) => {
        const files = (rel.assets || []).filter((a) => /\.(elf|bin)$/i.test(a.name));
        const other = (rel.assets || []).length - files.length;
        return `<div class="repo-rel">
          <div class="repo-rel-head"><b>${esc(rel.tag || rel.name || "release")}</b>${rel.prerelease ? '<span class="badge b-amber">Pre-release</span>' : ""}<span class="muted small">${esc((rel.published || "").slice(0, 10))}</span></div>
          ${files.length ? files.map((a) => `<div class="repo-asset"><span class="fname">${icon("file")}<span class="fname-text">${esc(a.name)}</span></span><span class="pill">${fmtBytes(a.size)}</span><button class="btn btn-primary btn-sm" type="button" data-repo-get="${esc(it.repo)}" data-repo-tag="${esc(rel.tag)}" data-repo-asset="${esc(a.name)}"${r.busy ? " disabled" : ""}>${icon("download")}<span>Download to library</span></button></div>`).join("") : '<div class="muted small">No .elf or .bin files in this release' + (other ? " (" + other + " other files)" : "") + ".</div>"}
        </div>`;
      }).join("");
    }
    return `<div class="repo-item${open ? " open" : ""}">
      <div class="repo-head">
        <div class="qi-title"><b>${esc(it.name)}${it.custom ? ' <span class="badge b-violet">Custom</span>' : ""}</b><span>${esc(it.repo)}${it.description ? " &middot; " + esc(it.description) : ""}</span></div>
        <div class="row-actions">
          <button class="btn btn-soft btn-sm" type="button" data-repo-open="${esc(it.repo)}">${icon("archive")}<span>${open ? "Hide releases" : "Releases"}</span></button>
          ${it.custom ? `<button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-repo-del="${esc(it.repo)}" title="Remove repository">${icon("trash")}</button>` : ""}
        </div>
      </div>${inner}
    </div>`;
  }).join("");
}

async function toggleRepo(repo) {
  const r = state.repos;
  if (r.open === repo) { r.open = null; renderRepos(); return; }
  r.open = repo;
  if (!r.releases[repo] || !r.releases[repo].loaded) {
    r.releases[repo] = { loading: true, error: "", items: [], loaded: false };
    renderRepos();
    try {
      const data = await api("/api/payload-repos/releases?repo=" + encodeURIComponent(repo));
      r.releases[repo] = { loading: false, error: "", items: data.releases || [], loaded: true };
    } catch (e) {
      r.releases[repo] = { loading: false, error: e.message, items: [], loaded: true };
    }
  }
  renderRepos();
}

async function addRepo(btn) {
  const inp = $("#repo-input");
  const nameInp = $("#repo-name");
  const repo = ((inp && inp.value) || "").trim();
  const name = ((nameInp && nameInp.value) || "").trim();
  if (!repo) { toast("Enter owner/repository or a GitHub link.", "err"); return; }
  if (btn) { if (btn.disabled) return; btn.disabled = true; }
  try {
    const res = await postJSON("/api/payload-repos/custom", { repo, name });
    toast(res.message, "ok");
    state.repos.items = res.items || state.repos.items;
    state.repos.loaded = true;
    if (inp) inp.value = "";
    if (nameInp) nameInp.value = "";
    renderRepos();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) btn.disabled = false;
}

async function deleteRepo(repo, btn) {
  if (!confirm("Remove " + repo + " from your payload repositories? The GitHub repository is not changed.")) return;
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/payload-repos/custom/delete", { repo });
    toast(res.message, "ok");
    state.repos.items = res.items || [];
    delete state.repos.releases[repo];
    if (state.repos.open === repo) state.repos.open = null;
    renderRepos();
  } catch (e) {
    toast(e.message, "err");
    if (btn) btn.disabled = false;
  }
}

async function installRepoAsset(btn) {
  const repo = btn.dataset.repoGet;
  const tag = btn.dataset.repoTag;
  const asset = btn.dataset.repoAsset;
  if (btn.disabled) return;
  if (!confirm("Download " + asset + " (" + tag + ") from " + repo + " to your payload library on this PC?")) return;
  state.repos.busy = asset;
  renderRepos();
  try {
    const res = await postJSON("/api/payload-repos/install", { repo, tag, asset });
    toast(res.message, "ok");
    try { await loadPayloadsData(); renderDashboardNumbers(); } catch (e) { /* ignore */ }
  } catch (e) {
    toast(e.message, "err");
  }
  state.repos.busy = "";
  renderRepos();
}

/* ---------- network sources for PKG and app ZIP ---------- */

async function pkgNetwork(btn) {
  const inp = $("#pkg-net-source");
  const source = ((inp && inp.value) || "").trim();
  if (!source) { toast("Enter an http(s) link or a .pkg path on a network share.", "err"); return; }
  if (btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Sending...</span>';
  try {
    const res = await postJSON("/api/pkg/network", { source });
    toast(res.message, "ok");
    if (inp) inp.value = "";
    await refreshPkgStatus();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

async function storeNetwork(btn) {
  const inp = $("#store-net-source");
  const source = ((inp && inp.value) || "").trim();
  if (!source) { toast("Enter an http(s) link or a .zip path on a network share.", "err"); return; }
  if (btn.disabled) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Downloading and installing...</span>';
  try {
    const res = await postJSON("/api/store/network-app", { source });
    toast(res.message, "ok");
    if (inp) inp.value = "";
    state.storeChecked = null;
    await loadStore();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

/* ---------- live console monitor ---------- */

function fmtUptime(sec) {
  sec = Math.max(0, Number(sec) || 0);
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return (d ? d + "d " : "") + ((h || d) ? h + "h " : "") + m + "m";
}

function monCard(title, value, sub, tint, ic) {
  return `<div class="mon-card"><span class="mon-ico ${tint}">${icon(ic)}</span><div class="mon-text"><span class="mon-label">${esc(title)}</span><b class="mon-value">${esc(value)}</b><span class="muted small">${esc(sub)}</span></div></div>`;
}

function renderFan() {
  const f = state.monitor.fan || {};
  const cfg = f.config || {};
  const pill = $("#fan-pill");
  if (pill) {
    pill.textContent = f.exists
      ? (cfg.enable ? "On - target " + cfg.target_temperature + " \u00b0C" : "Off")
      : (f.error ? "FTP error" : "Not set");
  }
  const presets = $("#fan-presets");
  if (presets) {
    presets.innerHTML = (f.presets || []).map((p) => `<button class="fan-preset${cfg.enable && Number(cfg.target_temperature) === p.temperature ? " active" : ""}" type="button" data-fan-preset="${esc(p.id)}"><b>${esc(p.name)} - ${p.temperature} \u00b0C</b><span>${esc(p.note)}</span></button>`).join("");
  }
  const temp = $("#fan-temp");
  if (temp && document.activeElement !== temp && cfg.target_temperature != null) temp.value = cfg.target_temperature;
  const info = $("#fan-info");
  if (info) {
    info.textContent = f.error
      ? f.error
      : (f.exists ? "Config file " + f.path + " is on the PS5." : "No " + (f.path || "/data/fan_control.ini") + " on the PS5 yet. Saving creates it.");
  }
}

function renderMonitor() {
  const m = state.monitor;
  const data = m.data || {};
  const online = !!data.online;
  const pill = $("#mon-pill");
  if (pill) {
    pill.className = "badge " + (online ? "b-green" : "b-gray");
    pill.textContent = online ? "Online" : "Offline";
  }
  const notice = $("#mon-notice");
  if (notice) {
    if (!online && data.error) {
      notice.hidden = false;
      notice.className = "notice warn";
      notice.innerHTML = icon("alert") + "<div><b>ps5-exporter is not answering.</b><span>" + esc(data.error) + "</span></div>";
    } else {
      notice.hidden = true;
    }
  }
  const tiles = $("#mon-tiles");
  if (tiles) {
    if (!online) {
      tiles.innerHTML = '<div class="empty-state">' + icon("pulse") + "<b>No live data yet</b><span>" +
        (data.error ? esc(data.error) : "Press Refresh with the PS5 on.") + "</span></div>";
    } else {
      const cards = [];
      const temps = data.temps || [];
      cards.push(monCard("Temperatures", temps.length ? temps.map((t) => t.sensor + " " + t.celsius + " \u00b0C").join(" / ") : "No sensor data", data.hottest ? "Hottest " + data.hottest.sensor + " " + data.hottest.celsius + " \u00b0C" : "", "tint-cyan", "pulse"));
      if (data.fanPercent != null) cards.push(monCard("Fan", data.fanPercent + " %", "Fan duty from the exporter", "tint-violet", "cpu"));
      if (data.cpuAvgPercent != null) cards.push(monCard("CPU load", data.cpuAvgPercent + " %", data.cpuGHz != null ? data.cpuGHz + " GHz" : "", "tint-blue", "cpu"));
      if (data.powerWatts != null) cards.push(monCard("Power", data.powerWatts + " W", "Console power draw", "tint-amber", "bolt"));
      if (data.fps != null) cards.push(monCard("FPS", data.fps + " fps", data.gameRunning ? "Game " + (data.gameTitleId || "running") : "Game frame rate", "tint-green", "play"));
      if (data.uptimeSeconds != null) cards.push(monCard("Uptime", fmtUptime(data.uptimeSeconds), data.gameRunning ? "Game: " + (data.gameTitleId || "running") : "No game reported", "tint-blue", "clock"));
      const mem = data.memory || {};
      if (mem.swapTotal) {
        cards.push(monCard("Swap", fmtBytes(mem.swapTotal - (mem.swapFree || 0)) + " used", fmtBytes(mem.swapTotal) + " total" + (mem.directTotal ? " / direct " + fmtBytes(mem.directFree || 0) + " free" : ""), "tint-cyan", "server"));
      }
      const info = data.info || {};
      if (info.model || info.systemVersion || info.firmware) {
        cards.push(monCard("Console", [info.model, info.systemVersion].filter(Boolean).join(" - ") || "PS5", info.firmware ? "Firmware " + info.firmware : "", "tint-violet", "console"));
      }
      tiles.innerHTML = cards.join("");
    }
  }
  const fsBox = $("#mon-filesystems");
  if (fsBox) {
    const fs = (online && data.filesystems) || [];
    fsBox.innerHTML = fs.length ? fs.map((f) => {
      const pct = f.size > 0 ? Math.max(0, Math.min(100, f.used / f.size * 100)) : 0;
      return `<div class="mon-fs-row"><div class="mon-fs-head"><b>${esc(f.mount)}</b><span class="muted small">${esc(f.fstype || "")}${f.fstype ? " " : ""}${fmtBytes(f.free)} free of ${fmtBytes(f.size)}</span></div><div class="bar"><div class="bar-fill" style="width:${pct.toFixed(1)}%"></div></div></div>`;
    }).join("") : "";
  }
  const upd = $("#mon-updated");
  if (upd) upd.textContent = m.time ? "Updated " + new Date(m.time).toLocaleTimeString() : "";
  renderFan();
}

async function loadMonitor() {
  const m = state.monitor;
  if (m.busy) return;
  m.busy = true;
  try {
    const data = await api("/api/monitor");
    m.data = data.monitor || {};
    m.fan = data.fan || {};
    m.time = Date.now();
  } catch (e) {
    m.data = { online: false, error: e.message };
  }
  m.busy = false;
  if (state.page === "monitor") renderMonitor();
}

function startMonitorPolling() {
  stopMonitorPolling();
  state.monitor.timer = setInterval(() => {
    if (state.page === "monitor" && !document.hidden) loadMonitor();
  }, 4000);
  state.playtime.timer = setInterval(() => {
    if (state.page === "monitor" && !document.hidden) loadPlaytime(true);
  }, 10000);
}

function stopMonitorPolling() {
  if (state.monitor.timer) {
    clearInterval(state.monitor.timer);
    state.monitor.timer = null;
  }
  if (state.playtime.timer) {
    clearInterval(state.playtime.timer);
    state.playtime.timer = null;
  }
}

/* ---------- telemetry history ---------- */

function fmtNum(value, unit) {
  if (value == null || value === "" || !isFinite(Number(value))) return "-";
  return Number(value).toFixed(1) + (unit || "");
}

function renderTelemetry() {
  const t = state.telemetry;
  const data = t.data || {};
  const samples = data.samples || [];
  const stats = data.stats || {};
  const pill = $("#tel-pill");
  if (pill) pill.textContent = String(data.count != null ? data.count : samples.length);
  const note = $("#tel-note");
  if (note) {
    note.textContent = t.error ? t.error : (t.busy ? "Reading telemetry history..." : "Samples stay on this PC. Press Take sample now to add one from ps5-exporter; the Monitor refresh does not add samples.");
  }
  const box = $("#tel-stats");
  if (box) {
    const cards = [];
    const stat = (key, title, unit, ic, tint) => {
      const s = stats[key];
      if (!s) return;
      cards.push(monCard(title, "avg " + fmtNum(s.avg, unit), "min " + fmtNum(s.min, unit) + " / max " + fmtNum(s.max, unit), tint, ic));
    };
    stat("hottest", "Hottest temp", " \u00b0C", "pulse", "tint-cyan");
    stat("fan", "Fan", " %", "cpu", "tint-violet");
    stat("cpu", "CPU load", " %", "cpu", "tint-blue");
    stat("power", "Power", " W", "bolt", "tint-amber");
    box.innerHTML = cards.length ? cards.join("") : '<div class="empty-state">' + icon("pulse") + "<b>No samples yet</b><span>Start ps5-exporter on the PS5, then press Take sample now.</span></div>";
  }
  const list = $("#tel-list");
  if (list) {
    const rows = samples.slice(-20).reverse();
    list.innerHTML = rows.length ? rows.map((s) => {
      const when = s.t ? new Date(s.t * 1000).toLocaleString() : "";
      const parts = [];
      if (s.hottest != null) parts.push("hottest " + fmtNum(s.hottest, " \u00b0C"));
      if (s.fan != null) parts.push("fan " + fmtNum(s.fan, " %"));
      if (s.cpu != null) parts.push("CPU " + fmtNum(s.cpu, " %"));
      if (s.power != null) parts.push("power " + fmtNum(s.power, " W"));
      if (s.fps != null) parts.push(s.fps + " fps");
      if (s.game) parts.push("game " + s.game);
      return `<div class="games-row"><div class="games-row-text"><div class="games-row-title"><b>${esc(when)}</b></div><div class="games-row-sub muted small">${esc(parts.join(" \u00b7 ") || "No values")}</div></div></div>`;
    }).join("") : "";
  }
}

async function loadTelemetry() {
  const t = state.telemetry;
  if (t.busy) return;
  t.busy = true;
  renderTelemetry();
  try {
    t.data = await api("/api/telemetry?hours=" + encodeURIComponent(String(t.hours || 6)));
    t.error = "";
  } catch (e) {
    t.error = e.message;
  }
  t.busy = false;
  renderTelemetry();
}

async function sampleTelemetry(btn) {
  const t = state.telemetry;
  const old = btn ? btn.innerHTML : "";
  if (btn) { if (btn.disabled) return; btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Reading...</span>'; }
  try {
    const res = await postJSON("/api/telemetry/sample", {});
    toast("Sample stored (" + (res.count || 0) + " of " + (res.max || 0) + " kept).", "ok");
    t.hours = Number(($("#tel-hours") || {}).value) || t.hours;
    await loadTelemetry();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
}

async function clearTelemetry(btn) {
  if (btn && btn.disabled) return;
  if (!confirm("Delete all telemetry samples on this PC? The PS5 is not changed.")) return;
  try {
    const res = await postJSON("/api/telemetry/clear", {});
    toast(res.message || "Telemetry history cleared.", "ok");
    await loadTelemetry();
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- playtime tracker ---------- */

function fmtDuration(total) {
  let s = Math.max(0, Math.round(Number(total) || 0));
  const h = Math.floor(s / 3600); s -= h * 3600;
  const m = Math.floor(s / 60); s -= m * 60;
  if (h) return h + " h " + m + " min";
  if (m) return m + " min " + s + " s";
  return s + " s";
}

function renderPlaytime() {
  const p = state.playtime;
  const job = p.job || {};
  const hist = p.history || {};
  const active = !!job.active;
  const pill = $("#play-pill");
  if (pill) {
    pill.className = "badge " + (active ? (job.tracking ? "b-green" : "b-amber") : "b-gray");
    pill.textContent = active ? (job.tracking ? "Tracking" : "Waiting for a game") : "Stopped";
  }
  const start = $("#play-start"), stop = $("#play-stop");
  if (start) start.disabled = active || p.busy;
  if (stop) stop.hidden = !active;
  const note = $("#play-note");
  if (note) {
    const parts = [];
    if (p.error) parts.push(p.error);
    if (active) {
      parts.push(job.tracking && job.game ? "Now: " + (job.game.name || job.game.titleId || "game") + " \u2014 " + fmtDuration(job.elapsed) + " this session (check every " + job.interval + " s)." : (job.message || "Waiting for a game on the PS5..."));
      if (job.error) parts.push(job.error);
    } else {
      parts.push("Press Start tracking to record playtime while the app is open.");
    }
    note.textContent = parts.join(" ");
  }
  const total = $("#play-total");
  if (total) total.textContent = hist.games ? (hist.games + " game(s), " + fmtDuration(hist.totalSeconds || 0) + " in total") : "";
  const count = $("#play-count");
  if (count) count.textContent = String((hist.items || []).length);
  const list = $("#play-list");
  if (list) {
    const items = hist.items || [];
    list.innerHTML = items.length ? items.map((it) => `
      <div class="games-row">
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(it.name || it.titleId || it.key)}</b>${it.titleId ? '<span class="badge b-blue">' + esc(it.titleId) + "</span>" : ""}</div>
          <div class="games-row-sub muted small">${esc(fmtDuration(it.seconds))} \u00b7 ${it.sessions || 0} session(s)${it.lastPlayed ? " \u00b7 last " + esc(it.lastPlayed) : ""}</div>
        </div>
        <div class="games-row-side">
          <button class="btn btn-soft btn-sm danger" type="button" data-play-reset="${esc(it.key)}">${icon("trash")}<span>Reset</span></button>
        </div>
      </div>`).join("") : '<div class="empty-state">' + icon("clock") + "<b>No playtime recorded yet</b><span>Start tracking, then start a game on the PS5.</span></div>";
  }
}

async function loadPlaytime(quiet) {
  const p = state.playtime;
  if (p.busy) return;
  p.busy = true;
  const [s, h] = await Promise.allSettled([api("/api/playtime"), api("/api/playtime/history")]);
  if (s.status === "fulfilled") { p.job = s.value.job || {}; p.error = ""; }
  else if (!quiet) p.error = s.reason.message;
  if (h.status === "fulfilled") p.history = h.value;
  p.busy = false;
  p.loaded = true;
  renderPlaytime();
}

async function startPlaytime(btn) {
  const p = state.playtime;
  if (btn && btn.disabled) return;
  const old = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>'; }
  try {
    const sel = $("#play-interval");
    const interval = Number(sel ? sel.value : 30) || 30;
    const res = await postJSON("/api/playtime/start", { interval });
    p.job = res.job || {};
    p.error = "";
    toast("Playtime tracking started (check every " + (p.job.interval || interval) + " s).", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
  renderPlaytime();
}

async function stopPlaytime(btn) {
  const p = state.playtime;
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Stopping...</span>'; }
  try {
    const res = await postJSON("/api/playtime/stop", {});
    p.job = res.job || {};
    toast("Playtime tracking stopped.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  await loadPlaytime(true);
}

async function resetPlaytime(btn) {
  const key = btn.dataset.playReset || "";
  if (!confirm("Delete the recorded playtime for this game on this PC?")) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/playtime/reset", { key });
    toast(res.message || "Playtime reset.", "ok");
    await loadPlaytime(true);
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

/* ---------- trophies (read-only on the PS5) ---------- */

function renderTrophies() {
  const t = state.trophies;
  const note = $("#trophies-note");
  if (note) {
    note.textContent = t.error ? t.error : (t.note || "Check reads the trophy folders over FTP. Back up copies them to this PC; the PS5 is not changed.");
  }
  const list = $("#trophies-list");
  if (list) {
    const pending = t.busy;
    const scan = t.scan;
    if (!scan) {
      list.innerHTML = '<div class="empty-state">' + icon("archive") + "<b>No trophy list yet</b><span>Press Check trophies on PS5 to read the trophy folders.</span></div>";
    } else {
      const users = scan.users || [];
      list.innerHTML = users.length ? users.map((u) => {
        const names = (u.trophies || []).map((x) => x.id + " (" + x.files + " files, " + fmtBytes(x.size) + ")").join(", ");
        return `
        <div class="games-row">
          <div class="games-row-text">
            <div class="games-row-title"><b>User ${esc(u.user)}</b><span class="badge ${u.platform === "ps5" ? "b-blue" : "b-gray"}">${u.platform === "ps5" ? "PS5" : "PS4"}</span></div>
            <div class="games-row-sub muted small">${(u.trophies || []).length} trophy folder(s) &middot; ${fmtBytes(u.size)}<br>${esc(names)}</div>
          </div>
          <div class="games-row-side">
            <button class="btn btn-soft btn-sm" type="button" data-trophy-backup="1" data-user="${esc(u.user)}" data-platform="${esc(u.platform)}"${pending ? " disabled" : ""}>${icon("download")}<span>Back up</span></button>
          </div>
        </div>`;
      }).join("") : '<div class="empty-state">' + icon("archive") + "<b>No trophy folders found</b><span>Looked in /user/home on the PS5. Check the FTP connection.</span></div>";
    }
  }
  const pcList = $("#trophies-pc-list");
  const backups = t.backups || [];
  const pcCount = $("#trophies-pc-count"), pcPill = $("#trophies-pc-pill");
  if (pcCount) pcCount.textContent = String(backups.length);
  if (pcPill) pcPill.textContent = String(backups.length);
  if (pcList) {
    pcList.innerHTML = backups.length ? backups.map((b) => `
      <div class="games-row">
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(b.id)}</b><span class="badge ${b.platform === "ps5" ? "b-blue" : "b-gray"}">${b.platform === "ps5" ? "PS5" : "PS4"}</span></div>
          <div class="games-row-sub muted small">User ${esc(b.user)} &middot; ${b.files} files &middot; ${fmtBytes(b.size)}</div>
        </div>
        <div class="games-row-side">
          <button class="btn btn-soft btn-sm danger" type="button" data-trophy-del="1" data-user="${esc(b.user)}" data-platform="${esc(b.platform)}" data-id="${esc(b.id)}">${icon("trash")}<span>Delete</span></button>
        </div>
      </div>`).join("") : '<div class="empty-state">' + icon("archive") + "<b>No trophy backups on this PC</b><span>Press Back up all trophies to copy them here.</span></div>";
  }
}

async function loadTrophies() {
  const t = state.trophies;
  try {
    const res = await api("/api/trophies");
    t.backups = res.folders || [];
  } catch (e) {
    t.backups = [];
  }
  t.loaded = true;
  renderTrophies();
}

async function scanTrophies(btn) {
  const t = state.trophies;
  const old = btn ? btn.innerHTML : "";
  if (btn) { if (btn.disabled) return; btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Reading...</span>'; }
  t.error = "";
  try {
    t.scan = await postJSON("/api/trophies/scan", {});
    const users = t.scan.users || [];
    const folders = users.reduce((n, u) => n + (u.trophies || []).length, 0);
    t.note = "Found " + folders + " trophy folder(s) for " + users.length + " user(s).";
    toast(t.note, "ok");
  } catch (e) {
    t.error = e.message;
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
  renderTrophies();
}

async function backupTrophies(btn, user, platform) {
  const t = state.trophies;
  if (t.busy) return;
  t.busy = true;
  const old = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Copying...</span>'; }
  t.note = "Copying trophy folders to this PC...";
  renderTrophies();
  try {
    const res = await postJSON("/api/trophies/backup", { user: user || "", platform: platform || "" });
    t.note = res.message || "Trophy backup done.";
    if ((res.failed || []).length) t.note += " " + res.failed.length + " file(s) failed: " + res.failed[0].error;
    toast(t.note, (res.failed || []).length ? "err" : "ok");
  } catch (e) {
    t.note = e.message;
    toast(e.message, "err");
  }
  t.busy = false;
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
  await loadTrophies();
  renderTrophies();
}

async function deleteTrophyBackup(btn) {
  const user = btn.dataset.user, platform = btn.dataset.platform, id = btn.dataset.id;
  if (!confirm("Delete the trophy backup " + id + " for user " + user + " from this PC? The PS5 is not changed.")) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/trophies/delete", { user, platform, id });
    toast(res.message || "Trophy backup deleted.", "ok");
    state.trophies.note = res.message || "";
    await loadTrophies();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

async function sendFanPayload(btn) {
  const f = state.monitor.fan || {};
  const cfg = f.config || {};
  const input = $("#fan-temp");
  const raw = input ? String(input.value).trim() : "";
  const temp = Number(raw);
  if (!raw || !isFinite(temp)) {
    toast("Set a fan target temperature first. The fan payload was not sent.", "err");
    return;
  }
  if (!f.exists) {
    toast("No fan config on the PS5 now. Save the target first. The fan payload was not sent.", "err");
    return;
  }
  if (Number(cfg.target_temperature) !== temp) {
    toast("The fan target set here (" + temp + " \u00b0C) is not the same as on the PS5 now (" + cfg.target_temperature + " \u00b0C). Save the target first. The fan payload was not sent.", "err");
    return;
  }
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  try {
    const res = await postJSON("/api/monitor/fan/send", { temperature: temp, enable: !!cfg.enable });
    if (res.fan) state.monitor.fan = Object.assign({}, res.fan);
    toast(res.message, "ok");
    renderFan();
    setTimeout(loadMonitor, 4000);
  } catch (e) {
    toast(e.message, "err");
    loadMonitor();
  }
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

async function saveFan(body, btn) {
  const old = btn ? btn.innerHTML : "";
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  }
  try {
    const res = await postJSON("/api/monitor/fan", body);
    state.monitor.fan = Object.assign({}, res, { exists: true });
    toast(res.message, "ok");
    renderFan();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = old;
  }
}

/* ---------- saves ---------- */

function renderSaveBulk() {
  const b = state.saves.bulk;
  const note = $("#saves-bulk-note");
  const start = $("#saves-bulk-start"), again = $("#saves-bulk-refresh"), cancel = $("#saves-bulk-cancel");
  if (!note) return;
  const singleBusy = !!(state.saves.job && state.saves.job.active);
  const active = !!(b && b.active);
  if (start) start.disabled = active || singleBusy;
  if (again) again.disabled = active || singleBusy;
  if (cancel) cancel.hidden = !active;
  if (!b) {
    note.textContent = "Backs up every save folder on the PS5 to this PC in one run. Saves that already have a backup are skipped; Back up all again copies all of them.";
    return;
  }
  const lines = [];
  if (b.message) lines.push(b.message);
  if (active) {
    const cur = b.current ? (b.current.titleId + " (" + b.current.platform + ")") : "";
    lines.push("Backup in progress: " + (b.done || 0) + " of " + (b.total || "?") + " saved" + (cur ? " - now " + cur : "") +
      (b.filesTotal ? " - " + (b.filesDone || 0) + " / " + b.filesTotal + " files - " + fmtBytes(b.bytesDone || 0) + " / " + fmtBytes(b.bytesTotal || 0) : ""));
  } else if (b.state && b.state !== "idle") {
    lines.push((b.state === "done" ? "Done" : b.state === "error" ? "Failed" : "Stopped") + ": " + (b.done || 0) + " saved, " + (b.skipped || 0) + " skipped" +
      ((b.failed || []).length ? ", " + b.failed.length + " failed" : "") + ".");
  }
  note.innerHTML = lines.map(esc).join("<br>") + ((b.failed || []).length
    ? '<div class="muted small">' + b.failed.map((f) => esc((f.titleId || "") + " (" + (f.platform || "") + "): " + (f.error || ""))).join("<br>") + "</div>"
    : "");
}

async function refreshSaveBulk() {
  try {
    const res = await api("/api/saves/bulk/job");
    const job = res.job || {};
    const prev = state.saves.bulk;
    state.saves.bulk = job;
    if (prev && prev.active && !job.active && job.finished && job.finished !== state.saves.bulkNotified) {
      state.saves.bulkNotified = job.finished;
      if (job.state === "done") {
        toast(job.message || "All saves backed up.", "ok");
        await loadSaves(true);
      } else if (job.state === "error") {
        toast(job.message || "Save backup failed.", "err");
      } else if (job.state === "cancelled") {
        toast(job.message || "Save backup stopped.", "ok");
      }
    }
    renderSaveBulk();
  } catch (e) {
    /* keep the earlier note */
  }
}

async function startSaveBulk(refresh, btn) {
  if (btn && btn.disabled) return;
  const old = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>'; }
  try {
    const res = await postJSON("/api/saves/bulk/start", { refresh: !!refresh });
    state.saves.bulk = res.job || res;
    state.saves.bulkNotified = 0;
    toast(refresh ? "Backing up all saves again..." : "Backing up all saves that have no backup yet...", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
  renderSaveBulk();
}

async function cancelSaveBulk(btn) {
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/saves/bulk/cancel", {});
    if (res.job) state.saves.bulk = res.job;
    toast(res.message || "Stopping the backup...", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  renderSaveBulk();
}

function renderSavesJob() {
  const box = $("#saves-job");
  if (!box) return;
  const job = state.saves.job || (state.saves.data && state.saves.data.job) || {};
  const show = job.active || job.state === "done" || job.state === "error" || job.state === "cancelled";
  if (!show) {
    box.hidden = true;
    box.innerHTML = "";
    return;
  }
  const total = Number(job.totalFiles || 0), done = Number(job.filesDone || 0);
  const running = !!job.active;
  const label = running
    ? (job.action === "restore" ? "Restoring" : "Backing up")
    : (job.state === "done" ? "Done" : job.state === "error" ? "Failed" : "Cancelled");
  const cls = job.state === "done" ? "b-green" : job.state === "error" ? "b-red" : job.state === "cancelled" ? "b-amber" : "b-cyan";
  const pct = total > 0 ? Math.min(100, done / total * 100) : 0;
  box.hidden = false;
  box.innerHTML = `<div class="saves-job-row">
      <div class="qi-title"><b>${esc(job.titleId || "")} <span class="badge ${cls}">${label}</span></b>
        <span>${esc(job.message || "")}${job.restartHint ? " - " + esc(job.restartHint) : ""}${total ? " - " + done + " / " + total + " files - " + fmtBytes(job.bytesDone || 0) + " / " + fmtBytes(job.totalBytes || 0) : ""}</span></div>
      ${running ? '<button class="btn btn-soft btn-sm danger" type="button" id="saves-job-cancel">' + icon("stop") + "<span>Stop</span></button>" : ""}
    </div>
    ${running ? '<div class="bar"><div class="bar-fill' + (total > 0 ? "" : " indeterminate") + '" style="width:' + (total > 0 ? pct.toFixed(1) : 35) + '%"></div></div>' : ""}`;
}

function renderSaves() {
  const s = state.saves;
  const data = s.data || {};
  const notice = $("#saves-notice");
  if (notice) {
    if (s.error) {
      notice.hidden = false;
      notice.className = "notice warn";
      notice.innerHTML = icon("alert") + "<div><b>Cannot read saves from the PS5.</b><span>" + esc(s.error) + "</span></div>";
    } else {
      notice.hidden = true;
    }
  }
  const garlic = $("#saves-garlic-link");
  if (garlic) {
    if (data.garlicUrl) {
      garlic.href = data.garlicUrl;
      garlic.hidden = false;
    } else {
      garlic.hidden = true;
    }
  }
  const dir = $("#saves-dir");
  if (dir && data.dir) dir.textContent = data.dir;
  renderSaveBulk();
  renderSavesJob();
  const delNote = $("#saves-del-note");
  if (delNote) {
    delNote.hidden = !s.deleteNote;
    delNote.textContent = s.deleteNote || "";
  }
  const job = s.job || data.job || {};
  const list = $("#saves-list");
  const saves = data.saves || [];
  if (list) {
    if (!s.loaded) {
      list.innerHTML = '<div class="skeleton skeleton-row"></div><div class="skeleton skeleton-row"></div>';
    } else if (s.error) {
      list.innerHTML = "";
    } else if (!saves.length) {
      list.innerHTML = '<div class="empty-state">' + icon("archive") + "<b>No save data on the PS5 yet</b><span>No save folders were found in /user/home. Start a game and make a save, then press Refresh.</span></div>";
    } else {
      list.innerHTML = saves.map((row) => {
        const key = [row.user, row.platform, row.titleId].join("|");
        return `
        <div class="games-row">
          <div class="games-row-text">
            <div class="games-row-title"><b>${esc(row.titleId)}</b><span class="badge ${row.platform === "ps5" ? "b-blue" : "b-gray"}">${row.platform === "ps5" ? "PS5" : "PS4"}</span>${row.hasBackup ? '<span class="badge b-green" title="A backup of this save is on this PC.">Backed up</span>' : ""}</div>
            <div class="games-row-sub muted small">User ${esc(row.user)} &middot; ${row.files} files &middot; ${fmtBytes(row.size)}${row.modified ? " &middot; " + esc(row.modified) : ""}</div>
          </div>
          <div class="games-row-side">
            <button class="btn btn-primary btn-sm" type="button" data-save-backup="${esc(key)}"${job.active ? " disabled" : ""}>${icon("download")}<span>${row.hasBackup ? "Back up again" : "Back up to PC"}</span></button>
            ${row.hasBackup ? `<button class="btn btn-soft btn-sm" type="button" data-save-restore="${esc(key)}"${job.active ? " disabled" : ""}>${icon("upload")}<span>Restore</span></button>` : ""}
            <button class="btn btn-soft btn-sm danger" type="button" data-save-del-ps5="${esc(key)}"${(job.active || s.deleteBusy === key) ? " disabled" : ""} title="Back up this save to the PC first, then delete it on the PS5.">${icon("trash")}<span>${s.deleteBusy === key ? "Deleting..." : "Delete on PS5"}</span></button>
          </div>
        </div>`;
      }).join("");
    }
  }
  const pcList = $("#saves-pc-list");
  const backups = data.backups || [];
  const pcCount = $("#saves-pc-count");
  if (pcCount) pcCount.textContent = String(backups.length);
  if (pcList) {
    pcList.innerHTML = backups.length ? backups.map((b) => {
      const key = [b.user, b.platform, b.titleId].join("|");
      return `
      <div class="games-row">
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(b.titleId)}</b><span class="badge ${b.platform === "ps5" ? "b-blue" : "b-gray"}">${b.platform === "ps5" ? "PS5" : "PS4"}</span></div>
          <div class="games-row-sub muted small">User ${esc(b.user)} &middot; ${b.files} files &middot; ${fmtBytes(b.size)}${b.backedUp ? " &middot; saved " + esc(b.backedUp) : ""}</div>
        </div>
        <div class="games-row-side">
          <button class="btn btn-primary btn-sm" type="button" data-save-restore="${esc(key)}"${job.active ? " disabled" : ""} title="Write this backup back to the PS5. Close the game first.">${icon("upload")}<span>Restore to PS5</span></button>
          <button class="btn btn-soft btn-sm" type="button" data-save-files="${esc(key)}">${icon("eye")}<span>Files</span></button>
          <button class="btn btn-soft btn-sm danger" type="button" data-save-del="${esc(key)}">${icon("trash")}<span>Delete</span></button>
        </div>
      </div>`;
    }).join("") : '<div class="empty-state">' + icon("archive") + "<b>No save backups on this PC</b><span>Pick a save above and press Back up to PC.</span></div>";
  }
}

async function loadSaves(quiet) {
  const s = state.saves;
  if (s.busy) return;
  s.busy = "load";
  if (!quiet) {
    s.loaded = false;
    renderSaves();
  }
  try {
    const data = await api("/api/saves");
    s.data = data;
    if (data.job) s.job = data.job;
    s.error = "";
  } catch (e) {
    s.error = e.message;
  }
  s.loaded = true;
  s.busy = "";
  renderSaves();
  if (state.page === "media") startSavesPolling();
}

async function pollSaveJob() {
  if (state.page !== "media") return;
  let job;
  try {
    job = (await api("/api/saves/job")).job || {};
  } catch (e) {
    return;
  }
  state.saves.job = job;
  renderSavesJob();
  if (state.saves.bulk && state.saves.bulk.active) await refreshSaveBulk();
  if (!job.active && job.state !== "idle" && job.finished && job.finished !== state.saves.notified) {
    state.saves.notified = job.finished;
    if (job.state === "done") {
      toast(job.message || "Save job done.", "ok");
      await loadSaves(true);
    } else if (job.state === "error") {
      toast(job.message || "Save job failed.", "err");
      renderSaves();
    } else {
      toast(job.message || "Save job stopped.", "ok");
      renderSaves();
    }
  }
}

function startSavesPolling() {
  stopSavesPolling();
  state.saves.timer = setInterval(pollSaveJob, 900);
  state.saves.schedTimer = setInterval(() => { loadSavesSchedule(true); }, 3000);
}

function stopSavesPolling() {
  if (state.saves.timer) {
    clearInterval(state.saves.timer);
    state.saves.timer = null;
  }
  if (state.saves.schedTimer) {
    clearInterval(state.saves.schedTimer);
    state.saves.schedTimer = null;
  }
}

async function loadSavesSchedule(quiet) {
  if (state.page !== "media" && quiet) return;
  try {
    const data = await api("/api/saves/schedule");
    state.saves.schedule = data.job || null;
    state.saves.scheduleError = "";
  } catch (e) {
    if (!quiet) state.saves.scheduleError = e.message;
  }
  renderSavesSchedule();
}

function renderSavesSchedule() {
  const note = $("#savesched-note");
  if (!note) return;
  const j = state.saves.schedule;
  const pill = $("#savesched-pill");
  const hoursInput = $("#savesched-hours");
  const start = $("#savesched-start"), stop = $("#savesched-stop");
  if (state.saves.scheduleError) {
    note.textContent = state.saves.scheduleError;
    if (pill) pill.textContent = "?";
    return;
  }
  if (!j) {
    note.textContent = "The scheduled backup was not read yet.";
    if (pill) pill.textContent = "-";
    return;
  }
  const enabled = !!j.enabled;
  if (pill) pill.textContent = j.running ? "Running" : (enabled ? "On" : "Off");
  if (hoursInput) {
    hoursInput.disabled = enabled;
    if (enabled && document.activeElement !== hoursInput) hoursInput.value = String(j.everyHours || 24);
  }
  if (start) start.hidden = enabled;
  if (stop) stop.hidden = !enabled;
  const lines = [];
  if (j.error) lines.push("Error: " + j.error);
  if (enabled) {
    lines.push("On: backs up all saves every " + (j.everyHours || 24) + " hour(s)." + (j.nextRunText ? " Next run: " + j.nextRunText + "." : ""));
  } else {
    lines.push("Off: the PS5 is not backed up on a timer.");
  }
  if (j.running) lines.push("A backup is running now.");
  if (j.lastRunText) {
    const result = j.lastResult === "ok" ? "Done" : j.lastResult === "skipped" ? "Skipped" : j.lastResult === "error" ? "Failed" : (j.lastResult || "");
    lines.push("Last run: " + j.lastRunText + " - " + result + " - " + (j.copied || 0) + " save(s) copied, " + (j.files || 0) + " file(s), " + fmtBytes(j.bytes || 0) + ", " + (j.saves || 0) + " save(s) found" +
      ((j.failed || 0) ? ", " + j.failed + " failed" : "") + ".");
  } else {
    lines.push("No run yet.");
  }
  if (j.message && j.lastResult !== "ok") lines.push(j.message);
  note.innerHTML = lines.map(esc).join("<br>");
  const alertsBox = $("#savesched-alerts");
  if (alertsBox) {
    const alerts = Array.isArray(j.alerts) ? j.alerts : [];
    if (!alerts.length) {
      alertsBox.innerHTML = "";
    } else {
      const rows = alerts.slice(-5).reverse().map((a) => {
        const cls = a.kind === "recovered" ? "b-green" : "b-amber";
        const label = a.kind === "failed" ? "Failed" : a.kind === "missed" ? "Missed" : a.kind === "recovered" ? "Recovered" : "Alert";
        return '<span class="badge ' + cls + '">' + label + "</span> " + esc(a.time || "") + (a.message ? " - " + esc(a.message) : "");
      });
      alertsBox.innerHTML = "<b>Scheduled backup alerts</b><br>" + rows.join("<br>");
    }
  }
}

async function startSavesSchedule(btn) {
  if (btn && btn.disabled) return;
  const input = $("#savesched-hours");
  const hours = Number(input ? input.value : 24);
  if (!Number.isFinite(hours) || hours < 1 || hours > 168) {
    toast("Enter a number of hours from 1 to 168.", "err");
    return;
  }
  const old = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Starting...</span>'; }
  try {
    const res = await postJSON("/api/saves/schedule/start", { everyHours: hours });
    state.saves.schedule = res.job || res;
    toast("Scheduled save backup is on. The first backup starts now.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
  await loadSavesSchedule(true);
}

async function stopSavesSchedule(btn) {
  if (btn && btn.disabled) return;
  const old = btn ? btn.innerHTML : "";
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Stopping...</span>'; }
  try {
    const res = await postJSON("/api/saves/schedule/stop", {});
    state.saves.schedule = res.job || res;
    toast("Scheduled save backup is off.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
  await loadSavesSchedule(true);
}

async function saveAction(action, key, btn) {
  const parts = String(key || "").split("|");
  if (parts.length !== 3) return;
  const [user, platform, titleId] = parts;
  if (action === "restore") {
    if (!confirm("Restore the " + titleId + " backup to the PS5? This writes the backup files over the " + platform.toUpperCase() + " save data for that title. Close the game first.")) return;
  }
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    const res = await postJSON("/api/saves/" + action, { user, platform, titleId });
    state.saves.job = res.job || state.saves.job;
    toast(res.message || "Started.", "ok");
    renderSavesJob();
    startSavesPolling();
  } catch (e) {
    toast(e.message, "err");
    if (btn) btn.disabled = false;
  }
}

async function deleteSaveBackup(key, btn) {
  const parts = String(key || "").split("|");
  if (parts.length !== 3) return;
  const [user, platform, titleId] = parts;
  if (!confirm("Delete the " + titleId + " (" + platform.toUpperCase() + ") backup from this PC? The save on the PS5 is not touched.")) return;
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/saves/delete", { user, platform, titleId });
    if (state.saves.data) state.saves.data.backups = res.backups || [];
    const row = ((state.saves.data || {}).saves || []).find((r) => r.user === user && r.platform === platform && r.titleId === titleId);
    if (row) { row.hasBackup = false; row.backup = null; }
    toast(res.message, "ok");
    renderSaves();
  } catch (e) {
    toast(e.message, "err");
    if (btn) btn.disabled = false;
  }
}

async function deleteSavePs5(key, btn) {
  const parts = String(key || "").split("|");
  if (parts.length !== 3) return;
  const [user, platform, titleId] = parts;
  if (!confirm("Delete the " + titleId + " (" + platform.toUpperCase() + ") save on the PS5?\n\nThe app saves a fresh backup on this PC first. Only then it removes the save folder from the console" + (platform === "ps5" ? " and its rows from savedata.db." : ".") + " Close the game first.")) return;
  if (btn && btn.disabled) return;
  state.saves.deleteBusy = key;
  state.saves.deleteNote = "";
  renderSaves();
  try {
    const res = await postJSON("/api/saves/delete-ps5", { user, platform, title_id: titleId, confirm: true });
    state.saves.deleteNote = res.message || "Save deleted on the PS5. A backup is on this PC.";
    toast(state.saves.deleteNote, "ok");
  } catch (e) {
    state.saves.deleteNote = e.message;
    toast(e.message, "err");
  }
  state.saves.deleteBusy = "";
  await loadSaves(true);
  renderSaves();
}

async function showSaveFiles(key) {
  const parts = String(key || "").split("|");
  if (parts.length !== 3) return;
  const [user, platform, titleId] = parts;
  const modal = $("#preview-modal");
  const title = $("#preview-title");
  const body = $("#preview-body");
  if (!modal || !title || !body) return;
  title.textContent = titleId + " backup files";
  body.innerHTML = '<div class="empty-state"><span class="spinner"></span><b>Loading files...</b></div>';
  modal.hidden = false;
  try {
    const data = await api("/api/saves/files?user=" + encodeURIComponent(user) + "&platform=" + encodeURIComponent(platform) + "&titleId=" + encodeURIComponent(titleId));
    const files = data.files || [];
    body.innerHTML = files.length
      ? '<div class="table-wrap"><table class="table"><thead><tr><th>File</th><th>Size</th><th>Modified</th></tr></thead><tbody>' +
        files.map((f) => `<tr><td><span class="fname">${icon("file")}<span class="fname-text">${esc(f.name)}</span></span></td><td class="muted">${fmtBytes(f.size)}</td><td class="muted">${esc(f.modified || "")}</td></tr>`).join("") +
        "</tbody></table></div>"
      : '<div class="empty-state">' + icon("archive") + "<b>No files in this backup</b><span>The backup folder is empty.</span></div>";
  } catch (e) {
    body.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") + "<div><b>Cannot read the backup.</b><span>" + esc(e.message) + "</span></div></div>";
  }
}

/* ---------- screenshots and clips ---------- */

function renderMedia() {
  const m = state.media;
  const notice = $("#media-notice");
  if (notice) {
    if (m.error) {
      notice.hidden = false;
      notice.className = "notice warn";
      notice.innerHTML = icon("alert") + "<div><b>Cannot read captures from the PS5.</b><span>" + esc(m.error) + "</span></div>";
    } else {
      notice.hidden = true;
    }
  }
  const count = $("#media-count");
  if (count) count.textContent = m.loaded ? String(m.total || 0) : "";
  const list = $("#media-list");
  if (!list) return;
  if (m.loading && !m.loaded) {
    list.innerHTML = '<div class="skeleton skeleton-row"></div><div class="skeleton skeleton-row"></div>';
    return;
  }
  if (m.error) { list.innerHTML = ""; return; }
  const items = m.items || [];
  if (!items.length) {
    list.innerHTML = '<div class="empty-state">' + icon("eye") + "<b>No captures found</b><span>Take a screenshot or clip on the PS5, then press Refresh.</span></div>";
    return;
  }
  const shown = items.slice(0, 120);
  const playing = m.playing && items.some((x) => x.path === m.playing) ? m.playing : "";
  list.innerHTML = shown.map((it) => {
    const isVideo = it.kind === "video";
    const canPlay = isVideo && !!it.playable;
    const active = canPlay && playing === it.path;
    const thumb = it.previewable
      ? '<img loading="lazy" alt="" src="/api/files/preview?raw=1&path=' + encodeURIComponent(it.path) + '">'
      : (canPlay
        ? '<button class="media-play' + (active ? " active" : "") + '" type="button" data-media-play="' + esc(it.path) + '" title="' + (active ? "Stop the player" : "Play in the browser") + '" aria-label="' + (active ? "Stop the player" : "Play in the browser") + '">' + icon("play") + '</button>'
        : icon(isVideo ? "play" : "eye"));
    const notes = [];
    if (it.hdr) {
      notes.push(it.previewable ? "HDR, preview converted to JPEG on this PC" : "HDR (.jxr) preview works on Windows only");
    }
    if (isVideo) notes.push(canPlay ? (active ? "Playing in the browser" : "Press play to watch in the browser") : "This video format does not play in the browser; download it");
    return `
    <div class="media-item${active ? " is-open" : ""}">
      <div class="games-row media-row">
        <div class="media-thumb">${thumb}</div>
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(it.name)}</b><span class="badge ${it.kind === "photo" ? "b-blue" : "b-violet"}">${it.kind === "photo" ? "Screenshot" : "Video"}</span></div>
          <div class="games-row-sub muted small">${esc(it.titleId || it.folder || "PS5")} &middot; ${fmtBytes(it.size)}${it.modified ? " &middot; " + esc(it.modified) : ""}${notes.length ? " &middot; " + esc(notes.join("; ")) : ""}</div>
        </div>
        <div class="games-row-side">
          <a class="btn btn-ghost btn-icon btn-sm" href="/api/files/download?path=${encodeURIComponent(it.path)}" title="Download to this PC">${icon("download")}</a>
          <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-media-del="${esc(it.path)}" data-media-name="${esc(it.name)}" title="Delete on the PS5">${icon("trash")}</button>
        </div>
      </div>${active ? `
      <div class="media-player">
        <video controls autoplay playsinline preload="metadata" src="/api/files/preview?raw=1&path=${encodeURIComponent(it.path)}"></video>
        <div class="muted small">The clip is copied to this PC from the PS5, then it plays here. Use the download button to keep the original file.</div>
      </div>` : ""}
    </div>`;
  }).join("") + ((m.truncated || items.length > shown.length) ? '<div class="muted small">Showing ' + shown.length + " of " + (m.total || items.length) + " captures. Use the filter above to narrow the list.</div>" : "");
}

function toggleMediaPlay(path) {
  if (!state.media) return;
  state.media.playing = state.media.playing === path ? "" : path;
  renderMedia();
}

async function loadMedia() {
  const m = state.media;
  if (m.loading) return;
  m.loading = true;
  m.error = "";
  renderMedia();
  try {
    const kindSel = $("#media-kind");
    const kind = kindSel ? kindSel.value : "all";
    const data = await api("/api/media?kind=" + encodeURIComponent(kind));
    m.items = data.items || [];
    m.total = data.total || 0;
    m.counts = data.counts || {};
    m.truncated = !!data.truncated;
    m.loaded = true;
    if (m.playing && !m.items.some((x) => x.path === m.playing)) m.playing = "";
  } catch (e) {
    m.error = e.message;
    m.loaded = true;
  }
  m.loading = false;
  renderMedia();
}

async function deleteMedia(path, name, btn) {
  if (!confirm("Delete " + name + " on the PS5? This cannot be undone.")) return;
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    const res = await postJSON("/api/media/delete", { path });
    toast(res.message, "ok");
    state.media.items = (state.media.items || []).filter((x) => x.path !== path);
    state.media.total = Math.max(0, (state.media.total || 1) - 1);
    if (state.media.playing === path) state.media.playing = "";
    renderMedia();
  } catch (e) {
    toast(e.message, "err");
    if (btn) btn.disabled = false;
  }
}

/* ---------- back up all captures ---------- */

function mediaBackupRunning(job) {
  return !!(job && (job.active || job.state === "starting" || job.state === "running"));
}

function renderMediaBackup() {
  const m = state.media;
  const job = m.backupJob;
  const note = $("#media-backup-note");
  const start = $("#media-backup-start");
  const cancel = $("#media-backup-cancel");
  const running = mediaBackupRunning(job);
  if (start) start.disabled = running || !!m.backupBusy;
  if (cancel) cancel.hidden = !running;
  if (!note) return;
  if (!job || !job.state || job.state === "idle") {
    note.hidden = true;
    note.textContent = "";
    return;
  }
  const lines = [];
  const done = Number(job.filesDone || 0), total = Number(job.totalFiles || 0);
  const bytes = Number(job.bytesDone || 0), totalBytes = Number(job.totalBytes || 0);
  if (running) {
    const pct = total > 0 ? Math.round(Math.min(100, done / total * 100)) : 0;
    lines.push("Backing up captures: " + done + " of " + (total || "?") + " files - " + fmtBytes(bytes) + (totalBytes ? " / " + fmtBytes(totalBytes) : "") +
      (total > 0 ? " (" + pct + "%)" : "") +
      (job.speed > 0 ? " - " + fmtBytes(Math.round(job.speed)) + "/s" : "") +
      (job.eta != null ? " - ETA " + gameFmtEta(job.eta) : "") +
      (job.currentFile ? " - now " + job.currentFile : ""));
  } else {
    if (job.message) lines.push(job.message);
    else if (job.state === "done") lines.push("Saved " + (job.files || 0) + " capture(s), " + fmtBytes(job.bytes || 0) + (job.folder ? " - in " + job.folder : ""));
    else if (job.state === "cancelled") lines.push("Capture backup stopped.");
    else if (job.state === "error") lines.push("Capture backup failed.");
  }
  const fails = Array.isArray(job.failures) ? job.failures : [];
  if (fails.length) lines.push(fails.length + " file(s) failed: " + fails.map((f) => (f.name || "?") + " (" + (f.error || "failed") + ")").join("; "));
  note.hidden = !lines.length;
  note.innerHTML = lines.map(esc).join("<br>");
}

function stopMediaBackupPoll() {
  if (state.media.backupTimer) {
    clearTimeout(state.media.backupTimer);
    state.media.backupTimer = null;
  }
}

async function refreshMediaBackup(quiet) {
  let job = null;
  try {
    const res = await api("/api/media/backup/job");
    job = res.job || {};
    const prev = state.media.backupJob;
    state.media.backupJob = job;
    if (prev && mediaBackupRunning(prev) && !mediaBackupRunning(job)) {
      if (job.state === "done") toast(job.message || "Captures backed up.", "ok");
      else if (job.state === "error") toast(job.message || "Capture backup failed.", "err");
    }
  } catch (e) {
    if (!quiet) toast(e.message, "err");
  }
  renderMediaBackup();
  stopMediaBackupPoll();
  if (mediaBackupRunning(state.media.backupJob) && state.page === "media") {
    state.media.backupTimer = setTimeout(() => { refreshMediaBackup(true); }, 1000);
  }
}

async function startMediaBackup(btn) {
  if (state.media.backupBusy) return;
  state.media.backupBusy = true;
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/media/backup/start", { kind: "all" });
    state.media.backupJob = res.job || res;
    toast("Backing up all captures to this PC...", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  state.media.backupBusy = false;
  renderMediaBackup();
  if (mediaBackupRunning(state.media.backupJob)) refreshMediaBackup(true);
}

async function cancelMediaBackup() {
  try {
    const res = await postJSON("/api/media/backup/cancel", {});
    if (res.job) state.media.backupJob = res.job;
    toast(res.message || "Stopping the capture backup...", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  renderMediaBackup();
}

/* ---------- FPKG conversion with PS5 Dump Forge ---------- */

function forgeFormatLabel(fmt) {
  return fmt === "ffpkg" ? "FFPKG (.ffpkg)" : fmt === "exfat" ? "exFAT (.exfat)" : "FPKG (.pkg)";
}

function renderForge() {
  const f = state.forge || {};
  const c = f.data || {};
  const active = !!c.active;
  const d = (state.games && state.games.data) || {};
  const folders = (d.pcDumps || [])
    .filter((x) => x && x.isDump && !(x.isDlc || x.kind === "dlc"))
    .slice()
    .sort((a, b) => String(a.infoTitle || a.folder || "").localeCompare(String(b.infoTitle || b.folder || "")));
  const sel = $("#forge-folder");
  if (sel) {
    const prev = sel.value;
    const sig = folders.map((x) => [x.folder, x.infoTitle || "", x.bytes || 0].join("|")).join(";");
    if (sel.dataset.sig !== sig) {
      sel.dataset.sig = sig;
      if (!folders.length) sel.innerHTML = '<option value="">No game dump folders on this PC</option>';
      else sel.innerHTML = folders.map((x) => {
        const label = (x.infoTitle && x.infoTitle !== x.folder) ? x.infoTitle + " — " + x.folder : x.folder;
        return '<option value="' + esc(x.folder) + '">' + esc(label + " (" + fmtBytes(x.bytes || 0) + ")") + "</option>";
      }).join("");
      if (prev && folders.some((x) => x.folder === prev)) sel.value = prev;
      else if (c.folder && folders.some((x) => x.folder === c.folder)) sel.value = c.folder;
    }
    if (active && c.folder && sel.value !== c.folder) sel.value = c.folder;
    sel.disabled = active || !folders.length;
  }
  const fmtSel = $("#forge-format");
  if (fmtSel) {
    if (active && c.format && fmtSel.value !== c.format) fmtSel.value = c.format;
    fmtSel.disabled = active;
  }
  const start = $("#forge-start");
  const cancel = $("#forge-cancel");
  if (cancel) { cancel.hidden = !active; cancel.disabled = !active; }
  if (start) {
    start.disabled = active || !folders.length;
    const html = active ? '<span class="spinner"></span><span>Converting...</span>' : icon("play") + "<span>Convert</span>";
    if (start.innerHTML !== html) start.innerHTML = html;
  }
  const box = $("#forge-result");
  if (!box) return;
  const st = c.state || "idle";
  if (active || st === "preparing" || st === "running") {
    const total = Number(c.total || 0), done = Number(c.done || 0);
    const pct = total > 0 ? Math.max(0, Math.min(100, done / total * 100)) : 0;
    const indet = st === "preparing" || total <= 0;
    const speed = Number(c.speed || 0);
    const stage = c.stageLabel || "";
    const left = indet ? (c.message || "Starting...") : (stage || "Converting") + " — " + fmtBytes(done) + " / " + fmtBytes(total);
    const meta = [];
    if (!indet && speed > 0) meta.push("Speed " + gameFmtSpeed(speed));
    if (!indet && c.eta != null) meta.push("ETA " + gameFmtEta(c.eta));
    if (c.formatLabel) meta.push(c.formatLabel);
    box.innerHTML = '<div class="progress-line"><span>' + esc(left) + '</span><span class="progress-pct">' + (indet ? "" : pct.toFixed(1) + "%") + "</span></div>"
      + '<div class="bar big"><div class="bar-fill' + (indet ? " indeterminate" : "") + '" style="width:' + (indet ? 35 : pct.toFixed(1)) + '%"></div></div>'
      + '<div class="q-meta"><span>' + esc(meta.join(" · ")) + '</span><span class="q-msg">' + esc(c.outputName || "") + "</span></div>";
    return;
  }
  if (st === "done") {
    box.innerHTML = '<div class="notice" style="margin:0">' + icon("check") + "<div><b>" + esc(c.formatLabel || forgeFormatLabel(c.format)) + " ready</b><span>" + esc(c.message || "") + "</span><span>Saved as <code>" + esc(c.outputName || "") + "</code>" + (c.outputBytes ? " &middot; " + fmtBytes(c.outputBytes) : "") + "</span></div></div>";
    return;
  }
  if (st === "error") {
    box.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") + "<div><b>Conversion failed.</b><span>" + esc(c.error || c.message || "") + "</span></div></div>";
    return;
  }
  if (st === "cancelled") {
    box.innerHTML = '<span class="muted small">' + esc(c.message || "Conversion cancelled.") + "</span>";
    return;
  }
  box.innerHTML = '<span class="muted small">Pick a dump on this PC, choose the format, then press Convert. FPKG (.pkg) is for installing; FFPKG and exFAT are for ShadowMountPlus. The PS5 Dump Forge PC tool downloads to <code>data/tools</code> on first use.</span>';
}

async function refreshForge() {
  let c;
  try {
    c = await api("/api/games/forge");
  } catch (e) {
    return;
  }
  state.forge.data = c;
  renderForge();
  if (c.active || c.state === "preparing") startForgePolling();
  else stopForgePolling();
}

function startForgePolling() {
  if (state.forge.timer) return;
  state.forge.timer = setInterval(async () => {
    if (state.page !== "games") { stopForgePolling(); return; }
    let c;
    try {
      c = await api("/api/games/forge");
    } catch (e) {
      return;
    }
    state.forge.data = c;
    renderForge();
    if (!c.active && c.state !== "preparing") stopForgePolling();
  }, 1000);
}

function stopForgePolling() {
  if (state.forge.timer) {
    clearInterval(state.forge.timer);
    state.forge.timer = null;
  }
}

async function startForge() {
  const sel = $("#forge-folder");
  const fmtSel = $("#forge-format");
  const folder = sel ? sel.value : "";
  const format = fmtSel ? fmtSel.value : "pkg";
  if (!folder) {
    toast("Pick a game dump folder on this PC first.", "err");
    return;
  }
  const send = (overwrite) => postJSON("/api/games/forge/start", { folder, format, overwrite });
  try {
    let res;
    try {
      res = await send(false);
    } catch (e) {
      if (e.data && e.data.exists) {
        if (!confirm("The output file already exists on this PC. Replace it?")) return;
        res = await send(true);
      } else {
        throw e;
      }
    }
    state.forge.folder = folder;
    state.forge.format = format;
    state.forge.data = res.status || res;
    renderForge();
    startForgePolling();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function cancelForge() {
  try {
    const res = await postJSON("/api/games/forge/cancel", {});
    if (res.status) state.forge.data = res.status;
    toast(res.message || "Stopping the conversion...", "ok");
    renderForge();
    startForgePolling();
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- dump health check and DLC dump ---------- */

function renderDumpCheck() {
  const box = $("#dumpcheck-result");
  if (!box) return;
  const c = state.dumpcheck || {};
  const btn = $("#dumpcheck-run");
  const running = !!c.active || c.state === "running" || c.state === "starting";
  if (btn && !running) {
    btn.disabled = false;
    btn.innerHTML = icon("shield") + "<span>Check dumps</span>";
  }
  if (running) {
    const total = Number(c.total || 0), done = Number(c.done || 0);
    const pct = total > 0 ? Math.round(done / total * 100) : 35;
    box.innerHTML = '<div class="muted small">' + esc(c.message || "Checking dumps...") + '</div><div class="bar" style="margin-top:8px"><div class="bar-fill' + (total > 0 ? "" : " indeterminate") + '" style="width:' + pct + '%"></div></div>';
    return;
  }
  if (!c.result && c.state !== "error" && c.state !== "cancelled") {
    box.innerHTML = '<span class="muted small">No check run yet. Press Check dumps to look at the dumps saved on this PC.</span>';
    return;
  }
  if (c.state === "cancelled") {
    box.innerHTML = '<span class="muted small">' + esc(c.message || "Health check cancelled.") + "</span>";
    return;
  }
  if (c.state === "error") {
    box.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") + "<div><b>Health check failed.</b><span>" + esc(c.error || c.message || "") + "</span></div></div>";
    return;
  }
  const r = c.result || {};
  const folders = r.folders || [];
  const dups = r.duplicates || [];
  const rows = folders.map((f) => {
    const kind = f.kind === "dlc" ? ' <span class="badge b-pink">DLC</span>' : (f.kind === "game" ? ' <span class="badge b-blue">Game</span>' : "");
    const issues = (f.issues || []).length ? f.issues.map(esc).join("; ") : "no problems found";
    return `<div class="dc-row"><div class="qi-title"><b>${esc(f.folder)}${kind}</b><span>${f.files} files &middot; ${fmtBytes(f.bytes)} &middot; ${issues}</span></div></div>`;
  }).join("");
  const dupRows = dups.map((g) => {
    const first = (g.files || [])[0] || {};
    return `<div class="dc-row"><div class="qi-title"><b>${esc(first.file || "file")} <span class="badge b-amber">${g.count} copies &middot; ${fmtBytes(g.wasted || 0)} wasted</span></b><span>${(g.files || []).slice(0, 4).map((x) => esc(x.folder)).join(", ")}${g.count > 4 ? " ..." : ""}</span></div></div>`;
  }).join("");
  box.innerHTML = '<div class="dc-summary"><b>' + esc(r.message || "") + "</b></div>" + rows +
    (dupRows ? '<div class="dc-head">Duplicate files across dumps (you can remove the extra copies in the PC dumps list)</div>' + dupRows : "");
}

async function refreshDumpCheck() {
  let c;
  try {
    c = await api("/api/games/check");
  } catch (e) {
    return;
  }
  state.dumpcheck = Object.assign({}, state.dumpcheck, c);
  renderDumpCheck();
  if (c.active || c.state === "running") startDumpCheckPolling();
  else stopDumpCheckPolling();
}

function startDumpCheckPolling() {
  if (state.dumpcheck.timer) return;
  state.dumpcheck.timer = setInterval(async () => {
    if (state.page !== "games") {
      stopDumpCheckPolling();
      return;
    }
    let c;
    try {
      c = await api("/api/games/check");
    } catch (e) {
      return;
    }
    state.dumpcheck = Object.assign({}, state.dumpcheck, c);
    renderDumpCheck();
    if (!c.active && c.state !== "running") stopDumpCheckPolling();
  }, 900);
}

function stopDumpCheckPolling() {
  if (state.dumpcheck && state.dumpcheck.timer) {
    clearInterval(state.dumpcheck.timer);
    state.dumpcheck.timer = null;
  }
}

async function startDumpCheck(btn) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  }
  try {
    const res = await postJSON("/api/games/check", {});
    state.dumpcheck = Object.assign({}, state.dumpcheck, res);
    renderDumpCheck();
    startDumpCheckPolling();
  } catch (e) {
    toast(e.message, "err");
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = icon("shield") + "<span>Check dumps</span>";
    }
  }
}

const DUMPCOMPARE_KIND = { size: "Size differs", hash: "Hash differs", missing_on_ps5: "Missing on PS5", extra_on_ps5: "Extra on PS5" };

function renderDumpCompare() {
  const box = $("#dumpcompare-result");
  if (!box) return;
  const c = state.dumpcompare || {};
  const running = !!c.active || c.state === "running" || c.state === "starting";
  const cancel = $("#dumpcompare-cancel");
  if (cancel) cancel.hidden = !running;
  if (running) {
    const total = Number(c.total || 0), done = Number(c.done || 0);
    const pct = total > 0 ? Math.min(100, Math.round(done / total * 100)) : 35;
    const p = Number(c.bytesDone || 0), pt = Number(c.bytesTotal || 0);
    box.innerHTML = '<div><b>' + esc(c.folder || "Dump") + '</b> &middot; ' + esc(c.message || "Comparing...") + (c.currentFile ? ' <span class="muted small">' + esc(c.currentFile) + '</span>' : "") + '</div>'
      + '<div class="bar" style="margin-top:8px"><div class="bar-fill' + (total > 0 ? "" : " indeterminate") + '" style="width:' + pct + '%"></div></div>'
      + '<div class="muted small" style="margin-top:6px">' + done + ' of ' + total + ' files' + (pt ? ' &middot; ' + fmtBytes(p) + ' of ' + fmtBytes(pt) : '') + '</div>';
    return;
  }
  if (!c.result && c.state !== "error" && c.state !== "cancelled") {
    box.innerHTML = '<span class="muted small">No compare run yet. The PC dump and its copy on the PS5 must both exist.</span>';
    return;
  }
  if (c.state === "cancelled") {
    box.innerHTML = '<span class="muted small">' + esc(c.message || "Compare stopped.") + '</span>';
    return;
  }
  if (c.state === "error") {
    box.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") + '<div><b>Compare failed.</b><span>' + esc(c.error || c.message || "") + '</span></div></div>';
    return;
  }
  const r = c.result || {};
  const badge = r.ok
    ? '<span class="badge b-green">All match</span>'
    : (Number(r.mismatches || 0) === 0 && Number(r.hashSkipped || 0) > 0
      ? '<span class="badge b-amber">Hashes skipped</span>'
      : '<span class="badge b-amber">Differences found</span>');
  const rows = (r.mismatchRows || []).map((m) => '<div class="dc-row"><div class="qi-title"><b>' + esc(m.file) + ' <span class="badge b-amber">' + esc(DUMPCOMPARE_KIND[m.kind] || m.kind) + '</span></b><span>' + esc(m.detail || "") + '</span></div></div>').join("");
  const skipped = (r.skippedRows || []).map((s) => '<div class="dc-row"><div class="qi-title"><b>' + esc(s.file) + ' <span class="badge b-gray">Hash skipped</span></b><span>' + esc(s.reason || "") + '</span></div></div>').join("");
  const where = r.ps5Path ? ' <span class="muted small">PS5: ' + esc(r.ps5Path) + '</span>' : "";
  box.innerHTML = '<div class="dc-summary"><b>' + esc(c.message || "") + '</b> ' + badge + where + '</div>'
    + '<div class="muted small" style="margin-top:6px">PC files: ' + Number(r.pcFiles || 0) + ' &middot; PS5 files: ' + Number(r.ps5Files || 0) + ' &middot; hash matches: ' + Number(r.matches || 0) + '</div>'
    + rows + skipped;
}

async function refreshDumpCompare() {
  let c;
  try {
    c = await api("/api/games/compare");
  } catch (e) {
    return;
  }
  state.dumpcompare = Object.assign({}, state.dumpcompare, c);
  renderDumpCompare();
  if (c.active || c.state === "running" || c.state === "starting") startDumpComparePolling();
  else stopDumpComparePolling();
}

function startDumpComparePolling() {
  if (state.dumpcompare.timer) return;
  state.dumpcompare.timer = setInterval(async () => {
    if (state.page !== "games") {
      stopDumpComparePolling();
      return;
    }
    let c;
    try {
      c = await api("/api/games/compare");
    } catch (e) {
      return;
    }
    state.dumpcompare = Object.assign({}, state.dumpcompare, c);
    renderDumpCompare();
    if (!c.active && c.state !== "running" && c.state !== "starting") stopDumpComparePolling();
  }, 900);
}

function stopDumpComparePolling() {
  if (state.dumpcompare && state.dumpcompare.timer) {
    clearInterval(state.dumpcompare.timer);
    state.dumpcompare.timer = null;
  }
}

async function startGameCompare(folder) {
  state.dumpcompare = Object.assign({}, state.dumpcompare, {
    folder, active: true, state: "starting", result: null, error: "", message: "Starting the compare...", total: 0, done: 0,
  });
  renderDumpCompare();
  const box = $("#dumpcompare-result");
  if (box && box.scrollIntoView) box.scrollIntoView({ block: "nearest" });
  try {
    const res = await postJSON("/api/games/compare", { folder });
    state.dumpcompare = Object.assign({}, state.dumpcompare, res);
    renderDumpCompare();
    startDumpComparePolling();
  } catch (e) {
    toast(e.message, "err");
    state.dumpcompare = Object.assign({}, state.dumpcompare, { active: false, state: "error", error: e.message });
    renderDumpCompare();
  }
}

async function cancelGameCompare() {
  try {
    const res = await postJSON("/api/games/compare/cancel", {});
    state.dumpcompare = Object.assign({}, state.dumpcompare, res);
    renderDumpCompare();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function startDlcDump(titleId, btn) {
  const g = state.games;
  const d = g.data || {};
  const t = (d.titles || []).find((x) => x.titleId === titleId);
  if (!t) return;
  const list = (t.addcontList || []).map((x) => x.label + (x.bytes ? " (" + fmtBytes(x.bytes) + ")" : "")).join(", ");
  if (!confirm("Dump only the DLC of " + t.title + " to the destination on the PS5? DLC folders: " + list)) return;
  const send = (overwrite) => postJSON("/api/games/dump-dlc", { titleId, target: g.target, overwrite });
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
  }
  try {
    let res;
    try {
      res = await send(!!g.replace);
    } catch (e) {
      if (e.data && e.data.exists) {
        if (!confirm("A DLC dump of this title is already on the PS5. Replace it?")) return;
        res = await send(true);
      } else {
        throw e;
      }
    }
    toast(res.message, "ok");
    await loadGames();
  } catch (e) {
    toast(e.message, "err");
  }
  if (btn && document.body.contains(btn)) btn.disabled = false;
}

/* ---------- services page, ShadowMountPlus, nanoDNS, plugins ---------- */

async function loadServices() {
  const st = state.services;
  if (st.loading) return;
  st.loading = true;
  const comp = $("#svc-companions");
  if (comp && !st.data) comp.innerHTML = skeletonCards(4, "skeleton-svc");
  try {
    const [data, nd, pl] = await Promise.all([
      api("/api/services"),
      api("/api/nanodns").catch((e) => ({ ok: false, error: e.message })),
      api("/api/hen/plugins").catch((e) => ({ ok: false, error: e.message })),
    ]);
    st.data = data;
    st.nanodns = nd;
    st.plugins = pl;
    st.loaded = true;
    st.error = "";
  } catch (e) {
    st.error = e.message;
    st.data = null;
  }
  st.loading = false;
  renderServices();
}

function renderServices() {
  const st = state.services;
  const comp = $("#svc-companions");
  if (comp) {
    if (st.error) {
      comp.innerHTML = '<div class="notice warn" style="margin:0;grid-column:1/-1">' + icon("alert") + "<div><b>Cannot check the PS5 services.</b><span>" + esc(st.error) + "</span></div>" + '<button class="btn btn-soft btn-sm" data-goto="settings">Open Settings</button></div>';
    } else if (!st.data) {
      comp.innerHTML = skeletonCards(4, "skeleton-svc");
    } else {
      const host = st.data.host || "";
      const items = st.data.companions || [];
      comp.innerHTML = items.map((c) => `
        <div class="svc ${c.up ? "up" : "down"}">
          <span class="svc-dot ${c.up ? "up" : "down"}"></span>
          <div class="svc-text">
            <div class="svc-name">${esc(c.name)}${c.version ? " v" + esc(c.version) : ""}</div>
            <div class="svc-port" title="${esc(c.note)}">${esc(host)}:${c.port}${c.up ? "" : " - off"}</div>
          </div>
          ${c.up && c.url ? `<a class="btn btn-ghost btn-sm btn-link-open" href="${esc(c.url)}" target="_blank" rel="noopener" title="${esc(c.note)}">${icon("link")}<span>Open</span></a>` : ""}
        </div>`).join("");
    }
  }
  renderDetected();
  renderShadowMount();
  renderNanoDns();
  renderPlugins();
}

function renderDetected() {
  const box = $("#svc-detected");
  if (!box) return;
  const d = state.services.data && state.services.data.detected;
  if (!d) { box.innerHTML = ""; return; }
  if (!d.ok) {
    box.innerHTML = '<span class="muted small">' + esc(d.error || "The shell server is off. Turn on shsrv to see the running payloads.") + "</span>";
    return;
  }
  const rows = d.payloads || [];
  if (!rows.length) { box.innerHTML = '<span class="muted small">No known payload names in the process list.</span>'; return; }
  box.innerHTML = rows.map((p) => {
    const cls = p.role === "hen" ? "b-green" : p.role === "kernel" ? "b-amber" : p.role === "service" ? "b-gray" : "b-blue";
    const pids = (p.pids || []).filter((n) => n > 0).map((n) => "PID " + n).join(", ");
    return `<span class="badge ${cls}" title="${esc((p.cmds || []).join(", "))}${pids ? " - " + pids : ""}">${esc(p.label)}</span>`;
  }).join("");
}

function renderShadowMount() {
  const pill = $("#sm-pill");
  const notice = $("#sm-notice");
  const info = $("#sm-info");
  const gamesBox = $("#sm-games");
  const storageBox = $("#sm-storage");
  if (!pill) return;
  const sm = state.services.data && state.services.data.shadowmount;
  if (!sm) {
    pill.className = "badge b-gray"; pill.textContent = "Not checked";
    notice.hidden = true; info.textContent = ""; gamesBox.innerHTML = ""; storageBox.innerHTML = "";
    return;
  }
  if (!sm.up) {
    pill.className = "badge b-gray"; pill.textContent = "Offline";
    notice.hidden = false; notice.className = "notice warn";
    notice.innerHTML = icon("alert") + "<div><b>ShadowMountPlus API is not answering.</b><span>" + esc(sm.error || "") + "</span></div>";
    info.textContent = ""; gamesBox.innerHTML = ""; storageBox.innerHTML = "";
    return;
  }
  notice.hidden = true;
  pill.className = "badge b-green";
  pill.textContent = "API v" + (sm.api_version || 1) + (sm.version ? " - " + sm.version : "");
  const bits = [];
  bits.push((sm.game_count || 0) + " games (" + (sm.mounted_count || 0) + " mounted)");
  bits.push((sm.image_count || 0) + " images (" + (sm.images_mounted || 0) + " mounted)");
  if (sm.scan_paths && sm.scan_paths.length) bits.push("scan paths: " + sm.scan_paths.join(", "));
  const st = sm.settings || {};
  if (st.fakelib_default_mode) bits.push("fakelib: " + st.fakelib_default_mode);
  if (typeof st.allow_lan_access === "boolean") bits.push("LAN access " + (st.allow_lan_access ? "on" : "off"));
  info.textContent = bits.join(" \u00b7 ") + ((sm.errors && sm.errors.length) ? " \u00b7 Some data could not be read: " + sm.errors.join(" ") : "");
  const games = sm.games || [];
  if (!games.length) {
    gamesBox.innerHTML = '<div class="empty-state">' + icon("disc") + "<b>No managed games</b><span>ShadowMountPlus found no game folder or image. Put dumps in a scan path, then press Scan games.</span></div>";
  } else {
    gamesBox.innerHTML = games.map((g) => {
      const badges = [];
      if (g.mounted) badges.push('<span class="badge b-green">Mounted</span>');
      if (g.source_type) badges.push('<span class="badge b-gray">' + esc(g.source_type) + (g.image_type ? " \u00b7 " + esc(g.image_type) : "") + "</span>");
      if (g.version) badges.push('<span class="badge b-blue">' + esc(g.version) + "</span>");
      if (g.platform) badges.push('<span class="badge b-cyan">' + esc(String(g.platform).toUpperCase()) + "</span>");
      let action = "";
      if (g.source_type === "pkg") action = '<span class="muted small">Installed PKG</span>';
      else if (g.mounted && g.can_unmount !== false) action = `<button class="btn btn-soft btn-sm" type="button" data-sm-unmount="${esc(g.title_id)}">${icon("stop")}<span>Unmount</span></button>`;
      else if (g.can_mount) action = `<button class="btn btn-primary btn-sm" type="button" data-sm-mount="${esc(g.title_id)}">${icon("play")}<span>Mount</span></button>`;
      return `<div class="games-row">
        <div class="games-row-text">
          <div class="games-row-title"><b>${esc(g.name)}</b> ${badges.join("")}</div>
          <div class="games-row-sub muted small">${esc(g.title_id)}${g.path ? " \u00b7 " + esc(g.path) : ""}</div>
        </div>
        <div class="games-row-side">${action}</div>
      </div>`;
    }).join("");
  }
  const mounts = sm.storage || [];
  if (mounts.length) {
    storageBox.innerHTML = '<div class="store-versions-head" style="margin-top:12px"><b>Storage</b><span class="muted small">From the ShadowMountPlus storage API.</span></div>' +
      mounts.map((m) => `<div class="sm-storage-row"><b>${esc(m.mount_point || m.source || "?")}</b><span>${esc(m.filesystem || "")}${m.remote ? " \u00b7 remote" : ""}${m.read_only ? " \u00b7 read-only" : ""}</span><span>${fmtBytes(m.available_bytes || m.free_bytes || 0)} free of ${fmtBytes(m.total_bytes || 0)}</span></div>`).join("");
  } else {
    storageBox.innerHTML = "";
  }
}

function renderNanoDns() {
  const pill = $("#nd-pill");
  const summary = $("#nd-summary");
  const text = $("#nd-text");
  const log = $("#nd-log");
  if (!pill) return;
  const nd = state.services.nanodns;
  if (!nd) { pill.className = "badge b-gray"; pill.textContent = "Not loaded"; summary.textContent = ""; if (log) log.hidden = true; return; }
  if (nd.ok === false) {
    pill.className = "badge b-red"; pill.textContent = "Error";
    summary.textContent = nd.error || "Cannot read nanoDNS from the PS5.";
    if (log) log.hidden = true;
    return;
  }
  pill.className = nd.exists ? "badge b-green" : "badge b-amber";
  pill.textContent = nd.exists ? "Found on PS5" : "Defaults (no ini yet)";
  const sum = nd.summary || {};
  const g = sum.general || {};
  const bits = [];
  bits.push((sum.overrides || 0) + " override rule" + ((sum.overrides || 0) === 1 ? "" : "s"));
  bits.push((sum.exceptions || 0) + " exception" + ((sum.exceptions || 0) === 1 ? "" : "s"));
  if (sum.upstreams && sum.upstreams.length) bits.push("upstream: " + sum.upstreams.join(", "));
  if (g.bind) bits.push("bind " + g.bind);
  if (g.bind6) bits.push("bind6 " + g.bind6);
  if (g.quiet !== undefined) bits.push("quiet=" + g.quiet);
  summary.textContent = bits.join(" \u00b7 ") + (nd.exists ? "" : " \u00b7 The file is not on the PS5 yet; Save writes a new one.");
  if (text && document.activeElement !== text) text.value = nd.text || "";
  if (log) {
    if (state.services.ndLogOpen) {
      log.hidden = false;
      log.textContent = nd.log ? nd.log : (nd.log_lines ? "(the log is empty)" : "No /data/nanodns/nanodns.log on the PS5 now.");
    } else {
      log.hidden = true;
    }
  }
}

function renderPlugins() {
  const box = $("#plug-list");
  if (!box) return;
  const pl = state.services.plugins;
  if (!pl) { box.innerHTML = ""; return; }
  if (pl.ok === false) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot read the plugin folders.</b><span>" + esc(pl.error || "") + "</span></div></div>";
    return;
  }
  const row = (item) => `<div class="games-row">
      <div class="games-row-text">
        <div class="games-row-title"><b>${esc(item.name)}</b>${item.dir ? ' <span class="badge b-gray">Folder</span>' : ""}</div>
        <div class="games-row-sub muted small">${esc(item.path)}${item.dir ? "" : " \u00b7 " + fmtBytes(item.size || 0)}</div>
      </div>
      <div class="games-row-side"><button class="btn btn-soft btn-sm danger" type="button" data-plugin-del="${esc(item.path)}">${icon("trash")}<span>Remove</span></button></div>
    </div>`;
  const parts = [];
  parts.push(`<div class="store-versions-head"><b>${esc(pl.plugins_path || "/data/etaHEN/plugins")}</b><span class="muted small">${pl.plugins_exists ? "Global plugins" : "Folder not found on the PS5"}</span></div>`);
  if (pl.plugins && pl.plugins.length) parts.push(pl.plugins.map(row).join(""));
  else if (pl.plugins_exists) parts.push('<span class="muted small">No plugin files in this folder.</span>');
  const folders = pl.game_plugins || [];
  parts.push(`<div class="store-versions-head" style="margin-top:12px"><b>${esc(pl.game_path || "/data/etaHEN/game_plugins")}</b><span class="muted small">${pl.game_exists ? folders.length + " game plugin folder" + (folders.length === 1 ? "" : "s") : "Folder not found on the PS5"}</span></div>`);
  for (const folder of folders) {
    const files = folder.files || [];
    parts.push(`<div class="games-row"><div class="games-row-text"><div class="games-row-title"><b>${esc(folder.name)}</b> <span class="badge b-blue">${files.length} file${files.length === 1 ? "" : "s"}</span></div><div class="games-row-sub muted small">${esc(folder.path)}</div></div></div>`);
    if (files.length) parts.push(files.map(row).join(""));
  }
  box.innerHTML = parts.join("");
}

async function smAction(action, titleId, btn) {
  if (btn) {
    if (btn.disabled) return;
    btn.disabled = true;
    btn.dataset.old = btn.innerHTML;
    btn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
  }
  try {
    const body = { action };
    if (titleId) body.title_id = titleId;
    const res = await postJSON("/api/shadowmount/action", body);
    toast(res.message || "Done.", "ok");
    if (state.services.data && res.shadowmount) state.services.data.shadowmount = res.shadowmount;
    renderServices();
  } catch (e) {
    toast(e.message, "err");
    if (btn) { btn.disabled = false; btn.innerHTML = btn.dataset.old || "Retry"; }
  }
}

async function toggleSmLog() {
  const pre = $("#sm-log");
  if (!pre) return;
  state.services.smLogOpen = !state.services.smLogOpen;
  if (!state.services.smLogOpen) { pre.hidden = true; return; }
  pre.hidden = false;
  pre.textContent = "Loading the ShadowMountPlus debug log...";
  try {
    const data = await api("/api/shadowmount/log?kind=debug");
    pre.textContent = data.text || "(the log is empty)";
  } catch (e) {
    pre.textContent = e.message;
  }
}

async function saveNanoDns(btn) {
  const text = $("#nd-text");
  if (!text) return;
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Saving...</span>';
  try {
    const res = await postJSON("/api/nanodns/save", { text: text.value });
    toast(res.message || "Saved.", "ok");
    if (state.services.nanodns) {
      state.services.nanodns.text = res.text || text.value;
      state.services.nanodns.summary = res.summary || state.services.nanodns.summary;
      state.services.nanodns.exists = true;
    }
    renderNanoDns();
  } catch (e) {
    toast(e.message, "err");
  }
  if (document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
}

async function deletePlugin(path, btn) {
  if (!confirm("Remove " + path.split("/").pop() + " from the PS5?")) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/hen/plugins/delete", { path });
    toast(res.message || "Removed.", "ok");
    state.services.plugins = await api("/api/hen/plugins").catch(() => state.services.plugins);
    renderServices();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

async function loadConsoles() {
  const box = $("#consoles-list");
  if (!box) return;
  let data;
  try {
    data = await api("/api/consoles");
  } catch (e) {
    box.innerHTML = "";
    return;
  }
  const list = data.consoles || [];
  const current = String(data.host || "").toLowerCase();
  if (!list.length) {
    box.innerHTML = '<div class="muted small">No saved console profiles yet. Add the address above as a profile to switch to it quickly later.</div>';
    return;
  }
  box.innerHTML = list.map((c) => {
    const inUse = String(c.host || "").toLowerCase() === current;
    return `<div class="games-row">
      <div class="games-row-text">
        <div class="games-row-title"><b>${esc(c.name)}</b>${inUse ? ' <span class="badge b-green">In use</span>' : ""}</div>
        <div class="games-row-sub muted small">${esc(c.host)}</div>
      </div>
      <div class="games-row-side">
        ${inUse ? "" : `<button class="btn btn-primary btn-sm" type="button" data-console-switch="${esc(c.host)}">${icon("check")}<span>Use</span></button>`}
        <button class="btn btn-soft btn-sm danger" type="button" data-console-del="${esc(c.host)}">${icon("trash")}<span>Remove</span></button>
      </div>
    </div>`;
  }).join("");
}

async function consoleAction(action, extra) {
  const body = Object.assign({ action }, extra || {});
  if (action === "add") {
    const nameEl = $("#console-name");
    const hostEl = $("#console-host");
    body.name = nameEl ? nameEl.value.trim() : "";
    body.host = (hostEl && hostEl.value.trim()) || (state.config && state.config.host) || "";
    if (!body.host) { toast("Enter the console address first, or set it in PS5 connection above.", "err"); return; }
  }
  try {
    const res = await postJSON("/api/consoles", body);
    toast(res.message || "Done.", "ok");
    if (res.config) state.config = res.config;
    if (action === "add") {
      if ($("#console-host")) $("#console-host").value = "";
      if ($("#console-name")) $("#console-name").value = "";
    }
    if (action === "switch") {
      await loadSettings();
      refreshStatus();
      refreshPkgStatus();
    } else {
      await loadConsoles();
    }
  } catch (e) {
    toast(e.message, "err");
  }
}

async function checkPkgQueue(btn) {
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>';
  try {
    state.pkgPreflight = await postJSON("/api/pkg/preflight", {});
    renderPkgPreflight();
  } catch (e) {
    toast(e.message, "err");
  }
  btn.disabled = false;
  btn.innerHTML = old;
}

function renderPkgPreflight() {
  const box = $("#pkg-preflight-box");
  if (!box) return;
  const d = state.pkgPreflight;
  if (!d) { box.hidden = true; return; }
  const warn = d.warnings || [];
  box.hidden = false;
  box.className = "notice " + (warn.length ? "warn" : "soft");
  const items = (d.items || []).map((i) => i.name + (i.kind ? " (" + i.kind + ")" : ""));
  const lines = [];
  lines.push("<b>" + esc(warn.length ? "Queue check found a problem." : "Queue check passed.") + "</b>");
  const notes = (d.notes || []).join(" ");
  lines.push("<span>" + esc(notes + (items.length ? " Order: " + items.join(", ") + "." : "")) + "</span>");
  if (d.order_note) lines.push("<span>" + esc(d.order_note) + "</span>");
  if (warn.length) lines.push("<ul>" + warn.map((w) => "<li>" + esc(w) + "</li>").join("") + "</ul>");
  box.innerHTML = icon(warn.length ? "alert" : "shield") + "<div>" + lines.join(" ") + "</div>";
}

/* ---------- cheats ---------- */

function cheatTitle(titleId) {
  const titles = (state.cheats.ctx && state.cheats.ctx.titles) || [];
  return titles.find((t) => t.titleId === titleId) || null;
}

function cheatFileFromEl(el) {
  return {
    source: el.dataset.cheatSource || "",
    format: el.dataset.cheatFormat || "",
    file: el.dataset.cheatFile || "",
  };
}

function cheatVersionState(entryVersion, installed) {
  if (!entryVersion) return "any";
  if (!installed) return "unknown";
  const parts = (text) => {
    const out = [];
    let value = -1;
    for (const ch of String(text || "")) {
      if (ch >= "0" && ch <= "9") { value = (value < 0 ? 0 : value) * 10 + (ch.charCodeAt(0) - 48); continue; }
      if (value >= 0) out.push(value);
      value = -1;
      if (ch !== ".") return out;
    }
    if (value >= 0) out.push(value);
    return out;
  };
  return parts(entryVersion).join(".") === parts(installed).join(".") ? "match" : "other";
}

function cheatRow(entry, opts) {
  const o = opts || {};
  const sourceCls = entry.source === "etahen" ? "b-blue" : entry.source === "goldhen" ? "b-violet" : "b-green";
  const badges = [
    '<span class="badge ' + sourceCls + '">' + esc(entry.sourceName || entry.source) + "</span>",
    '<span class="badge b-gray">' + esc(String(entry.format || "").toUpperCase()) + "</span>",
  ];
  if (entry.version) badges.push('<span class="badge ' + (o.match === "match" ? "b-green" : "b-gray") + '">v' + esc(entry.version) + "</span>");
  if (entry.extra) badges.push('<span class="badge b-gray" title="Process or source in the file name">' + esc(entry.extra) + "</span>");
  const attrs = ' data-cheat-source="' + esc(entry.source) + '" data-cheat-format="' + esc(entry.format) + '" data-cheat-file="' + esc(entry.file) + '"';
  const disabled = o.disabled ? " disabled" : "";
  const title = o.disabled && o.why ? ' title="' + esc(o.why) + '"' : "";
  return `
    <div class="snap-row cheat-row">
      <div class="snap-main">
        <b class="fname mono">${esc(entry.file)}</b>
        <span>${badges.join("")}</span>
        <span class="muted small">${esc(entry.game || "")}${o.note ? " · " + esc(o.note) : ""}</span>
      </div>
      <div class="snap-actions cheat-actions">
        <button class="btn btn-soft btn-sm" type="button" data-cheat-info="1"${attrs}>${icon("eye")}<span>What's inside</span></button>
        <button class="btn btn-primary btn-sm" type="button" data-cheat-send="1"${attrs}${disabled}${title}>${icon("upload")}<span>Send to PS5</span></button>
      </div>
    </div>`;
}

function renderCheatsHen() {
  const box = $("#cheats-hen");
  const now = $("#cheats-now");
  if (!box || !now) return;
  const ch = state.cheats;
  const ctx = ch.ctx;
  if (ch.ctxError && !ctx) {
    box.innerHTML = "";
    now.textContent = ch.ctxError;
    return;
  }
  if (!ctx) {
    box.innerHTML = '<span class="muted small">Reading the HEN and games on the PS5...</span>';
    now.textContent = "";
    return;
  }
  const hen = ctx.hen || {};
  const chips = [];
  if (hen.id) {
    chips.push('<span class="badge b-green">' + icon("shield") + " " + esc(hen.label) + (hen.how === "config" ? " config found" : " runs on the PS5") + "</span>");
    chips.push('<span class="badge b-gray" title="Cheat folder on the PS5">' + esc(hen.root) + "</span>");
  } else {
    chips.push('<span class="badge b-amber">' + icon("alert") + " No known HEN seen (nexHEN, etaHEN or OnionHEN)</span>");
  }
  (ctx.running || []).forEach((g) => {
    chips.push('<span class="badge b-cyan">' + icon("play") + " Running: " + esc(g.title) + " (" + esc(g.titleId) + ")" + (g.version ? " " + esc(g.version) : "") + "</span>");
  });
  box.innerHTML = chips.join("");
  const notes = (ctx.notes || []).slice();
  if (ch.ctxError) notes.unshift("PS5 check failed: " + ch.ctxError);
  if (!(ctx.running || []).length && !notes.some((line) => line.includes("App Dumper"))) notes.unshift("No game is running now.");
  now.innerHTML = notes.map((line) => "<span>" + esc(line) + "</span>").join("<br>");
}

function fillCheatGameSelect() {
  const sel = $("#cheats-game-select");
  if (!sel) return;
  const ch = state.cheats;
  const titles = (ch.ctx && ch.ctx.titles) || [];
  const current = ch.game || "";
  const opts = ['<option value="">Pick an installed game...</option>'];
  titles.forEach((t) => {
    const bits = [t.title, "(" + t.titleId + ")", t.version || "version unknown"];
    if (t.isRunning) bits.push("- running");
    if (t.isPs4) bits.push("- PS4");
    opts.push('<option value="' + esc(t.titleId) + '">' + esc(bits.join(" ")) + "</option>");
  });
  sel.innerHTML = opts.join("");
  sel.value = titles.some((t) => t.titleId === current) ? current : "";
  ch.game = sel.value;
  const force = $("#cheats-force");
  if (force) force.checked = !!ch.force;
}

function renderCheatsMatches() {
  const box = $("#cheats-matches");
  const noteBox = $("#cheats-result-note");
  if (!box) return;
  const ch = state.cheats;
  const sent = ch.sent;
  if (noteBox) {
    noteBox.innerHTML = sent
      ? '<div class="notice soft" style="margin:0">' + icon("check") + "<div><b>" + esc(sent.message || "Cheat file sent.") + "</b><span>Turn the cheat on in " + esc((sent.hen && sent.hen.label) || "the HEN") + " on the PS5. The steps are below.</span></div></div>"
      : "";
  }
  if (ch.indexError && !ch.index.length) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>The cheat list is not loaded.</b><span>" + esc(ch.indexError) + "</span></div></div>";
    return;
  }
  if (!ch.loaded) {
    box.innerHTML = '<span class="muted small">Reading the cheat lists from GitHub...</span>';
    return;
  }
  const game = ch.game;
  if (!game) {
    box.innerHTML = '<span class="muted small">Pick a game above to see the cheat files for its installed version.</span>';
    return;
  }
  const title = cheatTitle(game);
  const installed = title ? (title.version || "") : "";
  const all = ch.index.filter((entry) => entry.titleId === game);
  const noHen = !(ch.ctx && ch.ctx.hen && ch.ctx.hen.id);
  const blocked = ch.busy || noHen;
  const why = ch.busy ? "Sending..." : (ch.ctx ? "No known HEN is running on the PS5." : "Still reading the HEN and games on the PS5...");
  if (!all.length) {
    box.innerHTML = '<div class="empty-state">' + icon("search") + "<b>No cheat files for " + esc(game) + "</b><span>The three sources have no cheat file for this title ID. It may be too new, or it may have no cheats yet.</span></div>";
    return;
  }
  const match = [];
  const other = [];
  all.forEach((entry) => {
    const st = cheatVersionState(entry.version, installed);
    if (st === "match" || st === "any") match.push({ entry, st });
    else other.push({ entry, st });
  });
  let html = '<div class="cheat-sub"><b>' + esc(title ? title.title : game) + " (" + esc(game) + ")" + (installed ? " - installed version " + esc(installed) : " - installed version unknown") + "</b> — " + match.length + " matching file" + (match.length === 1 ? "" : "s") + ", " + other.length + " for other versions.</div>";
  if (match.length) {
    html += match.map((row) => cheatRow(row.entry, { match: row.st, disabled: blocked, why, note: row.st === "any" ? "No version in the file name" : "" })).join("");
  } else {
    html += '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>No cheat file matches version " + esc(installed || "(unknown)") + ".</b><span>Do not use a cheat file for another version unless you know it is safe. A wrong version can freeze the game.</span></div></div>";
  }
  if (other.length) {
    if (ch.force) {
      html += '<div class="cheat-sub">Other versions (only send these if you are sure):</div>';
      html += other.map((row) => cheatRow(row.entry, { match: "other", disabled: blocked, why, note: row.st === "unknown" ? "installed version unknown" : "other version" })).join("");
    } else {
      html += '<div class="muted small" style="margin-top:8px">' + other.length + " file" + (other.length === 1 ? " is" : "s are") + " for other game versions and hidden. Tick <b>Show and allow other versions</b> to see them.</div>";
    }
  }
  box.innerHTML = html;
}

function renderCheatsSteps() {
  const box = $("#cheats-steps");
  if (!box) return;
  const ch = state.cheats;
  const list = (ch.sent && ch.sent.steps) || (ch.ctx && ch.ctx.steps) || [];
  if (!list.length) { box.innerHTML = ""; return; }
  box.innerHTML = "<b>How to turn the cheats on in the PS5 menu</b>" + list.map((line, i) => "<span>" + (i + 1) + ". " + esc(line) + "</span>").join("");
}

function renderCheatsLibrary() {
  const ch = state.cheats;
  const countEl = $("#cheats-count");
  const srcBox = $("#cheats-sources");
  const noteEl = $("#cheats-index-note");
  const resBox = $("#cheats-results");
  const pickBox = $("#cheats-picked");
  if (!resBox) return;
  if (countEl) countEl.textContent = ch.index.length ? ch.index.length.toLocaleString() + " files" : (ch.loadingIndex || !ch.loaded ? "Loading..." : "-");
  if (srcBox) {
    const counts = { all: ch.index.length };
    ch.index.forEach((e) => { counts[e.source] = (counts[e.source] || 0) + 1; });
    const defs = [{ id: "all", name: "All sources" }].concat(ch.sources || []);
    srcBox.innerHTML = defs.map((s) =>
      '<button class="chip ' + (ch.source === s.id ? "active" : "") + '" type="button" data-cheat-filter="' + esc(s.id) + '">' + esc(s.name) + "<small>" + (counts[s.id] || 0).toLocaleString() + "</small></button>"
    ).join("");
  }
  if (noteEl) {
    if (ch.indexError) noteEl.textContent = ch.indexError;
    else if (!ch.index.length) noteEl.textContent = ch.loadingIndex || !ch.loaded ? "Reading the three cheat lists from GitHub..." : "";
    else {
      let note = "List from " + (ch.time ? new Date(ch.time * 1000).toLocaleString() : "an earlier load") + ".";
      if (ch.stale) note += " GitHub could not be reached, so this is the saved list.";
      if ((ch.errors || []).length) note += " Some lists did not load: " + ch.errors.join(" | ");
      noteEl.textContent = note;
    }
  }
  if (!ch.index.length) {
    resBox.innerHTML = ch.indexError
      ? '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>The cheat list is not loaded.</b><span>" + esc(ch.indexError) + "</span></div></div>"
      : '<div class="empty-state"><span class="spinner"></span><b>Reading the cheat lists...</b></div>';
    if (pickBox) pickBox.innerHTML = "";
    return;
  }
  const q = (ch.q || "").toLowerCase();
  const games = new Map();
  ch.index.forEach((entry) => {
    if (ch.source !== "all" && entry.source !== ch.source) return;
    if (q && !(entry.game.toLowerCase().includes(q) || entry.titleId.toLowerCase().includes(q) || entry.file.toLowerCase().includes(q))) return;
    let g = games.get(entry.titleId);
    if (!g) {
      g = { titleId: entry.titleId, names: {}, versions: new Set(), formats: new Set(), sources: new Set(), files: 0 };
      games.set(entry.titleId, g);
    }
    g.names[entry.game] = (g.names[entry.game] || 0) + 1;
    g.versions.add(entry.version || "-");
    g.formats.add(entry.format);
    g.sources.add(entry.sourceName || entry.source);
    g.files++;
  });
  const rows = Array.from(games.values()).map((g) => {
    const name = Object.keys(g.names).sort((a, b) => g.names[b] - g.names[a])[0] || g.titleId;
    return Object.assign(g, { name });
  }).sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.titleId.localeCompare(b.titleId));
  if (!rows.length) {
    resBox.innerHTML = '<div class="empty-state">' + icon("search") + "<b>No game matches</b><span>Try a shorter name or a title ID like PPSA01284.</span></div>";
  } else {
    const shown = rows.slice(0, ch.limit);
    resBox.innerHTML = shown.map((g) => `
      <div class="snap-row">
        <div class="snap-main">
          <b>${esc(g.name)}</b>
          <span><span class="badge ${g.titleId.startsWith("PPSA") ? "b-cyan" : "b-gray"}">${g.titleId.startsWith("PPSA") ? "PS5" : "PS4"}</span><span class="badge b-gray">${esc(g.titleId)}</span>${Array.from(g.formats).map((f) => '<span class="badge b-gray">' + esc(f.toUpperCase()) + "</span>").join("")}<span class="badge b-blue">${esc(Array.from(g.sources).join(", "))}</span></span>
          <span class="muted small">${g.files} cheat file${g.files === 1 ? "" : "s"} · ${g.versions.size} version${g.versions.size === 1 ? "" : "s"}</span>
        </div>
        <div class="snap-actions">
          <button class="btn btn-soft btn-sm" type="button" data-cheat-pick="${esc(g.titleId)}">${icon("eye")}<span>${ch.pick === g.titleId ? "Hide files" : "Show files"}</span></button>
        </div>
      </div>`).join("") +
      (rows.length > shown.length ? '<div class="form-actions"><button class="btn btn-soft btn-sm" type="button" data-cheat-more="1">Show more (' + (rows.length - shown.length) + " more games)</button></div>" : "") +
      '<div class="muted small">' + rows.length + " game" + (rows.length === 1 ? "" : "s") + " found" + (q || ch.source !== "all" ? " for this search" : "") + ".</div>";
  }
  if (!pickBox) return;
  if (!ch.pick) { pickBox.innerHTML = ""; return; }
  const files = ch.index.filter((e) => e.titleId === ch.pick);
  const picked = rows.find((r) => r.titleId === ch.pick);
  const title = cheatTitle(ch.pick);
  const installed = title ? (title.version || "") : "";
  const ready = !!ch.ctx && !!(ch.ctx.hen && ch.ctx.hen.id) && !ch.busy;
  let html = "<h3>Cheat files for " + esc(picked ? picked.name : ch.pick) + " (" + esc(ch.pick) + ")" + (installed ? " - installed version " + esc(installed) : " - not installed on the PS5, or version unknown") + "</h3>";
  html += '<div class="games-list">' + files.slice(0, 200).map((entry) => {
    const st = cheatVersionState(entry.version, installed);
    const ok = ch.force || st === "match" || st === "any";
    let why = "";
    if (ch.busy) why = "Sending...";
    else if (!ready) why = "No known HEN is running on the PS5.";
    else if (!ok) why = "This file is for another game version. Pick the game above and tick Show and allow other versions.";
    return cheatRow(entry, { match: st, disabled: !ready || !ok, why, note: st === "other" ? "other version" : st === "unknown" ? "installed version unknown" : "" });
  }).join("") + "</div>";
  if (files.length > 200) html += '<div class="muted small">Showing 200 of ' + files.length + " files. Use the search box to narrow the list.</div>";
  pickBox.innerHTML = html;
}

function renderCheatsPs5() {
  const box = $("#cheats-ps5");
  const note = $("#cheats-ps5-note");
  if (!box) return;
  const ch = state.cheats;
  const data = ch.ps5;
  if (ch.ps5Error || (data && data.error)) {
    const msg = ch.ps5Error || data.error;
    box.innerHTML = '<div class="notice soft" style="margin:0">' + icon("alert") + "<div><b>The PS5 cheat folder was not read.</b><span>" + esc(msg) + "</span></div></div>";
    if (note) note.textContent = "";
    return;
  }
  if (!data) {
    box.innerHTML = '<span class="muted small">Reading the cheat folder on the PS5...</span>';
    if (note) note.textContent = "";
    return;
  }
  const files = data.files || [];
  const total = data.total != null ? data.total : files.length;
  const q = (ch.ps5q || "").toLowerCase();
  const matched = q ? files.filter((item) => (item.name + " " + item.path).toLowerCase().includes(q)) : files;
  const shown = matched.slice(0, 200);
  if (note) {
    let text = data.root ? "Folder: " + data.root + (data.hen && data.hen.how === "config" ? " (" + data.hen.label + " config found)" : "") : "";
    const bits = [];
    if (total > files.length) {
      bits.push("Showing the first " + files.length.toLocaleString() + " of " + total.toLocaleString() + " files on the PS5. Use the filter box to find one.");
    } else if (q) {
      bits.push(matched.length + " of " + total + " file" + (total === 1 ? "" : "s") + " match.");
    }
    if (matched.length > shown.length) {
      bits.push(q ? "Showing the first 200 matches." : "Showing the first 200 of " + matched.length.toLocaleString() + " files.");
    }
    if (bits.length) text += (text ? " · " : "") + bits.join(" ");
    note.textContent = text;
  }
  if (!files.length) {
    box.innerHTML = '<div class="empty-state">' + icon("folder") + "<b>No cheat files yet</b><span>Files you send land in " + esc(data.root || "the cheat folder") + " on the PS5.</span></div>";
    return;
  }
  if (!matched.length) {
    box.innerHTML = '<div class="empty-state">' + icon("search") + "<b>No cheat file matches</b><span>Try a shorter file name or a title ID like PPSA01649.</span></div>";
    return;
  }
  box.innerHTML = shown.map((item) => `
    <div class="snap-row cheat-row">
      <div class="snap-main">
        <b class="fname mono">${esc(item.name)}</b>
        <span class="muted small">${esc(item.path)}${item.size ? " · " + fmtBytes(item.size) : ""}${item.modified ? " · " + esc(item.modified) : ""}</span>
      </div>
      <div class="snap-actions">
        <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-cheat-del="${esc(item.path)}" title="Remove from the PS5 (a copy is saved on this PC first)">${icon("trash")}</button>
      </div>
    </div>`).join("");
}

/* ---------- live cheats (ps5debug-NG) ---------- */

function fillLiveFileSelect() {
  const sel = $("#live-file");
  if (!sel) return;
  const ch = state.cheats;
  const live = state.live || (state.live = { status: null, error: "", busy: false, file: "", mods: [], result: "" });
  const game = ch.game || "";
  const files = ch.index.filter((e) => e.titleId === game && (e.format === "json" || e.format === "shn"));
  const opts = ['<option value="">' + (game ? (files.length ? "Pick a live cheat file (" + files.length + ")" : "No JSON/SHN cheat file for this game") : "Pick a game above first") + "</option>"];
  files.forEach((e) => {
    const val = [e.source, e.format, e.file].join("|");
    opts.push('<option value="' + esc(val) + '">' + esc(e.file + " - " + (e.sourceName || e.source) + " - " + String(e.format).toUpperCase()) + "</option>");
  });
  sel.innerHTML = opts.join("");
  if (live.file && files.some((e) => [e.source, e.format, e.file].join("|") === live.file)) sel.value = live.file;
  else { sel.value = ""; live.file = ""; }
}

function renderLiveCheats() {
  fillLiveFileSelect();
  const live = state.live || (state.live = { status: null, error: "", busy: false, file: "", mods: [], result: "" });
  const tag = $("#live-tag"), note = $("#live-note"), modsBox = $("#live-mods"), resBox = $("#live-result");
  const offBtn = $("#live-off"), loadBtn = $("#live-load");
  if (!tag) return;
  if (live.error) {
    tag.textContent = "ps5debug-NG not ready";
    note.textContent = live.error;
  } else if (live.status) {
    const dbg = live.status.debugger || {};
    tag.textContent = live.status.game ? "Game running" : "No game";
    note.textContent = (live.status.message || "") + (dbg.branding ? " (" + dbg.branding + ")" : "") + " Pick a cheat file for the selected game, then press Load cheats.";
  } else {
    tag.textContent = "Not checked";
    note.textContent = "Press Check debugger to see if ps5debug-NG answers on port 744.";
  }
  if (loadBtn) loadBtn.disabled = !live.file || !!live.busy;
  if (offBtn) offBtn.disabled = !!live.busy || !live.mods.some((m) => m.on);
  if (modsBox) {
    const mods = live.mods || [];
    modsBox.innerHTML = mods.length ? mods.map((m) => `
      <div class="snap-row">
        <div class="snap-main">
          <b>${esc(m.name)}</b>${m.on ? '<span class="badge b-green">On</span>' : '<span class="badge b-gray">Off</span>'}
          <span class="muted small">${esc(m.description || "")}${m.steps != null ? " - " + esc(m.steps) + " memory write(s)" : ""}</span>
        </div>
        <div class="snap-actions">
          <button class="btn ${m.on ? "btn-soft danger" : "btn-primary"} btn-sm" type="button" data-live-mod="${esc(m.index)}"${live.busy ? " disabled" : ""}>${icon(m.on ? "stop" : "play")}<span>${m.on ? "Turn off" : "Turn on"}</span></button>
        </div>
      </div>`).join("") : "";
  }
  if (resBox) resBox.innerHTML = live.result || "";
}

async function loadLiveStatus(manual, btn) {
  const live = state.live;
  if (manual && btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Checking...</span>'; }
  try {
    live.status = await api("/api/livecheats/status");
    live.error = "";
    if (manual) toast(live.status.message || "ps5debug-NG is on.", "ok");
  } catch (e) {
    live.status = null;
    live.error = e.message;
    if (manual) toast(e.message, "err");
  }
  if (manual && btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = icon("refresh") + "<span>Check debugger</span>"; }
  renderLiveCheats();
}

function liveFileParts() {
  const parts = String(state.live.file || "").split("|");
  return parts.length === 3 ? { source: parts[0], format: parts[1], file: parts[2] } : null;
}

async function loadLiveCheats(btn) {
  const live = state.live;
  const sel = $("#live-file");
  const val = sel ? sel.value : "";
  if (!val) { toast("Pick a live cheat file first.", "err"); return; }
  const parts = val.split("|");
  if (parts.length !== 3) return;
  live.file = val;
  if (live.busy) return;
  live.busy = true;
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Loading...</span>'; }
  try {
    const res = await postJSON("/api/livecheats/preview", { source: parts[0], format: parts[1], file: parts[2] });
    live.mods = (res.mods || []).map((m) => Object.assign({}, m, { on: false }));
    live.result = '<div class="notice soft" style="margin:0">' + icon("archive") + "<div><b>" + esc(res.name || parts[2]) + " (" + (res.mods || []).length + " cheats)</b><span>Module: " + esc(res.process || "eboot.bin") + ". The game must be running and ps5debug-NG must be on. Press Turn on for one cheat.</span></div></div>";
    toast("Loaded " + (res.mods || []).length + " cheat(s) from " + parts[2] + ".", "ok");
  } catch (e) {
    live.mods = [];
    live.result = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot load this cheat file.</b><span>" + esc(e.message) + "</span></div></div>";
    toast(e.message, "err");
  }
  live.busy = false;
  if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = icon("eye") + "<span>Load cheats</span>"; }
  renderLiveCheats();
}

async function toggleLiveMod(btn) {
  const live = state.live;
  const idx = Number(btn.dataset.liveMod);
  const mod = (live.mods || []).find((m) => Number(m.index) === idx);
  const fp = liveFileParts();
  if (!mod || !fp || live.busy) return;
  const enable = !mod.on;
  if (enable && !confirm("Turn on \"" + mod.name + "\" in the running game?\nThe app writes the cheat bytes into the game memory and reads them back to check.")) return;
  live.busy = true;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>Writing...</span>';
  try {
    const res = await postJSON("/api/livecheats/apply", {
      source: fp.source, format: fp.format, file: fp.file,
      titleId: state.cheats.game || "", mods: [idx], enable,
    });
    live.mods = (res.mods || live.mods).map((m) => Object.assign({}, m));
    live.result = '<div class="notice ok" style="margin:0">' + icon("check") + "<div><b>" + esc(res.message || "Cheat updated.") + "</b><span>" +
      ((res.skipped || []).map((x) => esc(x.modName + ": " + x.reason)).join(" ")) + "</span></div></div>";
    toast(res.message || "Cheat updated.", "ok");
  } catch (e) {
    live.result = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>The cheat was not changed.</b><span>" + esc(e.message) + "</span></div></div>";
    toast(e.message, "err");
  }
  live.busy = false;
  renderLiveCheats();
}

async function turnOffAllLive(btn) {
  const live = state.live;
  if (live.busy) return;
  if (!confirm("Turn off every live cheat that is on for the running game?\nThe app writes the old bytes back into the game memory and checks them.")) return;
  live.busy = true;
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Writing...</span>'; }
  try {
    const res = await postJSON("/api/livecheats/off", { titleId: state.cheats.game || "" });
    live.mods = (live.mods || []).map((m) => Object.assign({}, m, { on: false }));
    live.result = '<div class="notice ok" style="margin:0">' + icon("check") + "<div><b>" + esc(res.message || "Live cheats are off.") + "</b><span>" +
      ((res.skipped || []).map((x) => esc(x.modName + ": " + x.reason)).join(" ")) + "</span></div></div>";
    toast(res.message || "Live cheats are off.", "ok");
  } catch (e) {
    live.result = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Turn off did not finish.</b><span>" + esc(e.message) + "</span></div></div>";
    toast(e.message, "err");
  }
  live.busy = false;
  renderLiveCheats();
}

function renderCheats() {
  fillCheatGameSelect();
  renderCheatsHen();
  renderCheatsMatches();
  renderCheatsSteps();
  renderCheatsLibrary();
  renderCheatsPs5();
  renderLiveCheats();
}

async function loadCheatsIndex(force) {
  const ch = state.cheats;
  if (ch.loadingIndex) return;
  ch.loadingIndex = true;
  const btn = $("#cheats-refresh");
  const old = btn ? btn.innerHTML : "";
  if (force && btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Reading lists...</span>'; }
  renderCheatsLibrary();
  try {
    const data = await api("/api/cheats/index" + (force ? "?refresh=1" : ""));
    ch.index = data.entries || [];
    ch.sources = data.sources || ch.sources;
    ch.time = data.time || 0;
    ch.stale = !!data.stale;
    ch.errors = data.errors || [];
    ch.indexError = "";
    ch.loaded = true;
    if (force) toast("Loaded " + ch.index.length.toLocaleString() + " cheat files from the three sources.", "ok");
  } catch (e) {
    ch.indexError = e.message;
  }
  ch.loadingIndex = false;
  if (btn) { btn.disabled = false; btn.innerHTML = old || btn.innerHTML; }
  renderCheatsLibrary();
}

async function loadCheatsContext() {
  const ch = state.cheats;
  try {
    const data = await api("/api/cheats/context");
    ch.ctx = data;
    ch.ctxError = "";
    ch.ctxLoaded = true;
    const titles = data.titles || [];
    if (!ch.game) {
      const running = (data.running || [])[0];
      if (running) ch.game = running.titleId;
      else if (titles.length === 1) ch.game = titles[0].titleId;
    } else if (!titles.some((t) => t.titleId === ch.game)) {
      ch.game = "";
    }
  } catch (e) {
    ch.ctxError = e.message;
  }
  renderCheats();
  await loadCheatsPs5();
}

async function loadCheatsPs5() {
  const ch = state.cheats;
  if (ch.ps5Loading) return;
  ch.ps5Loading = true;
  try {
    ch.ps5 = await api("/api/cheats/ps5");
    ch.ps5Error = "";
  } catch (e) {
    ch.ps5 = null;
    ch.ps5Error = e.message;
  }
  ch.ps5Loading = false;
  renderCheatsPs5();
}

async function loadCheats() {
  renderCheats();
  const jobs = [loadCheatsContext()];
  if (!state.cheats.loaded) jobs.push(loadCheatsIndex(false));
  await Promise.all(jobs);
  renderCheats();
}

async function sendCheat(btn) {
  const ch = state.cheats;
  if (!btn || ch.busy) return;
  const file = cheatFileFromEl(btn);
  const entry = ch.index.find((e) => e.source === file.source && e.format === file.format && e.file === file.file);
  if (!entry) { toast("That cheat file is not in the loaded list. Press Refresh list.", "err"); return; }
  const title = cheatTitle(entry.titleId);
  const installed = title ? (title.version || "") : "";
  ch.busy = true;
  ch.sent = null;
  renderCheats();
  try {
    const res = await postJSON("/api/cheats/send", {
      files: [file], titleId: entry.titleId, version: installed, force: !!ch.force,
    });
    ch.sent = res;
    if (title) ch.game = entry.titleId;
    toast(res.message || "Cheat file sent.", "ok");
    await loadCheatsPs5();
  } catch (e) {
    toast(e.message, "err");
  }
  ch.busy = false;
  renderCheats();
}

async function showCheatInfo(btn) {
  const file = cheatFileFromEl(btn);
  const modal = $("#preview-modal");
  const title = $("#preview-title");
  const body = $("#preview-body");
  if (!modal || !body) return;
  title.textContent = file.file;
  body.innerHTML = '<div class="empty-state"><span class="spinner"></span><b>Reading the cheat file...</b></div>';
  modal.hidden = false;
  try {
    const data = await api("/api/cheats/info?source=" + encodeURIComponent(file.source) + "&format=" + encodeURIComponent(file.format) + "&file=" + encodeURIComponent(file.file));
    const info = data.info || {};
    if (info.locked) {
      body.innerHTML = '<div class="notice soft" style="margin:0">' + icon("alert") + "<div><b>" + esc(info.game || file.file) + "</b><span>" + esc(info.message || "The file is locked.") + "</span></div></div>";
      return;
    }
    const meta = ['<span class="badge b-blue">' + esc(info.sourceName || info.source || file.source) + "</span>", '<span class="badge b-gray">' + esc(String(file.format).toUpperCase()) + "</span>"];
    if (info.version) meta.push('<span class="badge b-gray">v' + esc(info.version) + "</span>");
    if (info.process) meta.push('<span class="badge b-gray">' + esc(info.process) + "</span>");
    const mods = info.mods || [];
    body.innerHTML =
      '<div class="cheat-sub"><b>' + esc(info.game || info.titleId || file.file) + "</b>" + (info.titleId ? " (" + esc(info.titleId) + ")" : "") + "</div>" +
      '<div class="chips" style="margin-bottom:10px">' + meta.join("") + "</div>" +
      (info.credits && info.credits.length ? '<div class="muted small">Credits: ' + esc(info.credits.join(", ")) + "</div>" : "") +
      '<div class="cheat-sub">' + mods.length + " cheat" + (mods.length === 1 ? "" : "s") + " in this file</div>" +
      (mods.length
        ? '<div class="games-list">' + mods.map((mod) => '<div class="snap-row"><div class="snap-main"><b>' + esc(mod.name || "(no name)") + "</b>" + (mod.description ? '<span class="muted small">' + esc(mod.description) + "</span>" : "") + "</div></div>").join("") + "</div>"
        : '<div class="notice soft" style="margin:0">' + icon("alert") + "<div><b>No cheat names found in this file.</b><span>The file may use a different layout. Send it and check the Cheats menu on the PS5.</span></div></div>");
  } catch (e) {
    body.innerHTML = '<div class="notice err" style="margin:0">' + icon("alert") + "<div><b>Cannot read the cheat file.</b><span>" + esc(e.message) + "</span></div></div>";
  }
}

async function removeCheatFile(btn) {
  if (!btn) return;
  const path = btn.dataset.cheatDel || "";
  if (!confirm("Remove " + path.split("/").pop() + " from the PS5 cheats folder? A copy is saved on this PC first.")) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/cheats/delete", { path });
    toast(res.message || "Cheat file removed.", "ok");
    await loadCheatsPs5();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

/* ---------- game patches (XML) ---------- */

function patchEntryFor(source, file) {
  return (state.patches.index || []).find((e) => e.source === source && e.file === file) || null;
}

function patchTitleRow(titleId) {
  const titles = (state.patches.ctx && state.patches.ctx.titles) || [];
  return titles.find((t) => t.titleId === titleId) || null;
}

function patchVersionState(versions, installed) {
  const list = (versions || []).map((v) => String(v || "").trim()).filter(Boolean);
  if (!list.length) return "any";
  if (list.some((v) => v.toLowerCase() === "mask")) return "any";
  if (!String(installed || "").trim()) return "unknown";
  return list.some((v) => cheatVersionState(v, installed) === "match") ? "match" : "other";
}

function fillPatchGameSelect() {
  const sel = $("#patches-game-select");
  if (!sel) return;
  const p = state.patches;
  const titles = (p.ctx && p.ctx.titles) || [];
  const current = p.game || "";
  const opts = ['<option value="">Pick an installed PS5 game...</option>'];
  titles.forEach((t) => {
    const bits = [t.title, "(" + t.titleId + ")", t.version || "version unknown"];
    if (t.isRunning) bits.push("- running");
    opts.push('<option value="' + esc(t.titleId) + '">' + esc(bits.join(" ")) + "</option>");
  });
  sel.innerHTML = opts.join("");
  sel.value = titles.some((t) => t.titleId === current) ? current : "";
  p.game = sel.value;
  const target = $("#patches-target");
  if (target) target.value = p.target || "auto";
}

function patchRow(entry, st, busy) {
  const srcCls = entry.source === "vi-patch" ? "b-violet" : "b-blue";
  const vText = (entry.versions || []).join(", ") || "no AppVer";
  const badgeCls = st === "match" ? "b-green" : (st === "any" ? "b-cyan" : "b-amber");
  const stText = st === "match" ? "fits installed version"
    : st === "any" ? "any version"
    : st === "unknown" ? "installed version unknown" : "other version";
  const patches = entry.patches || [];
  const names = patches.map((item) => item.name || "").filter(Boolean);
  const attrs = ' data-patch-source="' + esc(entry.source) + '" data-patch-file="' + esc(entry.file) + '"';
  return `
    <div class="snap-row cheat-row">
      <div class="snap-main">
        <b class="fname mono">${esc(entry.file)}</b>
        <span>
          <span class="badge ${srcCls}">${esc(entry.sourceName || entry.source)}</span>
          <span class="badge ${badgeCls}">${esc(stText)}</span>
          <span class="badge b-gray" title="AppVer values in the XML file">AppVer ${esc(vText)}</span>
        </span>
        <span class="muted small">${esc((entry.titleIds || []).join(", "))} · ${patches.length} patch${patches.length === 1 ? "" : "es"}: ${esc(names.slice(0, 3).join(", "))}${names.length > 3 ? " and " + (names.length - 3) + " more" : ""}</span>
      </div>
      <div class="snap-actions cheat-actions">
        <button class="btn btn-primary btn-sm" type="button" data-patch-send="1"${attrs}${busy ? " disabled" : ""}>${icon("upload")}<span>Send to PS5</span></button>
      </div>
    </div>`;
}

function renderPatchesMatches() {
  const box = $("#patches-matches");
  const noteBox = $("#patches-note");
  if (!box) return;
  const p = state.patches;
  const sent = p.sent;
  if (noteBox) {
    noteBox.innerHTML = sent
      ? '<div class="notice soft" style="margin:0">' + icon("check") + "<div><b>" + esc(sent.message || "Patch file sent.") + "</b><span>Turn the patch on in " + esc((sent.sent && sent.sent.targetLabel) || "the HEN") + " on the PS5. The steps are below.</span></div></div>"
      : "";
  }
  if (p.indexError && !p.index.length) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>The patch list is not loaded.</b><span>" + esc(p.indexError) + "</span></div></div>";
    return;
  }
  if (!p.loaded) {
    box.innerHTML = '<span class="muted small">Reading the patch lists from GitHub...</span>';
    return;
  }
  const game = p.game;
  if (!game) {
    box.innerHTML = '<span class="muted small">Pick a PS5 game above to see the patch files for it.</span>';
    return;
  }
  const title = patchTitleRow(game);
  const installed = title ? (title.version || "") : "";
  const all = p.index.filter((entry) => (entry.titleIds || []).includes(game));
  if (!all.length) {
    box.innerHTML = '<div class="empty-state">' + icon("search") + "<b>No patch files for " + esc(game) + "</b><span>The two sources have no patch file for this title ID yet.</span></div>";
    return;
  }
  const order = { match: 0, any: 1, unknown: 2, other: 3 };
  const rows = all.map((entry) => ({ entry, st: patchVersionState(entry.versions, installed) }));
  rows.sort((a, b) => (order[a.st] - order[b.st]) || a.entry.file.localeCompare(b.entry.file));
  let html = '<div class="cheat-sub"><b>' + esc(title ? title.title : game) + " (" + esc(game) + ")" + (installed ? " - installed version " + esc(installed) : " - installed version unknown") + "</b> — " + rows.length + " patch file" + (rows.length === 1 ? "" : "s") + ".</div>";
  html += rows.map((row) => patchRow(row.entry, row.st, p.busy)).join("");
  html += '<div class="muted small" style="margin-top:8px">Each file has its own AppVer rules. A file for another game version is safe to send: the HEN checks the version before it applies a line.</div>';
  box.innerHTML = html;
}

function renderPatchesSteps() {
  const box = $("#patches-steps");
  if (!box) return;
  const steps = (state.patches.sent && state.patches.sent.steps) || [];
  box.innerHTML = steps.map((line, i) => '<div class="hint-row"><span class="step-num">' + (i + 1) + "</span><span>" + esc(line) + "</span></div>").join("");
}

function renderPatchesPs5() {
  const box = $("#patches-ps5");
  const note = $("#patches-ps5-note");
  if (!box) return;
  const p = state.patches;
  if (p.ps5Loading && !p.ps5) {
    box.innerHTML = '<span class="muted small">Reading the patch folders on the PS5...</span>';
    return;
  }
  if (p.ps5Error) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot read the patch folders on the PS5.</b><span>" + esc(p.ps5Error) + "</span></div></div>";
    if (note) note.textContent = "";
    return;
  }
  const data = p.ps5;
  if (!data) {
    box.innerHTML = "";
    return;
  }
  if (data.error) {
    box.innerHTML = '<div class="notice warn" style="margin:0">' + icon("alert") + "<div><b>Cannot read the patch folders on the PS5.</b><span>" + esc(data.error) + "</span></div></div>";
    if (note) note.textContent = "";
    return;
  }
  const files = data.files || [];
  if (!files.length) {
    box.innerHTML = '<div class="empty-state">' + icon("folder") + "<b>No patch files on the PS5</b><span>Send a patch file above. The app puts it in the OnionHEN folder, or in /data/user/patches/xml_prospero when you pick PS Patch System.</span></div>";
  } else {
    box.innerHTML = files.map((item) => `
      <div class="snap-row cheat-row">
        <div class="snap-main">
          <b class="fname mono">${esc(item.name)}</b>
          <span class="muted small"><span class="badge b-gray">${esc(item.targetLabel || "")}</span> ${esc(item.path)}${item.size ? " · " + fmtBytes(item.size) : ""}${item.modified ? " · " + esc(item.modified) : ""}</span>
        </div>
        <div class="snap-actions">
          <button class="btn btn-ghost btn-icon btn-sm danger" type="button" data-patch-del="${esc(item.path)}" title="Remove from the PS5 (a copy is saved on this PC first)">${icon("trash")}</button>
        </div>
      </div>`).join("");
  }
  if (note) {
    const targets = data.targets || [];
    note.textContent = targets.map((t) => t.label + ": " + (t.exists ? (t.files || []).length + " file" + ((t.files || []).length === 1 ? "" : "s") + " in " + t.root : "folder not found (" + t.root + ")")).join(" · ");
  }
}

function renderPatches() {
  fillPatchGameSelect();
  renderPatchesMatches();
  renderPatchesSteps();
  renderPatchesPs5();
}

async function loadPatchesIndex(force) {
  const p = state.patches;
  if (p.loadingIndex) return;
  p.loadingIndex = true;
  const btn = $("#patches-refresh");
  const old = btn ? btn.innerHTML : "";
  if (force && btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span><span>Reading lists...</span>'; }
  try {
    const data = await api("/api/patches/index" + (force ? "?refresh=1" : ""));
    p.index = data.entries || [];
    p.sources = data.sources || p.sources;
    p.time = data.time || 0;
    p.stale = !!data.stale;
    p.errors = data.errors || [];
    p.indexError = "";
    p.loaded = true;
    const countEl = $("#patches-count");
    if (countEl) countEl.textContent = p.index.length + " file" + (p.index.length === 1 ? "" : "s");
    if (force) toast("Loaded " + p.index.length + " PS5 patch file" + (p.index.length === 1 ? "" : "s") + " from PS-Game-Patch and VI-Patch.", "ok");
  } catch (e) {
    p.indexError = e.message;
  }
  p.loadingIndex = false;
  if (btn) { btn.disabled = false; btn.innerHTML = old || btn.innerHTML; }
  renderPatchesMatches();
}

async function loadPatchesContext() {
  const p = state.patches;
  try {
    const data = await api("/api/patches/context");
    p.ctx = data;
    p.ctxError = "";
    p.ctxLoaded = true;
    const titles = data.titles || [];
    if (!p.game) {
      const running = (data.running || [])[0];
      if (running) p.game = running.titleId;
      else if (titles.length === 1) p.game = titles[0].titleId;
    } else if (!titles.some((t) => t.titleId === p.game)) {
      p.game = "";
    }
  } catch (e) {
    p.ctxError = e.message;
  }
  renderPatches();
}

async function loadPatchesPs5() {
  const p = state.patches;
  if (p.ps5Loading) return;
  p.ps5Loading = true;
  try {
    p.ps5 = await api("/api/patches/ps5");
    p.ps5Error = "";
  } catch (e) {
    p.ps5 = null;
    p.ps5Error = e.message;
  }
  p.ps5Loading = false;
  renderPatchesPs5();
}

async function loadPatches() {
  renderPatches();
  const jobs = [loadPatchesContext(), loadPatchesPs5()];
  if (!state.patches.loaded) jobs.push(loadPatchesIndex(false));
  await Promise.all(jobs);
  renderPatches();
}

async function sendPatch(btn) {
  const p = state.patches;
  if (!btn || p.busy) return;
  const source = btn.dataset.patchSource || "";
  const file = btn.dataset.patchFile || "";
  const entry = patchEntryFor(source, file);
  if (!entry) { toast("That patch file is not in the loaded list. Press Refresh list.", "err"); return; }
  const titleId = p.game || (entry.titleIds || [])[0] || "";
  const title = patchTitleRow(titleId);
  const installed = title ? (title.version || "") : "";
  p.busy = true;
  p.sent = null;
  renderPatches();
  try {
    const res = await postJSON("/api/patches/send", {
      source, file, titleId, version: installed, target: p.target || "auto",
    });
    p.sent = res;
    toast(res.message || "Patch file sent.", "ok");
    await loadPatchesPs5();
  } catch (e) {
    toast(e.message, "err");
  }
  p.busy = false;
  renderPatches();
}

async function removePatchFile(btn) {
  if (!btn) return;
  const path = btn.dataset.patchDel || "";
  if (!confirm("Remove " + path.split("/").pop() + " from the PS5 patch folder? A copy is saved on this PC first.")) return;
  btn.disabled = true;
  try {
    const res = await postJSON("/api/patches/delete", { path });
    toast(res.message || "Patch file removed.", "ok");
    await loadPatchesPs5();
  } catch (e) {
    toast(e.message, "err");
    btn.disabled = false;
  }
}

/* ---------- back up everything (full backup wizard) ---------- */

function backupAllRunning(job) {
  return !!(job && (job.active || job.state === "starting" || job.state === "running"));
}

function stopBackupAllPoll() {
  if (state.backupAll.timer) {
    clearTimeout(state.backupAll.timer);
    state.backupAll.timer = null;
  }
}

function renderBackupAll() {
  const b = state.backupAll;
  const job = b.job || {};
  const note = $("#backupall-note");
  const stepsBox = $("#backupall-steps");
  const start = $("#backupall-start"), cancel = $("#backupall-cancel");
  const running = backupAllRunning(job);
  if (start) start.disabled = running || !!b.busy;
  if (cancel) cancel.hidden = !running;
  if (note) {
    const lines = [];
    if (!job.state || job.state === "idle") {
      lines.push("Backs up trophies, all saves, settings and a game list. Press Back up everything to start.");
    } else {
      if (job.message) lines.push(job.message);
      if (job.error) lines.push("Error: " + job.error);
      const sum = job.summary || {};
      if (job.state === "done" && sum.totalBytes != null) {
        lines.push("Backups on this PC now: " + fmtBytes(sum.totalBytes) + (sum.gamesCount != null ? " - " + sum.gamesCount + " game(s) in the list" : "") + (sum.settingsFile ? " - settings saved" : ""));
      }
    }
    note.innerHTML = lines.map(esc).join("<br>");
  }
  if (stepsBox) {
    const steps = Array.isArray(job.steps) ? job.steps : [];
    stepsBox.innerHTML = steps.map((st) => {
      const cls = st.state === "done" ? "b-green" : st.state === "error" ? "b-red" : st.state === "skipped" ? "b-gray" : st.state === "running" ? "b-cyan" : "b-gray";
      const label = st.state === "done" ? "Done" : st.state === "error" ? "Failed" : st.state === "skipped" ? "Skipped" : st.state === "running" ? "Running" : "Waiting";
      return '<div class="backupall-step"><span class="badge ' + cls + '">' + label + "</span> <b>" + esc(st.label || st.key || "") + "</b>" + (st.message ? ' <span class="muted small">' + esc(st.message) + "</span>" : "") + "</div>";
    }).join("");
  }
}

async function refreshBackupAll(quiet) {
  try {
    const res = await api("/api/backup-all/job");
    const job = res.job || {};
    const prev = state.backupAll.job;
    state.backupAll.job = job;
    if (prev && backupAllRunning(prev) && !backupAllRunning(job)) {
      if (job.state === "done") toast(job.message || "Full backup done.", "ok");
      else if (job.state === "error") toast(job.error || job.message || "Full backup failed.", "err");
    }
  } catch (e) {
    if (!quiet) toast(e.message, "err");
  }
  renderBackupAll();
  stopBackupAllPoll();
  if (backupAllRunning(state.backupAll.job) && state.page === "media") {
    state.backupAll.timer = setTimeout(() => { refreshBackupAll(true); }, 1000);
  }
}

async function startBackupAll(btn) {
  if (state.backupAll.busy) return;
  if (!confirm("Back up everything to this PC now? This copies trophies, all saves, your settings and a game list. It reads the PS5 and does not change it.")) return;
  state.backupAll.busy = true;
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/backup-all/start", {});
    state.backupAll.job = res.job || res;
    toast("Full backup started.", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  state.backupAll.busy = false;
  renderBackupAll();
  if (backupAllRunning(state.backupAll.job)) refreshBackupAll(true);
}

async function cancelBackupAll() {
  try {
    const res = await postJSON("/api/backup-all/cancel", {});
    if (res.job) state.backupAll.job = res.job;
    toast(res.message || "Stopping the full backup...", "ok");
  } catch (e) {
    toast(e.message, "err");
  }
  renderBackupAll();
}

/* ---------- backup health check ---------- */

function backupCheckRunning(job) {
  return !!(job && (job.active || job.state === "starting" || job.state === "running"));
}

function stopBackupCheckPoll() {
  if (state.backupCheck.timer) {
    clearTimeout(state.backupCheck.timer);
    state.backupCheck.timer = null;
  }
}

function backupCheckResultHtml(result) {
  if (!result || typeof result !== "object") return "";
  return Object.keys(result).map((kind) => {
    const r = result[kind];
    if (!r || typeof r !== "object") return "";
    const ok = r.ok !== false;
    const parts = ["<b>" + esc(kind) + "</b>", ok ? '<span class="badge b-green">OK</span>' : '<span class="badge b-red">Problem</span>'];
    parts.push((r.backups || 0) + " backup(s), " + (r.files || 0) + " file(s), " + fmtBytes(r.bytes || 0));
    if (r.missing) parts.push('<span class="text-red">' + r.missing + " missing</span>");
    if (r.changed) parts.push('<span class="text-red">' + r.changed + " changed</span>");
    if (r.errors) parts.push('<span class="text-red">' + r.errors + " error(s)</span>");
    if (r.manifestSaved) parts.push("hashes saved for the next check");
    if (r.compared) parts.push("compared with saved hashes");
    (r.problems || []).slice(0, 3).forEach((p) => parts.push(esc(p)));
    return parts.join(" &middot; ");
  }).filter(Boolean).join("<br>");
}

function renderBackupCheck() {
  const b = state.backupCheck;
  const job = b.job || {};
  const note = $("#backupcheck-note");
  if (!note) return;
  const running = backupCheckRunning(job);
  const quick = $("#backupcheck-quick"), deep = $("#backupcheck-deep");
  if (quick) quick.disabled = running || !!b.busy;
  if (deep) deep.disabled = running || !!b.busy;
  const lines = [];
  if (b.error) lines.push(esc(b.error));
  if (running) {
    const done = Number(job.done || 0), total = Number(job.total || 0);
    lines.push((job.message ? esc(job.message) + " " : "") + "Checking" + (job.deep ? " (deep, SHA-256)" : "") + ": " + done + " of " + (total || "?") + " files" +
      (job.bytes != null ? " - " + fmtBytes(job.bytes) : "") + (job.current ? " - now " + esc(job.current) : ""));
  } else if (job.state && job.state !== "idle") {
    if (job.error) lines.push('<span class="text-red">' + esc(job.error) + "</span>");
    if (job.message) lines.push(esc(job.message));
    const html = backupCheckResultHtml(job.result || b.result);
    if (html) lines.push(html);
    if (job.finished) lines.push('<span class="muted small">Last check: ' + esc(new Date(job.finished * 1000).toLocaleString()) + (job.deep ? " (deep)" : " (quick)") + "</span>");
  } else if (b.result) {
    const html = backupCheckResultHtml(b.result);
    if (html) lines.push(html);
  } else if (!b.error) {
    lines.push("No backup check yet. Press Verify backups.");
  }
  note.innerHTML = lines.join("<br>");
  stopBackupCheckPoll();
  if (running && state.page === "media") {
    b.timer = setTimeout(() => { refreshBackupCheck(true); }, 1000);
  }
}

async function refreshBackupCheck(quiet) {
  try {
    const res = await api("/api/backups/verify");
    state.backupCheck.job = res.job || {};
    if (res.job && res.job.result && Object.keys(res.job.result).length) state.backupCheck.result = res.job.result;
    else if (res.last && res.last.result) state.backupCheck.result = res.last.result;
    state.backupCheck.error = "";
  } catch (e) {
    if (!quiet) state.backupCheck.error = e.message;
  }
  renderBackupCheck();
}

async function startBackupCheck(deep, btn) {
  if (state.backupCheck.busy) return;
  state.backupCheck.busy = true;
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/backups/verify/start", { kind: "all", deep: !!deep });
    state.backupCheck.job = res.job || res;
    state.backupCheck.error = "";
    toast(deep ? "Deep backup check started. It reads every file." : "Backup check started.", "ok");
  } catch (e) {
    state.backupCheck.error = e.message;
    toast(e.message, "err");
  }
  state.backupCheck.busy = false;
  renderBackupCheck();
  if (backupCheckRunning(state.backupCheck.job)) refreshBackupCheck(true);
}

/* ---------- clean PS5 leftovers ---------- */

function cleanupRunning(job) {
  return !!(job && (job.active || job.state === "starting" || job.state === "running"));
}

function stopCleanupPoll() {
  if (state.cleanup.timer) {
    clearTimeout(state.cleanup.timer);
    state.cleanup.timer = null;
  }
}

function renderCleanup() {
  const c = state.cleanup;
  const note = $("#cleanup-note");
  const list = $("#cleanup-list");
  const delBtn = $("#cleanup-delete");
  const allBox = $("#cleanup-selectall");
  const data = c.data;
  const cands = data ? (data.candidates || []) : [];
  if (note) {
    const lines = [];
    if (c.error) lines.push("Error: " + c.error);
    if (data) {
      if (data.safeNote) lines.push(data.safeNote);
      if (data.capped) lines.push("The scan stopped early (too many entries). Run it again after you delete some.");
      if (!cands.length) lines.push("No leftovers found. The PS5 is clean.");
      else lines.push(cands.length + " leftover item(s): " + (data.totalFiles || 0) + " file(s), " + fmtBytes(data.totalBytes || 0) + ". Pick what to delete, then press Delete selected.");
      if ((data.errors || []).length) lines.push("Scan note: " + data.errors.join("; "));
    } else if (!c.error && !c.loading) {
      lines.push("Press Scan leftovers to look for old app copies, staging folders, dumps and part files made by this app.");
    }
    const job = c.job;
    if (job && job.state && job.state !== "idle") {
      if (cleanupRunning(job)) lines.push("Deleting: " + (job.done || 0) + " of " + (job.total || 0) + " item(s)" + (job.path ? " - " + job.path : "") + "...");
      else lines.push("Last clean: " + (job.message || job.state) + (job.freedBytes != null ? " Freed " + fmtBytes(job.freedBytes) + "." : "") + ((job.errors || []).length ? " " + job.errors.length + " error(s)." : ""));
    }
    note.innerHTML = lines.map(esc).join("<br>");
  }
  if (list) {
    list.innerHTML = cands.length ? cands.map((cand) => {
      const on = c.selected.has(cand.path);
      return '<label class="check cleanup-row"><input type="checkbox" data-cleanup-pick="' + esc(cand.path) + '"' + (on ? " checked" : "") + '><span><b>' + esc(cand.label || cand.path) + '</b> <span class="muted small">' + esc(cand.path) + " &middot; " + esc(cand.kind || "") + " &middot; " + (cand.files || 0) + " file(s) &middot; " + fmtBytes(cand.bytes || 0) + (cand.empty ? " &middot; empty" : "") + (cand.reason ? " &middot; " + esc(cand.reason) : "") + "</span></span></label>";
    }).join("") : "";
  }
  if (allBox) {
    allBox.disabled = !cands.length;
    allBox.checked = cands.length > 0 && c.selected.size >= cands.length;
  }
  if (delBtn) {
    const busy = cleanupRunning(c.job) || !!c.busy;
    delBtn.hidden = !cands.length;
    delBtn.disabled = busy || !c.selected.size;
    delBtn.innerHTML = icon("trash") + "<span>Delete selected" + (c.selected.size ? " (" + c.selected.size + ")" : "") + "</span>";
  }
}

async function scanCleanup(btn) {
  const c = state.cleanup;
  if (c.loading) return;
  c.loading = true;
  c.error = "";
  if (btn) btn.disabled = true;
  try {
    const data = await api("/api/cleanup/preview");
    c.data = data;
    const keep = new Set((data.candidates || []).map((cand) => cand.path));
    Array.from(c.selected).forEach((p) => { if (!keep.has(p)) c.selected.delete(p); });
  } catch (e) {
    c.error = e.message;
    c.data = null;
    c.selected.clear();
  }
  c.loading = false;
  if (btn && document.body.contains(btn)) btn.disabled = false;
  renderCleanup();
}

async function refreshCleanupJob(quiet) {
  const c = state.cleanup;
  try {
    const res = await api("/api/cleanup/job");
    const job = res.job || {};
    const prev = c.job;
    c.job = job;
    if (prev && cleanupRunning(prev) && !cleanupRunning(job)) {
      if (job.state === "done") toast(job.message || "Leftovers removed.", "ok");
      else if (job.state === "error") toast(job.error || job.message || "Clean failed.", "err");
      c.selected.clear();
      renderCleanup();
      await scanCleanup();
      return;
    }
  } catch (e) {
    if (!quiet) c.error = e.message;
  }
  renderCleanup();
  stopCleanupPoll();
  if (cleanupRunning(c.job) && state.page === "files") {
    c.timer = setTimeout(() => { refreshCleanupJob(true); }, 1000);
  }
}

async function startCleanup(btn) {
  const c = state.cleanup;
  if (c.busy || !c.selected.size) return;
  const paths = Array.from(c.selected);
  const cands = (c.data && c.data.candidates) || [];
  const picked = cands.filter((cand) => c.selected.has(cand.path));
  const files = picked.reduce((n, cand) => n + Number(cand.files || 0), 0);
  const bytes = picked.reduce((n, cand) => n + Number(cand.bytes || 0), 0);
  if (!confirm("Delete " + paths.length + " item(s) (" + files + " file(s), " + fmtBytes(bytes) + ") on the PS5?\n\nOnly the selected leftovers made by this app are removed. This cannot be undone.")) return;
  c.busy = true;
  if (btn) btn.disabled = true;
  try {
    const res = await postJSON("/api/cleanup/start", { paths, confirm: true });
    c.job = res.job || res;
    c.error = "";
    toast("Deleting the selected leftovers...", "ok");
  } catch (e) {
    c.error = e.message;
    toast(e.message, "err");
  }
  c.busy = false;
  renderCleanup();
  if (cleanupRunning(c.job)) refreshCleanupJob(true);
}

/* ---------- storage overview ---------- */

function renderStorage() {
  const s = state.storage;
  const note = $("#storage-note");
  const body = $("#storage-body");
  if (note) {
    if (s.error) note.textContent = s.error;
    else if (s.loading && !s.data) note.textContent = "Reading free space...";
    else note.textContent = "";
  }
  if (!body) return;
  const d = s.data;
  if (!d) { body.innerHTML = ""; return; }
  const con = d.console || {};
  const pc = d.pc || {};
  const lines = [];
  if (con.reachable) {
    lines.push('<div class="storage-line"><b>PS5 free space</b> ' + fmtBytes(con.freeBytes || 0) + " free of " + fmtBytes(con.totalBytes || 0) + (con.usedBytes != null ? " &middot; " + fmtBytes(con.usedBytes) + " used" : "") + "</div>");
  } else {
    lines.push('<div class="storage-line"><b>PS5 free space</b> ' + esc(con.error || "The shell server did not answer. Free space on the PS5 is not known now.") + "</div>");
  }
  const folders = Array.isArray(d.ps5Folders) ? d.ps5Folders.slice(0, 8) : [];
  if (folders.length) {
    lines.push('<div class="muted small" style="margin-top:6px"><b>Biggest folders in /data on the PS5</b>' + (d.ps5FoldersTruncated ? " (list capped)" : "") + ":</div>");
    lines.push(folders.map((f) => '<div class="storage-line">' + esc(f.path) + " &middot; " + (f.note === "not measured" ? "size not measured" : fmtBytes(f.bytes || 0)) + (f.files != null ? " &middot; " + f.files + " file(s)" : "") + (f.note && f.note !== "measured" && f.note !== "not measured" ? ' <span class="muted small">(' + esc(f.note) + ")</span>" : "") + "</div>").join(""));
  } else if (d.ps5FoldersError) {
    lines.push('<div class="muted small">Cannot read /data on the PS5: ' + esc(d.ps5FoldersError) + "</div>");
  }
  lines.push('<div class="muted small" style="margin-top:8px"><b>On this PC</b>' + (pc.partial ? " (size pass stopped early, sizes may be low)" : "") + ":</div>");
  lines.push('<div class="storage-line">Backups ' + fmtBytes(pc.backupsBytes || 0) + " &middot; Saves " + fmtBytes(pc.savesBytes || 0) + " &middot; Dumps " + fmtBytes(pc.dumpsBytes || 0) + " &middot; Logs " + fmtBytes(pc.logsBytes || 0) + "</div>");
  lines.push('<div class="storage-line">Total backups on this PC: <b>' + fmtBytes(pc.totalPcBackupsBytes != null ? pc.totalPcBackupsBytes : ((pc.backupsBytes || 0) + (pc.savesBytes || 0) + (pc.dumpsBytes || 0))) + "</b>" + (pc.diskFreeBytes != null ? " &middot; PC disk free " + fmtBytes(pc.diskFreeBytes) + " of " + fmtBytes(pc.diskTotalBytes || 0) : "") + "</div>");
  if (d.time) lines.push('<div class="muted small">Read at ' + esc(d.time) + (d.cached ? " (saved copy; press Refresh for a new read)" : "") + "</div>");
  body.innerHTML = lines.join("");
}

async function loadStorage(refresh, btn) {
  const s = state.storage;
  if (s.loading) return;
  s.loading = true;
  if (btn) btn.disabled = true;
  renderStorage();
  try {
    const data = await api("/api/storage/overview" + (refresh ? "?refresh=1" : ""));
    s.data = data;
    s.error = "";
  } catch (e) {
    s.error = e.message;
  }
  s.loading = false;
  if (btn && document.body.contains(btn)) btn.disabled = false;
  renderStorage();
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
  else { stopGamesPolling(); stopForgePolling(); }
  if (name === "monitor") startMonitorPolling();
  else stopMonitorPolling();
  if (name === "media") startSavesPolling();
  else stopSavesPolling();
  if (name !== "files") { stopAppUsbPoll(); stopUsbCopyPoll(); stopCleanupPoll(); }
  if (name !== "processes") stopShellWatchPoll();
  if (name !== "media") { stopBackupAllPoll(); stopMediaBackupPoll(); stopBackupCheckPoll(); }
  loadPage(name);
}

function updateUsbFields() {
  const box = $("#usb-save-fields");
  if (!box) return;
  box.hidden = !($("#usb-kind").value === "saves" && $("#usb-direction").value === "to_usb");
}

async function loadUsbDrives() {
  const box = $("#usb-drives");
  const sel = $("#usb-mount");
  const note = $("#usb-space-note");
  if (!box || !sel) return;
  box.innerHTML = "<span class=\"muted small\">Reading USB drives...</span>";
  if (note) {
    note.textContent = "";
    note.hidden = true;
  }
  try {
    const data = await api("/api/usb/drives");
    const drives = data.drives || [];
    const spaceError = data.space_error || "";
    const old = sel.value;
    sel.innerHTML = "";
    box.innerHTML = "";
    if (!drives.length) {
      const empty = document.createElement("span");
      empty.className = "muted small";
      empty.textContent = spaceError
        ? "No USB drive with files is visible on the PS5 (looked at /mnt/usb0 to /mnt/usb7)."
        : "No USB drive is mounted on the PS5 (looked at /mnt/usb0 to /mnt/usb7).";
      box.appendChild(empty);
    } else {
      drives.forEach((drive) => {
        const opt = document.createElement("option");
        opt.value = drive.mount;
        opt.textContent = drive.name + (drive.space_known ? " - " + fmtBytes(drive.free) + " free of " + fmtBytes(drive.total) : " - free space not known");
        sel.appendChild(opt);
        const chip = document.createElement("span");
        chip.className = "chip";
        chip.textContent = drive.name + (drive.space_known ? ": " + fmtBytes(drive.free) + " free" : ": mounted, free space not known");
        box.appendChild(chip);
      });
      if (drives.some((drive) => drive.mount === old)) sel.value = old;
    }
    if (note && spaceError) {
      note.textContent = spaceError;
      note.hidden = false;
    }
  } catch (e) {
    box.innerHTML = "<span class=\"muted small\"></span>";
    box.firstChild.textContent = e.message;
  }
}

/* ---------- copy to or from USB (background job) ---------- */

function stopUsbCopyPoll() {
  if (state.usbcopy.timer) {
    clearTimeout(state.usbcopy.timer);
    state.usbcopy.timer = null;
  }
}

function usbCopyJobRunning(job) {
  return !!(job && (job.active || job.state === "starting" || job.state === "running"));
}

function usbCopyStatusText(job) {
  if (!job || job.state === "idle") return "";
  const name = job.direction === "from_usb" ? "Copy to this PC" : "Copy to the USB drive";
  if (!usbCopyJobRunning(job)) {
    if (job.state === "done") return job.message || (name + " finished.");
    if (job.state === "cancelled") return job.message || (name + " cancelled.");
    return job.message || job.error || (name + " failed.");
  }
  const parts = [job.message || (name + ": working...")];
  if (job.currentFile) parts.push(job.currentFile);
  if (job.totalFiles) parts.push((job.filesDone || 0) + " of " + job.totalFiles + " files");
  if (job.totalBytes) {
    const done = Math.min(job.bytesDone || 0, job.totalBytes);
    const pct = Math.floor((done * 100) / job.totalBytes);
    parts.push(fmtBytes(done) + " of " + fmtBytes(job.totalBytes) + " (" + pct + "%)");
  }
  return parts.join(" | ");
}

function renderUsbCopy() {
  const btn = $("#usb-copy");
  if (!btn) return;
  const job = state.usbcopy.job;
  const active = usbCopyJobRunning(job);
  btn.disabled = active || !!state.usbcopy.busy;
  const cancelBtn = $("#usb-cancel");
  if (cancelBtn) cancelBtn.hidden = !active;
  const result = $("#usb-result");
  const text = usbCopyStatusText(job);
  if (result && text) result.textContent = text;
}

function scheduleUsbCopyPoll() {
  stopUsbCopyPoll();
  if (state.page !== "files") return;
  state.usbcopy.timer = setTimeout(usbCopyPoll, 1000);
}

async function usbCopyPoll() {
  state.usbcopy.timer = null;
  if (state.page !== "files") return;
  try {
    const data = await api("/api/usb/copy/job");
    state.usbcopy.job = data.job || data;
  } catch (e) {
    state.usbcopy.timer = setTimeout(usbCopyPoll, 2000);
    return;
  }
  const job = state.usbcopy.job;
  renderUsbCopy();
  if (usbCopyJobRunning(job)) {
    scheduleUsbCopyPoll();
    return;
  }
  state.usbcopy.busy = false;
  const result = $("#usb-result");
  if (job && job.state === "done") {
    if (result) result.textContent = job.message || "The copy finished.";
    toast(job.message || "The copy finished.", "ok");
    await loadUsbDrives();
  } else if (job && job.state === "error") {
    if (result) result.textContent = job.message || job.error || "The copy failed.";
    toast(job.message || job.error || "The copy failed.", "err");
  } else if (job && job.state === "cancelled") {
    if (result) result.textContent = job.message || "Copy cancelled.";
    toast(job.message || "Copy cancelled.", "ok");
    await loadUsbDrives();
  }
  renderUsbCopy();
}

async function loadUsbCopyJob() {
  try {
    const data = await api("/api/usb/copy/job");
    state.usbcopy.job = data.job || null;
  } catch (e) {
    return;
  }
  renderUsbCopy();
  if (usbCopyJobRunning(state.usbcopy.job)) scheduleUsbCopyPoll();
}

async function usbCopy() {
  if (state.usbcopy.busy || usbCopyJobRunning(state.usbcopy.job)) return;
  const mount = $("#usb-mount").value;
  const direction = $("#usb-direction").value;
  const kind = $("#usb-kind").value;
  const result = $("#usb-result");
  if (!mount) {
    toast("No USB drive is selected. Plug in a drive and press Refresh drives.", "err");
    return;
  }
  const body = { mount, direction, kind };
  if (kind === "saves" && direction === "to_usb") {
    body.user = $("#usb-save-user").value.trim();
    body.platform = $("#usb-save-platform").value;
    body.titleId = $("#usb-save-title").value.trim().toUpperCase();
    if (!body.user || !body.titleId) {
      toast("Enter the console user and the save title ID.", "err");
      return;
    }
  }
  state.usbcopy.busy = true;
  if (result) result.textContent = "Starting the copy...";
  renderUsbCopy();
  try {
    const data = await postJSON("/api/usb/copy", body);
    state.usbcopy.job = data.job || data;
    scheduleUsbCopyPoll();
  } catch (e) {
    if (result) result.textContent = e.message;
    toast(e.message, "err");
  } finally {
    state.usbcopy.busy = false;
    renderUsbCopy();
  }
}

async function usbCopyCancel() {
  try {
    const data = await postJSON("/api/usb/copy/cancel", {});
    state.usbcopy.job = data.job || state.usbcopy.job;
    toast(data.message || "Stopping the copy...", "ok");
    renderUsbCopy();
    scheduleUsbCopyPoll();
  } catch (e) {
    toast(e.message, "err");
  }
}

/* ---------- app backup and restore to USB ---------- */

function stopAppUsbPoll() {
  if (state.appusb.timer) {
    clearTimeout(state.appusb.timer);
    state.appusb.timer = null;
  }
}

function appUsbJobRunning(job) {
  return !!(job && job.active);
}

function appUsbStatusText(job) {
  if (!job || job.state === "idle" || !job.action) return "";
  const name = (job.action === "restore" ? "Restore " : "Backup ") + (job.appId || "");
  if (!job.active) {
    if (job.state === "done") return job.message || (name + " finished.");
    if (job.state === "cancelled") return job.message || (name + " cancelled.");
    return job.message || job.error || (name + " failed.");
  }
  const parts = [name + ": " + (job.message || job.phase || "Working...")];
  if (job.totalFiles) parts.push((job.filesDone || 0) + " of " + job.totalFiles + " files");
  if (job.totalBytes) parts.push(fmtBytes(job.bytesDone || 0) + " of " + fmtBytes(job.totalBytes));
  return parts.join(" | ");
}

function renderAppUsb() {
  const mountSel = $("#appusb-mount");
  if (!mountSel) return;
  const d = state.appusb.data || { drives: [], installed: [], backups: [] };
  const job = state.appusb.job || d.job || null;
  const active = appUsbJobRunning(job);
  const oldMount = mountSel.value;
  mountSel.innerHTML = "";
  const drives = d.drives || [];
  if (!drives.length) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "No USB drive mounted on the PS5";
    mountSel.appendChild(opt);
  }
  drives.forEach((drive) => {
    const opt = document.createElement("option");
    opt.value = drive.mount;
    opt.textContent = drive.name + (drive.space_known ? " - " + fmtBytes(drive.free) + " free" : " - mounted");
    mountSel.appendChild(opt);
  });
  if (drives.some((drive) => drive.mount === oldMount)) mountSel.value = oldMount;
  const mount = mountSel.value || "";
  const appSel = $("#appusb-app");
  if (appSel) {
    const old = appSel.value;
    appSel.innerHTML = "";
    const apps = d.installed || [];
    if (!apps.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No app folder in /data/homebrew";
      appSel.appendChild(opt);
    }
    apps.forEach((app) => {
      const opt = document.createElement("option");
      opt.value = app.appId;
      opt.textContent = app.appId + " - " + app.title + (app.version ? " " + app.version : "");
      appSel.appendChild(opt);
    });
    if (apps.some((app) => app.appId === old)) appSel.value = old;
  }
  const usbSel = $("#appusb-usb");
  if (usbSel) {
    const old = usbSel.value;
    usbSel.innerHTML = "";
    const backups = (d.backups || []).filter((b) => !mount || b.mount === mount);
    if (!backups.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No app backup on this USB drive";
      usbSel.appendChild(opt);
    }
    backups.forEach((b) => {
      const opt = document.createElement("option");
      opt.value = b.mount + "|" + b.appId;
      const bits = [b.appId + " - " + b.title + (b.version ? " " + b.version : "")];
      if (b.hasInfo) bits.push(b.files + " files, " + fmtBytes(b.bytes));
      if (b.backedUp) bits.push("saved " + b.backedUp);
      opt.textContent = bits.join(" | ");
      usbSel.appendChild(opt);
    });
    if (backups.some((b) => b.mount + "|" + b.appId === old)) usbSel.value = old;
  }
  const backupBtn = $("#appusb-backup");
  if (backupBtn) backupBtn.disabled = active || !mount || !appSel || !appSel.value;
  const restoreBtn = $("#appusb-restore");
  if (restoreBtn) restoreBtn.disabled = active || !usbSel || !usbSel.value;
  const replaceBox = $("#appusb-replace");
  if (replaceBox) replaceBox.disabled = active;
  const cancelBtn = $("#appusb-cancel");
  if (cancelBtn) cancelBtn.hidden = !active;
  const status = $("#appusb-status");
  if (status) {
    status.textContent = appUsbStatusText(job) || (state.appusb.loading ? "Reading app folders and USB drives..." : "");
  }
}

async function loadAppUsb(quiet) {
  const mountSel = $("#appusb-mount");
  const status = $("#appusb-status");
  if (!mountSel) return;
  if (!state.config || !state.config.host) {
    state.appusb.data = { drives: [], installed: [], backups: [], job: null };
    state.appusb.error = "";
    renderAppUsb();
    if (status) status.textContent = "Set the PS5 address first.";
    return;
  }
  if (!quiet) {
    state.appusb.loading = true;
    if (status) status.textContent = "Reading app folders and USB drives...";
  }
  try {
    const m = mountSel.value || "";
    const data = await api("/api/apps/usb" + (m ? "?mount=" + encodeURIComponent(m) : ""));
    state.appusb.data = data;
    state.appusb.error = "";
    if (data.job) state.appusb.job = data.job;
  } catch (e) {
    state.appusb.error = e.message;
    if (status) status.textContent = e.message;
  }
  state.appusb.loading = false;
  renderAppUsb();
  if (appUsbJobRunning(state.appusb.job)) scheduleAppUsbPoll();
}

function scheduleAppUsbPoll() {
  stopAppUsbPoll();
  if (state.page !== "files") return;
  state.appusb.timer = setTimeout(appUsbPoll, 1000);
}

async function appUsbPoll() {
  state.appusb.timer = null;
  if (state.page !== "files") return;
  try {
    const data = await api("/api/apps/usb/job");
    state.appusb.job = data.job || data;
  } catch (e) {
    state.appusb.timer = setTimeout(appUsbPoll, 2000);
    return;
  }
  const job = state.appusb.job;
  renderAppUsb();
  if (appUsbJobRunning(job)) {
    scheduleAppUsbPoll();
    return;
  }
  state.appusb.busy = false;
  if (job && job.state === "done") toast(job.message || "App backup job finished.", "ok");
  else if (job && job.state === "error") toast(job.message || job.error || "The app backup job failed.", "err");
  else if (job && job.state === "cancelled") toast(job.message || "The app backup job was cancelled.", "ok");
  await loadAppUsb(true);
}

async function appUsbStart(action, btn) {
  if (state.appusb.busy) return;
  const mount = $("#appusb-mount").value;
  if (!mount) {
    toast("No USB drive is mounted on the PS5.", "err");
    return;
  }
  const result = $("#appusb-result");
  let body;
  let question;
  if (action === "backup") {
    const appId = $("#appusb-app").value;
    if (!appId) {
      toast("Pick an app folder to back up.", "err");
      return;
    }
    const replace = !!($("#appusb-replace") && $("#appusb-replace").checked);
    body = { mount, appId, replace };
    question = "Back up " + appId + " from the PS5 to " + mount + "?\n\nIt copies the app folder to the USB drive and checks the copy."
      + (replace ? "\n\nWARNING: this replaces the older backup of " + appId + " on the USB drive." : "");
  } else {
    const pick = ($("#appusb-usb").value || "").split("|");
    const bmount = pick[0] || "";
    const appId = pick[1] || "";
    if (!bmount || !appId) {
      toast("Pick an app backup on the USB drive.", "err");
      return;
    }
    body = { mount: bmount, appId };
    question = "Restore " + appId + " from " + bmount + " to the PS5?\n\nThe backup is copied to a staging folder and checked first. The app folder on the PS5 moves to /data/ps5-aio-studio-backup/" + appId + " first, then the restored folder is put in place. No file on the USB drive is changed.";
  }
  if (!confirm(question)) return;
  state.appusb.busy = true;
  if (result) result.textContent = "";
  if (btn) btn.disabled = true;
  try {
    const data = await postJSON("/api/apps/usb/" + action, body);
    state.appusb.job = data.job || data;
    renderAppUsb();
    scheduleAppUsbPoll();
  } catch (e) {
    toast(e.message, "err");
    if (result) result.textContent = e.message;
  } finally {
    state.appusb.busy = false;
    renderAppUsb();
  }
}

async function appUsbCancel() {
  try {
    const data = await postJSON("/api/apps/usb/cancel", {});
    state.appusb.job = data.job || state.appusb.job;
    toast(data.message || "Stopping after the current file...", "ok");
    renderAppUsb();
    scheduleAppUsbPoll();
  } catch (e) {
    toast(e.message, "err");
  }
}

async function loadPage(name) {
  try {
    if (name === "dashboard") { await loadDashboard(); loadStorage(false); }
    else if (name === "jailbreak") await loadJailbreak();
    else if (name === "store") await loadStore();
    else if (name === "games") { await loadGames(); refreshDumpCheck(); refreshForge(); refreshDumpCompare(); loadDlcemu(); }
    else if (name === "cheats") { await loadCheats(); loadPatches(); loadLiveStatus(false); }
    else if (name === "installer") { await refreshPkgStatus(); await loadHistory(); }
    else if (name === "payloads") { await loadPayloads(); loadRepos(); }
    else if (name === "processes") { await loadProcesses(); loadLaunch(); loadShellWatch(); }
    else if (name === "hen") await loadHen();
    else if (name === "services") await loadServices();
    else if (name === "logs") { renderLogsStatus(); await refreshLogs(); }
    else if (name === "files") { await loadFiles(state.files.path || "/"); updateUsbFields(); loadUsbDrives(); loadAppUsb(); loadUsbCopyJob(); refreshCleanupJob(true); renderCleanup(); }
    else if (name === "monitor") { await loadMonitor(); loadTelemetry(); loadPlaytime(); }
    else if (name === "media") { await loadSaves(); await loadMedia(); refreshSaveBulk(); loadSavesSchedule(); loadTrophies(); refreshMediaBackup(true); refreshBackupCheck(true); refreshBackupAll(true); renderBackupAll(); }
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
    state.storeLimit = 60;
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

  const rbBtn = ev.target.closest("[data-rollback]");
  if (rbBtn) {
    const id = rbBtn.dataset.rollbackId;
    const backup = rbBtn.dataset.rollback;
    if (!confirm("Put the old copy back on the PS5? The file that is on the PS5 now is kept in data/backups first.")) return;
    const old = rbBtn.innerHTML;
    rbBtn.disabled = true;
    rbBtn.innerHTML = '<span class="spinner"></span><span>Working...</span>';
    try {
      const res = await postJSON("/api/store/rollback", { id, backup, asset: rbBtn.dataset.rollbackAsset || "" });
      toast(res.message || "Old copy put back on the PS5.", "ok");
      delete state.storeVersions[id];
      checkInstalled(true);
      await loadStore();
    } catch (e) {
      toast(e.message, "err");
      if (document.body.contains(rbBtn)) { rbBtn.disabled = false; rbBtn.innerHTML = old; }
    }
    return;
  }

  if (ev.target.closest("#svc-refresh") || ev.target.closest("#sm-refresh")) { loadServices(); return; }
  if (ev.target.closest("#sm-scan")) { smAction("scan", "", ev.target.closest("#sm-scan")); return; }
  const smMountBtn = ev.target.closest("[data-sm-mount]");
  if (smMountBtn) { smAction("mount", smMountBtn.dataset.smMount, smMountBtn); return; }
  const smUnmountBtn = ev.target.closest("[data-sm-unmount]");
  if (smUnmountBtn) { smAction("unmount", smUnmountBtn.dataset.smUnmount, smUnmountBtn); return; }
  if (ev.target.closest("#sm-log-btn")) { toggleSmLog(); return; }
  if (ev.target.closest("#nd-refresh")) { loadServices(); return; }
  if (ev.target.closest("#nd-save")) { saveNanoDns(ev.target.closest("#nd-save")); return; }
  if (ev.target.closest("#nd-log-btn")) { state.services.ndLogOpen = !state.services.ndLogOpen; renderNanoDns(); return; }
  if (ev.target.closest("#plug-refresh")) { loadServices(); return; }
  const plugDel = ev.target.closest("[data-plugin-del]");
  if (plugDel) { deletePlugin(plugDel.dataset.pluginDel, plugDel); return; }
  if (ev.target.closest("#console-add")) { consoleAction("add"); return; }
  const conSwitch = ev.target.closest("[data-console-switch]");
  if (conSwitch) { consoleAction("switch", { host: conSwitch.dataset.consoleSwitch }); return; }
  const conDel = ev.target.closest("[data-console-del]");
  if (conDel) {
    if (confirm("Remove the console profile " + conDel.dataset.consoleDel + "? The PS5 address stays as it is.")) {
      consoleAction("remove", { host: conDel.dataset.consoleDel });
    }
    return;
  }
  if (ev.target.closest("#pkg-preflight")) { checkPkgQueue(ev.target.closest("#pkg-preflight")); return; }

  if (ev.target.closest("#store-add")) {
    openStoreEditor(null);
    return;
  }

  if (ev.target.closest("#store-export")) {
    exportCustomItems();
    return;
  }

  if (ev.target.closest("#store-import")) {
    triggerStoreImport();
    return;
  }

  const shareCustom = ev.target.closest("[data-share-custom]");
  if (shareCustom) {
    shareCustomItem(shareCustom.dataset.shareCustom);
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

  const delBackup = ev.target.closest("[data-delete-backup]");
  if (delBackup) {
    deleteBackup(delBackup.dataset.deleteBackup, false);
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

  const gCompare = ev.target.closest("[data-game-compare]");
  if (gCompare) {
    startGameCompare(gCompare.dataset.gameCompare);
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
    state.guides.pinned = false;
    renderGuideCats();
    renderGuides();
    return;
  }

  if (ev.target.closest("[data-guide-pinned]")) {
    state.guides.pinned = true;
    state.guides.cat = "All";
    renderGuideCats();
    renderGuides();
    return;
  }

  const guidePin = ev.target.closest("[data-guide-pin]");
  if (guidePin) {
    toggleGuidePin(guidePin);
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

  const hexBtn = ev.target.closest("[data-hex]");
  if (hexBtn) {
    previewHex(hexBtn.dataset.hex);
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
    state.storeLimit = 60;
    renderStoreCats();
    renderStore();
    return;
  }

  if (ev.target.closest("#store-more")) {
    state.storeLimit = (state.storeLimit || 60) + 60;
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

  const favBtn = ev.target.closest("[data-fav-payload]");
  if (favBtn) {
    togglePayloadFavorite(favBtn);
    return;
  }

  const tagBtn = ev.target.closest("[data-tag-payload]");
  if (tagBtn) {
    editPayloadTags(tagBtn.dataset.tagPayload);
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

  if (ev.target.closest("#updates-check")) { checkUpdates(ev.target.closest("#updates-check"), false); return; }
  if (ev.target.closest("#updates-all")) { applyUpdates(null); return; }
  const updKey = ev.target.closest("[data-update-key]");
  if (updKey) { applyUpdates([updKey.dataset.updateKey]); return; }

  const launchBtn = ev.target.closest("[data-launch]");
  if (launchBtn) { launchTitle(launchBtn); return; }

  const repoOpen = ev.target.closest("[data-repo-open]");
  if (repoOpen) { toggleRepo(repoOpen.dataset.repoOpen); return; }
  const repoDel = ev.target.closest("[data-repo-del]");
  if (repoDel) { deleteRepo(repoDel.dataset.repoDel, repoDel); return; }
  const repoGet = ev.target.closest("[data-repo-get]");
  if (repoGet) { installRepoAsset(repoGet); return; }

  if (ev.target.closest("#pkg-net-go")) { pkgNetwork(ev.target.closest("#pkg-net-go")); return; }
  if (ev.target.closest("#store-net-go")) { storeNetwork(ev.target.closest("#store-net-go")); return; }

  const dlcBtn = ev.target.closest("[data-game-dlc]");
  if (dlcBtn) { startDlcDump(dlcBtn.dataset.gameDlc, dlcBtn); return; }
  const dcBtn = ev.target.closest("#dumpcheck-run");
  if (dcBtn) { startDumpCheck(dcBtn); return; }
  if (ev.target.closest("#forge-start")) { startForge(); return; }
  if (ev.target.closest("#forge-cancel")) { cancelForge(); return; }

  const fanPreset = ev.target.closest("[data-fan-preset]");
  if (fanPreset) { saveFan({ preset: fanPreset.dataset.fanPreset }, null); return; }
  if (ev.target.closest("#fan-save")) { saveFan({ temperature: Number($("#fan-temp").value), enable: true }, $("#fan-save")); return; }
  if (ev.target.closest("#fan-off")) {
    if (confirm("Turn fan control off? The PS5 returns to its own fan target.")) saveFan({ enable: false }, $("#fan-off"));
    return;
  }
  if (ev.target.closest("#fan-start")) { sendFanPayload(ev.target.closest("#fan-start")); return; }
  if (ev.target.closest("#mon-start")) { installAndSend("ps5-exporter", $("#mon-start")).then(() => setTimeout(loadMonitor, 5000)); return; }
  if (ev.target.closest("#mon-refresh")) { loadMonitor(); return; }
  const telSample = ev.target.closest("#tel-sample");
  if (telSample) { sampleTelemetry(telSample); return; }
  if (ev.target.closest("#tel-refresh")) { loadTelemetry(); return; }
  const telClear = ev.target.closest("#tel-clear");
  if (telClear) { clearTelemetry(telClear); return; }
  const playStart = ev.target.closest("#play-start");
  if (playStart) { startPlaytime(playStart); return; }
  const playStop = ev.target.closest("#play-stop");
  if (playStop) { stopPlaytime(playStop); return; }
  if (ev.target.closest("#play-refresh")) { loadPlaytime(); return; }
  const playReset = ev.target.closest("[data-play-reset]");
  if (playReset) { resetPlaytime(playReset); return; }
  const trophyScan = ev.target.closest("#trophies-scan");
  if (trophyScan) { scanTrophies(trophyScan); return; }
  const trophyAll = ev.target.closest("#trophies-backup");
  if (trophyAll) { backupTrophies(trophyAll, "", ""); return; }
  const trophyOne = ev.target.closest("[data-trophy-backup]");
  if (trophyOne) { backupTrophies(trophyOne, trophyOne.dataset.user || "", trophyOne.dataset.platform || ""); return; }
  const trophyDel = ev.target.closest("[data-trophy-del]");
  if (trophyDel) { deleteTrophyBackup(trophyDel); return; }

  if (ev.target.closest("#saves-refresh")) { loadSaves(); return; }
  const schedStart = ev.target.closest("#savesched-start");
  if (schedStart) { startSavesSchedule(schedStart); return; }
  const schedStop = ev.target.closest("#savesched-stop");
  if (schedStop) { stopSavesSchedule(schedStop); return; }
  if (ev.target.closest("#savesched-refresh")) { loadSavesSchedule(); return; }
  if (ev.target.closest("#saves-garlic-start")) { installAndSend("garlic-savemgr", $("#saves-garlic-start")); return; }
  if (ev.target.closest("#saves-job-cancel")) {
    postJSON("/api/saves/cancel", {}).then((res) => toast(res.message, "ok")).catch((e) => toast(e.message, "err"));
    return;
  }
  const bulkStart = ev.target.closest("#saves-bulk-start");
  if (bulkStart) { startSaveBulk(false, bulkStart); return; }
  const bulkAgain = ev.target.closest("#saves-bulk-refresh");
  if (bulkAgain) { startSaveBulk(true, bulkAgain); return; }
  const bulkCancel = ev.target.closest("#saves-bulk-cancel");
  if (bulkCancel) { cancelSaveBulk(bulkCancel); return; }
  const saveBackupBtn = ev.target.closest("[data-save-backup]");
  if (saveBackupBtn) { saveAction("backup", saveBackupBtn.dataset.saveBackup, saveBackupBtn); return; }
  const saveRestoreBtn = ev.target.closest("[data-save-restore]");
  if (saveRestoreBtn) { saveAction("restore", saveRestoreBtn.dataset.saveRestore, saveRestoreBtn); return; }
  const saveFilesBtn = ev.target.closest("[data-save-files]");
  if (saveFilesBtn) { showSaveFiles(saveFilesBtn.dataset.saveFiles); return; }
  const saveDelBtn = ev.target.closest("[data-save-del]");
  if (saveDelBtn) { deleteSaveBackup(saveDelBtn.dataset.saveDel, saveDelBtn); return; }
  if (ev.target.closest("#media-refresh")) { loadMedia(); return; }
  const mediaPlay = ev.target.closest("[data-media-play]");
  if (mediaPlay) { toggleMediaPlay(mediaPlay.dataset.mediaPlay); return; }
  const mediaDel = ev.target.closest("[data-media-del]");
  if (mediaDel) { deleteMedia(mediaDel.dataset.mediaDel, mediaDel.dataset.mediaName || "this capture", mediaDel); return; }
  const saveDelPs5 = ev.target.closest("[data-save-del-ps5]");
  if (saveDelPs5) { deleteSavePs5(saveDelPs5.dataset.saveDelPs5, saveDelPs5); return; }
  const swRestart = ev.target.closest("#shellwatch-restart");
  if (swRestart) { restartShellWatch(); return; }
  if (ev.target.closest("#media-backup-start")) { startMediaBackup(ev.target.closest("#media-backup-start")); return; }
  if (ev.target.closest("#media-backup-cancel")) { cancelMediaBackup(); return; }
  if (ev.target.closest("#backupcheck-quick")) { startBackupCheck(false, ev.target.closest("#backupcheck-quick")); return; }
  if (ev.target.closest("#backupcheck-deep")) { startBackupCheck(true, ev.target.closest("#backupcheck-deep")); return; }
  if (ev.target.closest("#backupall-start")) { startBackupAll(ev.target.closest("#backupall-start")); return; }
  if (ev.target.closest("#backupall-cancel")) { cancelBackupAll(); return; }
  if (ev.target.closest("#cleanup-scan")) { scanCleanup(ev.target.closest("#cleanup-scan")); return; }
  if (ev.target.closest("#cleanup-delete")) { startCleanup(ev.target.closest("#cleanup-delete")); return; }
  if (ev.target.closest("#storage-refresh")) { loadStorage(true, ev.target.closest("#storage-refresh")); return; }

  if (ev.target.closest("#log-debug")) { toggleLogDebug(); return; }
  if (ev.target.closest("#log-snapshot")) { snapshotLogs(ev.target.closest("#log-snapshot")); return; }

  const folderSizeBtn = ev.target.closest("[data-folder-size]");
  if (folderSizeBtn) { folderSizeAction(folderSizeBtn.dataset.folderSize, folderSizeBtn); return; }
  const extractBtn = ev.target.closest("[data-extract]");
  if (extractBtn) { extractFile(extractBtn.dataset.extract, extractBtn); return; }
  if (ev.target.closest("#filesel-delete")) { fileBulk("delete"); return; }
  if (ev.target.closest("#filesel-copy")) { fileBulk("copy"); return; }
  if (ev.target.closest("#filesel-move")) { fileBulk("move"); return; }
  if (ev.target.closest("#filesel-clear")) { state.files.selected.clear(); renderFiles(); return; }
  const ejectBtn = ev.target.closest("#file-eject");
  if (ejectBtn) { ejectDrive(ejectBtn); return; }
  const upRetry = ev.target.closest("[data-up-retry]");
  if (upRetry) { retryUpload(upRetry.dataset.upRetry); return; }
  const upCancel = ev.target.closest("[data-up-cancel]");
  if (upCancel) { cancelUpload(upCancel.dataset.upCancel); return; }
  const upDismiss = ev.target.closest("[data-up-dismiss]");
  if (upDismiss) { dismissUpload(upDismiss.dataset.upDismiss); return; }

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

  const logClose = ev.target.closest("#send-log-close");
  if (logClose) {
    const logBox = $("#send-log");
    if (logBox) logBox.hidden = true;
    return;
  }

  const snapRestore = ev.target.closest("[data-snapshot-restore]");
  if (snapRestore) {
    restoreHenSnapshot(snapRestore);
    return;
  }

  const snapDelete = ev.target.closest("[data-snapshot-delete]");
  if (snapDelete) {
    deleteHenSnapshot(snapDelete);
    return;
  }

  const cheatRefresh = ev.target.closest("#cheats-refresh");
  if (cheatRefresh) { if (!state.cheats.loadingIndex) loadCheatsIndex(true); return; }

  if (ev.target.closest("#cheats-refresh-context")) { loadCheatsContext(); return; }
  if (ev.target.closest("#cheats-ps5-refresh")) { loadCheatsPs5(); return; }

  const cheatSource = ev.target.closest("[data-cheat-filter]");
  if (cheatSource) {
    state.cheats.source = cheatSource.dataset.cheatFilter || "all";
    state.cheats.limit = 40;
    state.cheats.pick = "";
    renderCheatsLibrary();
    return;
  }

  const cheatMore = ev.target.closest("[data-cheat-more]");
  if (cheatMore) { state.cheats.limit += 40; renderCheatsLibrary(); return; }

  const cheatPick = ev.target.closest("[data-cheat-pick]");
  if (cheatPick) {
    const tid = cheatPick.dataset.cheatPick || "";
    state.cheats.pick = state.cheats.pick === tid ? "" : tid;
    renderCheatsLibrary();
    return;
  }

  const cheatInfo = ev.target.closest("[data-cheat-info]");
  if (cheatInfo) { showCheatInfo(cheatInfo); return; }

  const cheatSend = ev.target.closest("[data-cheat-send]");
  if (cheatSend) { sendCheat(cheatSend); return; }

  const cheatDel = ev.target.closest("[data-cheat-del]");
  if (cheatDel) { removeCheatFile(cheatDel); return; }

  const liveCheck = ev.target.closest("#live-check");
  if (liveCheck) { loadLiveStatus(true, liveCheck); return; }
  const liveLoad = ev.target.closest("#live-load");
  if (liveLoad) { loadLiveCheats(liveLoad); return; }
  const liveOff = ev.target.closest("#live-off");
  if (liveOff) { turnOffAllLive(liveOff); return; }
  const liveMod = ev.target.closest("[data-live-mod]");
  if (liveMod) { toggleLiveMod(liveMod); return; }

  if (ev.target.closest("#find-ftp-port")) { findFtpPort(); return; }

  const fwRefresh = ev.target.closest("#fw-refresh");
  if (fwRefresh) { refreshFirmware(fwRefresh); return; }

  if (ev.target.closest("#auto-pkg-save")) { saveAutoPackage(); return; }

  if (ev.target.closest("#patches-refresh")) { if (!state.patches.loadingIndex) loadPatchesIndex(true); return; }
  if (ev.target.closest("#patches-ps5-refresh")) { loadPatchesPs5(); return; }

  const patchSend = ev.target.closest("[data-patch-send]");
  if (patchSend) { sendPatch(patchSend); return; }

  const patchDel = ev.target.closest("[data-patch-del]");
  if (patchDel) { removePatchFile(patchDel); return; }

  const startSaved = ev.target.closest("[data-start-saved]");
  if (startSaved) {
    startSavedPayload(startSaved);
    return;
  }

  const henTab = ev.target.closest("[data-hen-tab]");
  if (henTab) {
    selectHenTab(henTab.dataset.henTab);
    return;
  }

  if (ev.target.closest("#hen-other-refresh")) {
    const hid = otherHenId();
    if (hid) loadHenOther(hid, true);
    return;
  }

  if (ev.target.closest("#hen-other-save")) { saveHenOther(); return; }
  if (ev.target.closest("#hen-other-snap-save")) { saveOtherSnap(); return; }
  const otherSnapRestore = ev.target.closest("[data-othersnap-restore]");
  if (otherSnapRestore) { restoreOtherSnap(otherSnapRestore); return; }
  const otherSnapDelete = ev.target.closest("[data-othersnap-delete]");
  if (otherSnapDelete) { deleteOtherSnap(otherSnapDelete); return; }

  if (ev.target.closest("#dlcemu-refresh")) { loadDlcemu(); return; }
  if (ev.target.closest("#dlcemu-prepare")) { prepareDlcemu(ev.target.closest("#dlcemu-prepare")); return; }
  if (ev.target.closest("#dlcemu-send")) { sendDlcemu(ev.target.closest("#dlcemu-send")); return; }

  if (ev.target.closest("#hen-refresh") || ev.target.closest("#hen-plugins-refresh")) {
    loadHen();
    return;
  }

  if (ev.target.closest("#hen-plugin-add")) {
    addHenPluginRule();
    return;
  }

  const plugRemove = ev.target.closest("[data-nexplug-remove]");
  if (plugRemove) {
    const idx = Number(plugRemove.dataset.nexplugRemove);
    if (state.hen.plugins && state.hen.plugins.entries) {
      state.hen.plugins.entries.splice(idx, 1);
      renderHenPlugins();
      toast("Rule removed from the list. Press Save plugin rules to write plugins.ini.", "ok");
    }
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
  if (row && !ev.target.closest("button, a, input, label")) {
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
  if (ev.target.id === "auto-pkg-toggle") {
    setAutoPackage(ev.target.checked);
    return;
  }
  if (ev.target.id === "patches-game-select") {
    state.patches.game = ev.target.value;
    state.patches.sent = null;
    renderPatches();
    return;
  }
  if (ev.target.id === "patches-target") {
    state.patches.target = ev.target.value || "auto";
    return;
  }
  if (ev.target.id === "cheats-game-select") {
    state.cheats.game = ev.target.value;
    state.cheats.sent = null;
    renderCheats();
    return;
  }
  if (ev.target.id === "cheats-force") {
    state.cheats.force = ev.target.checked;
    renderCheats();
    return;
  }
  if (ev.target.id === "media-kind") { loadMedia(); return; }
  if (ev.target.id === "cleanup-selectall") {
    const on = ev.target.checked;
    state.cleanup.selected.clear();
    if (on && state.cleanup.data) (state.cleanup.data.candidates || []).forEach((cand) => state.cleanup.selected.add(cand.path));
    renderCleanup();
    return;
  }
  const cleanPick = ev.target.closest("[data-cleanup-pick]");
  if (cleanPick) {
    if (cleanPick.checked) state.cleanup.selected.add(cleanPick.dataset.cleanupPick);
    else state.cleanup.selected.delete(cleanPick.dataset.cleanupPick);
    renderCleanup();
    return;
  }
  if (ev.target.id === "tel-hours") { state.telemetry.hours = Number(ev.target.value) || 6; loadTelemetry(); return; }
  if (ev.target.id === "file-select-all") {
    const on = ev.target.checked;
    state.files.selected.clear();
    if (on) state.files.entries.forEach((e) => state.files.selected.add(e.path));
    renderFiles();
    return;
  }
  const fPick = ev.target.closest("[data-file-pick]");
  if (fPick) {
    if (fPick.checked) state.files.selected.add(fPick.dataset.filePick);
    else state.files.selected.delete(fPick.dataset.filePick);
    updateFileSelection();
    return;
  }
  const gPick = ev.target.closest("[data-game-pick]");
  if (gPick) {
    if (gPick.checked) state.games.selected.add(gPick.dataset.gamePick);
    else state.games.selected.delete(gPick.dataset.gamePick);
    renderGames();
    return;
  }
  if (ev.target.id === "dlcemu-pc") {
    state.dlc.game = ev.target.value;
    state.dlc.job = null;
    state.dlc.result = "";
    renderDlcemu();
    return;
  }
  if (ev.target.id === "dlcemu-remote") {
    state.dlc.remote = ev.target.value;
    renderDlcemu();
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
  const nexPlugAuto = ev.target.closest("[data-nexplug-auto]");
  if (nexPlugAuto) {
    const idx = Number(nexPlugAuto.dataset.nexplugAuto);
    const entry = state.hen.plugins && state.hen.plugins.entries && state.hen.plugins.entries[idx];
    if (entry) {
      entry.autoload = nexPlugAuto.checked;
      const row = nexPlugAuto.closest(".pl-row");
      if (row) row.classList.toggle("on", nexPlugAuto.checked);
    }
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

  const cheatsSearch = $("#cheats-search");
  if (cheatsSearch) cheatsSearch.addEventListener("input", (ev) => {
    state.cheats.q = ev.target.value.trim();
    state.cheats.limit = 40;
    state.cheats.pick = "";
    renderCheatsLibrary();
  });
  const cheatsPs5Search = $("#cheats-ps5-search");
  if (cheatsPs5Search) cheatsPs5Search.addEventListener("input", (ev) => {
    state.cheats.ps5q = ev.target.value.trim();
    renderCheatsPs5();
  });
  $("#store-search").addEventListener("input", (ev) => {
    state.storeFilter.q = ev.target.value.trim();
    state.storeLimit = 60;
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
  const betaBox = $("#store-betas");
  if (betaBox) betaBox.addEventListener("change", async () => {
    try {
      const saved = await postJSON("/api/config", { store_betas: betaBox.checked });
      state.config = Object.assign({}, state.config || {}, saved);
      state.storeLatest = { items: {}, time: 0, loaded: false, loading: false, error: "" };
      state.storeVersions = {};
      toast(betaBox.checked ? "Beta releases are on. The Store checks pre-releases too." : "Beta releases are off. The Store uses stable releases.", "ok");
      loadStoreLatest(true);
    } catch (e) {
      betaBox.checked = !betaBox.checked;
      toast(e.message, "err");
    }
  });
  $("#store-item-form").addEventListener("submit", saveStoreItem);
  const storeImportFile = $("#store-import-file");
  if (storeImportFile) storeImportFile.addEventListener("change", () => importStoreItems(storeImportFile.files[0]));
  $("#si-kind").addEventListener("change", () => syncStoreKind(true));
  $("#si-repo").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      probeStoreRepo();
    }
  });
  $("#find-ps5").addEventListener("click", findPs5);
  $("#proc-refresh").addEventListener("click", loadProcesses);
  const ps5PayloadRefresh = $("#ps5-payload-refresh");
  if (ps5PayloadRefresh) ps5PayloadRefresh.addEventListener("click", loadPs5Payloads);
  $("#proc-search").addEventListener("input", () => { if (state.procs.loaded) renderProcesses(); });
  $("#proc-hide-system").addEventListener("change", () => { if (state.procs.loaded) renderProcesses(); });
  $("#shell-form").addEventListener("submit", runShell);
  $("#hen-save-services").addEventListener("click", saveHenServices);
  $("#hen-save-payloads").addEventListener("click", saveHenPayloads);
  const henSaveOptions = $("#hen-save-options");
  if (henSaveOptions) henSaveOptions.addEventListener("click", saveHenOptions);
  const henSavePlugins = $("#hen-save-plugins");
  if (henSavePlugins) henSavePlugins.addEventListener("click", saveHenPlugins);
  $("#log-pause").addEventListener("click", toggleLogPause);
  $("#log-clear").addEventListener("click", clearLogs);
  $("#log-save").addEventListener("click", () => saveLogs($("#log-save")));
  $("#launch-refresh").addEventListener("click", loadLaunch);
  $("#launch-search").addEventListener("input", () => { if (state.launch.loaded) renderLaunch(); });
  $("#repo-add").addEventListener("click", () => addRepo($("#repo-add")));
  $("#repo-input").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); addRepo($("#repo-add")); } });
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
  const folderUpload = $("#folder-upload");
  if (folderUpload) folderUpload.addEventListener("change", async (ev) => {
    const files = Array.from(ev.target.files || []);
    ev.target.value = "";
    if (files.length) await uploadToPs5(files, true);
  });
  $("#file-newfolder").addEventListener("click", makeFolder);
  $("#usb-refresh").addEventListener("click", loadUsbDrives);
  $("#usb-copy").addEventListener("click", usbCopy);
  const usbCancel = $("#usb-cancel");
  if (usbCancel) usbCancel.addEventListener("click", usbCopyCancel);
  const appusbRefresh = $("#appusb-refresh");
  if (appusbRefresh) appusbRefresh.addEventListener("click", () => loadAppUsb());
  const appusbMount = $("#appusb-mount");
  if (appusbMount) appusbMount.addEventListener("change", () => loadAppUsb(true));
  const appusbBackup = $("#appusb-backup");
  if (appusbBackup) appusbBackup.addEventListener("click", () => appUsbStart("backup", appusbBackup));
  const appusbRestore = $("#appusb-restore");
  if (appusbRestore) appusbRestore.addEventListener("click", () => appUsbStart("restore", appusbRestore));
  const appusbCancel = $("#appusb-cancel");
  if (appusbCancel) appusbCancel.addEventListener("click", appUsbCancel);
  $("#usb-kind").addEventListener("change", updateUsbFields);
  $("#usb-direction").addEventListener("change", updateUsbFields);
  $("#file-bookmark").addEventListener("click", toggleBookmark);
  $("#file-zip").addEventListener("click", downloadFolderZip);
  $("#preview-close").addEventListener("click", closePreview);
  $("#settings-form").addEventListener("submit", saveSettings);
  $("#reset-settings").addEventListener("click", resetSettings);
  const settingsExport = $("#settings-export");
  if (settingsExport) settingsExport.addEventListener("click", exportSettings);
  const settingsImport = $("#settings-import");
  if (settingsImport) settingsImport.addEventListener("click", triggerSettingsImport);
  const settingsImportFile = $("#settings-import-file");
  if (settingsImportFile) settingsImportFile.addEventListener("change", (ev) => {
    const file = ev.target.files && ev.target.files[0];
    ev.target.value = "";
    importSettingsFile(file);
  });
  const appUpdateCheck = $("#app-update-check");
  if (appUpdateCheck) appUpdateCheck.addEventListener("click", () => checkAppUpdate(appUpdateCheck, { refresh: true }));
  const appUpdateInstall = $("#app-update-install");
  if (appUpdateInstall) appUpdateInstall.addEventListener("click", () => startSelfUpdate(appUpdateInstall));
  const bannerInstall = $("#app-update-banner-install");
  if (bannerInstall) bannerInstall.addEventListener("click", () => startSelfUpdate(bannerInstall));
  const bannerDismiss = $("#app-update-banner-dismiss");
  if (bannerDismiss) bannerDismiss.addEventListener("click", dismissAppUpdateBanner);
  const henSnapshotSave = $("#hen-snapshot-save");
  if (henSnapshotSave) henSnapshotSave.addEventListener("click", saveHenSnapshot);
  const henRestart = $("#hen-restart");
  if (henRestart) henRestart.addEventListener("click", restartHen);
  $("#backups-refresh").addEventListener("click", loadBackups);
  $("#backups-delete-all").addEventListener("click", () => deleteBackup("", true));
  $("#selftest-run").addEventListener("click", () => runSelfTest("full"));
  $("#selftest-safe").addEventListener("click", () => runSelfTest("safe"));
  $("#selftest-copy").addEventListener("click", copySelfTest);
  const setupHello = $("#setup-hello");
  if (setupHello) setupHello.addEventListener("click", sendHelloPayload);
  $("#jail-install").addEventListener("click", () => jailInstall("install"));
  $("#jail-library").addEventListener("click", () => jailInstall("library"));
  $("#jail-host-py").addEventListener("click", () => jailGetHost("py"));
  $("#jail-host-exe").addEventListener("click", () => jailGetHost("exe"));
  $("#jail-host-start").addEventListener("click", () => jailHostAction("start"));
  $("#jail-host-stop").addEventListener("click", () => jailHostAction("stop"));
  const ocStart = $("#oneclick-start");
  if (ocStart) ocStart.addEventListener("click", startOneclick);
  const ocStop = $("#oneclick-stop");
  if (ocStop) ocStop.addEventListener("click", stopOneclick);
  const elninoDownloadBtn = $("#elnino-download");
  if (elninoDownloadBtn) elninoDownloadBtn.addEventListener("click", elninoDownload);
  const elninoStartBtn = $("#elnino-host-start");
  if (elninoStartBtn) elninoStartBtn.addEventListener("click", () => elninoHostAction("start"));
  const elninoStopBtn = $("#elnino-host-stop");
  if (elninoStopBtn) elninoStopBtn.addEventListener("click", () => elninoHostAction("stop"));
  $("#auto-refresh").addEventListener("click", loadAutoload);
  $("#auto-save").addEventListener("click", saveAutoload);
  $("#auto-preset").addEventListener("click", applyBootPreset);
  $("#guides-search").addEventListener("input", (ev) => {
    state.guides.q = ev.target.value.trim();
    renderGuides();
  });
  const guidesCheck = $("#guides-check");
  if (guidesCheck) guidesCheck.addEventListener("click", checkGuideLinks);
  const guidesRemote = $("#guides-remote");
  if (guidesRemote) guidesRemote.addEventListener("click", () => refreshRemoteCatalog("guides", guidesRemote));
  const storeRemote = $("#store-remote");
  if (storeRemote) storeRemote.addEventListener("click", () => refreshRemoteCatalog("store", storeRemote));
  const dumpCompareCancel = $("#dumpcompare-cancel");
  if (dumpCompareCancel) dumpCompareCancel.addEventListener("click", cancelGameCompare);
  const autoDest = $("#auto-dest");
  if (autoDest) autoDest.addEventListener("change", updateAutoDest);
  updateAutoDest();
  $("#pkg-pick").addEventListener("click", pickPkg);
  $("#pkg-space-btn").addEventListener("click", checkSpace);
  $("#history-clear").addEventListener("click", clearHistory);
  $("#payload-search").addEventListener("input", (ev) => {
    state.payloadQuery = ev.target.value.trim();
    renderPayloads();
  });
  $("#proc-stop-all").addEventListener("click", stopAllPayloads);
  const swStart = $("#shellwatch-start");
  if (swStart) swStart.addEventListener("click", startShellWatch);
  const swStop = $("#shellwatch-stop");
  if (swStop) swStop.addEventListener("click", stopShellWatch);
  const swLeak = $("#shellwatch-leak");
  if (swLeak) swLeak.addEventListener("click", leakTest);
  const swDownload = $("#shellwatch-download");
  if (swDownload) swDownload.addEventListener("click", downloadShellWatch);
  const swAuto = $("#shellwatch-auto-restart");
  if (swAuto) swAuto.addEventListener("change", async () => {
    state.shellWatch.busy = true;
    swAuto.disabled = true;
    try {
      const saved = await postJSON("/api/config", { shellwatch_auto_restart: swAuto.checked });
      state.config = Object.assign({}, state.config || {}, saved);
      toast(swAuto.checked
        ? "Auto-restart is on. On a failed sample the watch sends shsrv from data/payloads once per 10 minutes."
        : "Auto-restart is off. A stall alert is still recorded.", "ok");
    } catch (e) {
      swAuto.checked = !swAuto.checked;
      toast(e.message, "err");
    }
    state.shellWatch.busy = false;
    renderShellWatch();
  });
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
  const foot = $("#side-foot");
  if (foot) foot.innerHTML = "v" + esc((state.config && state.config.version) || "9") + " &middot; PS5 only";
  renderSideConsole();
  await refreshStatus();
  showPage("dashboard");
  refreshPkgStatus();
  checkAppUpdateOnStart();
  setInterval(() => {
    if (document.hidden) return;
    if (state.page === "dashboard" || state.page === "settings") refreshStatus();
  }, 15000);
}

init();
