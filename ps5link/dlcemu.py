"""Play DLC from folder dumps on the PS5 with drakmor's dlc_emu.

A folder game on the PS5 is /app0. dlc_emu replaces three system modules
(libSceAppContent.sprx, libSceNpEntitlementAccess.sprx, libSceGameUpdate.sprx)
in the game's fakelib folder and makes the game see the DLC listed in
/app0/dlc_emu.ini as owned DLC:

  <game>/addcont0/...                  files of the first DLC with data
  <game>/addcont1/...                  files of the next DLC with data
  <game>/dlc_emu.ini                   [PSAC] entries with content_id,
                                       download_status=INSTALLED and
                                       mount_point=/app0/addcontN;
                                       [PSAL] entries for licence-only DLC
  <game>/fakelib/*.sprx                the three dlc_emu modules

Work flow: list_dlc() -> prepare() -> setup(). prepare() never changes the
dump on this PC: it saves the generated files in a small stage folder and
keeps the addcont files at their place in the DLC dump. setup() backs up
the old files on the PS5, uploads the files, checks sizes and SHA-256, and
puts the old files back when anything fails.
"""

import hashlib
import io
import json
import os
import posixpath
import re
import shutil
import time
import urllib.error
import urllib.request
import uuid
import zipfile

from . import __version__, dumper, ftpclient, history, settings, shell

REPO = "drakmor/dlc_emu"
RELEASE_API = "https://api.github.com/repos/%s/releases/latest" % REPO
USER_AGENT = "PS5AIOStudio/" + __version__
ASSET_RE = re.compile(r"^dlc_emu_.*\.zip$", re.IGNORECASE)

MODULES = (
    "libSceAppContent.sprx",
    "libSceNpEntitlementAccess.sprx",
    "libSceGameUpdate.sprx",
)
BUILDS = {"nolog": "nolog", "log": "log"}
INI_NAME = "dlc_emu.ini"
FAKELIB_DIR = "fakelib"

MAX_ZIP_BYTES = 16 * 1024 * 1024
MAX_MODULE_BYTES = 4 * 1024 * 1024
MAX_INI_BYTES = 32 * 1024       # dlc_emu limit: the file is not read above this
MAX_DLC = 100                   # addcont0 to addcont99
MAX_ENTRIES = 1024              # dlc_emu limit: valid entries in the ini
MAX_PARAM_BYTES = 4 * 1024 * 1024
MAX_BACKUP_FILE = 8 * 1024 * 1024
RUN_CHECK_TIMEOUT = 3.0
REMOTE_TIMEOUT = 10

CONTENT_ID_RE = re.compile(r"^[A-Z]{2}[0-9]{4}-(?:PPSA|CUSA)[0-9]{5}_00-[A-Z0-9]{16}$")
ADDCONT_RE = re.compile(r"^addcont(\d+)$", re.IGNORECASE)
MOUNT_RE = re.compile(r"/app0/addcont(\d+)", re.IGNORECASE)
TOKEN_RE = re.compile(r"^[A-Za-z0-9-]{8,80}$")

REMOTE_MOUNTS = ("/data",) + tuple("/mnt/usb%d" % i for i in range(8)) + tuple(
    "/mnt/ext%d" % i for i in range(2)
)
REMOTE_ROOTS = tuple(mount + "/homebrew/" for mount in REMOTE_MOUNTS)

# Files a dump leaves in a DLC folder that are not part of the DLC content.
ARTIFACT_DIRS = ("decrypted",)
ARTIFACT_NAMES = ("thumbs.db", ".ds_store", "entitlements.txt", "entitlement_key.dat")
ARTIFACT_SUFFIXES = (".auth_info", ".dump-info.json")


class DlcemuError(Exception):
    pass


# -- content IDs and dump folders --------------------------------------------

def normalize_content_id(value):
    """Return a checked 36-character Content ID (upper case), or ''."""
    text = str(value or "").strip().upper()
    if len(text) != 36 or not CONTENT_ID_RE.match(text):
        return ""
    return text


def _json_content_id(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_PARAM_BYTES:
            return ""
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            data = json.loads(handle.read(MAX_PARAM_BYTES))
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    for key in ("contentId", "contentID", "content_id", "content-id", "id"):
        found = normalize_content_id(data.get(key))
        if found:
            return found
    return ""


def _entitlements_content_id(path):
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > MAX_PARAM_BYTES:
            return ""
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read(MAX_PARAM_BYTES)
    except OSError:
        return ""
    for token in re.findall(r"[A-Za-z]{2}[0-9]{4}-(?:PPSA|CUSA)[0-9]{5}_00-[A-Za-z0-9]{16}", text):
        found = normalize_content_id(token)
        if found:
            return found
    return ""


def content_id_for(path, folder=""):
    """Return (content_id, source) for one DLC dump folder. ('', '') when unknown.

    Sources in order: the folder name (the App Dumper writes
    <CONTENT_ID>-ac), sce_sys/param.json, the dump-info file next to the
    folder, and entitlements.txt. The ID is never built from a guess.
    """
    folder = str(folder or "")
    if folder.endswith("-ac"):
        found = normalize_content_id(folder[:-3])
        if found:
            return found, "folder"
    if not path:
        return "", ""
    path = os.path.abspath(path)
    found = _json_content_id(os.path.join(path, "sce_sys", "param.json"))
    if found:
        return found, "param.json"
    found = _json_content_id(path + dumper.INFO_SUFFIX)
    if found:
        return found, "dump-info"
    found = _entitlements_content_id(os.path.join(path, "entitlements.txt"))
    if found:
        return found, "entitlements"
    return "", ""


def _iter_dlc_files(root):
    """Yield (rel_path, full_path, size) of DLC files, skipping dump artifacts."""
    root = os.path.abspath(root)
    for current, dirs, files in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(current, root)
        rel_dir = "" if rel_dir == "." else rel_dir.replace("\\", "/")
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(current, d)))
        if rel_dir == "":
            dirs[:] = [d for d in dirs if d.lower() not in ARTIFACT_DIRS]
        for name in sorted(files):
            full = os.path.join(current, name)
            if os.path.islink(full):
                continue
            low = name.lower()
            if low in ARTIFACT_NAMES or low.endswith(ARTIFACT_SUFFIXES):
                continue
            rel = (rel_dir + "/" + name) if rel_dir else name
            if any(part in ("", ".", "..") for part in rel.split("/")):
                continue
            try:
                size = os.path.getsize(full)
            except OSError:
                continue
            yield rel, full, size


def scan_dlc(path, folder=None):
    """Read one DLC dump folder: Content ID, file count, bytes and kind."""
    path = os.path.abspath(path)
    folder = str(folder or os.path.basename(path.rstrip("\\/")))
    content_id, source = content_id_for(path, folder)
    files = 0
    total = 0
    payload_files = 0
    for rel, _full, size in _iter_dlc_files(path):
        files += 1
        total += size
        if not rel.startswith("sce_sys/"):
            payload_files += 1
    return {
        "folder": folder,
        "path": path,
        "contentId": content_id,
        "source": source,
        "missingId": not bool(content_id),
        "files": files,
        "bytes": total,
        "hasFiles": payload_files > 0,
        "kind": "PSAC" if payload_files > 0 else "PSAL",
    }


def _title_of(folder, root):
    info_path = os.path.join(root, folder + dumper.INFO_SUFFIX)
    try:
        with open(info_path, "r", encoding="utf-8") as handle:
            data = json.loads(handle.read(64 * 1024))
        title = str(data.get("title") or "") if isinstance(data, dict) else ""
    except (OSError, ValueError):
        title = ""
    return title[:120] or folder


def pc_group(game_folder, dumps_dir=None):
    """Read one PC game dump and the DLC dump folders of the same title."""
    root = os.path.realpath(dumps_dir or settings.DUMPS_DIR)
    try:
        folder = dumper.safe_folder(game_folder)
    except dumper.DumperError as exc:
        raise DlcemuError(str(exc)) from exc
    if not dumper.is_game_folder(folder):
        raise DlcemuError("%s is not a game dump folder name." % folder)
    path = os.path.realpath(os.path.join(root, folder))
    if os.path.dirname(path) != root or not os.path.isdir(path):
        raise DlcemuError("The game dump %s is not in data/dumps on this PC." % folder)
    if not (os.path.isfile(os.path.join(path, "eboot.bin")) or os.path.isdir(os.path.join(path, "sce_sys"))):
        raise DlcemuError("%s does not look like a game dump (no eboot.bin or sce_sys)." % folder)
    title_id = dumper.folder_title_id(folder)
    dlcs = []
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError as exc:
        raise DlcemuError("Cannot read the dumps folder on this PC. [%s]" % exc)
    for name in names:
        if not dumper.is_dlc_folder(name) or dumper.folder_title_id(name) != title_id:
            continue
        dlc_path = os.path.join(root, name)
        if os.path.isdir(dlc_path):
            dlcs.append(scan_dlc(dlc_path, name))
    return {
        "source": "pc",
        "gameFolder": folder,
        "titleId": title_id,
        "title": _title_of(folder, root),
        "path": path,
        "dlcs": dlcs,
        "missingIds": [item["folder"] for item in dlcs if item["missingId"]],
    }


def _all_pc_groups():
    root = settings.DUMPS_DIR
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError:
        return []
    groups = []
    for name in names:
        if not dumper.is_game_folder(name) or not os.path.isdir(os.path.join(root, name)):
            continue
        try:
            group = pc_group(name, root)
        except DlcemuError:
            continue
        if group["dlcs"]:
            groups.append(group)
    return groups


def remote_groups(cfg):
    """Find game folders on the PS5 that have DLC dump folders (over FTP)."""
    cfg = cfg or {}
    if not str(cfg.get("host") or "").strip():
        raise DlcemuError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    groups = []
    try:
        with ftpclient.PS5FTP(cfg, timeout=REMOTE_TIMEOUT) as client:
            for mount in REMOTE_MOUNTS:
                home = mount + "/homebrew"
                try:
                    home_entries = client.listdir(home)
                except ftpclient.FTPError:
                    continue
                games = {
                    entry["name"]: entry for entry in home_entries
                    if entry.get("dir") and dumper.is_game_folder(entry["name"])
                }
                if not games:
                    continue
                dumps_dir = home + "/ps5-app-dumper/dumps"
                try:
                    dump_entries = client.listdir(dumps_dir)
                except ftpclient.FTPError:
                    continue
                by_title = {}
                for entry in dump_entries:
                    name = entry.get("name") or ""
                    if not (entry.get("dir") and dumper.is_dlc_folder(name)):
                        continue
                    by_title.setdefault(dumper.folder_title_id(name), []).append(entry)
                for name, entry in sorted(games.items(), key=lambda pair: pair[0].lower()):
                    title_id = dumper.folder_title_id(name)
                    dlcs = by_title.get(title_id) or []
                    if not dlcs:
                        continue
                    groups.append({
                        "source": "ps5",
                        "gameFolder": name,
                        "titleId": title_id,
                        "title": name,
                        "path": entry["path"],
                        "mount": mount,
                        "dlcs": [
                            {
                                "folder": dlc["name"],
                                "path": dlc["path"],
                                "contentId": content_id_for(None, dlc["name"])[0],
                                "source": "folder" if content_id_for(None, dlc["name"])[0] else "",
                                "missingId": not bool(content_id_for(None, dlc["name"])[0]),
                                "files": 0,
                                "bytes": 0,
                                "hasFiles": True,
                                "kind": "PSAC",
                            }
                            for dlc in sorted(dlcs, key=lambda item: item["name"].lower())
                        ],
                        "missingIds": [],
                    })
    except ftpclient.FTPError as exc:
        raise DlcemuError(
            "Cannot read the game folders on the PS5 over FTP. Check that FTP is on. [%s]" % exc
        ) from exc
    return groups


def list_dlc(cfg=None, dump_folder=""):
    """List DLC dump folders on this PC and/or game folders with DLC on the PS5.

    Returns {ok, source, groups, errors}. A group holds gameFolder, titleId,
    path, dlcs[] and missingIds[]. With dump_folder only that PC dump is read.
    """
    errors = []
    pc_groups = []
    ps5_groups = []
    folder = str(dump_folder or "").strip()
    if folder:
        pc_groups.append(pc_group(folder))
    else:
        pc_groups = _all_pc_groups()
        if cfg is not None:
            try:
                ps5_groups = remote_groups(cfg)
            except DlcemuError as exc:
                errors.append(str(exc))
    sources = []
    if pc_groups:
        sources.append("pc")
    if ps5_groups:
        sources.append("ps5")
    if len(sources) == 2:
        source = "both"
    elif sources:
        source = sources[0]
    else:
        source = "none"
    return {
        "ok": True,
        "source": source,
        "groups": pc_groups + ps5_groups,
        "errors": errors,
    }


# -- tool download ------------------------------------------------------------

def _tools_dir():
    return os.path.join(settings.DATA_DIR, "tools")


def _release():
    req = urllib.request.Request(
        RELEASE_API,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            text = res.read(512 * 1024)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise DlcemuError("GitHub is limiting requests right now. Wait a few minutes and try again.") from exc
        raise DlcemuError("Cannot get the dlc_emu release from GitHub (HTTP %d)." % exc.code) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise DlcemuError("Cannot reach GitHub for the dlc_emu release. [%s]" % exc) from exc
    try:
        data = json.loads(text.decode("utf-8", "replace"))
    except ValueError as exc:
        raise DlcemuError("GitHub sent an answer that is not JSON for the dlc_emu release.") from exc
    if not isinstance(data, dict):
        raise DlcemuError("GitHub did not return a dlc_emu release.")
    return data


def _download_bytes(url):
    req = urllib.request.Request(str(url), headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            chunks = []
            total = 0
            while True:
                chunk = res.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ZIP_BYTES:
                    raise DlcemuError("The dlc_emu zip from GitHub is larger than expected. It was not used.")
                chunks.append(chunk)
            return b"".join(chunks)
    except urllib.error.HTTPError as exc:
        raise DlcemuError("The dlc_emu download failed with HTTP %d." % exc.code) from exc
    except DlcemuError:
        raise
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise DlcemuError("Cannot download the dlc_emu release. [%s]" % exc) from exc


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def fetch_tool(log=False, release=None):
    """Get the dlc_emu modules (default build: nolog) into data/tools.

    The release zip is checked against the SHA-256 GitHub lists and kept
    in data/tools. Returns {version, asset, sha256, build, dir, zip,
    modules: {name: path}, cached}.
    """
    build = BUILDS["log" if log else "nolog"]
    rel = release if release is not None else _release()
    if not isinstance(rel, dict):
        raise DlcemuError("GitHub did not return a dlc_emu release.")
    assets = rel.get("assets") or []
    asset = next(
        (a for a in assets if ASSET_RE.match(str(a.get("name") or ""))), None
    )
    if asset is None:
        raise DlcemuError("The dlc_emu release has no dlc_emu zip file.")
    name = str(asset.get("name") or "")
    url = str(asset.get("browser_download_url") or "")
    if not url:
        raise DlcemuError("The dlc_emu release file has no download link.")
    expected = str(asset.get("digest") or "").lower().strip()
    if expected.startswith("sha256:"):
        expected = expected[7:].strip()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise DlcemuError(
            "GitHub did not list a SHA-256 for %s, so the file was not used." % name
        )
    version = str(rel.get("tag_name") or "")
    version_safe = re.sub(r"[^A-Za-z0-9._-]", "_", version).strip("._") or "latest"
    tools = _tools_dir()
    os.makedirs(tools, exist_ok=True)
    zip_path = os.path.join(tools, "dlc_emu_%s.zip" % version_safe)
    data = None
    if os.path.isfile(zip_path) and 0 < os.path.getsize(zip_path) <= MAX_ZIP_BYTES:
        try:
            with open(zip_path, "rb") as handle:
                saved = handle.read()
            if hashlib.sha256(saved).hexdigest() == expected:
                data = saved
        except OSError:
            data = None
    cached = data is not None
    if data is None:
        data = _download_bytes(url)
        if not data or len(data) > MAX_ZIP_BYTES:
            raise DlcemuError("The dlc_emu download is empty or too large. It was not used.")
        if hashlib.sha256(data).hexdigest() != expected:
            raise DlcemuError(
                "%s does not match the SHA-256 from GitHub. It was not used. Try again later." % name
            )
        _write_atomic(zip_path, data)

    out_dir = os.path.join(tools, "dlcemu", version_safe, build)
    modules = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = {info.filename: info for info in archive.infolist()}
            for module in MODULES:
                member = build + "/" + module
                info = infos.get(member)
                if info is None:
                    raise DlcemuError("The dlc_emu zip has no %s file." % member)
                if info.file_size <= 0 or info.file_size > MAX_MODULE_BYTES:
                    raise DlcemuError("The %s file in the dlc_emu zip has a bad size." % member)
                raw = archive.read(info)
                target = os.path.join(out_dir, module)
                need = True
                if os.path.isfile(target) and os.path.getsize(target) == len(raw):
                    try:
                        need = _sha256_file(target) != hashlib.sha256(raw).hexdigest()
                    except OSError:
                        need = True
                if need:
                    _write_atomic(target, raw)
                modules[module] = target
    except zipfile.BadZipFile as exc:
        raise DlcemuError("The dlc_emu zip from GitHub is not a valid zip file.") from exc
    try:
        with open(os.path.join(tools, "dlcemu.json"), "w", encoding="utf-8") as handle:
            json.dump({
                "version": version, "asset": name, "sha256": expected,
                "build": build, "time": time.time(),
            }, handle, indent=2)
    except OSError:
        pass
    return {
        "version": version,
        "asset": name,
        "sha256": expected,
        "build": build,
        "dir": out_dir,
        "zip": zip_path,
        "modules": modules,
        "cached": cached,
    }


# -- ini file -----------------------------------------------------------------

def parse_ini(text):
    """Read dlc_emu.ini sections into [{section, keys}] (keys lower case)."""
    sections = []
    current = None
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip().upper()
            current = {"section": name, "keys": {}} if name else None
            if current is not None:
                sections.append(current)
            continue
        if "=" in line and current is not None:
            key, _sep, value = line.partition("=")
            current["keys"][key.strip().lower()] = value.strip()
    return sections


def build_ini(entries, existing="", game_folder=""):
    """Return the dlc_emu.ini text: existing entries stay, new ones are added."""
    blocks = []
    for entry in entries:
        if entry.get("kind") == "PSAL":
            blocks.append(
                "[PSAL]\ncontent_id=%s\ndownload_status=NO_EXTRA_DATA" % entry["contentId"]
            )
        else:
            blocks.append(
                "[PSAC]\ncontent_id=%s\ndownload_status=INSTALLED\nmount_point=%s"
                % (entry["contentId"], entry["mountPoint"])
            )
    base = str(existing or "").strip()
    if not base:
        base = "# dlc_emu.ini - DLC list from PS5-AIO-Studio"
        if game_folder:
            base += "\n# Game: %s" % game_folder
    text = base + "\n\n" + "\n\n".join(blocks) + "\n"
    if len(text.encode("utf-8")) > MAX_INI_BYTES:
        raise DlcemuError(
            "dlc_emu.ini would be larger than 32 KiB. dlc_emu does not read a larger file. "
            "Remove some entries from dlc_emu.ini first."
        )
    return text


def _used_addcont(numbers, game_path, existing_text):
    used = set(numbers)
    for match in MOUNT_RE.finditer(str(existing_text or "")):
        try:
            used.add(int(match.group(1)))
        except ValueError:
            continue
    try:
        names = os.listdir(game_path)
    except OSError:
        names = []
    for name in names:
        match = ADDCONT_RE.match(name)
        if match:
            used.add(int(match.group(1)))
    return used


def _next_addcont(used):
    for number in range(MAX_DLC):
        if number not in used:
            return number
    return None


# -- prepare ------------------------------------------------------------------

def _rel(path):
    try:
        rel = os.path.relpath(path, settings.DATA_DIR)
    except ValueError:
        return path
    if rel.startswith(".."):
        return path
    return rel.replace("\\", "/")


def _job_root(token):
    token = str(token or "")
    if not TOKEN_RE.match(token):
        raise DlcemuError("The DLC setup token is not valid. Prepare the DLC setup again.")
    return os.path.join(settings.TMP_DIR, "dlcemu", token)


def _new_token():
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]


def prepare(game_folder, dlc_folders=None, log=False, release=None):
    """Stage the dlc_emu files for one PC game dump. The dump itself is not changed.

    Picks DLC dump folders of the same title (all when dlc_folders is None),
    reads their Content IDs, picks the next free addcontN numbers, writes
    dlc_emu.ini and the fakelib modules into a small stage folder, and saves
    any old dlc_emu.ini / fakelib modules from the PC dump under
    data/backups/dlcemu. Returns the job dict for setup().
    """
    settings.ensure_dirs()
    group = pc_group(game_folder)
    game_path = group["path"]
    folder = group["gameFolder"]
    all_dlcs = {item["folder"]: item for item in group["dlcs"]}

    if dlc_folders:
        wanted = []
        for raw in dlc_folders:
            name = str(raw.get("folder") if isinstance(raw, dict) else raw or "").strip()
            if name and name not in wanted:
                wanted.append(name)
        unknown = [name for name in wanted if name not in all_dlcs]
        if unknown:
            raise DlcemuError(
                "%s is not a DLC dump folder of %s in data/dumps." % (unknown[0], folder)
            )
        chosen = [all_dlcs[name] for name in wanted]
    else:
        chosen = [all_dlcs[name] for name in sorted(all_dlcs, key=str.lower)]
    if not chosen:
        raise DlcemuError(
            "No DLC dump folders were found for %s. Copy the DLC dump folders next to the game "
            "dump (names like <region>-<TITLEID>_00-<LABEL>-ac), then try again." % folder
        )

    missing = [item["folder"] for item in chosen if item["missingId"]]
    if missing:
        raise DlcemuError(
            "The Content ID of %s could not be read from the folder name, sce_sys/param.json, "
            "the dump info or entitlements.txt. It was not guessed. Fix the DLC dump folder first."
            % missing[0]
        )
    seen_ids = {}
    for item in chosen:
        other = seen_ids.get(item["contentId"])
        if other:
            raise DlcemuError(
                "%s and %s are the same DLC (Content ID %s). Keep one of them."
                % (other, item["folder"], item["contentId"])
            )
        seen_ids[item["contentId"]] = item["folder"]

    ini_path = os.path.join(game_path, INI_NAME)
    try:
        if os.path.isfile(ini_path):
            if os.path.getsize(ini_path) > MAX_INI_BYTES:
                raise DlcemuError(
                    "dlc_emu.ini in %s is larger than 32 KiB. Fix or remove it first." % folder
                )
            with open(ini_path, "r", encoding="utf-8", errors="replace") as handle:
                existing = handle.read(MAX_INI_BYTES + 1)
        else:
            existing = ""
    except OSError as exc:
        raise DlcemuError("Cannot read dlc_emu.ini in the game dump. [%s]" % exc)
    existing_sections = parse_ini(existing)
    existing_ids = {
        str(section["keys"].get("content_id") or "").upper() for section in existing_sections
    }
    used = _used_addcont(set(), game_path, existing)
    if existing_sections and len(existing_sections) >= MAX_ENTRIES:
        raise DlcemuError("dlc_emu.ini already has %d entries, the limit of dlc_emu." % MAX_ENTRIES)

    entries = []
    skipped = []
    for item in chosen:
        content_id = item["contentId"]
        if content_id in existing_ids:
            skipped.append({
                "folder": item["folder"], "contentId": content_id,
                "reason": "already in dlc_emu.ini",
            })
            continue
        addcont = None
        mount_point = ""
        if item["kind"] == "PSAC":
            number = _next_addcont(used)
            if number is None:
                raise DlcemuError("More than %d addcont folders would be needed. Pick fewer DLC." % MAX_DLC)
            used.add(number)
            addcont = number
            mount_point = "/app0/addcont%d" % number
            if len(mount_point) > 15:
                raise DlcemuError("The mount point %s is longer than 15 characters." % mount_point)
        entries.append({
            "folder": item["folder"],
            "contentId": content_id,
            "label": content_id[-16:],
            "kind": item["kind"],
            "addcont": addcont,
            "mountPoint": mount_point,
            "files": item["files"],
            "bytes": item["bytes"],
        })
    if not entries:
        raise DlcemuError("All picked DLC are already in dlc_emu.ini for %s." % folder)
    if len(existing_sections) + len(entries) > MAX_ENTRIES:
        raise DlcemuError("dlc_emu.ini would have more entries than dlc_emu can read (%d)." % MAX_ENTRIES)
    ini_text = build_ini(entries, existing, folder)
    ini_bytes = ini_text.encode("utf-8")

    tool = fetch_tool(log=log, release=release)

    token = _new_token()
    root = _job_root(token)
    stage_dir = os.path.join(root, "stage")
    os.makedirs(stage_dir, exist_ok=True)
    backup_dir = os.path.join(settings.BACKUP_DIR, "dlcemu", token)
    backed = []
    local_files = [(INI_NAME, ini_path)]
    local_files += [(FAKELIB_DIR + "/" + module, os.path.join(game_path, FAKELIB_DIR, module)) for module in MODULES]
    for rel_path, path in local_files:
        if os.path.isfile(path):
            dest = os.path.join(backup_dir, "local", rel_path.replace("/", os.sep))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(path, dest)
            backed.append(rel_path)
    if backed:
        try:
            with open(os.path.join(backup_dir, "backup.json"), "w", encoding="utf-8") as handle:
                json.dump({"token": token, "gameFolder": folder, "files": backed, "time": time.time()}, handle, indent=2)
        except OSError:
            pass

    files = []
    for entry in entries:
        if entry["addcont"] is None:
            continue
        dlc_path = all_dlcs[entry["folder"]]["path"]
        base = "addcont%d" % entry["addcont"]
        for rel_file, full, size in _iter_dlc_files(dlc_path):
            files.append({
                "path": base + "/" + rel_file,
                "src": os.path.abspath(full),
                "size": int(size),
                "sha256": _sha256_file(full),
            })
    for module in MODULES:
        src = tool["modules"][module]
        target = os.path.join(stage_dir, FAKELIB_DIR, module)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(src, target)
        files.append({
            "path": FAKELIB_DIR + "/" + module,
            "src": os.path.abspath(target),
            "size": os.path.getsize(target),
            "sha256": _sha256_file(target),
        })
    ini_stage = os.path.join(stage_dir, INI_NAME)
    _write_atomic(ini_stage, ini_bytes)
    files.append({
        "path": INI_NAME,
        "src": os.path.abspath(ini_stage),
        "size": len(ini_bytes),
        "sha256": hashlib.sha256(ini_bytes).hexdigest(),
    })

    job = {
        "ok": True,
        "token": token,
        "gameFolder": folder,
        "titleId": group["titleId"],
        "title": group["title"],
        "gamePath": game_path,
        "dlcs": entries,
        "skipped": skipped,
        "ini": ini_text,
        "iniBytes": len(ini_bytes),
        "iniSha256": hashlib.sha256(ini_bytes).hexdigest(),
        "modules": list(MODULES),
        "build": tool["build"],
        "tool": {
            "version": tool["version"],
            "asset": tool["asset"],
            "sha256": tool["sha256"],
            "build": tool["build"],
        },
        "stageDir": stage_dir,
        "backup": _rel(backup_dir) if backed else "",
        "files": files,
        "fileCount": len(files),
        "bytes": sum(item["size"] for item in files),
        "addcont": ["addcont%d" % entry["addcont"] for entry in entries if entry["addcont"] is not None],
        "remoteFolder": "",
        "createdAt": time.time(),
    }
    try:
        with open(os.path.join(root, "job.json"), "w", encoding="utf-8") as handle:
            json.dump(job, handle, indent=2)
    except OSError as exc:
        raise DlcemuError("Cannot save the DLC setup on this PC. [%s]" % exc)
    return job


def _load_job(token):
    path = os.path.join(_job_root(token), "job.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.loads(handle.read(2 * 1024 * 1024))
    except (OSError, ValueError) as exc:
        raise DlcemuError(
            "The prepared DLC setup was not found. It is removed when the app restarts; prepare it again. [%s]" % exc
        )
    if not isinstance(data, dict) or not data.get("files"):
        raise DlcemuError("The prepared DLC setup is not valid. Prepare it again.")
    return data


# -- setup --------------------------------------------------------------------

def safe_remote_folder(value, game_folder):
    """Check a remote game folder under <mount>/homebrew on the PS5."""
    try:
        game = dumper.safe_folder(game_folder)
    except dumper.DumperError as exc:
        raise DlcemuError(str(exc)) from exc
    text = str(value or "").strip().replace("\\", "/").rstrip("/")
    if not text.startswith("/") or "//" in text or "\x00" in text or ":" in text:
        raise DlcemuError(
            "Pick the game folder under /data/homebrew or /mnt/usbN/homebrew on the PS5."
        )
    parts = text.split("/")[1:]
    if len(parts) < 3 or any(not part or part in (".", "..") for part in parts):
        raise DlcemuError(
            "Pick the game folder under /data/homebrew or /mnt/usbN/homebrew on the PS5."
        )
    if not any(text.startswith(root) for root in REMOTE_ROOTS):
        raise DlcemuError(
            "Pick the game folder under /data/homebrew or /mnt/usbN/homebrew on the PS5."
        )
    for part in parts:
        try:
            dumper.safe_folder(part)
        except dumper.DumperError as exc:
            raise DlcemuError(str(exc)) from exc
    if parts[-1] != game:
        raise DlcemuError(
            "The PS5 folder %s is not the game folder %s." % (text, game)
        )
    return text


def running_title(cfg, title_id):
    """Return True when a game with this title ID runs on the PS5 (None when unknown)."""
    title_id = str(title_id or "").strip().upper()
    if not title_id:
        return None
    try:
        text = shell.run(cfg, "ps", timeout=RUN_CHECK_TIMEOUT)
    except shell.ShellError:
        return None
    for row in shell.parse_ps(text):
        if str(row.get("title_id") or "").strip().upper() == title_id:
            return True
    return False


def _verify_sources(job):
    stage = str(job.get("stageDir") or "")
    stage_real = os.path.realpath(stage) if stage else ""
    for entry in job.get("files") or []:
        rel_path = str(entry.get("path") or "")
        src = str(entry.get("src") or "")
        if not src or not os.path.isfile(src):
            raise DlcemuError(
                "A file for the DLC setup is gone on this PC (%s). Prepare the DLC setup again." % rel_path
            )
        try:
            size = os.path.getsize(src)
        except OSError:
            raise DlcemuError(
                "A file for the DLC setup cannot be read on this PC (%s). Prepare it again." % rel_path
            )
        if size != int(entry.get("size") or -1):
            raise DlcemuError(
                "A file for the DLC setup changed on this PC (%s). Prepare the DLC setup again." % rel_path
            )
        generated = rel_path == INI_NAME or rel_path.startswith(FAKELIB_DIR + "/")
        if generated:
            if not stage_real or not os.path.realpath(src).startswith(stage_real + os.sep):
                raise DlcemuError("The prepared DLC setup is not valid. Prepare it again.")
            if _sha256_file(src) != str(entry.get("sha256") or "").lower():
                raise DlcemuError(
                    "A prepared file for the DLC setup changed on this PC (%s). Prepare it again." % rel_path
                )


def _rollback(client, remote, uploaded, newly, remote_backup, existing_root):
    errors = []

    def attempt(action, text):
        try:
            action()
        except Exception as exc:
            errors.append("%s (%s)" % (text, exc))

    for rel_path in reversed(newly):
        rp = remote + "/" + rel_path
        attempt(lambda rp=rp: client.delete(rp), "delete %s" % rel_path)
    dirs = set()
    for rel_path in newly:
        parts = rel_path.split("/")[:-1]
        for index in range(1, len(parts) + 1):
            sub = "/".join(parts[:index])
            if index == 1 and sub.lower() in existing_root:
                continue
            dirs.add(sub)
    for sub in sorted(dirs, key=lambda item: (-item.count("/"), item)):
        rp = remote + "/" + sub
        attempt(lambda rp=rp: client.delete(rp, is_dir=True), "remove folder %s" % sub)
    for rel_path, backup_path in remote_backup.items():
        try:
            with open(backup_path, "rb") as handle:
                raw = handle.read()
        except OSError as exc:
            errors.append("read backup of %s (%s)" % (rel_path, exc))
            continue
        rp = remote + "/" + rel_path
        attempt(
            lambda rp=rp, raw=raw: client.write_bytes(rp, raw, atomic=False),
            "restore %s" % rel_path,
        )
    return errors


def setup(cfg, job, remote_folder=None, check_running=True):
    """Send a prepared DLC setup to a game folder on the PS5 over FTP.

    job is the dict from prepare() or its token string. The old files on the
    PS5 (dlc_emu.ini, fakelib modules) are backed up under
    data/backups/dlcemu/<token>/ps5 before they are replaced. Every uploaded
    file is checked by size and SHA-256. On a failure the old files go back
    and new files are removed.
    """
    cfg = cfg or {}
    if not str(cfg.get("host") or "").strip():
        raise DlcemuError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    if isinstance(job, str):
        job = _load_job(job)
    if not isinstance(job, dict) or not job.get("token") or not job.get("files"):
        raise DlcemuError("Prepare the DLC setup first, then send it to the PS5.")
    token = str(job["token"])
    _job_root(token)
    game_folder = str(job.get("gameFolder") or "")
    remote = safe_remote_folder(
        remote_folder or job.get("remoteFolder") or job.get("remote") or "", game_folder
    )
    _verify_sources(job)
    title_id = str(job.get("titleId") or "")
    if check_running and running_title(cfg, title_id):
        raise DlcemuError(
            "The game %s is running on the PS5. Close it first, then press Send again." % title_id
        )

    try:
        with ftpclient.PS5FTP(cfg, timeout=REMOTE_TIMEOUT) as client:
            try:
                root_entries = client.listdir(remote)
            except ftpclient.FTPError as exc:
                raise DlcemuError(
                    "The game folder %s is not on the PS5. Press Copy to PS5 on the Game Dump page first. [%s]"
                    % (remote, exc)
                ) from exc
            existing_root = {
                entry["name"].lower() for entry in root_entries if entry.get("dir")
            }

            skip_paths = set()
            for dlc in job.get("dlcs") or []:
                number = dlc.get("addcont")
                if number is None:
                    continue
                name = "addcont%d" % number
                match = next(
                    (entry for entry in root_entries if entry["name"].lower() == name), None
                )
                if match is None:
                    continue
                if not match.get("dir"):
                    raise DlcemuError(
                        "The PS5 game folder has a file named %s. It was not changed." % name
                    )
                folder_files = [f for f in job["files"] if f["path"].startswith(name + "/")]
                same = True
                for entry in folder_files:
                    rp = remote + "/" + entry["path"]
                    if client.remote_size(rp) != int(entry.get("size") or -1):
                        same = False
                        break
                    if hasattr(client, "stream_sha256"):
                        try:
                            remote_hash = client.stream_sha256(rp)
                        except ftpclient.FTPError:
                            same = False
                            break
                        if remote_hash.lower() != str(entry.get("sha256") or "").lower():
                            same = False
                            break
                if not same:
                    raise DlcemuError(
                        "The PS5 game folder already has %s with other files. It was not changed. "
                        "Remove that folder on the PS5 first, or set the DLC up again." % name
                    )
                skip_paths.update(entry["path"] for entry in folder_files)

            backup_dir = os.path.join(settings.BACKUP_DIR, "dlcemu", token, "ps5")
            remote_backup = {}
            for entry in job["files"]:
                rel_path = entry["path"]
                if rel_path in skip_paths:
                    continue
                rp = remote + "/" + rel_path
                remote_size = client.remote_size(rp)
                if remote_size is None:
                    continue
                same = remote_size == int(entry.get("size") or -1)
                if same and hasattr(client, "stream_sha256"):
                    try:
                        same = client.stream_sha256(rp).lower() == str(entry.get("sha256") or "").lower()
                    except ftpclient.FTPError:
                        same = False
                if same:
                    skip_paths.add(rel_path)
                    continue
                if rel_path != INI_NAME and not rel_path.startswith(FAKELIB_DIR + "/"):
                    raise DlcemuError(
                        "The PS5 file %s is different from the planned file. It was not changed. "
                        "Prepare the DLC setup again." % rp
                    )
                if remote_size > MAX_BACKUP_FILE:
                    raise DlcemuError(
                        "The PS5 file %s is too large to back up safely. It was not changed." % rp
                    )
                raw = client.download_bytes(rp, limit=MAX_BACKUP_FILE)
                dest = os.path.join(backup_dir, rel_path.replace("/", os.sep))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as handle:
                    handle.write(raw)
                remote_backup[rel_path] = dest

            uploaded = []
            newly = []
            try:
                for entry in job["files"]:
                    rel_path = entry["path"]
                    if rel_path in skip_paths:
                        continue
                    rp = remote + "/" + rel_path
                    client.upload(entry["src"], rp, ensure_parent=True)
                    uploaded.append(rel_path)
                    if rel_path not in remote_backup:
                        newly.append(rel_path)
                for entry in job["files"]:
                    rel_path = entry["path"]
                    if rel_path in skip_paths:
                        continue
                    rp = remote + "/" + rel_path
                    remote_size = client.remote_size(rp)
                    if remote_size != int(entry.get("size") or -1):
                        raise DlcemuError(
                            "The file %s on the PS5 has a different size after the upload "
                            "(%s, expected %s)." % (rel_path, remote_size, entry.get("size"))
                        )
                    if hasattr(client, "stream_sha256") and entry.get("sha256"):
                        remote_hash = client.stream_sha256(rp)
                        if remote_hash.lower() != str(entry["sha256"]).lower():
                            raise DlcemuError(
                                "The file %s on the PS5 has a different SHA-256 after the upload. "
                                "It was not kept." % rel_path
                            )
            except Exception as exc:
                errors = _rollback(client, remote, uploaded, newly, remote_backup, existing_root)
                message = "Adding the DLC to %s failed: %s" % (remote, exc)
                if errors:
                    message += " Some files could not be put back: " + "; ".join(errors[:3]) + "."
                else:
                    message += " The files on the PS5 were put back as they were."
                raise DlcemuError(message) from exc
    except ftpclient.FTPError as exc:
        raise DlcemuError("The DLC setup failed over FTP: %s" % exc) from exc

    dlc_count = len(job.get("dlcs") or [])
    skipped_count = len(job["files"]) - len(uploaded)
    backup_rel = ""
    if remote_backup:
        backup_rel = _rel(backup_dir)
    message = (
        "DLC set up for %s on the PS5: %d DLC in dlc_emu.ini, %d files sent and checked, "
        "%d already there." % (game_folder, dlc_count, len(uploaded), skipped_count)
    )
    next_steps = [
        "Close the game if it is open, then start it again.",
        "Open the game's add-on or DLC list. The DLC listed in dlc_emu.ini now shows as installed.",
        "If the DLC does not show, check that ShadowMountPlus starts the game from its folder "
        "and loads the game's fakelib folder.",
        "To undo, remove dlc_emu.ini, the fakelib modules and the addcont folders from the game folder"
        + (" or put back the copy saved on this PC." if backup_rel else "."),
    ]
    result = {
        "ok": True,
        "token": token,
        "remote": remote,
        "gameFolder": game_folder,
        "titleId": title_id,
        "dlcs": job.get("dlcs") or [],
        "uploaded": uploaded,
        "uploadedCount": len(uploaded),
        "skipped": skipped_count,
        "verified": True,
        "fileCount": len(job["files"]),
        "bytes": int(job.get("bytes") or 0),
        "addcont": job.get("addcont") or [],
        "ini": job.get("ini") or "",
        "backup": backup_rel,
        "message": message,
        "nextSteps": next_steps,
        "tool": job.get("tool") or {},
        "runningChecked": bool(check_running),
    }
    try:
        history.add("dlc", "%s (%d DLC)" % (game_folder, dlc_count), result="ok", message=message)
    except Exception:
        pass
    return result
