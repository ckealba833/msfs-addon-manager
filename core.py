"""
MSFS Addon Manager - everything that touches files (no UI).

Your add-ons live in one or more library folders (sorted in sub-folders any way you like).
Turning an add-on on creates a link to it in the MSFS 2024 Community folder; turning it off
removes the link. The add-on itself is never copied or moved, so switching is instant.

Links are directory junctions by default: they need no administrator rights and work on
any NTFS drive. Symbolic links can be chosen in Settings (needed for network shares).
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass, field

APP_NAME = "MSFS Addon Manager"
APP_VERSION = "1.1"
APP_AUTHOR = "Ridgeback"

IS_WINDOWS = os.name == "nt"
SIM_EXE = "FlightSimulator2024.exe"
STEAM_APP_ID = "2537590"
STORE_APP = r"shell:AppsFolder\Microsoft.Limitless_8wekyb3d8bbwe!App"

# MSFS content_type -> label shown in the app
TYPE_LABELS = {
    "AIRCRAFT": "Aircraft", "LIVERY": "Livery", "SCENERY": "Scenery", "MISC": "Utility",
    "CORE": "Core", "INSTRUMENTS": "Instruments", "MISSION": "Mission", "MODEL_LIBRARY": "Library",
}
TYPE_FILTERS = ["Aircraft", "Livery", "Scenery", "Library", "Utility", "Other"]

TAG_COLORS = ["#0A84FF", "#30D158", "#FF9F0A", "#FF453A", "#BF5AF2", "#64D2FF", "#FFD60A", "#FF375F",
              "#AC8E68", "#8E8E93"]


# --------------------------------------------------------------------------
# Paths / config
# --------------------------------------------------------------------------

def app_data_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def config_path() -> str:
    return os.path.join(app_data_dir(), "config.json")


THUMB_CACHE_MAX = 4000   # files kept in the thumbnail cache; the oldest go first


def thumb_cache_dir() -> str:
    d = os.path.join(app_data_dir(), "thumbs")
    os.makedirs(d, exist_ok=True)
    return d


def thumb_cache_file(src: str, w: int, h: int) -> str | None:
    """Where the ready-made (resized, rounded) thumbnail for src at w x h pixels is kept. The name
    changes when the picture changes, so an edited thumbnail is never shown stale."""
    try:
        st = os.stat(src)
    except OSError:
        return None
    tag = f"{os.path.normcase(os.path.abspath(src))}|{st.st_mtime_ns}|{st.st_size}|{w}x{h}"
    return os.path.join(thumb_cache_dir(), hashlib.sha1(tag.encode("utf-8", "ignore")).hexdigest() + ".png")


def prune_thumb_cache(limit: int = THUMB_CACHE_MAX) -> None:
    try:
        files = [e for e in os.scandir(thumb_cache_dir()) if e.name.endswith(".png")]
        if len(files) <= limit:
            return
        files.sort(key=lambda e: e.stat().st_mtime)
        for e in files[:len(files) - limit]:
            os.remove(e.path)
    except OSError:
        pass


DEFAULT_CONFIG = {
    "sim_version": "",            # MS_STORE | STEAM | CUSTOM
    "community_path": "",
    "library_roots": [],          # folders holding your add-ons
    "link_type": "junction",      # junction | symlink
    "presets": {},                # name -> [addon keys]
    "addons": {},                 # addon key -> {caption, description, url, link_name, tags, persistent,
                                  #               never, deps, conflicts}
    "tags": {},                   # tag name -> colour
    "memory": [],                 # "Save selection" slot
    "launch_target": "",          # "" = follow sim_version | STEAM | MS_STORE | CUSTOM
    "launch_exe": "",             # custom launcher
    "fast_launch": False,         # -FastLaunch (skips the intro videos)
    "setup_done": False,          # the first-launch setup was finished
    "check_updates": True,
    "addon_install_dir": "",      # library folder add-ons were last installed into
    "install_add_to_community": False,        # look for a new build on GitHub when the app starts
    "launch_preset": "",          # preset applied before launch ("" = keep current)
    "ask_preset_on_launch": True, # show the launch sheet (pick a preset) before starting MSFS
    "sort": "name",               # name | recent | size
    "auto_disable_deps": True,    # turn dependencies off again when nothing enabled needs them
    "warn_sim_running": True,
    "close_after_launch": False,
    "view": "bays",
    "side_collapsed": [],
    "livery_view": "grid",
    "liveries_unlinked": [],      # livery packages (folder names, lower case) kept out of Community on purpose        # liveries: "grid" (cards) or "list"         # sidebar sections folded shut               # list | grid | gallery
    "layout_v2": False,           # list view became the default (moves older settings over once)
    "layout_v3": False,           # 1.1: Two bays became the default view (once)
    "clean_saved": None,          # Clean Community: the add-ons to put back on Restore (None = not cleaned)
    "auto_refresh": True,         # rescan when folders change in Explorer
    "sidebar_mode": "folders",    # the sidebar lists add-ons by "folders" or by "types" (never both)
    # ---- liveries (MSFS Livery Manager, built in) - same keys livery_core expects
    "install_path": "",           # one install folder for every developer ("" = Community folder)
    "separate_install_folders": False,
    "install_paths": {},          # developer -> install folder ("" = Community folder)
    "past_install_paths": [],     # folders used before - still scanned
    "folder_overrides": {},       # aircraft -> folder name under SimObjects/Airplanes
    "show_all_aircraft": False,
    "organise_dismissed": False,
    "livery_expanded": [],        # livery developers opened in the sidebar (the rest start folded)
    "last_browse_dir": "",
    "liveries_imported": False,   # settings taken over from the standalone MSFS Livery Manager once
    "last_view": "all",
    "expanded": [],               # library folders opened in the sidebar (the rest start folded)
    "sizes": {},                  # path -> [mtime, bytes] cache
    "backup_dir": "",
    "backup_days": 0,             # automatic backup every N days (0 = off)
    "last_backup": 0,
    "copy_from_community": False, # copy + delete instead of move when taking folders out of Community
    "root_captions": {},          # library folder -> name shown in the sidebar
    "folder_colors": {},          # library folder -> colour
    "preset_folders": {},         # preset -> folders that were fully on when it was saved
    "preset_auto_new": True,      # new add-ons in those folders join the preset
    "preset_lists": {},           # name -> [preset names] (apply several at once)
    "show_hidden": False,
    "hide_empty_folders": False,
}


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(config_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
            if cfg.get("last_view") == "fixer":     # the Conflict Fixer was removed
                cfg["last_view"] = "all"
            if "setup_done" not in data:   # settings from before the setup existed: once only
                cfg["fast_launch"] = False                       # now off by default
                cfg["setup_done"] = bool(cfg.get("community_path") and cfg.get("library_roots"))
            # sidebar headings renamed: keep sections folded that were folded
            ren = {"BROWSE": "ADD-ONS", "ADDONS": "ADD-ONS", "LIVERIES": "LIVERIES", "LIVERY MANAGER": "LIVERIES"}
            cfg["side_collapsed"] = list(dict.fromkeys(ren.get(c, c) for c in cfg.get("side_collapsed", [])))
            # 1.1: In / Not in Community, Always On, Same Name, Missing Dependencies left the sidebar
            if cfg.get("last_view") in ("on", "off", "always"):
                cfg["last_view"] = "all"
            elif cfg.get("last_view") in ("dupes", "missing"):
                cfg["last_view"] = "attention"
            # 2.1 and older: folders set to "By type" one by one -> types for the whole sidebar
            if "sidebar_mode" not in data and data.get("flat_roots"):
                cfg["sidebar_mode"] = "types"
    except (OSError, ValueError):
        pass
    if not cfg.get("layout_v2"):
        cfg["view"], cfg["layout_v2"] = "list", True
    if not cfg.get("layout_v3"):
        cfg["view"], cfg["layout_v3"] = "bays", True
    for k in ("presets", "addons", "tags", "sizes", "root_captions", "folder_colors", "preset_folders",
              "preset_lists", "install_paths", "folder_overrides"):
        if not isinstance(cfg.get(k), dict):
            cfg[k] = {}
    for k in ("library_roots", "memory", "expanded", "past_install_paths", "livery_expanded", "liveries_unlinked",
              "side_collapsed"):
        if not isinstance(cfg.get(k), list):
            cfg[k] = []
    return cfg


_save_lock = threading.Lock()


def save_config(cfg: dict) -> None:
    with _save_lock:
        for _ in range(5):            # the settings can change while a background job saves: try again
            try:
                text = json.dumps(cfg, indent=1)
                break
            except RuntimeError:
                time.sleep(0.02)
        else:
            return
        try:
            tmp = config_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, config_path())
        except OSError:
            pass


def backup_config(cfg: dict, folder: str) -> str:
    """Zip config.json into the backup folder. Returns the zip path."""
    save_config(cfg)
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, f"MSFS Addon Manager backup {time.strftime('%Y-%m-%d %H-%M')}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(config_path(), "config.json")
    return out


def restore_config(zip_path: str) -> dict:
    with zipfile.ZipFile(zip_path) as z:
        data = json.loads(z.read("config.json").decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a settings backup")
    with open(config_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    return load_config()


def lp(path: str) -> str:
    """Long-path-safe version of a path on Windows (\\\\?\\ prefix)."""
    if not IS_WINDOWS:
        return path
    p = os.path.abspath(path)
    if p.startswith("\\\\?\\"):
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


@functools.lru_cache(maxsize=16384)
def norm(p: str) -> str:
    """Comparable form of a path (case, separators, long-path prefix). Cached: it is called very often."""
    if p.startswith("\\\\?\\UNC\\"):
        p = "\\\\" + p[8:]
    elif p.startswith("\\\\?\\"):
        p = p[4:]
    return os.path.normcase(os.path.normpath(p))


def under(path: str, root: str) -> bool:
    a, b = norm(path), norm(root)
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


# --------------------------------------------------------------------------
# MSFS 2024 locations
# --------------------------------------------------------------------------

def usercfg_candidates(sim_version: str) -> list[str]:
    la = os.environ.get("LOCALAPPDATA", "")
    ad = os.environ.get("APPDATA", "")
    store = os.path.join(la, "Packages", "Microsoft.Limitless_8wekyb3d8bbwe", "LocalCache", "UserCfg.opt")
    steam = os.path.join(ad, "Microsoft Flight Simulator 2024", "UserCfg.opt")
    if sim_version == "MS_STORE":
        return [store]
    if sim_version == "STEAM":
        return [steam]
    return [store, steam]


def read_installed_packages_path(usercfg: str) -> str | None:
    try:
        with open(usercfg, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if line.startswith("InstalledPackagesPath"):
                    m = re.search(r'"(.+)"', line)
                    if m:
                        return m.group(1)
    except OSError:
        pass
    return None


def detect_community(sim_version: str) -> tuple[str | None, str | None]:
    """(community_path, detected_sim_version) for MSFS 2024."""
    versions = [sim_version] if sim_version in ("MS_STORE", "STEAM") else ["MS_STORE", "STEAM"]
    for v in versions:
        for cfg in usercfg_candidates(v):
            root = read_installed_packages_path(cfg)
            if root:
                community = os.path.join(root, "Community")
                if os.path.isdir(community):
                    return community, v
    return None, None


# --------------------------------------------------------------------------
# Links (junctions / symbolic links)
# --------------------------------------------------------------------------

def is_link(path: str) -> bool:
    try:
        return os.path.islink(path) or bool(getattr(os.path, "isjunction", lambda p: False)(path))
    except OSError:
        return False


def link_target(path: str) -> str | None:
    """Where a link points, even when the target is gone."""
    try:
        t = os.readlink(path)
    except (OSError, ValueError):
        return None
    if t.startswith("\\\\?\\UNC\\"):
        t = "\\\\" + t[8:]
    elif t.startswith("\\\\?\\"):
        t = t[4:]
    if not os.path.isabs(t):
        t = os.path.join(os.path.dirname(path), t)
    return os.path.normpath(t)


def create_link(link: str, target: str, kind: str = "junction") -> None:
    if os.path.lexists(link):
        if is_link(link) and link_target(link) and norm(link_target(link)) == norm(target):
            return
        raise FileExistsError(f"“{os.path.basename(link)}” already exists in the Community folder")
    if IS_WINDOWS and kind == "junction":
        import _winapi  # noqa: PLC0415
        _winapi.CreateJunction(os.path.abspath(target), os.path.abspath(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def remove_link(link: str) -> None:
    """Remove a link without touching what it points to. Never deletes a real folder."""
    if not is_link(link):
        if os.path.exists(link):
            raise IsADirectoryError(f"“{os.path.basename(link)}” is a real folder, not a link")
        return
    try:
        os.unlink(link)
    except (IsADirectoryError, PermissionError, OSError):
        os.rmdir(link)          # junctions on Windows


# --------------------------------------------------------------------------
# MSFS Livery Manager (Ridgeback) - its folders are left alone
# --------------------------------------------------------------------------

LM_PREFIX = "livery-manager-"
LM_KEYS = ("install_path", "separate_install_folders", "install_paths", "past_install_paths", "folder_overrides",
           "show_all_aircraft", "organise_dismissed", "last_browse_dir")


def import_livery_settings(cfg: dict) -> bool:
    """Once: take over the standalone MSFS Livery Manager's settings (install folders, aircraft
    folder fixes...), so nothing has to be set again and no livery moves. True if anything came over."""
    if cfg.get("liveries_imported"):
        return False
    cfg["liveries_imported"] = True
    import livery_core  # noqa: PLC0415
    base = os.path.dirname(livery_core.app_data_dir())
    if not any(os.path.isfile(os.path.join(base, n, "config.json"))
               for n in (livery_core.APP_NAME, *livery_core.OLD_APP_NAMES)):
        return False
    old = livery_core.load_config()
    for k in LM_KEYS:
        if old.get(k) not in (None, "", [], {}):
            cfg[k] = old[k]
    if not cfg.get("community_path") and old.get("community_path"):
        cfg["community_path"], cfg["sim_version"] = old["community_path"], old.get("sim_version", "")
    return True


def retire_livery_app_folders() -> list[str]:
    """MSFS Livery Manager is part of this app now, so its settings folder (and PMDG Livery Manager's) in
    AppData goes: whatever is left in it is moved into this app's folder under 'Imported from …', then
    the old folder is removed. Nothing is deleted. Returns the folders that were tidied away."""
    import livery_core  # noqa: PLC0415
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    done = []
    for name in (livery_core.APP_NAME, *livery_core.OLD_APP_NAMES):
        old = os.path.join(base, name)
        if not os.path.isdir(old) or os.path.normcase(old) == os.path.normcase(app_data_dir()):
            continue
        try:
            if os.listdir(old):
                dest = os.path.join(app_data_dir(), f"Imported from {name}")
                n = 2
                while os.path.exists(dest):
                    dest = os.path.join(app_data_dir(), f"Imported from {name} ({n})")
                    n += 1
                shutil.move(old, dest)
            else:
                os.rmdir(old)
            done.append(name)
        except OSError:
            pass          # in use (the old app still open?) - tried again next start
    return done


def livery_install_dirs(cfg: dict) -> list[str]:
    """Livery install folders outside Community (their packages are linked in automatically)."""
    import livery_core  # noqa: PLC0415
    comm = cfg.get("community_path") or ""
    return [os.path.normpath(p) for p in livery_core.extra_install_roots(cfg)
            if not (comm and (under(p, comm) or under(comm, p)))]


def is_livery_manager(name: str, path: str | None = None, lm_dirs: list[str] | None = None) -> bool:
    if name.lower().startswith(LM_PREFIX):
        return True
    return bool(path and lm_dirs and any(under(path, d) for d in lm_dirs))


def dir_signature(paths: list[str]) -> tuple:
    """Cheap fingerprint of folders: changes when something is added, removed or renamed in them."""
    out = []
    for p in paths:
        try:
            out.append((p, os.stat(p).st_mtime_ns))
        except OSError:
            out.append((p, 0))
    return tuple(out)


# --------------------------------------------------------------------------
# Library scan
# --------------------------------------------------------------------------

@dataclass
class Addon:
    key: str                 # folder name, lower-case - what presets and settings refer to
    name: str                # folder name on disk
    path: str                # the add-on folder (holds manifest.json)
    root: str                # library folder it lives in
    folder: str              # parent folder (a category in the library)
    title: str = ""
    creator: str = ""
    version: str = ""
    ctype: str = "Other"
    package_deps: list[str] = field(default_factory=list)   # manifest "dependencies" names
    thumbnail: str | None = None
    mtime: float = 0.0
    enabled: bool = False
    link_name: str = ""
    duplicate: bool = False
    lm: bool = False         # a package of MSFS Livery Manager: can be linked, never moved/deleted here
    build: str = "2020"      # sim it was built for: "2024" (MSFS 2024 SDK) or "2020" (runs in compatibility)

    @property
    def display(self) -> str:
        return self.title or self.name


@dataclass
class CommunityItem:
    name: str
    path: str
    kind: str                # managed | external | broken | folder
    target: str | None = None
    addon_key: str | None = None
    title: str = ""
    ctype: str = ""


def read_manifest(path: str) -> dict:
    try:
        with open(os.path.join(lp(path), "manifest.json"), "r", encoding="utf-8-sig", errors="ignore") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def built_for(manifest: dict) -> str:
    """Packages built with the MSFS 2024 tools say so in manifest.json ("builder" and
    "minimum_compatibility_version"); MSFS 2020 packages have neither."""
    builder = str(manifest.get("builder") or "")
    if "2024" in builder or manifest.get("minimum_compatibility_version"):
        return "2024"
    return "2020"


def type_label(content_type: str) -> str:
    return TYPE_LABELS.get((content_type or "").upper(), "Other" if content_type else "Other")


def find_thumbnail(path: str) -> str | None:
    """ContentInfo/<package>/Thumbnail.* first (what MSFS shows), then a shallow look around."""
    ci = os.path.join(path, "ContentInfo")
    try:
        for d in os.scandir(lp(ci)):
            if d.is_dir():
                for f in os.scandir(d.path):
                    if f.is_file() and f.name.lower().startswith("thumbnail") and \
                            f.name.lower().endswith((".jpg", ".jpeg", ".png")):
                        return os.path.join(ci, d.name, f.name)
    except OSError:
        pass
    budget = 600
    best = None
    for dirpath, dirnames, filenames in os.walk(lp(path)):
        dirnames[:] = [d for d in dirnames if not d.lower().startswith(("model", "sound", "panel", "scenery"))]
        for fn in filenames:
            low = fn.lower()
            if low.startswith("thumbnail") and low.endswith((".jpg", ".jpeg", ".png")):
                if "_small" not in low:
                    return os.path.join(dirpath, fn).replace("\\\\?\\", "", 1)
                best = best or os.path.join(dirpath, fn).replace("\\\\?\\", "", 1)
        budget -= len(filenames) + 1
        if budget <= 0:
            break
    return best


def _key(name: str) -> str:
    return name.lower()


_MANIFESTS: dict[str, tuple] = {}   # add-on path -> (manifest mtime_ns, size, fields): skips re-reading unchanged files


def _manifest_fields(path: str):
    """What the library needs from manifest.json, or None if there isn't one. Cached per file until it changes."""
    mf = os.path.join(path, "manifest.json")
    try:
        st = os.stat(lp(mf))
    except OSError:
        return None
    hit = _MANIFESTS.get(path)
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    m = read_manifest(path)
    deps = [d.get("name", "") for d in m.get("dependencies", []) if isinstance(d, dict)]
    fields = dict(title=str(m.get("title") or "").strip(), creator=str(m.get("creator") or "").strip(),
                  version=str(m.get("package_version") or ""), ctype=type_label(str(m.get("content_type") or "")),
                  package_deps=[d for d in deps if d], mtime=st.st_mtime, build=built_for(m))
    _MANIFESTS[path] = (st.st_mtime_ns, st.st_size, fields)
    return fields


def scan_library(roots: list[str], lm_dirs: list[str] | None = None) -> tuple[list[Addon], list[str]]:
    """Every add-on in the library roots, and every category folder (for the sidebar).
    Packages of MSFS Livery Manager are flagged (Addon.lm): they can be linked into Community like
    any add-on, but this app never moves, deletes or renames them."""
    addons: list[Addon] = []
    folders: list[str] = []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        folders.append(os.path.normpath(root))
        stack = [os.path.normpath(root)]
        while stack:
            cur = stack.pop()
            try:
                entries = sorted(os.scandir(cur), key=lambda e: e.name.lower())
            except OSError:
                continue
            for e in entries:
                if not e.is_dir() or e.name.startswith((".", "_")) and e.name != "_":
                    continue
                f = _manifest_fields(e.path)
                if f is not None:
                    addons.append(Addon(
                        key=_key(e.name), name=e.name, path=os.path.normpath(e.path), root=os.path.normpath(root),
                        folder=os.path.normpath(cur), title=f["title"], creator=f["creator"], version=f["version"],
                        ctype=f["ctype"], package_deps=list(f["package_deps"]), mtime=f["mtime"],
                        lm=is_livery_manager(e.name, e.path, lm_dirs), build=f["build"]))
                else:
                    folders.append(os.path.normpath(e.path))
                    stack.append(e.path)
    seen: dict[str, int] = {}
    for a in addons:
        seen[a.key] = seen.get(a.key, 0) + 1
    for a in addons:
        a.duplicate = seen[a.key] > 1
    # Sort as a tree, one folder level at a time (a plain text sort puts "Aircraft Enhancements"
    # between "Aircraft" and "Aircraft\fnx-...", because a space sorts before the backslash).
    order = [os.path.normpath(r) for r in roots if r and os.path.isdir(r)]

    def tree_key(p):
        root = next((i for i, r in enumerate(order) if under(p, r)), len(order))
        rel = os.path.relpath(p, order[root]) if root < len(order) else p
        return (root, [] if rel == "." else [part.lower() for part in rel.split(os.sep)])
    folders.sort(key=tree_key)
    return addons, folders


def scan_community(community: str, addons: list[Addon], roots: list[str],
                   lm_dirs: list[str] | None = None) -> list[CommunityItem]:
    """What's in Community, and which add-ons are on. Marks Addon.enabled in place."""
    by_path = {norm(a.path): a for a in addons}
    out: list[CommunityItem] = []
    for a in addons:
        a.enabled = False
    try:
        entries = sorted(os.scandir(community), key=lambda e: e.name.lower())
    except OSError:
        return out
    for e in entries:
        if e.name.startswith("."):
            continue
        target = link_target(e.path) if is_link(e.path) else None
        linked = by_path.get(norm(target)) if target and os.path.isdir(target) else None
        if not linked and is_livery_manager(e.name, target or e.path, lm_dirs):
            m = read_manifest(e.path) if os.path.isdir(e.path) else {}
            out.append(CommunityItem(e.name, e.path, "livery_manager", link_target(e.path) if is_link(e.path) else None,
                                     title=str(m.get("title") or ""), ctype="Livery"))
            continue
        if is_link(e.path):
            t = link_target(e.path)
            if not t or not os.path.isdir(t):
                out.append(CommunityItem(e.name, e.path, "broken", t))
                continue
            a = by_path.get(norm(t))
            if a:
                a.enabled = True
                a.link_name = e.name
                out.append(CommunityItem(e.name, e.path, "managed", t, a.key, a.display, a.ctype))
            elif any(under(t, r) for r in roots):
                out.append(CommunityItem(e.name, e.path, "external", t))   # inside the library, not an add-on
            else:
                m = read_manifest(t)
                out.append(CommunityItem(e.name, e.path, "external", t, title=str(m.get("title") or ""),
                                         ctype=type_label(str(m.get("content_type") or ""))))
        elif e.is_dir():
            m = read_manifest(e.path)
            out.append(CommunityItem(e.name, e.path, "folder", title=str(m.get("title") or ""),
                                     ctype=type_label(str(m.get("content_type") or "")) if m else ""))
    return out


def folder_size(path: str) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(lp(path)):
        for f in files:
            try:
                total += os.stat(os.path.join(dirpath, f)).st_size
            except OSError:
                pass
    return total


def human_size(n: int | None) -> str:
    if n is None:
        return "…"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def free_space(path: str) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


# --------------------------------------------------------------------------
# Per-add-on settings
# --------------------------------------------------------------------------

def meta(cfg: dict, key: str) -> dict:
    return cfg["addons"].get(key, {})


def set_meta(cfg: dict, key: str, **values) -> None:
    m = dict(cfg["addons"].get(key, {}))
    for k, v in values.items():
        if v in (None, "", [], False):
            m.pop(k, None)
        else:
            m[k] = v
    if m:
        cfg["addons"][key] = m
    else:
        cfg["addons"].pop(key, None)


def link_name_for(cfg: dict, a: Addon) -> str:
    return meta(cfg, a.key).get("link_name") or a.name


def deps_of(cfg: dict, key: str, addons: dict | None = None) -> list[str]:
    """What an add-on needs: the ones you set, plus (when addons is given) the libraries its own
    manifest.json declares that are in your library."""
    out = list(meta(cfg, key).get("deps", []))
    a = addons.get(key) if addons else None
    if a:
        for d in declared_deps(a, addons):
            if d not in out:
                out.append(d)
    return out


def declared_deps(a: "Addon", addons: dict) -> list[str]:
    """Dependencies listed in the add-on's manifest that are add-ons in your library."""
    return [d.lower() for d in a.package_deps if d.lower() in addons and d.lower() != a.key]


def conflicts_of(cfg: dict, key: str) -> list[str]:
    return list(meta(cfg, key).get("conflicts", []))


def dependents_of(cfg: dict, key: str, addons: dict | None = None) -> list[str]:
    out = [k for k, m in cfg["addons"].items() if key in m.get("deps", [])]
    if addons:
        out += [k for k, a in addons.items() if k not in out and key in declared_deps(a, addons)]
    return out


# Core packages that ship with MSFS itself (streamed or built in) - never reported missing.
CORE_PREFIXES = ("fs-", "asobo-", "microsoft-", "fs20", "fs24", "msfs-", "workingtitle-")


def missing_deps(cfg: dict, addons: dict, present: set[str]) -> dict[str, list[tuple[str, str]]]:
    """For every add-on in Community: dependencies that aren't there.
    Returns key -> [(name, 'off' | 'missing')]. 'off' = in your library but not in Community;
    'missing' = not installed anywhere (needs downloading). present = folder names (lower-case)
    in Community and the Official folder."""
    out: dict[str, list[tuple[str, str]]] = {}
    for k, a in addons.items():
        if not a.enabled:
            continue
        probs = []
        names = list(meta(cfg, k).get("deps", [])) + [d.lower() for d in a.package_deps]
        for d in dict.fromkeys(names):
            if d == k or d.startswith(CORE_PREFIXES):
                continue
            if d in addons:
                if not addons[d].enabled:
                    probs.append((d, "off"))
            elif d not in present:
                probs.append((d, "missing"))
        if probs:
            out[k] = probs
    return out


# --------------------------------------------------------------------------
# Switching add-ons on and off
# --------------------------------------------------------------------------

@dataclass
class Plan:
    enable: list[str] = field(default_factory=list)
    disable: list[str] = field(default_factory=list)


@dataclass
class Result:
    done_on: list[str] = field(default_factory=list)
    done_off: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def message(self) -> str:
        parts = []
        if self.done_on:
            parts.append(f"{len(self.done_on)} on")
        if self.done_off:
            parts.append(f"{len(self.done_off)} off")
        return ("Turned " + " and ".join(parts) + "." if parts else "No changes.") + \
            (f" {len(self.errors)} couldn't be changed." if self.errors else "")


def resolve(cfg: dict, addons: dict[str, Addon], want_on: set[str], want_off: set[str],
            explicit: set[str] | None = None) -> Plan:
    """Work out the full change. Dependencies come along when something turns on; add-ons set to
    'never' stay off (unless you switched that one on yourself); add-ons that conflict with what
    turns on go off; dependencies that nothing needs any more go off (when that setting is on)."""
    explicit = set(explicit or ())
    current = {k for k, a in addons.items() if a.enabled}
    final = (current - want_off) | {k for k in want_on if k in addons}
    switched_off = explicit & set(want_off)               # what you turned off yourself stays off
    todo = list(final)
    while todo:                                           # dependencies of everything on, all the way down
        k = todo.pop()
        for d in deps_of(cfg, k, addons):
            if d in addons and d not in final and d not in switched_off:
                final.add(d)
                todo.append(d)
    final = {k for k in final if k in current or k in explicit or not meta(cfg, k).get("never")}
    for k in list(final - current):                       # conflicts: what was just turned on wins
        for c in conflicts_of(cfg, k):
            if c in final and c not in explicit and c not in want_on:
                final.discard(c)
    if cfg.get("auto_disable_deps", True):
        changed = True
        while changed:
            changed = False
            for k in list(final):
                users = [u for u in dependents_of(cfg, k, addons) if u in addons]
                if not users or k in want_on or meta(cfg, k).get("persistent"):
                    continue
                if not any(u in final for u in users) and any(u in current for u in users):
                    final.discard(k)
                    changed = True
    return Plan(enable=sorted(final - current), disable=sorted(current - final))


def apply_plan(cfg: dict, addons: dict[str, Addon], plan: Plan, community: str, progress=None) -> Result:
    res = Result()
    kind = cfg.get("link_type", "junction")
    total = max(1, len(plan.enable) + len(plan.disable))
    n = 0
    for k in plan.disable:
        a = addons[k]
        try:
            remove_link(os.path.join(community, a.link_name or link_name_for(cfg, a)))
            a.enabled = False
            res.done_off.append(k)
        except OSError as e:
            res.errors.append(f"{a.display}: {e}")
        n += 1
        if progress:
            progress(n / total, f"Turning off {a.display}…")
    for k in plan.enable:
        a = addons[k]
        name = link_name_for(cfg, a)
        try:
            create_link(os.path.join(community, name), a.path, kind)
            a.enabled = True
            a.link_name = name
            res.done_on.append(k)
        except OSError as e:
            msg = str(e)
            if getattr(e, "winerror", None) == 1314:
                msg = "Windows needs administrator rights or Developer Mode for symbolic links - " \
                      "switch Settings → Link type to Junction"
            elif getattr(e, "winerror", None) in (1, 4390):
                msg = "the drive doesn't support links (exFAT?) - use an NTFS drive"
            res.errors.append(f"{a.display}: {msg}")
        n += 1
        if progress:
            progress(n / total, f"Turning on {a.display}…")
    return res


def preset_keys(cfg: dict, addons: dict[str, Addon], preset: str) -> set[str]:
    keys = {k for k in cfg["presets"].get(preset, []) if k in addons}
    if cfg.get("preset_auto_new", True):
        for f in cfg["preset_folders"].get(preset, []):
            keys |= {k for k, a in addons.items() if under(a.path, f)}
    return keys


def full_folders(addons: dict[str, Addon], folders: list[str]) -> list[str]:
    """Library folders whose add-ons are all on (for 'new add-ons join the preset')."""
    out = []
    for f in folders:
        inside = [a for a in addons.values() if under(a.path, f)]
        if inside and all(a.enabled for a in inside):
            if not any(under(f, o) for o in out):
                out.append(f)
    return out


def preset_plan(cfg: dict, addons: dict[str, Addon], preset: str, mode: str) -> tuple[set, set]:
    """mode: replace (only the preset + always-on), add (on top of what's on), remove (turn the
    preset's add-ons off). Returns (want_on, want_off)."""
    keys = preset_keys(cfg, addons, preset)
    persistent = {k for k in addons if meta(cfg, k).get("persistent")}
    on = {k for k, a in addons.items() if a.enabled}
    if mode == "replace":
        return keys | persistent, on - keys - persistent
    if mode == "add":
        return keys, set()
    return set(), keys - persistent


# --------------------------------------------------------------------------
# Library housekeeping
# --------------------------------------------------------------------------

def _rmtree(path: str) -> None:
    def onerr(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass
    if sys.version_info >= (3, 12):
        shutil.rmtree(lp(path), onexc=onerr)
    else:  # pragma: no cover
        shutil.rmtree(lp(path), onerror=onerr)


class LiveryManagerPackage(OSError):
    pass


def _not_lm(a: Addon, what: str) -> None:
    if a.lm:
        raise LiveryManagerPackage(f"“{a.display}” is a livery package - {what} its liveries in Livery Manager")


def delete_addon(cfg: dict, a: Addon, community: str) -> None:
    _not_lm(a, "delete")
    if a.enabled:
        remove_link(os.path.join(community, a.link_name or link_name_for(cfg, a)))
    _rmtree(a.path)
    if os.path.exists(a.path):
        raise OSError("some files are in use - close MSFS and try again")


def move_addon(cfg: dict, a: Addon, dest_folder: str, community: str) -> str:
    """Move an add-on to another library folder, keeping it on if it was on."""
    _not_lm(a, "move")
    new = os.path.join(dest_folder, a.name)
    if os.path.exists(new):
        raise FileExistsError(f"“{a.name}” already exists in that folder")
    was_on = a.enabled
    link = os.path.join(community, a.link_name or link_name_for(cfg, a))
    if was_on:
        remove_link(link)
    try:
        shutil.move(lp(a.path), lp(new))
    except OSError:
        if was_on:
            create_link(link, a.path, cfg.get("link_type", "junction"))
        raise
    if was_on:
        create_link(link, new, cfg.get("link_type", "junction"))
    return new


def move_into_library(item: CommunityItem, dest_folder: str, cfg: dict) -> str:
    """Move a real folder out of Community into the library and link it back (stays on)."""
    new = os.path.join(dest_folder, item.name)
    if os.path.exists(new):
        raise FileExistsError(f"“{item.name}” already exists in that library folder")
    if cfg.get("copy_from_community"):
        try:
            shutil.copytree(lp(item.path), lp(new))
        except (OSError, shutil.Error):
            if os.path.exists(lp(new)):
                _rmtree(new)              # a half copy is no use - the original is untouched
            raise
        _rmtree(item.path)
        if os.path.exists(lp(item.path)):
            raise OSError(f"“{item.name}” was copied into your library, but some of its files in Community are in "
                          "use - close MSFS, delete the leftover folder in Community, then add it again")
    else:
        shutil.move(lp(item.path), lp(new))
    create_link(item.path, new, cfg.get("link_type", "junction"))
    return new


def move_to_community(cfg: dict, a: Addon, community: str) -> str:
    """Take an add-on out of the library and put the real folder in Community."""
    _not_lm(a, "manage")
    dest = os.path.join(community, link_name_for(cfg, a))
    link = os.path.join(community, a.link_name or link_name_for(cfg, a))
    own_link = a.enabled and norm(link) == norm(dest)        # its own link is in the way: that's fine
    if os.path.lexists(dest) and not own_link:
        raise FileExistsError(f"“{os.path.basename(dest)}” already exists in the Community folder")
    if a.enabled:
        remove_link(link)
    try:
        shutil.move(lp(a.path), lp(dest))
    except OSError:
        if a.enabled and os.path.isdir(a.path):
            create_link(link, a.path, cfg.get("link_type", "junction"))   # put things back as they were
        raise
    return dest


def rename_link(cfg: dict, a: Addon, new_name: str, community: str) -> None:
    """Change the name used for the add-on's link in Community (relinks it if it's on)."""
    new_name = new_name.strip()
    if a.lm and new_name != a.name:
        raise LiveryManagerPackage("Livery packages keep their own name in Community")
    if a.enabled and new_name and new_name != a.link_name:
        dest = community
        target = os.path.join(dest, new_name)
        if os.path.lexists(target):
            raise FileExistsError(f"“{new_name}” already exists in the Community folder")
        remove_link(os.path.join(dest, a.link_name))
        create_link(target, a.path, cfg.get("link_type", "junction"))
        a.link_name = new_name
    set_meta(cfg, a.key, link_name=new_name if new_name != a.name else "")


def forget(cfg: dict, key: str) -> None:
    cfg["addons"].pop(key, None)
    for p in cfg["presets"]:
        cfg["presets"][p] = [k for k in cfg["presets"][p] if k != key]
    for m in cfg["addons"].values():
        for f in ("deps", "conflicts"):
            if key in m.get(f, []):
                m[f] = [k for k in m[f] if k != key]


_EPOCH_AS_FILETIME = 116444736000000000


def write_layout(package_dir: str) -> int:
    """Regenerate layout.json (as MSFSLayoutGenerator does). Returns the package size."""
    content = []
    total = 0
    base = lp(package_dir)
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, base).replace("\\", "/")
            if rel.lower() in ("layout.json", "manifest.json", "msfslayoutgenerator.exe") or fn.startswith("."):
                continue
            st = os.stat(full)
            total += st.st_size
            content.append({"path": rel, "size": st.st_size,
                            "date": int(st.st_mtime * 10_000_000) + _EPOCH_AS_FILETIME})
    with open(os.path.join(base, "layout.json"), "w", encoding="utf-8") as f:
        json.dump({"content": content}, f, indent=2)
    mpath = os.path.join(base, "manifest.json")
    try:
        with open(mpath, "r", encoding="utf-8-sig") as f:
            manifest = json.load(f)
        manifest["total_package_size"] = str(total).zfill(20)
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    except (OSError, ValueError):
        pass
    return total


# --------------------------------------------------------------------------
# Launching MSFS 2024 (+ your companion apps)
# --------------------------------------------------------------------------

def _tasklist() -> set[str]:
    if not IS_WINDOWS:
        return set()
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, timeout=8,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.split('","')[0].strip('"').lower() for line in out.splitlines() if line}


_sim_cache = [0.0, False]


def sim_running(max_age: float = 3.0) -> bool:
    if time.time() - _sim_cache[0] > max_age:
        _sim_cache[:] = [time.time(), SIM_EXE.lower() in _tasklist()]
    return bool(_sim_cache[1])


def launch_sim(cfg: dict) -> None:
    target = cfg.get("launch_target") or cfg.get("sim_version") or "MS_STORE"
    fast = " -FastLaunch" if cfg.get("fast_launch") else ""
    if target == "CUSTOM":
        exe = cfg.get("launch_exe", "")
        if not exe or not os.path.isfile(exe):
            raise FileNotFoundError("Choose the program that starts MSFS 2024 in Settings → Launch")
        subprocess.Popen([exe] + (["-FastLaunch"] if fast else []), cwd=os.path.dirname(exe))
    elif target == "STEAM":
        os.startfile(f"steam://run/{STEAM_APP_ID}//{fast.strip()}/")  # type: ignore[attr-defined]
    else:
        subprocess.Popen(f'cmd /C start "" {STORE_APP}{fast}', shell=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def launch_in_background(cfg: dict, status=None) -> None:
    try:
        launch_sim(cfg)
        if status:
            status("MSFS 2024 is starting…")
    except OSError as e:
        if status:
            status(f"Couldn't start MSFS 2024: {e}")


def official_candidates(community: str) -> list[str]:
    parent = os.path.dirname(os.path.normpath(community or "."))
    return [p for p in (os.path.join(parent, "Official", "OneStore"), os.path.join(parent, "Official", "Steam"))
            if os.path.isdir(p)]


# --------------------------------------------------------------------------
# Updates (from the newest release on GitHub)
# --------------------------------------------------------------------------

REPO = "ckealba833/msfs-addon-manager"
RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/latest"


def build_stamp() -> tuple[str, str]:
    """(commit, date) this exe was built from - written by the GitHub build. ("", "") when run from source."""
    try:
        import build_info  # noqa: PLC0415
        return getattr(build_info, "BUILD", ""), getattr(build_info, "BUILT", "")
    except ImportError:
        return "", ""


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _get_json(url: str, timeout: float = 10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https URL
        return json.loads(r.read().decode("utf-8"))


def check_update(timeout: float = 10) -> dict | None:
    """The newest release, if it's a different build from this one: {commit, date, notes, url, size}.
    None when this is the newest. Raises OSError / ValueError when GitHub can't be reached."""
    data = _get_json(RELEASE_API, timeout)
    body = str(data.get("body") or "")
    m = re.search(r"commit ([0-9a-f]{7,40})", body)
    asset = next((a for a in data.get("assets", []) if str(a.get("name", "")).lower().endswith(".exe")), None)
    if not m or not asset:
        return None
    commit = m.group(1)[:7]
    if commit == build_stamp()[0][:7]:
        return None
    notes = re.search(r"What's new: (.+)", body)
    date = re.search(r" on (\d{4}-\d\d-\d\d[^.]*)\.", body)
    return {"commit": commit, "date": date.group(1) if date else str(data.get("published_at") or "")[:10],
            "notes": notes.group(1).strip() if notes else "", "url": asset.get("browser_download_url"),
            "size": int(asset.get("size") or 0)}


def download_update(info: dict, progress=None) -> str:
    """Download the new exe next to the temp folder. Returns its path. progress(fraction)."""
    folder = os.path.join(tempfile.gettempdir(), f"{APP_NAME} update")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"{APP_NAME}.exe")
    part = dest + ".part"
    req = urllib.request.Request(info["url"], headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:  # noqa: S310
        total = int(r.headers.get("Content-Length") or info.get("size") or 0)
        got = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if progress and total:
                progress(min(1.0, got / total))
    if info.get("size") and os.path.getsize(part) != info["size"]:
        os.remove(part)
        raise OSError("The download was incomplete - try again.")
    os.replace(part, dest)
    return dest


def install_update(new_exe: str) -> None:
    """Replace this exe with new_exe once the app has closed, then start it again. Runs a tiny script
    that waits for the app to exit (the running exe can't be overwritten), swaps the file and relaunches."""
    if not (IS_WINDOWS and is_frozen()):
        raise OSError("Updates are installed by the Windows app (not when running from source).")
    current = sys.executable
    script = os.path.join(os.path.dirname(new_exe), "finish-update.cmd")
    pid = os.getpid()
    with open(script, "w", encoding="utf-8") as f:
        f.write(f"""@echo off
set "NEW={new_exe}"
set "OLD={current}"
set n=0
:wait
tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul
if errorlevel 1 goto swap
timeout /t 1 /nobreak >nul
goto wait
:swap
move /y "%NEW%" "%OLD%" >nul 2>&1
if not errorlevel 1 goto launch
set /a n+=1
if %n% geq 60 goto launch
timeout /t 1 /nobreak >nul
goto swap
:launch
start "" "%OLD%"
(goto) 2>nul & del "%~f0"
""")
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")   # the new exe unpacks itself fresh
    subprocess.Popen(["cmd", "/c", script], env=env, close_fds=True,
                     creationflags=0x08000000 | 0x00000200)     # no window, own process group


# --------------------------------------------------------------------------
# Installing add-ons (drag & drop or Install Add-ons…) into a library folder
# --------------------------------------------------------------------------

@dataclass
class FoundAddon:
    """An add-on found in something dropped: a folder holding manifest.json, on disk or inside a zip."""
    name: str            # package folder name (what goes into the library and Community)
    title: str
    ctype: str
    size: int
    source: str          # the zip or folder it came from
    inner: str = ""      # zips: the package folder's path inside the zip ("" = on disk)
    is_zip: bool = False


def _found_from_manifest(name, data, size, source, inner="", is_zip=False):
    try:
        m = json.loads(data.decode("utf-8-sig")) if isinstance(data, bytes) else data
    except ValueError:
        m = {}
    if not isinstance(m, dict):
        m = {}
    return FoundAddon(name=name, title=str(m.get("title") or name).strip(),
                      ctype=type_label(str(m.get("content_type") or "")), size=size, source=source,
                      inner=inner, is_zip=is_zip)


def _walk_for_addons(folder: str, found: list) -> None:
    for cur, dirs, files in os.walk(lp(folder)):
        if "manifest.json" in (f.lower() for f in files):
            dirs[:] = []            # a package: don't look inside it again
            mf = next(f for f in files if f.lower() == "manifest.json")
            with open(os.path.join(cur, mf), "rb") as f:
                data = f.read()
            real = cur[4:] if cur.startswith("\\\\?\\") else cur
            found.append(_found_from_manifest(os.path.basename(real.rstrip("\\/")), data, folder_size(real), real))


def find_addons(paths: list[str], errors: dict | None = None) -> tuple[list[FoundAddon], list[str]]:
    """Add-ons inside dropped archives (.zip / .7z / .rar) and folders (a package = a folder with
    manifest.json; nothing inside a package is looked at again). Returns (found, things with no add-on in
    them); errors, if given, gets {path: why it couldn't be read}."""
    import archives  # noqa: PLC0415
    found: list[FoundAddon] = []
    empty: list[str] = []
    for p in paths:
        before = len(found)
        try:
            if archives.is_archive(p) and archives.needs_unpacking(p):
                _walk_for_addons(archives.unpack(p), found)         # .7z / .rar / zips Python can't read
            elif os.path.isfile(p) and p.lower().endswith(".zip"):
                with zipfile.ZipFile(lp(p)) as z:
                    infos = z.infolist()
                    roots = sorted({i.filename.replace("\\", "/").rsplit("/", 1)[0] for i in infos
                                    if i.filename.replace("\\", "/").lower().endswith("/manifest.json")
                                    or i.filename.lower() == "manifest.json"}, key=len)
                    if "manifest.json" in (r.lower() for r in roots):
                        roots = ["manifest.json"]     # the whole zip is one add-on
                    packages = []
                    for r in roots:
                        if not any(r == q or (q and r.startswith(q + "/")) for q in packages):
                            packages.append(r)
                    for r in packages:
                        name = r.rsplit("/", 1)[-1] if r and r.lower() != "manifest.json" else \
                            os.path.splitext(os.path.basename(p))[0]
                        pre = (r + "/") if r and r.lower() != "manifest.json" else ""
                        size = sum(i.file_size for i in infos if i.filename.replace("\\", "/").startswith(pre))
                        data = z.read(pre + "manifest.json" if pre else next(i.filename for i in infos
                                                                              if i.filename.lower() == "manifest.json"))
                        found.append(_found_from_manifest(name, data, size, p, r if pre else "", True))
            elif os.path.isdir(p):
                _walk_for_addons(p, found)
        except archives.ArchiveError as e:
            if errors is not None:
                errors[p] = str(e)
        except (OSError, zipfile.BadZipFile, StopIteration, KeyError, NotImplementedError, RuntimeError,
                EOFError) as e:
            if errors is not None:
                errors[p] = f"{os.path.basename(p)} couldn't be read ({e})"
        if len(found) == before:
            empty.append(p)
    # the same package dropped twice: keep the first
    seen, out = set(), []
    for f in found:
        if f.name.lower() not in seen:
            seen.add(f.name.lower())
            out.append(f)
    return out, empty


def install_addon(f: FoundAddon, dest_dir: str, progress=None) -> str:
    """Copy / extract one add-on into dest_dir. Built in a temporary folder next to it first and renamed
    when complete, so a failed copy never leaves half an add-on. Returns the new folder.
    progress(bytes_done) is called as it goes. Raises OSError when the target already exists."""
    target = os.path.join(dest_dir, f.name)
    if os.path.exists(lp(target)):
        raise OSError(f"{f.name} is already in that folder")
    tmp = os.path.join(dest_dir, f".installing-{f.name}")
    if os.path.exists(lp(tmp)):
        _rmtree(tmp)
    import archives  # noqa: PLC0415
    if not f.is_zip and archives.is_unpacked(f.source):
        # unpacked from a .7z / .rar into a temporary folder: move it (no second copy of a big add-on)
        try:
            shutil.move(lp(f.source), lp(tmp))
            os.replace(lp(tmp), lp(target))
        except BaseException:
            if os.path.exists(lp(tmp)):
                _rmtree(tmp)
            raise
        if progress:
            progress(f.size)
        return target
    os.makedirs(lp(tmp))
    done = 0
    try:
        if f.is_zip:
            pre = (f.inner + "/") if f.inner else ""
            base = os.path.realpath(tmp)
            with zipfile.ZipFile(lp(f.source)) as z:
                for info in z.infolist():
                    name = info.filename.replace("\\", "/")
                    if not name.startswith(pre) or name == pre:
                        continue
                    rel = name[len(pre):]
                    out = os.path.realpath(os.path.join(tmp, *rel.split("/")))
                    if not (out == base or out.startswith(base + os.sep)):
                        continue                     # a path that would escape the folder: ignored
                    if info.is_dir():
                        os.makedirs(lp(out), exist_ok=True)
                        continue
                    os.makedirs(lp(os.path.dirname(out)), exist_ok=True)
                    with z.open(info) as src, open(lp(out), "wb") as dst:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            dst.write(chunk)
                            done += len(chunk)
                            if progress:
                                progress(done)
        else:
            for cur, dirs, files in os.walk(lp(f.source)):
                rel = os.path.relpath(cur, lp(f.source))
                os.makedirs(os.path.join(lp(tmp), rel), exist_ok=True)
                for fn in files:
                    src = os.path.join(cur, fn)
                    shutil.copy2(src, os.path.join(lp(tmp), rel, fn))
                    try:
                        done += os.path.getsize(src)
                    except OSError:
                        pass
                    if progress:
                        progress(done)
        os.replace(lp(tmp), lp(target))
    except BaseException:
        try:
            _rmtree(tmp)
        except OSError:
            pass
        raise
    return target


AIRCRAFT_FILES = ("flight_model.cfg", "systems.cfg", "engines.cfg")   # an aircraft has these; a livery never does


def _has_aircraft_files(f: FoundAddon) -> bool:
    try:
        if f.is_zip:
            pre = (f.inner + "/") if f.inner else ""
            with zipfile.ZipFile(lp(f.source)) as z:
                return any(n.replace("\\", "/").startswith(pre) and n.replace("\\", "/").rsplit("/", 1)[-1].lower()
                           in AIRCRAFT_FILES for n in z.namelist())
        for _cur, _dirs, files in os.walk(lp(f.source)):
            if any(fn.lower() in AIRCRAFT_FILES for fn in files):
                return True
    except (OSError, zipfile.BadZipFile):
        pass
    return False


def is_livery(f: FoundAddon) -> bool:
    """A livery package: labelled Livery, or labelled Aircraft but with no flight model / systems (many livery
    packages call themselves "aircraft"). Anything else - a real aircraft, scenery, a library - is not."""
    if f.ctype == "Livery":
        return True
    return f.ctype == "Aircraft" and not _has_aircraft_files(f)


def non_livery_drops(paths: list[str]) -> dict[str, list[FoundAddon]]:
    """Dropped zips / folders that hold add-ons which aren't liveries: {path: those add-ons}."""
    out = {}
    for p in paths:
        if p.lower().endswith(".ini"):
            continue
        found, _ = find_addons([p])
        bad = [f for f in found if not is_livery(f)]
        if bad:
            out[p] = bad
    return out


def replace_addon(cfg: dict, old: Addon, f: FoundAddon, dest_dir: str, community: str, progress=None) -> bool:
    """Swap an installed add-on for a new copy. The old one is only renamed aside until the new one is in
    place, so a failed install puts it back exactly as it was. Returns whether it was in Community."""
    _not_lm(old, "manage")
    was_on = bool(old.enabled and community)
    link = os.path.join(community, old.link_name or link_name_for(cfg, old)) if community else ""
    aside = old.path + ".replacing"
    n = 2
    while os.path.lexists(lp(aside)):
        aside = f"{old.path}.replacing{n}"
        n += 1
    if was_on:
        remove_link(link)
    try:
        os.rename(lp(old.path), lp(aside))
    except OSError:
        if was_on:
            create_link(link, old.path, cfg.get("link_type", "junction"))
        raise OSError("it's in use - close MSFS and try again") from None
    try:
        install_addon(f, dest_dir, progress)
    except BaseException:
        os.rename(lp(aside), lp(old.path))                 # put the old copy back
        if was_on:
            create_link(link, old.path, cfg.get("link_type", "junction"))
        raise
    try:
        _rmtree(aside)
    except OSError:
        pass
    return was_on


def can_replace_exe() -> bool:
    """Whether the folder holding the running exe can be written to (not e.g. Program Files)."""
    folder = os.path.dirname(sys.executable)
    probe = os.path.join(folder, f".{APP_NAME}-write-test")
    try:
        with open(probe, "w") as fh:
            fh.write("x")
        os.remove(probe)
        return True
    except OSError:
        return False

