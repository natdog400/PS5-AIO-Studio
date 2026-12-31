# PS5-AIO-Studio (working name)

A PC-side all-in-one manager for a jailbroken PS5. It is the first step toward an
"Arisen Studio for PS5": one app to jailbreak the console, browse homebrew, install it,
send payloads, install PKG files, manage files, and find guides.

Right now it works with PS5 only. Other consoles can be added later.

## What it does today (v1.20 released)

See `CHECKLIST.md` for the full feature list: what is done and what comes next.

Earlier: new in v1.17 (released 2026-12-28 as a Windows .exe):

- **Less load on the PS5 shell server (shsrv)**: on nexHEN each bare TCP connect to port
  2323 starts a `sh` process on the PS5. Many of them fill the PS5 pipe memory
  (`kern.ipc.maxpipekva exceeded`) and shsrv stops answering; a console reboot brings it
  back. The service check no longer opens a bare connection to 2323: the Shell server card
  shows the last real shsrv answer (up to 10 minutes old) and "Not checked" before any
  real call. **Find my PS5** no longer probes 2323. The read-only self test uses its real
  `ps` and `df` calls as the port check. The playtime tracker with ps5-exporter off asks
  shsrv only every 5 minutes, not every 30 s tick. Tests: `tests/test_shsrv_probe.py`,
  `tests/test_playtime.py` (476 Python tests OK).
- **Windows `.exe` release v1.17**: `dist/PS5-AIO-Studio-v1.17.exe` (15,276,795 bytes,
  SHA-256 `671f5ef792658ebfe3c6d2dec94d6fe753d52534749a01df3e358fb33fb98b8d`) is attached
  to the GitHub release `v1.17` (`PS5-AIO-Studio v1.17 - Windows app`).

New in v1.20 (released 2026-12-31 as a Windows .exe):

- **Self-update progress no longer sticks at a percent**: `watchSelfUpdate()` in
  `web/app.js` now treats a dropped or `idle` update status after the start as a restart.
  The page shows "Restarting with the new app...", waits for `/api/config` to answer
  with the new version (up to about 2 minutes), then reloads. If the old version answers
  again, the page says the update did not finish instead of a false "did not answer".
  Tests: `tests/selfupdate_ui_test.mjs` (4 new cases).
- **New launcher after an update**: the new `.exe` server calls
  `launcher.replace_old_launcher()` (`launcher.py`, `app.py` `main()`). It closes launcher
  windows of the old `.exe` and opens the launcher window of the new `.exe` on the same
  port, so the user sees the launcher with the new version. A normal start keeps the
  open launcher window. Tests: 3 in `tests/test_selfupdate.py` (`ReplaceOldLauncherTest`).
- **Windows `.exe` release v1.20**: `dist/PS5-AIO-Studio-v1.20.exe` (15,422,546 bytes,
  SHA-256 `99f79d9a19b72f44601c4f0c31aae67387bb3b8cc4a6ff227b19d310350c21ea`) is attached
  to the GitHub release `v1.20` (`PS5-AIO-Studio v1.20 - Windows app`). Live update
  2026-12-31 on the real app (port 8765): v1.19 to v1.20, the server stopped, the new
  version answered in 5.6 s, the old v1.18 launcher windows closed, and one
  `PS5-AIO-Studio Launcher` window from `PS5-AIO-Studio-v1.20.exe` opened.

New in v1.19 (released 2026-12-31 as a Windows .exe):

- **Windows `.exe` release v1.19**: `dist/PS5-AIO-Studio-v1.19.exe` (15,415,519 bytes,
  SHA-256 `031513f8d33fe248d5e1a04f50f3512f21b1cbdb2840c2f96b5d8be02f0667d2`) is attached
  to the GitHub release `v1.19` (`PS5-AIO-Studio v1.19 - Windows app`). The exe started
  with a temp data folder on port 8798 and returned version 1.19.
- **Shell watch: Restart shsrv now**: the Processes page has a manual restart button when
  a local `shsrv*.elf` is in `data/payloads`. `POST /api/shellwatch/restart` needs
  `confirm: true`; it shares the 600 s cooldown with the auto-restart.
- **Save safety**: `POST /api/saves/delete-ps5` makes a fresh PC backup first, then deletes
  the save folder on the PS5 and its `savedata.db` rows (old DB copy kept). `delete_backup`
  now reports folder remove errors. Restore checks every file size and returns
  `restartHint` (a PS5 restart may be needed to see the save in the game). Live
  2026-12-30: `PPSA21783` deleted in 43.6 s (6 files, 72.4 MB backed up, 3 DB rows removed),
  then restored back in 9 s; `PPSA17221` was not touched.
- **Progress and resume for long jobs**: Store update fills `GET
  /api/updates/apply/job` (files, bytes, speed, ETA, message). Live: NFS Black Box v0.10
  to v1.0.10 (1,837 files, 328 MB) was updated in 569 s and the progress job showed live
  file and byte counts during the run. Save-to-PC copy reports `doneFiles`, `percent`, ETA
  and the current file, and keeps files already copied on the PC (resume).
- **USB copy and media backup-all**: USB copy checks the mount first (`df`) and gives a
  clear message when the USB drive is not mounted. `POST /api/media/backup/start` saves
  every capture to `data/backups/media/<stamp>/` with SHA-256 `index.json`, progress and
  cancel. Live: 8 captures, 88.1 MB, 8 hashes in the index.
- **Full backup wizard**: `POST /api/backup-all/start` runs trophies, saves, settings
  export, game list and a PC size summary as one job. Live: done, 4 trophy folders (39
  files, 34.4 MB), 2 saves (8 files, 284.0 MB), settings file, 1 game in the list, 305.2 MB
  in total.
- **PS5 cleanup tool**: `GET /api/cleanup/preview` lists only leftover app folders (staging,
  old app copies, dumps with their info file, `.part` files); `POST /api/cleanup/start`
  deletes only selected preview items after `confirm: true`. Live: preview took 6 s on a
  real 15.2 GB dump (size from its info file); deleted a leftover staging folder and an old
  app copy (1,009 files, 488.2 MB) with 0 errors.
- **Backup health and schedule alerts**: `POST /api/backups/verify/start` does a quick or
  deep check of saves, trophies and dumps and saves a hash manifest; the save schedule
  shows `alerts` (failed, missed, recovered). Live: quick and deep checks passed with 0
  missing and 0 changed.
- **Storage overview**: `GET /api/storage/overview` shows PS5 free/used space, the largest
  `/data` folders, PC backup and dump sizes and PC disk free. Live: 417.3 GB free of
  872.7 GB; `/data/homebrew` 16.81 GB.
- **Redacted bug report**: `GET /api/bugreport` and `/api/bugreport.txt` build a text report
  from the watch log and kernel log with IP addresses, emails, serial-like IDs and user
  paths removed.
- **Tests**: 807 Python tests OK, 17 Node UI test files OK. The UI was not viewed in a
  browser. `ps5link/ftpclient.py` now says "Cannot read the local file ... on this PC"
  when a local file read fails during an upload, not "PS5 FTP error".

Earlier: new in v1.18 (released 2026-12-30 as a Windows .exe):

- **Windows `.exe` release v1.18**: `dist/PS5-AIO-Studio-v1.18.exe` (15,326,493 bytes,
  SHA-256 `1b2a59a1414bf38873f57b20478b7f27c60bd9b46d5f5d8617f1fca7df18ab04`) is attached
  to the GitHub release `v1.18` (`PS5-AIO-Studio v1.18 - Windows app`). The exe started
  with a temp data folder on port 8798 and returned version 1.18.

- **Shell server watch, stall alerts and auto-restart (find and recover the shsrv stall)**:
  on the Processes page, a card logs one real `ps` call to shsrv at each tick (15 to 600 s,
  default 60 s) to `data/logs/shell-watch-*.jsonl`: time, delay, error, process count, the
  `sh` rows and kernel log lines about pipe memory or shsrv errors (scanned every second,
  so a full buffer does not hide them). **Download log** keeps the file. A failed sample
  writes an `alert` record and shows an `ALERT` block in the card (time, error, `sh`
  count, kernel log lines). A switch **Restart shsrv automatically after a stall**
  (`shellwatch_auto_restart`, default off, saved in `config.json`) sends a local
  `shsrv*.elf` from `data/payloads` to the ELF loader (port 9021) once per 10 minutes
  after a failed sample and records the result (`restart` record, `restarts`,
  `lastRestart`). Nothing is downloaded; with no local file the alert says so. The watch
  reads the switch at start, so the switch is locked while the watch runs. The
  **Leak test** opens 10 bare connections to port 2323 on purpose and counts the `sh` rows
  before and after; it needs the app header and `confirm: true`, warns about a PS5 reboot,
  and can stop shsrv until a reboot. API: `GET /api/shellwatch`, `GET /api/shellwatch/file`,
  `POST /api/shellwatch/start`, `POST /api/shellwatch/stop`, `POST /api/shellwatch/leak`.
  Tests: `tests/test_shellwatch.py` (28). Auto-restart on a real stall is not tested yet.
- **Scheduled save backup**: a new card on the Saves & Media page backs up all PS5 saves
  (every user, PS5 and PS4) to this PC `data/saves/` on a timer (1 to 168 hours, default
  24). **Start schedule** runs the first backup at once; the state is kept in
  `data/save-schedule.json` and resumes after an app restart. API: `GET
  /api/saves/schedule`, `GET /api/saves/schedule/job`, `POST /api/saves/schedule/start`,
  `POST /api/saves/schedule/stop`. It uses the existing bulk save backup job (read-only on
  the PS5) and skips a tick while another backup runs (retry after 60 s). Tests:
  `tests/test_savesched.py` (20), `tests/savesched_ui_test.mjs`. Browser check with a temp
  data folder: Start ran the first backup (0 saves on the console), next run shown, Stop
  turned it off. Not tested on a real PS5 with real saves yet.
- **Real PS5 results (13.40, nexHEN, source app)**: nexHEN sent from the PC library to the
  ELF loader (port 9021); shsrv answered with 94 processes. `/api/selftest` without
  `X-Studio` returned 403; with the header: 15 pass, 1 warn (autoload.txt), 0 fail. Firmware
  detect read 13.40 from the shsrv banner (WebKit Autoloader / Relapse). The Dashboard
  banner stayed hidden and **Check for app updates** said "You have the newest version
  (v1.17)." The auto-install switch stayed on after a page reload and an app restart, then
  was set back to off. The Shell server card showed "Not checked" on a fresh app and "On"
  after the Processes page. Six `/api/status` calls did not add `sh` rows. Each `ps` call
  showed one `sh` that exits (a new PID each time). The leak test opened 10 bare connects:
  1 `sh` before, 1 after (delta 0) and no pipe-memory kernel messages; the kernel log
  showed shsrv accepting, calling `elfldr_spawn` and closing each socket. So bare connects
  did not leak `sh` on this nexHEN build; the long-session stall cause is still open. The
  watch was left running at 60 s to catch it.
- **Watch log summary**: `GET /api/shellwatch` also returns `summary` from
  `shellwatch.summarize(records)`: sample, OK, error and leak counts, first and last
  time, the first failing sample (time, error, `sh` count, processes, `sh` rows, kernel
  log hits), `shCount` first/last/max, `shGrew`, `shsrvChanged`, kernel log hit count
  and keywords, and a one-line verdict. The Processes page shows it in a `SUMMARY`
  block above the sample list (Node UI test `tests/shellwatch_ui_test.mjs`). Viewed in the
  browser on the real PS5 sample: counts, `sh` trend and verdict showed, no console errors.
- **Update banner close button**: the Dashboard update banner has a small close (x)
  button. Closing it hides the banner for that update and saves the update identity
  (version, rebuilt flag, asset name, SHA-256) in `localStorage` under
  `ps5aio.updateBannerDismissed`. A new version or build shows the banner again. While
  an update runs, the banner stays and the close button is hidden. Not viewed in a
  browser yet.
- **Smaller `app.py`**: 4,391 to 1,083 lines. Route handlers moved unchanged into
  `ps5link/routefiles.py`, `ps5link/routestore.py`, `ps5link/routelive.py` and
  `ps5link/routedump.py` (mixins of `Handler`); shared helpers are in
  `ps5link/webutil.py`. Routes, responses and tests are unchanged.
- **More unit tests**: `tests/test_modules_extra.py` (66 tests) covers `ps5link/history.py`,
  `ps5link/media.py` and `ps5link/pkg.py`, which had no tests before.
- **v1.17 exe checked on the real PS5**: `dist/PS5-AIO-Studio-v1.17.exe` with a temp data
  folder on port 8798 returned version 1.17, `/api/selftest` 403 without `X-Studio` and
  15 pass / 1 warn / 0 fail with it, firmware 13.40 with nexHEN, and all 6 services up.
  The split app and the watch summary are in the v1.18 exe.
- **One-press jailbreak (7.00 to 13.60, WebKit Autoloader):** new card "Jailbreak my PS5 in
  one press" at the top of the Jailbreak page. **Start and wait for my PS5** starts the
  host tool on this PC, shows the PC LAN IP to use as the PS5 DNS, and watches new lines in
  `data/autoloader/host.log` until the console calls in (`called_in`). Steps show host, DNS
  and User's Guide state; the page polls every 2 s while the host runs. A preflight list
  shows if the PC is ready for the test (host tool file, host running, ports 53 and 443
  reported by the host log, PS5 address set), and after the console calls in a finish line
  checks the PS5 ELF loader (port 9021) and says when the jailbreak finished. The port
  check reads the host log lines (`DNS on UDP 53`, `HTTPS on TCP 443`), not a TCP connect,
  so it does not write a failed TLS handshake into the host log. Only a `handshake ok`
  line counts as the PS5 calling in. API: `GET/POST /api/autoloader/oneclick`. Tests:
  `tests/test_autoloader_oneclick.py` (30) and `tests/jailbreak_oneclick_ui_test.mjs`.
  Card viewed in a browser with a temp data folder. The real host on ports 53/443 and a
  real PS5 DNS change are not tested yet; the card preflight is ready for that manual
  test.
- **Real PS5 results, second round (13.40, nexHEN)** - the watch ran 71 samples across two
  logs with 0 errors and no kernel log hits (no stall yet). Restart nexHEN from the HEN
  page while the watch was active: the next sample answered in 441 ms, 1 `sh`, nexHEN
  running after. Trophies scan found 2 users and 4 folders; the real folders are
  `trophy2/nobackup` (PS5) and `trophy/data` (PS4), not title IDs; a backup of one user
  copied 11 files (12.7 MB) to the PC. Store **Check installed** checked 381 of 427 items
  (46 GitHub timeouts), found 15 installed and 3 updates. `ps5-exporter.elf` started from
  the PC library: telemetry sample took 51.0 C, fan 12.8 %, 41.0 W, 60 FPS, game
  PPSA47989; playtime tracked it (35 s, 1 session); Monitor read 52.0 C, 3.2 GHz, 42.3 W;
  `/metrics` returned 200 with 18 lines. The payload was stopped, process count back to 94.
- **`selftest` fix and more tests**: `ps5link/selftest.py` added the "FTP login and /data"
  row twice when the FTP login failed; fixed. `tests/test_modules_extra2.py` (44 tests)
  covers `ps5link/dumpcheck.py`, `ps5link/forge.py` and `ps5link/selftest.py`.
- **UI fixes from the browser review**: the "Restart the running HEN" card on the HEN page
  now disables the button and says `nexHEN-PS5.elf` is missing when that file is not in
  the PC payload library (`ps5link/hens.py` `restart_file` / `restart_ready`). The empty
  saves list on Saves & Media no longer blames the FTP connection when it is up. The
  stale Monitor notice did not happen again (the next poll hid it).

New in v1.16 (released 2026-12-28 as a Windows .exe):

- **Windows `.exe` release v1.16**: `dist/PS5-AIO-Studio-v1.16.exe` (15,272,465 bytes, SHA-256
  `c8f55e2b2105e55bfea444a884c1d690ba3af3ba66aeee78284aefdbef24c1cb`) is attached to the GitHub release `v1.16` (`PS5-AIO-Studio v1.16 - Windows app`).
- **Real-exe self-update checks (2026-12-28, temp folders, no PS5)**: the first v1.16 build
  had a bug: the update worker thread was a daemon, so Python killed it right after the
  server stopped and the wait/fallback to the old exe never ran. Fixed in
  `ps5link/selfupdate.py` (`daemon=not restart`) and the release asset was replaced
  (asset id 960295794). On the fixed build: v1.15 exe to v1.16 finished in 5.2 s (SHA-256
  matched, same port, version 1.16, `auto_update_app` false); a garbage new exe gave the
  old v1.16 exe back on the same port in 3.1 s; a sleeping new exe that never answered
  gave the old v1.16 exe back in 31.3 s (25 s wait, then relaunch).

- **Update banner button text**: the Dashboard banner button text was dark on the purple
  button (`.notice span` overrode the button color). Fixed in `web/style.css`.
- **Self-update safety and stability**: one update at a time (`state.selfUpdating`, both
  **Download and restart** buttons turn off during an update), auto-install writes
  "Updating to vX..." in the banner before the download starts, the restart wait is 42 s
  instead of 7 min, the old app stops its server first, starts the new exe and checks that
  it answers `/api/config` within 25 s; if it does not answer, the old exe starts again.
  The update check is saved for 10 minutes so starts do not use up the GitHub API limit;
  the Settings button asks GitHub again (`/api/app/update?refresh=1`) and the download
  always checks fresh. `GET /api/selftest` and `GET /api/selftest/write` now need the
  `X-Studio: 1` header. A failed backup of an old PS5 payload now stops the install
  instead of overwriting it without a copy. Tests in `tests/test_selfupdate.py`.
- **Jailbreak map checked again (2026-12-28)**: `kstuff-ng` v1.06 (26 December, 1.00 to
  14.42; use `kstuff-14xx.elf` on 14.xx) and ElKerninoStuff 0.1.6 (27 December, 14.00 to
  14.42; rest mode problems on 14.23 and 14.42 are still reported). ElNino, ElNino
  autoloader v1.0.7, nexHEN v1.50 and WebKit Autoloader v0.9.0 are the newest checked
  releases. There is no PS5 15.xx firmware yet.

New in v1.15 (released 2026-12-28 as a Windows .exe):

- **App update check at start and Dashboard banner**: when the app starts, it asks GitHub
  for app updates and shows a banner at the top of the Dashboard ("v1.15 is out - Download
  and restart") with a **Download and restart** button. With no update the banner stays
  hidden. The start check shows no pop-up message. Source runs show the release link only.
- **Auto-install app updates at start switch**: new Settings switch **Install PS5-AIO-Studio
  updates automatically when the app starts (Windows .exe)** (`auto_update_app`, off by
  default). When the switch is on and a newer version is out, the app downloads it, stops
  and starts the new app at start without a confirm. Progress and errors show in the banner.
  Tests: `tests/selfupdate_ui_test.mjs`, `tests/test_selfupdate.py`.
- **Windows `.exe` release v1.15**: `dist/PS5-AIO-Studio-v1.15.exe` (15,270,974 bytes, SHA-256
  `2a5562aba5bea2bcc2dce07a93b54a2891c08258d3606df4715f7dccb1c2857d`) is attached to the GitHub release `v1.15` (`PS5-AIO-Studio v1.15 - Windows
  app`). An app on v1.14 or older finds the v1.15 release in Settings > App updates.
- **Not viewed in a browser** - the Dashboard banner and the Settings switch were not seen
  in a browser yet.

New in v1.14 (released 2026-12-27 as a Windows .exe):

- **App update check notices a rebuilt `.exe`**: when the latest release tag matches the
  running version, `ps5link/appupdate.py` compares the SHA-256 of the running `.exe` with the
  release asset digest from GitHub. A different digest means a newer build of the same
  version, so Settings shows "A newer build of v1.14 is out." Source runs and releases
  without a digest are unchanged.
- **Self-update from GitHub (Windows .exe)**: new `ps5link/selfupdate.py`, routes
  `GET /api/app/self-update` and `POST /api/app/self-update`, and a **Download and restart**
  button in Settings > App updates. The app downloads the release `.exe` next to the running
  exe, checks its size and SHA-256 against the GitHub release digest, then starts the new
  `.exe` with the same port and data folder, stops its server and exits. Running jobs stop.
  For a same-version rebuild the file is saved as `PS5-AIO-Studio-v<version>-new.exe`. When
  the new server answers, the page reloads. It works only in the Windows `.exe`, never by
  itself. 8 tests in `tests/test_selfupdate.py`, `tests/selfupdate_ui_test.mjs`.
- **Windows `.exe` release v1.14**: `dist/PS5-AIO-Studio-v1.14.exe` (15,266,694 bytes, SHA-256
  `91f25dcc62ba16299af4bc44f9311a5d15120252ceae17583b432473265b55b5`) is attached to the GitHub release `v1.14` (`PS5-AIO-Studio v1.14 - Windows
  app`). An app on v1.13 or older sees the new version in Settings > App updates and can
  press **Download and restart**. Real check on 2026-12-27: the v1.13 exe downloaded the
  v1.14 exe from the release next to itself, restarted on the same port and answered as
  version 1.14. The browser view of the button and the page reload were not checked.

New in v1.13 (released 2026-12-27 as a Windows .exe):

- **Jailbreak map updated for all firmwares up to 14.42**: `ps5link/firmware.py` now maps
  1.00-5.50 to UMTX + the WebKit Autoloader pinky fork, 6.00-6.50 to Y2JB (YouTube app),
  7.00-13.60 to Relapse + WebKit Autoloader, and 14.00-14.42 to ElNino (14.40 and 14.42
  added on 24 December 2026) + ElKerninoStuff 0.1.5 + nexHEN v1.50+. On 14.00 and 14.10
  the Kraken (Inkjet) + AniketosHEN chain is shown as a second way. The firmware card on
  the Jailbreak page shows the chain, kstuff build, HEN and links to each tool.
- **etaHEN and OnionHEN settings on the HEN page**: new `ps5link/henconfig.py` reads and
  saves `/data/etaHEN/config.ini` and `/data/OnionHEN/config.ini` over FTP (changed lines
  only, old file kept in `data/backups/henconfig`, read-back check with rollback) and lists
  their plugin folders. Pick the etaHEN or OnionHEN tab on the HEN page. Local tests only:
  22 tests in `tests/test_henconfig.py`.
- **DLC from folder dumps (dlc_emu)**: new `ps5link/dlcemu.py` and a card on the Game Dump
  page. It reads the DLC dump folders of a PC dump, downloads drakmor/dlc_emu 0.3 (SHA-256
  checked) to `data/tools`, stages `dlc_emu.ini`, `addcontN` files and `fakelib` modules,
  then sends them to the game folder on the PS5 over FTP with size and SHA-256 checks and
  rollback. 26 tests in `tests/test_dlcemu.py`; not run on a real dump or console yet.
- **New Store and Guide entries**: Store has 103 built-in items (AniketosHEN, ElKerninoStuff,
  CALLiONE, OnionHEN FTP plugin, PS5 Playtime Tracker, PSBox Cloud Gaming); the online
  Guides catalog has 20 entries (Kraken, Y2JB, UMTX, ElNino page, ElKerninoStuff, PS5 Dump
  Forge, PS5 PKG Tool, dlc_emu, PS5 DLC Tool, exFAT Image Builder, MaxPack, BrowserPS5 and
  more) and the 18 scene guides are also in `resources.json` for offline use.
- **Find the FTP port, HEN snapshots and Back up all saves**: `ps5link/ports.py` checks the
  saved FTP port, 2121 and 1337 from Settings (**Find FTP port**); `ps5link/snapshots.py`
  now saves, restores and deletes snapshots for etaHEN and OnionHEN (`data/backups/etahen`,
  `data/backups/onionhen`); `ps5link/savebulk.py` backs up every save on the PS5 in one run
  from the Saves & Media card (skips saves that already have a backup, or copies all again).
- **ps5debug-NG client and live cheats**: `ps5link/debugger.py` talks to ps5debug-NG on port
  744 (info, processes, maps, memory read/write). `ps5link/livecheats.py` and the new Live
  cheats card on the Cheats page load a JSON or SHN cheat file of the selected game, turn
  one cheat on or off in the running game with read-back check and rollback, and turn all
  live cheats off. ps5debug-NG is in the Store. Local tests only; not run on a real PS5.
- **Trophy read and backup**: new `ps5link/trophies.py` and a Trophies card on Saves & Media.
  Reads `/user/home/<user>/trophy2` (PS5) and `trophy` (PS4) over FTP, copies them to
  `data/backups/trophies` with size checks, lists and deletes PC copies. Read-only on the
  PS5. 14 tests in `tests/test_trophies.py`.
- **Telemetry history and Prometheus text**: new `ps5link/telemetry.py` and a Telemetry
  history card on Monitor. Stores samples from ps5-exporter in `data/telemetry.json` (up to
  1,440 samples, 24 hours) and serves the latest values as Prometheus text at `/metrics`.
  22 tests in `tests/test_telemetry.py`.
- **Playtime tracker**: new `ps5link/playtime.py` and a Playtime tracker card on Monitor.
  Checks the running game every 15 to 60 s (ps5-exporter, then the shsrv process list) and
  keeps totals per game in `data/playtime.json`. 16 tests in `tests/test_playtime.py`.
- **More Store and Guide entries**: Store has 112 built-in items (RetroArch, PSSwanStation,
  Crux2, PSFlyCast, OGBox, Porpoise, VLC, Emby5, WebKit Remote Loader v0.3.2 ELF); Guides
  catalog has 26 entries (Linux on PS5, PS5Upload, WebKit Remote Loader, PSBox setup,
  Itemzflow, Emulators) and `resources.json` has 103 built-in guides. Itemzflow has a guide
  only (no release files on GitHub). Release assets were checked live on 2026-12-27.
- **Upload folder on the Files page**: new **Upload folder** button beside **Upload file**
  opens the browser folder picker and sends a whole folder with its subfolders to the current
  PS5 folder. Each file keeps its relative path (`MyHomebrew/sce_sys/param.sfo`), goes through
  the same 4 MB chunked queue, and the server makes missing folders for every file.
- **Windows `.exe` release v1.13**: `dist/PS5-AIO-Studio-v1.13.exe` (15,259,400 bytes,
  SHA-256 `7f00b312854fd4e17e10a153cf90162ddb3176bcc7eb9f4d61e9484549f7bbd4`) is attached to
  the GitHub release `v1.13` (`PS5-AIO-Studio v1.13 - Windows app`); the GitHub asset digest
  and a fresh download match the local file. Run with a temp data folder (`--run-app
  --no-browser --port 8797`): `/api/config` returned version 1.13, `/metrics` returned 200,
  the page HTML had the new cards, and `/api/telemetry?hours=6` returned an empty history.
  The new cards were not viewed in a browser and the new features were not run on a real PS5.
  Rebuilt on 2026-12-27 twice, same version 1.13: with the folder upload (15,260,540 bytes,
  SHA-256 `619f6756becd843766e9c83a6a1d49851267537f5ae886b95fc6def2ded14c25`) and with the
  app update features that are now v1.14 (15,270,657 bytes, SHA-256
  `c35df62cf66c6d7664d5dfdd251e9f3849d443a7646e67464c6efef530d6a46e`); both replaced the
  asset on the `v1.13` release.

New in v1.12:

- **Cheats page: cheat library, cheat details and send to the PS5** (2026-12-25, v1.12 source):
  the new **Cheats** page (`ps5link/cheats.py`, `/api/cheats/*`) joins the public file
  lists of three GitHub repositories (etaHEN/PS5_Cheats, GoldHEN/GoldHEN_Cheat_Repository and
  TeeKay87/HEN-Cheats-Collection, the OnionHEN source) into one local list with a 6-hour cache
  in `data/cheats/index.json`: 13,070 files (etaHEN 2,951, GoldHEN 3,591, OnionHEN 6,528; 813
  for PS5 titles). The page reads the HEN that runs now and the installed games with their
  versions over FTP, shows the files for the installed version first, shows what is inside
  JSON and SHN files (cheat names, descriptions, credits) and sends the picked files to the
  cheat folder of the running HEN (`/data/nexHEN/cheats/<Source>/`; etaHEN
  `cheats/<json|shn|mc4>/`; OnionHEN flat). It shows the steps to turn the cheats on in the
  HEN menu on the PS5. Files for another version or another title are refused unless **Show
  and allow other versions** is ticked. The old PS5 file is copied to `data/backups/cheats`
  first; the file is downloaded from GitHub, uploaded over FTP, and checked on the PS5 by size
  and SHA-256; on failure the old file is put back. The PS5 card lists the cheat folder with
  a filter and **Remove** (saves a PC copy first). No cheat data is bundled with the app.
  Local checks: 37 tests in `tests/test_cheats.py`, `tests/cheats_ui_test.mjs` and the full
  unit test suite pass. Real PS5 check (nexHEN, 2026-12-25, temp data folder): index 13,070
  files; 21 installed titles with versions; **What's inside** showed 28 cheats of the OnionHEN
  file for Call of Duty (PPSA01649 01.113.000); the send put the file in
  `/data/nexHEN/cheats/OnionHEN/` with the same SHA-256 on the PS5; a second send replaced it
  and saved the old copy on the PC; a wrong version and a wrong title were refused (HTTP
  400); **Remove** deleted it and kept a backup on the PC. The console was put back as before
  (the empty test folder was removed; the 10,881 cheat files already in
  `/data/nexHEN/cheats` were not touched). Not run: turning a cheat on in the nexHEN Cheats
  menu on the TV, and real sends to etaHEN or OnionHEN (their paths are unit tested only).
  GoldHEN is a cheat source only (PS4). The 706 `.mc4.xml` names in the GoldHEN mc4 list are
  skipped. More cheat repositories were checked on 2026-12-25 (mirrors, forks, emulator
  cheat sets and XML patch sets); none adds a new independent list (see CHECKLIST.md).
  ps5debug-NG 1.3.3 was downloaded to the PC payload library on 2026-12-25
  (`ps5debug-NG_v1.3.3.elf`, SHA-256 checked) for the later live toggle; it was not sent to
  the PS5. The live toggle from the PC is not built yet.
- **Setup checklist hello payload and live nexHEN page checks** (2026-12-25, v1.12 source):
  the Dashboard setup checklist has a **Send hello payload** test button (`POST /api/selftest/hello`,
  `ps5link/hello.py`). It sends the small `hello_world.elf` sample from the PS5 Payload SDK
  release v0.9 to the ELF loader (port 9021); the archive is downloaded once to `data/tools` and
  both the archive and the ELF are checked by SHA-256. The app keeps no payload in the repo.
  Local checks: `node tests/setup_hello_ui_test.mjs` and 7 tests in `tests/test_hello_payload.py`.
  Live checks on the real PS5 (temp data folder, port 8799, no HEN switch or reboot; see
  CHECKLIST.md): the hello button ran the sample and it exited by itself; **Start at boot** for
  `ps5-exporter.elf` started it on a nexHEN restart (PID 1627, port 9100 open) and it was
  stopped and unticked again; the options save changed one line of `config.ini` and a restart
  applied it; the nexHEN plugins card saved and removed a rule; a snapshot restore put
  `config.ini`, `payloads.ini` and `plugins.ini` back byte for byte. Saving `payloads.ini` or
  `plugins.ini` with no entries drops the trailing blank line of the original files; a snapshot
  restore puts the original bytes back.
- **Safer Stop path and HEN restart from the PC** (2026-12-24, v1.12 source):
  `POST /api/processes/stop` now refuses a nexHEN service PID unless the body carries an
  explicit `"confirm": true` (boolean); the Processes page sends it only after the warning
  dialog. `ps5link/shell.py` `kill_process` accepts only the KILL signal (9, a real integer)
  and sends it by name; no other signal or value is sent. The HEN page has a new **Restart
  the running HEN** card and `POST /api/hen/restart` (`ps5link/hens.py restart()`): when
  nexHEN runs alone and the PC payload library has `nexHEN-PS5.elf`, it sends it to the ELF
  loader (port 9021), nexHEN's own reload path; another HEN, no HEN, shell off and a missing
  file are refused with a message. Local checks: `python -m py_compile`,
  `node --check web/app.js`, `node tests/process_guard_ui_test.mjs`,
  `node tests/hen_restart_ui_test.mjs`, 11 tests in `tests/test_process_guard.py` and 7 HEN
  tests in `tests/test_features_v15.py`. Live guard check on the real PS5 (temp data
  folder, port 8799): stop `shsrv.elf` (PID 189) without `confirm` and with `confirm: "true"`
  returned HTTP 400 `... is a nexHEN service. Send confirm: true to stop it.` and shsrv stayed
  running; `nanodns.elf` with `confirm: true` returned HTTP 400 protected; `/api/hen/detect`
  returned `running_ids: ["nexhen"]`; `/api/hen/restart` with no `nexHEN-PS5.elf` in the temp
  library returned HTTP 400 with the missing file message. Live restart check on the real PS5
  (2026-12-25, temp data folder with `nexHEN-PS5.elf` in its payloads folder, port 8799):
  **Restart nexHEN** on the HEN page showed the confirm dialog, `POST /api/hen/restart`
  returned HTTP 200 with the toast `Restart sent to nexHEN (nexHEN-PS5.elf, 2108872 bytes)...`
  and the button label came back. After 35 seconds `nexHEN Daemon` PID was 1466 (was 1347;
  bootstrapper log: `A daemon is running (pid 1347); this load replaces it`, `nexHEN is ready,
  it took 0.9 seconds`). `SceShellUI` stayed at PID 756 (no reload) and the services kept their
  PIDs (shsrv 189, websrv 98, klogsrv 97, ftpsrv 96, elfldr 94, kstuff 95, nanodns 87, pldmgr
  85); ports 2323, 2121, 9021, 3232 and 8080 stayed open. After Refresh the HEN page showed
  nexHEN: running now, 5 of 7 services on, 5 startup payloads with none autoload, and the
  restart card Ready.
- **Windows `.exe` release v1.12**: `dist/PS5-AIO-Studio-v1.12.exe` (15,054,244 bytes,
  SHA-256 `6592ecb59cda8fd3be77bb5901f0a6bb11e019484cd9740b4e8a3055e9144b59`) is attached to
  the GitHub release `v1.12` (`PS5-AIO-Studio v1.12 - Windows app`) and the GitHub asset
  digest matches. The `.exe` was started on 2026-12-25 with a temp data folder (`--run-app
  --no-browser --port 8797`): `/api/config` returned version 1.12; in the browser the
  Dashboard **Send hello payload** button downloaded and sent `hello_world.elf` (toast, note
  and button label back, no hello process left, 89 processes) and the **Cheats** page loaded
  the 13,070-file list, the nexHEN chip, the 10,881-file PS5 list (200 rows), the 1
  matching file for Call of Duty (PPSA01649 01.113.000) and the 28-cheat **What's inside**
  view; the exe API refused a wrong version, sent the 20,218-byte file to
  `/data/nexHEN/cheats/OnionHEN/` with the same SHA-256 on the PS5, listed it and removed
  it with a PC backup, and the console was back to 10,881 files with no subfolders; browser
  console had no messages.

New in v1.11 (released as an .exe):

- **Leftover temp files and `.part` files are removed on start**: when the app closes,
  crashes or the PC loses power during a copy, upload or download, temp files and `.part`
  files can stay on the PC. Before the server takes requests on the next start it removes
  everything in `data/tmp` (work folders and resumable upload files), `*.part` files in
  `data/payloads`, `data/dumps` and `data/cache`, and hidden `.ps5aio-*.part` files in
  `data/usb` (`ps5link/cleanup.py`). The cleanup runs only after the port is bound, so a
  second app that cannot start never deletes files of a running one. Files outside the
  app data folder are not touched, a link is removed and not followed, and a missing or
  locked file never stops the start. The server prints one line with the number of files
  removed when it removed any.
- **Copy from USB and Copy to USB leave no old `.part` files**: **Copy from USB** now
  downloads each file to a hidden `.ps5aio-<id>.part` name in the target folder, so a real
  file named `*.part` copied from the USB drive is never removed by the start cleanup.
  **Copy to USB** removes old `*.part` files under `<usb>/ps5-aio-studio` on the USB drive
  when a copy job starts (the game dump **Copy to PS5** already did this); a real file that
  ends in `.part` is copied again if it is still in the source folder. Local checks for
  these changes: Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs`,
  `node tests/process_guard_ui_test.mjs` and 135 unit tests pass (`tests/test_cleanup.py`
  has 4 tests; `tests/test_features_v17.py` has 23 tests). Real PS5 run on 2026-12-24
  with a temp data folder: start removed 9 leftover temp and `.part` files and printed
  the count, kept normal files and a real `.part` file in `data/usb`; a **Copy to USB**
  job removed 2 stale `.part` files under `/mnt/usb0/ps5-aio-studio` and kept a
  non-`.part` file; **Copy from USB** copied the test file back with matching bytes and
  left no `.part` file. All test files were removed from the USB drive and the temp
  data folder was removed.
- **Copy to PS5 makes the game files FSELF files**: after **Copy to PS5** copies a game
  folder and checks the file sizes, the app asks the App Dumper on the PS5 to turn the game
  folder's plain ELF files into FSELF files (`POST /api/dumps/fself`, the same as the
  **FSELF** button on the App Dumper's Dumps page). ShadowMountPlus starts a game from its
  folder only with FSELF files. The plain copies stay in `<folder>/decrypted/` on the PS5
  and the dump info gets `"fself": 1`; DLC folders are not changed. When the App Dumper is
  off or busy, the copy still finishes, and the message says that the FSELF step did not
  run and how to run it again. Real PS5 check 2026-12-24: the PS5 dump
  `PPSA19644-app0_Farming_Simulator_25` (made with FSELF off) failed to start from
  `/data/homebrew/...` with `lnc 0x80020008` (SELF auth); after FSELF (4 files) it launched
  and the App Dumper showed it running from that folder. A new PS4 dump of `CUSA03817`
  (`fself: 0`) was saved to this PC, copied to
  `/data/homebrew/CUSA03817-app0_Tales_from_the_Borderlands` (100 files, 7.4 GB, 285 s),
  and the new step made 4 files FSELF, but the launch still failed with the trophy error
  (`0x80551618`), so PS4 folder dumps do not start on this console (firmware 13.40,
  kstuff-ng; the upstream fixes in kstuff-lite PR #107 and #108 are not in a release and
  cover 13.60 only). All test dumps, info files and the new dump log were removed;
  `/data/homebrew`, `/data/homebrew/ps5-app-dumper/dumps`, `/mnt/usb0`,
  `/user/app/CUSA03817` and `/system_data/priv/appmeta/CUSA03817` match their state before
  the test. Local checks: Python compile, `node --check web/app.js`, the two Node UI tests
  and 143 unit tests pass (`tests/test_dumper_fself.py` has 8 tests).
- **Copy to PS5 over FTP with the App Dumper off**: with the App Dumper off, the Copy to PS5
  panel lists the drives it can open over FTP (`/data` and the mounted USB or extended
  drives; empty `/mnt/usbN` and `/mnt/extN` mount folders are no longer shown, like the
  Files page drive list), with no free-space value, and the copy does not check free space.
  The Copy to PS5 panel and the copy messages no longer say that a game starts from its
  folder: after FSELF a **PS5** game folder starts from its folder, and a **PS4** game
  folder still stops with the trophy error (`0x80551618`) on the tested console. Real PS5
  run 2026-12-24 with the App Dumper stopped (port 8081 closed) through the app server with
  a temp data folder: `GET /api/games/restore/targets` returned `source: "ftp"` and only
  `/data` and `/mnt/usb0` in 1.4 s (`freeBytes` 0), where it first also listed empty
  `/mnt/usb1` to `/mnt/usb7` and `/mnt/ext0` (ShadowMountPlus storage showed only `/mnt/usb0`
  mounted; `restore_targets_ftp` was fixed and has a test). A 64 B test dump
  `PPSA99999-app0_Test` went to `/mnt/usb0/homebrew/PPSA99999-app0_Test`: copy `done`,
  `verified: true`, message `Copied 1 files (64 B) from 1 folder to the PS5. The sizes match
  the files on this PC. The App Dumper is off, so the game files were left as plain ELF
  files. Start App Dumper, then press Copy to PS5 again to turn them into FSELF files.`,
  history entry `To PS5` ok. The test folder on the USB drive and the temp data folder were
  removed; App Dumper was started again (port 8081) and the `PPSA19644` dump info is
  unchanged. Local checks: Python compile, `node --check web/app.js`, the two Node UI tests
  and 144 unit tests pass (`tests/test_dumper_fself.py` has 9 tests).
- **Stop dump, Cancel copy, Copy again, Open folder and Remove**: real PS5 check 2026-12-24 with
  a temp data folder and the app server (API, not the page buttons). Minecraft (`PPSA17221`)
  was refused by the console (`0x80a40044`), so Tales from the Borderlands (`CUSA03817`,
  7.4 GB) was used. **Stop dump** during a running dump (315,882,327 bytes copied of
  7,943,239,834) answered `Stopping the dump. What was copied so far stays on the PS5 as an
  unfinished dump.`; the dump job went to `aborted` (`Dump stopped,
  /data/homebrew/ps5-app-dumper/dumps is incomplete`), the game stayed running, and the
  unfinished folder and info file stayed on the PS5. A full dump of the running game took
  84 s (100 files, 7,953,267,845 bytes). **Save to PC** was cancelled after 5 files
  (4,806 bytes): state `cancelled`, the 5 files stayed on the PC and no `.part` file stayed.
  **Copy again** skipped the 5 files, copied the other 95 and finished `done`, `verified: true`,
  `Copied 100 files (7.4 GB) from 1 folder to this PC. The sizes match the files on the PS5.`;
  the dump info file was copied next to the folder (same JSON, CRLF line endings on Windows).
  **Open folder** opened Windows Explorer at the temp `data/dumps` folder (seen on screen, then
  closed). **Remove** answered `Removed CUSA03817-app0_Tales_from_the_Borderlands from this
  PC.` and the folder and info file were gone from `data/dumps`. Cleanup: the game was closed
  (no title running), the test dump folder, its info file and the 2 new dump logs were removed,
  `log.txt` and `dumper.log` were restored to their bytes before the test, and App Dumper was
  started again (port 8081): the console matched the state before the test (`dumper.log` has
  only the 2 start lines added), the `PPSA19644` dump info is unchanged, and the temp data
  folder was removed.

- **Local checks for v1.11**: Python compile (`app.py`, `ps5link/*.py`, `tests/*.py`),
  `node --check web/app.js`, `node tests/store_ui_test.mjs`,
  `node tests/process_guard_ui_test.mjs` and 144 unit tests pass (`tests/test_cleanup.py`
  has 4 tests, `tests/test_dumper_fself.py` has 9 tests, `tests/test_features_v17.py` has
  23 tests). The v1.11 `.exe` was started with temp data and the server mode
  (`--run-app --no-browser`): `/api/config` returned version 1.11, the page showed the new
  Copy to PS5 and FSELF text, and a start with a leftover file in `data/tmp` removed it and
  printed `Removed 2 temp or .part files left by an earlier run.` v1.11 is published:
  `dist/PS5-AIO-Studio-v1.11.exe` (15,014,225 bytes, SHA-256
  `3502cf733c0ab811bcfaf6df09ac02e186788d88765c44d7b7cb2e89436596b6`) is attached to the
  GitHub release `v1.11` and the GitHub asset digest matches. Latest published release:
  v1.11. The Game Dump and Processes page buttons were pressed in a browser on 2026-12-24 (next
  two bullets).
- **Browser check 2026-12-24 on the Game Dump page** (real PS5, temp data folder, source after
  v1.11): with BrowserPS5 RN running, pressing **Dump** on Tales from the Borderlands showed
  `Starting Tales from the Borderlands closes the game that is running now (BrowserPS5 RN). The
  App Dumper starts each game to dump it. Continue?`; Cancel started nothing, and OK closed
  BrowserPS5 RN, started Tales from the Borderlands and showed the queue card with **Stop dump**.
  Ticking 2 titles and pressing **Dump 2 selected** showed `Starting the queue closes the game
  that is running now (BrowserPS5 RN)...`; Cancel started nothing. **Stop dump** showed the toast
  `Stopping the dump. What was copied so far stays on the PS5 as an unfinished dump.`, job
  `aborted` and the queue item `failed` (`Dump stopped, ... is incomplete`); **Clear queue**
  emptied the queue and Refresh showed the unfinished dump with Save to PC off. With the App
  Dumper stopped the page showed Offline, the FTP note and **Start App Dumper**, and pressing it
  started App Dumper again (Online, port 8081, 19 titles). The JS `confirm` dialog was answered
  by a page-level override (the browser tool cannot press OK or Cancel in a JS dialog). The test
  dump, info file and new dump log were removed, `log.txt` and `dumper.log` were restored to
  their earlier bytes, then App Dumper was started again (only its 2 start lines are new in
  `dumper.log`); no title runs and the console matched its state before the test. **Processes
  page buttons not run**: shsrv accepted connections on 2323 but did not answer; the kernel log
  said `kern.ipc.maxpipekva exceeded; see tuning(7)` and `[sh] TELNET_EV_DATA: Cannot allocate
  memory`, so the shell cannot create its pipes. A fresh standalone `shsrv-ps5.elf` v0.20 gave
  the same result. A console reboot is needed. This is not from the **Stop all my payloads**
  fix: the button was never pressed and the v1.9 change is PC code only (the same hang happened
  on 2026-12-21 after a PS4 launch through shsrv and went away after a reboot).
- **Browser check 2026-12-24 on the Processes page** (real PS5, temp data folder, source after
  v1.11, after the console reboot): shsrv answered on 2323 and the page listed 8 of 91 processes
  with **Hide system processes** on: 5 nexHEN services (shsrv, websrv, klogsrv, ftpsrv, elfldr)
  with a Stop button, the core payloads kstuff, nanodns and pldmgr with **Protected** and no Stop
  button, and **Stop all my payloads** off with no user payload. Starting `ps5-exporter.elf` from
  Saved payloads made it PID 212 and **Stop all my payloads (1)**. The row Stop confirm read
  `Stop ps5-exporter.elf (PID 212)? ...` and the Stop all confirm `Stop 1 payload(s)? ...`;
  Cancel on both sent nothing, and the websrv Stop confirm showed the nexHEN service warning and
  sent nothing. The first Stop with OK failed: `kill -s 9 <pid>` made shsrv time out (`The shell
  server at ... did not answer in time.`), the payload stayed running and a stopped `sh` stayed
  in the list; `kill -s KILL <pid>` stopped it at once (port 9100 closed). `ps5link/shell.py` now
  sends the signal name (`kill -s KILL <pid>`), with a test in `tests/test_process_guard.py`.
  After that row Stop (PID 498) and Stop all (PID 535) both worked: toast `Stop signal sent ...`,
  port 9100 closed, count back to 91, all nexHEN payloads and services still running. A direct
  `POST /api/processes/stop` for `nanodns.elf` (PID 87) and `AgcCompositor.elf` (PID 57) returned
  HTTP 400 `... is protected and was not stopped.` and sent no kill. A direct POST for the service
  `shsrv.elf` (PID 99) was allowed (services are stoppable by design); shsrv was restarted by
  sending standalone `shsrv-ps5.elf` v0.20 to the ELF loader (SHA-256
  `fa4ccb2587bb61be317df0d001f668b17ebf9b4aafad87acf691b1fb8da0bd2d`), and nexHEN's own shsrv
  returns at the next reboot. No title runs; the temp data folder and test scripts were removed.

New in v1.10:

- **USB copy runs as a background job with progress and Stop**: the Files page **Copy to or
  from a USB drive** card starts a background job (`POST /api/usb/copy`) and reads its
  status from `GET /api/usb/copy/job`, so a large copy keeps going when you change pages.
  The status line shows the current file, file count and bytes copied, and a **Stop** button
  (`POST /api/usb/copy/cancel`) stops the copy inside a large file. Files upload to the USB
  drive or the PS5 under a `.part` name and are renamed after the size check, so a stop
  leaves no partial copy; files already copied stay. `usbcopy.copy()` still runs the same
  copy now and returns the result.
- **USB drive list fix and clear free-space message**: `GET /api/usb/drives` hides empty
  `/mnt/usb0` to `/mnt/usb7` folders when shsrv `df` does not answer, so only drives with
  files are listed. The response has a `space_error` text, and the Files page shows
  "Free space is not known: the shell server (shsrv) on the PS5 did not answer. Turn on
  shsrv or check the shell port, then press Refresh drives." with the chip
  "usb0: mounted, free space not known".
- **USB copy resume and free-space check**: a file that is already on the target with the
  same size is skipped, so pressing **Copy** again continues a stopped copy; a file with a
  different size is copied again. Before the copy starts, the USB drive free space is checked
  when shsrv answers and the PC free space is always checked. Not enough space stops the job
  with a clear message and nothing is changed. Real PS5 2026-12-24 on the Files page: a
  second copy of 6 files copied 0 files and said all 6 were already on the USB drive;
  **Stop** during the upload of a 500 MB test file removed the `.part` file and kept the 5
  files already there, and **Copy** again copied only that test file ("Skipped 5 files that
  were already there"); its SHA-256 matched the console. USB free space showed "not known"
  because shsrv did not answer in this pass, so only the PC space was checked.
- **Real PS5 checks 2026-12-24 on the Files page** (nexHEN, no reboot or HEN switch): the USB
  copy job showed progress, kept running when I changed pages, and **Stop** during the upload
  of a 1 GB test file removed the `.part` file from the USB drive and kept the earlier files;
  the app backup and restore job of `FAKE00666` (109 files, 66.0 MB) matched the console by
  count, size and the SHA-256 of the 14 large files on the USB copy and after the restore,
  the old folder was kept at `/data/ps5-aio-studio-backup/FAKE00666` (11 metadata files
  refreshed with the same hashes), and all test files and folders were removed after the
  test. Local checks for v1.10: Python compile, `node --check web/app.js`,
  `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs` and 130 unit tests
  pass (`tests/test_features_v17.py` has 22 tests: job progress, copy from USB, Stop in the
  middle of a file, unmounted drive error, job lock, drive list, resume and free space).
  The v1.10 `.exe` was started with temp data and the server mode (`--run-app --no-browser`):
  `/api/config` returned version 1.10 and the page showed the new USB copy card text. v1.10
  is published: `dist/PS5-AIO-Studio-v1.10.exe` (15,006,988 bytes, SHA-256
  `7e6a4f3c76f50668ec24aac9288ecc3e9ac1646ce7b77948978512aff2302290`) is attached to the
  GitHub release `v1.10` and the GitHub asset digest matches. The Processes page buttons still need a real run: shsrv did not answer in this pass.

New in v1.9:

- **Stop-all safety fix on the Processes page**: system processes and the core nexHEN payloads
  never get a Stop button, and they are refused by the server as well. The core payloads are
  nexHEN, etaHEN, OnionHEN, kstuff (and its lite/ng builds), ShadowMountPlus, nanoDNS, Payload
  Manager (`pldmgr` / `pldmgrx`) and Elf Arsenal. System processes include the console's own
  `.elf`/`.self` programs (for example `AgcCompositor.elf`, `orbis_audiod.elf`,
  `mini-syscore.elf`, `webrtc_daemon.self`, `fs_cleaner.elf`), `eboot.bin` and any file
  outside `/data/` and the USB/extended-storage folders. Only user payloads count and run in
  **Stop all my payloads** (one press). nexHEN services (`ftpsrv`, `elfldr`, `shsrv`,
  `klogsrv`, `websrv`, ...) keep their Stop button with a warning. The server (`shell.py`)
  labels every process row (`system`, `core`, `service`, `payload`) and `POST
  /api/processes/stop` re-reads the live process list first and refuses protected PIDs with
  no `kill` sent. The page applies the same rules when the server labels are missing, and it
  ignores a forged button on a protected row.
- **App backup and restore to USB** on the Files page: pick an installed folder app from
  `/data/homebrew/<title ID>` and a USB drive, then **Back up to USB** copies the whole app
  folder to `<usb>/ps5-aio-studio/apps/<title ID>` with a small `*.ps5-aio-studio-app.json`
  info file (title, version, file count, bytes, time). **Restore to PS5** copies a backup from
  the USB drive into `/data/ps5-aio-studio-staging`, checks the file count and bytes, moves
  the old app folder to `/data/ps5-aio-studio-backup/<title ID>`, and then puts the restored
  folder in place; if anything fails the old folder is put back. It asks before replacing a
  backup or an app, refuses a restore while the app runs (checked with shsrv when it answers),
  refuses a folder without `eboot.bin` and `sce_sys/param.json`, checks free space when shsrv
  `df` answers, and refreshes the existing registered metadata copies (`/user/appmeta`,
  `/user/app`) after a restore. Big apps are supported too. The job shows
  progress and has a **Stop** button (after cancel the staging folder is removed; nothing
  else changes). The only files it deletes are its own staging folders, the older USB backup
  replaced after a confirmed Replace, and the previous backup copy in
  `/data/ps5-aio-studio-backup/<title ID>` replaced by the restore swap.
- **No file-count or size limits for big games (GTA-sized dumps and uploads)**: dump compare
  hashes every file (the 500,000-file and 64 GB run limits are gone); Save to PC and Copy to
  PS5 dump plans and uploads have no file-count cap (the 2,000,000-file cap is gone); the app
  backup and restore job has no file-count cap (the 200,000-file cap is gone); the Files page
  USB copy helper copies files of any size (the 64 MB per file, 256 MB per job and 400-file
  limits are gone); a Store app ZIP at a link has no 1 GB cap, and a PKG at a link without a
  Content-Length has no 64 GB cap. The only limits left are free space on the PC/PS5/USB drive
  and the 1 TB unpacked archive guard.
- Local checks for v1.9: Python compile, `node --check web/app.js`,
  `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs` and 117 unit tests
  (8 in `tests/test_process_guard.py`, 18 in `tests/test_features_v19.py` with a fake FTP
  client). Read-only check on the real PS5 (2026-12-24): the new Files card listed 8 apps from
  `/data/homebrew` with titles and versions; `/api/apps/usb/job` returned idle; the browser
  console had no errors. Not run on a real PS5 yet: pressing **Stop all my payloads** again
  (the shell server did not answer in this pass), and a real backup/restore job to USB.
  Local checks after the big-game changes: Python compile, `node --check web/app.js`,
  `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs` and 117 unit tests
  pass; `tests/test_features_v17.py` checks that big files are copied and
  `tests/test_features_v18.py` checks that every compare file is hashed with no size or count
  limit. The v1.9 `.exe` was started with temp data and the server mode (`--run-app
  --no-browser`): `/api/config` returned version 1.9 and the page showed the new no-limit
  compare text. v1.9 is published: `dist/PS5-AIO-Studio-v1.9.exe` (14,999,702 bytes, SHA-256
  `c27413634a1ec55ee4a33310099d025240a4c35e40f22fe46944d87d1689d875`) is attached to the
  GitHub release `v1.9` and the GitHub asset digest matches. Latest published release at the
  v1.9 time: v1.9.

New in v1.8:

- **Online Store and Guides catalog on GitHub**: new files `catalogs/store.json` and
  `catalogs/guides.json` in the repository can add Store items and Guides entries without an
  app update. The app keeps a copy in `data/cache` for six hours, skips ids, apps, links and
  repositories that are already in the app, and checks every online item before it is used.
  An **Online catalog** button on the Store and the Guides page asks GitHub for the newest
  file now. A missing or broken online file never blocks those pages.
- **More Store items**: 5 new built-in items (97 total): PS5 Unified Autoloader, Wamphyre
  Autoloader, WebKit Autoloader X, ftpsrv NG build and PS5-Tools. The online Store catalog
  file also carries 2 items (PS5-Suite and PlayBridge), and the online Guides file carries
  a releases entry and an issues entry for suggesting new items. Release asset names were
  checked on the GitHub API; the new items were not installed on a console in this pass.
- **Compare a PC dump with the PS5 copy**: a **Compare** button on each dump under
  **Dumps on the PC** on the Game Dump page, plus a compare card with progress and **Stop**.
  It checks relative path, size and SHA-256 for every file, searches the usual dump folders
  on `/data`, USB and extended storage over FTP, and reports missing, extra, size and hash
  differences file by file. The PS5 file hash is read over FTP into SHA-256 on this PC
  (the PS5 shell has no `sha256sum`); nothing is written to disk or changed. It reads with up
  to 8 FTP connections at once and hashes every file (no file-count or size limit; the old
  500,000-file and 64 GB limits were removed in v1.9). It needs FTP on the PS5.
- **USB autoload helper**: on the Jailbreak page, **Save to** now offers the PS5 internal
  folder (`/data/ps5_autoloader`) or a USB drive (`/mnt/usbN/ps5_autoloader`). Saving to USB
  shows the mounted USB drives with free space, copies the listed payloads from the PC
  library, `/data/nexHEN/payloads` or `/data/ps5_autoloader`, size-checks them against the
  drive, and writes `autoload.txt` in the same folder. Existing same-size files are skipped
  and changed files are refreshed.
- **Live test 2026-12-24 on the real PS5 (nexHEN, no HEN switch or reboot)**:
  - Online catalog: in the first run, with temp data and local HTTP copies of the two files,
    Store showed 99 items (97 built-in + 2 online) and Guides showed 78 (76 + 2 online).
    After the v1.8 push, the real GitHub URLs were checked: `catalogs/store.json` and
    `catalogs/guides.json` returned HTTP 200, the **Online catalog** buttons on the Store and
    the Guides page loaded them in the browser (toast: "GitHub online store catalog checked:
    2 items. 398 item(s) shown in the Store now." and "GitHub online guides catalog checked:
    2 items. 78 item(s) shown in the Guides now."), and no console errors appeared. The
    published `PS5-AIO-Studio-v1.8.exe` was also started with temp data and the server mode
    (`--run-app --no-browser`): the same real GitHub URLs loaded 2 Store items and 2 Guides
    entries, and `/api/store` showed 398 items with PS5-Suite and PlayBridge.
  - Dump compare: a 3-file, 67 B test dump in the dumper dumps folder matched the PC copy
    (3 of 3 SHA-256 hashes). After changing one local file to the same size with different
    bytes, it reported `Hash differs` with both SHA-256 prefixes. The PS5 test folder was
    removed afterwards; no console or PC file was changed by the compare.
  - USB autoload: the Jailbreak page showed `usb0 - 57.3 GB free`, saved `autoload.txt` and
    `ps5-exporter.elf` to `/mnt/usb0/ps5_autoloader`, and the payload SHA-256 matched the
    console copy. `/data/ps5_autoloader` was not created; the USB test folder was removed
    and the drive was back as it was.
  - Browser console showed no errors and all API calls returned 200.
- Local checks for v1.8: Python compile, `node --check web/app.js`,
  `node tests/store_ui_test.mjs` and 91 unit tests (including `tests/test_features_v18.py`:
  online catalog validation/cache/error fallback and duplicate skipping, shipped catalog
  files, dump compare match/difference/missing/extra/DLC/USB-folder/multiple-copy/no-limit
  and cancel cases, and USB autoload save/skip/refresh/validation cases). v1.8 is published:
  `dist/PS5-AIO-Studio-v1.8.exe` (14,975,423 bytes, SHA-256
  `f4a28da5067bdbb525acbc101ab0f2523f7aa32d448ca4e87cea23af1f3c8774`) is attached to the
  GitHub release `v1.8` and the GitHub asset digest matches. Latest published release at the
  v1.8 time: v1.8.

New in v1.7:

- **USB drive copy helper** on the Files page: lists the USB drives mounted on the PS5
  (`/mnt/usb0` to `/mnt/usb7`) with free space, and copies files over FTP between the
  PS5 and the drive. Kinds: saved payloads (`/data/nexHEN/payloads`), the PC payload library,
  screenshots (`/user/av_contents/photo`), video clips (`/user/av_contents/video`), PKG
  packages (`/data/nexHEN/pkgs`) and one save folder (user, platform and title ID). Files go
  to `ps5-aio-studio/<kind>` on the USB drive; **USB to PC** copies them to
  `data/usb/<drive>/<kind>` on this PC. There is no file-count or size limit (the old 64 MB
  per file, 256 MB per job and 400-file limits were removed in v1.9), and the helper never
  deletes files. Each file is downloaded to a temp folder, uploaded, size-checked, and the
  temp copy is removed.
- **Real PS5 run of the v1.6 items** (2026-12-24, PS5 on nexHEN, no HEN switch or reboot):
  - HEN snapshot Save and Restore over FTP: `config.ini` (1919 B), `payloads.ini` (320 B) and
    `plugins.ini` (386 B) stayed byte-for-byte the same after Restore (SHA-256 before and
    after match); Restore made the "before restore" snapshot first; both snapshots on the PC
    match the console hashes; the process list stayed at 92 entries and the nexHEN ports
    stayed open.
  - Send log popup: starting the saved `ps5-exporter.elf` showed the popup with 8 live
    kernel log lines from klogsrv (port 3232); the test process (pid 332) was stopped
    afterwards and port 9100 closed again.
  - USB copy helper: copied the 3 saved payloads (3.3 MB) from the PS5 to
    `/mnt/usb0/ps5-aio-studio/payloads`, copied them back to the PC; SHA-256 matched on the
    console, the USB drive and the PC for all 3 files; the test folder on the USB drive was
    removed afterwards. `/mnt/usb0` free space was 57.3 GB of 57.9 GB.
- Local checks for v1.7: Python compile, `node --check web/app.js`,
  `node tests/store_ui_test.mjs` and 73 unit tests (including `tests/test_features_v17.py`
  with a fake FTP client: drive list and free space, copy to USB and back, PC payload library,
  save folder path checks, large-file skip, bad input and missing USB cases). The v1.7
  changes were not released on their own; the v1.8 release includes them.

New in v1.6:

- **Renamed to PS5-AIO-Studio**: app name, window title, launcher, web page, icon file, exe
  name, data folder, GitHub repository and PS5 backup folder. Old console backup folders still
  show in Settings, old save metadata files still load, and the old `PROSPERO_STUDIO_DATA` and
  `PROSPERO_STUDIO_PORT` variables still work. New console app folders are
  `/data/ps5-aio-studio-staging` and `/data/ps5-aio-studio-backup`.
- **nexHEN config snapshots** on the HEN page: Save snapshot copies `config.ini`,
  `payloads.ini` and `plugins.ini` to `data/backups/nexhen` with SHA-256. Restore writes a
  snapshot back over FTP and saves the current console files first; saves stay blocked while
  etaHEN or OnionHEN runs. It does not restart nexHEN.
- **What the console said** after a payload send: a small popup shows the last kernel log
  lines (needs klogsrv on port 3232 on the PS5).
- **Settings file**: export and import settings as JSON for another PC. The GitHub token stays
  out of the file and stays on the current PC.
- **App updates**: Check for app updates in Settings asks GitHub Releases and opens the
  release page; nothing installs by itself.
- **Help page** with quick start, safety rules, a page map and project links.
- Local checks for v1.6: Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs`
  and 64 unit tests (nexHEN snapshots, app update check, settings file, old save metadata,
  send log, backup roots). Browser preview on temp data: Help page, HEN snapshot list and
  delete, Settings export and app update check ("You have the newest version (v1.6)"), and the
  send log popup rendered and closed. Save and restore of snapshots over FTP and the send log
  with a live klogsrv were run on a real PS5 in v1.7 (see above).

New in v1.5:

- **Payload library extras**: tags, favorite and last sent time saved on the PC in
  `data/payload_meta.json`; search also matches tags; one step **Send after adding**.
- **Saved payloads on the PS5**: the Processes page lists `/data/nexHEN/payloads` over FTP and
  starts one file by sending it to the ELF loader.
- **HEN page**: auto-detect of the running HEN (nexHEN, etaHEN, OnionHEN) from the shell process
  list; nexHEN overlay, fan and general settings form; nexHEN plugin manager (`plugins.ini`
  and `/data/nexHEN/plugins`). nexHEN saves are blocked while etaHEN or OnionHEN runs; the
  etaHEN and OnionHEN tabs are placeholders for now.
- **Files hex view**: offset, hex bytes and ASCII for the first 4 KB of a file up to 2 MB.
- **Store**: export and import custom items as JSON (replace or skip; built-in items stay
  protected), **Share** copies a custom item as JSON, release notes in **Versions**, an install
  progress bar, and the pinned SHA-256 shown on Catalog cards. A downloaded file must match the
  pinned SHA-256 before the local copy is replaced; a mismatch keeps the old copy. Card
  buttons stay disabled while an install runs.
- **Guides**: **Pinned** chip and star button saved on this PC in `data/guide_meta.json`, and
  **Check links** to check every guide link from this PC (Link OK, Link blocked or Link broken).
- Tested on 2026-12-23: live nexHEN test pass (49 checks; `config.ini`, `payloads.ini` and
  `plugins.ini` restored byte for byte; test processes stopped); full **Check links** run in
  the browser (76 links: 74 OK, 1 blocked, 1 broken; 2 to 3 s); browser preview of the Store,
  Payloads, Processes, HEN, Files and Guides pages with no console errors. Local checks:
  Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs` and 56 unit tests.
  A link that never answers is marked broken with "timed out" after the time limit.

New in v1.4:

- **Services page**: one place for the other payloads on the PS5. It probes the known ports
  (ShadowMountPlus 10101, Elf Arsenal 6969, Payload Manager 8084, ezRemote Server 6701,
  PS5-Suite 17382, Web file manager 8888, Y2JB payload API 47291, Garlic SaveMgr 8082 and
  ps5-exporter 9100), opens their pages in a new tab, and reads the shell process list to
  show the running HEN (nexHEN, etaHEN, OnionHEN), kstuff build and tools.
- **Elf Arsenal warning**: Elf Arsenal is all-in-one: it bundles its own kstuff-lite,
  ShadowMountPlus, nanoDNS, FTP, klog, Garlic SaveMgr and web server on 6969. **Do not load
  anything with Elf Arsenal**: no nexHEN, kstuff, ShadowMountPlus, nanoDNS, FTP/klog or
  other payloads, and do not put it in an autoload list with them. Use one stack at a time.
  Two stacks can duplicate ports and kernel patches, and can crash the console.
- **ShadowMountPlus library panel**: uses the ShadowMountPlus HTTP/JSON API v1 (port 10101)
  to show the API version, managed games, mounted state, storage and settings, to mount,
  unmount and start a scan, and to show the debug log. It never calls the uninstall or
  delete routes. The API has no login.
- **nanoDNS settings**: the Services page reads and writes `/data/nanodns/nanodns.ini` over
  FTP (old file copied to `data/backups/nanodns` first), counts the override and exception
  rules, and shows the tail of `/data/nanodns/nanodns.log`.
- **HEN plugin manager**: lists `/data/etaHEN/plugins` and
  `/data/etaHEN/game_plugins/<TITLEID>` over FTP and can remove one plugin file or folder.
- **Store beta switch and rollback**: a Settings switch (also on the Store toolbar) lets the
  Store pick pre-release files as the latest version. **Versions** now shows the SHA-256 of
  each release file, and lists old copies kept in `data/backups` with **Put this copy back**
  (ELF payloads; the current PS5 file is copied to `data/backups` first).
- **PKG queue check**: a **Queue check** button on the PKG Installer reads nexHEN's queue and
  warns on duplicate names and when a patch/update or DLC is queued before its base game
  (package kinds come from the ShadowMountPlus package listing when its API is on).
- **Console profiles**: save several PS5 addresses with names in Settings and switch between
  them with **Use**.
- **New Guides entries**: Y2JB Autoloader guide, Y2JB Installer, Elf Arsenal, Kraken Mount,
  PS5-Suite, PS5 Nexus Manager, PS5-Tools, ezRemote Server/Client, Web file manager, nanoDNS
  Encore, AnchorPS5, PlayBridge and Brewology "what is new".
- Local checks for v1.4: Python compile, `node --check web/app.js`, JSON parse, 29 local unit
  tests (including `tests/test_services.py` with a fake ShadowMountPlus API and a fake FTP
  client), and offline app API checks. On 2026-12-23 the new pages were tested in a browser
  and on a test PS5 (temp data folder; the console was put back as it was).
  First pass: Services (ShadowMountPlus API 1.7beta12, 17 games, running payload badges),
  debug log, nanoDNS read and save of the same file, HEN plugins list and test plugin remove,
  Guides (76 entries), Store beta switch, Versions SHA-256, Settings beta switch and console
  profiles, mount/unmount Ghost Launcher PPSA99490, full scan, and PKG Queue check with a
  test package. Full test pass: **Run full test** (15 pass, 0 fail, 1 warn for autoload.txt
  as expected) and **safe write test** (9 pass, 0 fail); sent `ps5-exporter.elf` (port 9100
  up, Monitor data ok) and `garlic-savemgr.elf` (port 8082 up, GarlicMgr v2.0.8); installed
  and ran Web file manager from the Store (port 8888 up, SHA-256 verified, file deleted
  after); the Services page showed 5 On with Open buttons and the GarlicMgr link opened its
  page; PKG Queue check in the browser listed a paused test package and the result cleared
  after the queue went empty; console profile **Use** switched the host to a second test
  address and back, then both test profiles were removed; a live Store beta install picked WebKit
  Autoloader v0.9.1-pre-8736bec (SHA-256 matched on the PS5, file deleted after); rollback
  with BFpilot v0.5.0 -> v0.5.1 -> **Put this copy back** (API and browser button) put the
  old files back byte for byte, kept the replaced copies in `data/backups`, and a second
  rollback returned to v0.5.1; the test ELF was deleted after. Elf Arsenal v1.6.23 was
  also tested on the test PS5 with Payload Manager autoload set to `local/elf-arsenal`
  only (after WebKit Autoloader): the Services port check found 6969 on (page Elf-Arsenal+,
  28 games and stats loaded), Garlic SaveMgr 8082 and FTP 2121 on, and shsrv 2323,
  ShadowMountPlus 10101, Web file manager 8888 and ps5-exporter 9100 off (no nexHEN). The
  Garlic Worker prompt was left off with Cancel. The original autoload list and Payload
  Manager config were restored, the Elf Arsenal slot, `/data/elf-arsenal` and its lock/port
  files were removed, and the console was ready for a reboot back to nexHEN. Final state of
  the nexHEN stack test: 92 processes, 17 games with 0 mounted, queue empty, only the
  original 3 payload ELFs and 1 package, test ports closed, `/data/etaHEN` absent. Fixed
  during this pass:
  rollback messages and history now name the old copy by its own version (new `backup_tag`
  field in install history), and the **Versions** old-copy list shows that name. Earlier
  review fixes: rollback needs a matching install record, a Queue check result clears when
  the queue changes, a service shows On only after its HTTP check passes, and a pre-release
  tag no longer shows as Store Latest with beta off. Coded and unit tested, not run on a
  real console (assumed good for now): a real patch or DLC queued before its base (needs
  real package files; ShadowMountPlus did report the existing base package kind correctly),
  and the Y2JB payload API 47291 (the console does not run Y2JB). Not tested: ezRemote
  Server 6701 and PS5-Suite 17382 (not in the built-in Store or payload lists; no side
  binary was downloaded). See CHECKLIST.md.

New in v1.3:

- **Fixed the Windows `.exe` launcher start**: when the app was started from the launcher
  (`--start` or the Start button), the server shared the launcher's temp folder. That
  folder is deleted when the launcher exits, so the web page gave 404 and the Store failed
  with "Cannot read catalog.json.". The server now unpacks its own copy of the bundled
  files, and the temp folders are removed on shutdown. Live test on a real PS5
  (2026-12-23, nexHEN): web page and `web/app.js` served, Store catalog loaded (389 items),
  full test 15 pass, 1 warn (autoload.txt, expected), 0 fail, safe write test 9 pass with
  `/data` unchanged, save PPSA21783 backed up into the exe `data/saves` (6 files,
  72,351,744 bytes), restored to the PS5 (`savedata.db` updated, 0 rows added, 3 updated),
  PC backup deleted with the tool, and all temp folders removed. The launcher window was
  not viewed.

New in v1.2:

- **Saves come back in the game after Restore to PS5**: after the files are back, Restore
  to PS5 also adds or fixes the row for the save in the console save list (`savedata.db`).
  It keeps a copy of the old database in `data/backups/savedata`, reads the real save size
  from the `sdimg` file on the console or in the PC backup, checks the database and writes
  it over the same `savedata.db` file with 644 (in place, so the console's save service
  sees it). Tested on a real PS5 with PPSA21783: the save showed in the PS5 Saved Data
  screen (checked by the user, 2026-12-22). Loading it in the game failed with CE-107109-8
  when the database was renamed over the open file (kernel log error 0x809F8071); the
  in-place write fixed that, and after a PS5 restart the game log showed no mount error.
  That first backup held only the game's System Data save (`settings.sav`). Full retest on
  2026-12-22 with a new save made in the game: the PS5 had the System, Enhanced and Auto
  saves plus their backup copies (6 files, 72,351,744 bytes). Back up to PC matched the
  console in all 6 files (size and SHA-256). After the save was deleted on the PS5 (folder
  gone, no rows for PPSA21783 in `savedata.db`), Restore to PS5 wrote the 6 files and added
  the 3 rows in place (old `savedata.db` copy kept first, integrity ok, 22 rows). The Load
  list in the game showed the Enhanced and Auto saves (checked by the user). Loading the
  Enhanced save into the game was not reported yet.
- **HDR screenshot preview**: HDR screenshots (`.jxr`) from the PS5 show in the Saves &
  Media page and in the Files preview. On Windows the app converts a `.jxr` file to a
  1280 px JPEG copy in `data/cache/media` with the Windows JPEG XR decoder
  (PowerShell/WIC), so the thumbnail and preview show the picture. Other systems keep the
  download note. Tested on a real PS5 (2026-12-22): the HDR `.jxr` on the console listed
  and showed a JPEG thumbnail.
- **Video clips play in the browser**: press play on a `.webm`/`.mp4`/`.m4v`/`.mov` row on
  the Saves & Media page; the clip is copied once to `data/cache/media` (cache kept under
  2 GB) and served with byte ranges, so the player can seek. Tested on a real PS5
  (2026-12-22): a 9.2 MB `.webm` clip (1920x1088, 44 s) played in the browser.

New in v1.1:

- **Restore to PS5 for saves**: every save backup on this PC has a **Restore to PS5** button.
  It also works after the save was deleted from the console, and sets the console's own
  permissions (700 for folders, 600 for files).
- **Fan send check**: **Send fan payload** reads `/data/fan_control.ini` on the PS5 first and
  does not send the payload when the target or on/off value differs from the Monitor page.
- **Safe Launch for PS4 titles**: Launch uses App Dumper when it is on. PS4 titles start only
  through App Dumper, because a PS4 launch through shsrv made the shell server stop answering.
  shsrv is used only for PS5 (`PPSA`) titles when App Dumper is off. Tested on a real PS5.
- **Clearer autoload test text**: the full test warn now says that no `autoload.txt` is fine
  when Payload Manager from WebKit Autoloader is used.

New in v1.0:

- **Bigger Store**: 384 items - 92 built-in payloads, tools and store apps plus 292 native
  PS5 apps from the PS5 Homebrew Catalog (prosperostore.net) with a **Catalog** badge,
  SHA-256 checked installs from the catalog release file, a 60-card grid with **Show more
  apps**, and category chips for emulators, games, game ports, media and AI.
- **Store version checks without a GitHub token**: **Check latest versions**, the card
  badges and **Check installed** use saved GitHub results, then the GitHub release feed,
  then older saved results. In a local test all 384 items were checked with 0 GitHub API
  calls. Installs and **Versions** still read the GitHub API; an optional GitHub token in
  Settings raises that limit.
- **FPKG, FFPKG and exFAT conversion** on the Game Dump page with live progress, Stop, and
  a safe replace that keeps the old file (PS5 Dump Forge PC tool). Upload, copy, move and
  unpack limits were raised for large games. The Farming Simulator 25 FPKG built this way
  was installed and started on a real PS5.
- **Modern launcher window**: the Tkinter launcher matches the Web UI, with a dark gradient
  background, rounded status cards, status pills, colored action buttons with hover effects
  and a live status that does not freeze the window. It still uses only the Python standard
  library and keeps the same features and command line options.
- **Windows app (no Python needed)**: `PS5-AIO-Studio-v1.0.exe` in the GitHub Releases is
  one file with the PS app icon. Double-click it to open the launcher window. It keeps your
  data in a `data` folder next to the `.exe`. Source runs still work the same way.
- **Safe write test**: a second button on the Dashboard test card adds one small test file
  in its own folder under `/data`, reads it back, renames it, deletes it, removes the folder
  and checks that `/data` has the same entries as before. The full test stays read-only.

New in v0.9 (not yet run on a real PS5 - the console was off during the build):

- **Monitor** page: live temperatures, fan, CPU, power, FPS, memory and storage from the
  `ps5-exporter` payload (port 9100, read-only), with a button to start it. Fan control
  presets (Quiet 75, Balanced 70, Cool 65, Max 60 or a custom 30 to 90 C target) write
  `/data/fan_control.ini` for PS5 Fan Control / ShadowMountPlus. **Send fan payload** uses the
  config that is on the PS5 now and does not send the payload when the target set in the app
  is not the same as the PS5.
- **Saves & Media** page: save data backup and restore over FTP for PS5
  (`/user/home/<user>/savedata_prospero`) and PS4 (`savedata`) saves, kept in `data/saves`
  with progress and stop; **Restore to PS5** sits on every backup on this PC, also when the
  save was deleted from the console, and adds the save back to the console save list
  (`savedata.db`) with its real size from the `sdimg` file (PS5 saves; the old database copy
  stays in `data/backups/savedata`; restart the PS5 after a restore to reload the save list);
  a link and Start button for Garlic SaveMgr (port 8082); screenshot
  and video clip browser for `/user/av_contents/photo` and `/video` with preview, download
  and delete. HDR screenshots (`.jxr`) are converted to a small JPEG copy on this PC for the
  thumbnail and preview (Windows, built-in JPEG XR decoder; the copy stays in `data/cache/media`).
  Video clips play in the browser from a copy in `data/cache/media` (the cache is kept under 2 GB).
- **Resumable uploads and archive unpacking**: Files uploads go in 4 MB chunks with a
  queue, progress, Cancel and Retry (the `.part` file stays on the PC so Retry, or a new
  upload of the same name, resumes); the **Unpack archive on the PS5** switch and the
  archive button unpack `.zip` (and `.7z`/`.rar` when 7-Zip or unrar is installed on the PC)
  to a folder next to the archive. The **Upload folder** button on the Files page sends a whole
  folder with its subfolders (from the browser's folder picker) to the current folder on the
  PS5; each file goes through the same chunked queue, and the unpack switch is ignored.
- **Network sources**: on PKG Installer, send a `.pkg` from an `http(s)` link or a
  Windows/network path to nexHEN's installer; on Store, install a PS5 app `.zip` from a link
  or network path with the same safe update as the Store.
- **Smarter game dump**: each running game with DLC has a **DLC (n)** button that dumps only
  the DLC folders; a notice asks for the disc when a disc title shows **Disc out**; titles
  already saved in `data/dumps` get an **On PC** badge.
- **Updates for apps, payloads and HEN**: Dashboard card that checks installed PS5 store
  items and payloads plus files in your PC payload library, with Update and Update all and
  a Setting to check when the app opens.
- **Payload repositories**: 66 built-in GitHub repositories on the Payloads page, with
  release lists, Download to library (SHA-256 checked, old file kept in `data/backups`) and
  Add custom repository.
- **File manager upgrades**: tick boxes with Select all, Delete selected, Copy to and Move
  to (folders copy through this PC), folder size button, Eject USB drive (sync + umount on
  `usb0` to `usb7`, only when `df` shows it mounted and `ps` shows no process using it;
  extended storage uses the PS5 Settings menu), archive extract button.
- **Logs**: Debug view (trap, panic, fault, exception and error lines), Save keeps a
  timestamped copy in `data/logs` and downloads it, Debug snapshot saves the kernel log,
  process list and storage info to `data/logs`.
- **Dump health check**: checks every dump in `data/dumps` (file count and size, zero-byte
  files, `eboot.bin`, `sce_sys/param.json`, dump-info data, duplicate files and wasted
  space) with a link to PS5 Dump Forge for exFAT/FFPKG conversion.
- **FPKG conversion in the app**: the Game Dump page card **Convert a PC dump to FPKG**
  builds an installable `.pkg` (FPKG), or an `.ffpkg` / `.exfat` image for ShadowMountPlus,
  from a game dump in `data/dumps` with the PS5 Dump Forge PC command-line tool. The tool is
  downloaded from GitHub to `data/tools` on first use and checked against `SHA256SUMS`. The
  page shows the stage, percentage, size, speed and ETA, and **Stop** cancels and removes the
  unfinished output. **Convert** asks before it replaces an existing output file. The dump
  folder is not changed.
- **Launch titles**: Processes page lists installed titles from the PS5 app metadata over
  FTP and starts one through App Dumper when it is on, or with the shsrv `launch <title ID>`
  command for PS5 titles when App Dumper is off. PS4 titles start only through App Dumper,
  because shsrv can stop answering after a PS4 launch and then shell commands fail.
- **Disc backups and the disc drive**: the Game Dump page has a "Back up a game disc" card
  with the four steps (insert disc, let it install, start the game, Dump, Save to PC), a live
  line from the App Dumper that shows which disc titles are found, which disc is in the drive
  and which titles wait for a disc, and notes about offline disc drives. A disc game is
  dumped from its installed copy, so the internet is not needed when the drive has read a
  disc before. Original PS5 Disc Edition: built-in drive, paired at the factory, offline OK.
  PS5 Slim or Pro with a disc drive: one-time online pairing at setup, then offline OK; no
  offline pairing tool exists today for a jailbroken console, and a factory reset or firmware
  reinstall on those models can remove the pairing. etaHEN Toolbox > Blu-Ray (license)
  Activation is for movie discs only. Five new Guides entries cover disc backups, pairing,
  pairing status and pairing data (`ddd_pair_dump`).

- **Jailbreak** - the WebKit Autoloader (`itsPLK/ps5-webkit-autoloader` v0.9.0, firmware
  3.00 to 13.60) built in. If your PS5 is already jailbroken, send the installer ELF to the
  ELF loader, reboot once, and open the new "WebKit Autoloader" home screen app. If it is not
  jailbroken yet, download and start the host tool (DNS 53 + HTTPS 443), set the PS5 DNS to
  this PC, then open Settings > User's Guide on the PS5. The page also builds
  `/data/ps5_autoloader/autoload.txt` and links to other autoloaders.
- **Higher firmware (14.00 to 14.42) - ElNino (not tested yet)**: the Jailbreak page has a
  new ElNino card. It gets the ElNino tools from `BreadJS/elnino` into `data/elnino`, can
  start a built-in host (DNS 53, HTTPS 443), and also shows the public DNS steps
  (`45.56.67.85`, then `https://breadjs.github.io/elnino/`). After the chain starts, load
  nexHEN v1.50 or newer. **Help wanted:** no console on firmware 14.xx was available for
  testing, so this part needs testers with a PS5 on 14.00, 14.10, 14.20, 14.22, 14.23, 14.40
  or 14.42 to try it and help build it. See the end of `CHECKLIST.md` for what still needs a
  test.
- **Guides** - 62 checked links in 8 categories (Jailbreak, Store, HEN, Tool, Server, Manager,
  Guide, App): catalogs, stores, Linux, emulators, remote loader, homebrew SDK and more. Search,
  category chips, Copy link and Open in Store.
- **Store** - homebrew catalog: `catalog.json` has 92 built-in items (11 stores, HENs, payloads,
  servers and tools, including ps5-exporter and ps5-fan-control) and the page also lists 292
  native PS5 apps from the PS5 Homebrew Catalog (prosperostore.net, cached for 6 hours).
  Catalog cards have a **Catalog** badge: their release file, version and SHA-256 come from that
  catalog, so they need no GitHub API call. **Check latest versions** and **Check installed**
  read the GitHub release feed (Atom) and saved results, so they work for every item without a
  GitHub token (local test: 384 of 384 checked, 0 API calls). Installs and **Versions** read the
  release files from the GitHub API. The grid shows 60 cards at a time with **Show more
  apps**; search and the category chips cover all items. **Add item** on the Store page opens a form that turns any GitHub release into a
  Store card on this PC, saved in `data/custom_catalog.json`; **Check releases** shows the
  release files to pick from, and custom cards have Edit and Remove. Every card, built-in or
  custom, has the same version picker. It reads the latest GitHub
  release, downloads the right file, checks its SHA-256, and installs it on the PS5 in one
  click. The page asks GitHub for the newest release file of every item when it opens (**Check
  latest versions** asks again; answers are cached for 30 minutes) and shows it on each card.
  Press **Versions** on a card to see all releases, newest first, and install an older one.
  An older ELF can have a different file name: **Install + Run** runs that version at once, and
  its file stays next to the newer file in `/data/nexHEN/payloads`.
  ELF payloads and installer ELFs go to `/data/nexHEN/payloads`; **Install + Run** also
  sends them to the ELF loader. For ELF files, the old PS5 file is copied to `data/backups/`
  first. **Native app ZIPs** (kind `app`) are unpacked and copied to `/data/homebrew/<app_id>`
  over FTP; start them on the PS5 home screen with ShadowMountPlus on. An app update is safe:
  the new files go first to `/data/ps5-aio-studio-staging/` on the PS5 and are checked (file
  count, `eboot.bin` size and `param.json` version), then swap in with a folder rename. The old
  folder stays at `/data/ps5-aio-studio-backup/<app_id>` and is put back when anything fails.
  After the swap, the update also refreshes the copies of the app metadata that the PS5 keeps
  (`/user/appmeta/<app_id>` and `/user/app/<app_id>/sce_sys`, plus `icon0.png`) from the new
  folder, so the app info on the console shows the new version (for example v1.73, not v1.60).
  Only one old copy per app is kept: the next update replaces it. In **Settings** you can turn
  off **Keep the old app folder on the PS5** (the copy is then removed after a good update) and
  delete backups to free space. **Auto-update installed apps when the Store opens** is off by
  default; turn it on to let Store apps with a version check update themselves.
  When the app is open on the PS5 (with shsrv on), the update is refused until you close it.
  **Check installed** runs when the Store page opens and marks *Installed* when the file is on
  the PS5; for ELF files it marks *Update* when the size differs. For apps with
  `"param_version": true` in the catalog (Padrino Store), it reads `sce_sys/param.json` on the
  PS5, shows the installed version (for example `v1.60`), compares it with the latest GitHub
  release and marks *Update available*; the main button then says **Update app**. An `.exfat`
  image install is also found; its version is inside the image, so the card tells you to update
  it inside the app on the PS5. If an app has two copies (the installed folder and an `.exfat`
  image, for example after a switch from image to folder), the card shows a red **Two copies**
  warning with both paths and asks you to remove one copy.
- **Store apps** - 10 homebrew stores can be installed from the Store: **ProsperoStore** (app
  ZIP), **ProsperoStore (homebrew.page)** (app ZIP), **Orbit Store** (app ZIP), **BlackBox**
  (app ZIP), **RecompStore** (installer ELF), **Ghost Launcher** (app ZIP), **JB Store** (app
  ZIP), **FuckDLPSTeam** (app ZIP, from the PS5 Homebrew Catalog), **Padrino Store** (app ZIP,
  folder install with version check and safe update) and **Omega** (installer ELF, home screen
  with a homebrew store).
- **Game Dump** - dumps a game you own from the PS5 with **PS5 App Dumper** (v2.10,
  `EchoStretch/ps5-app-dumper`, firmware 1.00 to 13.60). Start the payload with one press, pick
  a title and a destination (USB drive or console storage), then press **Dump**. The page shows
  progress, speed and the queue. Dumps are grouped by game: **Save to PC** copies the game
  folder and all of its finished DLC folders to `data/dumps/` on this PC in one click, over FTP
  in the background, with progress, cancel, resume and a size check at the end. **Copy to PS5**
  copies a group from the PC back to the console for playing. It also lists dumps found over
  FTP when the payload is off, and the PC copies with Open, Remove and Copy to PS5.
- **PKG Installer** - send `.pkg` files from the PC to nexHEN's package installer on port 9090.
  Drop one or more files, then press **Send to PS5**. You can cancel, pause, resume, retry or
  remove queue items, switch **Delete .pkg after install**, queue a link or a `.pkg` path
  already on the PS5, **pick a `.pkg` from the console** with Browse PS5, **check free space**
  on the PS5, and see **recent installs**.
- **Payloads** - a local ELF library in `data/payloads`. Add payloads, search them, send
  them to the console (port 9021), download or delete them.
- **Processes** - lists running processes over the shell server (shsrv, port 2323) and stops
  payloads you pick, like Payload Manager does on the console. System processes are protected.
  **Stop all my payloads** stops your payloads in one press. A console command box runs any
  shsrv command.
- **HEN** - reads and writes nexHEN's `config.ini` (service switches) and `payloads.ini`
  (start order and autoload) over FTP. A change takes effect the next time nexHEN starts.
- **Logs** - live kernel log from port 3232, with filter, pause, save and clear. Warning and
  error lines are colored.
- **Files** - FTP file manager for the console (port 2121): browse, upload, download, rename,
  delete, make folders, **preview images and text**, **zip a folder** before download, and
  **bookmark favorite folders**.
- **Dashboard** - connection check that **refreshes every 15 seconds**, setup checklist with a **Send hello payload** test button, counts,
  quick actions, and **Run full test** - one press checks every service and the main console
  files and settings, and shows a Pass / Fail / Warn / Skip report with a Copy button.
- **Settings** - PS5 IP address, ports (FTP, ELF loader, PKG installer, shell, kernel log), FTP
  login, an optional **GitHub token** (raises the GitHub API limit for installs, **Versions** and
  updates from 60 to 5,000 an hour; kept only in `data/config.json`), two store switches (**Keep the old app folder on the PS5**, **Auto-update installed apps
  when the Store opens**), **Find my PS5** (scan the local network for the console), **Reset
  settings**, and **App backups on the PS5** (old app folders with version, size and file count;
  Refresh, Delete and Delete all backups).

- **Real PS5 backup tests (2026-12-30, 13.40, nexHEN)**: all backups to the PC passed.
  **Trophies**: 4 folders (2 users, PS5 and PS4), 39 files, 34.4 MB; all 39 files matched
  the PS5 by SHA-256. **Saves**: restored the PC backup `PPSA21783` to the console to test,
  then single backup (6 files, 72.3 MB), bulk backup with refresh (2 saves including the
  new Minecraft save, 8 files, 270.9 MB) and a 24-hour scheduled backup (first run `ok`,
  then Stop); all 8 files matched the PS5 by SHA-256. **Game backup**: Minecraft
  (`PPSA17221`) dumped to `/data` (1.2 GB, `done`) and **Save to PC** copied 32,402 files
  (1.1 GB, `verified: true`, sizes match; 8 spot hashes matched). **Store update**:
  Padrino Store v1.84 to v1.86 (9,732 files, metadata `01.086.000`); **Delete all
  backups** removed 2 old app copies (185.7 MB). The update left an empty
  `/data/ps5-aio-studio-staging` folder: it was removed, and `ps5link/routestore.py` now
  removes the empty staging root and reports old copies it cannot remove
  (`tests/test_store_update_cleanup.py`, 4 tests). The test dump folder was removed from
  the PS5 and App Dumper was stopped. Not tested: USB copy (no USB drive connected);
  captures download one file at a time (one JPG checked, 189,851 bytes). Minecraft is
  still open on the console; `/data/padrino-update` and the 17.8 GB
  `/data/homebrew/PPSA21783.exfat` were left as they were. 669 Python tests OK.

## How the Jailbreak page works

The WebKit Autoloader by itsPLK has two parts: an installer ELF for the PS5, and a host tool
for the PC that serves the exploit page through the PS5 User's Guide.

PS5-AIO-Studio gets everything ready on this PC: it downloads the installer ELF and the host
tool, checks their SHA-256 against GitHub, and starts the host tool when you press the button.
It does not install the jailbreak by itself. The install runs on the PS5, with the steps below.

- **PS5 already jailbroken**: press **Install + Run on PS5** (or **Send installer to ELF
  loader**). The installer is downloaded from GitHub, its SHA-256 is checked, and it is sent
  to the ELF loader (port 9021). Reboot the PS5 once, then open **WebKit Autoloader** on the
  home screen. It runs the exploit, Relapse and elfldr, then your payloads.
- **PS5 not jailbroken yet**: press **Host tool (.py)** (Windows can also use `.exe`). Start
  it with **Start host tool**. It listens on UDP 53 (DNS) and TCP 443 (HTTPS) and uses this
  PC's LAN IP address. On the PS5: Settings > Network > Settings > Set Up Internet Connection >
  Set Up Manually > DNS Settings > Primary DNS = this PC's address. Then open **Settings >
  User's Guide**. The log is shown on the page; **Stop host tool** ends it.
- **autoload.txt**: the autoload builder reads `/data/ps5_autoloader/autoload.txt` and can save
  it. One file name per line; files are in `/data/ps5_autoloader/` on the PS5. A line like
  `!1500` waits 1500 ms after the payload above it. When autoload.txt is missing, the Payload
  Manager opens instead. A `ps5_autoloader` folder on a USB drive is used before internal
  storage. Press **Start nexHEN at boot** to put `nexHEN.elf` first with a 5000 ms wait, so
  nexHEN and its services are on after every boot.
- Files on this PC: `data/payloads/` holds the installer and payload library,
  `data/autoloader/` holds the host tool and `host.log`, `data/backups/` holds old PS5 files,
  `data/history.json` holds the recent installs.

## How the PKG Installer talks to nexHEN

Taken from nexHEN's source (`source/daemon/source/pkg_server.cpp`). Port 9090 is an HTTP server:

- `GET /state` - the installer queue: `{"deleteAfter": bool, "items": [...]}`. Each item has
  `id`, `label`, `target`, `state`, `sent`, `size`, `pct` and `msg`. States: `uploading`,
  `waiting`, `paused`, `installing`, `done`, `error`.
- `POST /upload?name=<file>.pkg` - the body is the package file, with `Content-Length`. nexHEN
  saves it in its `pkgs` folder on the console (`/data/nexHEN/pkgs/`), adds a queue item and
  starts the install. It answers with the queue JSON, or HTTP 400 with an error.
  A request with a different `Origin` header is rejected, so PS5-AIO-Studio sends none.
- `POST /cancel?id=<id>` - cancels a queue item.
- `POST /clear` - removes finished items from the queue.
- `POST /pause?id=<id>`, `/resume?id=<id>`, `/retry?id=<id>`, `/remove?id=<id>` - queue actions.
- `POST /toggle-delete` - switch "delete the .pkg after install". The queue JSON has `deleteAfter`.
- `POST /add` with a text body - an absolute `.pkg` path on the PS5 or an `http(s)` link.
  nexHEN queues it without an upload.

The file is streamed from the browser through PS5-AIO-Studio to the PS5. No copy is made on
this PC. If a package with the same name is still in the PS5 queue, the upload is refused until
it finishes (nexHEN has the same rule).

## How the Processes page talks to shsrv

Taken from ps5-payload-dev/shsrv (`sh.c`). nexHEN includes shsrv as a service (`shsrv = true`
in `config.ini`); it can also be installed from the Store.

- shsrv listens on TCP port 2323 and speaks a simple telnet shell.
- The prompt is `<current folder>$ ` (for example `/$ `). One command per line.
- `ps` prints the process table: PID, state, app id, title id, memory and command.
- `kill -s KILL <pid>` stops a process (the signal name; `kill -s 9 <pid>` hangs
  shsrv v0.20 and leaves its shell stopped). PS5-AIO-Studio sends only this KILL command;
  any other signal value is refused before anything is sent. PS5-AIO-Studio shows a Stop button only
  for user payloads and nexHEN services (with a warning). System processes, `eboot.bin`, and
  the core nexHEN payloads (nexHEN, kstuff, ShadowMountPlus, nanoDNS, Payload Manager, Elf
  Arsenal) show **Protected** and are also refused by the server (`POST /api/processes/stop`
  checks the live process list before `kill`). A nexHEN service PID is also refused unless the
  request body has `"confirm": true` (boolean true only; the page sends it only after the
  warning dialog). **Stop all my payloads** sends `kill` only to user payloads.

## How the HEN page edits nexHEN

- `/data/nexHEN/config.ini` - the `[services]` switches (elfldr, ftpsrv, klogsrv, websrv,
  shsrv, gdbsrv, rpcsrv). Only the `true`/`false` value is changed; comments and other lines stay.
- `/data/nexHEN/payloads.ini` - one payload file name per line in start order.
  `name.elf?autoload` starts that payload when nexHEN boots.
- nexHEN reads both files when it starts, so restart nexHEN (or reload HEN) after a change.
  Do not edit the same file in the nexHEN toolbox at the same time.

## How the hello payload test works

- **Send hello payload** under the setup checklist on the Dashboard calls `POST /api/selftest/hello`.
  The button is off when no PS5 address is set or when the ELF loader (port 9021) does not answer.
- `ps5link/hello.py` sends the small `hello_world.elf` sample from the PS5 Payload SDK release
  v0.9 (`Payload.binaries.zip`, `samples/hello_world/hello_world.elf`, 72,984 bytes, SHA-256
  `ddd8713ad64c...`). The app keeps no payload in the repo: the archive (SHA-256 `3d8f9491...`)
  is downloaded once into `data/tools/hello_world.elf`, and both hashes are checked. The sample
  prints one line on the console and exits by itself.
- The note and the toast show the send message and the last kernel log lines. Live check on
  2026-12-25 (real PS5, temp data folder, port 8799): the API call returned HTTP 200, the
  sample ran and exited by itself (`coredump.elf calls exit() exit_value=0`), the process count
  went back to 89, and the browser press on the Dashboard showed the toast and the note and
  brought the button label back.

## Restart the running HEN from the HEN page

- **Restart nexHEN** on the HEN page sends `nexHEN-PS5.elf` from the PC payload library
  (`data/payloads`) to the ELF loader (port 9021). This is nexHEN's own reload path: the new
  load replaces the daemon and keeps ShellUI and the running services on (nexHEN restarts
  ShellUI only when its ShellUI part stops answering). nexHEN has no
  network restart command: its ACTION IPC (Restart Daemon, Reload ShellUI) listens on the
  console loopback only.
- The button is enabled only when nexHEN runs alone (the same detection as the HEN page). With
  no HEN, with etaHEN or OnionHEN, or with a second HEN seen next to nexHEN, the page says why
  it cannot restart from the PC and asks for the PS5 toolbox.
- `POST /api/hen/restart` does the same check on the server. It refuses when the shell server
  is off, no HEN runs, another HEN runs, or `nexHEN-PS5.elf` is missing from `data/payloads`.
- After a restart, wait about 30 seconds and press **Refresh** on the HEN page. Live check on
  2026-12-25: `nexHEN Daemon` PID went 1347 -> 1466 in 0.9 seconds, `SceShellUI` stayed at
  PID 756 (no reload) and the services kept their PIDs. In the nexHEN toolbox on the PS5,
  **Restart Daemon** also keeps services and ShellUI, so nothing changes on the screen (check
  the new `nexHEN Daemon` PID on the Processes page). **Reload ShellUI** kills and restarts
  the home screen, so the screen reloads visibly.

## How game dumps work

The Game Dump page drives PS5 App Dumper (`EchoStretch/ps5-app-dumper` v2.10) and copies the
result to this PC.

- **Start the dumper**: Start App Dumper downloads `ps5-app-dumper_v2.10.elf` from its GitHub
  release, checks its SHA-256, keeps it in `data/payloads/`, copies it to
  `/data/nexHEN/payloads` and sends it to the ELF loader (port 9021). The payload then serves
  its web API on port 8081 (or the next free port up to 8090).
- **Access code**: other devices need the 6-digit code the payload shows on the PS5 screen.
  This app first reads the token and code in the payload's `config.ini` over FTP; if it cannot,
  the page asks for the code. **Show code on TV** shows it again.
- **Installed titles**: read from the payload (`/api/library`). Press **Dump** on one title, or
  tick several and dump them as a queue. A title that is not running is started by the queue,
  which waits 30 seconds (`queue_delay`) for the game to load. A title that is already running
  is dumped directly. Starting a game for a dump closes the game that is running now; the page
  asks first. The dump goes to a USB drive or to console storage (`/data`), in
  `homebrew/ps5-app-dumper/dumps`; console storage always keeps 10 GB free.
- **What can be dumped**: the dumper copies the game files from the console's mounted package.
  A game that ShadowMountPlus serves from a dump folder shows MOUNT and cannot be dumped again;
  close ShadowMountPlus or move that dump away first. DLC with content of its own is dumped
  with the game, each as its own folder next to the game's.
  Decryption, FSELF and backport stay at the payload's defaults; use **Open App Dumper
  page** to change them or to move, rename or delete dumps on the PS5. **Copy to PS5**
  makes the game files FSELF files afterwards, so a PS5 dump made with FSELF off can start
  from its folder.
- **Convert on the PC**: the **Convert a PC dump to FPKG** card builds a `.pkg` (FPKG), a
  `.ffpkg` or an `.exfat` image in `data/dumps` next to the dump folder, with live progress
  (stage, percentage, size, speed, ETA). A 100 GB game needs about 100 GB free on this PC.
  DLC folders are not converted on their own.
- **Save to PC**: copies all finished dump folders of one game - the game folder and its DLC
  folders (`<region>-<TITLEID>_00-<LABEL>-ac`) - from the PS5 to `data/dumps/<folder>` over FTP
  in one background job. The dumper's `<folder>.dump-info.json` file is copied next to each
  folder. **Cancel copy** stops it. Files already on the PC with the same size are skipped, so
  press **Save to PC** again after a cancel to continue. Free space is checked before the copy
  starts, and every file size is checked against the PS5 at the end. A dump that was cut short
  is not copied. The dump on the PS5 stays where it is.
- **Copy to PS5**: puts a group from this PC back on the console. The game folder goes to
  `<drive>/homebrew/<folder>`, where ShadowMountPlus looks for games (one folder per title ID).
  DLC folders go to `<drive>/homebrew/ps5-app-dumper/dumps/<folder>`, so they stay out of that
  scan. Choose the drive, then press **Copy to PS5**. If a folder is already on the PS5 (the DLC
  folder usually still is), the page asks first; **Replace folders that are already on the PS5**
  skips that question. **Cancel copy** stops an upload, and the copy continues from the files
  that are already on the PS5. Close the game on the PS5 before a folder is replaced. A copy
  keeps files on the PS5 that have the same size (also after a cancel), sends the other files,
  replaces files whose size differs, and removes files in that folder on the PS5 that are not
  in the copy on this PC. Every size is checked at the end, and the history card shows a
  **To PS5** entry. After that check, when the App Dumper is on, the app asks it to turn the
  game folder's plain ELF files into FSELF files (`POST /api/dumps/fself`, the same as the
  **FSELF** button on its Dumps page), because ShadowMountPlus starts a game from a folder
  only with FSELF files. The plain copies stay in `<folder>/decrypted/` and the dump info
  gets `"fself": 1`. DLC folders are not changed. If the App Dumper is off or busy, the copy
  still finishes and the message says that the FSELF step did not run. A **PS5** game folder
  then starts from its folder. A **PS4** game folder on the tested console (firmware 13.40,
  kstuff-ng) mounts but stops before it starts with a trophy error (`0x80551618`), also
  after FSELF (upstream ShadowMountPlus issue #252 and kstuff-lite PR #107 and #108, no
  release with the fix yet), so the Copy to PS5 panel and the copy messages do not say
  that a game starts from its folder after FSELF.
- **Playing DLC from folders**: a PS5 game copied back starts from its folder with
  ShadowMountPlus; a PS4 game folder still stops with the trophy error on the tested console.
  DLC folders are copied with it and are found by the App Dumper again, but a game started from
  a folder does not load DLC by itself. To play DLC from dumps, the PS5 needs dlc_emu (not set
  up by this app, not tested yet).
- **When the payload is off**: the page looks for dumps in the default dump folders over FTP
  (`/data/homebrew/ps5-app-dumper/dumps`, `/mnt/usb*/homebrew/ps5-app-dumper/dumps`), grouped by
  game, so a dump can still be copied to the PC. **Copy to PS5** also works over FTP; then the
  page lists the drives it can open (`/data` and mounted `/mnt/usb*` or `/mnt/ext*` drives;
  empty mount folders are not shown) and free space is not known or checked, and the game
  files stay plain ELF files. Start the App Dumper and press
  Copy to PS5 again (or **FSELF** on its Dumps page) to turn the game files into FSELF
  files; a PS5 game folder then starts from its folder, and a PS4 game folder still stops
  with the trophy error on the tested console.
- **Only your own games**: dump only games you own, for your personal backup. Do not share or
  sell dumps.

## Requirements

- **Windows (no Python needed)**: download `PS5-AIO-Studio-v1.11.exe` from the Releases page
  on GitHub and double-click it. Windows may show a SmartScreen warning because the file has
  no paid publisher signature: press **More info**, then **Run anyway**. The app keeps its
  `data` folder next to the `.exe` (or in `%LOCALAPPDATA%\PS5-AIO-Studio\data` when that
  folder cannot be written).
- Or run from source: Windows, macOS or Linux with Python 3.10 or newer. No extra packages are needed.
  The launcher window uses `tkinter`, which comes with the Windows and macOS Python installers.
  On Linux, install it with your package manager (for example `sudo apt install python3-tk`).
  If `tkinter` is missing, start the app without the launcher.
- A jailbroken PS5 with nexHEN loaded. Keep **ELF Loader** (9021), **FTP Server** (2121) and the
  package installer (9090) on in nexHEN. For the Processes page, turn on **shsrv** (2323); for
  the Logs page, turn on **klogsrv** (3232). The HEN page can switch both on.

## Start

Double-click `start.cmd` on Windows, run `./start.sh` on macOS or Linux, or run:

    python app.py

The web interface opens at http://127.0.0.1:8765/.
Use `python app.py --no-browser` to skip the browser, or `--port 9000` to change the port.
The server listens on localhost only. All paths are relative to the folder that holds
`app.py`, so the project runs from any folder on any PC.

### Launcher

With the Windows `.exe`, double-click `PS5-AIO-Studio-v1.11.exe`. From source,
double-click `launcher.cmd` on Windows, run `./launcher.sh` on macOS or Linux, or run
`python launcher.py` to open the launcher window. It
has one place to start and stop PS5-AIO-Studio on this PC, open the app in the browser, and
start, stop or close all related processes (the app server and the WebKit Autoloader host
tool). It also shows the PS5 connection state. The window matches the Web UI style, with a
dark gradient background, rounded cards, status pills and hover buttons. **Stop all and close** stops the host tool and
the app server, then closes the window. The app can still be started from `start.cmd`; the
launcher finds and stops it too. On the command line: `python launcher.py --status`,
  `--start` and `--stop`. Use `--port 9000` or the `PS5_AIO_STUDIO_PORT` environment variable
when the app runs on another port. The app server log is written to `data/launcher.log`.
The `.exe` has the same buttons and keeps its data in `data` next to the `.exe`.

### Windows .exe release

`build_windows.py` makes the one-file Windows app with PyInstaller: it bundles Python,
tkinter, the `web` folder, `catalog.json`, `resources.json`, `payload_repos.json` and
`assets/ps5-aio-studio.ico`. It needs PyInstaller on the build PC (`pip install pyinstaller`); the
built app needs nothing. Run `python build_windows.py` and upload
`dist/PS5-AIO-Studio-v<version>.exe` to a GitHub Release. The server runs as
`PS5-AIO-Studio.exe --run-app` when the launcher presses Start.

## Move to another PC

Clone the GitHub repository or copy the whole `PS5-AIO-Studio` folder to the other PC, so
that `app.py` sits in the `PS5-AIO-Studio` folder. It needs no install and no extra packages.
Your PS5 address and the other settings are kept in `data/config.json`: enter them again in
**Settings** on the other PC, or copy that file over. The app makes the `data` folders by
itself at the first start. `data/` is not in git, so your settings, downloads, dumps and logs
stay on your own PC and are never uploaded. Set another data folder with the
`PS5_AIO_STUDIO_DATA` environment variable if you need to. Dumps and payloads saved on the old PC stay in its `data` folder;
copy `data/dumps` or `data/payloads` over too if you need them.

## First steps

1. **Settings**: enter the PS5 IP address, then press **Save and test**. A green card means the
   service is on.
2. **Dashboard**: press **Run full test** to check everything in one go (it only reads).
   **Safe write test** checks FTP writing in a test folder of its own, removes it, and
   confirms that `/data` is the same as before.
3. **Jailbreak**: if the console is not jailbroken yet, start the host tool and follow the
   steps on the page. If it is, send the installer and reboot once.
4. **Store**: press **Install + Run** or **Install** on a payload or installer ELF. For a store
   app (native app ZIP), press **Install app**. For an older version, press **Versions** on the
   card first.
5. **PKG Installer**: drop a `.pkg` on the page, then press **Send to PS5**.
6. **Game Dump**: press **Start App Dumper**, pick a game you own and a destination, press
   **Dump**, then **Save to PC** when the dump is finished. **Save to PC** takes the DLC folders
   of the game with it; **Copy to PS5** puts them back.

## Add homebrew to the store or the guides

- Store, in the app: open **Store**, press **Add item**, fill in the name, GitHub repository and
  description, then press **Check releases** and click the release file to use. The item is
  saved in `data/custom_catalog.json` on this PC and gets the full card with newest version,
  SHA-256 check, install buttons and the **Versions** picker. Press **Edit** or **Remove** on a
  custom card to change it. A custom item also works for a release file with a short name.
- Store, built-in list: edit `catalog.json`. Each item has `id`, `name`, `author`, `category`, `description`,
  `repo` (GitHub owner and repository), `asset` (a regular expression that picks the release
  file, for example `^nexHEN-PS5\.elf$`), and `install_dir` (the folder on the PS5 for the file).
  For a native PS5 app ZIP, also add `"kind": "app"` and `"app_id"` (the title ID, for example
  `PPSA99000`), and set `install_dir` to `/data/homebrew`. The Store unpacks the ZIP, checks for
  `eboot.bin` and `sce_sys`, and copies the app folder to `/data/homebrew/<app_id>`. For an app
  whose release tag `v1.<n>` matches `contentVersion` `01.<nnn>.000` in `sce_sys/param.json`
  (Padrino Store), add `"param_version": true` to turn on the version check and **Update app**.
- Guides: edit `resources.json`. Each entry has a title, a category, a link, and an optional
  `store` id that shows an **Open in Store** button.

## Files

- `app.py` - local web server and API.
- `launcher.py`, `launcher.cmd` and `launcher.sh` - the launcher window to start and stop all
  related processes. `studio_exe.py` is the entry point of the `.exe`; `build_windows.py`
  builds it. `assets/ps5-aio-studio.ico` is the app icon.
- `start.cmd` and `start.sh` - start the app directly.
- `LICENSE` - MIT license. `CREDITS.md` - credits for every Store project and Guide link.
- `.gitignore` - keeps `data/`, caches and local files out of git.
- `ps5link/` - PS5 connection code: `settings.py`, `console.py` (port check), `ftpclient.py`,
  `payloads.py` (ELF loader), `pkg.py` (nexHEN package installer), `store.py` (catalog,
  resources and GitHub releases), `discover.py` (network scan), `shell.py` (shsrv shell and
  processes), `klog.py` (live kernel log), `nexhen.py` (config.ini and payloads.ini over FTP),
  `services.py` (companion service probes, ShadowMountPlus API v1, nanoDNS, HEN plugins and
  the PKG queue check),
  `autoloader.py` (WebKit Autoloader, host tool, autoload.txt),   `dumper.py` (PS5 App Dumper
  client, dump listing, copy to PC and back), `selftest.py` (read-only full PS5 test and the
  safe write test that cleans up its own test folder), `history.py` (recent
  installs), `appusb.py` (app folder backup and restore to USB), `usbcopy.py` (USB copy
  helper; runs as a background job with progress and Stop on the Files page), `cheats.py`
  (cheat library from the etaHEN, GoldHEN and OnionHEN lists, installed game versions,
  cheat details, send to the HEN cheat folder and remove).
- `tests/` - local tests that need no PS5 and no network: `python -m unittest discover -s tests -v`.
  `tests/test_savedb.py` runs the save list (`savedata.db`) repair on copies of a real console
  database with the personal IDs replaced (`tests/fixtures/savedata.sql`): a good row, a wrong
  size, a failed integrity check (the database must not be written), a file that is not a
  database, a database with no owner row, and a PS4 save (skipped). `tests/test_services.py`
  runs the companion service helpers against a local fake ShadowMountPlus server and a fake
  FTP client: API version/games/storage/settings, mount/unmount/scan/log, probes, payload
  names, nanoDNS read/save with backup, plugin list/delete and path checks, PKG queue
  preflight, Store beta picking and install history, and console profile cleanup.
  `tests/test_process_guard.py` covers which processes may be stopped and the server stop
  guard; `tests/test_features_v19.py` covers app backup and restore to USB on a fake FTP
  client; `node tests/process_guard_ui_test.mjs` checks the Processes page buttons and the
  Stop-all list. Run the tests before a release.
- `CHECKLIST.md` - the master feature checklist (done and to do).
- `web/` - the user interface (HTML, CSS, JavaScript).
- `catalog.json` - the homebrew list for the Store.
- `resources.json` - the links for the Guides page.
- `data/` - created on the first run: `config.json`, `payloads/` (your library), `apps/`
  (app ZIPs from the Store), `dumps/` (game dumps copied to this PC), `cheats/` (cheat list
  cache and the cheat files downloaded for a send), `cache/`, `tmp/`, `backups/`,
  `autoloader/` (host tool and log), `history.json`, `custom_catalog.json`
  (custom Store items), `launcher.log`.

## Credits and license

- **License:** MIT. See `LICENSE`. You can use, change and share this project, also in other
  projects, as long as the copyright notice and license stay with it.
- **Credits:** `CREDITS.md` lists every developer and project in the Store and Guides, with
  links to their GitHub repositories or sites. All homebrew stays the property of its own
  developer and keeps its own license. PS5-AIO-Studio only links to and downloads from the
  developers' official releases. Do not share dumps of games you do not own.
- **Contributions:** issues and pull requests are welcome. Keep the code portable (no
  hardcoded paths or personal data) and do not commit your `data/` folder.

## Limits and next steps

- `CHECKLIST.md` lists all remaining work. Big ones: a larger remote Store catalog, save
  backup (needs a console-side helper), and carrying settings across updates.
- The safe write test and the Dashboard test card are tested against a fake FTP service;
  run **Safe write test** once on the real PS5 with the console on to confirm it.
- The read-only **Run full test** on the Dashboard passed on a real PS5 with nexHEN loaded
  (all 6 services, FTP, config.ini, payloads.ini, package installer, shell, kernel log and
  GitHub). **Check installed** and the safe app update (Padrino Store v1.60 to v1.73, with
  staging, checks, swap and backup) were run on a real PS5. The backup list (the real Padrino
  backup), the backup delete button, the keep/remove-backup update paths (a tiny fake app), the
  v0.8 metadata refresh (Padrino Store v1.73) and the two-copy warning (a test image next to the
  Padrino folder) were also run on the real PS5. The real Padrino v1.60 backup was deleted from
  the browser Settings page in v0.8. Other actions that write to the
  PS5 (installs, dumps, HEN saves) are tested against local fake services, not yet on a real
  console. Test one small install or dump first. DLC playback from folder dumps needs dlc_emu
  on the PS5 and is not tested.
- The Processes page needs shsrv on the PS5. Without it, the page shows a notice and links to
  the HEN page and the Store.
- ShadowMountPlus reads the version in its games API (`/api/v1/games/info`) from the PS5
  `app.db`. The refresh of `/user/appmeta` and `/user/app` fixes the app info on the console,
  but the ShadowMountPlus games API can still show the old value (for example `01.060.000`)
  because the app is already in `app.db`.
