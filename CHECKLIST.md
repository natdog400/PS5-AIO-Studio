# PS5-AIO-Studio - Master Checklist

The full feature list for the best PC-side PS5 toolkit. `[x]` means the feature is in the
app now. `[ ]` means it is still to do. Items marked **(v0.3)** or **(v0.4)** were added in
that round. Every section ends with what still needs a run on a real console.

Status: **v1.19 (released)**. v1.19 adds the manual shsrv restart, safe save delete on the PS5, Store update and Save-to-PC progress with copy resume, USB mount checks and media backup-all, the full backup wizard, the PS5 cleanup tool, backup health checks and schedule alerts, the storage overview and the redacted bug report (see the last section; 807 Python tests, 17 Node UI test files), plus the Windows `.exe` release `v1.19`. v1.18 adds the shell server watch, leak test, watch summary, stall alerts and optional shsrv auto-restart, the Dashboard update banner close button, the one-press jailbreak card with test-ready preflight and finish check, scheduled save backups, a split of `app.py` into route modules, a `selftest` fix, UI fixes, the Store update cleanup fix and more unit tests (669 Python tests at that time), plus the Windows `.exe` release `v1.18`. v1.17 adds the shsrv hang guards (no bare TCP probe of port 2323, Find my PS5 no longer probes 2323, playtime shsrv fallback every 5 minutes, "Not checked" on the Shell server card) and the Windows `.exe` release `v1.17`; see the last section. v1.16 adds the banner button text color fix, the self-update safety and stability pass (one update at a time, restart wait, fallback to the old exe, update check cache, app header on selftest GET routes, failed backup stops the install), the jailbreak map refresh (kstuff-ng v1.06, ElKerninoStuff 0.1.6) and the Windows `.exe` release `v1.16`; see the last section. v1.15 adds the app update check at start, the Dashboard update banner ("v1.15 is out - Download and restart") and the **Install PS5-AIO-Studio updates automatically when the app starts** switch, plus the Windows `.exe` release `v1.15`; see the end sections. v1.14 adds the app update check for a rebuilt `.exe` and app self-update from GitHub (**Download and restart** in Settings > App updates; `ps5link/selfupdate.py`, 8 tests in `tests/test_selfupdate.py`) and the Windows `.exe` release `v1.14`. v1.13 adds the jailbreak map up to 14.42, etaHEN/OnionHEN settings and snapshots, DLC from folder dumps, game patches, the FTP port finder, bulk save backup, ps5debug-NG live cheats, trophy backup, telemetry history, playtime tracking and more Store items; see the end sections. v1.12 adds the **Cheats** page (cheat library from the etaHEN, GoldHEN and OnionHEN lists, installed game versions over FTP, **What's inside**, send to the running HEN's cheat folder with a backup and SHA-256 check, PS5 cheat folder list and **Remove**; 37 tests in `tests/test_cheats.py`, `tests/cheats_ui_test.mjs`; real PS5 send/delete and browser checks with nexHEN on 2026-12-25, see the cheats section at the end), the Dashboard **Send hello payload** test button (`ps5link/hello.py`, 7 tests; real PS5 send) and the safer Stop path with **Restart the running HEN** on the HEN page. Earlier status: **v1.11 (released)**. v1.11 adds start cleanup of leftover temp and `.part` files (`ps5link/cleanup.py`, hidden `.ps5aio-*.part` downloads from USB and removal of old `.part` files on the USB drive at copy start), the FSELF step after **Copy to PS5** (the App Dumper turns game files into FSELF files, so a PS5 game folder starts from its folder; a PS4 folder still stops with the trophy error on the tested console), the FTP Copy to PS5 drive list fix (empty mount folders hidden) and the corrected Copy to PS5 wording. Real PS5 checks 2026-12-24: a PS5 dump with FSELF starts from its folder; Copy to PS5 made 4 files FSELF; Copy to PS5 over FTP listed only `/data` and `/mnt/usb0`; Stop dump, Cancel copy, Copy again, Open folder and Remove on the Game Dump page (app server API, not the page buttons); all test files were removed and the console matched its earlier state. Local checks: Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs`, 144 unit tests (4 in `tests/test_cleanup.py`, 9 in `tests/test_dumper_fself.py`, 23 in `tests/test_features_v17.py`). v1.11 is published: GitHub release `v1.11` with `PS5-AIO-Studio-v1.11.exe` (15,014,225 bytes, SHA-256 `3502cf733c0ab811bcfaf6df09ac02e186788d88765c44d7b7cb2e89436596b6`). Browser checks 2026-12-24 after v1.11: the Game Dump page buttons were pressed in a browser (confirm before closing a running game, Dump, Dump 2 selected, Stop dump, Clear queue, Start App Dumper, Refresh); the Processes page buttons wait for a console reboot because shsrv listens on 2323 but does not answer (`kern.ipc.maxpipekva exceeded` in the kernel log, so the shell cannot create its pipes). After the console reboot the Processes page buttons passed in a browser (row Stop, Stop all, service warning, protected rows refused); that pass found that shsrv v0.20 hangs on `kill -s 9 <pid>`, so `ps5link/shell.py` now sends `kill -s KILL <pid>` (see the Processes item at the end of this file). Earlier status: **v1.10 (released)**. v1.10 adds the Files page USB copy background job with progress and **Stop** (`.part` uploads, files already copied stay), hides empty `/mnt/usb0` to `/mnt/usb7` folders when shsrv `df` does not answer with a clear free-space message, adds resume (same-size files skipped) and USB/PC free-space checks before a copy, and records the real PS5 tests of the USB copy job (progress, page change, Stop, resume) and the app backup/restore job of `FAKE00666` (109 files, 66.0 MB, SHA-256 matched on USB and after restore, all test files removed). Real PS5 checks 2026-12-24 on the Files page: copy job progress and Stop in a 1 GB file left no `.part`; the drive list showed only `usb0` with the shsrv note; a second copy skipped all 6 same-size files; Stop plus Copy again skipped 5 and copied 1 file. Local checks: Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs`, 130 unit tests (22 in `tests/test_features_v17.py`). v1.10 is published: GitHub release `v1.10` with `PS5-AIO-Studio-v1.10.exe` (15,006,988 bytes, SHA-256 `7e6a4f3c76f50668ec24aac9288ecc3e9ac1646ce7b77948978512aff2302290`). Still to run: press the Processes page buttons on the real PS5 again (shsrv did not answer in this pass). Earlier status: **v1.9 (released)**. v1.9 fixes the **Stop all my payloads** safety bug found on nexHEN: system processes (including `AgcCompositor.elf`, `orbis_audiod.elf`, `mini-syscore.elf`, `webrtc_daemon.self`, `fs_cleaner.elf`, `eboot.bin`) and the core nexHEN payloads (nexHEN, etaHEN, OnionHEN, kstuff, ShadowMountPlus, nanoDNS, Payload Manager/`pldmgr`, Elf Arsenal) now show **Protected** with no Stop button, the server `POST /api/processes/stop` re-reads the live process list and refuses protected PIDs, and **Stop all my payloads** sends `kill` only to user payloads. v1.9 also adds **App backup and restore to USB** on the Files page (copy a folder app from `/data/homebrew/<title ID>` to `<usb>/ps5-aio-studio/apps/`, restore it through `/data/ps5-aio-studio-staging` with file count and byte checks and the old folder kept at `/data/ps5-aio-studio-backup/<title ID>`). Local checks: Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs`, 117 unit tests (including `tests/test_process_guard.py` and `tests/test_features_v19.py`). Read-only real PS5 check 2026-12-24: `/api/apps/usb` listed 8 apps from `/data/homebrew`, the new Files card showed them, `/api/apps/usb/job` was idle, and the browser console had no errors. Still to run: press the Processes page buttons on the real PS5 again (shsrv did not answer in this pass), and a real app backup/restore job to USB. Real PS5 game dump tests 2026-12-24 (temp data folder): the full-size compare of the Farming Simulator 25 dump matched all 82,778 files and hashes (35,190,814,522 bytes; 0 missing, 0 extra, 0 different, 0 skipped); the compare hashes every file with no file-count or size limit (up to 8 FTP connections; the old 500,000-file and 64 GB run limits were removed after these tests); a non-running Minecraft dump to `/data` and a queue of two titles (Tales from the Borderlands, New Tales from the Borderlands) finished; Save to PC (7.4 GB) and Copy to PS5 back to `/data/homebrew` worked, with the 409 replace prompt and the ShadowMountPlus mount; DLC copy could not be tested because no installed DLC was mounted on this console, and starting the mounted PS4 game from its folder failed (0x80551618); test dumps were removed and App Dumper was stopped. v1.9 also removes the file-count and size limits for big games (GTA-sized dumps and uploads): dump compare hashes every file, Save to PC and Copy to PS5 have no file-count cap, app backup/restore has no file-count cap, the USB copy helper has no size or file-count limit, and the Store app ZIP/PKG link caps are gone. v1.9 is published: GitHub release `v1.9` with `PS5-AIO-Studio-v1.9.exe` (14,999,702 bytes, SHA-256 `c27413634a1ec55ee4a33310099d025240a4c35e40f22fe46944d87d1689d875`). Earlier status: **v1.8 (released)**. v1.8 adds the online Store and Guides catalog files on GitHub with **Online catalog** refresh buttons, 5 new built-in Store items (97 total) plus 2 in the online Store file, **Compare a PC dump with the PS5 copy** (path, size and SHA-256 file by file over FTP, background job with Stop), and the **USB autoload helper** (save `autoload.txt` and its payloads to `/mnt/usbN/ps5_autoloader`). Local checks: Python compile, `node --check web/app.js`,
`node tests/store_ui_test.mjs`, 91 unit tests. Browser/temp-data live run on the real PS5 (nexHEN, no HEN switch or reboot) passed. Real PS5 checks on 2026-12-24 (nexHEN, no HEN switch or reboot, temp data folder) passed: PS5-Tools v1.2.0 and v1.1.0 and WebKit Autoloader X installed from the Store, checked on the console by SHA-256 and removed; USB copy of screenshots, clips, a save folder and the PC payload library (all SHA-256 matched); a 4-payload `autoload.txt` with wait lines on USB; Files, Guides, Logs, HEN read/save, Store checks, and App Dumper start (port 8081) and MOUNT badges. Found in this pass: **Stop all my payloads** counts kstuff, ShadowMountPlus, nanoDNS, Payload Manager and 5 system `.elf`/`.self` processes as stoppable on nexHEN, so it was not pressed and needs a fix. Still open: the heavy game dump tests, a nexHEN restart, a full-size dump compare and the etaHEN/OnionHEN work. v1.8 is published: GitHub release `v1.8` with `PS5-AIO-Studio-v1.8.exe` (14,975,423 bytes, SHA-256 `f4a28da5067bdbb525acbc101ab0f2523f7aa32d448ca4e87cea23af1f3c8774`); the online catalog was checked against the real GitHub URLs. Earlier status: **v1.7 (source, included in v1.8)**. v1.7 adds the **USB drive copy helper** on the Files page (copy small files between the PS5 and a USB drive over FTP, with free-space display, size checks and no deletes) and ran the v1.6 snapshot and send-log tests on a real PS5. Local checks: 73 unit tests. Earlier status: **v1.6**. v1.6 renames the app to **PS5-AIO-Studio** (app, launcher, web page,
icon, exe, GitHub repository and PS5 backup folder) with fallbacks for old backup folders, old
save metadata and the old environment variables. v1.6 also adds nexHEN config snapshots, the
"what the console said" log popup after a payload send, settings export/import, the app update
check and a Help page. Local checks: Python compile, `node --check web/app.js`,
`node tests/store_ui_test.mjs`, 64 unit tests, and a temp-data browser preview of Help, HEN
snapshots, Settings and the send log popup. GitHub repository:
natdog400/PS5-AIO-Studio. Earlier status: **v1.5**. v1.5 adds payload tags, favorites and last sent time, **Send after adding**,
saved payloads on the PS5, HEN auto-detect, the nexHEN overlay/fan/general settings form and
plugin manager, Files hex view, Store custom item export/import and Share, release notes in
**Versions**, an install progress bar, the pinned SHA-256 on Catalog cards, the Store download
SHA-256 and busy-button safety fixes, and Guides pins with **Check links**. Local checks:
Python compile, `node --check web/app.js`, `node tests/store_ui_test.mjs`, 56 unit tests; a live
nexHEN test pass (49 checks, files restored byte for byte); a full **Check links** run in the
browser (76 links: 74 OK, 1 blocked, 1 broken); browser preview pages with no console errors.
Earlier status: **v1.4**. v1.4 adds the **Services** page (probe of the companion payload ports,
ShadowMountPlus API v1 library panel with mount/unmount/scan/debug log, nanoDNS ini editor
and log tail, HEN plugin list and remove), the Store **Include beta releases** switch,
SHA-256 per release file in **Versions**, old-copy rollback (**Put this copy back**),
**Queue check** on the PKG Installer, **Console profiles** in Settings, and 14 new Guides
entries. Local checks: Python compile, `node --check web/app.js`, JSON parse, 29 unit tests
(including `tests/test_services.py` with a fake ShadowMountPlus API and fake FTP client), and
offline app API checks. On 2026-12-23 the new pages were tested in a browser and on a test
PS5 with a temp data folder; the console was put back as it was. First pass:
read-only checks (Services, ShadowMountPlus log, nanoDNS read, HEN plugins list, Store beta
switch and Versions, Settings beta switch and console profiles, Guides) and state-changing
checks (mount/unmount Ghost Launcher PPSA99490, full scan, nanoDNS save of the same file,
remove a test plugin file, PKG Queue check with a test package). Full test pass: **Run full
test** (15 pass, 0 fail, 1 warn for autoload.txt as expected), **safe write test** (9 pass),
`ps5-exporter`, Garlic SaveMgr and Web file manager started or installed from the Store,
Services Open link, Queue check in the browser with a paused test package, console profile
**Use**, a live Store beta install, and BFpilot rollback (API and browser button) with
SHA-256 checks. One-stack Elf Arsenal check: with Payload Manager autoload set to
`local/elf-arsenal` only, Elf Arsenal v1.6.23 started after WebKit Autoloader (6969 on,
page Elf-Arsenal+; 2323, 10101, 8888 and 9100 off); then the original autoload was restored
and the test slot and files were removed. **Do not load anything with Elf Arsenal** - see
the v1.4 section. Found and fixed in this pass: rollback messages and the old-copy list
named the old copy with the new version tag; install history now keeps `backup_tag`. See the
v1.4 section at the end for what is still to run.

Earlier status: **v1.3**. v1.3 fixes the Windows `.exe` launcher start. When the app was started
from the launcher (`--start` or the Start button), the server shared the launcher's temp
folder, and that folder is deleted when the launcher exits: the web page gave 404 and the
Store said "Cannot read catalog.json.". The server now unpacks its own copy of the bundled
files (`PYINSTALLER_RESET_ENVIRONMENT=1`), and no temp folders stay behind. Live test of
the v1.3 exe on a real PS5 (2026-12-23, nexHEN with shadow mount, kstuff and nano DNS on):
web page and `web/app.js` served, Store catalog loaded (389 items), full test 15 pass /
1 warn (autoload.txt, expected) / 0 fail, safe write test 9 pass and `/data` unchanged
(21 items), save PPSA21783 backed up to the exe `data/saves` (6 files, 72,351,744 bytes,
same as the console), restored to the PS5 (`savedata.db` copy in `data/backups/savedata`,
0 rows added, 3 updated; save list still 6 files), PC backup deleted with the tool, and all
temp folders removed. The launcher window was not viewed.

v1.2 adds the console save list repair (`savedata.db`) to **Restore to
PS5** (details in section 7), HDR screenshot (`.jxr`) preview on Windows, and video clip
playback in the browser. Earlier v1.1 added **Restore to PS5** on PC save backups, the fan
send check against `/data/fan_control.ini` on the PS5, safe Launch for PS4 titles (App
Dumper only; shsrv stays for PS5 `PPSA` titles), and clearer autoload test text. Restore to
PS5 now also adds the missing row for the save to the console save list (`savedata.db`)
with the real save size from the `sdimg` file. Tested on a real PS5:
save restore with PPSA21783 (the PPSA21783 save showed in the PS5 Saved Data screen after
the save-list repair, checked by the user on 2026-12-22; a second run with the row removed
added it back, 48 blocks, 3072 KiB, integrity ok; loading the save in the game then failed
with CE-107109-8: the kernel log showed libSceSaveData mount error 0x809F8071, save folder
exists but no row in the list the save service reads, because `savedata.db` was put back as
a temp file renamed over the old one. The repair now writes `savedata.db` in place and
removes the stale `savedata.db-corrupt` flag; after a PS5 restart the game mounted the save with no error, but that first backup held only the game's System Data save (settings.sav). Full retest with a new gameplay save (System, Enhanced and Auto saves, 6 files): backed up to the PC and all 6 files matched the console by size and SHA-256; deleted on the PS5 (folder gone, 0 rows for PPSA21783); restored with 3 rows added to `savedata.db` in place (integrity ok, files match); the Load list in the game showed the Enhanced and Auto saves (checked by the user on 2026-12-22), see the `savedata.db` row in section 7), fan send refused on mismatch and sent on match, PS4 launch
refused with App Dumper off and both PS4 and PS5 launches through App Dumper, shell `ok`
after each. The new buttons were not viewed in a browser.

Earlier status: **v1.0**. v1.0 adds the full Store (384 items: 92 built-in items and 292 native PS5
apps from the PS5 Homebrew Catalog), Store version checks without a GitHub token, and the
FPKG/FFPKG/exFAT conversion with safe replace (see the Store, Game Dump and v0.9 sections).
Local checks passed (Python compile, `node --check web/app.js`, Store API tests, release feed
checks with 0 GitHub API calls, Store page browser checks). The Farming Simulator 25 FPKG
was installed and started on a real PS5. Earlier status: **v0.9**. v0.9 adds 12 features in
a new section at the end of this file; the PS5 was off during that build, so a few v0.9 PS5
actions still need a real-console test, and the new v0.9 pages were not viewed in a browser.

On the real PS5 in **v1.0**: **Run full test** gave 1 warn (autoload.txt not set up yet, which is
fine when Payload Manager from WebKit Autoloader is used) and 0 fail; **Safe write test** passed
all 9 checks and `/data` had the same entries before and after. Also on the real PS5: a disc
game was dumped and copied to the PC, apps were installed from the Store, and a Farming
Simulator 25 `.pkg` was installed with the PKG Installer. The v0.9 additions below still need
a real-console run.

Earlier status: **v0.8**. The **Run full test** button on the Dashboard was run on a real PS5 (nexHEN on
firmware with FTP, ELF loader, PKG installer, shsrv, klogsrv and websrv on): 15 pass, 1 warn
(autoload.txt not set up yet), 0 fail. The Store **Check installed** and the safe app update
were also run on the real PS5: Padrino Store v1.60 (update needed) was updated to v1.73 with
staging checks, a folder swap and the old copy kept at `/data/ps5-aio-studio-backup/PPSA99059`;
the new version and the backup were verified over FTP. On the real PS5 in v0.7: the backup
list showed the Padrino v1.60 backup (9,085 files, 111 MB) in 0.6 s, the delete button removed
a test backup folder, the settings switches saved and restored, and a fake tiny app update
removed the old copy when **Keep the old app folder on the PS5** was off and kept it when on.
On the real PS5 in v0.8: the new update step refreshed the registered metadata copies
(`/user/appmeta/PPSA99059` and `/user/app/PPSA99059/sce_sys`, plus `icon0.png`) to `01.073.000`
so the app info shows v1.73; a test `.exfat` next to the Padrino folder made the Store card show
the **Two copies** warning and it went away when the test image was removed; the Settings page
was checked in a browser (all fields, both switches, services and backups card, version in the
sidebar); and **Delete all backups** in the browser removed the real Padrino v1.60 backup
(9,085 files, 111 MB); the delete now retries failed files, reconnects and reports an error if
any files remain instead of saying it was deleted. The v1.73 install, its `eboot.bin` hash and
its metadata stayed unchanged, and `/data/ps5-aio-studio-backup` was gone. Deleting a backup
file by file over FTP is slow (several minutes for thousands of files). Other features are
tested against local fake services and the read-only checks above.

## 1. Jailbreak and autoloader

- [x] **Jailbreak page** with the WebKit Autoloader (`itsPLK/ps5-webkit-autoloader` v0.9.0, firmware 3.00 to 13.60) **(v0.4)**
- [x] Download the installer ELF, check its GitHub SHA-256, keep it in the payload library, or send it straight to the ELF loader (port 9021) **(v0.4)**
- [x] Download the host tool (`.py` or `.exe`), check its SHA-256, keep it in `data/autoloader/` **(v0.4)**
- [x] Start and stop the host tool from the app (DNS 53, HTTPS 443, this PC's LAN IP); its log shows in the page **(v0.4)**
- [x] Step-by-step help for both cases: console already jailbroken, and console not jailbroken yet (set PS5 DNS to this PC, open Settings > User's Guide) **(v0.4)**
- [x] **autoload.txt builder** - read and save `/data/ps5_autoloader/autoload.txt` (`#` comments, as the real autoloader expects), pick payloads from the library or from `/data/nexHEN/payloads`, add wait lines (`!1500`), and **Start nexHEN at boot** in one press _(added after audit)_ **(v0.4)**
- [x] Copy payloads to `/data/ps5_autoloader` when missing, and refresh a copy when the library or `/data/nexHEN/payloads` version changed _(added after audit)_ **(v0.4)**
- [x] Links to other autoloaders and jailbreak projects: 1nk1 bundle, y2jb, bdjb, lua, unified, Wamphyre, WebKit Autoloader X, pinkythegawd, Relapse, wobkot **(v0.4)**
- [x] **One press "jailbreak my PS5"** (source after v1.17, 2026-12-30) - "Jailbreak my PS5 in one press" card at the top of the Jailbreak page (`#oneclick-start`, `#oneclick-stop`, `#oneclick-ip`, `#oneclick-steps`, `#oneclick-preflight`, `#oneclick-finish`, `#oneclick-note`, `#oneclick-log`), routes `GET/POST /api/autoloader/oneclick`, `ps5link/autoloader.py` `oneclick_start()`/`oneclick_status()`: starts the WebKit Autoloader host tool on this PC, shows the PC LAN IP to use as the PS5 DNS, and watches new host log lines (`data/autoloader/host.log`) after the start. `called_in` turns true when the console requests from the host (`PS5 is talking to us`, `HTTPS request received`, `User's Guide document served`, `[TLS ] handshake ok` or `[HTTP] ` lines); old lines, warnings and `handshake FAILED` lines do not count. Steps show host, DNS and User's Guide state; the page polls every 2 s while the host runs and stops when left. **Test-ready additions (2026-12-30):** `preflight` list (5 checks: host tool file, host running, ports 53 and 443 reported in the host log, PS5 address set), `ready`, and after `called_in` a cached PS5 ELF loader (9021) finish check (`console_ready`, `console_port`, `finish_message`). PC ports are read from the host log lines (`DNS on UDP 53`, `HTTPS on TCP 443`), not a TCP connect, so the check does not write a failed TLS handshake to the host log. Tests: 30 in `tests/test_autoloader_oneclick.py`, `tests/jailbreak_oneclick_ui_test.mjs`; card and preflight list viewed in a browser with a temp data folder. **Not tested** with the real host on ports 53/443 and a real PS5 DNS change - ready for the manual test below
- [x] **Autoload packages with a toggle** - one press puts nexHEN (5000 ms wait), Payload Manager, ftpsrv, shsrv, klogsrv and websrv in `/data/ps5_autoloader/autoload.txt` in load order; the on/off toggle is saved as `autoload_package` in settings and, when off, removes `autoload.txt` so the autoloader starts Payload Manager instead (payload files stay on the PS5). `GET/POST /api/autoloader/package`, block on the Jailbreak page (see the section at the end)
- [x] **Firmware detect and jailbreak picker** - `ps5link/firmware.py`, `GET /api/firmware`: reads the S/W line from the shsrv banner, then ps5-exporter. **Map updated 2026-12-27:** 1.00-5.50 UMTX + pinky fork; 6.00-6.50 Y2JB (YouTube app); 7.00-13.60 Relapse + WebKit Autoloader; 14.00-14.42 ElNino + ElKerninoStuff 0.1.5 + nexHEN v1.50+ (Kraken + AniketosHEN shown as a second way on 14.00 and 14.10); other versions no public jailbreak. The card shows the chain, kstuff, HEN and tool links. Card at the top of the Jailbreak page (see the section at the end)
- [ ] **ElNino jailbreak for firmware 14.00 to 14.42 (source added 2026-12-26, NOT TESTED)** - `ps5link/elnino.py`, routes `/api/elnino/*` and the ElNino card on the Jailbreak page (get the tools from `BreadJS/elnino` into `data/elnino`, built-in DNS 53 / HTTPS 443 host, and the public DNS `45.56.67.85` steps). Not tested on a console because the test console stays on firmware 13.40. **Needs people with a PS5 on firmware 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 or 14.42 to test and help finish this part** (real tool download from GitHub, host on ports 53 and 443, User's Guide page load, the chain on the TV, elfldr start and nexHEN v1.50 load, and the page view in a browser)
- [x] USB autoload helper (copy a `ps5_autoloader` folder to a USB drive) - **Save to** on the Jailbreak page offers **USB drive (ps5_autoloader folder)**; saves `autoload.txt` and the listed payloads to `/mnt/usbN/ps5_autoloader`, copies from the PC library, `/data/nexHEN/payloads` or `/data/ps5_autoloader`, skips same-size files and refreshes changed ones **(v1.8; real PS5 2026-12-24: usb0 showed 57.3 GB free; `autoload.txt` and `ps5-exporter.elf` saved to `/mnt/usb0/ps5_autoloader`, payload SHA-256 matched the console copy; `/data/ps5_autoloader` not created; USB test folder removed and drive back as it was)**
- [x] Send `autoload.txt` to a USB folder too, not only to internal storage **(v1.8, in the same USB autoload helper above)**

## 2. Connection and setup

- [x] Save the PS5 IP address, ports and FTP login (`data/config.json`)
- [x] Live check of the PS5 services: FTP 2121, ELF loader 9021, PKG installer 9090, shell 2323, kernel log 3232, web 8080
- [x] Separate port settings for shell server (2323) and kernel log (3232) **(v0.3)**
- [x] **Find my PS5** - scan the local network for the console by its open ports **(v0.3)**
- [x] **Setup checklist** on the Dashboard with live ticks **(v0.3)**
- [x] **Refresh the service check on a timer** (every 15 seconds while the app is open) **(v0.4)**
- [x] **Full PS5 test** on the Dashboard: services, FTP files, nexHEN settings, package installer, shell, kernel log, store updates; report with Pass / Fail / Warn / Skip and Copy **(v0.4)**
- [x] "Send hello payload" test button in the setup checklist **(source after v1.11: `POST /api/selftest/hello` and `ps5link/hello.py`; the Dashboard setup checklist has the button under the steps, off when no PS5 address is set or the ELF loader (port 9021) is off; it sends the small `hello_world.elf` sample from the PS5 Payload SDK release v0.9 (`Payload.binaries.zip`, `samples/hello_world/hello_world.elf`, 72,984 bytes, SHA-256 `ddd8713ad64c...`); no payload is kept in the repo: the archive (SHA-256 `3d8f9491...`) is downloaded once to `data/tools` and both hashes are checked; the note and toast show the send message and the last kernel log lines. Local checks: `python -m py_compile app.py ps5link/hello.py`, `node --check web/app.js`, `node tests/setup_hello_ui_test.mjs`, 7 tests in `tests/test_hello_payload.py` (no host, ELF loader off, download once and kept copy, bad archive hash, bad ELF hash, download error, bad kept copy). Live check 2026-12-25 (real PS5, temp data folder, port 8799): API `POST /api/selftest/hello` returned HTTP 200, `downloaded: true`, message `Sent hello_world.elf (71.3 KB) to the ELF loader at ...:9021. The hello sample prints one line on the console and exits by itself.`, kernel log showed the sample exit by itself (`coredump.elf calls exit() exit_value=0`, `Terminating pid=1687`) and the process count went back to 89 with no hello process left; in the browser on the Dashboard the **Send hello payload** button was on (setup checklist `7 / 7 done` with `nexHEN-PS5.elf` as the only library file), the press showed the toast `Sent hello_world.elf (71.3 KB) ...` and the note with the last kernel log lines, the button label came back, and the browser console had no messages)**
- [x] Keep more than one PS5 (for example living room, bedroom)

## 3. Payloads and processes

- [x] Local payload library in `data/payloads`: add, drop, send, download, delete
- [x] Send an ELF payload to the ELF loader (port 9021)
- [x] **Processes page** - list running processes over shsrv (port 2323) **(v0.3)**
- [x] **Stop a running payload** with a confirm step; system processes and core nexHEN payloads have no Stop button, and nexHEN services carry a warning **(v0.3; core payloads and system `.elf`/`.self` files protected in v1.9)**
- [x] **Console command** box - run any shsrv command (`ps`, `ls /data`, `df`) **(v0.3)**
- [x] **Search the payload library** **(v0.4)**
- [x] **Stop all payloads you started, in one press** (nexHEN services, core payloads and system processes stay) **(v0.4; live check 2026-12-24 failed: on nexHEN the button counted kstuff.elf, shadowmountplus.elf, nanodns.elf, pldmgr.elf and 5 system `.elf`/`.self` processes (AgcCompositor.elf, orbis_audiod.elf, mini-syscore.elf, webrtc_daemon.self, fs_cleaner.elf) as stoppable, 9 with no user payload and 10 with ps5-exporter.elf. It was not pressed. Fixed in v1.9: `ps5link/shell.py` labels each row `system`, `core`, `service` or `payload`, the server refuses protected PIDs in `POST /api/processes/stop`, the page shows **Protected** and no Stop button for system/core rows, and Stop all counts only payload rows; `tests/test_process_guard.py` (8 tests) and `node tests/process_guard_ui_test.mjs` cover the 9 real rows, the forged-button case and the Stop-all PID list. Real-PS5 recheck 2026-12-24 blocked: shsrv listens on 2323 but does not answer (kernel log `kern.ipc.maxpipekva exceeded; see tuning(7)`, `[sh] TELNET_EV_DATA: Cannot allocate memory`); a fresh standalone `shsrv-ps5.elf` v0.20 gives the same result, so a console reboot is needed. After the reboot 2026-12-24 (browser, real PS5, temp data folder): the page listed 8 of 91 rows with 5 nexHEN services, 3 **Protected** core payloads (kstuff, nanodns, pldmgr) and **Stop all my payloads** off; with `ps5-exporter.elf` started from Saved payloads the button read **Stop all my payloads (1)**, and OK stopped only that payload (toast `Stop signal sent to 1 payload(s).`, port 9100 closed, count back to 91, all nexHEN payloads and services still running; Cancel and the service warning sent nothing). Found in this pass: `kill -s 9 <pid>` hangs shsrv v0.20 (`The shell server ... did not answer in time.`, target stays, a stopped `sh` stays in the list); `kill -s KILL <pid>` works at once, so `ps5link/shell.py` now sends the signal name (`tests/test_process_guard.py`, 9 tests). Source after v1.11: the server refuses a nexHEN service PID unless the request body has an explicit boolean `"confirm": true` (the page sends it after the warning dialog) and accepts only the KILL signal (9, a real integer - not a bool, string or float) sent by name; `stop_process` needs `confirm_service is True` (`tests/test_process_guard.py`, 11 tests; `node tests/process_guard_ui_test.mjs` checks the service confirm body). Real console 2026-12-24 (temp data folder, port 8799, no kill sent): stop `shsrv.elf` (PID 189) without `confirm` and with `confirm: "true"` gave HTTP 400 `... is a nexHEN service. Send confirm: true to stop it.` and shsrv stayed running; `nanodns.elf` with `confirm: true` gave HTTP 400 protected)**
- [x] Start a saved payload from `/data/nexHEN/payloads` on the Processes page
- [x] Tags, favorites and "last sent" time in the payload library
- [x] Send a payload right after it is added (one step)

## 4. HEN settings and plugins

- [x] **nexHEN services** - read and switch services in `/data/nexHEN/config.ini` over FTP **(v0.3)**
- [x] **Payloads at startup** - read `/data/nexHEN/payloads.ini` (`.elf`, `.self`, `.bin`), tick "Start at boot", reorder; same autoload option rules as nexHEN **(v0.3; live check 2026-12-25, real PS5, temp data folder, port 8799: ticked **Start at boot** for `ps5-exporter.elf` and saved -> `payloads.ini` 320 -> 346 bytes with only `ps5-exporter.elf?autoload` added; **Restart nexHEN** -> `nexHEN Daemon` PID 1598 -> 1626, daemon log `[PASS] [Payload] Started ps5-exporter.elf pid=1627`, 90 processes, port 9100 open, `SceShellUI` 756 and the services kept their PIDs. Stopped the payload on the Processes page (`Stop signal sent to PID 1627.`, port 9100 closed, 89 processes), unticked and saved -> `payloads.ini` 319 bytes (the trailing blank line of the original file is dropped); **Restart nexHEN** again -> PID 1626 -> 1649, no `ps5-exporter` process, port 9100 closed and no start line for it in the daemon log; `SceShellUI` 756 and the services kept their PIDs. The original 320-byte file was put back with a snapshot restore)**
- [x] Apply a service change at once (restart nexHEN or reload HEN from the PC) **(source after v1.11: HEN page **Restart the running HEN** card and `POST /api/hen/restart` - `ps5link/hens.py restart()`; when nexHEN runs alone and `nexHEN-PS5.elf` is in the PC library it sends it to the ELF loader (port 9021), nexHEN's own reload path; another HEN (etaHEN, OnionHEN, or a second HEN seen next to nexHEN), no HEN, shell off and a missing file are refused; 7 HEN tests in `tests/test_features_v15.py` and `node tests/hen_restart_ui_test.mjs`. Live check 2026-12-25 (real PS5, temp data folder with `nexHEN-PS5.elf`, port 8799): **Restart nexHEN** on the HEN page opened the confirm dialog, `POST /api/hen/restart` returned HTTP 200 with the toast `Restart sent to nexHEN (nexHEN-PS5.elf, 2108872 bytes)...`, and the button label came back. After 35 s `nexHEN Daemon` PID was 1466 (was 1347; bootstrapper log: `A daemon is running (pid 1347); this load replaces it`, `nexHEN is ready, it took 0.9 seconds`); `SceShellUI` stayed at PID 756 (not reloaded) and the services kept their PIDs. After Refresh the HEN page showed nexHEN: running now, 5 of 7 services on, 5 startup payloads with none autoload, restart card Ready. Service change test 2026-12-25 (same setup, RPC server off in `config.ini`, SHA-256 `a122804b4a01...`, port 8000 closed, 90 processes): ticked **RPC server**, **Save services** -> toast `Services saved. Restart nexHEN (or reload HEN) to apply them.` and `config.ini` changed only `rpcsrv  = false` to `rpcsrv  = true` (1,919 bytes); port 8000 still closed before the restart. **Restart nexHEN** -> toast and button label as above; after 35 s `nexHEN Daemon` PID 1466 -> 1553, new `rpcsrv.elf` PID 1552, port 8000 open, 91 processes, bootstrapper log no longer skipped rpcsrv (`services.gdbsrv is off in the config; gdbsrv.elf is skipped` only; `nexHEN is ready, it took 1.0 seconds`); HEN page after Refresh showed RPC server ticked; `SceShellUI` 756 and the other service PIDs stayed (shsrv 189, websrv 98, klogsrv 97, ftpsrv 96, elfldr 94, kstuff 95, nanodns 87, pldmgr 85). Unticked **RPC server** and **Save services** -> toast shown, `config.ini` back to the original 1,920 bytes (`a122804b4a01...`, byte for byte); `rpcsrv.elf` PID 1552 and port 8000 stayed on after the save (a restart keeps running services). Stopped `rpcsrv.elf` with **Stop** on the Processes page -> service warning dialog, `Stop signal sent to PID 1552.`, port 8000 closed, 90 processes, config unchanged. **Restart nexHEN** again -> after 35 s `nexHEN Daemon` PID 1553 -> 1598, rpcsrv not running, port 8000 closed, bootstrapper log `services.rpcsrv is off in the config; rpcsrv.elf is skipped`, `nexHEN is ready, it took 1.1 seconds`, `SceShellUI` 756 and the services kept their PIDs; HEN page after Refresh showed RPC server unticked and the restart card Ready; no browser console messages; `config.ini` equal to the first copy; temp data folder and probe script removed)**
- [x] Overlay, fan and general nexHEN settings in a form **(live check 2026-12-25, real PS5, temp data folder, port 8799: saved `overlay.enable` false -> true -> `config.ini` 1920 -> 1919 bytes with exactly one line changed (`enable       = false` -> `enable       = true`), read-back showed `overlay.enable` true; **Restart nexHEN** -> `nexHEN Daemon` PID 1649 -> 1662, `SceShellUI` 756 and the services kept their PIDs, 89 processes; the overlay on the TV was not viewed. Snapshot restore put `config.ini` back to 1920 bytes (SHA-256 `a122804b4a01...`) and a restart (PID 1662 -> 1674) applied the restored file)**
- [x] Plugins manager (`plugins.ini` and `/data/nexHEN/plugins`) **(live check 2026-12-25, real PS5, temp data folder, nexHEN plugins card: added `[DEFAULT]` `/data/nexHEN/plugins/test.prx?autoload` and saved -> `plugins.ini` 386 -> 435 bytes with only that rule added, `config.ini` and `payloads.ini` unchanged; the list showed the rule with `present: false` (no `test.prx` in the folder); removed the rule and saved -> 385 bytes (the trailing blank line of the original file is dropped); snapshot restore put the original 386 bytes back (`fd8d24be2671...`). No game start and no real plugin load were tested)**
- [x] Show and edit the same settings for other HENs (etaHEN, OnionHEN) from the HEN page - **etaHEN and OnionHEN settings tabs** (`ps5link/henconfig.py`, `GET/POST /api/hen/etahen`, `GET/POST /api/hen/onionhen`, `GET /api/hen/etahen/plugins`, `GET /api/hen/onionhen/plugins`, `#hen-other-card` on the HEN page; local tests only, see the section at the end)

## 5. PKG Installer

- [x] Stream `.pkg` files over HTTP to nexHEN's package installer (port 9090)
- [x] Live queue with upload and install progress
- [x] Cancel an install and clear finished items
- [x] **Several `.pkg` files at once** - queue them all and send one by one **(v0.3)**
- [x] **Pause (waiting or installing), resume, retry and remove** queue items **(v0.3)**
- [x] **Install from a link or a `.pkg` path on the PS5** (nexHEN `/add`) **(v0.3)**
- [x] **Delete `.pkg` after install** switch (nexHEN `/toggle-delete`) **(v0.3)**
- [x] **Pick a `.pkg` from a folder list on the PS5** (for example `/data/nexHEN/pkgs` or USB) **(v0.4)**
- [x] **Free-space check on the PS5** (`df` over shsrv) next to the drop zone **(v0.4)**
- [x] **Install history** (what was installed, result, time) with a Clear button **(v0.4)**

## 6. Files

- [x] Browse folders over FTP, with quick links (`/data`, payloads, pkgs, usb0)
- [x] Upload, download, rename, delete files and folders, make a folder
- [x] **Image and text file preview** (PNG, JPG, GIF, WebP, TXT, INI, LOG, JSON, ...) **(v0.4)**
- [x] **Zip a folder before download** **(v0.4)**
- [x] **Bookmarks for favorite folders** **(v0.4)**
- [x] Multi-select and bulk delete or upload
- [x] Hex view for small binary files

## 7. Saves, screenshots and media

- [x] Save data backup and restore over FTP (encrypted files, restored to the same console) - **Restore to PS5** on the PC backup list, also after the save is deleted from the console **(v0.9, real PS5: backed up PPSA21783, deleted it from the console, restored it from the PC list)**. In v1.2 the restore also adds or fixes the row for the save in the console save list `/system_data/savedata_prospero/<user>/db/user/savedata.db`: it first copies `savedata.db` to `data/backups/savedata/<user>/ps5/`, reads the save name and the real save size from the `sdimg` file (the console file size, else the PC backup file; block count from the `sdimg` header, offset 0x38, 64 KiB blocks), adds the missing row, runs the SQLite integrity check, then writes the database over `savedata.db` in place (same file, inode unchanged, 644) and removes a stale `savedata.db-corrupt` flag. (The first version wrote a temp file and renamed it over `savedata.db`; the console's save service kept the old file, and the game mount failed with 0x809F8071 / CE-107109-8.) A new row gets 0 for the free block count and the system block count, because those are not stored in the save files; an existing row keeps its values. PS5 saves only. Local test: `python -m unittest discover -s tests -v` runs the repair with no PS5 on copies of a real console database (personal IDs replaced): a good row, a bad size, a failed integrity check (no write), a file that is not a database, a database with no owner row and a PS4 save (tests/test_savedb.py). **Real PS5 2026-12-22: the PPSA21783 save showed in the PS5 Saved Data screen after this repair (checked by the user); the row was removed again and the restore added it back (48 blocks, 3072 KiB, integrity ok, 644 root); in-place write checked by FTP: inode stayed 389, savedata.db-corrupt removed; after a PS5 restart the game launch log (klog) showed no mount error: libSceSaveData mounted FFTTICDATASYSTEM at /savedata0 and unmounted it cleanly; the game then searched for the save folders FFTTICDATA0%%, FFTTICDATAENHANCED, FFTTICDATACLASSIC, FFTTICDATASYSTEM and FFTTICDATAAUTOENHANCED, and only FFTTICDATASYSTEM exists. That save, decrypted with Garlic SaveMgr, holds only `sce_sys` (param.sfo, keystone, icon0.png) and `settings.sav` (256 B): it is the game's System Data save (SFO MAIN_TITLE "Saved Data", SUBTITLE "System Data"), not a gameplay save. The original console save list only ever had this one PPSA21783 row (deleted original row; `sqlite_sequence` 20 before the repair), and the second console user and the PS4 save list have no PPSA21783 save. So that first backup had no playable game save. Full retest 2026-12-22 with a new save made in the game: the PS5 had 3 saves (`FFTTICDATASYSTEM` 48 blocks/3072 KiB, `FFTTICDATAENHANCED` 120 blocks/7680 KiB, `FFTTICDATAAUTOENHANCED` 384 blocks/24576 KiB) and their 3 `sdimg_sce_bu_` copies (6 files, 72,351,744 bytes). Back up to PC: "Saved PPSA21783 PS5 (6 files, 69.0 MB)"; all 6 files matched the console by size and SHA-256. Deleted on the PS5 from Settings (Saved Data): the save folder was gone and `savedata.db` had 0 rows for PPSA21783 (19 rows left, integrity ok). Restore to PS5: 6 files written (folder 700, files 600, root) and 3 rows added in place (message: 3 added, 0 updated; old database kept at `data/backups/savedata/<user>/ps5/savedata-<time>-before-PPSA21783.db`), `savedata.db` 644 root, no `savedata.db-corrupt`, integrity ok (22 rows), files match the PC backup. The 3 new rows have blocks/size_kib 384/24576, 120/7680 and 48/3072 from the `sdimg` files, free_blocks and system_blocks 0, main_title = game title, sub_title empty. The user checked the game on 2026-12-22: the Load list showed the Enhanced and Auto saves; loading the Enhanced save into the game was not reported yet.**
- [x] **Screenshot and video clip viewer** - Saves & Media page reads `/user/av_contents/photo` and `/video` over FTP, with image preview, download and delete with confirm (built in v0.9; real PS5 2026-12-22: after new captures on the PS5, Saves & Media listed 2 screenshots and 1 clip from `/user/av_contents/photo` and `/video` and matched the FTP folders; download worked for the screenshot (350,575 bytes, same as the list) and the clip (16,973,824 bytes, WebM); delete from the page asked first, removed only the chosen screenshot on the PS5 and the list went to 2, while the small `.dat` and `.meta` side files stay (the earlier captures deleted on the console also left `.dat`, `.meta` and `.ext` files, which the app skips); image preview did not show because both new screenshots are HDR `.jxr` from the PS5, and the page says "JXR does not show in the browser"; the preview endpoint returns `kind: none` for `.jxr` and serves a PNG correctly; image preview of PNG and JPG screenshots was confirmed by the user with HDR off; HDR preview (v1.2): a `.jxr` file is converted on this PC with the Windows JPEG XR decoder (PowerShell/WIC) to a 1280 px JPEG in `data/cache/media`, and the thumbnail, preview and Files preview show that copy; real PS5 2026-12-22: the HDR `.jxr` still on the PS5 listed, converted to a 1280x720 JPEG (90,034 bytes, 1.46 s first time, 0.05 s cached) and its thumbnail showed in the browser next to the PNG/JPG one; video clips now play in the browser: press play on a `.webm`/`.mp4` row and the clip is copied once to `data/cache/media` (cache kept under 2 GB), then served with byte ranges for seeking; real PS5 2026-12-22: a 9.2 MB `.webm` clip (1920x1088, 44 s) played in the browser with no error; `.jxr` preview works on Windows only, other systems keep the download note)
- [x] **Installed games and apps list** on the Game Dump page (read by PS5 App Dumper over its web API) _(added after v0.4)_
- [x] **Dump a game you own and copy it to the PC** - PS5 App Dumper plus a background FTP copy with a size check _(added after v0.4)_
- [x] **Backup copy before a replacement** - old ELF payloads go to `data/backups/` on the PC; old app folders stay at `/data/ps5-aio-studio-backup/<title ID>` on the PS5 **(v0.6)**
- [x] **Copy a whole save folder to this PC with one press** - **Back up to PC** on the Saves & Media page copies the save folder to `data/saves/<user>/<platform>/<title ID>` with `ps5-aio-studio-save.json` (built in v0.9; real PS5: PPSA21783 backed up, deleted, restored and checked over FTP; PS4 saves and other users still need a real PS5 check)
- [x] USB drive helper: copy saves, screenshots, pkgs to and from a USB drive - **Copy to or from a USB drive** card on the Files page: lists mounted USB drives with free space, copies saved payloads, PC payload library, screenshots, clips, PKG packages and one save folder (user, platform, title ID) to `/mnt/usbN/ps5-aio-studio/<kind>`, and copies back to `data/usb/<usbN>/<kind>`; files are downloaded to a temp folder, uploaded and size-checked; never deletes; no file-count or size limit (v1.9 removed the old 64 MB per file, 256 MB per job and 400-file limits) **(v1.7; real PS5 2026-12-24: usb0 showed 57.3 GB free; 3 saved payloads (3.3 MB) copied to usb0 and back to the PC, SHA-256 matched on console, USB and PC; test folder removed from the USB drive; these tests ran with the old v1.7 limits)**

## 7b. Game dumps (added after v0.4)

- [x] **Game Dump page** - PS5 App Dumper v2.10 (`EchoStretch/ps5-app-dumper`), stored as the `ps5-app-dumper` Store item (Tool); the Store checks its SHA-256 and installs it _(added after v0.4)_
- [x] **Start App Dumper in one press** - downloads the ELF, copies it to `/data/nexHEN/payloads` and sends it to the ELF loader (port 9021); the page finds the dumper on ports 8081 to 8090 _(added after v0.4)_
- [x] **Access code handling** - reads `access_token` and `access_code` from the dumper's `config.ini` over FTP and unlocks by itself; otherwise asks for the 6-digit code from the PS5 screen, with **Show code on TV**; a stale token (payload restarted or code changed) is dropped and fetched again by itself _(added after v0.4)_
- [x] **Installed titles list** - icon, name, title ID, version, PS4, Disc, DLC count, Installing, Running, Dumped or Unfinished dump; a title that ShadowMountPlus serves from a dump folder shows MOUNT and cannot be dumped _(added after v0.4)_
- [x] **Dump a game** - the running title is dumped directly (`POST /api/dump`); other titles go through the dumper's queue (`POST /api/queue/start`): it starts each game, waits 30 s and dumps it; up to 64 titles; the page asks first when starting a game closes the game that is running now _(added after v0.4)_
- [x] **Destination picker** - writable USB drives and console storage with free space; **Replace existing dumps** switch, with a confirm before a finished dump is replaced _(added after v0.4)_
- [x] **Live progress** - stage, bytes, percent, speed, ETA, current file, queue item states; **Stop dump / Stop queue**, **Skip this title**, **Clear queue** _(added after v0.4)_
- [x] **Dumps on the PS5** - listed by the dumper with folder, path, title, USB or console storage, state (Finished, Dumping now, Unfinished), size, In use, On this PC; found over FTP in the default folders when the payload is off; grouped by title ID: one game row with its DLC folders (`<region>-<TITLEID>_00-<LABEL>-ac`) as sub-rows _(added after v0.4)_
- [x] **Save to PC** - one click copies the game folder and all of its finished DLC folders (grouped by title ID) to `data/dumps/<folder>` over FTP in one background job, with each `.dump-info.json` file; progress, speed, ETA, current file, folder chips, **Cancel copy**, resume (same-size files skipped), free-space check before and file-size check at the end _(added after v0.4)_
- [x] **Dumps on this PC** - grouped by game with DLC sub-rows; title, size, file count, date, info title, **Open**, **Remove** for the whole group (with confirm), and **Copy to PS5**; a **Dump** entry in the history card _(added after v0.4)_
- [x] **Copy to PS5** - copies a PC group back over FTP: game folder to `<drive>/homebrew/<folder>` (ShadowMountPlus scan folder, one folder per title ID), DLC folders to `<drive>/homebrew/ps5-app-dumper/dumps/<folder>` (out of the game scan paths); drive picker with free space from the App Dumper, or drives found over FTP; asks first when a folder is already on the PS5 (409) with **Replace folders that are already on the PS5**; resume (same-size files skipped), size check at the end, **To PS5** history entry _(added after v0.4)_
- [x] Play DLC from folder dumps on the PS5 - needs dlc_emu (`addcontN/` in the game folder, `dlc_emu.ini`, fakelib modules); **dlc_emu setup card on the Game Dump page** (`ps5link/dlcemu.py`, `GET /api/dlcemu`, `POST /api/dlcemu/prepare`, `POST /api/dlcemu/send`; local tests only, see the section at the end)
- [x] **Guides** - PS5 App Dumper (with **Open in Store**), Alembic and PS5 Backup Center; the PS5Upload guide now has the port 9120 helper steps and no duplicate entry _(added after v0.4)_
- [ ] More dump tools built in: Alembic dumps and image conversion, PS5 Backup Center transfers
- [x] Copy a dump from the PC back to a USB drive or the console - **Copy to PS5** on the Game Dump page, game plus DLC folders _(added after v0.4)_
- [x] Compare a PC dump with the copy on the PS5 file by file (hashes) - **Compare** button on each dump and a compare card with progress and **Stop** on the Game Dump page; checks path, size and SHA-256 for every file, finds the copy under the usual dump folders on `/data`, USB and extended storage over FTP; reads the PS5 file over FTP into SHA-256 on this PC (no `sha256sum` on the PS5 shell); hashes every file (no file-count or size limit since v1.9) and reads with up to 8 FTP connections at once; never writes or deletes **(v1.8; real PS5 2026-12-24: 3-file 67 B test dump all hashes matched; after changing one local file to the same size, reported `Hash differs` with both prefixes; PS5 test folder removed. Full-size compare 2026-12-24 on `PPSA19644-app0_Farming_Simulator_25` (82,778 files, 35,190,814,522 bytes / 32.8 GB): all 82,778 files and hashes matched, 0 missing, 0 extra, 0 different, 0 skipped, in 1,893 s with the temp data folder linked to the real dump; at that time the file limit was 500,000 and the hash limit was 64 GB with 8 FTP connections; v1.9 removed both limits and hashes every file (the first 1-connection run was too slow and was stopped))**
- [ ] Dump saves (needs a save helper payload; game dumps do not include saves)

## 8. Logs and diagnostics

- [x] **Live kernel log** from port 3232 with auto-reconnect **(v0.3)**
- [x] Filter lines, pause and resume the view **(v0.3)**
- [x] Save the log to a text file, and clear it **(v0.3)**
- [x] **Color warning and error lines** **(v0.4)**
- [x] Show the log result after a payload send (popup "what the console said")

## 9. Everything else for a jailbroken PS5 user

Everything a jailbroken PS5 user can do, and where the toolkit covers it today.

- [x] Get jailbroken and stay jailbroken - Jailbreak page, WebKit Autoloader host tool and installer **(v0.4)**
- [x] Run payloads at boot - autoload.txt builder, plus nexHEN startup payloads on the HEN page **(v0.4)**
- [x] Get homebrew - Store (384 items, one-click install) and Guides with catalogs (ProsperoStore, Brewology, SceneGaming, ps5-homebrew-catalog, r/ps5homebrew) **(v0.4, 22 items then)**
- [x] **Latest versions and older versions in the Store** - the page asks GitHub for the newest release file of every Store item when it opens (cached 30 minutes; **Check latest versions** asks again) and shows it on each card; **Versions** on a card lists every release with a matching file, newest first (pre-releases marked), and installs any older version on this PC or on the PS5 _(added after v0.4)_
- [x] **Store apps in the Store** - ProsperoStore, RecompStore, Ghost Launcher, JB Store, Padrino Store and Omega, one-click install; app ZIPs go to `/data/homebrew/<title ID>` over FTP **(v0.6)**
- [x] Find tools and how-to guides - Guides page, 60 links in 8 categories, search, Copy link, Open in Store **(v0.4, 5 disc-drive/disc-backup links added in v0.9)**
- [x] Install `.pkg` apps and games - PKG Installer
- [x] Manage console files - Files page (browse, upload, download, preview, zip, bookmarks)
- [x] Manage HEN services and startup payloads - HEN page
- [x] Watch the kernel log - Logs page
- [x] List and stop payloads - Processes page
- [x] **Installed games and apps list and game dumps** - Game Dump page: list titles, start and dump a game with PS5 App Dumper, copy the dump to the PC _(added after v0.4)_
- [x] **Launch any installed game from the PC without dumping or a controller** - **Launch** on the Processes page lists titles from App Dumper `/api/library` and `/user/appmeta`; it starts the title through App Dumper when it is on, and with shsrv `launch <title ID>` for PS5 titles only when App Dumper is off; PS4 titles are refused without App Dumper (added in v1.1; real PS5: The Sims 4 (CUSA09209, PS4) and ProsperoStore (PPSA99000, PS5) launched through App Dumper and the shell answered after each; real PS5 with App Dumper off on 2026-12-22: ProsperoStore (PPSA99000) launched through shsrv `launch PPSA99000`, it ran as `eboot.bin` (PID 125, AppId 200a) and was still running 90 s later, and the shell answered `ps` and `ls /data` about 10 s, 28 s and 90 s after the launch)
- [x] Linux on PS5 - `ps5-linux-loader` ELF payload is in the Store (repo `ps5-linux/ps5-linux-loader`, v2.5), the Linux on PS5 guide steps are on the Guides page and in `resources.json` (see the section at the end)
- [x] Emulators, media players and other homebrew apps - 9 more Store items: RetroArch, PSSwanStation, Crux2, PSFlyCast, OGBox, Porpoise (emulators), VLC, Emby5 (media) and WebKit Remote Loader (ELF payload); guide links stay (Brewology, ProsperoStore); see the section at the end
- [x] Homebrew store apps - ProsperoStore, RecompStore, Ghost Launcher, JB Store, Padrino Store and Omega install from the Store; Padrino Store shows its installed version and updates with a backup **(v0.6)**
- [x] Other custom apps (Itemzflow, ps5upload) - ps5upload ELF is a Store payload; Itemzflow has a guide only (its GitHub releases have no files, so no one-click install); see the section at the end
- [x] Remote loader / remote play helpers - `ps5-webkit-remote-loader` v0.3.2 ELF added to the Store (goes to `/data/nexHEN/payloads`), guide on the Guides page; see the section at the end
- [x] Game cheats - **Cheats** page: cheat library from 3 GitHub repositories, installed game versions over FTP, cheat details (**What's inside**), send to the running HEN's cheat folder, PS5 folder list with filter and **Remove** **(v1.12; see the cheats section at the end)**
- [ ] Game overlays - need a console-side helper
- [x] Streaming and cloud gaming apps (psbox) - PSBox Cloud Gaming is in the Store; **PSBox setup** guide on the Guides page and in `resources.json` (see the section at the end)
- [x] App backup and restore to USB **(v1.9 source: Files page card + `ps5link/appusb.py`, `GET /api/apps/usb`, `POST /api/apps/usb/backup`, `/restore`, `/cancel`, `GET /api/apps/usb/job`; backup copies `/data/homebrew/<title ID>` to `/mnt/usbN/ps5-aio-studio/apps/<title ID>` with an info file; restore stages to `/data/ps5-aio-studio-staging`, checks file count and bytes, moves the old app folder to `/data/ps5-aio-studio-backup/<title ID>` and swaps the restored folder in, with rollback; refuses while the app runs (when shsrv answers), refuses a folder without `eboot.bin` and `sce_sys/param.json`; job progress and Stop; 18 fake-FTP tests in `tests/test_features_v19.py`; read-only real PS5 run listed 8 installed apps; the real backup/restore job to USB passed on 2026-12-24, see the end of this file)**

## 10. Store and guides (how to get things)

- [x] One-click install to the PS5 (`/data/nexHEN/payloads`) and **Install + Run**
- [x] Download to the payload library only
- [x] Search and category chips
- [x] **SHA-256 shown after each download** - short value in the message, full hash stays on the store card with a Copy button **(v0.3)**
- [x] **Check installed** - marks items as Installed or Update on the store cards **(v0.3)**
- [x] **92 built-in catalog items and the full PS5 Homebrew Catalog**: 49 items added in v0.9 (48 trusted payloads and tools such as PrefBar, Web File Manager, Disk Space Analyzer, PatchDL, zsshd, PS4 Mount, LowLatency tools and servers, plus the FuckDLPSTeam store); Store cards now include **Catalog** category apps from prosperostore.net (292 native PS5 apps: emulators, games, game ports, media, AI tools) with direct release URL, version and SHA-256; 60-card grid with **Show more apps**; **Check installed** lists the homebrew root once instead of one FTP call per app; optional GitHub token in Settings for 5,000 release checks an hour **(v0.9, API and store load tested; no PS5 test yet)**
- [x] **41 catalog items**: nexHEN, Prospero Manager, Payload Manager, websrv, ftpsrv, elfldr, shsrv, klogsrv, gdbsrv, kstuff-ng **(v0.3)** + **webkit-autoloader, etahen-13.60, onionhen, payload-manager-x, bfpilot, nanodns, shadowmountplus** **(v0.4)** + **prosperostore, recompstore, ghost-launcher, jb-store, omega** (Store category) + **ps5-app-dumper** (Tool) + **orbit-store, blackbox, prosperostore-homebrew-page** (more stores) + **etahen (official), kstuff, kstuff-lite, ps5-linux-loader, ps5upload, launcher5, garlic-savemgr, ps5-pkg-manager, payload-manager-ng, backpork, bfplayer, cheatrunner, ps5-dump-forge, zftpd** (trusted payloads and tools) **(v0.5)** + **padrino-store** (Store app, version check and safe update) **(v0.6)**
- [x] **Add your own Store item in the app** - **Add item** on the Store page: GitHub repository, **Check releases** to pick the file, category and type, saved in `data/custom_catalog.json`; custom cards have **Edit** and **Remove** and the same version picker **(v0.5)**
- [x] **Native app ZIP install**: download, check SHA-256, unpack with zip-slip, size and file-count checks (raised to 2,000,000 files / 1 TB in v0.9), find the app folder, upload to `/data/homebrew/<title ID>` over FTP; **Install app** and **Zip only** buttons **(v0.6)**
- [x] **Safe app update**: the new folder goes to `/data/ps5-aio-studio-staging/` on the PS5, is checked (file count, `eboot.bin` size, `param.json` version), then swaps in by folder rename; the old folder stays at `/data/ps5-aio-studio-backup/<title ID>` and is put back when anything fails; refused while the app runs on the PS5 (with shsrv on) **(v0.6)**
- [x] **Padrino Store version check and update**: **Check installed** runs when the Store page opens; reads `sce_sys/param.json` on the PS5 (for example `01.060.000` = `v1.60`), compares it with the latest GitHub release, shows installed and latest versions on the card, marks **Update available** and changes the main button to **Update app**; `.exfat` image installs are found and get a note to update inside the app on the PS5 **(v0.6)**
- [x] **FTP SELF mode off on every connection**: newer `ftpsrv` unpacks fake-signed SELF files (`4f 15 3d 1d`, for example a new `eboot.bin`) in SIZE, LIST and RETR by default; the app sends the `SELF` command so files upload, download and size-check unchanged, and older servers without it are fine **(v0.6)**
- [x] **Registered app metadata refresh after a safe app update**: after the swap, copy the allowed `sce_sys` files (`param.json`, `param.sfo`, icons, `.at9`) from the new app folder to the copies the PS5 keeps in `/user/appmeta/<title ID>/` and `/user/app/<title ID>/sce_sys/`, and `icon0.png` to `/user/app/<title ID>/icon0.png`; temp file + rename per file; no `app.db` change **(v0.8)**
- [x] **Two-copy app warning**: **Check installed** collects the base folder and every matching image in `/data/homebrew` and the other homebrew roots; when more than one copy exists, the Store card shows the red **Two copies** badge with each copy path and a warning to remove one **(v0.8)**
- [x] **PS5 app backup list and delete**: **Settings > App backups on the PS5** shows each old app folder in `/data/ps5-aio-studio-backup` (title, version, path, size, files), the total size, **Refresh**, **Delete** for one app and **Delete all backups**; only one old copy per app is kept because the next update replaces it **(v0.7)**; delete retries reply errors, reconnects for another round after a dropped FTP connection, removes the empty backup root, and returns an error with the remaining file count if anything is left **(v0.8)**
- [x] **Keep old app backup switch**: **Settings > Keep the old app folder on the PS5 after an update** (on by default); when off, the old folder is still used for rollback during the swap, then removed after the update passes its checks **(v0.7)**
- [x] **Auto-update apps switch**: **Settings > Auto-update installed apps when the Store opens** (off by default, so apps that update themselves can do it); when on, after **Check installed** the Store runs the safe update for installed `app` items that have a newer version, one at a time, with progress in the Store status line and toast messages; one try per app per page load, and **Check installed** retries **(v0.7)**
- [x] **Sha256 check on store apps**: a bad hash is refused and removed; a ZIP without `eboot.bin`/`sce_sys` is refused _(added after v0.4)_
- [x] **Check the GitHub SHA-256 on every Store download**; a file that does not match is removed and not sent **(v0.4)**
- [x] **Backup copy of the old PS5 file** in `data/backups/` before the Store replaces it **(v0.4)**
- [x] **Recent installs** card on the PKG Installer page (max 60) with Clear **(v0.4)**
- [x] **Guides page** - 55 checked links in 8 categories (Jailbreak, Store, HEN, Tool, Server, Manager, Guide, App) with search, chips, Copy link and Open in Store **(v0.4)** + PS5 App Dumper (with Open in Store), Alembic, PS5 Backup Center and the PS5Upload port 9120 steps _(added after v0.4)_
- [x] Remote catalog on GitHub so new items arrive without an app update (Store and Guides) - `catalogs/store.json` and `catalogs/guides.json` in the repository; `ps5link/remotecatalog.py` fetches them with a 6-hour cache in `data/cache`, validates every item, skips ids/apps/links/repos already in the app, and never blocks the pages when offline;   **Online catalog** buttons on Store and Guides refresh now **(v1.8; checked 2026-12-24 against the real GitHub raw URLs after the push: both files returned HTTP 200; browser buttons on Store and Guides loaded 2 items each into 398 Store items and 78 Guides with no console errors; the published `PS5-AIO-Studio-v1.8.exe` loaded the same catalog in server mode)**
- [x] 30-50 checked Store items, with a way for users to submit new ones - 97 built-in Store items (5 added in v1.8: PS5 Unified Autoloader, Wamphyre Autoloader, WebKit Autoloader X, ftpsrv NG build, PS5-Tools) plus 2 in the online Store catalog file (PS5-Suite, PlayBridge); release asset names checked on the GitHub API; an online Guides entry links to GitHub issues for new item suggestions **(v1.8; real PS5 2026-12-24: PS5-Tools v1.2.0 and v1.1.0 and WebKit Autoloader X x-v1.3.2 installed from the Store, checked on the console by SHA-256 and removed (the WebKit file already on the console was the same bytes); the other 2 new items were not installed yet)**
- [x] Release notes and a download progress bar on each card
- [x] Import or share custom Store items as a file between PCs
- [x] Known checksum pinned in the catalog for files that have no GitHub digest
- [x] **Show which release version is on the PS5** for apps with `"param_version": true` in the catalog (Padrino Store); ELF files are still checked by size **(v0.6)**

## 11. Safety and trust

- [x] Local-only web server on `127.0.0.1`; no Origin header to nexHEN
- [x] Local server refuses other sites: Host check, Origin check, and an `X-Studio` header on every POST **(v0.3)**
- [x] Confirm before delete and before stopping a process
- [x] System processes have no Stop button on the Processes page; nexHEN services show a warning before Stop **(v0.3)**
- [x] Full SHA-256 shown on the store card after each download, with a Copy button **(v0.3)**
- [x] **Keep a backup copy before a replacement**: old ELF payloads go to `data/backups/` on the PC; old app folders stay at `/data/ps5-aio-studio-backup/<title ID>` on the PS5 during a safe update **(v0.6)**
- [x] **Refuse a Store file whose SHA-256 does not match the GitHub release, and remove it** **(v0.4)**
- [x] **Installer and host tool SHA-256 checked against GitHub before they are used** **(v0.4)**

## 12. Packaging and release

- [x] **Reset settings to defaults** on the Settings page **(v0.4)**
- [x] **Launcher window** (`launcher.cmd` / `launcher.py`, plus `launcher.sh`): start and stop the app, open it in the browser, start and stop the WebKit Autoloader host tool (downloads it first when needed), stop all related processes and close, with live PS5 status; also `--status`, `--start`, `--stop` and `--port` on the command line **(v0.5)**
- [x] **Launcher window restyled** to match the Web UI: dark gradient background, rounded status cards with status pills, colored action buttons with hover effects, and status checks in a background thread so the window stays responsive; the hover color stays on the button across the 2-second status refresh **(v1.0)**
- [x] **Portable and open source**: all paths are relative to the project folder, `start.sh` / `launcher.sh` for macOS and Linux, MIT `LICENSE`, `CREDITS.md` for every Store project and Guide link, and `.gitignore` keeps `data/` and caches out of git **(v0.5)**
- [x] Carry old settings forward after an update - Settings **Export settings** and **Import settings** move the settings file to another PC or after an update **(v1.6)**
- [x] **One-click Windows `.exe`**: `studio_exe.py` and `build_windows.py` build `PS5-AIO-Studio-v1.0.exe` with PyInstaller (one file, windowed, app icon `assets/ps5-aio-studio.ico`, web files and catalogs inside); launcher and server run from the same `.exe` (`--run-app`), data stays in `data` next to the `.exe`; first GitHub Release asset **(v1.0)**
- [x] Auto-open the browser and check for app updates - the browser opens at start; **Check for app updates** in Settings asks GitHub Releases **(v1.6)**
- [x] Help page inside the app **(v1.6)**
- [ ] Screenshots for the README

## 13. Later

- [ ] PS4 support (nexHEN works on PS4 too)
- [x] Cheats manager files and details - **Cheats** page **(v1.12; see the cheats section at the end)**
- [x] Live cheat toggle from the PC - **Live cheats (ps5debug-NG) card on the Cheats page** (`ps5link/debugger.py`, `ps5link/livecheats.py`, `GET /api/debugger`, `GET /api/livecheats/status`, `POST /api/livecheats/preview|apply|off`; local tests only, see the section at the end)
- [x] **XML game patches per title** - `ps5link/patches.py`, routes `/api/patches/index|context|ps5`, `POST /api/patches/send|delete`, card on the Cheats page: PS-Game-Patch (`patch1.zip`, `patches/xml_prospero`, SHA-256 checked) and VI-Patch (`src/PPSA38500.xml`); sends `<TITLE_ID>.xml` to `/data/OnionHEN/patches/xml` or `/data/user/patches/xml_prospero` (Auto picks the folder that exists, else OnionHEN), keeps a PC backup in `data/backups/patches`, checks the read-back SHA-256 and rolls back on a mismatch (see the section at the end)
- [ ] Thermals, fan and FPS overlay controls from the PC

## Test on a real PS5 before anything else

These items still need one run on the real console. With the PS5 on and the PC on the same
network, the **Run full test** button on the Dashboard checks most of them in one press.

- [x] Dashboard: **Run full test** (address, 6 services, FTP files, nexHEN settings, PKG state, shell, kernel log, store updates) **(v1.0: real PS5 run, 1 warn for autoload.txt, 0 fail)**
- [x] Dashboard: **Safe write test** (adds one small test file in its own folder under `/data`, reads it back, renames it, deletes it, removes the folder, and `/data` has the same entries as before) **(v1.0: real PS5 run, 9 pass, /data unchanged)**
- [x] Settings: Find my PS5 and Save and test **(2026-12-24: Find my PS5 scanned 506 addresses and found 1 console with all 7 ports; Save kept the same host and ports; 6/6 services on)**
- [ ] Jailbreak: download the installer and host tool, start the host tool, set the PS5 DNS, open Settings > User's Guide, and check the console jailbreaks
- [ ] Jailbreak: read and save `autoload.txt`, then reboot the PS5 and check the payloads start
- [x] Payloads: send `hello-world/hello_world.elf`, search the library, and stop all payloads **(2026-12-24: `hello_world.elf` (72,984 bytes, from `john-tornblom/ps5-payload-sdk` v0.9 `Payload.binaries.zip`, SHA-256 `ddd8713ad64c...`) sent to port 9021; the kernel log showed a coredump flow and the old sample exited by itself, process count back to 92. Library search filtered 10 rows to 1 with "garlic". Stop all payloads was NOT pressed: it counts the nexHEN payloads and system processes as stoppable (see section 3); fixed in v1.9; real-PS5 recheck 2026-12-24 blocked because shsrv listens on 2323 but does not answer: the kernel pipe memory is used up (`kern.ipc.maxpipekva exceeded; see tuning(7)`, `[sh] TELNET_EV_DATA: Cannot allocate memory`), so a console reboot is needed. One test payload (`ps5-exporter.elf`) was started and stopped in the Processes test below. On 2026-12-24 after the console reboot **Stop all my payloads** was pressed in a browser with `ps5-exporter.elf` running: it stopped only that payload (PID 535, port 9100 closed, count back to 91))**
- [x] PKG Installer: one small `.pkg` (watch upload, install, done), Browse PS5, free-space check, and the history card **(v1.0: Farming Simulator 25 `.pkg` installed on the real PS5)**
- [x] Processes: list processes with shsrv on, then stop one test payload **(2026-12-24: 92 processes listed; started `ps5-exporter.elf` from `/data/nexHEN/payloads` (PID 1726, then 1957), Monitor read exporter v0.3.2 (CPU, fan 12.8 %, 35.2 W, hottest 40 C), stopped it by PID, port 9100 closed, process count back to 92)**
- [x] HEN: read services and startup payloads, save, restart nexHEN **(2026-12-24: read worked (nexHEN only; 5 of 7 services on; 5 payload files, none autoload; options form read); Save of the same services kept `config.ini` byte for byte (SHA-256 `47770d05...`); Save of the startup payloads listed all 5 files present, and the original 320-byte file was put back byte for byte (SHA-256 `61356326...`). nexHEN was not restarted. Source after v1.11 adds **Restart nexHEN** on the HEN page (`POST /api/hen/restart`), which sends `nexHEN-PS5.elf` to the ELF loader; live check pending: on 2026-12-24 `/api/hen/detect` returned `running_ids: ["nexhen"]` and `/api/hen/restart` with no `nexHEN-PS5.elf` in the temp library returned HTTP 400 with the missing file message. The user pressed the PS5 toolbox buttons on 2026-12-24: **Restart Daemon** replaced `nexHEN Daemon` (PID 101 -> 1347) with no visible screen change (background daemon only; services and ShellUI stay), and **Reload ShellUI** gave a visible home screen reload (`SceShellUI` PID 59 -> 756); services stayed (shsrv 189, websrv 98, klogsrv 97, ftpsrv 96, elfldr 94, kstuff 95, nanodns 87, pldmgr 85). On 2026-12-25 the app server ran on port 8799 with a temp data folder and **Refresh** was pressed on the HEN page: HEN now showed nexHEN: running now; etaHEN: not seen; OnionHEN: not seen. Services matched `config.ini` exactly (ELF loader, FTP server, Kernel log server, Web server and Shell server ticked; GDB debug server and RPC server not ticked), and the 5 running service processes matched the ticked ones (elfldr 94, ftpsrv 96, klogsrv 97, websrv 98, shsrv 189; no gdbsrv or rpcsrv process). Startup payloads matched `payloads.ini` (comments only, no entries) and the payloads folder (5 files: BrowserPS5.elf 111 MB, garlic-savemgr.elf 1.8 MB, ps5-app-dumper_v2.10.elf 1.3 MB, ps5-exporter.elf 185 KB, webkit-autoloader-x-installer_v1.3.2_ps5.elf 2.3 MB; none ticked for Start at boot). The options form matched `config.ini`. The Restart nexHEN card was enabled and said Ready. No browser console messages. On 2026-12-25 the **Restart nexHEN** button was pressed on the HEN page (temp data folder on port 8799 with `nexHEN-PS5.elf` in its payloads folder, console ready): the confirm dialog showed, `POST /api/hen/restart` returned HTTP 200, the toast said `Restart sent to nexHEN (nexHEN-PS5.elf, 2108872 bytes)...`, and the button label came back to Restart nexHEN. After 35 s (same at 55 s and about 2 min): `nexHEN Daemon` PID 1347 -> 1466; bootstrapper log: `Our ELF Loader is already running (pid 94); keeping it`, `kstuff was handled by an earlier load; skipping it`, `A daemon is running (pid 1347); this load replaces it`, `nexHEN is ready, it took 0.9 seconds`; new daemon log: v1.10 build 80, IPC ports 9028 and 9030 (ShellUI on 127.0.0.1:9030), PKG 9090. `SceShellUI` stayed at PID 756 and no ShellUI reload line appeared (the new logs have an empty `shellui.txt`; the `pid 59 -> 756` reload line is in `logs/previous/daemon.txt` from the earlier toolbox press), so the home screen did not reload. Services kept the same PIDs (shsrv 189, websrv 98, klogsrv 97, ftpsrv 96, elfldr 94, kstuff 95, nanodns 87, pldmgr 85); ports 2323, 2121, 9021, 3232 and 8080 open; 89-90 processes; `/api/hen/detect` returned `running_ids: ["nexhen"]`. After Refresh the HEN page showed nexHEN: running now, 5 of 7 services on, 5 startup payloads with none autoload, and the restart card enabled and Ready; no browser console messages. So the button replaces the daemon and keeps ShellUI and the services; the page, toast and README text now say this. Temp data folder and probe script removed)**
- [x] Logs: live kernel log lines and colored warnings/errors **(2026-12-24 browser: 436 live lines; 24 WARNING lines shown in amber (rgb(255, 197, 107)) and 6 ERROR lines in the bad color; filter "WARNING" showed 27 of 473 lines; no browser console messages)**
- [x] Store: Check installed, install and SHA-256, backup in `data/backups/` **(2026-12-24: Check installed in the browser found 13 installed store items and marked PS5 App Dumper "Installed" (one API run: 368 of 399 entries without error, 10 installed, 31 GitHub timeouts). `ps5-tools.elf` v1.2.0 (10,050,848 bytes, SHA-256 `a5250afd...`) installed with the pinned hash verified and the console file matched by SHA-256, then removed. WebKit Autoloader X x-v1.3.2 installed over the same file already on the console: old copy kept in `data/backups/20261223-213157-webkit-autoloader-x-installer_v1.3.2_ps5.elf` with the same SHA-256, console file unchanged. PS5-Tools v1.1.0 (6,890,328 bytes, SHA-256 `e2777037...`) installed and removed)**
- [x] Store: install ProsperoStore (app ZIP) with ShadowMountPlus on, open it on the PS5, then Install + Run RecompStore and Omega, and install Ghost Launcher and JB Store **(v1.0: apps installed from the Store on the real PS5)**
- [x] Files: preview an image, bookmark a folder, zip a folder, download it **(2026-12-24: JPG preview returned 1,344,905 bytes with the JPEG header; text preview read `payloads.ini` (320 chars); bookmark of `/data/nexHEN/payloads` showed a chip that stayed after reload and opened the folder, then was removed; a test folder with 2 files zipped (319 bytes, both names and contents correct), single file download matched, test files and folder removed)**
- [x] Guides: search, category chips, Copy link, Open in Store, and a few links open **(2026-12-24 browser: 78 entries and 10 chips; search "dumper" showed 2 of 78; the Jailbreak chip showed 15 of 78; Copy link showed "Link copied."; Open in Store for PS5 App Dumper opened the Store with search "PS5 App Dumper" and 1 card; Check links: 78 checked, 76 OK, 1 blocked (onejailbreak.com HTTP 403), 1 broken (ps5-jb-guide.vercel.app HTTP 402))**
- [x] Game Dump: Start App Dumper (SHA-256 check, sent to 9021), and the page finds it on port 8081 **(2026-12-24: PS5 App Dumper v2.10 sent to 9021; the page found it on port 8081 with 19 titles and targets `/mnt/usb0` and `/data`; the old copy was kept in `data/backups/`; stopped by PID 2004 after the checks, port 8081 closed, process count back to 92)**
- [ ] Game Dump: access code prompt, Show code on TV, and Unlock with the code from the PS5 screen **(2026-12-24: the dumper unlocked itself from its `config.ini` token (needsCode false); Show code on TV returned ok. A typed code from the screen was not checked)**
- [x] Game Dump: dump one small running game to a USB drive, watch the progress, then Save to PC and check the sizes **(v1.0: a disc game was dumped and copied to the PC)**
- [x] Game Dump: dump a game that is not running to console storage, then a queue of two titles **(2026-12-24: Minecraft (`PPSA17221`, not running) dumped to `/data/homebrew/ps5-app-dumper/dumps/PPSA17221-app0_Minecraft`, 1,202,339,039 bytes, after App Dumper started the game and waited 30 s; then a queue of two titles `CUSA03817` Tales from the Borderlands (7,944,764,058 bytes) and `PPSA03499` New Tales from the Borderlands (48,835,632,100 bytes) dumped in order to the same `/data` folder, both done. An earlier queue try failed on the console: The Sims 4 (`CUSA09209`) launch rejected (0x80020060), then Minecraft relaunch refused (0x80a40044, required patch downloading). All three test dumps removed afterwards; timings: ~105 s for `CUSA03817`, ~15 min for `PPSA03499`)**
- [x] Game Dump: Stop dump, Cancel copy, Copy again (resume), Open folder and Remove on the PC copy **(2026-12-24: run on the real PS5 with a temp data folder and the app server (`--no-browser`, port 8799). Minecraft (`PPSA17221`) was refused by the console (`0x80a40044`), so the test used Tales from the Borderlands (`CUSA03817`). Stop dump: the queue started the game and the dump (`running/Dumping`, 7,943,239,834 bytes); `POST /api/games/abort` (Stop dump) at 315,882,327 bytes copied gave `Stopping the dump. What was copied so far stays on the PS5 as an unfinished dump.`; the job went to `aborted` / `aborted` with `Dump stopped, /data/homebrew/ps5-app-dumper/dumps is incomplete`; the queue item was `failed` with that message; the game stayed running; the unfinished folder `CUSA03817-app0_Tales_from_the_Borderlands` and its info file stayed on the PS5 (removed before the next step). Full dump of the running game (direct `mode: dump`): done in 84 s, 100 files, 7,953,267,845 bytes, info state `done`, bytes 7,944,764,058. Save to PC -> Cancel copy after 5 files / 4,806 bytes: reply `Stopping the copy...`, state `cancelled`, message `Copy cancelled. Files already saved on this PC stay; press Save to PC again to continue.`, 5 files / 4,806 bytes stayed on the PC, no `.part` files. Copy again: skipped 5 files, copied the other 95, state `done`, `verified: true`, message `Copied 100 files (7.4 GB) from 1 folder to this PC. The sizes match the files on the PS5.`, 100 files / 7,953,267,845 bytes on the PC, no `.part` files, `.dump-info.json` copied next to the folder (same JSON; CRLF line endings on Windows), history `Saved the PS5 dump Tales from the Borderlands to this PC (1 folder, 7.4 GB).`. Open folder: 200 `{ok: true}`; a Windows Explorer window opened at the temp `data/dumps` folder (seen on screen, then closed). Remove: 200 `Removed CUSA03817-app0_Tales_from_the_Borderlands from this PC.`, `pcDumps` empty, folder and info file gone. Cleanup: the game was closed (force-launch of `PPSA97024`, then its processes stopped with Payload Manager so no title runs), the test dump folder, its info file and the 2 new dump logs were removed, `log.txt` and `dumper.log` were restored to their bytes before the test (SHA-256 match), then App Dumper was started again (port 8081); before the start the console matched the snapshot (`diffs_after_clean: []`), after it only `dumper.log` has the 2 new start lines; `PPSA19644` dump info unchanged, `/mnt/usb0` and appmeta unchanged, temp data folder removed. The test used the app server API, not the page buttons)**
- [ ] Game Dump: Save to PC on a game with DLC copies the game folder and all its DLC folders in one click, with their `.dump-info.json` files **(2026-12-24: DLC part could not be run on this console. Installed DLC are listed for Borderlands 3 (`PPSA01462`, 6), Handsome Collection (`CUSA01401`, 2) and The Sims 4 (`CUSA09209`, 7), but while Borderlands 3 and Handsome Collection ran, App Dumper `POST /api/dump-dlc` answered `no DLC is mounted with this title - DLC that only unlock content are never mounted`, so no DLC dump folder could be made; The Sims 4 launch was rejected by the console (0x80020060). Save to PC itself was checked with a single game folder: Tales from the Borderlands `CUSA03817-app0_Tales_from_the_Borderlands`, 100 files, 7.4 GB, copied in 256 s with its `.dump-info.json` (398 bytes) and the sizes matched; still to verify with a real DLC folder)**
- [ ] Game Dump: Copy to PS5 puts the group back (game in `homebrew/`, DLC in `homebrew/ps5-app-dumper/dumps/`), asks before replacing folders that are still on the PS5, and the game starts from its folder with ShadowMountPlus **(2026-12-24 partial: Copy to PS5 now also asks the App Dumper to turn the game folder's plain ELF files into FSELF files (`POST /api/dumps/fself`) after the size check. Checked on the real PS5: the PS5 dump `PPSA19644-app0_Farming_Simulator_25` (made with `fself: 0`) failed to start from `/data/homebrew/...` with `lnc 0x80020008` (SELF auth), then started from that folder after FSELF (`{'converted': 4, 'skipped': 1593}`, isRunning true, `mountedFrom` that folder). A new PS4 dump of `CUSA03817` (`fself: 0`) was saved to this PC and copied to `/data/homebrew/CUSA03817-app0_Tales_from_the_Borderlands` (100 files, 7.4 GB, 285 s, sizes matched); the message said `4 files in the game folder CUSA03817-app0_Tales_from_the_Borderlands became FSELF files`, the folder on the PS5 got `decrypted/`, eboot `0xEEF51454`, dump info `fself: 1`. ShadowMountPlus mounted it from the folder (`launch mount ready`), but the launch still failed with the trophy error (`PS::sceNpTrophyVshPromote() error ret = [80551618]`, `trophyInstall() ret = 80551618`), so a PS4 folder dump still does not start on this console (FW 13.40, kstuff-ng; kstuff-lite PR #107/#108 are not released and cover 13.60 only). Copying again without Replace returned 409 with `exists: true`; with Replace it kept the same-size files (checked earlier). DLC folder placement in `homebrew/ps5-app-dumper/dumps/` was not tested because no DLC dump folder could be made. All test dumps, info files and the new dump log were removed; `/data/homebrew`, `/data/homebrew/ps5-app-dumper/dumps`, `/mnt/usb0`, `/user/app/CUSA03817` and `/system_data/priv/appmeta/CUSA03817` matched the state before the test)**
- [x] Game Dump: Copy to PS5 over FTP with the App Dumper off (drives listed, no free-space check) **(2026-12-24: run with a temp data folder and the app server (`--no-browser`, port 8799); App Dumper was stopped for the test through Payload Manager `process_kill` (shsrv still did not answer) and started again with the ELF loader (port 9021) after the test (port 8081, dump `PPSA19644-app0_Farming_Simulator_25` still `state: done`, `fself: 0`, no title running). `GET /api/games/restore/targets` returned `source: "ftp"`, `/data` and `/mnt/usb0` only (1.4 s, `freeBytes` 0, `totalBytes` 0). At first it also listed `/mnt/usb1` to `/mnt/usb7` and `/mnt/ext0`: empty mount folders with no drive (ShadowMountPlus storage showed only `/mnt/usb0` mounted), so `restore_targets_ftp` now skips empty `/mnt/usbN`/`/mnt/extN` folders (test `RestoreTargetsFtpTests`). `POST /api/games/restore` with a 64 B test dump `PPSA99999-app0_Test` to `/mnt/usb0` made no free-space check and finished `state: done`, `verified: true`, remote `/mnt/usb0/homebrew/PPSA99999-app0_Test/eboot.bin` 64 B, message `Copied 1 files (64 B) from 1 folder to the PS5. The sizes match the files on this PC. The App Dumper is off, so the game files were left as plain ELF files. Start App Dumper, then press Copy to PS5 again to turn them into FSELF files.`, history entry `To PS5` ok; no `/system_data/priv/appmeta` entry. The test folder on the USB drive and the temp data folder were removed (`/mnt/usb0/homebrew` back to `PPSA99170`). The Copy to PS5 wording was fixed too: the panel and the copy messages no longer say a game starts from its folder (PS5 game folders start from their folder after FSELF; PS4 game folders still stop with the trophy error `0x80551618` on this console). The page itself was not viewed in a browser; the check used the app server API)**
- [x] Store: Check latest versions fills the version badges, Versions lists older releases, and one older ELF installs **(2026-12-24: refresh returned tags for 399 of 399 items; the release list for the 5 new items showed older versions; PS5-Tools v1.1.0 installed from the tag, SHA-256 `e2777037...` matched on the console, then removed)**
- [x] Store: Padrino Store version check (v1.60 shown, update needed) and safe update to v1.73 on the real console, with staging check, swap, backup at `/data/ps5-aio-studio-backup/PPSA99059`, and the new version confirmed over FTP and the Store API
- [x] Settings: PS5 backup list (real Padrino v1.60 backup), Delete on a test backup folder, Delete all clears the folder, bad/missing names are refused, and the keep-backup/auto-update checkboxes save and stay after reload; fake app update on the real console removes the old copy with **Keep the old app folder** off and keeps it on
- [ ] Settings: turn **Auto-update installed apps when the Store opens** on while an app has a real newer release, and check that the Store updates it with no button press
- [x] Game Dump: a title served from a dump folder shows MOUNT, and its Dump button is off **(2026-12-24 browser: 9 MOUNT badges on the Game Dump page; those Dump buttons were disabled with the note that the title runs from `/data/homebrew/...`, `/mnt/usb0/homebrew/...` or `/mnt/shadowmnt/...` instead of its package)**
- [x] Game Dump: the confirm before starting a game that closes the running game **(2026-12-24 browser, real PS5, temp data folder, source after v1.11: with BrowserPS5 RN running, pressing **Dump** on Tales from the Borderlands showed `Starting Tales from the Borderlands closes the game that is running now (BrowserPS5 RN). The App Dumper starts each game to dump it. Continue?`; Cancel started nothing (job idle, queue inactive, BrowserPS5 RN still running). Ticking 2 titles and pressing **Dump 2 selected** showed `Starting the queue closes the game that is running now (BrowserPS5 RN)...`; Cancel started nothing. OK on Tales from the Borderlands closed BrowserPS5 RN, started Tales from the Borderlands (`running: ["CUSA03817"]`) and showed the queue card; **Stop dump** gave the toast `Stopping the dump. What was copied so far stays on the PS5 as an unfinished dump.`, job `aborted` and the queue item `failed` (`Dump stopped, /data/homebrew/ps5-app-dumper/dumps is incomplete`); **Clear queue** emptied the queue; Refresh showed the unfinished dump with Save to PC off. The JS `confirm` dialog was answered by a page-level override (the browser tool cannot press OK or Cancel in a JS dialog). The test dump, info file and new dump log were removed, `log.txt` and `dumper.log` were restored to their earlier bytes, then App Dumper was started again (only its 2 start lines are new in `dumper.log`); no title runs and `/data/homebrew`, `/data/nexHEN/payloads`, `/mnt/usb0/homebrew` and appmeta match the state before the test; the temp data folder and test scripts were removed)**
- [x] Game Dump: dumps found over FTP when the App Dumper payload is off **(2026-12-24: with the payload off, `/api/games` listed `PPSA19644-app0_Farming_Simulator_25`, state done, `/data`, title Farming Simulator 25)**

## v0.9 features (built, need a real PS5 test)

Safe rules kept: no change to `/system_data/priv/mms/app.db`; no ShadowMount `/api/v1/games/uninstall`;
deletes and restores always ask first; fan and monitor only touch `/data/fan_control.ini` and read
port 9100.

- [x] **Save data backup and restore**: Saves & Media page lists PS5 and PS4 saves from `/user/home/<user>/savedata_prospero` and `savedata` over FTP; Back up to PC copies to `data/saves/<user>/<platform>/<title ID>` with `ps5-aio-studio-save.json`; Restore first copies the current console save to `data/backups/saves`, then writes the backup back to the PS5; progress, Stop, Files list and Delete; Garlic SaveMgr link (port 8082) and Start button **(v0.9, real PS5: PPSA21783 backed up to the PC, deleted from the console and restored from the PC backups list; files and sizes checked over FTP, permissions set to 700/600; the new Restore to PS5 button was not viewed in a browser yet)**. In v1.2 the restore also repairs the console save list (`savedata.db`): PC copy first in `data/backups/savedata`, real save size from the `sdimg` file, SQLite integrity check, in-place write with 644 **(real PS5 2026-12-22: PPSA21783 showed in the PS5 Saved Data screen after the repair, checked by the user; loading it in the game failed with CE-107109-8 and kernel log error 0x809F8071 because the database was renamed over the open file; the repair now writes the database in place and removes `savedata.db-corrupt`; after a PS5 restart the game mounted the save with no error (log above), but that first backup held only the System Data save (`settings.sav`), not a gameplay save. Full retest 2026-12-22 with a new save made in the game (3 saves, 6 files): backup to PC matched the console by size and SHA-256; deleted on the PS5 (folder gone, 0 rows for PPSA21783); restore wrote 6 files and added 3 rows in place (`savedata.db` integrity ok, 22 rows, files match the PC backup); the Load list in the game showed the Enhanced and Auto saves (checked by the user); loading the Enhanced save into the game was not reported yet)**
- [x] **Live console monitor**: Monitor page reads `ps5-exporter` on port 9100 (temperatures, fan duty, CPU load and clock, power, FPS, uptime, game, memory, storage, console info), refreshes every 4 s, Start ps5-exporter on PS5 button; fan presets and custom 30 to 90 C target write `/data/fan_control.ini` via FTP; Send fan payload installs and runs PS5 Fan Control only when the target set in the app is the same as `/data/fan_control.ini` on the PS5 now **(v0.9, real PS5: 65 C in the app vs 70 C on the PS5 was blocked with no payload sent; 70 C vs 70 C sent PS5 Fan Control v0.3 and the config stayed 70 C on; test payload stopped and removed afterwards)**
- [x] **Resumable uploads and archive unpacking**: Files uploads in 4 MB chunks with queue, progress, Cancel, Retry from the saved `.part` file; server `upload_resume` skips same-size files, tries `APPE` and falls back to full `STOR`; Unpack archive switch sends `.zip`/`.7z`/`.rar` (7-Zip/unrar) to a folder on the PS5; extract button for archives on the PS5 **(v0.9, needs real-console test)**
- [x] **Network sources**: PKG Installer streams a `.pkg` from an `http(s)` link or network path to nexHEN; Store installs a PS5 app `.zip` from a link or network path with the same staging checks and safe update **(v0.9, real PS5: Store app ZIP from a GitHub link installed BlackBox PPSA11453 (62 MB, 100 files) to `/data/homebrew/PPSA11453`; removed after the test; PKG from a link still needs a test)**
- [x] **Smarter game dump**: DLC-only dump of the running game (`only=dlc`, labels from `/api/library` addcont); Disc out notice; On PC badge for titles in `data/dumps` **(v0.9, real PS5: tried on Borderlands 3 and The Sims 4; the console had no DLC mounted, so App Dumper refused with "no DLC is mounted with this title"; DLC-only dump still needs a console with mounted DLC; Disc out and On PC not yet tested)**
- [x] **App, payload and HEN updates**: Dashboard updates card lists newer releases for installed PS5 store items and PC library files, Update / Update all re-check before installing; Settings switch to check when the app opens **(v0.9, needs real-console test)**
- [x] **Payload repositories**: 66 built-in repos in `payload_repos.json`, custom repos in `data/custom_repos.json`; release list, Download to library with SHA-256 check and old-file backup **(v0.9, repo reads tested; download needs a test)**
- [x] **Full Store catalog**: 292 native PS5 apps from the PS5 Homebrew Catalog (prosperostore.net) appear in the Store with a **Catalog** badge, category chips (Emulator, Game, Game port, Media, AI), direct install from the catalog artifact URL with SHA-256 check, and installed-version compare for update badges; remote catalog is cached in `data/cache/ps5_catalog.json` for 6 hours **(v0.9, local API tested; no PS5 install test yet)**
- [x] **Store version checks without a GitHub token**: **Check latest versions**, the card version badges and **Check installed** use fresh saved GitHub API results, then the GitHub release feed (`releases.atom`, no API limit) cached in `data/cache/release_feeds.json` for 30 minutes, then stale saved results, and call the GitHub API only as a last resort; ELF files without a saved file name are matched by the catalog file pattern; the Dashboard refresh refreshes feeds only. GitHub API requests are still used for installs and **Versions** lists **(v0.9, local test: 384 of 384 checked, 0 API calls, refresh 7.2 s, cached 0.5 s; Check installed needs a real PS5 test)**
- [x] **File manager upgrades**: Select all, Delete selected, Copy to, Move to (system paths protected), folder size, Eject USB drive (`sync` + `umount` on `usb0`-`usb7`, only when mounted and not used by a process), unpack archive **(v0.9, needs real-console test)**
- [x] **Kernel log tools**: Debug view filter, Save writes `data/logs/klog-<time>.txt` and downloads it, Debug snapshot writes kernel log + `ps` + `df` to `data/logs/debug-<time>.txt` **(v0.9, needs real-console test)**
- [x] **Dump health check**: checks `data/dumps` folders, zero-byte files, `eboot.bin`, `sce_sys/param.json`, dump-info bytes, duplicate same-size files (SHA-256) and wasted space; Open Dump Forge button for exFAT/FFPKG conversion **(v0.9, local run tested)**
- [x] **FPKG conversion with progress**: "Convert a PC dump to FPKG" card on the Game Dump page builds `.pkg` (FPKG), `.ffpkg` or `.exfat` in `data/dumps` with the PS5 Dump Forge CLI (`data/tools`, downloaded from GitHub on first use, SHA-256 checked); live stage, percentage, size, speed, ETA, Stop removes the unfinished output; existing output needs confirm **(v0.9, local run tested)**
- [x] **Launch installed titles**: Processes page lists titles from App Dumper `/api/library` and `/user/appmeta` over FTP; Launch starts the title through App Dumper (`/api/launch`, `force=1`) when it is on, and with shsrv `launch <title ID>` for PS5 titles only when App Dumper is off; PS4 titles are refused without App Dumper because shsrv can stop answering after a PS4 launch **(v0.9, real PS5: The Sims 4 (CUSA09209, PS4) and ProsperoStore (PPSA99000, PS5) launched through App Dumper, and shell commands worked after each; with App Dumper off, a PS4 launch is refused and shsrv is not contacted; earlier, a PS4 title sent through shsrv hung the shell server; 2026-12-22 with App Dumper off: shsrv `launch PPSA99000` started ProsperoStore and the shell kept answering; the Launch list shows Running only from App Dumper when it is on, and a running title also shows in the Processes list while App Dumper is off)**
- [x] **Screenshots and clips**: Saves & Media page reads `/user/av_contents/photo` and `/video`, image preview, download and delete on the PS5 with confirm **(v0.9, real PS5 2026-12-22: the capture folders hold each saved capture as `<timestamp>.<ext>` with `.dat`, `.meta` and `.ext` side files, and the app skips the side files; with all captures deleted on the console only the side files and the `/user/av_contents/thumbnails` copies were left, and the page listed 0 captures as it should; after new captures: list, download and delete from the page worked (2 screenshots and 1 clip listed, sizes matched, only the chosen screenshot was deleted); image preview did not show because the screenshots are HDR `.jxr`; PNG/JPG thumbnails show natively; after v1.1 HDR (`.jxr`) previews show too: the app converts the `.jxr` to a 1280 px JPEG in `data/cache/media` (PowerShell/WIC, Windows only) and the thumbnail/preview uses that copy, and video clips play in the browser from a copy in `data/cache/media` served with byte ranges; real PS5 2026-12-22: the HDR screenshot still on the PS5 showed as a converted thumbnail, and a 9.2 MB `.webm` clip (1920x1088, 44 s) played in the browser)**

## Disc backups and the disc drive (v0.9)

Checked facts (public sources, December 2026):

- Game discs work offline once the drive is paired. Original PS5 Disc Edition (CFI-1xxx) has a built-in drive paired at the factory and never loses it. PS5 Slim / PS5 Pro with a detachable drive needs one online pairing during setup (internet + newest firmware); after pairing it reads discs offline. A factory reset or OS reinstall can remove the pairing on a manually paired Slim/Pro.
- There is no offline pairing or re-pairing tool for a jailbroken PS5 today. `ddd_pair_dump` (earthonion) only reads the pairing state and saves the pairing handshake data to `/data`; it cannot write pairing back. Do not factory reset or reinstall firmware on a paired Slim/Pro to avoid losing the pairing.
- etaHEN Toolbox "Blu-Ray (license) Activation" turns on the movie Blu-ray/DVD license for offline movie playback. It does not pair the drive and is not needed for game discs.
- A disc game is dumped from its installed copy with PS5 App Dumper: insert the disc, let the install finish, start the game, then Dump. The dumper queue recognises disc titles and waits for disc swaps; PS4 game discs can also be dumped on a PS5.

Built in PS5-AIO-Studio (needs a real-console test):

- [x] **"Back up a game disc" card on the Game Dump page**: four steps from disc to PC, disc drive offline notes, and a live line from the App Dumper that lists disc titles, which disc is in the drive and which titles wait for a disc; warns when a disc is in but the drive does not read it **(v0.9, UI not yet viewed in a browser)**
- [x] **Guides entries**: PS5 game backups guide (Alex), PS5 disc drive pairing explained (Alex), Check PS5 disc drive pairing status (ONE Jailbreak), ddd_pair_dump (earthonion), Set up a PS5 disc drive (Sony support) **(v0.9)**

## Companion services, Store integrity and queues (v1.4)

Built in v1.4 (real PS5 run and browser view on 2026-12-23; what is still to run is listed at the end of this section):

- [x] **Services page** - probes the known companion ports in parallel (ShadowMountPlus 10101, Elf Arsenal 6969, Payload Manager 8084, ezRemote Server 6701, PS5-Suite 17382, Web file manager 8888, Y2JB payload API 47291, Garlic SaveMgr 8082, ps5-exporter 9100), shows On/Off and a version, and opens each service page in a new tab with a note that these APIs have no login. Reads shsrv `ps` to list the running HEN (nexHEN, etaHEN, OnionHEN), kstuff build (kstuff, kstuff-lite, kstuff-ng) and tools **(local test: fake ShadowMountPlus server; real PS5 2026-12-23: ShadowMountPlus 1.7beta12 and Payload Manager 8084 shown on, the other 7 ports off, running payload badges from shsrv `ps`; test pass: 5 services shown On (ShadowMountPlus, Payload Manager, Web file manager 8888, Garlic SaveMgr 8082, ps5-exporter 9100), the GarlicMgr Open link opened its page, and the three test payloads were stopped after; Elf Arsenal 6969 was checked in a one-stack boot (port open, page Elf-Arsenal+); ezRemote Server 6701 and PS5-Suite 17382 were not started; Y2JB payload API 47291 is coded and unit tested but not run because the console does not run Y2JB - see the notes below)**
- [x] **ShadowMountPlus API v1 panel** - `POST /api/v1/version`, `/games`, `/images`, `/storage`, `/settings`, `/scan`, `/games/mount`, `/games/unmount`, `/debug-log`; shows managed games with Mounted/Source badges, Mount/Unmount buttons for folder and image sources (PKG entries show "Installed PKG"), storage capacity, scan paths and fakelib mode. No uninstall or delete call is made **(local test against a fake API; real PS5 2026-12-23: overview read 17 games, 1 image, 8 storage rows, fakelib/scan/LAN settings; Mount and Unmount of Ghost Launcher PPSA99490 (folder) worked and the game went back to unmounted; Scan games returned ok and mounted nothing; debug log read 5017 chars; no uninstall or delete call was sent)**
- [x] **nanoDNS editor** - reads and writes `/data/nanodns/nanodns.ini` over FTP, copies the old file to `data/backups/nanodns/<stamp>-nanodns.ini` first, shows the count of overrides/exceptions, upstreams, bind and quiet, and shows the tail of `/data/nanodns/nanodns.log`; writes defaults when the file is missing; refuses text with no `[section]` header or over 128 KB **(local test with fake FTP; real PS5 2026-12-23: read the file (8 override rules, 6 exceptions, 3 upstreams) and log (31 lines); Save with the same text returned ok, the file SHA-256 stayed the same, the log stayed the same, and the backup in data/backups/nanodns matched the old file; applying a changed file and restarting nanoDNS were not run)**
- [x] **HEN plugins card** - lists `/data/etaHEN/plugins` and `/data/etaHEN/game_plugins/<TITLEID>` over FTP, removes one file or folder with confirm, and only accepts paths inside those two folders **(local test: list file + game folder, delete file and folder, unsafe and root paths refused; real PS5 2026-12-23: no /data/etaHEN folder existed; a test plugin file was made in /data/etaHEN/plugins, listed, removed with the API, and the empty test folders were removed)**
- [x] **Store beta switch** - `store_betas` setting (Settings and Store toolbar) makes the latest version and **Check latest versions** pick pre-release files; a project with only a pre-release still works with the switch off; the **Versions** list marks the file the Store picks now **(local test: pick_latest, pick_latest_tag and latest_release with stable + pre-release records; real PS5 2026-12-23: the Store toolbar switch changed the WebKit Autoloader card from Latest v0.9.0 to Latest v0.9.1-pre-8736bec and back, and the Settings switch saved; test pass: with beta on, WebKit Autoloader installed v0.9.1-pre-8736bec to /data/nexHEN/payloads/webkit-autoloader-installer_v0.9.1-pre-8736bec.elf (1,819,904 bytes, SHA-256 matched on the PS5, history recorded), then the file was deleted and beta set back off)**
- [x] **Store SHA-256 and rollback** - **Versions** shows the SHA-256 of each release file with Copy; each successful ELF install on the PS5 records the tag, file name and the old copy saved in `data/backups` in `data/store_installs.json` (4 newest per item); **Put this copy back** uploads the old copy to the item's PS5 folder and copies the current PS5 file to `data/backups` first; app items point to Settings app backups and **Versions** instead **(local test: install history keeps 4 newest per item; rollback with no old copy returns 404; rollback now needs a matching install-history record and accepts the old copy only when that record lists it; real PS5 2026-12-23: Versions showed the SHA-256 and Copy; rollback without a history record returned 404; test pass: BFpilot v0.5.0 installed (SHA matched), then v0.5.1 (SHA matched; old v0.5.0 copy kept in data/backups and its SHA matched), rollback from the API and from the Versions **Put this copy back** button put v0.5.0 back byte for byte and kept the replaced v0.5.1 copy, and a second rollback returned to v0.5.1; the test bfpilot.elf was deleted after. Fixed in this pass: rollback messages and the old-copy list used the new tag for the old copy; history now stores `backup_tag` and shows it)**
- [x] **PKG queue check** - **Queue check** on the PKG Installer reads nexHEN `/state` and warns on duplicate active names and on a patch/update or DLC queued before its base game when ShadowMountPlus `/api/v1/packages` gives package kinds for `/data/nexHEN/pkgs`; tells the user when the order could not be checked **(local test with fake queue and fake ShadowMountPlus: patch-before-base warning, base-first pass, duplicate warning, no-ShadowMount note; real PS5 2026-12-23: Queue check read ShadowMountPlus package kinds for /data/nexHEN/pkgs and reported 1 active test package (order checked, kind empty); the test package then failed to start as expected, and the queue item and the file on the PS5 were removed; test pass: a paused test package was listed in the browser Queue check and the result box cleared when the queue went empty, and ShadowMountPlus reported the existing Farming Simulator 25 package as kind base, title PPSA19644, installed; the real patch/DLC case is coded and unit tested but was not run on a console, so it is assumed good for now)**
- [x] **Console profiles** - up to 12 named PS5 addresses saved in `data/config.json`; Add profile, Use (changes the PS5 address), Remove; empty address field uses the PS5 address from the form **(offline API test: add and switch worked; real PS5 2026-12-23 browser view: two profiles added, **Use** on a second test address changed the host and sidebar to Offline at that address, **Use** on the console profile changed the host back and the console showed Online again, then both test profiles were removed and the list was empty)**
- [x] **Guides additions** - Y2JB Autoloader guide, Y2JB Installer, Elf Arsenal, Kraken Mount, PS5-Suite, PS5 Nexus Manager, PS5-Tools, ezRemote Server, ezRemote Client, Web file manager, nanoDNS Encore (13.60), AnchorPS5, PlayBridge, Brewology what is new; credits added in `CREDITS.md` **(resources.json parsed ok; real PS5 2026-12-23 browser view: 76 of 76 entries shown, new guides present)**
- [x] Real PS5 read-only check (2026-12-23) and browser view: Services showed ShadowMountPlus 1.7beta12 (17 games, 0 mounted, 1 image, storage list, debug log 5017 chars) and Payload Manager 8084 on; the other ports (Elf Arsenal, ezRemote, PS5-Suite, web files, Y2JB, Garlic, ps5-exporter) were off as expected; running payload badges came from shsrv `ps` (nexHEN, kstuff, ShadowMountPlus, nanoDNS, Payload Manager, shsrv/websrv/klogsrv/ftpsrv/elfldr); nanoDNS read the file (8 overrides, 6 exceptions, log 31 lines); HEN plugins returned "folder not found"; PKG Queue check passed with an empty queue; Store beta switch changed the WebKit Autoloader badge from Latest v0.9.0 to Latest v0.9.1-pre-8736bec and back; Versions showed SHA-256 and Copy; Settings beta switch saved, and a console profile was added and removed; Guides showed 76 of 76 entries; browser console had no errors. Fixed during this run: the GitHub Atom feed could show a pre-release as Latest with beta off; `latest_release_light` now reads the release list when the feed tag looks like a pre-release, and `tests/test_services.py` covers it
- [x] Real PS5 state-changing check (2026-12-23), put back as before: mount + unmount Ghost Launcher folder PPSA99490 (mounted_count 1 then 0), Scan games (started; 17 games, 0 mounted after 3 s), nanoDNS Save of the unchanged file (identical SHA-256, backup matched, log unchanged), test plugin file created in /data/etaHEN/plugins, listed and removed, then /data/etaHEN removed, PKG Queue check with a test package (uploaded studio-queue-test.pkg; preflight active 1, kind empty, order checked; the item went to error "Install failed to start"; item removed and file deleted). Final state: 17 games, 0 mounted, queue empty, /data/nexHEN/pkgs holds only the original package, no /data/etaHEN. After the review fixes: rollback without a history record returned 404, preflight still checked kinds with ShadowMountPlus, and the Services API returned the trimmed fields
- [x] Real PS5 full test pass (2026-12-23, temp data folder, console put back as before): **Run full test** 15 pass / 1 warn (autoload.txt, expected) / 0 fail; **safe write test** 9 pass / 0 fail; `ps5-exporter.elf` sent from the app (port 9100 up, probe HTTP 200, Monitor showed ps5_info and fan target 70); `garlic-savemgr.elf` sent (port 8082 up, page GarlicMgr v2.0.8); Web file manager installed and run from the Store (v1.18, verified, SHA-256 256cea35..., installed as web-file-mgr-v1.18.elf, port 8888 up, probe HTTP 200); Services showed 5 On and the GarlicMgr Open link opened its page; PKG Queue check in the browser listed a paused test package and the result box cleared when the queue went empty; console profiles Use switched hosts and back; Store beta install of WebKit Autoloader v0.9.1-pre-8736bec; BFpilot rollback v0.5.0 -> v0.5.1 -> v0.5.0 -> v0.5.1 with byte-for-byte SHA checks (API and browser button). Cleanup: stopped PIDs 142/143/151 (ports 9100/8082/8888 closed, no test processes left), deleted web-file-mgr-v1.18.elf, bfpilot.elf and the beta installer ELF; final state 92 processes, 17 games with 0 mounted, queue empty, /data/nexHEN/payloads holds only the original 3 ELFs, /data/nexHEN/pkgs only the original package, no /data/etaHEN; the user's real data/ folder was not changed
- [x] Elf Arsenal one-stack test (2026-12-23, test PS5): Payload Manager autoload was backed up and set to `local/elf-arsenal` only (`elf-arsenal.elf` v1.6.23, 4,937,952 bytes, SHA-256 matched on the PS5). After a reboot and WebKit Autoloader: port 6969 HTTP 200, page Elf-Arsenal+ (28 games and stats loaded), Garlic SaveMgr 8082, FTP 2121 and Payload Manager 8084 on; shsrv 2323, ShadowMountPlus 10101, Web file manager 8888 and ps5-exporter 9100 off (no nexHEN). The Garlic Worker prompt was left off with Cancel. Cleanup: original `/data/pldmgr/autoload.txt` and `pldmgr_config.txt` restored byte for byte, local slot `/data/pldmgr/payloads/local/elf-arsenal` and `/data/elf-arsenal` removed, runtime files `dpi.port`, `garlic-savemgr.instance.lock` and `soundscopeps5_lapy_jb.lock` removed, test ELFs removed from the PC backup; ready for a reboot back to nexHEN
- [x] **Warning for users: do not load anything with Elf Arsenal.** Elf Arsenal is all-in-one: it bundles its own kstuff-lite, ShadowMountPlus, nanoDNS, FTP, klog, Garlic SaveMgr and web server on 6969. Do not load it beside nexHEN, kstuff, ShadowMountPlus, nanoDNS or other payloads, and do not put it in an autoload list with them. Use one stack at a time. Two stacks can duplicate ports and kernel patches, and can crash the console. (The same warning is in its Guides entry and on the Services page.)
- [ ] Still to run on a real PS5: ezRemote Server 6701 and PS5-Suite 17382 were not started (not in the built-in Store or payload lists; no side binary was downloaded). Web file manager 8888, Garlic SaveMgr 8082 and ps5-exporter 9100 were started and checked in the full test pass and stopped after
- [x] Assumed good for now - **coded and unit tested, not tested on a real console**: PKG Queue check with a real patch or DLC queued before its base (needs real patch and base package files; the test pass checked that ShadowMountPlus reports the existing base package kind), and the Y2JB payload API 47291 probe and Open link (the console does not run Y2JB)
- [ ] Y2JB PC setup helper (download0.dat by firmware/region, fake PSN sign-in, YouTube update blocking in `appinfo.db`) - guides added in v1.4; the automated flow still needs a helper ELF/PC tool
- [x] Cheats manager repo choice - the Cheats page joins the etaHEN, GoldHEN and OnionHEN lists and sends to nexHEN, etaHEN or OnionHEN **(v1.12; see the cheats section at the end)**
- [x] Trophy read/backup (live unlock is high risk) - **Trophies (read and backup)** card on Saves & Media (`ps5link/trophies.py`; read-only on the PS5; live unlock is not planned)
- [ ] Network sources beyond FTP (SMB/NFS/WebDAV in the Files page), ezRemote detect only
- [x] Live telemetry extras (Prometheus scrape, playtime/trophy history) - **Telemetry history** and **Playtime tracker** cards on Monitor (`ps5link/telemetry.py`, `ps5link/playtime.py`, Prometheus text at `/metrics`)

## Payload, HEN and Files additions (v1.5, live-tested on nexHEN)

Live test passed on a real nexHEN console (49 checks). The test saved startup payloads, options and plugins through the app, then restored `config.ini`, `payloads.ini` and `plugins.ini` byte for byte from backups. It also uploaded and sent `ps5-exporter.elf` (port 9100 opened, process stopped by PID), started the saved `/data/nexHEN/payloads/ps5-exporter.elf` copy, and refused a path-traversal name. The payload folder stayed unchanged (3 original files), port 9100 closed, and nexHEN stayed running. The Payloads, Processes, HEN and Files pages were checked in the browser preview with no console errors.

Writes are blocked while etaHEN or OnionHEN runs. The startup payload save was guarded after the first live pass and checked with a unit test.

- [x] Payload library notes: tags, favorite and last sent, saved on the PC in `data/payload_meta.json`; search also matches tags
- [x] **Send after adding** checkbox in the Payloads page: upload a payload and send it to the ELF loader (port 9021) in one step
- [x] **Saved payloads on the PS5** card on the Processes page: lists `/data/nexHEN/payloads` over FTP and starts one file by sending it to the ELF loader. It does not edit `payloads.ini`
- [x] **HEN auto-detect** on the HEN page: reads shsrv `ps` and the nexHEN, etaHEN and OnionHEN config paths; shows which HEN runs now. Saving nexHEN settings is blocked while etaHEN or OnionHEN runs. Tabs for etaHEN and OnionHEN are placeholders until their settings forms are built
- [x] **nexHEN overlay, fan and general settings form**: reads and writes `config.ini` sections `[overlay]`, `[overlay.temperatures]`, `[overlay.position]`, `[overlay.layout]`, `[general]` and `[general.home_screen]`, based on nexHEN's configuration docs; keeps comments and unknown keys
- [x] **nexHEN plugin manager**: reads and writes `/data/nexHEN/plugins.ini` (`[DEFAULT]` and title ID sections with `?autoload`) and lists plugin files in `/data/nexHEN/plugins`
- [x] **Files hex view**: shows offset, hex bytes and ASCII for the first 4 KB of a file up to 2 MB
- [x] Live test on nexHEN with backup and restore: 49 checks passed; `config.ini`, `payloads.ini` and `plugins.ini` restored byte for byte; test payload processes stopped; port 9100 closed; payload folder unchanged; new pages viewed in the browser preview with no console errors

## Store custom items, release notes and checksum checks (v1.5, PC-side only)

- [x] **Export custom** and **Import custom** on the Store page: JSON file with validation on import; replace or skip items with the same id; built-in ids stay protected
- [x] **Share** on a custom Store card copies that item as JSON
- [x] Release notes shown in **Versions** (first 4,000 characters of the GitHub release body)
- [x] Store install shows a progress bar while a download or install runs
- [x] Catalog cards show the pinned SHA-256, or that none is listed. If a release lists a SHA-256 and the download does not match, the file is deleted and nothing is installed
- [x] Checked in the browser preview with no console errors: Export/Import buttons, Share on a custom card copies the JSON, release notes open under Versions, Catalog card shows the pinned SHA-256, and the install progress bar renders with its animation. Import and export endpoints were also checked with API calls; the file picker itself was not driven
- [x] Safety fix: the downloaded temp file's SHA-256 is checked before the local copy is replaced; a mismatch keeps the old copy and removes the temp file
- [x] Safety fix: Store card buttons stay disabled while an install is busy, and a second click cannot start a second install; unit tests cover both fixes

## Guides pins and link check (v1.5, PC-side only)

- [x] **Pinned** chip and star button on guide cards, saved on this PC in `data/guide_meta.json`; pinned guides sort first
- [x] **Check links** button on the Guides page: asks each guide link for a response from this PC with a small range request; shows Link OK, Link blocked or Link broken on each card
- [x] Tests for guide pins and link checks
- [x] Checked in the browser preview with no console errors: Guides page shows the Pinned chip and Check links button; pinning a guide wrote `guide_meta.json` in the temp data folder, the Pinned filter showed 1 of 76 entries, and the pinned card stayed first with the star on
- [x] Full **Check links** run in the browser on temp data (2026-12-23, no console): all 76 links were checked in about 2 to 3 s; the API returned 76 results with counts 74 OK, 1 blocked, 1 broken; the page showed 74 Link OK badges, 1 Link blocked badge (onejailbreak.com, HTTP 403, the site refused the check) and 1 Link broken badge (the Y2JB Autoloader guide on ps5-jb-guide.vercel.app, HTTP 402, Vercel says DEPLOYMENT_DISABLED); the info line and toast showed the same counts, the Check links button stayed disabled with a second click ignored while the check ran, and the browser console had no errors. Timeout check: a link that never answers is marked Link broken with "timed out" after the time limit (tested with a local silent socket: 2.1 s with a 2 s limit, and 4 silent links finished together in 2.0 s). Fixed in this run: a site that sent a malformed HTTP status line made the whole check fail with an error; that link is now shown as Link broken and the other links still finish. Unit tests now 56 pass

## Rename to PS5-AIO-Studio and v1.6 additions (PC-side only, live test still to run)

v1.6 renames the project from Prospero Studio to **PS5-AIO-Studio** and adds safe PC-side
features that do not need a HEN switch or a console reboot.

- [x] Full rename: app name and window title, launcher text, web page, icon file
  (`assets/ps5-aio-studio.ico`), exe name (`PS5-AIO-Studio-v<version>.exe`), `User-Agent`
  (`PS5AIOStudio/`), data folder `%LOCALAPPDATA%\PS5-AIO-Studio\data`, environment variables
  `PS5_AIO_STUDIO_DATA` and `PS5_AIO_STUDIO_PORT`, save metadata name
  `ps5-aio-studio-save.json`, custom Store export file name, localStorage bookmark key,
  PS5 app staging and backup roots (`/data/ps5-aio-studio-staging`,
  `/data/ps5-aio-studio-backup`), and the GitHub repository (`natdog400/PS5-AIO-Studio`)
- [x] Compatibility fallbacks: old `/data/prospero-studio-backup` folders still show in
  Settings and can be deleted; old `prospero-save.json` save metadata still loads and is not
  counted as a save file; old `PROSPERO_STUDIO_DATA` and `PROSPERO_STUDIO_PORT` still work;
  an existing `%LOCALAPPDATA%\Prospero Studio\data` folder is used when the new folder does
  not exist yet
- [x] **nexHEN config snapshots** on the HEN page: Save snapshot reads `config.ini`,
  `payloads.ini` and `plugins.ini` over FTP and keeps them in `data/backups/nexhen/<stamp>/`
  with SHA-256 in `snapshot.json`; Restore saves the current console files first, checks the
  snapshot file hashes, then writes the snapshot back; Restore is blocked while etaHEN or
  OnionHEN runs; Delete removes a snapshot on this PC only; snapshot names are checked
  against path traversal; it does not restart nexHEN
- [x] **What the console said** popup after a payload send (`Send to PS5`, **Send after
  adding** and **Start** on saved payloads): shows the last 8 kernel log lines from the klog
  reader, or a note to turn on klogsrv when no lines arrive
- [x] **Settings file**: **Export settings** downloads `ps5-aio-studio-settings.json` (PS5
  address, ports, switches, console profiles; no GitHub token); **Import settings** checks
  the file kind and version, validates the values and keeps the saved GitHub token
- [x] **App updates**: **Check for app updates** in Settings reads the latest GitHub Release
  for `natdog400/PS5-AIO-Studio`, compares it with the app version and opens the release page
  when a newer version is out; nothing installs by itself
- [x] **Help page** with quick start, safety rules (including the Elf Arsenal one-stack
  warning), a page map and project links
- [x] Tests: `tests/test_features_v16.py` covers snapshot save/list/restore/delete, safety
  checks and damaged snapshots, app update results and GitHub errors, settings export/import,
  old save metadata fallback, the payload send log helper and old backup roots; 64 unit
  tests pass, plus `node tests/store_ui_test.mjs`
- [x] Browser preview on temp data with the new env variable: brand, title and sidebar show
  PS5-AIO-Studio and v1.6; Help page opens with the Elf Arsenal warning and 3 links; HEN
  snapshots card shows the empty state, a seeded snapshot row with Restore and Delete, Delete
  removes it, and Save with no PS5 address shows the clear error message; Settings shows
  Export, Import and Check for app updates, export writes the info line, and the app update
  check shows "You have the newest version (v1.6)."; the send log popup shows the message and
  lines and closes. Console showed only the expected HTTP 400 reads for nexHEN files with no
  PS5 address
- [x] API checks on temp data: `/api/config` version 1.6; `/api/settings/export` leaves the
  GitHub token out; `/api/settings/import` saves valid files and refuses a wrong kind;
  `/api/hen/snapshots` empty list; snapshot save/restore without a PS5 address and delete
  with `../` return 400 with clear messages; `/api/app/update` returns current 1.6, latest
  1.5 and update_available false
- [x] Real PS5 2026-12-24 (PS5 on nexHEN, no HEN switch or reboot): Save snapshot and
  Restore over FTP in the browser on temp data; `config.ini` (1919 B), `payloads.ini`
  (320 B) and `plugins.ini` (386 B) stayed byte-for-byte the same after Restore (SHA-256
  before and after match); Restore created the "before restore" snapshot first; both
  snapshots on the PC match the console hashes; process count stayed 92 and the nexHEN
  ports stayed open. Send log popup with live klogsrv on port 3232: starting the saved
  `ps5-exporter.elf` showed the popup with 8 kernel log lines; pid 332 was stopped
  afterwards and port 9100 closed. Test process is gone; no HEN change. Real PS5 2026-12-25 (temp data folder, port 8799): Save snapshot kept all 3 files with matching SHA-256; after `overlay.enable` was saved and `plugins.ini` was changed, Restore put `config.ini` (1920 B), `payloads.ini` (320 B) and `plugins.ini` (386 B) back byte for byte to their hashes before the test, and saved a "before restore" snapshot with the changed files first (the 1919 B `config.ini` and the 385 B `plugins.ini`); the test snapshots were deleted afterwards and the list was empty

## v1.7 - USB drive copy helper (source; included in the v1.8 release)

- [x] **USB drive copy helper** on the Files page: `GET /api/usb/drives` lists USB drives
  mounted on the PS5 with free space from shsrv `df`; `POST /api/usb/copy` copies files over
  FTP (to USB: saved payloads, PC payload library, screenshots, clips, PKGs, one save
  folder; from USB: payloads, saves, screenshots, clips, PKGs to
  `data/usb/<usbN>/<kind>`). No file-count or size limit (v1.9 removed the old 64 MB per file,
  256 MB per job and 400-file limits); temp files are removed; nothing is deleted on the
  console or the USB drive; mount, kind, user and title ID values are checked
- [x] Tests: `tests/test_features_v17.py` with a fake FTP client covers `df` parsing, mounted
  drive list with and without shsrv, copy PS5 payloads to USB and back, PC payload library
  to USB, save folder to USB and back, large-file copy (no size limit since v1.9), bad
  mount/kind/user/title inputs and
  missing folders; 73 unit tests pass, plus `node tests/store_ui_test.mjs` and
  `node --check web/app.js`
- [x] Browser preview on temp data with the real PS5: Files page showed `usb0: 57.3 GB free`
  (usb1 to usb7 not shown when shsrv `df` is on), the save-folder fields only show for a
  save copy to USB; **Copy** sent the 3 saved payloads (3.3 MB) to
  `/mnt/usb0/ps5-aio-studio/payloads`, **USB to PC** copied them back to
  `data/usb/usb0/payloads`; all 3 files matched the console and the PC copies by SHA-256;
  the test folder on the USB drive was removed and `usb0` free space was unchanged
  (57.3 GB of 57.9 GB)
- [x] Real PS5 2026-12-24: copied screenshots (26 files, 3,374,647 bytes), clips (22 files, 89,009,900 bytes), the PS5 save folder PPSA19644 (1 file, 6,291,456 bytes) and the PC payload library (8 files, 57,507,080 bytes; `BrowserPS5.elf` 115,956,736 bytes skipped as larger than 64 MB) to `/mnt/usb0/ps5-aio-studio/...`; every file matched the source by SHA-256; the USB test folders were removed and usb0 free space was back to the same bytes (61,525,406,515 free)
- [ ] Still to run on a real PS5 for this helper: copy a PKG package from the PS5 to USB
- [x] Next open additions (done in v1.8): remote catalog on GitHub, more Store items,
  compare a PC dump with the PS5 copy file by file, USB autoload helper

## v1.8 - Online catalog, more Store items, dump compare, USB autoload (released: GitHub release v1.8 with `PS5-AIO-Studio-v1.8.exe`)

- [x] **Online catalog files** `catalogs/store.json` (2 items) and `catalogs/guides.json`
  (2 entries) plus `ps5link/remotecatalog.py` (validation, 6-hour cache, offline fallback,
  duplicate skipping) and `GET /api/catalog/remote?kind=store|guides&refresh=1`; Store and
  Guides got an **Online catalog** button
- [x] **More Store items**: 5 added to `catalog.json` (97 built-in total); release asset
  names verified with the GitHub API (unified-autoloader, wamphyre-autoloader,
  webkit-autoloader-x, ftpsrv-ng, ps5-tools); 2 more in the online Store file (ps5-suite,
  playbridge)
- [x] **Dump compare**: `ps5link/dumpcompare.py`, `PS5FTP.stream_sha256`, API
  `/api/games/compare` (GET status, POST start, POST cancel), **Compare** buttons on PC
  dumps, compare card with progress/Stop; new tests cover match, hash/size/missing/extra
  differences, DLC folder on USB, explicit mount, multiple copies, hash limit and cancel
- [x] **USB autoload helper**: `autoloader.save_autoload(cfg, entries, destination="usb",
  mount="/mnt/usbN")` writes `/mnt/usbN/ps5_autoloader/autoload.txt` and copies payloads from
  the PC library, `/data/nexHEN/payloads` or `/data/ps5_autoloader`; Jailbreak page has
  **Save to** (PS5 or USB drive) and a USB drive picker with free space; POST
  `/api/autoloader/autoload` accepts `destination` and `mount`
- [x] Tests: `tests/test_features_v18.py`; 91 unit tests pass, plus
  `node tests/store_ui_test.mjs`, `node --check web/app.js` and Python compile
- [x] Browser preview on temp data with the real PS5: Store showed 99 items (97 built-in + 2
  from a local HTTP copy of `catalogs/store.json` placed in temp only); Guides showed 78
  (76 + 2 from a local HTTP copy of `catalogs/guides.json`); both **Online catalog** buttons
  showed clear toast messages; dump compare matched a 3-file 67 B test dump and reported
  `Hash differs` after a same-size local change; USB autoload saved `autoload.txt` and
  `ps5-exporter.elf` to `/mnt/usb0/ps5_autoloader` with matching SHA-256; no console or
  browser errors; temp catalog server, temp server and test folders cleaned up
- [x] Real GitHub URL check (2026-12-24, after the v1.8 push): `catalogs/store.json` and
  `catalogs/guides.json` returned HTTP 200; in the browser, **Online catalog** on Store
  showed "GitHub online store catalog checked: 2 items. 398 item(s) shown in the Store now."
  and on Guides showed "GitHub online guides catalog checked: 2 items. 78 item(s) shown in
  the Guides now."; PS5-Suite, PlayBridge, "PS5-AIO-Studio releases" and "Suggest a new
  Store item or Guide" appeared; no browser console errors; `/api/store` and
  `/api/resources` returned them. The published `PS5-AIO-Studio-v1.8.exe` (`--run-app
  --no-browser`, temp data) loaded the same real GitHub catalog: 2 online Store items and 2
  online Guides entries
- [x] v1.8 Windows `.exe` and GitHub release: `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.8.exe` (14,975,423 bytes, SHA-256
  `f4a28da5067bdbb525acbc101ab0f2523f7aa32d448ca4e87cea23af1f3c8774`); GitHub release `v1.8`
  is public (`PS5-AIO-Studio v1.8 - Windows app`) and the asset digest from GitHub matches;
  commit `75488e8` and tag `v1.8` pushed; README and CHECKLIST hold no PS5 address or PC
  user name
- [x] Real PS5 2026-12-24: PS5-Tools v1.2.0 and v1.1.0 installed and removed, and WebKit
  Autoloader X x-v1.3.2 installed over the same file already on the console (SHA-256 stayed
  the same); all three checked on the console by SHA-256; the payload folder is back to its
  5 original files
- [x] Real PS5 2026-12-24: autoload list with 4 payloads and wait lines (!1500, !500, !2000)
  saved to `/mnt/usb0/ps5_autoloader/autoload.txt` (346 bytes) with the 4 payload ELFs
  (3,604,776 bytes); every payload matched the PC library by SHA-256; `/data/ps5_autoloader`
  was not created; the USB test folder was removed
- [x] Real PS5 2026-12-24: compare a full-size game dump (Farming Simulator 25:
  `PPSA19644-app0_Farming_Simulator_25`, 82,778 files, 35,190,814,522 bytes / 32.8 GB) with
  the temp data folder linked to the real `data/dumps`; all 82,778 files and hashes matched
  (0 missing, 0 extra, 0 different, 0 skipped) in 1,893 s (`ps5link/dumpcompare.py` reads with
  up to 8 FTP connections at once; the 500,000-file and 64 GB limits were removed after this
  test, so v1.9 hashes every file with no file-count or size limit)

## v1.9 - Stop-all safety fix, app backup/restore to USB, big-game limits removed (released: GitHub release v1.9 with `PS5-AIO-Studio-v1.9.exe`)

- [x] **Stop-all safety fix**: `ps5link/shell.py` has `classify_process`, `annotate_processes`
  and `stop_process`; `/api/processes` returns `guard` (`system`, `core`, `service`,
  `payload`), `stoppable` and `guardReason`; `POST /api/processes/stop` re-reads the live
  process list and refuses protected PIDs with no `kill` sent. Core payloads: nexHEN, etaHEN,
  OnionHEN, kstuff (and lite/ng), ShadowMountPlus, nanoDNS, Payload Manager (`pldmgr`,
  `pldmgrx`, `payload-manager`), Elf Arsenal. System: `.elf`/`.self` names such as
  `AgcCompositor.elf`, `orbis_audiod.elf`, `mini-syscore.elf`, `webrtc_daemon.self`,
  `fs_cleaner.elf`, `eboot.bin`, and any command with a path outside `/data/` and the
  USB/extended-storage folders. The page shows **Protected** for system/core rows and counts
  only payload rows in **Stop all my payloads**; nexHEN services keep a warned Stop button
- [x] **App backup and restore to USB**: `ps5link/appusb.py`, routes `GET /api/apps/usb`,
  `POST /api/apps/usb/backup`, `POST /api/apps/usb/restore`, `POST /api/apps/usb/cancel`,
  `GET /api/apps/usb/job`, and the Files page card **Back up an app to USB, or restore one**
  (USB drive, installed app folder, Replace checkbox, backup list, status line, Stop).
  Backup requires `eboot.bin` and `sce_sys/param.json`, checks free space when shsrv `df`
  answers, copies every file through a temp folder one at a time and size-checks it, writes
  the app and a `*.ps5-aio-studio-app.json` info file, and replaces an existing USB backup
  only with Replace (new copy staged and checked first). Restore refuses while the app runs
  (when shsrv answers), requires the same two files, stages to `/data/ps5-aio-studio-staging`
  with the same count and byte checks, moves the old app folder to
  `/data/ps5-aio-studio-backup/<title ID>`, swaps the staged folder in with rollback on
  error, and refreshes existing `/user/appmeta` and `/user/app` metadata copies. Cancel or
  error removes only the staging folder; the USB backup is never changed by a restore
- [x] Tests: `tests/test_process_guard.py` (8 tests), `tests/process_guard_ui_test.mjs`,
  `tests/test_features_v19.py` (18 tests with a fake FTP client: overview, backup, Replace,
  free space, bad folder, upload failure and cancel cleanup, restore to empty console and
  over an existing app, rollback on swap failure, running-app refusal, metadata refresh, job
  lock and bad inputs); 117 unit tests pass, plus `node --check web/app.js`,
  `node tests/store_ui_test.mjs` and Python compile. `tests/test_features_v17.py` checks that
  large files are copied, and `tests/test_features_v18.py` checks that every compare file is
  hashed with no size or count limit
- [x] Real PS5 read-only check 2026-12-24: the Files page card showed 8 installed apps from
  `/data/homebrew` with titles and versions (`/api/apps/usb`), `/api/apps/usb/job` returned
  idle, and the browser console had no errors; no console file was changed. The shell server
  did not answer in this pass, so the Processes page buttons and a real backup/restore job to
  USB still need a live run
- [x] Big-game limits removed (GTA-sized dumps, uploads and copies): `ps5link/dumpcompare.py`
  hashes every file (no file-count or size limit; `HASH_WORKERS = 8` parallel FTP connections);
  `ps5link/dumper.py` Save to PC / Copy to PS5 plans and uploads have no file-count cap (old
  2,000,000-file cap removed); `ps5link/appusb.py` has no file-count cap (old 200,000-file
  cap removed); `ps5link/usbcopy.py` copies files of any size (old 64 MB, 256 MB and 400-file
  limits removed); `app.py` has no 1 GB cap for a Store app ZIP at a link and no 64 GB cap
  for a PKG at a link without a Content-Length. `web/index.html`, README and CHECKLIST are
  updated; local checks pass (117 unit tests, node checks, Python compile)
- [x] v1.9 Windows `.exe` and GitHub release: `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.9.exe` (14,999,702 bytes, SHA-256
  `c27413634a1ec55ee4a33310099d025240a4c35e40f22fe46944d87d1689d875`); the `.exe` was
  started with temp data and the server mode (`--run-app --no-browser`): `/api/config`
  returned version 1.9 and the page showed the new no-limit compare text; GitHub release
  `v1.9` (`PS5-AIO-Studio v1.9 - Windows app`) with the `.exe` asset, tag `v1.9`; README and
  CHECKLIST hold no PS5 address or PC user name
## v1.10 - USB copy background job, resume and free-space checks, drive-list fix (released: GitHub release v1.10 with `PS5-AIO-Studio-v1.10.exe`; later work is in the v1.11 section)

- [x] Files page USB copy runs as a background job with progress and Stop (after v1.9):
  `ps5link/usbcopy.py` has `start_copy`, `job_status` and `cancel_job`; `ps5link/ftpclient.py`
  has progress and cancel callbacks on `download` and `upload` (`FTPCancelled`); routes are
  `POST /api/usb/copy`, `GET /api/usb/copy/job` and `POST /api/usb/copy/cancel`; the Files
  card shows the current file, file count and bytes, and a **Stop** button. Uploads go to a
  `.part` name and are renamed after the size check, so Stop removes the `.part` file and
  files already copied stay. Local checks pass: Python compile, `node --check web/app.js` and
  122 unit tests (5 new tests in `tests/test_features_v17.py`; not yet run on a real PS5)
- [x] Files page USB copy job real PS5 test and drive-list fixes (after v1.9,
  2026-12-24): in the browser on the Files page the copy job showed progress, kept
  running when I changed pages and came back, and **Stop** during the upload of a 1 GB
  test file removed the `.part` file from the USB drive (49,708,736 bytes before the
  Stop) and left the earlier files; the local temp folder was empty. `/api/usb/drives`
  now hides empty `/mnt/usb0` to `/mnt/usb7` folders when shsrv `df` does not answer
  and returns `space_error`; the Files page shows the clear shsrv message (real PS5:
  only `usb0` was listed and the note showed). Test files were removed from the console
  and the USB drive
- [x] App backup and restore real PS5 job (2026-12-24): Files page backup of
  `FAKE00666` (109 files, 69,216,708 bytes) to `/mnt/usb0/ps5-aio-studio/apps/` and
  restore back to `/data/homebrew/FAKE00666`; 109 files and the SHA-256 of the 14 large
  files matched on the USB copy and after the restore; the old folder was kept at
  `/data/ps5-aio-studio-backup/FAKE00666`; 11 metadata files were refreshed with the
  same hashes; the card showed the progress and the done messages; the USB test folder,
  the rollback copy and the temp snapshot were removed and the old `PPSA92000` backup
  was left as it was. The run used a page-level `confirm` override because the browser
  test tool cannot press OK in a JS dialog; the Processes page buttons still need a
  real run because shsrv did not answer
- [x] USB copy resume and free-space check (after v1.9): `ps5link/usbcopy.py` skips a
  file that is already on the target with the same size (so pressing **Copy** again
  continues a stopped copy; a different size is copied again), returns `skipped` in the
  result and says so in the done message; before copying it checks free space on the USB
  mount when shsrv `df` answers and on this PC always, and stops with "Not enough free
  space..." before anything is copied; the Stop message says to press Copy again to
  continue; Files card text updated; 6 new fake-FTP tests in
  `tests/test_features_v17.py`; local checks pass (Python compile,
  `node --check web/app.js`, 130 unit tests). Real PS5 2026-12-24 on the Files
  page: the 6-file copy (5 payloads plus a 500 MB test file) finished; pressing
  **Copy** again copied 0 files and said "All 6 files were already on the USB
  drive in /mnt/usb0/ps5-aio-studio/payloads. Nothing was copied."; after the
  test file was removed from USB, Copy again skipped the 5 same-size files and
  copied only the test file, **Stop** during its upload removed the `.part` file
  (42,557,848 bytes before the Stop) and kept the 5 files, and Copy again
  continued with 1 file and said "Copied 1 file (500.0 MB) ... Skipped 5 files
  that were already there."; the copied test file SHA-256 matched the console;
  USB free space showed "not known" because shsrv did not answer, so the copy
  checked PC space only. Fixed the plural wording in the "nothing was copied"
  message found in this run. Test files removed from the console and USB
  afterwards
- [x] v1.10 Windows `.exe` and GitHub release: `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.10.exe` (15,006,988 bytes, SHA-256
  `7e6a4f3c76f50668ec24aac9288ecc3e9ac1646ce7b77948978512aff2302290`); the `.exe` was
  started with temp data and the server mode (`--run-app --no-browser`): `/api/config`
  returned version 1.10 and the page showed the new USB copy card text; GitHub release
  `v1.10` (`PS5-AIO-Studio v1.10 - Windows app`) with the `.exe` asset, tag `v1.10`;
  README and CHECKLIST hold no PS5 address or PC user name


## v1.11 - Start cleanup, .part fixes, FSELF after Copy to PS5, FTP restore targets and Game Dump checks (released: GitHub release v1.11 with `PS5-AIO-Studio-v1.11.exe`)

- [x] Leftover temp and `.part` cleanup on start (after v1.10; in the v1.11 `.exe`):
  `ps5link/cleanup.py` removes everything in `data/tmp`, `*.part` files in
  `data/payloads`, `data/dumps` and `data/cache`, and hidden `.ps5aio-*.part` files in
  `data/usb` before the server takes requests on start (only after the port is bound, only
  inside the app data folder, links removed and not followed, errors ignored).
  **Copy from USB** downloads to a hidden `.ps5aio-<id>.part` name first; **Copy to USB**
  removes old `*.part` files under `<usb>/ps5-aio-studio` when a job starts. Local checks:
  Python compile, `node --check web/app.js`, both Node UI tests and 135 unit tests pass
  (`tests/test_cleanup.py` 4 tests, `tests/test_features_v17.py` 23 tests). Real PS5 run
  on 2026-12-24 with a temp data folder: start removed 9 leftover temp and `.part` files
  and printed the count, kept normal files and a real `.part` file in `data/usb`; a
  **Copy to USB** job removed 2 stale `.part` files under `/mnt/usb0/ps5-aio-studio`
  (one in a subfolder) and kept a non-`.part` file; **Copy from USB** copied the test
  file back with matching bytes and left no `.part` file; `/data/nexHEN/payloads` was
  unchanged. The USB drive was back to its 8 original entries and the temp data folder
  was removed.
- [x] Copy to PS5 FSELF step (after v1.10; in v1.11): after **Copy to PS5** copies a game folder
  and checks the sizes, the app asks the App Dumper to turn the game folder's plain ELF files
  into FSELF files (`POST /api/dumps/fself`, the same as the **FSELF** button on its Dumps
  page). The plain copies stay in `<folder>/decrypted/` on the PS5 and the dump info gets
  `"fself": 1`; DLC folders are not changed. With the App Dumper off or busy the copy still
  finishes and the message says the FSELF step did not run and how to run it again. The Copy
  to PS5 panel and the copy messages now say that a PS5 game folder starts from its folder
  after FSELF and that a PS4 game folder still stops with the trophy error (`0x80551618`)
  on the tested console. Real PS5 2026-12-24: `PPSA19644-app0_Farming_Simulator_25` (made
  with FSELF off) failed to start from `/data/homebrew/...` with `lnc 0x80020008` and then
  started from that folder after FSELF (4 files); a PS4 dump of `CUSA03817` got 4 FSELF
  files but still stopped with `0x80551618`. All test dumps, info files and the new dump log
  were removed and the console matched its state before the test. Local checks at that
  step: Python compile, `node --check web/app.js`, the two Node UI tests and 143 unit tests
  (`tests/test_dumper_fself.py` has 8 tests; now 9)
- [x] FTP Copy to PS5 drive list fix (after v1.10; in v1.11): `restore_targets_ftp` skips
  empty `/mnt/usbN` and `/mnt/extN` mount folders without a drive (test
  `RestoreTargetsFtpTests`). Real PS5 2026-12-24 with the App Dumper stopped (port 8081
  closed), app server with a temp data folder: `GET /api/games/restore/targets` returned
  `source: "ftp"` and only `/data` and `/mnt/usb0` (`freeBytes` 0); a 64 B test dump
  `PPSA99999-app0_Test` copied to `/mnt/usb0/homebrew` with no free-space check, sizes
  matched (`verified: true`), message `Copied 1 files (64 B) from 1 folder to the PS5. The
  sizes match the files on this PC. The App Dumper is off, so the game files were left as
  plain ELF files. Start App Dumper, then press Copy to PS5 again to turn them into FSELF
  files.`; the test folder was removed and App Dumper started again (port 8081, `PPSA19644`
  dump info unchanged). Local checks at that step: Python compile, `node --check web/app.js`,
  the two Node UI tests and 144 unit tests (`tests/test_dumper_fself.py` has 9 tests). The
  page was not viewed in a browser; the check used the app server API
- [x] Game Dump: Stop dump, Cancel copy, Copy again, Open folder and Remove (2026-12-24, real
  PS5, app server API with a temp data folder; item under v0.7). **Stop dump** during a
  running dump (315,882,327 of 7,943,239,834 bytes) gave the unfinished-dump message, job
  `aborted`, game stayed running; a full dump of the running game `CUSA03817` took 84 s
  (100 files, 7,953,267,845 bytes); **Cancel copy** after 5 files (4,806 bytes) left the 5
  files and no `.part`; **Copy again** skipped 5, copied 95, `verified: true`; **Open
  folder** opened Explorer at the temp `data/dumps`; **Remove** deleted the folder and its
  info file. Test dump, logs and temp data folder removed; the console matched its earlier
  state (only `dumper.log` got the 2 App Dumper start lines) and App Dumper runs on port
  8081. The page buttons were not pressed; the Explorer window was viewed and closed
- [x] v1.11 Windows `.exe` and GitHub release: Python compile, `node --check web/app.js`,
  `node tests/store_ui_test.mjs`, `node tests/process_guard_ui_test.mjs` and 144 unit tests
  pass (`tests/test_cleanup.py` 4, `tests/test_dumper_fself.py` 9,
  `tests/test_features_v17.py` 23); `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.11.exe` (15,014,225 bytes, SHA-256
  `3502cf733c0ab811bcfaf6df09ac02e186788d88765c44d7b7cb2e89436596b6`); the `.exe` was
  started with temp data and the server mode (`--run-app --no-browser`): `/api/config`
  returned version 1.11, the page showed the new Copy to PS5 and FSELF text, and a start
  with leftover files in `data/tmp` removed them and printed `Removed 2 temp or .part files
  left by an earlier run.`; GitHub release `v1.11` (`PS5-AIO-Studio v1.11 - Windows app`)
  with the `.exe` asset, tag `v1.11`; README and CHECKLIST hold no PS5 address or PC user
  name
- [x] Game Dump page buttons in a browser (2026-12-24, real PS5, temp data folder, source after
  v1.11): see the confirm item under v0.7. With the App Dumper stopped (through Payload Manager
  `process_kill`; shsrv did not answer) and **Refresh**, the page showed `Offline`, 0 titles,
  the FTP note `Dumps already on the PS5 in the default folders can still be copied to this PC
  over FTP. FTP: on`, the 1 dump found over FTP and the **Start App Dumper** button; pressing
  **Start App Dumper** downloaded the release and sent it to port 9021, and the page went back
  to `Online · port 8081` with 19 titles. The test dump (`CUSA03817-app0_Tales_from_the_Borderlands`),
  its info file and `2026-12-24_181708_CUSA03817.log` were removed, `log.txt` and `dumper.log`
  were restored to their bytes before the test, BrowserPS5 RN was closed (no title running),
  and App Dumper was started again: the console matched the state before the test except
  `dumper.log` (its 2 start lines, 10,805 bytes) and the `shsrv` process (see the Processes
  item). Browser console errors were not read in this pass.
- [x] Processes page buttons in a browser (2026-12-24, real PS5, temp data folder, source after
  v1.11, after the console reboot): shsrv answered on 2323. With **Hide system processes** on the
  page listed 8 of 91 processes: 5 nexHEN services (shsrv, websrv, klogsrv, ftpsrv, elfldr) with a
  Stop button, the core payloads kstuff, nanodns and pldmgr with **Protected** and no Stop button,
  nexHEN Daemon under system, and **Stop all my payloads** off. Starting `ps5-exporter.elf` from
  Saved payloads made it PID 212 and the button **Stop all my payloads (1)**. The row Stop confirm
  read `Stop ps5-exporter.elf (PID 212)?` and the Stop all confirm `Stop 1 payload(s)?`; Cancel on
  both sent nothing, and the websrv Stop confirm showed the nexHEN service warning and sent
  nothing. The first Stop with OK failed: `kill -s 9 <pid>` made shsrv time out (`The shell server
  at ... did not answer in time.`), the payload stayed running and a stopped `sh` stayed in the
  list; `kill -s KILL <pid>` stopped it at once (port 9100 closed). `ps5link/shell.py` now sends
  the signal name (`kill -s KILL <pid>`) and `tests/test_process_guard.py` has a test for it
  (9 tests pass). After that, row Stop (PID 498) and Stop all (PID 535) both worked: toast `Stop
  signal sent ...`, port 9100 closed, count back to 91, kstuff, nanodns, pldmgr, nexHEN Daemon and
  the 5 services still running, no stopped `sh`. A direct `POST /api/processes/stop` for
  `nanodns.elf` (PID 87) and `AgcCompositor.elf` (PID 57) returned HTTP 400 `... is protected and
  was not stopped.` and sent no kill. A direct POST for the service `shsrv.elf` (PID 99) was
  allowed (services are stoppable by design); shsrv was restarted by sending standalone
  `shsrv-ps5.elf` v0.20 to the ELF loader (986,184 bytes, SHA-256
  `fa4ccb2587bb61be317df0d001f668b17ebf9b4aafad87acf691b1fb8da0bd2d`), and nexHEN's own shsrv
  returns at the next reboot. The JS `confirm` dialog was answered by a page-level override (the
  browser tool cannot press OK or Cancel in a JS dialog). No title runs; the temp data folder and
  test scripts were removed

## Cheats page (v1.12)

A new **Cheats** page (`web/index.html`, `web/app.js`, `web/style.css`, `ps5link/cheats.py`,
`app.py` routes `/api/cheats/index`, `/api/cheats/context`, `/api/cheats/info`,
`/api/cheats/ps5`, `POST /api/cheats/send`, `POST /api/cheats/delete`) finds cheat files for
the games on the PS5 and sends them to the running HEN. No cheat file is kept in the repo.

- [x] **Cheat library** - joins the index lists (`json.txt`, `shn.txt`, `mc4.txt`, lines
  `name=Game`) of etaHEN/PS5_Cheats, GoldHEN/GoldHEN_Cheat_Repository and
  TeeKay87/HEN-Cheats-Collection (folder `cheats/`, the OnionHEN source) into one local list
  cached 6 hours in `data/cheats/index.json`. Real run 2026-12-25: 13,070 files (etaHEN
  2,951, GoldHEN 3,591, OnionHEN 6,528; JSON 5,837, SHN 4,420, MC4 2,813; 813 for PPSA
  titles), no source error, cache 2,388,153 B. Names are checked with
  `^([A-Z]{4}\d{5})_([0-9][0-9.]*)(?:_([^/\\\x00]+?))?\.(json|shn|mc4)$`; the 706 `.mc4.xml`
  names in the GoldHEN mc4 list and a few odd names are skipped. Search by game name or
  title ID, source chips with counts, **Show files**, **Show more** pages of 40 games.
- [x] **Cheat details (What's inside)** - downloads the file to `data/cheats/files/<source>/`
  (raw.githubusercontent.com, jsDelivr fallback, max 4 MB) and reads JSON and SHN files for
  the game name, title ID, version, process, credits and the cheat names with descriptions;
  MC4 files are encrypted, so the page says the file is locked. "What's inside" needs the
  PS5 to read the file only when it is not cached yet.
- [x] **HEN and installed games** - `context` reads the HEN that runs now (`hens.detect`: nexHEN
  running process; etaHEN or OnionHEN by config file), and the installed titles with versions
  from `/user/appmeta/<TID>/param.json` (fallbacks `/user/app/<TID>/sce_sys/param.json` and
  the priv appmeta folders). The running game comes from the App Dumper library; when the
  App Dumper is off the page says so and the user picks the game. Real run 2026-12-25:
  nexHEN running, root `/data/nexHEN/cheats`, App Dumper off, 21 titles read with versions
  (for example PPSA01462 01.923.000, PPSA01649 01.113.000, PPSA17221 01.020.000,
  PPSA38500 01.003.001). Four PS4 titles had no version. PS4 titles without the `PPSA`
  prefix were listed too.
- [x] **Version matching** - same rule as nexHEN `version_parts`: numeric parts must be equal;
  a file name with no version fits any version; a title with no installed version needs
  **Show and allow other versions**. Matching files are listed first and their **Send to
  PS5** button is on; the server refuses a wrong title or wrong version (HTTP 400) and
  accepts it only with `force: true`.
- [x] **Send to the HEN** - `POST /api/cheats/send` (max 20 files): checks the title ID and
  version, backs up an existing PS5 file to `data/backups/cheats/<stamp>-<source>-<file>`,
  uploads to the HEN cheat folder (nexHEN `/data/nexHEN/cheats/<Source>/<file>`, etaHEN
  `/data/etaHEN/cheats/<json|shn|mc4>/<file>`, OnionHEN `/data/OnionHEN/cheats/<file>` with
  its flat name), reads the file back and checks size and SHA-256; on a failure the old file
  is put back or the new file is deleted. One `cheat` entry per sent file goes to
  `data/history.json`. The page shows the steps to turn the cheats on in the HEN menu on the
  PS5 (nexHEN Toolbox > Cheats; game restart needed; nexHEN checks the game bytes first).
- [x] **PS5 cheat folder card** - lists the cheat folder of the running HEN over FTP
  (subfolders too, up to 50,000 names), a filter box, the first 200 rows drawn, and
  **Remove** (`POST /api/cheats/delete`): only a `.json`, `.shn` or `.mc4` file inside the
  active HEN cheat root, a copy is saved in `data/backups/cheats` first.
- [x] **Live test on nexHEN (2026-12-25, temp data folder, port 8799)** - the console
  already had 10,881 cheat files in `/data/nexHEN/cheats` (flat, 9,625 CUSA, 785 PPSA, the
  rest SLUS/SLES/SLPM/SCUS/SLPS/SCES/LGSH; `/data/nexHEN` and `/user/data/nexHEN` list the
  same). `GET /api/cheats/info` for the OnionHEN file `PPSA01649_01.113.000_031a3609.json`
  read 28 cheats (God Mode, Demigod, ...) with descriptions, credit TeeKay87, process
  `eboot.bin`. `POST /api/cheats/send` for Call of Duty (PPSA01649, installed 01.113.000)
  returned HTTP 200 and put the 20,218-byte file at
  `/data/nexHEN/cheats/OnionHEN/PPSA01649_01.113.000_031a3609.json` (new folder); a direct
  FTP read showed the same size and SHA-256
  `e9f248730287c55d037c3b9cd2164974b228c16e4c570bcc38c13b946275f112` as the PC copy. A wrong
  version (01.000.000) and a wrong title (PPSA01462) were refused with HTTP 400, the message
  named the installed version / the file's title. A second send of the same file returned
  `replaced: true` and saved the old copy in `data/backups/cheats`. `POST /api/cheats/delete`
  removed the file and saved a PC backup; history held 3 `cheat` entries. The empty
  `OnionHEN` folder was removed over FTP: the cheat folder had no subfolders and 10,881
  entries again, no `PPSA01649` file in the root; the user's cheat files were not touched.
  No HEN switch, no reboot, `app.db` not changed.
- [x] **Browser check (2026-12-25, Chromium preview)** - Cheats page loaded with 13,070 files,
  source chips (etaHEN 2,951, GoldHEN 3,591, OnionHEN 6,528), 2,093 games, **Show more**;
  picked Call of Duty (PPSA01649) 01.113.000, saw the 1 matching file and the steps; **What's
  inside** opened the preview with 28 cheats; the source chip filtered (OnionHEN); the library
  search `PPSA01649` + **Show files** expanded the file row with **Send to PS5** on; the PS5
  card listed 10,881 files (first 200 rows) and the filter `PPSA01284` narrowed it to
  `4 of 10881 files match`. Browser console had no messages. Fixed in this pass: the row
  buttons carried `data-cheat-source`, the same attribute as the source filter chips, so
  **What's inside**, **Send to PS5** and **Show files** hit the filter branch (chips now use
  `data-cheat-filter`; UI test checks it); the PS5 folder list first kept 2,000 names, now
  50,000 so the filter finds PPSA files too.
- [x] **Local checks** - `python -m py_compile app.py ps5link/cheats.py`, `node --check
  web/app.js`, `tests/test_cheats.py` 37 tests, `tests/cheats_ui_test.mjs` and the full
  unit test suite pass.
- [x] **More cheat sources checked (2026-12-25)** - no other independent public cheat list
  with index files was found. The other repositories checked are copies of the same files:
  RDX-Sci01/HEN-PPSA-Cheats (PPSA-only mirror of TeeKay87: `cheats/json.txt` 304, `shn.txt`
  62, `mc4.txt` 370 names; all JSON names are in the TeeKay87 list), ps4-logger/PS5_Cheats
  (fork of etaHEN/PS5_Cheats; `json.txt` 1,308 names, all in the etaHEN list),
  SuperDeath-exe/PS5_Cheats (fork of etaHEN; root index files HTTP 404), a83848400/
  CN-Cheats-Collection (Chinese translation fork of TeeKay87; `cheats/*.txt` 2,358 json /
  1,855 shn / 1,971 mc4 names; almost all are in the OnionHEN list, only 1 json, 3 shn and
  a few mc4 names are old files not in it), kylin-core/kylin-core-cheats (`catalog.json`
  with 1,478 titles, re-packed from the GoldHEN list, no index text files), and
  notmaj0r/CheatRunner_Patches and illusionyy/PS-Game-Patch (XML game patches, not cheat
  files), KytyPS5/KytyPS5-Modules and UltraDaCat/ps4_cheats (emulator cheats, not for a PS5
  HEN), chronoss09/GoldHen-Cheats-PKG (cheats inside a PKG, no index). The app keeps the 3
  sources etaHEN, GoldHEN and OnionHEN.
- [x] **ps5debug-NG payload in the PC library (2026-12-25)** - downloaded with the Store
  download-only mode (API `POST /api/store/install` with `mode: "library"`; the console was
  not touched): `ps5debug-NG` 1.3.3, file `data/payloads/ps5debug-NG_v1.3.3.elf`, 4,059,688
  bytes, SHA-256 `f1e78d611ac432a495815a7ef7cd88f5dd9bcb60e229974acbf1d6eb4531fb4c` (Store
  answered `verified: true`; the file on disk was checked: ELF header, same size and
  SHA-256). Not sent to the PS5 and not started. Its README says it is a debugger server on
  TCP 744 that runs inside SceShellCore and is wire-compatible with ps5debug. nexHEN uses
  gdbsrv on 2159, not 744; etaHEN's own optional PS5Debug uses 744, so run one of them.
  The live toggle from the PC is still to build.
- [ ] **Not run on a console yet**: turning a cheat on in the nexHEN Cheats menu on the TV
  (no game was running and the App Dumper was off, so no cheat was applied); real sends to
  etaHEN or OnionHEN (paths and refusals are unit tested with a fake FTP only); the locked
  MC4 message was tested with a fake file, not viewed in the browser.
- [x] Live cheat toggle from the PC (built in v1.13): **Live cheats (ps5debug-NG)** card on
  the Cheats page (`ps5link/debugger.py`, `ps5link/livecheats.py`). Not run on a real PS5:
  etaHEN has ps5debug off by default and nexHEN does not include it. GoldHEN is a cheat
  source only (PS4), not a send target.
- [x] **v1.12 Windows `.exe` and GitHub release (2026-12-25)**: `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.12.exe` (15,054,244 bytes, SHA-256
  `6592ecb59cda8fd3be77bb5901f0a6bb11e019484cd9740b4e8a3055e9144b59`). The `.exe` was started
  with a temp data folder (`--run-app --no-browser --port 8797`): `/api/config` returned
  version 1.12. In the browser the Dashboard **Send hello payload** button downloaded and
  sent `hello_world.elf` (toast `Sent hello_world.elf (71.3 KB) to the ELF loader ...`, the
  note with the last kernel log lines, button label back, `data/tools/hello_world.elf`
  72,984 bytes in the temp data folder, no hello process left, 89 processes). The **Cheats**
  page showed 13,070 files, the source chips, the nexHEN chip, the 10,881-file PS5 list
  (200 rows); Call of Duty (PPSA01649 01.113.000) listed its 1 matching file and **What's
  inside** showed 28 cheats. The exe API refused a wrong version (HTTP 400), sent the
  20,218-byte file to `/data/nexHEN/cheats/OnionHEN/` with the same SHA-256 on the PS5,
  listed it (10,882 files), removed it with a PC backup, and the console was back to 10,881
  files with no subfolders; history kept 1 `cheat` entry; browser console had no messages.
  Published: GitHub release `v1.12` (`PS5-AIO-Studio v1.12 - Windows app`) with
  `PS5-AIO-Studio-v1.12.exe`, tag `v1.12`; the GitHub asset digest matches. The temp data
  folder and test script were removed.

## ElNino for firmware 14.00 to 14.42 (source added 2026-12-26, NOT TESTED)

**Help wanted: this part needs people with a PS5 on firmware 14.00, 14.10, 14.20, 14.22,
14.23, 14.40 or 14.42 to test it and help build it.** The test console for this project
stays on firmware 13.40, so no part of ElNino was run on a real console.

- [x] **Source added** - `ps5link/elnino.py`, routes `GET /api/elnino/info`,
  `GET /api/elnino/host`, `POST /api/elnino/download`, `POST /api/elnino/host/start`,
  `POST /api/elnino/host/stop`, the ElNino card on the Jailbreak page (both ways: this PC
  as host, and the public DNS `45.56.67.85` with `https://breadjs.github.io/elnino/`), and a
  Guides entry in `resources.json`. "Get ElNino tools" downloads the `BreadJS/elnino` archive
  into `data/elnino` and checks `index.html`, `elfldr.elf`, `src/main.js` and
  `certs/localhost.pem` are there. The built-in host uses DNS on port 53 and HTTPS on port
  443 in Python (no Node needed). The page tells the user to load nexHEN v1.50 or newer
  after the chain starts.
- [x] **Local checks only** - `python -m py_compile app.py ps5link/elnino.py`, `node --check
  web/app.js`, `tests/test_elnino.py` (14 tests: fake archive, path mapping, DNS answers,
  host refusal without tools), `tests/elnino_ui_test.mjs`, the full Python suite (207 tests)
  and all 6 Node UI tests pass.
- [ ] **Real GitHub download not run** - "Get ElNino tools" with the real archive (size,
  file list, `src/firmware/supported.js`, SHA-256 recorded in `data/elnino/elnino.json`).
- [ ] **Host not started** - ports 53 and 443 on Windows (firewall prompt, administrator
  rights, error message when a port is used by another program).
- [ ] **Not run on a 14.xx PS5** - set the PS5 DNS to this PC (or `45.56.67.85`), open
  Settings > User's Guide, check the ElNino page loads, the chain runs, elfldr starts, then
  send nexHEN v1.50 (or newer) from the Store or the Payloads page and check FTP 2121 and
  the other services come up. Also check a failed chain (restart the PS5 and try again).
- [ ] **Page not viewed in a browser** - the new card on the Jailbreak page, its buttons and
  the log box.
- [ ] **Self-host path details to check with testers** - the PS5 browser may call other
  addresses during boot; the host blocks `playstation`, `sonyentertainmentnetwork` and
  `scea` domains and forwards the rest to `1.1.1.1` (the upstream ElNino host forwards to
  the local gateway instead). If pages do not load on a tester's network, the upstream
  address is the first thing to change.

## Autoload package, firmware detect and XML patches (added 2026-12-26)

- [x] **Autoload package + toggle** - `ps5link/autoloader.py` (`package_entries`,
  `package_plan`, `save_package`, `remove_autoload`), setting `autoload_package`
  (default on, exported with settings), routes `GET /api/autoloader/package` and
  `POST /api/autoloader/package`, block at the top of the autoload card on the
  Jailbreak page. The package keeps one payload per role: nexHEN (5000 ms wait),
  Payload Manager (1500 ms), ftpsrv, shsrv, klogsrv, websrv. Toggle off sends
  `enabled: false`: the app removes `/data/ps5_autoloader/autoload.txt` and leaves
  the payload files in place, so the autoloader starts Payload Manager instead.
- [x] **Firmware detect** - `ps5link/firmware.py`, `shell.banner(cfg)` (reads the
  greeting before the first prompt, no command sent), `GET /api/firmware`, card at
  the top of the Jailbreak page. Sources: shsrv `S/W:` first, then ps5-exporter
  `ps5_info` (`firmware`, then `system_version`); a difference between the two is
  shown as a note. Version strings like `13.400.001`, `13.40` or `11.600.005` are
  shown as `13.40` / `11.60`.
- [x] **XML patches per title** - `ps5link/patches.py`, routes `/api/patches/index`,
  `/api/patches/context`, `/api/patches/ps5`, `POST /api/patches/send`,
  `POST /api/patches/delete`, card "Game patches (XML)" and card "Patch files on the
  PS5" on the Cheats page. Index: `illusionyy/PS-Game-Patch` release `patch1.zip`
  (PS5 files only from `patches/xml_prospero`, SHA-256 checked against the release
  digest, zip kept in `data/patches/patch1.zip`) and `ZiZc3/VI-Patch`
  `src/PPSA38500.xml`; cached in `data/patches/index.json` for 6 hours and
  `data/patches/xml/<source>/<file>`. Send needs a PS5 title ID (PPSA...) that is in
  the file; the target is OnionHEN (`/data/OnionHEN/patches/xml/<TITLE_ID>.xml`),
  PS Patch System (`/data/user/patches/xml_prospero/<TITLE_ID>.xml`) or Auto (the
  OnionHEN folder if it exists, else the PS Patch System folder, else OnionHEN and
  the folder is made). The old file is saved in `data/backups/patches`, the file is
  read back and its SHA-256 compared, and a mismatch puts the old file back or
  deletes the new one.
- [x] **Local checks** - `tests/test_firmware.py` (14), `tests/test_autoload_package.py`
  (6), `tests/test_patches.py` (24), `tests/jail_tools_ui_test.mjs`,
  `tests/patches_ui_test.mjs`, full Python suite 251 tests OK, all 8 Node UI tests OK,
  `python -m py_compile ...`, `node --check web/app.js`, `import app` OK.
- [x] **Real GitHub check (patch index only)** - `patches.load_index(refresh=True)`
  on this PC: 13 entries, 0 errors (12 PS-Game-Patch files for PPSA01339/01340/01341/
  01342, PPSA04264, PPSA05389/05684/05685/05686, PPSA15304, PPSA30523, PPSA34015 and
  1 VI-Patch file PPSA38500 with 33 patches).
- [ ] **Not run on the real PS5** - shsrv on the test console did not answer during this
  session (firmware card showed the error message), so the real firmware read, the
  real autoload package save and the real patch folder send/remove were not run on the
  console. Unit tests use a fake FTP only.
- [x] **Pages viewed in a browser (2026-12-30, temp app 8798, real PS5 read-only)** - the
  firmware card, the autoload package block and the two patch cards; see the last section.
- [ ] **Not run on the real PS5** - the real autoload package save and the real patch
  folder send/remove still need a console run (read-only views passed).

## More releases, etaHEN/OnionHEN settings and DLC setup (added 2026-12-27)

- [x] **Jailbreak map for all firmwares** - `ps5link/firmware.py` updated from the public
  scene status on 2026-12-27: 1.00-5.50 UMTX (pinky fork), 6.00-6.50 Y2JB through YouTube,
  7.00-13.60 Relapse + WebKit Autoloader (7.00-10.01, 10.20-11.60, 12.00-13.60),
  14.00-14.42 ElNino + ElKerninoStuff 0.1.5 + nexHEN v1.50+ (14.40 and 14.42 added to
  ElNino on 24 December 2026), Kraken (Inkjet) + AniketosHEN as a second way on 14.00 and
  14.10. Each result now has `chain`, `kstuff`, `hen`, `tools` and `options`; the firmware
  card on the Jailbreak page shows the 3 layers and links to the tools. 6.51-6.99, 5.51-5.99
  and 14.xx versions not in the ElNino list still show no public jailbreak.
- [x] **etaHEN and OnionHEN settings** - `ps5link/henconfig.py` (22 tests in
  `tests/test_henconfig.py`), routes `GET/POST /api/hen/etahen`, `GET/POST /api/hen/onionhen`,
  `GET /api/hen/etahen/plugins`, `GET /api/hen/onionhen/plugins`; HEN page tabs for all 3 HENs
  and the `#hen-other-card` form (bool ticks, choices, numbers, text), plugin file list.
  Only changed lines are written; the old file is saved in `data/backups/henconfig`; the
  file is read back and rolled back on mismatch. OnionHEN section keys use `section.key`.
- [x] **DLC from folder dumps** - `ps5link/dlcemu.py` (26 tests in `tests/test_dlcemu.py`),
  routes `GET /api/dlcemu`, `POST /api/dlcemu/prepare`, `POST /api/dlcemu/send`; card on the
  Game Dump page. DLC Content IDs come from `sce_sys/param.json`, the dump-info file, the
  `-ac` folder name or `entitlements.txt` (never guessed). Prepare downloads drakmor/dlc_emu
  0.3 (`dlc_emu_0.3.zip`, 93,638 bytes, SHA-256 `c9f353ae4c7951de57ae3b6f5b3be1683f72866e2137121bb548d061d04f265e`)
  to `data/tools` and stages `dlc_emu.ini` (`[PSAC]`/`[PSAL]`), `addcontN` files and `fakelib`
  modules in `data/tmp/dlcemu/<token>/stage`; Send writes them to an existing game folder on
  the PS5 over FTP, checks size and SHA-256, keeps old files in `data/backups/dlcemu` and
  puts them back on a mismatch. The PC dump folder is not changed.
- [x] **New Store and Guides entries** - Store built-in items 97 -> 103 (AniketosHEN,
  ElKerninoStuff, CALLiONE, OnionHEN FTP plugin, PS5 Playtime Tracker, PSBox Cloud Gaming);
  online `catalogs/guides.json` 2 -> 20 entries (Kraken, Y2JB, UMTX, ElNino page, ElKerninoStuff,
  PS5 Dump Forge, PS5 PKG Tool, dlc_emu, PS5 DLC Tool, exFAT Image Builder, MaxPack, BrowserPS5,
  OnionHEN plugins and more); 18 of them also added to `resources.json` (77 -> 95 built-in
  guides) with credits in `CREDITS.md`. Release assets and URLs checked live on GitHub.
- [x] **Local checks** - full Python suite (see test counts in each item), `node --check
  web/app.js`, `python -m py_compile app.py ps5link/*.py`, `tests/dlc_hen_ui_test.mjs`.
- [ ] **Not run on the real PS5** - etaHEN/OnionHEN config read/save and plugin lists need a
  console that runs etaHEN or OnionHEN (the test console runs nexHEN on 13.40, and its FTP
  port is 2121; etaHEN FTP is 1337). DLC setup was tested with temp dumps and a fake FTP
  only: a real game dump with DLC folders, a real PS5 game folder and a game start with
  the DLC shown were not run.
- [ ] **Pages not viewed in a browser** - the updated firmware card, the etaHEN/OnionHEN tab
  form and the DLC card on the Game Dump page.

## FTP port finder, HEN snapshots, bulk saves and live cheats (added 2026-12-27)

- [x] **Find the FTP port** - `ps5link/ports.py` (12 tests in `tests/test_ports.py`), route
  `POST /api/ftp/find`: checks the saved FTP port, then 2121 (nexHEN) and 1337 (etaHEN /
  OnionHEN FTP plugin). Settings has a **Find FTP port** button next to the port field; a hit
  fills the field and the message says to press Save and test.
- [x] **etaHEN and OnionHEN config snapshots** - `ps5link/snapshots.py` now takes `hen`
  (`nexhen` default, `etahen`, `onionhen`); folders `data/backups/<hen>`, manifests keep
  `hen`, `label` and `paths`. HEN page Snapshot card saves, restores and deletes snapshots of
  the selected etaHEN/OnionHEN `config.ini` (restore keeps the console file of that moment
  as a snapshot first; writes are guarded to etaHEN/OnionHEN only). 9 tests in
  `tests/test_hensnap.py`; the old nexHEN snapshot tests pass unchanged.
- [x] **Back up all saves** - `ps5link/savebulk.py` (11 tests in `tests/test_savebulk.py`),
  routes `GET /api/saves/bulk/job`, `POST /api/saves/bulk/start` (body `refresh`, `ids`),
  `POST /api/saves/bulk/cancel`. Saves & Media card has **Back up all saves** (skips saves
  that already have a backup), **Back up all again** (copies all) and **Stop**; it shows the
  current title, files, bytes and failed saves.
- [x] **ps5debug-NG client** - `ps5link/debugger.py` (31 tests in `tests/test_debugger.py`),
  route `GET /api/debugger`: talks to ps5debug-NG on port 744 (PROTOCOL v1.3.3): `info`,
  `processes`, `process_info`, `maps`, `module_base`, `read_memory`, `write_memory`.
- [x] **Live cheats with ps5debug-NG** - `ps5link/livecheats.py` (32 tests in
  `tests/test_livecheats.py`, 4 integration tests in `tests/test_live_integration.py`),
  routes `GET /api/livecheats/status`, `POST /api/livecheats/preview|apply|off`. Cheats page
  card: **Check debugger**, pick a JSON or SHN cheat file of the selected game, **Load cheats**,
  then **Turn on** / **Turn off** each cheat (writes the bytes, reads them back, puts the other
  bytes back on a mismatch) and **Turn off all live cheats**. MC4 files are refused. On state
  is kept in `data/livecheats.json`. The process list has no title IDs, so the title ID is
  read with `process_info`.
- [x] **Local checks** - full Python suite 400 tests OK, `node --check web/app.js`, all 10
  Node UI tests OK (`tests/tools_batch_ui_test.mjs` is new), `python -m py_compile ...`,
  `import app` OK.
- [ ] **Not run on the real PS5** - FTP find, etaHEN/OnionHEN snapshots (test console runs
  nexHEN), bulk saves, ps5debug-NG status and live cheat writes were tested with fake FTP and
  fake debugger calls only. A real check needs ps5debug-NG running on the console and a game
  with a JSON/SHN cheat file.
- [ ] **Pages not viewed in a browser** - the Settings FTP row, the HEN snapshot card, the
  Saves bulk card and the Live cheats card.

## Trophies, telemetry history, playtime and more Store items (added 2026-12-27, v1.13)

- [x] **Trophy read and backup** - `ps5link/trophies.py` (14 tests in `tests/test_trophies.py`),
  routes `POST /api/trophies/scan`, `POST /api/trophies/backup` (body `user`, `platform`),
  `POST /api/trophies/delete`, `GET /api/trophies`; **Trophies (read and backup)** card on
  Saves & Media. Reads `/user/home/<user>/trophy2` (PS5) and `/user/home/<user>/trophy`
  (PS4) over FTP, copies folder trees to `data/backups/trophies/<user>/<platform>/<id>`
  (`.part` then size check, same-size files skipped, old PC copy kept on failure), lists
  and deletes PC copies. Read-only on the PS5. It lists folder names, file counts and
  sizes; it does not read trophy names or unlock state (the trophy database files are
  not parsed).
- [x] **Telemetry history and Prometheus scrape** - `ps5link/telemetry.py` (22 tests in
  `tests/test_telemetry.py`), routes `GET /api/telemetry?hours=`, `POST /api/telemetry/sample`,
  `POST /api/telemetry/clear`, plain text at `GET /metrics` and `GET /api/telemetry/prometheus`;
  **Telemetry history** card on Monitor. Each sample stores hottest temperature, fan %,
  CPU %, power W, FPS and game from ps5-exporter; `data/telemetry.json` keeps at most 1,440
  samples and 24 hours. Samples are only added by **Take sample now** (no timer).
- [x] **Playtime tracker** - `ps5link/playtime.py` (16 tests in `tests/test_playtime.py`),
  routes `GET /api/playtime`, `GET /api/playtime/history`, `POST /api/playtime/start|stop|reset`;
  **Playtime tracker** card on Monitor. One background check every 15 to 60 s while on the
  Monitor page and started; reads ps5-exporter first, then the shsrv process list
  (`eboot.bin`); totals per game in `data/playtime.json`; read-only on the PS5.
- [x] **More Store and Guide entries** - Store built-in items 103 -> 112: RetroArch
  (`mihawk-99/PS5_RetroArch`), PSSwanStation, Crux2, PSFlyCast, OGBox, Porpoise (emulators),
  VLC (`ZiZc3/VLC`), Emby5, and WebKit Remote Loader (`itsPLK/ps5-webkit-remote-loader`
  v0.3.2 ELF). `catalogs/store.json` 2 -> 11 so older app versions get them too. The entry
  format has no hash field, so the app reads GitHub's release digest at install time. Guides
  catalog 20 -> 26 (Linux on PS5, PS5Upload, WebKit Remote Loader, PSBox setup, Itemzflow,
  Emulators); `resources.json` 95 -> 103; `CREDITS.md` updated. Itemzflow has no release
  files on GitHub, so it has a guide only. All 9 new Store assets matched the live GitHub
  release on 2026-12-27.
- [x] **Local checks** - full Python suite 452 tests OK, `node --check web/app.js`, all 11
  Node UI tests OK (`tests/monitor_media_ui_test.mjs` is new), `python -m py_compile ...`,
  `import app` OK, server smoke test on port 8797 with a temp data folder (`/metrics` text,
  empty telemetry history, playtime job and history, trophy backups list, the normal
  "No PS5 address is set" errors for sample and scan, bad-name trophy delete refused).
- [x] **Real PS5 check (2026-12-30, 13.40, nexHEN, temp data folder app, read-only except the ps5-exporter payload start/stop)** - trophy scan/backup, Store **Check installed**, telemetry, playtime and Monitor:
  trophies scan 0.97 s: 2 users, 4 folders; the real layout is `/user/home/<user>/trophy2/nobackup` (PS5) and `/user/home/<user>/trophy/data` (PS4), not title IDs; backup of one user: PS5 4 files / 103,744 B, PS4 7 files / 12,583,275 B, 0 failed, no `.part` files, list matched by counts and sizes. Store **Check installed**: 31.26 s, 427 catalog items, 381 checked, 46 errors (GitHub timeouts), 15 installed (12 apps + 3 ELF), 3 updates available, 0 two-copy warnings; nothing installed or updated. Telemetry: exporter off -> sample HTTP 400 `Cannot reach ps5-exporter...`; `ps5-exporter.elf` sent from the PC library (94 -> 95 processes), 9100 opened at once; sample stored (hottest 51.0 C, fan 12.8 %, CPU 4.6 %, power 41.0 W, FPS 60.0, game PPSA47989), `/api/telemetry?hours=6` returned it, `/metrics` 200 with 18 lines. Playtime at 15 s: after 35 s tracking true, source exporter, 3 samples, history 1 game / 35 s; stopped. Monitor: online, 52.0 C, fan 12.8 %, 3.2 GHz, 42.3 W, 60 FPS, uptime 17,835 s, fan target 70 C. Stopped only `ps5-exporter.elf` (PID 302), 9100 closed, processes back to 94.
- [ ] **Not run on the real PS5** - Store installs of the 9 new items from v1.13 are still not tested.
- [x] **Pages viewed in a browser (2026-12-30)** - the Trophies card, the Telemetry history
  card and the Playtime tracker card; see the last section. (No change to "Not run on the
  real PS5" above.)
- [x] **v1.13 Windows `.exe` and GitHub release (2026-12-27)** - `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.13.exe` (15,259,400 bytes, SHA-256
  `7f00b312854fd4e17e10a153cf90162ddb3176bcc7eb9f4d61e9484549f7bbd4`); published as GitHub
  release `v1.13` (`PS5-AIO-Studio v1.13 - Windows app`) with that file; the GitHub asset
  digest and a fresh download match the local file. Started with a temp data folder
  (`--run-app --no-browser --port 8797`): `/api/config` returned version 1.13, `/metrics`
  returned 200, `/api/telemetry?hours=6` returned an empty history and the page HTML had the
  new card elements. The real console and the browser view of the new cards were not checked.

## Upload folder on the Files page (added 2026-12-27, v1.13 rebuild)

- [x] **Upload folder** - new **Upload folder** button on the Files page (`web/index.html`
  `#folder-upload`, `webkitdirectory`) sends a whole folder with its subfolders to the current
  folder on the PS5. `uploadToPs5(files, true)` in `web/app.js` builds each target
  from `file.webkitRelativePath` (empty, `.` and `..` parts are removed), so
  `MyHomebrew/sce_sys/param.sfo` lands in `<current>/MyHomebrew/sce_sys/param.sfo`. Each file
  uses the same 4 MB chunked queue, progress, Cancel and Retry; the **Unpack archive on the
  PS5** switch is ignored for folder uploads. The server creates missing folders for every
  file; the empty-file path (`/api/files/upload`) now passes `ensure_parent=True` too. Tests:
  `tests/test_folder_upload.py`, `tests/folder_upload_ui_test.mjs`.
- [x] **Rebuilt v1.13 `.exe` (2026-12-27)** - `build_windows.py` built
  `dist/PS5-AIO-Studio-v1.13.exe` (15,260,540 bytes, SHA-256
  `619f6756becd843766e9c83a6a1d49851267537f5ae886b95fc6def2ded14c25`) and it replaced the
  asset on the same GitHub release `v1.13`; version stays 1.13.
- [ ] **Not run on the real PS5 or in a browser** - the folder picker and the nested upload
  were not tried with a console. Empty folders are not sent by the browser folder picker.

## App update check and self-update (v1.14, 2026-12-27)

- [x] **App update check sees a rebuilt `.exe`** - `ps5link/appupdate.py` compares the
  SHA-256 of the running `.exe` (`local_exe_sha256`, frozen builds only) with the GitHub
  release asset `digest` when the release tag matches `__version__`; `release_exe_asset`
  returns `{name, url, size, sha256}`. A different digest sets `rebuilt: true` and
  `update_available: true`; Settings then shows "A newer build of v1.14 is out." Tests in
  `tests/test_features_v16.py` and `tests/test_selfupdate.py`.
- [x] **Self-update** - `ps5link/selfupdate.py` with routes `GET /api/app/self-update`
  (job state, `can_self_update`) and `POST /api/app/self-update` (`{"restart": true}`),
  wired in `app.py` (`api_app_self_update`, `_restart_for_update`).
  The job downloads to `<exe folder>/<name>.part`, checks size and SHA-256 against the GitHub
  release digest, saves the new exe next to the running exe (`-new.exe` when the name is the
  running exe), starts it detached with `--run-app --no-browser --port <same port>` and
  `PYINSTALLER_RESET_ENVIRONMENT=1`, stops the host tool and this server, then exits.
  Refuses when not frozen. Settings > App updates gets a **Download and restart** button,
  progress text, error text and a page reload when the new server answers.
- [x] **Local checks** - 8 tests in `tests/test_selfupdate.py` (target name, SHA-256 and size
  checks, failed download cleanup, download + restart job, launch env, route args, restart
  order), `tests/selfupdate_ui_test.mjs`; full suite 462 Python tests OK, all 13 Node UI tests
  OK. Rebuilt exe smoke test: `/api/app/self-update` returned `can_self_update: true`,
  `/api/app/update` returned the release asset with the new SHA-256, the page HTML has the
  button, and a POST while up to date gave "You have the newest version of the app." A real
  `selfupdate.launch` of the new exe started it detached and it still answered after the
  starter exited.
- [x] **Real self-update check (2026-12-27)** - copied `dist/PS5-AIO-Studio-v1.13.exe` to a
  temp folder and started it on port 8797. `POST /api/app/self-update` downloaded
  `PS5-AIO-Studio-v1.14.exe` from the GitHub `v1.14` release next to it, the old server
  stopped, and the new v1.14 exe answered on the same port 6 s later (`/api/config` version
  1.14). The v1.13 exe update check returned `update_available: true` with the v1.14 asset;
  the v1.14 exe returned `update_available: false` with the matching SHA-256.
- [ ] **Not checked in a browser** - the Settings button, its progress text and the page
  reload after the restart were not viewed in a real browser. The launcher window was not
  checked.
- [x] **v1.14 Windows `.exe` and GitHub release (2026-12-27)** - `ps5link/__init__.py`
  bumped to `1.14`; `build_windows.py` built `dist/PS5-AIO-Studio-v1.14.exe` (15,266,694
  bytes, SHA-256 `91f25dcc62ba16299af4bc44f9311a5d15120252ceae17583b432473265b55b5`); published as GitHub release `v1.14`
  (`PS5-AIO-Studio v1.14 - Windows app`) with that file. An app on v1.13 or older sees the
  new version in Settings > App updates and can press **Download and restart**.
- [ ] **Not run on a real PS5** - the new exe and its update check were not tried with a
  console.

## App update banner and auto-install at start (v1.15, 2026-12-28)

- [x] **Check for app updates at start and Dashboard banner** - `init()` in `web/app.js`
  calls `checkAppUpdateOnStart()`, which runs `checkAppUpdate(null, {silent: true})` for
  `/api/app/update` and then `renderAppUpdateBanner(res)`. The Dashboard has
  `#app-update-banner` with `#app-update-banner-text`, `#app-update-banner-note` and
  `#app-update-banner-install`. When an update exists the banner shows "v1.15 is out -
  Download and restart" (or "A newer build of vX is out - Download and restart"), the
  current version, and a **Download and restart** button. The start check shows no toast.
  With no update the banner is hidden. In a source run the banner shows the version and the
  release link only.
- [x] **Auto-install app updates at start switch** - new setting `auto_update_app` (off by
  default; in `ps5link/settings.py` `DEFAULTS`, `BOOL_KEYS` and `EXPORT_KEYS`), Settings
  checkbox `#set-auto-update-app` "Install PS5-AIO-Studio updates automatically when the app
  starts (Windows .exe)". When the switch is on and a start check finds a newer version with
  a release `.exe`, `startSelfUpdate(null, {auto: true})` starts the same self-update route
  with no confirm and shows progress in the banner. Errors show in the banner and as a
  toast.
- [x] **Local checks** - `node --check web/app.js`, `node tests/selfupdate_ui_test.mjs`
  (banner text, hidden when up to date, source run, start check without toast, auto-install
  on with no confirm, auto-install off), `tests/test_selfupdate.py` (new
  `AutoUpdateSettingTest`: default off, save/load, export/import), full Python suite and
  all Node UI tests.
- [ ] **Not run on a real PS5 and not viewed in a browser** - the Dashboard banner and the
  Settings switch were not seen in a browser. The v1.15 exe update check was not tried on a
  console.
- [x] **v1.15 Windows `.exe` and GitHub release (2026-12-28)** - `ps5link/__init__.py`
  bumped to `1.15`; `build_windows.py` built `dist/PS5-AIO-Studio-v1.15.exe` (15,270,974
  bytes, SHA-256 `2a5562aba5bea2bcc2dce07a93b54a2891c08258d3606df4715f7dccb1c2857d`); published as GitHub release `v1.15`
  (`PS5-AIO-Studio v1.15 - Windows app`) with that file. An app on v1.14 or older finds
  the v1.15 release in Settings > App updates. Exe smoke run with a temp data folder
  (`--run-app --no-browser --port 8798`): `/api/config` returned version 1.15 and
  `auto_update_app: false`, the page HTML had `app-update-banner` and `set-auto-update-app`,
  and `/api/app/update` returned current 1.15 with no update (the v1.15 release did not
  exist yet at that moment).

## Safety, stability and jailbreak map pass (v1.16, 2026-12-28)

- [x] **Banner button text (browser check 2026-12-28)** - opened the v1.15 exe (temp data
  folder, port 8796) in the local browser. Up-to-date state: Dashboard banner hidden, no
  console errors, start check called `/api/app/update` 200. Update-available state (page
  answer stubbed in the browser for v1.16): banner shows "v1.16 is out - Download and
  restart", "You have v1.15. Running jobs stop during the restart. Open the release page"
  and the **Download and restart** button, and the Settings App updates card shows the
  same result. Found: the button label was dark on the purple button because `.notice
  span` set the color of every span in a notice. Fixed in `web/style.css` (`.notice .btn
  span, .notice .btn b { color: inherit; }`); the Settings switch
  `#set-auto-update-app` looked correct (off by default, label wraps over two lines). The
  Settings switch label "Check for app, payload and HEN updates when the app opens" now
  says "Check for PS5 app, payload and HEN updates when the app opens".
- [x] **Self-update safety and stability** - `web/app.js`: `finishSelfUpdate`, single
  update at a time (`state.selfUpdating`), both **Download and restart** buttons disabled
  while an update runs, auto-install writes "Updating to vX..." in the banner before the
  POST, restart wait 42 s (was 7 min), manual Settings check uses
  `/api/app/update?refresh=1`. `ps5link/appupdate.py`: answer saved for 10 minutes
  (`CACHE_SECONDS`, `clear_cache`), errors are not saved. `ps5link/selfupdate.py`: the
  download always asks GitHub fresh (`refresh=True`), new `wait_ready(port, timeout)`.
  `app.py`: `_restart_for_update` stops the server first, starts the new exe, waits up
  to 25 s for `/api/config`, and starts the old exe again when the new one does not
  answer; `GET /api/selftest` and `GET /api/selftest/write` need `X-Studio: 1`; a failed
  backup of the old PS5 payload now stops the install with a clear message. Tests:
  `tests/test_selfupdate.py` (restart order, old-exe fallback, cache, `wait_ready`),
  `tests/selfupdate_ui_test.mjs` (in-flight guard, banner progress, refresh).
- [x] **Jailbreak map checked (2026-12-28)** - live GitHub checks: `kstuff-ng` v1.06
  (26 December, 1.00 to 14.42, separate `kstuff-14xx.elf`; a start by autoloader can
  crash once, wait about 15 s or keep v1.05), ElKerninoStuff 0.1.6 (27 December, 14.00
  to 14.42; rest mode problems on 14.23 and 14.42 still reported), nexHEN v1.50,
  WebKit Autoloader v0.9.0 (Relapse offline), ElNino autoloader elnino-v1.0.7. `ps5link/firmware.py` now names kstuff-ng
  v1.06 and ElKerninoStuff 0.1.6; the ElKerninoStuff guide text in `catalogs/guides.json`
  and `resources.json` says 0.1.6. A reported Y2JB entry for 14.42 has no release (latest
  is 1.6), so it is not in the map. No PS5 15.xx firmware exists yet.
- [x] **Real-exe self-update tests (2026-12-28, temp folders, no PS5)** - release `v1.16`
  (id 501303800, asset id 960295794, 15,272,465 bytes, SHA-256
  `c8f55e2b2105e55bfea444a884c1d690ba3af3ba66aeee78284aefdbef24c1cb`). The first v1.16
  build failed the fallback tests: the update worker thread was a daemon and was killed
  when the server stopped, so the old exe never came back (test A v1.15 to v1.16 passed).
  Fixed in `ps5link/selfupdate.py` (`daemon=not restart`; test
  `test_restart_worker_is_not_daemon_so_the_restart_wait_and_fallback_can_run`), the exe
  was rebuilt and the v1.16 asset replaced. Re-test on the fixed exe: A v1.15 exe to v1.16
  in 5.2 s (download, SHA-256 match, same port, version 1.16, `auto_update_app` false);
  B garbage new exe, old v1.16 exe back in 3.1 s; C sleeping new exe that never answers,
  old v1.16 exe back in 31.3 s (25 s wait then relaunch). Temp test releases were deleted
  and `/releases/latest` is v1.16 again. Note: an earlier cleanup step of this test
  deleted the GitHub releases v1.0 to v1.11 by mistake (their tags still exist); only
  v1.12 to v1.16 releases remain.
- [ ] **Not viewed in a browser on v1.16/v1.17 and not run on a real PS5** - the banner
  color fix, the auto-install switch, the app header check, the firmware map on 13.40 and
  the failed-backup stop still need the short real-PS5 check (run it on the v1.17 exe).

## shsrv (shell server) hang guards (v1.17, 2026-12-28)

- [x] **Why srvshell.elf / shsrv stops answering** - investigation (source reading, nexHEN
  issue #180 and the earlier real-console record in this file): on nexHEN every TCP
  connect to port 2323 starts a short `sh` process on the PS5. Leaked `sh` processes fill
  the PS5 pipe memory (`kern.ipc.maxpipekva exceeded`, `[sh] TELNET_EV_DATA: Cannot
  allocate memory`), then shsrv accepts but never answers; a console reboot brings it
  back. The PC app has no socket leak. It added load: `/api/status` bare-probed 2323 on
  page open, Settings open and every Settings save; Find my PS5 probed 2323 on every
  scan; the self test probed it; the playtime tracker with ps5-exporter off called shsrv
  `ps` every 30 s. The old `kill -s 9` hang is already avoided (the app sends `kill -s
  KILL`), and PS4 launches do not use shsrv.
- [x] **Fixes** - `ps5link/shell.py`: `status(cfg)` remembers the last real `run`/`banner`
  answer (10 min, per address; no network call). `ps5link/console.py`: the `sh` row uses
  that cache (new `checked` and `lastError` fields), no bare probe. `ps5link/discover.py`
  and `app.py`: port 2323 removed from discovery. `ps5link/selftest.py`: no bare probe of
  2323; the real `ps`/`df` checks fill the port row. `ps5link/playtime.py`: `SHSRV_EVERY =
  300` s shsrv fallback, the last answer is reused in between; exporter online with no
  game is trusted (no shsrv call within the window). `web/app.js`: Shell server card
  shows "Not checked" when no real shell call happened in the last 10 minutes. Tests:
  `tests/test_shsrv_probe.py` (5), `tests/test_playtime.py` (2 new); 476 Python tests OK.
  Windows `.exe` release `v1.17` (id 501402937, asset id 960601632, 15,276,795 bytes,
  SHA-256 `671f5ef792658ebfe3c6d2dec94d6fe753d52534749a01df3e358fb33fb98b8d`).
- [ ] **Real PS5 check** - on 13.40 with nexHEN: count `sh` processes in `ps` before and
  after opening the app page several times (expect no growth from `/api/status`), check
  the Shell server card shows "Not checked" then On after Processes or Run full test, and
  watch whether shsrv still stops answering during a long session with the app open.
  **Update 2026-12-30:** the first six checks passed (see the section at the end); the
  long-session watch is still open.

## Shell server watch, leak test and 13.40 checks (source after v1.17, 2026-12-30)

- [x] **Shell server watch and leak test** - `ps5link/shellwatch.py` (new), `app.py` routes
  `GET /api/shellwatch`, `GET /api/shellwatch/file`, `POST /api/shellwatch/start`,
  `POST /api/shellwatch/stop`, `POST /api/shellwatch/leak` (needs `confirm: true`),
  card "Shell server watch (find the stall)" on the Processes page (`web/index.html`,
  `web/app.js`). One real `ps` call per tick (15 to 600 s, default 60 s); each record in
  `data/logs/shell-watch-*.jsonl` has time, delay, error, process count, the `sh` rows
  with PID and state, `shsrv` count and kernel log hits. The kernel log is scanned every
  second between samples and keeps only error lines about pipe memory or shsrv failures
  (`maxpipekva`, `Cannot allocate memory`, `TELNET_EV_DATA`, `cannot fork`, ...), not the
  routine `serve_sh` lines. The leak test opens bare connections to port 2323 on purpose
  and compares the `sh` count before and after. Tests:
  `tests/test_shellwatch.py` (11, OK); `py_compile` OK; `node --check web/app.js` OK;
  `node tests/process_guard_ui_test.mjs` OK. Card viewed in the browser on source with a
  failed sample and on the real PS5 with an OK sample (Start, Stop, note, sample list,
  Download log link shown; download file checked over HTTP on the fake-data run).
- [x] **Real PS5 checks (13.40, CFI-2015, nexHEN, source app v1.17 + watch)** - nexHEN was
  not running (only port 9021 open), so `nexHEN-PS5.elf` was sent from the PC library to
  the ELF loader; FTP 2121, PKG 9090, klog 3232 and shsrv answered with 94 processes
  (`shsrv.elf` PID 104). (1) Dashboard update banner hidden; Settings **Check for app
  updates** said "You have the newest version (v1.17)." (2) Settings switch **Install
  PS5-AIO-Studio updates automatically when the app starts** was off by default; switched
  on, **Save and test** saved `auto_update_app: true`; still on after a page reload and
  after an app restart (config `true`); switched back off and saved (`false`). (3)
  `GET /api/selftest` without `X-Studio` returned 403; with the header: 15 pass, 1 warn
  (`autoload.txt`, expected), 0 fail, 4.0 s; `port-sh` and `sh-ps` filled by the real `ps`
  and `df` calls; klog connected with 400 lines in the buffer. (4) `GET /api/firmware`:
  13.40 from the shsrv banner, WebKit Autoloader (Relapse), kstuff-ng v1.06, nexHEN.
  (5) Fresh app, before any shell call: Shell server card "Not checked" (`checked: false`);
  after opening Processes: "On"; all six service cards "On". (6) Six `/api/status` calls:
  process count stayed 94, one `sh` row. Each real `ps` call showed one `sh` (new PID each
  time: 106, 113, 115, 117, 119, 121, 143, 149), so it exits after the call.
- [x] **Leak test result (10 bare connects, real PS5)** - before: 1 `sh` (PID 121, SLEEP);
  after: 1 `sh` (PID 133, SLEEP); delta 0; `connects: 10`; no connect errors. Kernel log
  showed `serve_sh: accepted connfd 16`, `calling elfldr_spawn`, `elfldr_spawn returned,
  closing connfd` for each connect and no pipe-memory errors. So on this nexHEN build a
  bare connect does **not** leave a `sh` behind. The earlier `sh` leak theory is not
  confirmed; the cause of the long-session stall is still open. The shsrv shell is
  restricted (`uname`, `sysctl`, `vmstat`, `/proc/meminfo` are not allowed; the kernel log
  says the command "is not approved"), so the kernel log is the sensor for pipe memory.
- [ ] **Catch the long-session stall** - the watch was started at 60 s on the real PS5 and
  left running in the source app on port 8795
  (  `data/logs/shell-watch-20261229-211948.jsonl`; sample 1: OK, 698 ms, 94 processes,
  1 `sh`, no kernel log hits). Keep the app open (or use the Processes page) until shsrv
  stops answering; then **Download log**. The log shows the `sh` count trend, the failing
  sample time and any `maxpipekva` / `TELNET_EV_DATA: Cannot allocate memory` kernel lines
  with their time, and whether shsrv kept accepting connects.
  **Update 2026-12-30:** file `shell-watch-20261229-211948.jsonl` ran to 53 samples (all OK,
  0 errors, no klog hits). The app was restarted on the split code at 22:12 and a new watch
  ran in `shell-watch-20261229-221226.jsonl` (18 samples, all OK). Restart nexHEN while the
  watch ran (22:14:10, `nexHEN-PS5.elf`): the next sample at 22:14:28 was OK (441 ms,
  94 processes, 1 `sh`, 1 `shsrv`, no klog hits) and nexHEN kept running. The app was
  restarted again at 22:30 (one-press jailbreak + selftest fix); the watch now runs in
  `shell-watch-20261229-223011.jsonl` at 60 s. No stall seen yet.
  **Update 2026-12-30 (later):** 830 samples, 0 errors, 0 kernel log hits; still running.

## More source work after v1.17 (2026-12-30)

- [x] **Update banner close button** - `web/index.html` `#app-update-banner-dismiss`,
  `web/app.js` `renderAppUpdateBanner` hides the banner when the same update was closed
  and saves the update identity (version, rebuilt flag, asset name, SHA-256) in
  `localStorage` under `ps5aio.updateBannerDismissed`. A new version or build shows the
  banner again. While an update runs, the banner stays visible and the close button is
  hidden and disabled. Storage errors are ignored. Tests in
  `tests/selfupdate_ui_test.mjs`; all 13 Node UI tests OK.
- [x] **Watch log summary** - `ps5link/shellwatch.py` `summarize(records)`; `status()`
  adds `summary`: sample/OK/error/leak counts, first and last time, first failure
  (time, error, `sh` count, processes, `sh` rows, klog hits), `shCount` first/last/max,
  `shGrew`, `shsrvChanged`, klog hit count/keywords and a verdict text. Uses all records
  kept in memory (up to 200). 9 new tests in `tests/test_shellwatch.py` (20 OK).
  **Review pass:** the Processes page now shows the summary in a `SUMMARY` block above
  the sample list (`#shellwatch-summary`): counts and time range, sh trend (`GROWING`
  when it grew), klog hits and keywords, the first failure (error, `sh` rows, klog
  lines) and the verdict. `tests/shellwatch_ui_test.mjs` checks the block and the API
  wiring. Not viewed in a browser yet. The app on port 8795 runs the old code until it
  is restarted (a restart ends the current watch job in memory; the log file stays).
- [x] **app.py split** - 4,391 to 1,083 lines. Route handlers moved unchanged into
  `ps5link/routefiles.py` (`FilesMixin`), `ps5link/routestore.py` (`StoreMixin`),
  `ps5link/routelive.py` (`LiveMixin`) and `ps5link/routedump.py` (`DumpMixin`);
  `ps5link/webutil.py` holds shared helpers and constants. `Handler` inherits the
  mixins; `do_GET`/`do_POST`, self-update and `main()` stay in `app.py`. `app.py`
  re-exports shared names and keeps the old `Handler` attributes, so tests pass
  unmodified. Smoke run on port 8794 with a temp data folder (main routes 200, POST
  without header 403, unknown route 404). Review pass: all 113 moved `Handler` methods
  match the old `app.py` text (only `do_GET`/`do_POST` gained the shellwatch routes);
  unused imports removed from `app.py`, `routestore.py`, `routelive.py` and
  `routedump.py`.
- [x] **Tests for modules that had none** - `tests/test_modules_extra.py`: 66 tests
  (`history.py` 14, `media.py` 16, `pkg.py` 36). No bugs found. Noted, not changed:
  `pkg.action` truncates a float item number to an integer; the
  `media.delete_capture` empty-name branch cannot be reached because
  `ftpclient.norm()` already removes a trailing slash.
- [x] **v1.17 exe checked on the real PS5 (2026-12-30)** - `dist/PS5-AIO-Studio-v1.17.exe`
  with a temp data folder on port 8798: `/api/config` version 1.17, `auto_update_app`
  false; `/api/selftest` 403 without `X-Studio`, with the header 15 pass / 1 warn
  (`autoload.txt`) / 0 fail in 5.9 s; `/api/firmware` 13.40, WebKit Autoloader
  (Relapse), kstuff-ng v1.06, nexHEN running; all 6 services up and the shell row
  `checked: true` with no error. `/api/shellwatch` 404 and no shellwatch card in the
  page (expected: the watch is source only). Read-only calls only; temp folder and exe
  process removed; the source app on 8795 was not touched.
- [x] **Banner close button viewed in the browser (2026-12-30)** - see the last section.
  The summary block was viewed later on the real PS5 sample (see the last section).

## Watch summary in the browser, stall check and second agents round (2026-12-30)

- [x] **Watch summary viewed in the browser (real PS5)** - source app restarted on the new
  code (port 8795, real data folder), watch started at 60 s, then restarted again at 22:30
  for the one-press jailbreak code (`shell-watch-20261229-223011.jsonl`). Processes page
  showed the `SUMMARY` block above the sample list: counts and time range, `sh count 1 -> 1
  (max 1)`, `VERDICT` line, sample line (`OK 515 ms processes 94 sh 1`), Stop watch and
  Download log shown, no browser console errors. Nothing needed a fix.
- [x] **Stall check and Restart nexHEN test** - no stall in 71 samples across the two watch
  logs before the 22:30 restart (53 + 18 samples, 0 errors, 0 kernel log hits; klog had no
  `maxpipekva` or `TELNET_EV_DATA` errors). Restart nexHEN from the HEN page at 22:14:10
  while the watch ran: next sample at 22:14:28 OK (441 ms, 94 processes, 1 `sh`), nexHEN
  still running. So Restart nexHEN did not stall shsrv in this run. Reload ShellUI is a PS5
  toolbox action on the console loopback only; the app cannot press it. The earlier stall
  (2026-12-24) came after a PS4 launch over shsrv and `kill -s 9` checks, with pipe-memory
  errors in klog; the app avoids both paths now.
- [x] **One-press jailbreak card viewed in the browser** - temp data folder app on port
  8798: card title, Start button, PC IP line, 3 steps and the note ("No host tool is
  downloaded yet...") showed; the only console message was the expected 400 from
  `/api/status` with no PS5 address in the temp config. Not tested with the real host.
- [x] **`selftest` bug fixed** - when the FTP login failed, `run()` added the "FTP login and
  /data" row twice; `_skip_ftp_rows()` now adds only the three dependent rows. 43 tests in
  `tests/test_modules_extra2.py` (`dumpcheck` 12, `forge` 15, `selftest` 16). Noted, not
  changed: `dumpcheck` caps zero-byte file names at 20 and reports that capped count;
  `dumpcheck.start()` shows a missing folder only in the job error;
  `forge._pick_asset` matches only `-<os>-<arch>[.exe]` asset names.
- [x] **Checks** - `py_compile` OK, `import app` OK, full Python suite 618 tests OK,
  `node --check web/app.js` OK, all 15 Node UI tests OK.
- [x] **Review of the one-press jailbreak, selftest fix and extra tests (2026-12-30)** -
  two small bugs fixed in `ps5link/autoloader.py`: (1) `called_in` is now kept once seen;
  before, a long host log pushed the first "PS5 is talking to us" lines out of the 6,000
  character tail and the card went back to "Waiting for your PS5"; (2) `oneclick_start()`
  clears the old watch before it starts the host, so a failed start no longer keeps an
  old offset; `called_in` resets when the host stops. `ps5link/selftest.py`: `client.__exit__`
  in the `finally` of `_ftp_checks()` is wrapped, so a close error no longer breaks the
  report. 3 tests added (`test_called_in_is_kept_when_the_log_grows`,
  `test_start_failure_clears_the_old_watch`, `test_ftp_close_error_keeps_the_report`).
  The rest of the reviewed code and the tests in `test_modules_extra.py` and
  `test_modules_extra2.py` looked correct; no other change.
- [x] **Trophies, Telemetry, Playtime cards and banner close button viewed in a browser
  (2026-12-30)** - temp data folder app on port 8798 (copy of `config.json` and
  `ps5-exporter.elf` only), real PS5 read-only calls; temp folder removed, temp app
  stopped, the app on 8795 was not touched.
  - Empty states: Telemetry "No samples yet" / "No playtime recorded yet"; cards drew
    with no browser console errors.
  - Telemetry: exporter started from the Monitor card (94 -> 95 processes), 2 samples
    taken: 52.0 C, fan 12.8 %, CPU 5.0 %, power 42.1 W, 60 fps, game PPSA47989; stats
    and list shown right.
  - Playtime: started at 30 s, tracked PPSA47989 for 2 min 29 s (1 session), history
    line shown; after Stop the pill went back to "Stopped" and the time stayed.
  - Trophies: scan showed 4 folders for 4 users (2 users x PS5 `nobackup` and PS4
    `data`), sizes 256 KB / 22.0 MB / 101 KB / 12.0 MB; "Trophy backups on this PC"
    empty (0).
  - Banner close button: no real update exists for source v1.17, so a fake update
    (`1.18.0`) was passed to `renderAppUpdateBanner()` in the page. Banner showed with
    the X button; click hid it and saved `ps5aio.updateBannerDismissed`; it stayed
    hidden after a page reload for the same release; a new build hash showed it again.
    Test entry removed from `localStorage` after the check.
  - Stopped only `ps5-exporter.elf` (PID 1582): back to 94 processes, 9100 closed.
  - Not checked this way: a real GitHub update notice (needs a newer release than 1.17).
- [x] **Checks after the fixes** - `py_compile` OK, full Python suite 621 tests OK
  (618 + 3 new), all 15 Node UI tests OK, `node --check web/app.js` OK.

## Parallel agents round: watch recovery, save schedule, UI wiring, one-click readiness (2026-12-30)

- [x] **Browser review of the never-viewed cards (temp app 8798, real PS5 read-only)** -
  firmware card (13.40, chain, tools; it shows the console serial as before), autoload.txt
  builder/package block, Game patches cards on the Cheats page (13 patch files, 16
  installed titles, correct empty state for an installed title with no file), HEN snapshot
  card (empty state), Saves & Media bulk backup card (0 saves on the console), Live cheats
  card (`ps5debug-NG not ready`), Settings app update card (`You have the newest version
  (v1.17).`, install button hidden), Monitor stale notice (did **not** happen again: the
  next poll hid it; only a cosmetic `13.590.001` vs `Firmware 13.40` text difference on the
  Console tile). Browser console showed one 400 from `/api/hen/etahen` and `/api/hen/onionhen`
  while those HENs are not running (expected). Found and fixed: the HEN restart card said
  Ready and enabled the button when `nexHEN-PS5.elf` was not in the PC payload library.
  Temp app stopped, temp folder removed, 8795 untouched.
- [x] **One-press jailbreak preflight and finish check** - `ps5link/autoloader.py` adds
  `preflight`, `ready`, `console_ready`, `console_port`, `finish_message` to
  `GET /api/autoloader/oneclick`; card shows a preflight list (`#oneclick-preflight`) and a
  finish line (`#oneclick-finish`). **Review fixes:** the first version checked port 53 with
  a TCP connect (the host serves DNS on UDP only) and port 443 with a TCP connect, which
  made the host write `[TLS ] handshake FAILED` and the `handshake` match set `called_in`
  with no PS5. Now only `[TLS ] handshake ok` counts, PC ports come from the host log
  listening lines, stale log lines are ignored while the host is stopped, and the detail
  text is clear when a port is not reported. Tests: 30 in `tests/test_autoloader_oneclick.py`,
  `tests/jailbreak_oneclick_ui_test.mjs`; preflight list viewed in the browser (temp data
  folder: host tool and running red, ports red, PS5 address green). **Ready for the manual
  test; do not press Start until you want to test it on the PS5.**
- [ ] **Manual one-press jailbreak test (when you are ready)** - steps: (1) Settings: PS5
  address set; (2) Jailbreak page: `Host tool (.py)` downloaded; (3) press **Start and wait
  for my PS5**, allow the Windows firewall/admin prompt for ports 53 and 443; (4) preflight
  turns all green (running, port 53, port 443, PS5 address); (5) set the PS5 DNS to the PC
  address shown and open Settings > User's Guide on the PS5; (6) the card turns green and
  the finish line says the chain is running on the TV; (7) when the ELF loader (9021)
  answers, it says the jailbreak finished; (8) press **Stop** when done. Check `host.log`
  in the card if any line is red. Not run yet.
- [x] **Watch stall alerts and optional shsrv auto-restart** - `ps5link/shellwatch.py`:
  failed sample writes an `alert` record to the JSONL and keeps `alerts` (last 20),
  `lastAlert`, `alertCount` in the job; with `shellwatch_auto_restart` on (new bool in
  `ps5link/settings.py`, default off) it sends a local `shsrv*.elf` from `data/payloads`
  through `payloads.send()` once per 10 minutes and records `restart` records, `restarts`,
  `lastRestart`. No download, no send when off, never probes 2323 bare. Processes card now
  has the switch `#shellwatch-auto-restart` and an `#shellwatch-alerts` block; the sample
  list marks `alert`/`restart` records. `summary` has `alerts` and `restarts`. Tests: 28 in
  `  tests/test_shellwatch.py`, `tests/shellwatch_ui_test.mjs`; browser: switch saved to
  `config.json`, watch started/stopped on a temp app, fake alert block drawn right. Note:
  the watch reads the switch at start, so the switch is locked while the watch runs.
  **Not tested:** a real stall and whether sending shsrv to 9021 brings shsrv back.
- [x] **Scheduled save backup** - new `ps5link/savesched.py`, routes `GET
  /api/saves/schedule`, `GET /api/saves/schedule/job`, `POST /api/saves/schedule/start`
  `{everyHours}` (1..168, default 24), `POST /api/saves/schedule/stop`; state in
  `data/save-schedule.json`, resumes after an app restart. Reuses `savebulk.start()`
  (read-only on the PS5, one backup at a time); a skipped tick retries after 60 s instead
  of waiting a full period (review fix). UI: "Scheduled save backup" card on Saves & Media
  (`#savesched-pill`, `#savesched-hours`, `#savesched-start`, `#savesched-stop`,
  `#savesched-refresh`, `#savesched-note`). Tests: 20 in `tests/test_savesched.py`,
  `tests/savesched_ui_test.mjs`; browser on temp app: Start ran the first backup (0 saves
  on the console), next run shown, Stop turned it off. **Not tested** with real saves on a
  real PS5; a GET of the status can resume a saved schedule after an app restart (by
  design).
- [x] **Other UI fixes** - HEN restart card disables the button and says `nexHEN-PS5.elf`
  is missing (`ps5link/hens.py` `restart_file`/`restart_ready`, `tests/hen_restart_ui_test.mjs`;
  Python test added in the review entry below); Saves & Media empty list says "No save data
  on the PS5 yet" when FTP is fine.
- [x] **Backend review** - fresh-eyes review of the new backend found the port 53/443 and
  `handshake FAILED` bugs (fixed above) and the save-schedule busy/skip and stop-race
  issues (fixed above). Other notes: a real shsrv send can block a watch tick up to about
  10.5 s; the auto-restart cooldown is set even when no local shsrv file exists.
- [x] **Watch on 8795** - still active during this round: 830 samples, 0 errors, no stall.
- [x] **Checks** - `py_compile` OK, full Python suite 664 tests OK, `node --check web/app.js`
  OK, all 17 Node UI tests OK.
- [x] **Review of the UI wiring and browser-check changes (2026-12-30)** - fresh-eyes pass
  over the watch switch/alerts block, the scheduled save backup card, the HEN restart fix
  (`web/app.js`, `web/index.html`, `ps5link/hens.py`): (1) the watch card no longer makes
  an extra `/api/config` call on every Processes visit; it uses the config loaded at app
  start. (2) The auto-restart switch is now disabled while the watch runs, because the
  watch reads it at start; the title says so. (3) Start/Stop of the save schedule now
  waits for one status reload instead of two renders. (4) New Python test
  `test_detect_reports_restart_ready_from_the_pc_library` in `tests/test_features_v15.py`
  covers `restart_ready`/`restart_file` (missing file, folder with the same name, other
  letter case). (5) Source version bumped to **1.18** (`ps5link/__init__.py`). Committed
  and pushed to `main`.
- [x] **Checks after the review** - `py_compile` OK, full Python suite 665 tests OK,
  `node --check web/app.js` OK, all 17 Node UI tests OK.

## Real PS5 backup tests (2026-12-30)

Live run on the test console (firmware 13.40, nexHEN) with the v1.18 source app on this PC
(real data folder, port 8795). The shell watch stayed active the whole time (95 samples,
0 errors, no stall). Every backup feature that saves to the PC was tested once against
the real console.

- [x] **Trophies backup** - `POST /api/trophies/scan` found 4 folders in 2 console users:
  PS5 `trophy2/nobackup` and PS4 `trophy/data` for each. `POST /api/trophies/backup` copied
  all 4 folders (39 files, 36,019,127 bytes / 34.4 MB) to `data/backups/trophies/...`.
  All 39 files matched the PS5 by SHA-256 on a second read; the backup stays on the PC.
- [x] **Save backup, restore and schedule** - the console had no save folders at first.
  Restored the PC backup `PPSA21783` (Final Fantasy Tactics, 6 files) to the console:
  3 rows added to `savedata.db` in place, old DB copy kept in `data/backups/savedata/`.
  Single backup: 6 files, 72,351,744 bytes. The Minecraft dump below created a new
  Minecraft save (`PPSA17221`, 2 files); bulk backup with refresh saved 2 saves, 8 files,
  284,033,024 bytes (270.9 MB). Scheduled backup (24 h): started at 14:24:15, first run at
  14:25:36 returned `lastResult: ok` with the same 2 saves, 8 files, 284,033,024 bytes;
  then **Stop** set `enabled: false` in `data/save-schedule.json`. All 8 save files on the
  PC matched the console by SHA-256.
- [x] **Game dump and Save to PC** - started PS5 App Dumper from the PC library: the old
  PS5 file was kept in `data/backups/20261230-135706-ps5-app-dumper_v2.10.elf` (payload
  backup to the PC), the payload was sent to the ELF loader and found on port 8081.
  Dumped Minecraft (`PPSA17221`) to `/data`: `PPSA17221-app0_Minecraft`, 1,202,339,039
  bytes, state `done`. **Save to PC** copied 32,402 files (1.1 GB, `verified: true`, "The
  sizes match the files on the PS5") to `data/dumps/` with the `.dump-info.json`; 8
  spot-checked files (including `eboot.bin`, 261,725,804 bytes) matched the PS5 by
  SHA-256. The copy took about 23 minutes because of the file count. App Dumper was
  stopped after the test.
- [x] **Store safe app update and cleanup** - Padrino Store v1.84 (01.084.000) updated to
  v1.86 (01.086.000) with `POST /api/updates/apply`: 9,732 files, metadata refreshed
  (9 files; `/user/appmeta/PPSA99059/param.json` and `/user/app/PPSA99059/sce_sys/param.json`
  show 01.086.000), old copy kept at `/data/ps5-aio-studio-backup/PPSA99059` (v1.84).
  The request took about 13 minutes (9,732 files over FTP) and has no progress line in the
  API. **Delete all backups** removed 2 old copies (RecompStore v3.0 and Padrino Store
  v1.84, 185,741,701 bytes) and the backup root. The update left an empty
  `/data/ps5-aio-studio-staging` root; it was removed, and `ps5link/routestore.py` now
  removes the empty staging root after a failed or finished update and reports any old
  copy that could not be removed (4 tests in `tests/test_store_update_cleanup.py`).
- [x] **Media download and settings export** - `/api/media?kind=all` listed 8 captures
  (4 photos, 4 clips); one JPG downloaded byte for byte (189,851 bytes). Captures download
  one file at a time; there is no "back up all captures" job. Settings export JSON
  (`kind: ps5-aio-studio-settings`) imported back and kept host, ports and consoles.
- [ ] **USB copy helper** - not tested: no USB drive was connected (`/api/usb/drives`
  returned no drives, `df` showed no `/mnt/usb0` mount). The `to_usb` screenshot test
  failed on the first upload with FTP 550 (missing mount folder) and wrote nothing.
  Connect a USB drive as `usb0` and run this test again.
- [x] **Cleanup on the PS5** - test dump folder `PPSA17221-app0_Minecraft` (32,402 files,
  2,066 folders) and its info file removed (the Files page deletes only empty folders, so
  a script removed the tree over FTP in 6.5 minutes); `/data/homebrew/ps5-app-dumper/dumps`
  holds only the earlier Farming Simulator 25 dump and `log.txt`. App Dumper payload
  stopped (102 process rows: 94 before the test plus the Minecraft game processes). Left
  on purpose: Minecraft is still open on the console (`eboot.bin`, `PPSA17221`) - close it
  from the PS5; `/data/padrino-update` (1.84.zip and folders, Padrino's own updater) and
  `/data/homebrew/PPSA21783.exfat` (17.8 GB, there before the test) were not touched.
- [x] **Saves now on the console** - the restored Final Fantasy Tactics save (`PPSA21783`)
  and the new Minecraft save (`PPSA17221`) are on the PS5 and backed up on the PC. Close
  and open Padrino Store to see v1.86, and open the game to see the restored save;
  restart the PS5 only if the old app version or a missing save still shows.
- [x] **Checks** - `py_compile` OK, new cleanup tests 4 OK, full Python suite 669 tests OK.
  The fix shipped in `PS5-AIO-Studio-v1.18.exe` (see the next section).

## v1.18 release (2026-12-30)

- [x] **Windows `.exe` release `v1.18`** - `PS5-AIO-Studio-v1.18.exe` (15,326,493 bytes,
  SHA-256 `1b2a59a1414bf38873f57b20478b7f27c60bd9b46d5f5d8617f1fca7df18ab04`) is attached
  to the GitHub release `v1.18` (`PS5-AIO-Studio v1.18 - Windows app`; release id
  504695322, asset id 974908069). It was built from commit `dbdaec0` with `python
  build_windows.py` and includes the Store update cleanup fix. The exe started with a
  temp data folder on port 8798 and `/api/config` returned version 1.18. `main` and tag
  `v1.18` point to `dbdaec0`.

## v1.19 - Stall tools, save safety, job progress, cleanup and release (2026-12-31)

- [x] **Shell watch: Restart shsrv now** - `ps5link/shellwatch.py`: `restart_now(cfg,
  confirm=False)` sends a local `shsrv*.elf` from `data/payloads` over the ELF loader on
  demand (no download, no bare port 2323 connect). It shares the 600 s cooldown with the
  auto-restart, writes a `restart` record with `manual: true`, and `status()` adds
  `canRestart` and `restartFile`. Route `POST /api/shellwatch/restart` (confirm true).
  Tests: 8 in `tests/test_v119_watch.py`. Live: status showed `canRestart: true`,
  `restartFile: shsrv-ps5.elf`; the send itself was not pressed.
- [x] **Save safety** - `ps5link/saves.py`: `delete_ps5(cfg, user, platform, title_id,
  confirm=False)` makes a fresh PC backup first and deletes nothing if that backup fails,
  then removes the save folder over FTP (path stays under the save folder).
  `ps5link/savedb.py`: `remove()` copies `savedata.db` to `data/backups/savedata/`, deletes
  only that title's rows, runs `PRAGMA integrity_check` and writes the DB in place (PS4
  saves are not changed). `delete_backup` now raises `SavesError` when a folder cannot be
  removed. Restore verifies every uploaded file size, ends in `state: error` on a mismatch
  and returns `restartHint`. Route `POST /api/saves/delete-ps5`. Tests: 17 in
  `tests/test_save_safety.py`. Live 2026-12-30 (temp data, port 8796): `PPSA21783` delete
  HTTP 200 in 43.6 s, `backupFiles: 6`, `backupBytes: 72,351,744`, `remoteFiles: 6`,
  `dbUpdated: true` (3 rows removed, DB copy kept); `/api/saves` then listed only
  `PPSA17221`; restore from the PC backup (`POST /api/saves/restore`) finished in 9 s with
  "every file matched the backup size" and `restartHint`; final `/api/saves` showed both
  saves again. `PPSA17221` was not touched. Guards checked live: no user and `confirm:
  false` both refused.
- [x] **Progress and resume for long jobs** - `ps5link/routestore.py`: module-level store
  update job (state, item, done/total, bytes/totalBytes, speed, eta, percent, message,
  error, ok, updated/failed, items) filled by `install_app_zip` through a new
  `_upload_tree_report` and `PS5FTP.upload(progress=...)`; `GET /api/updates/apply/job`
  returns it while the blocking `POST /api/updates/apply` runs. `ps5link/dumper.py`: copy
  status adds `doneFiles`, `doneBytes`, `percent`; resume keeps files already on the PC
  with the same size and the final size check is unchanged. Tests: 7 in
  `tests/test_v119_jobs.py`. Live test on NFS Black Box v0.10 to v1.0.10 (1,837 files,
  328 MB): two API runs filled the progress job during the upload (run 1: 10 poll points,
  5 distinct `done` values up to 92/1837, 57.4 MB of 697.6 MB; run 2: 33 poll points, 22
  distinct `done` values up to 345/1837, 316.2 MB, percent up to 45), but both stopped
  with `updated: 0, failed: 1` and an upload error shown as `PS5 FTP error: [Errno 22]
  Invalid argument: '<local temp file>'` on two different local files; the console was
  not changed. The same `install_app_zip` code then completed in a direct in-process run
  with the same ZIP (1,837 files, 569 s, `installed_version: v1.0.10`, `updated: True`),
  so the app on the console is now v1.0.10 and no longer listed in `/api/updates`; the
  earlier failure did not repeat and its root cause is still open. Fix after the test:
  `ps5link/ftpclient.py` `upload()` opens the local file outside the FTP error block and
  reports a local read error as "Cannot read the local file <name> on this PC: ..."
  (test in `tests/test_v119_release.py`). Live API runs for `MihawkOS
  10.0.0-alpha-10` are not done (alpha left alone).
- [x] **USB mount check and media backup-all** - `ps5link/usbcopy.py`: `_check_mounted`
  checks the mount against shsrv `df` before any write and gives a clear message when the
  USB drive is not mounted; folder create errors are wrapped. `ps5link/media.py`:
  `start_backup(cfg, kind)` saves every capture to `data/backups/media/<stamp>/` with size
  check, SHA-256 per file, progress, cancel and `index.json`. Routes
  `POST /api/media/backup/start`, `GET /api/media/backup/job`,
  `POST /api/media/backup/cancel`. Tests: 15 in `tests/test_media_backup.py`. Live: 8
  captures, 88.1 MB, `index.json` has 8 files and 8 SHA-256 values. A real USB drive was
  not connected, so the drive copy itself is still not tested live.
- [x] **Full backup wizard** - new `ps5link/backupall.py` and `ps5link/routebackupall.py`:
  `POST /api/backup-all/start`, `GET /api/backup-all/job`, `POST /api/backup-all/cancel`.
  Steps in order: trophies, saves (bulk job), settings JSON, game list JSON, PC size
  summary; a failed step marks the rest skipped. Tests: 14 in `tests/test_backupall.py`.
  Live (temp data): done, `ok: true`, 4 trophy folders (39 files, 34.4 MB), 2 saves (8
  files, 284,033,024 bytes), `settings-20261230-200806.json`, 1 game in the list, 305.2 MB
  total, about 2.5 minutes (the saves step shows no per-file progress inside the wizard).
- [x] **PS5 cleanup tool** - new `ps5link/ps5clean.py` and `ps5link/routeclean.py`:
  `GET /api/cleanup/preview`, `POST /api/cleanup/start`, `GET /api/cleanup/job`. Only
  `/data/ps5-aio-studio-staging`, `/data/ps5-aio-studio-backup`,
  `/data/homebrew/ps5-app-dumper/dumps` (folders with `.dump-info.json` or `eboot.bin`) and
  `dumper/*.part` are listed; delete needs `confirm: true` and paths from a fresh preview;
  links are never followed. Dump size comes from the info file and file count is capped
  (5 s) so a big dump does not stall the preview. Tests: 13 in `tests/test_ps5clean.py`.
  Live: preview went from 60 s (full walk of an 18,814-file dump) to 6.4 s; it listed the
  leftover staging token `6ae4c271bfa6` (809 files, 410.9 MB), the old app copy
  `PPSA99403` (200 files, 77.3 MB) and the user's Farming Simulator 25 dump (left alone).
  Delete of the two app leftovers freed 488,192,540 bytes with 0 errors; then the empty
  staging root was removed and the preview showed only the user's dump. Guards checked
  live: `confirm: false` and a path outside the allowlist were refused.
- [x] **Backup health and schedule alerts** - new `ps5link/backupcheck.py` and
  `ps5link/routebackupcheck.py`: `POST /api/backups/verify/start {kind, deep}`, `GET
  /api/backups/verify`. Quick check uses saved metadata and the last manifest; deep check
  hashes every file and writes `data/backups/hash-manifest/<kind>.json`. Last result in
  `data/backups/backup-check.json`. `ps5link/savesched.py`: `alerts` (max 20) for failed,
  missed (on resume) and recovered runs, old state files load as `[]`. Tests: 25 in
  `tests/test_backupcheck.py`, 31 in `tests/test_savesched.py`. Live (temp data): quick
  saves 2 backups/8 files/284,033,024 bytes and trophies 4/39/36,019,127 bytes, 0 missing,
  0 changed; deep check `ok` and saved hashes for saves, trophies and dumps.
- [x] **Storage overview** - new `ps5link/storage.py` and `ps5link/routestorage.py`:
  `GET /api/storage/overview?refresh=1` (60 s cache). Read-only: console `df` free/used,
  top `/data` folders over FTP with caps, PC folder sizes and disk free. Tests: 15 in
  `tests/test_storage.py`. Live: console reachable, 417.3 GB free / 404.2 GB used / 872.7
  GB total; `/data/homebrew` 16.81 GB (size capped).
- [x] **Redacted bug report** - new `ps5link/bugreport.py` and
  `ps5link/routebugreport.py`: `GET /api/bugreport` and `GET /api/bugreport.txt` (plain
  text download). Sections: version, OS/Python, non-secret settings, watch summary, last
  watch lines, last kernel log problem lines. `redact()` removes IPv4/IPv6, MAC, email,
  serial/account-like tokens, user paths and long hex tokens (keeps SHA-256 and PIDs); a
  final self-check replaces any leftover IPv4/email. Cap 200 KB. Tests: 12 in
  `tests/test_bugreport.py`. Live temp app: 1,225 bytes, no IP found.
- [x] **Web UI and routes** - routes wired in `app.py` for all new endpoints; UI cards and
  buttons on Processes (Restart shsrv now), Saves & Media (Delete on PS5, restart hint,
  Back up all captures, Back up everything, Backup health, schedule alerts), Files (Clean
  PS5 leftovers), Dashboard (Storage), Settings (bug report download), Store update
  progress line and Game Dump copy progress. New `tests/v119_ui_test.mjs`. The UI was not
  viewed in a browser.
- [x] **Checks and release** - `py_compile` OK, `node --check web/app.js` OK, 807 Python
  tests OK, 17 Node UI test files OK. Version bumped to **1.19** (`ps5link/__init__.py`).
  `PS5-AIO-Studio-v1.19.exe` (15,415,519 bytes, SHA-256
  `031513f8d33fe248d5e1a04f50f3512f21b1cbdb2840c2f96b5d8be02f0667d2`) built with `python
  build_windows.py`; started with a temp data folder on port 8798: version 1.19, `/api/
  cleanup/job` and `/api/backup-all/job` returned 200, the page served the cleanup card.
  Attached to the GitHub release `v1.19` (`PS5-AIO-Studio v1.19 - Windows app`).
- [ ] **Still open after v1.19** - the long-session shsrv stall cause; a real shsrv restart
  send; the PC-side upload error seen in the two API update runs (`[Errno 22]` on local
  temp files; the improved message is in v1.19); USB copy with a real USB drive; save
  delete failure paths on a real console; the one-press jailbreak real test (needs the host
  on ports 53/443, the DNS change on the PS5 and a console restart); etaHEN/OnionHEN live
  checks on those HENs; a heavy game dump and a full-size dump compare; a nexHEN restart
  test; and viewing the new UI cards in a browser.

## v1.20 - Update progress fix and launcher swap after an update (2026-12-31)

- [x] **Self-update progress display** - `web/app.js` `watchSelfUpdate()`: a failed
  `/api/app/self-update` poll, or a job state `idle`, `done` or missing after the start,
  counts as the restart step. The page shows "Restarting with the new app..." and no
  longer keeps the last download percent. It waits for `/api/config` (up to about 120 s)
  and reloads when the new version number answers (for a rebuilt exe of the same version,
  when the server answers after it stopped). When only the old version answers again, the
  page says "The app answered with v<old> again. The update did not finish." Tests:
  `tests/selfupdate_ui_test.mjs` (poll miss + idle counted as restart, reload on new
  version, old-version message, late new-version answer).
- [x] **New launcher after an update** - `launcher.py`: `_launcher_windows()`,
  `_close_window()` and `replace_old_launcher(port)`. The new `.exe` server calls it from
  `app.main()`. It finds visible windows titled "PS5-AIO-Studio Launcher", closes the ones
  that belong to a different `.exe` path with `WM_CLOSE`, and starts its own launcher
  window (`--port <port>`) when none of its `.exe` is open. A normal start keeps the open
  launcher window. It works from v1.19 to v1.20 because the check runs in the new `.exe`
  server. Tests: 3 in `tests/test_selfupdate.py` (`ReplaceOldLauncherTest`).
- [x] **Checks and release** - `py_compile` OK, `node --check web/app.js` OK, 811 Python
  tests OK, `node tests/selfupdate_ui_test.mjs` OK. Version bumped to **1.20**
  (`ps5link/__init__.py`). `PS5-AIO-Studio-v1.20.exe` (15,422,546 bytes, SHA-256
  `99f79d9a19b72f44601c4f0c31aae67387bb3b8cc4a6ff227b19d310350c21ea`) built with `python
  build_windows.py`; GitHub release `v1.20` (`PS5-AIO-Studio v1.20 - Windows app`), asset
  `PS5-AIO-Studio-v1.20.exe` (asset id 975467494, matching SHA-256).
- [x] **Live update on the real app (port 8765)** - `POST /api/app/self-update` from
  v1.19: download reached 20%, the server stopped at 2.0 s, the new version 1.20 answered
  at 5.6 s. `PS5-AIO-Studio-v1.20.exe` was saved next to the old exe in the repo root with
  the matching SHA-256. The old v1.18 launcher windows (PIDs 9652, 8376) closed, and one
  `PS5-AIO-Studio Launcher` window from `PS5-AIO-Studio-v1.20.exe --port 8765` opened
  (PID 188580) next to the v1.20 server. The launcher window was not viewed by hand.
