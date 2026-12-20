# Prospero Studio - Master Checklist

The full feature list for the best PC-side PS5 toolkit. `[x]` means the feature is in the
app now. `[ ]` means it is still to do. Items marked **(v0.3)** or **(v0.4)** were added in
that round. Every section ends with what still needs a run on a real console.

Status: **v0.5**. The **Run full test** button on the Dashboard was run on a real PS5 (nexHEN on
firmware with FTP, ELF loader, PKG installer, shsrv, klogsrv and websrv on): 15 pass, 1 warn
(autoload.txt not set up yet), 0 fail. Other features are tested against local fake services
and the read-only checks above.

## 1. Jailbreak and autoloader

- [x] **Jailbreak page** with the WebKit Autoloader (`itsPLK/ps5-webkit-autoloader` v0.9.0, firmware 3.00 to 13.60) **(v0.4)**
- [x] Download the installer ELF, check its GitHub SHA-256, keep it in the payload library, or send it straight to the ELF loader (port 9021) **(v0.4)**
- [x] Download the host tool (`.py` or `.exe`), check its SHA-256, keep it in `data/autoloader/` **(v0.4)**
- [x] Start and stop the host tool from the app (DNS 53, HTTPS 443, this PC's LAN IP); its log shows in the page **(v0.4)**
- [x] Step-by-step help for both cases: console already jailbroken, and console not jailbroken yet (set PS5 DNS to this PC, open Settings > User's Guide) **(v0.4)**
- [x] **autoload.txt builder** - read and save `/data/ps5_autoloader/autoload.txt` (`#` comments, as the real autoloader expects), pick payloads from the library or from `/data/nexHEN/payloads`, add wait lines (`!1500`), and **Start nexHEN at boot** in one press _(added after audit)_ **(v0.4)**
- [x] Copy payloads to `/data/ps5_autoloader` when missing, and refresh a copy when the library or `/data/nexHEN/payloads` version changed _(added after audit)_ **(v0.4)**
- [x] Links to other autoloaders and jailbreak projects: 1nk1 bundle, y2jb, bdjb, lua, unified, Wamphyre, WebKit Autoloader X, pinkythegawd, Relapse, wobkot **(v0.4)**
- [ ] One press "jailbreak my PS5": set the DNS on the PC side, watch the host log, and confirm the console called in
- [ ] Autoload packages: put a ready-made set (for example nexHEN + servers + Payload Manager) in `/data/ps5_autoloader` in one press
- [ ] Detect the firmware version and point to the right jailbreak for it
- [ ] USB autoload helper (copy a `ps5_autoloader` folder to a USB drive)
- [ ] Send `autoload.txt` to a USB folder too, not only to internal storage

## 2. Connection and setup

- [x] Save the PS5 IP address, ports and FTP login (`data/config.json`)
- [x] Live check of the PS5 services: FTP 2121, ELF loader 9021, PKG installer 9090, shell 2323, kernel log 3232, web 8080
- [x] Separate port settings for shell server (2323) and kernel log (3232) **(v0.3)**
- [x] **Find my PS5** - scan the local network for the console by its open ports **(v0.3)**
- [x] **Setup checklist** on the Dashboard with live ticks **(v0.3)**
- [x] **Refresh the service check on a timer** (every 15 seconds while the app is open) **(v0.4)**
- [x] **Full PS5 test** on the Dashboard: services, FTP files, nexHEN settings, package installer, shell, kernel log, store updates; report with Pass / Fail / Warn / Skip and Copy **(v0.4)**
- [ ] "Send hello payload" test button in the setup checklist
- [ ] Keep more than one PS5 (for example living room, bedroom)

## 3. Payloads and processes

- [x] Local payload library in `data/payloads`: add, drop, send, download, delete
- [x] Send an ELF payload to the ELF loader (port 9021)
- [x] **Processes page** - list running processes over shsrv (port 2323) **(v0.3)**
- [x] **Stop a running payload** with a confirm step; system processes have no Stop button, and nexHEN services carry a warning **(v0.3)**
- [x] **Console command** box - run any shsrv command (`ps`, `ls /data`, `df`) **(v0.3)**
- [x] **Search the payload library** **(v0.4)**
- [x] **Stop all payloads you started, in one press** (nexHEN services and system processes stay) **(v0.4)**
- [ ] Start a saved payload from `/data/nexHEN/payloads` on the Processes page
- [ ] Tags, favorites and "last sent" time in the payload library
- [ ] Send a payload right after it is added (one step)

## 4. HEN settings and plugins

- [x] **nexHEN services** - read and switch services in `/data/nexHEN/config.ini` over FTP **(v0.3)**
- [x] **Payloads at startup** - read `/data/nexHEN/payloads.ini` (`.elf`, `.self`, `.bin`), tick "Start at boot", reorder; same autoload option rules as nexHEN **(v0.3)**
- [ ] Apply a service change at once (restart nexHEN or reload HEN from the PC)
- [ ] Overlay, fan and general nexHEN settings in a form
- [ ] Plugins manager (`plugins.ini` and `/data/nexHEN/plugins`)
- [ ] Show and edit the same settings for other HENs (etaHEN, OnionHEN) from the HEN page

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
- [ ] Multi-select and bulk delete or upload
- [ ] Hex view for small binary files

## 7. Saves, screenshots and media

- [ ] Save data backup and restore - needs a small helper payload or a nexHEN service, because saves are encrypted
- [ ] Screenshot and video clip viewer (check the FTP paths on a real PS5 first)
- [x] **Installed games and apps list** on the Game Dump page (read by PS5 App Dumper over its web API) _(added after v0.4)_
- [x] **Dump a game you own and copy it to the PC** - PS5 App Dumper plus a background FTP copy with a size check _(added after v0.4)_
- [x] **Backup copy before a file is replaced** - the Store and the autoloader keep the old PS5 file in `data/backups/` **(v0.4)**
- [ ] Copy a whole save folder to this PC with one press
- [ ] USB drive helper: copy saves, screenshots, pkgs to and from a USB drive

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
- [ ] Play DLC from folder dumps on the PS5 - needs dlc_emu (`addcontN/` in the game folder, `dlc_emu.ini`, fakelib modules); not set up by this app
- [x] **Guides** - PS5 App Dumper (with **Open in Store**), Alembic and PS5 Backup Center; the PS5Upload guide now has the port 9120 helper steps and no duplicate entry _(added after v0.4)_
- [ ] More dump tools built in: Alembic dumps and image conversion, PS5 Backup Center transfers
- [x] Copy a dump from the PC back to a USB drive or the console - **Copy to PS5** on the Game Dump page, game plus DLC folders _(added after v0.4)_
- [ ] Compare a PC dump with the copy on the PS5 file by file (hashes)
- [ ] Dump saves (needs a save helper payload; game dumps do not include saves)

## 8. Logs and diagnostics

- [x] **Live kernel log** from port 3232 with auto-reconnect **(v0.3)**
- [x] Filter lines, pause and resume the view **(v0.3)**
- [x] Save the log to a text file, and clear it **(v0.3)**
- [x] **Color warning and error lines** **(v0.4)**
- [ ] Show the log result after a payload send (popup "what the console said")

## 9. Everything else for a jailbroken PS5 user

Everything a jailbroken PS5 user can do, and where the toolkit covers it today.

- [x] Get jailbroken and stay jailbroken - Jailbreak page, WebKit Autoloader host tool and installer **(v0.4)**
- [x] Run payloads at boot - autoload.txt builder, plus nexHEN startup payloads on the HEN page **(v0.4)**
- [x] Get homebrew - Store (22 items, one-click install) and Guides with catalogs (ProsperoStore, Brewology, SceneGaming, ps5-homebrew-catalog, r/ps5homebrew) **(v0.4)**
- [x] **Latest versions and older versions in the Store** - the page asks GitHub for the newest release file of every Store item when it opens (cached 30 minutes; **Check latest versions** asks again) and shows it on each card; **Versions** on a card lists every release with a matching file, newest first (pre-releases marked), and installs any older version on this PC or on the PS5 _(added after v0.4)_
- [x] **Store apps in the Store** - ProsperoStore, RecompStore, Ghost Launcher, JB Store and Omega, one-click install; app ZIPs go to `/data/homebrew/<title ID>` over FTP _(added after v0.4)_
- [x] Find tools and how-to guides - Guides page, 55 links in 8 categories, search, Copy link, Open in Store **(v0.4)**
- [x] Install `.pkg` apps and games - PKG Installer
- [x] Manage console files - Files page (browse, upload, download, preview, zip, bookmarks)
- [x] Manage HEN services and startup payloads - HEN page
- [x] Watch the kernel log - Logs page
- [x] List and stop payloads - Processes page
- [x] **Installed games and apps list and game dumps** - Game Dump page: list titles, start and dump a game with PS5 App Dumper, copy the dump to the PC _(added after v0.4)_
- [ ] Launch any installed game from the PC without dumping or a controller - the Game Dump page starts a game only as part of a dump
- [ ] Linux on PS5 - guide link to `ps5-linux-loader` is on the Guides page; download and install helper from the app
- [ ] Emulators, media players and other homebrew apps - guide links exist (Brewology, ProsperoStore); most are not in the Store yet
- [x] Homebrew store apps - ProsperoStore, RecompStore, Ghost Launcher, JB Store and Omega install from the Store; guides for each link to the Store card _(added after v0.4)_
- [ ] Other custom apps (Itemzflow, ps5upload) - guide links exist; one-click install from the app
- [ ] Remote loader / remote play helpers - guide link to `ps5-webkit-remote-loader` exists; built-in host helper
- [ ] Game cheats and overlays - needs a console-side helper
- [ ] Streaming and cloud gaming apps (psbox) - guide link exists; setup help in the app
- [ ] App backup and restore to USB

## 10. Store and guides (how to get things)

- [x] One-click install to the PS5 (`/data/nexHEN/payloads`) and **Install + Run**
- [x] Download to the payload library only
- [x] Search and category chips
- [x] **SHA-256 shown after each download** - short value in the message, full hash stays on the store card with a Copy button **(v0.3)**
- [x] **Check installed** - marks items as Installed or Update on the store cards **(v0.3)**
- [x] **40 catalog items**: nexHEN, Prospero Manager, Payload Manager, websrv, ftpsrv, elfldr, shsrv, klogsrv, gdbsrv, kstuff-ng **(v0.3)** + **webkit-autoloader, etahen-13.60, onionhen, payload-manager-x, bfpilot, nanodns, shadowmountplus** **(v0.4)** + **prosperostore, recompstore, ghost-launcher, jb-store, omega** (Store category) + **ps5-app-dumper** (Tool) + **orbit-store, blackbox, prosperostore-homebrew-page** (more stores) + **etahen (official), kstuff, kstuff-lite, ps5-linux-loader, ps5upload, launcher5, garlic-savemgr, ps5-pkg-manager, payload-manager-ng, backpork, bfplayer, cheatrunner, ps5-dump-forge, zftpd** (trusted payloads and tools) **(v0.5)**
- [x] **Add your own Store item in the app** - **Add item** on the Store page: GitHub repository, **Check releases** to pick the file, category and type, saved in `data/custom_catalog.json`; custom cards have **Edit** and **Remove** and the same version picker **(v0.5)**
- [x] **Native app ZIP install**: download, check SHA-256, unpack with zip-slip and size checks, find the app folder, upload to `/data/homebrew/<title ID>` over FTP; **Install app** and **Zip only** buttons; **Check installed** looks for `eboot.bin` (app ZIPs show *Installed* only; press **Install app** to update) _(added after v0.4)_
- [x] **App ZIP updates replace files in place** with no whole-app backup (ELF files are backed up); the install message and docs say so _(added after v0.4)_
- [x] **Sha256 check on store apps**: a bad hash is refused and removed; a ZIP without `eboot.bin`/`sce_sys` is refused _(added after v0.4)_
- [x] **Check the GitHub SHA-256 on every Store download**; a file that does not match is removed and not sent **(v0.4)**
- [x] **Backup copy of the old PS5 file** in `data/backups/` before the Store replaces it **(v0.4)**
- [x] **Recent installs** card on the PKG Installer page (max 60) with Clear **(v0.4)**
- [x] **Guides page** - 55 checked links in 8 categories (Jailbreak, Store, HEN, Tool, Server, Manager, Guide, App) with search, chips, Copy link and Open in Store **(v0.4)** + PS5 App Dumper (with Open in Store), Alembic, PS5 Backup Center and the PS5Upload port 9120 steps _(added after v0.4)_
- [ ] Remote catalog on GitHub so new items arrive without an app update (Store and Guides)
- [ ] 30-50 checked Store items, with a way for users to submit new ones
- [ ] Release notes and a download progress bar on each card
- [ ] Import or share custom Store items as a file between PCs
- [ ] Known checksum pinned in the catalog for files that have no GitHub digest
- [ ] Show which release version is on the PS5 (not only the size)

## 11. Safety and trust

- [x] Local-only web server on `127.0.0.1`; no Origin header to nexHEN
- [x] Local server refuses other sites: Host check, Origin check, and an `X-Studio` header on every POST **(v0.3)**
- [x] Confirm before delete and before stopping a process
- [x] System processes have no Stop button on the Processes page; nexHEN services show a warning before Stop **(v0.3)**
- [x] Full SHA-256 shown on the store card after each download, with a Copy button **(v0.3)**
- [x] **Keep a backup copy of an ELF payload before the Store or the autoloader replaces it** **(v0.4)** (app ZIPs are replaced in place; no whole-app backup)
- [x] **Refuse a Store file whose SHA-256 does not match the GitHub release, and remove it** **(v0.4)**
- [x] **Installer and host tool SHA-256 checked against GitHub before they are used** **(v0.4)**

## 12. Packaging and release

- [x] **Reset settings to defaults** on the Settings page **(v0.4)**
- [x] **Launcher window** (`launcher.cmd` / `launcher.py`, plus `launcher.sh`): start and stop the app, open it in the browser, start and stop the WebKit Autoloader host tool (downloads it first when needed), stop all related processes and close, with live PS5 status; also `--status`, `--start`, `--stop` and `--port` on the command line **(v0.5)**
- [x] **Portable and open source**: all paths are relative to the project folder, `start.sh` / `launcher.sh` for macOS and Linux, MIT `LICENSE`, `CREDITS.md` for every Store project and Guide link, and `.gitignore` keeps `data/` and caches out of git **(v0.5)**
- [ ] Carry old settings forward after an update
- [ ] One-click Windows `.exe` (PyInstaller) with an app icon, so users do not need Python
- [ ] Auto-open the browser and check for app updates
- [ ] Help page inside the app and screenshots for the README

## 13. Later

- [ ] PS4 support (nexHEN works on PS4 too)
- [ ] Cheats manager
- [ ] Thermals, fan and FPS overlay controls from the PC

## Test on a real PS5 before anything else

These items still need one run on the real console. With the PS5 on and the PC on the same
network, the **Run full test** button on the Dashboard checks most of them in one press.

- [ ] Dashboard: **Run full test** (address, 6 services, FTP files, nexHEN settings, PKG state, shell, kernel log, store updates)
- [ ] Settings: Find my PS5 and Save and test
- [ ] Jailbreak: download the installer and host tool, start the host tool, set the PS5 DNS, open Settings > User's Guide, and check the console jailbreaks
- [ ] Jailbreak: read and save `autoload.txt`, then reboot the PS5 and check the payloads start
- [ ] Payloads: send `hello-world/hello_world.elf`, search the library, and stop all payloads
- [ ] PKG Installer: one small `.pkg` (watch upload, install, done), Browse PS5, free-space check, and the history card
- [ ] Processes: list processes with shsrv on, then stop one test payload
- [ ] HEN: read services and startup payloads, save, restart nexHEN
- [ ] Logs: live kernel log lines and colored warnings/errors
- [ ] Store: Check installed, install and SHA-256, backup in `data/backups/`
- [ ] Store: install ProsperoStore (app ZIP) with ShadowMountPlus on, open it on the PS5, then Install + Run RecompStore and Omega, and install Ghost Launcher and JB Store
- [ ] Files: preview an image, bookmark a folder, zip a folder, download it
- [ ] Guides: search, category chips, Copy link, Open in Store, and a few links open
- [ ] Game Dump: Start App Dumper (SHA-256 check, sent to 9021), and the page finds it on port 8081
- [ ] Game Dump: access code prompt, Show code on TV, and Unlock with the code from the PS5 screen
- [ ] Game Dump: dump one small running game to a USB drive, watch the progress, then Save to PC and check the sizes
- [ ] Game Dump: dump a game that is not running to console storage, then a queue of two titles
- [ ] Game Dump: Stop dump, Cancel copy, Copy again (resume), Open folder and Remove on the PC copy
- [ ] Game Dump: Save to PC on a game with DLC copies the game folder and all its DLC folders in one click, with their `.dump-info.json` files
- [ ] Game Dump: Copy to PS5 puts the group back (game in `homebrew/`, DLC in `homebrew/ps5-app-dumper/dumps/`), asks before replacing folders that are still on the PS5, and the game starts from its folder with ShadowMountPlus
- [ ] Game Dump: Copy to PS5 over FTP with the App Dumper off (drives listed, no free-space check)
- [ ] Store: Check latest versions fills the version badges, Versions lists older releases, and one older ELF installs
- [ ] Game Dump: a title served from a dump folder shows MOUNT, and its Dump button is off
- [ ] Game Dump: the confirm before starting a game that closes the running game
- [ ] Game Dump: dumps found over FTP when the App Dumper payload is off
