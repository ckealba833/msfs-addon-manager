"""
MSFS Livery Manager - core logic (no UI).

Everything that touches the file system lives here so it can be tested
without a window: finding the Community folder, reading livery zips/folders,
working out which aircraft a livery belongs to, installing, scanning,
deleting, and writing manifest.json / layout.json.

Aircraft from several developers (PMDG, Fenix, ...) are described in the
AIRCRAFT table; adding a developer means adding entries there.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import zipfile

import archives
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Callable, Iterable

APP_NAME = "MSFS Livery Manager"
APP_VERSION = "1.0.0"
APP_AUTHOR = "Ridgeback"
OLD_APP_NAMES = ("PMDG Livery Manager",)   # earlier app: its folders and settings are taken over

# Package folders this app creates inside Community: livery-manager-<developer>-<aircraft>,
# e.g. livery-manager-pmdg-738 or livery-manager-fenix-320. The PMDG names are the same ones
# PMDG Livery Manager used, so liveries installed with it need no moving.
PACKAGE_PREFIX = "livery-manager-"
# PMDG Livery Manager's old shared folder; the A350-900 / -1000 folders of an early build
LEGACY_PACKAGES = {"livery-manager-pmdg", "livery-manager-inibuilds-a359", "livery-manager-inibuilds-a35k"}
HIDDEN_DIR = "_hidden"   # hidden liveries wait here, inside their aircraft's folder; MSFS never loads it

IS_WINDOWS = os.name == "nt"

# --------------------------------------------------------------------------
# Aircraft table
# --------------------------------------------------------------------------
# developer    : sidebar group (PMDG, Fenix, ...); DEVELOPERS gives the order
# short        : name shown under the developer in the sidebar
# slug         : end of this app's Community folder name (livery-manager-<slug>)
# vendor       : folder under liveries/ that the developer uses (liveries/pmdg/..., liveries/fnx/...)
# package      : the developer's base package name(s) - used to detect the aircraft
#                (PMDG: also the WASM folder name for options .ini files)
# folder       : default folder under SimObjects/Airplanes. Several aircraft may share one
#                (the Fenix A319/A320/A321 all use FNX_32X) - then the tags decide.
#                At runtime the app looks inside the installed base package and uses the
#                real folder name if it finds one (see resolve_folder).
# tags         : livery.cfg required_tags -> variant label
# variants     : configurations shown as filter chips (default: the tags' labels)
# winglets     : winglet tags -> label (filter dropdown)
# engines      : engine tags -> label (filter dropdown)
# tag_prefixes : fallback - any tag starting with one of these belongs here
# options_ini  : copy <tail>.ini / options.ini files to the WASM work folder
# generic_tags : the tags are common words (A320, CFM...) that other add-ons may use too, so a
#                livery only counts as this aircraft when it sits in the aircraft's folder
#                (or in a plain livery folder with no SimObjects path around it)
# presets_prefix : (Fenix) start of the aircraft's preset folder names
#                (SimObjects/Airplanes/FNX_32X/presets/fnx/FNX_320_CFM_SL, ...); a second way to
#                tell which of the A319/A320/A321 are installed
# ---------------------------------------------------------------------------
# Labels are written out in full (no abbreviations) - they show on the cards and in the filters.
PMDG_WINGLETS = {"ssw_l": "Split Scimitar Winglets", "ssw_r": "Split Scimitar Winglets",
                 "bw_l": "Blended Winglets", "bw_r": "Blended Winglets"}
FENIX_ENGINES = {"cfm": "CFM International", "iae": "International Aero Engines"}
FENIX_WINGLETS = {"sl": "Sharklets", "wf": "Wingtip Fences"}

DEVELOPERS = ["PMDG", "Fenix", "iniBuilds"]
# How each developer is shown in the window (the short key above is what settings are saved under).
DEVELOPER_NAMES = {"PMDG": "PMDG", "Fenix": "Fenix Simulations", "iniBuilds": "iniBuilds"}


def developer_name(dev: str) -> str:
    return DEVELOPER_NAMES.get(dev, dev)

AIRCRAFT: dict[str, dict] = {
    "PMDG 737-600": {
        "developer": "PMDG", "short": "737-600", "slug": "pmdg-736", "vendor": "pmdg",
        "package": "pmdg-aircraft-736", "folder": "PMDG 737-600",
        "tags": {"b736_ext": "600"}, "tag_prefixes": ["b736"], "options_ini": True,
    },
    "PMDG 737-700": {
        "developer": "PMDG", "short": "737-700", "slug": "pmdg-737", "vendor": "pmdg",
        "package": "pmdg-aircraft-737", "winglets": PMDG_WINGLETS, "folder": "PMDG 737-700",
        # Configurations: Passenger, BBJ, BDSF (tags confirmed from real liveries).
        "tags": {"b737_ext": "Passenger", "b73bbj_ext": "Boeing Business Jet", "b737bdsf_ext": "Bedek Special Freighter"},
        "variant_keywords": {"bdsf": "Bedek Special Freighter", "bbj": "Boeing Business Jet"},
        "variants": ["Passenger", "Boeing Business Jet", "Bedek Special Freighter"],
        "tag_prefixes": ["b737", "b73bbj_", "b73bbj1"], "options_ini": True,
    },
    "PMDG 737-800": {
        "developer": "PMDG", "short": "737-800", "slug": "pmdg-738", "vendor": "pmdg",
        "package": "pmdg-aircraft-738", "winglets": PMDG_WINGLETS, "folder": "PMDG 737-800",
        "tags": {"b738_ext": "Passenger", "b738bdsf_ext": "Bedek Special Freighter",
                 "b738bcf_ext": "Boeing Converted Freighter", "b73bbj2_ext": "Boeing Business Jet 2"},
        "tag_prefixes": ["b738", "b73bbj2"], "options_ini": True,
    },
    "PMDG 737-900": {
        "developer": "PMDG", "short": "737-900", "slug": "pmdg-739", "vendor": "pmdg",
        "package": "pmdg-aircraft-739", "winglets": PMDG_WINGLETS, "folder": "PMDG 737-900",
        "tags": {"b739_ext": "Standard", "b739er_ext": "Extended Range"},
        "tag_prefixes": ["b739"], "options_ini": True,
    },
    "PMDG 777-200ER": {
        "developer": "PMDG", "short": "777-200ER", "slug": "pmdg-77er", "vendor": "pmdg",
        "package": "pmdg-aircraft-77er", "folder": "PMDG 777-200ER",
        "tags": {"b772_ext": "200ER"},
        "engines": {"engine_ge": "General Electric", "engine_rr": "Rolls-Royce", "engine_pw": "Pratt & Whitney"},
        "tag_prefixes": ["b772"], "options_ini": True,
    },
    "PMDG 777-200LR": {
        "developer": "PMDG", "short": "777-200LR", "slug": "pmdg-77l", "vendor": "pmdg",
        "package": "pmdg-aircraft-77l", "folder": "PMDG 777-200LR",
        "tags": {"b77l_ext": "200LR"}, "tag_prefixes": ["b77l"], "options_ini": True,
    },
    "PMDG 777-300ER": {
        "developer": "PMDG", "short": "777-300ER", "slug": "pmdg-77w", "vendor": "pmdg",
        "package": "pmdg-aircraft-77w", "folder": "PMDG 777-300ER",
        "tags": {"b77w_ext": "300ER"}, "tag_prefixes": ["b77w"], "options_ini": True,
    },
    "PMDG 777F": {
        "developer": "PMDG", "short": "777F", "slug": "pmdg-77f", "vendor": "pmdg",
        "package": "pmdg-aircraft-77f", "folder": "PMDG 777F",
        "tags": {"b77f_ext": "777F"}, "tag_prefixes": ["b77f"], "options_ini": True,
    },
    "PMDG DC-6": {
        "developer": "PMDG", "short": "DC-6", "slug": "pmdg-dc6", "vendor": "pmdg",
        "package": "pmdg-aircraft-dc6", "folder": "PMDG DC-6",
        "tags": {"dc6a_ext": "DC-6A", "dc6b_ext": "DC-6B"},
        "tag_prefixes": ["dc6", "c118", "r6d"], "options_ini": False,
    },
    # Fenix A320 family (CEO). All three share the FNX_32X folder; liveries say which type,
    # engine and wingtip they need in required_tags, e.g. "A320,CFM,SL" or "A319,IAE,WF,Cabin_A319_SD".
    "Fenix A319": {
        "developer": "Fenix", "short": "A319", "slug": "fenix-319", "vendor": "fnx",
        "package": ["fnx-aircraft-319"], "folder": "FNX_32X",
        "tags": {"a319": "A319"}, "tag_prefixes": [], "options_ini": False, "generic_tags": True,
        "engines": FENIX_ENGINES, "winglets": FENIX_WINGLETS, "presets_prefix": "fnx_319_",
    },
    "Fenix A320": {
        "developer": "Fenix", "short": "A320", "slug": "fenix-320", "vendor": "fnx",
        "package": ["fnx-aircraft-320"], "folder": "FNX_32X",
        "tags": {"a320": "A320"}, "tag_prefixes": [], "options_ini": False, "generic_tags": True,
        "engines": FENIX_ENGINES, "winglets": FENIX_WINGLETS, "presets_prefix": "fnx_320_",
    },
    "Fenix A321": {
        "developer": "Fenix", "short": "A321", "slug": "fenix-321", "vendor": "fnx",
        "package": ["fnx-aircraft-321"], "folder": "FNX_32X",
        "tags": {"a321": "A321"}, "tag_prefixes": [], "options_ini": False, "generic_tags": True,
        "engines": FENIX_ENGINES, "winglets": FENIX_WINGLETS, "presets_prefix": "fnx_321_",
    },
    # iniBuilds A300-600: passenger / freighter and GE / PW engines are in required_tags,
    # e.g. "airframe_freighter, eng_ge". Those are common words, hence generic_tags.
    "iniBuilds A300-600": {
        "developer": "iniBuilds", "short": "A300-600", "slug": "inibuilds-a300", "vendor": "inibuilds",
        "package": ["inibuilds-aircraft-a300"], "folder": "A300-600",
        "tags": {"airframe_passenger": "Passenger", "airframe_freighter": "Freighter"},
        "engines": {"eng_ge": "General Electric", "eng_pw": "Pratt & Whitney"},
        "tag_prefixes": [], "options_ini": False, "generic_tags": True,
    },
    # iniBuilds A340-300: one livery tag; EIS1 / EIS2, VIP and Freighter are presets in the sim.
    "iniBuilds A340-300": {
        "developer": "iniBuilds", "short": "A340-300", "slug": "inibuilds-a340", "vendor": "inibuilds",
        "package": ["inibuilds-aircraft-a340"], "folder": "inibuilds-a340",
        "tags": {"a343_exterior": "A340-300"}, "tag_prefixes": [], "options_ini": False, "generic_tags": True,
    },
    # iniBuilds A350: one add-on with the -900, -900 ULR and -1000 in it. Liveries say which in
    # required_tags: "ext_a359" (-900, also the ULR) or "ext_a35k" (-1000). Each livery also has
    # Config/<airline>/LiveryConfig.cfg at the top of its package (named by "airline,<name>" in
    # livery.cfg [Panel_DynamicParameters]) - installed with it.
    "iniBuilds A350": {
        "developer": "iniBuilds", "short": "A350", "slug": "inibuilds-a350", "vendor": "inibuilds",
        "package": ["inibuilds-aircraft-a350"], "folder": "A350",
        "tags": {"ext_a359": "A350-900", "ext_a35k": "A350-1000"},
        "variants": ["A350-900", "A350-900 Ultra Long Range", "A350-1000"],
        # no ULR tag: "ULR" in the name of an A350-900 livery says it
        "name_variants": {"ulr": ("A350-900", "A350-900 Ultra Long Range")},
        "tag_prefixes": [], "options_ini": False, "generic_tags": True,
    },
    # iniBuilds A380-800: one livery tag; the engines (Engine Alliance / Rolls-Royce) come from the
    # preset picked in the sim. Its own liveries sit under "Liveries" (capital L).
    # Liveries use "A388_exterior" (the aircraft's own two use "A388_fuselage"). The engine isn't a
    # tag. The livery's files tell it: engine models (model.a388_engine_ea_* / _rr_*) and engine
    # textures (..._RR_COWL..., LIVERY_RR_...). Only one engine there -> that engine. Both or none
    # -> the livery fits either preset; the name may still say which it's for ([EA] from iniManager,
    # or GP7200 / Trent / Rolls-Royce...), otherwise it's "Both".
    "iniBuilds A380": {
        "developer": "iniBuilds", "short": "A380", "slug": "inibuilds-a380", "vendor": "inibuilds",
        "package": ["inibuilds-aircraft-a380"], "folder": "inibuilds-a380",
        "tags": {"a388_exterior": "A380-800", "a388_fuselage": "A380-800"},
        "engines": {"engine_ea": "Engine Alliance", "engine_rr": "Rolls-Royce", "engine_both": "Both"},
        "engine_detect": {
            "engine_ea": {"models": "model.a388_engine_ea", "texture": r"(^|_)EA(_|\.)",
                          "names": r"\[ea\]|\bea\b|gp7200|gp7000|engine alliance"},
            "engine_rr": {"models": "model.a388_engine_rr", "texture": r"(^|_)RR(_|\.)",
                          "names": r"\[rr\]|\brr\b|trent|rolls"},
        },
        "engine_unclear": "engine_both",
        "tag_prefixes": [], "options_ini": False, "generic_tags": True,
    },
}

# Livery packs a developer's own tool manages (PMDG Operations Center, the Fenix Installer).
# Organise leaves them where they are, so those tools keep finding their liveries.
DEVELOPER_PACKS = [re.compile(r"^pmdg-aircraft-"), re.compile(r"^fnx-aircraft-[0-9a-z]+-liveries$")]
# Packages with the aircraft itself (and its own default liveries) - never listed or touched.
SHARED_BASE_PACKAGES = {"fnx-aircraft-a32x-common"}


_creator_cache: dict[str, str] = {}


def _creator(package_dir: str | None) -> str:
    if not package_dir:
        return ""
    if package_dir not in _creator_cache:
        try:
            with open(os.path.join(package_dir, "manifest.json"), "r", encoding="utf-8-sig", errors="ignore") as f:
                _creator_cache[package_dir] = str(json.load(f).get("creator", ""))
        except (OSError, ValueError):
            _creator_cache[package_dir] = ""
    return _creator_cache[package_dir]


def _is_inimanager(name: str, package_dir: str | None) -> bool:
    """iniBuilds' own liveries (iniManager): inibuilds-... packages made by iniBuilds.
    Painters' packs use the same folder names, so the manifest's creator decides."""
    # inibuilds-aircraft-a350-900-..., but the A300's are inibuilds-a300-...
    return name.lower().startswith("inibuilds-") and _creator(package_dir).strip().lower() == "inibuilds"


def is_developer_pack(name: str, package_dir: str | None = None) -> bool:
    """Packs a developer's own tool keeps track of (PMDG Operations Center, Fenix Installer): left where
    they are. iniManager isn't one - it only drops each livery into Community - so its liveries are
    organised like any other download."""
    return any(r.search(name.lower()) for r in DEVELOPER_PACKS)


_extra_cache: dict[str, bool] = {}


def has_extra_parts(package_dir: str | None) -> bool:
    """A livery pack that also brings other parts for the aircraft (attachments, models...) inside
    SimObjects/Airplanes/<aircraft>/ - it only works whole, so its liveries stay in it."""
    if not package_dir:
        return False
    if package_dir not in _extra_cache:
        found = False
        for acd in _subdirs(os.path.join(package_dir, "SimObjects", "Airplanes")):
            if any(os.path.basename(d).lower() != "liveries" for d in _subdirs(acd)):
                found = True
                break
        _extra_cache[package_dir] = found
    return _extra_cache[package_dir]


def keeps_together(name: str, package_dir: str | None) -> bool:
    """Packages whose liveries stay where they are: the developers' own (PMDG Operations Center,
    Fenix Installer) and packs with their own cabin/cockpit or other parts."""
    return is_developer_pack(name, package_dir) or has_extra_parts(package_dir)


def source_label(package: str, package_dir: str | None = None) -> str:
    """Where a livery not installed by this app came from, for the library cards."""
    n = package.lower()
    if n.startswith("pmdg-aircraft-"):
        return "From PMDG Operations Center"
    if n.startswith("fnx-aircraft-") and n.endswith("-liveries"):
        return "From Fenix Installer"
    if _is_inimanager(package, package_dir):
        return "From iniManager"
    return f"Package · {package}"


def packages_of(aircraft: str) -> list[str]:
    p = AIRCRAFT[aircraft].get("package") or []
    return [p] if isinstance(p, str) else list(p)


def primary_package(aircraft: str) -> str:
    return (packages_of(aircraft) or [""])[0]


def aircraft_of_developer(dev: str) -> list[str]:
    return [a for a, ac in AIRCRAFT.items() if ac["developer"] == dev]


def short_name(aircraft: str) -> str:
    return AIRCRAFT.get(aircraft, {}).get("short", aircraft)


PACKAGE_TO_AIRCRAFT = {p: k for k in AIRCRAFT for p in packages_of(k)}
BASE_PACKAGES = set(PACKAGE_TO_AIRCRAFT) | SHARED_BASE_PACKAGES
_folder_users: dict[str, list[str]] = {}
for _k, _v in AIRCRAFT.items():
    _folder_users.setdefault(_v["folder"].lower(), []).append(_k)


def aircraft_package_name(aircraft: str) -> str:
    """Community folder that holds every livery of one aircraft, e.g. livery-manager-pmdg-736."""
    return PACKAGE_PREFIX + AIRCRAFT[aircraft]["slug"]


def package_title(aircraft: str) -> str:
    return f"{aircraft} Liveries"


OLD_TITLE_SUFFIXES = tuple(f" ({n})" for n in (APP_NAME, *OLD_APP_NAMES))


def tidy_package_titles(folders, dry_run: bool = False) -> int:
    """Packages made before the merge are titled "… Liveries (MSFS Livery Manager)": drop that ending from
    their manifest.json. Only touches this app's own packages (livery-manager-…, made by it). Returns how
    many were renamed."""
    n = 0
    for folder in folders:
        try:
            entries = [e for e in os.scandir(lp(folder)) if e.name.lower().startswith(PACKAGE_PREFIX)]
        except OSError:
            continue
        for e in entries:
            mpath = os.path.join(e.path, "manifest.json")
            try:
                with open(mpath, encoding="utf-8-sig") as f:
                    m = json.load(f)
                title = str(m.get("title") or "")
                if not title.endswith(OLD_TITLE_SUFFIXES) or not _is_managed(e.path, e.name):
                    continue          # only this app's own packages (same rule as everywhere else)
                for suf in OLD_TITLE_SUFFIXES:
                    if title.endswith(suf):
                        title = title[:-len(suf)]
                if dry_run:
                    n += 1
                    continue
                m["title"] = title
                tmp = mpath + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(m, f, indent=2)
                os.replace(tmp, mpath)
                n += 1
            except (OSError, ValueError):
                continue
    return n


OWN_PACKAGES = LEGACY_PACKAGES | {aircraft_package_name(a) for a in AIRCRAFT}


def is_own_package_name(name: str) -> bool:
    return name.lower() in OWN_PACKAGES

# --------------------------------------------------------------------------
# Paths / config
# --------------------------------------------------------------------------

def app_data_dir() -> str:
    """The retired standalone app's settings folder. Only ever read (once, to bring its settings into
    MSFS Addon Manager) - never created."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_NAME)


def config_path() -> str:
    return os.path.join(app_data_dir(), "config.json")


DEFAULT_CONFIG = {
    "sim_version": "",            # MS_STORE | STEAM | CUSTOM
    "community_path": "",
    "last_aircraft": "All",
    "folder_overrides": {},       # aircraft -> folder name under SimObjects/Airplanes
    "last_browse_dir": "",
    "install_path": "",           # one install folder for every developer ("" = Community folder)
    "separate_install_folders": False,   # True: each developer has its own folder (install_paths)
    "install_paths": {},          # developer -> where its liveries are installed ("" = Community folder)
    "past_install_paths": [],     # folders used before - still scanned, so liveries left there show
    "show_all_aircraft": False,   # show aircraft even when they weren't detected as installed
    "organise_dismissed": False,  # "Not now" on the offer to organise existing liveries
    "collapsed": [],              # developers folded up in the sidebar
}


def _old_config() -> dict:
    """Settings from PMDG Livery Manager, so the Community folder doesn't have to be picked again."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    for name in OLD_APP_NAMES:
        try:
            with open(os.path.join(base, name, "config.json"), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                keep = ("sim_version", "community_path", "folder_overrides", "last_browse_dir",
                        "install_path", "show_all_aircraft", "organise_dismissed")
                return {k: data[k] for k in keep if k in data}
        except (OSError, ValueError):
            continue
    return {}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(config_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
    except (OSError, ValueError):
        cfg.update(_old_config())
    if not isinstance(cfg.get("install_paths"), dict):
        cfg["install_paths"] = {}
    return cfg


def install_root_for(cfg: dict, developer: str) -> str:
    """Where a developer's liveries are installed: the one shared folder, or the developer's own
    folder when 'separate_install_folders' is on. Not set = the Community folder."""
    if cfg.get("separate_install_folders"):
        p = (cfg.get("install_paths") or {}).get(developer)
    else:
        p = cfg.get("install_path")
    return p or cfg.get("community_path", "")


def extra_install_roots(cfg: dict) -> list[str]:
    """Install folders other than Community, for the library scan (both settings, so liveries
    stay visible after switching between one folder and separate folders)."""
    comm = os.path.normcase(os.path.normpath(cfg.get("community_path") or "."))
    out = []
    for p in [cfg.get("install_path"), *(cfg.get("install_paths") or {}).values(),
              *(cfg.get("past_install_paths") or [])]:
        if p and os.path.normcase(os.path.normpath(p)) != comm and p not in out and os.path.isdir(p):
            out.append(p)
    return out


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
    """Return (community_path, detected_sim_version)."""
    versions = [sim_version] if sim_version in ("MS_STORE", "STEAM") else ["MS_STORE", "STEAM"]
    for v in versions:
        for cfg in usercfg_candidates(v):
            root = read_installed_packages_path(cfg)
            if root:
                community = os.path.join(root, "Community")
                if os.path.isdir(community):
                    return community, v
    return None, None


def wasm_work_dir(sim_version: str, package: str) -> str | None:
    """Folder where PMDG aircraft read per-tail options .ini files."""
    la = os.environ.get("LOCALAPPDATA", "")
    ad = os.environ.get("APPDATA", "")
    store = os.path.join(la, "Packages", "Microsoft.Limitless_8wekyb3d8bbwe", "LocalState", "WASM", "MSFS2024")
    steam = os.path.join(ad, "Microsoft Flight Simulator 2024", "WASM", "MSFS2024")
    order = {"MS_STORE": [store], "STEAM": [steam]}.get(sim_version, [store, steam])
    for base in order:
        if os.path.isdir(base):
            return os.path.join(base, package, "work", "Aircraft")
    return None


def package_search_roots(community: str) -> list[str]:
    """Community plus the Official folders next to it (read-only use)."""
    roots = [community]
    parent = os.path.dirname(os.path.normpath(community))
    for off in ("Official", "Official2024"):
        base = os.path.join(parent, off)
        if os.path.isdir(base):
            try:
                for d in os.scandir(base):
                    if d.is_dir():
                        roots.append(d.path)
            except OSError:
                pass
            roots.append(base)
    return roots


def streamed_dirs() -> list[str]:
    """Where MSFS 2024 keeps the list of Marketplace packages it streams instead of downloading."""
    la = os.environ.get("LOCALAPPDATA", "")
    ad = os.environ.get("APPDATA", "")
    return [os.path.join(ad, "Microsoft Flight Simulator 2024", "StreamedPackages"),
            os.path.join(la, "Packages", "Microsoft.Limitless_8wekyb3d8bbwe", "LocalCache", "StreamedPackages")]


def _has_presets(pkg_dir: str, folder: str, prefix: str) -> bool:
    """True when the package has presets for this aircraft (Fenix: presets/fnx/FNX_320_CFM_SL, ...)."""
    presets = os.path.join(pkg_dir, "SimObjects", "Airplanes", folder, "presets")
    for vend in _subdirs(presets):
        for d in _subdirs(vend):
            if os.path.basename(d).lower().startswith(prefix):
                return True
    return False


def _is_livery_package_name(n: str) -> bool:
    return "liver" in n or is_own_package_name(n) or n.startswith("livery-manager-")


def detect_installed_aircraft(community: str | None, library: Iterable[tuple[str, str]] = ()) -> dict[str, str]:
    """
    Which aircraft are installed, and where: {"PMDG 737-800": "Marketplace", "Fenix A320": "Community"}.
    Looks in Community (Operations Center / Fenix installer / add-on linkers), the Official2024/Official
    folders next to it (downloaded Marketplace purchases) and StreamedPackages (streamed purchases).
    """
    found: dict[str, str] = {}
    if not community:
        return found
    # A developer's own package for one aircraft never proves another one is installed (Fenix's
    # fnx-aircraft-320 can carry presets for the A319/A321 in the shared FNX_32X folder).
    own = {p.lower(): a for a in AIRCRAFT for p in packages_of(a)}
    places: list[tuple[str, str]] = [(community, "Community")]
    for r in package_search_roots(community)[1:]:
        places.append((r, "Marketplace"))
    for d in streamed_dirs():
        places.append((d, "Streamed"))
    for root, label in places:
        if not os.path.isdir(root):
            continue
        try:
            entries = [d for d in os.scandir(root) if d.is_dir()]
        except OSError:
            continue
        names = {d.name.lower() for d in entries}
        for aircraft, ac in AIRCRAFT.items():
            if aircraft in found:
                continue
            # 1) the developer's package name itself
            if any(p in names for p in packages_of(aircraft)):
                found[aircraft] = label
                continue
            # 2) any other (non-livery) package that contains the aircraft itself
            if label == "Streamed":
                continue  # streamed entries are names only
            for d in entries:
                n = d.name.lower()
                if _is_livery_package_name(n) or own.get(n, aircraft) != aircraft:
                    continue
                if ac.get("presets_prefix"):
                    hit = _has_presets(d.path, ac["folder"], ac["presets_prefix"])
                else:
                    hit = _is_aircraft_dir(os.path.join(d.path, "SimObjects", "Airplanes", ac["folder"]))
                if hit:
                    found[aircraft] = label
                    break
    # Aircraft kept in an add-on library (MSFS Addon Manager) count too, even while switched off.
    lib = [(n.lower(), p) for n, p in library]
    for aircraft, ac in AIRCRAFT.items():
        if aircraft in found:
            continue
        if any(p in {n for n, _ in lib} for p in packages_of(aircraft)):
            found[aircraft] = "Library"
            continue
        for n, path in lib:
            if _is_livery_package_name(n) or own.get(n, aircraft) != aircraft:
                continue
            if ac.get("presets_prefix"):
                hit = _has_presets(path, ac["folder"], ac["presets_prefix"])
            else:
                hit = _is_aircraft_dir(os.path.join(path, "SimObjects", "Airplanes", ac["folder"]))
            if hit:
                found[aircraft] = "Library"
                break
    return found


def resolve_folder(aircraft: str, community: str | None, overrides: dict | None = None) -> tuple[str, str]:
    """
    Work out the folder name under SimObjects/Airplanes for an aircraft.
    Returns (folder, source) where source is 'override', 'detected' or 'default'.
    """
    ac = AIRCRAFT[aircraft]
    if overrides and overrides.get(aircraft):
        return overrides[aircraft], "override"
    if community:
        for root in package_search_roots(community):
            for pkg in packages_of(aircraft):
                airplanes = os.path.join(root, pkg, "SimObjects", "Airplanes")
                if not os.path.isdir(airplanes):
                    continue
                try:
                    subs = sorted(d.name for d in os.scandir(airplanes) if d.is_dir())
                except OSError:
                    continue
                if not subs:
                    continue
                if ac["folder"] in subs:
                    return ac["folder"], "detected"
                # Prefer a folder that has aircraft.cfg mentioning one of our tags.
                for s in subs:
                    cfg = os.path.join(airplanes, s, "aircraft.cfg")
                    try:
                        with open(cfg, "r", encoding="utf-8", errors="ignore") as f:
                            txt = f.read().lower()
                        if any(t in txt for t in ac["tags"]):
                            return s, "detected"
                    except OSError:
                        pass
                with_cfg = [s for s in subs if os.path.isfile(os.path.join(airplanes, s, "aircraft.cfg"))]
                if with_cfg:
                    return with_cfg[0], "detected"
    return ac["folder"], "default"


# --------------------------------------------------------------------------
# Livery metadata
# --------------------------------------------------------------------------

_CFG_LINE = re.compile(r"\s*(?P<k>[^=:\[]+?)\s*[=:]\s*(?P<v>.*?)\s*$")


def parse_livery_cfg(text: str) -> dict:
    """livery.cfg -> {key: value}, keys lower case, quotes removed. The first section that has a
    key wins (later sections don't override it); within one section a repeated key overrides.
    A small line reader - livery.cfg files are a few plain key = value lines."""
    out: dict[str, str] = {}
    section: dict[str, str] = {}
    sections = [section]
    for line in text.lstrip("\ufeff").splitlines():
        t = line.strip()
        if not t or t[0] in "#;":
            continue
        if t[0] == "[":
            section = {}
            sections.append(section)
            continue
        m = _CFG_LINE.match(t)
        if m:
            section[m.group("k").lower()] = m.group("v").strip('"')
    for sec in sections:
        for k, v in sec.items():
            out.setdefault(k, v)
    return out


def split_tags(raw: str) -> list[str]:
    return [t.strip().lower() for t in re.split(r"[,\s;]+", raw or "") if t.strip()]


@dataclass
class LiveryMeta:
    name: str
    tags: list[str]
    atc_id: str = ""
    product_package: str = ""
    aircraft: str | None = None
    variant: str = ""


def identify(cfg_text: str, json_text: str | None, fallback_name: str) -> LiveryMeta:
    cfg = parse_livery_cfg(cfg_text)
    tags = split_tags(cfg.get("required_tags", ""))
    product_package = ""
    title = ""
    if json_text:
        try:
            j = json.loads(json_text.lstrip("﻿"))
            product_package = str(j.get("productPackage") or "").strip().lower()
            title = str(j.get("title") or "").strip()
        except ValueError:
            pass
    name = cfg.get("name") or cfg.get("ui_variation") or title or fallback_name
    meta = LiveryMeta(name=name, tags=tags, atc_id=cfg.get("atc_id", ""), product_package=product_package)
    meta.aircraft = aircraft_for(tags, product_package)
    meta.variant = livery_variant(meta.aircraft, tags, name)   # engine from files: add_derived_tags
    return meta


def add_derived_tags(meta: LiveryMeta, folder_names: Iterable[str] = (), file_names: Iterable[str] = ()) -> None:
    """Engine tags an aircraft's liveries don't write in required_tags (iniBuilds A380): worked out from
    the livery's own files first (engine model folders, engine texture names), then - when those show
    both engines or none - from its name; else the aircraft's "engine_unclear" tag (fits either).
    Then (re)work out the variant label."""
    ac = AIRCRAFT.get(meta.aircraft or "", {})
    rules = ac.get("engine_detect")
    if rules and not set(ac.get("engines", {})) & set(meta.tags):
        folders = [n.lower() for n in folder_names]
        files = [n.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].upper() for n in file_names]
        by_files = [tag for tag, r in rules.items()
                    if any(f.startswith(r["models"]) for f in folders)
                    or any(re.search(r["texture"], f) for f in files)]
        if len(by_files) == 1:
            tag = by_files[0]
        else:
            low = meta.name.lower()
            by_name = [tag for tag, r in rules.items() if re.search(r["names"], low)]
            tag = by_name[0] if len(by_name) == 1 else ac.get("engine_unclear")
        if tag:
            meta.tags = list(meta.tags) + [tag]
    meta.variant = livery_variant(meta.aircraft, meta.tags, meta.name)


def aircraft_for(tags: Iterable[str], product_package: str = "") -> str | None:
    tags = list(tags)
    if product_package in PACKAGE_TO_AIRCRAFT:
        return PACKAGE_TO_AIRCRAFT[product_package]
    for t in tags:                       # exact tag match first
        for name, ac in AIRCRAFT.items():
            if t in ac["tags"] and not t.startswith("engine_"):
                return name
    for t in tags:                       # then prefix match
        for name, ac in AIRCRAFT.items():
            if any(t.startswith(p) for p in ac["tag_prefixes"]):
                return name
    return None


def settle_aircraft(candidate: str | None, folder: str | None, folder_users: dict[str, list[str]]) -> str | None:
    """Check the aircraft worked out from the tags against the SimObjects/Airplanes folder the
    livery is in (None = not inside one). folder_users maps folder name (lower case) -> aircraft."""
    if not folder:
        return candidate
    users = folder_users.get(folder.lower(), [])
    if candidate and candidate in users:
        return candidate
    if len(users) == 1 and not AIRCRAFT[users[0]].get("generic_tags"):
        return users[0]            # a folder only one aircraft uses says it all (PMDG)
    if candidate and not AIRCRAFT[candidate].get("generic_tags"):
        return candidate           # specific tags (b738_ext...) win, whatever the folder is called
    return None


def default_folder_users() -> dict[str, list[str]]:
    return {f: list(u) for f, u in _folder_users.items()}


def variants_of(aircraft: str) -> list[str]:
    """The configurations an aircraft comes in (e.g. PAX / BBJ / BDSF). One entry = no real choice."""
    ac = AIRCRAFT[aircraft]
    return list(ac.get("variants") or dict.fromkeys(ac["tags"].values()))


def engine_of(aircraft: str | None, tags: Iterable[str]) -> str:
    engines = AIRCRAFT.get(aircraft, {}).get("engines", {}) if aircraft else {}
    return next((engines[t] for t in tags if t in engines), "")


def winglet_of(aircraft: str | None, tags: Iterable[str]) -> str:
    winglets = AIRCRAFT.get(aircraft, {}).get("winglets", {}) if aircraft else {}
    return next((winglets[t] for t in tags if t in winglets), "")


def winglet_options(aircraft: str) -> list[str]:
    return list(dict.fromkeys(AIRCRAFT[aircraft].get("winglets", {}).values()))


def engine_options(aircraft: str) -> list[str]:
    return list(dict.fromkeys(AIRCRAFT[aircraft].get("engines", {}).values()))


def variant_label(aircraft: str | None, tags: Iterable[str]) -> str:
    parts: list[str] = []
    table = AIRCRAFT.get(aircraft, {}).get("tags", {}) if aircraft else {}
    single = aircraft in AIRCRAFT and len(variants_of(aircraft)) <= 1
    engines = AIRCRAFT.get(aircraft, {}).get("engines", {}) if aircraft else {}
    for t in tags:
        if t in table and single:
            continue  # "737-600 · 600" says nothing new
        winglets = AIRCRAFT.get(aircraft, {}).get("winglets", {}) if aircraft else {}
        lab = table.get(t) or engines.get(t) or winglets.get(t)
        if not lab and aircraft and any(t.startswith(p) for p in AIRCRAFT[aircraft]["tag_prefixes"]):
            kw = AIRCRAFT[aircraft].get("variant_keywords", {})
            lab = next((v for k, v in kw.items() if k in t), None) or t.replace("_ext", "").upper()
        if lab and lab not in parts:
            parts.append(lab)
    return " · ".join(parts)


def livery_variant(aircraft: str | None, tags: Iterable[str], name: str) -> str:
    """variant_label, plus variants only the livery's name tells (the A350-900 ULR)."""
    v = variant_label(aircraft, tags)
    nv = AIRCRAFT.get(aircraft, {}).get("name_variants", {}) if aircraft else {}
    parts = [p for p in v.split(" · ") if p]
    for key, (base, lab) in nv.items():
        if base in parts and re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", name.lower()):
            return " · ".join(lab if p == base else p for p in parts)
    return v


def slugify(name: str) -> str:
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s[:80] or "livery"


# --------------------------------------------------------------------------
# Sources: a zip or a folder, read the same way
# --------------------------------------------------------------------------

class Source:
    label: str

    def files(self) -> list[str]:  # posix relative paths, files only
        raise NotImplementedError

    def read(self, rel: str) -> bytes:
        raise NotImplementedError

    def copy_to(self, rel: str, dest: str) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass


class FolderSource(Source):
    def __init__(self, root: str, label: str | None = None):
        self.root = root
        self.label = label or os.path.basename(os.path.normpath(root))
        self._files: list[str] | None = None

    def files(self):
        if self._files is None:
            out = []
            for dirpath, dirnames, filenames in os.walk(lp(self.root)):
                dirnames[:] = [d for d in dirnames if d != "__MACOSX"]
                rel_dir = os.path.relpath(dirpath, lp(self.root))
                for fn in filenames:
                    rel = fn if rel_dir == "." else os.path.join(rel_dir, fn)
                    out.append(rel.replace("\\", "/"))
            self._files = out
        return self._files

    def read(self, rel):
        with open(lp(os.path.join(self.root, *rel.split("/"))), "rb") as f:
            return f.read()

    def copy_to(self, rel, dest):
        shutil.copyfile(lp(os.path.join(self.root, *rel.split("/"))), lp(dest))


class ZipSource(Source):
    def __init__(self, path: str, label: str | None = None):
        self.path = path
        self.label = label or os.path.basename(path)
        self.zf = zipfile.ZipFile(lp(path))
        self._map: dict[str, zipfile.ZipInfo] = {}
        for info in self.zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            parts = [p for p in name.split("/") if p not in ("", ".")]
            if not parts or ".." in parts or parts[0] == "__MACOSX" or any(":" in p for p in parts):
                continue  # skip unsafe / junk entries (a ":" could be a drive letter - never valid in a name)
            self._map["/".join(parts)] = info

    def files(self):
        return list(self._map)

    def read(self, rel):
        return self.zf.read(self._map[rel])

    def copy_to(self, rel, dest):
        with self.zf.open(self._map[rel]) as src, open(lp(dest), "wb") as out:
            shutil.copyfileobj(src, out, 1024 * 1024)

    def close(self):
        self.zf.close()


# --------------------------------------------------------------------------
# Finding liveries inside a source
# --------------------------------------------------------------------------

@dataclass
class FoundLivery:
    source: Source
    root: str                      # posix dir inside source ("" = top level)
    meta: LiveryMeta
    files: list[str]               # posix paths relative to source
    # files outside the livery folder that belong to it: (path in source, path inside the package),
    # e.g. iniBuilds' Config/<airline>/LiveryConfig.cfg
    extras: list[tuple[str, str]] = field(default_factory=list)
    refs: set[str] = field(default_factory=set)   # other livery folders its texture.cfg borrows from


@dataclass
class ScanResult:
    liveries: list[FoundLivery] = field(default_factory=list)
    ini_files: list[tuple[Source, str]] = field(default_factory=list)  # loose .ini files
    nested_zips: list[tuple[Source, str]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    # Livery packs that also bring other parts for the aircraft (a custom cabin or cockpit in
    # attachments/, models...): installed whole, as their own package. (source, package root, liveries)
    packages: list[tuple[Source, str, list[FoundLivery]]] = field(default_factory=list)


def _parent(p: str) -> str:
    return str(PurePosixPath(p).parent) if "/" in p else ""


def _under(path: str, root: str) -> bool:
    return root == "" or path == root or path.startswith(root + "/")


def _msfs2020_note(src: Source, cfgs: list[str]) -> str | None:
    """None when there is no aircraft.cfg (so not an MSFS 2020 livery); otherwise a hint about
    which aircraft it was made for ('' when it can't tell)."""
    if not cfgs:
        return None
    for f in cfgs[:3]:
        try:
            txt = src.read(f).decode("utf-8", "ignore").lower()
        except Exception:  # noqa: BLE001
            continue
        if "fnx_3" in txt or "fenix" in txt:
            return "The Fenix A319/A320/A321 in MSFS 2024 only show liveries made for MSFS 2024. "
        if "pmdg" in txt:
            return "PMDG aircraft in MSFS 2024 only show liveries made for MSFS 2024. "
    return ""


def livery_config_name(cfg_text: str) -> str:
    """iniBuilds: the "airline,<name>" parameter in livery.cfg names Config/<name>/ in the package."""
    m = re.search(r'^\s*param\.\d+\s*=\s*"?\s*airline\s*,\s*([^"\r\n]+?)\s*"?\s*$', cfg_text, re.I | re.M)
    name = m.group(1).strip() if m else ""
    return name if name and not re.search(r'[<>:"/\\|?*]|\.\.', name) else ""


def texture_refs(text: str) -> set[str]:
    """Folder names a texture.cfg borrows from next to its own livery: fallback.N=..\\..\\<name>\\..."""
    out = set()
    for m in re.finditer(r"^\s*fallback\.\d+\s*=\s*\.\.[\\/]\.\.[\\/]([^\\/\r\n]+)[\\/]", text, re.I | re.M):
        out.add(m.group(1).strip().lower())
    return out


def source_vendor(root: str) -> str:
    """The <vendor> of .../liveries/<vendor>/<livery> in the download (e.g. "simpixel"), if any."""
    parts = PurePosixPath(root).parts
    if len(parts) >= 3 and parts[-3].lower() == "liveries":
        v = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", parts[-2]).strip(" .")
        return v
    return ""


def livery_folder_name(found: "FoundLivery") -> str:
    """Keep the livery's own folder name - other liveries can borrow textures from it by that name.
    Only a livery sitting at the very top of a zip (no folder) is named after the livery."""
    base = PurePosixPath(found.root).name if found.root else ""
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", base).strip(" .")
    return base or slugify(found.meta.name)


def scan_source(src: Source) -> ScanResult:
    res = ScanResult()
    files = src.files()
    lower = {f.lower(): f for f in files}

    livery_roots = sorted({_parent(f) for f in files if PurePosixPath(f).name.lower() == "livery.cfg"},
                          key=len)
    package_roots = sorted({_parent(f) for f in files if PurePosixPath(f).name.lower() == "manifest.json"
                            and (_parent(f) + "/layout.json" if _parent(f) else "layout.json").lower() in lower},
                           key=len)

    # Ready-made packages: their liveries are picked up one by one below and
    # installed like any other livery. A package with no livery in it (e.g. a
    # tablet background add-on) is left to the user.
    claimed: list[str] = []
    for proot in package_roots:
        if any(_under(proot, c) for c in claimed) or any(_under(r, proot) for r in livery_roots):
            continue
        name = PurePosixPath(proot).name if proot else os.path.splitext(src.label)[0]
        old_style = _msfs2020_note(src, [f for f in files if _under(f, proot)
                                         and PurePosixPath(f).name.lower() == "aircraft.cfg"
                                         and "/simobjects/" in "/" + f.lower()])
        if old_style is not None:
            res.problems.append(f"{name}: MSFS 2020 livery (aircraft.cfg, no livery.cfg) - not installed. "
                                f"{old_style}Look for an MSFS 2024 version of it.")
        else:
            res.problems.append(f"{name}: extra add-on package, not a livery - not installed. "
                                f"Copy it to your Community folder yourself if you want it.")
        claimed.append(proot)

    for root in livery_roots:
        # Roots are sorted shortest-first, so a livery.cfg nested inside another
        # livery (rare) is skipped here because its parent was already claimed.
        if any(_under(root, c) for c in claimed):
            continue
        cfg_rel = (root + "/" if root else "") + "livery.cfg"
        cfg_rel = lower.get(cfg_rel.lower(), cfg_rel)
        json_rel = lower.get(((root + "/" if root else "") + "livery.json").lower())
        try:
            cfg_text = src.read(cfg_rel).decode("utf-8", "ignore")
        except Exception as e:  # noqa: BLE001
            res.problems.append(f"{src.label}: could not read {cfg_rel} ({e})")
            continue
        json_text = None
        if json_rel:
            try:
                json_text = src.read(json_rel).decode("utf-8", "ignore")
            except Exception:  # noqa: BLE001
                pass
        fallback = PurePosixPath(root).name if root else os.path.splitext(src.label)[0]
        meta = identify(cfg_text, json_text, fallback)
        # Livery shipped inside SimObjects/Airplanes/<folder>/... - check the tags against the folder.
        m = re.search(r"simobjects/airplanes/([^/]+)/", root.lower() + "/")
        settled = settle_aircraft(meta.aircraft, m.group(1) if m else None, default_folder_users())
        lfiles = [f for f in files if _under(f, root)]
        meta.aircraft = settled
        inner = [f[len(root) + 1:] if root else f for f in lfiles]
        add_derived_tags(meta, {f.split("/")[0] for f in inner}, [f for f in inner if "/" in f])
        found = FoundLivery(src, root, meta, lfiles)
        # Settings file at the top of the package (iniBuilds: Config/<airline>/...).
        cname = livery_config_name(cfg_text)
        low_root = root.lower()
        if cname and "simobjects/" in low_root + "/":
            prefix = root[:low_root.index("simobjects")]          # package root inside the source, with "/"
            want = (prefix + "config/" + cname + "/").lower()
            found.extras = [(f, "Config/" + cname + "/" + f[len(want):]) for f in files if f.lower().startswith(want)]
        # Neighbouring livery folders this one borrows textures from (texture.cfg fallback=..\..\X\...).
        for f in lfiles:
            if PurePosixPath(f).name.lower() == "texture.cfg":
                try:
                    found.refs |= texture_refs(src.read(f).decode("utf-8", "ignore"))
                except Exception:  # noqa: BLE001
                    pass
        res.liveries.append(found)
        claimed.append(root)

    # Packs with more than liveries inside the aircraft's folder (attachments, models...): keep whole.
    for proot in package_roots:
        inside = [l for l in res.liveries if _under(l.root, proot)]
        if not inside:
            continue
        pre = (proot + "/" if proot else "").lower() + "simobjects/airplanes/"
        extra = any(f.lower().startswith(pre) and len(f[len(pre):].split("/")) > 2
                    and f[len(pre):].split("/")[1].lower() != "liveries" for f in files)
        if extra:
            res.packages.append((src, proot, inside))
            res.liveries = [l for l in res.liveries if l not in inside]
            claimed.append(proot)

    for f in files:
        low = f.lower()
        if any(_under(f, c) for c in claimed):
            continue
        if low.endswith(".zip"):
            res.nested_zips.append((src, f))
        elif low.endswith(".ini"):
            res.ini_files.append((src, f))

    if not res.liveries and not res.packages and not res.nested_zips and not res.ini_files and not res.problems:
        cfgs = [f for f in files if PurePosixPath(f).name.lower() == "aircraft.cfg"]
        note = _msfs2020_note(src, cfgs)
        if note is not None:
            res.problems.append(f"{src.label}: MSFS 2020 livery (aircraft.cfg, no livery.cfg) - not installed. "
                                f"{note}Look for an MSFS 2024 version of it.")
        else:
            res.problems.append(f"{src.label}: no livery found (no livery.cfg inside).")
    return res


# --------------------------------------------------------------------------
# layout.json / manifest.json
# --------------------------------------------------------------------------

_EPOCH_AS_FILETIME = 116444736000000000


def _filetime(mtime: float) -> int:
    return int(mtime * 10_000_000) + _EPOCH_AS_FILETIME


def write_layout(package_dir: str) -> int:
    """Regenerate layout.json for a package. Returns total package size."""
    content = []
    total = 0
    base = lp(package_dir)
    for dirpath, dirnames, filenames in os.walk(base):
        if dirpath == base and HIDDEN_DIR in dirnames:
            dirnames.remove(HIDDEN_DIR)          # hidden liveries stay out of the layout
        dirnames.sort()
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, base).replace("\\", "/")
            if rel.lower() in ("layout.json", "manifest.json") or fn.startswith("_") or fn.startswith("."):
                continue
            st = os.stat(full)
            total += st.st_size
            content.append({"path": rel, "size": st.st_size, "date": _filetime(st.st_mtime)})
    with open(os.path.join(base, "layout.json"), "w", encoding="utf-8") as f:
        json.dump({"content": content}, f, indent=2)
    # Keep manifest total size in sync (as MSFSLayoutGenerator does).
    mpath = os.path.join(base, "manifest.json")
    try:
        with open(mpath, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        manifest["total_package_size"] = str(total).zfill(20)
        with open(mpath, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
    except (OSError, ValueError):
        pass
    return total


def write_manifest(package_dir: str, title: str) -> None:
    mpath = os.path.join(lp(package_dir), "manifest.json")
    if os.path.exists(mpath):
        return
    manifest = {
        "dependencies": [],
        "content_type": "LIVERY",
        "title": title,
        "manufacturer": "",
        "creator": f"{APP_NAME} by {APP_AUTHOR}",
        "package_version": "1.0.0",
        "minimum_game_version": "1.0.0",
        "release_notes": {"neutral": {"LastUpdate": "", "OlderHistory": ""}},
        "total_package_size": "0".zfill(20),
    }
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)


# --------------------------------------------------------------------------
# Install
# --------------------------------------------------------------------------

ProgressFn = Callable[[float, str], None]


@dataclass
class InstallOptions:
    community: str
    sim_version: str
    fallback_aircraft: str | None = None          # used when a livery can't be identified
    folder_overrides: dict = field(default_factory=dict)
    install_root: str = ""                        # defaults to community
    install_roots: dict = field(default_factory=dict)   # developer -> folder (overrides install_root)
    installed_aircraft: set | None = None         # None = don't check; else only these may get liveries
    existing: list = field(default_factory=list)  # InstalledLivery list: used to warn about re-installs


@dataclass
class InstallReport:
    installed: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    configs: list[str] = field(default_factory=list)
    extras: list[str] = field(default_factory=list)      # shared texture folders installed alongside
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def summary(self, verb: str = "Installed") -> str:
        def n(count, one, many):
            return f"{count} {one if count == 1 else many}"
        sections = [
            (self.installed, f"{verb} {n(len(self.installed), 'livery', 'liveries')}:"),
            (self.replaced, f"Updated {n(len(self.replaced), 'existing livery', 'existing liveries')}:"),
            (self.configs, f"Installed {n(len(self.configs), 'options file', 'options files')}:"),
            (self.extras, "Also installed:"),
            (self.skipped, "Skipped:"),
            (self.errors, "Errors:"),
        ]
        lines = []
        for items, title in sections:
            if items:
                lines += [title] + [f"  • {x}" for x in items]
        return "\n".join(lines) or "Nothing to install."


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


def _livery_at(path: str) -> LiveryMeta | None:
    """The livery.cfg in a folder, read (None if there isn't one)."""
    try:
        with open(lp(os.path.join(path, "livery.cfg")), "r", encoding="utf-8", errors="ignore") as f:
            return identify(f.read(), None, "")
    except OSError:
        return None


def _livery_name_at(path: str) -> str:
    meta = _livery_at(path)
    return meta.name if meta else ""


def _copy_extras(found: FoundLivery, pkg_dir: str) -> str:
    """Copy the livery's files from outside its folder (iniBuilds Config/<airline>/...) into the
    package. Returns a note when a different file with the same name was already there."""
    clash = []
    for rel, target_rel in found.extras:
        target = os.path.join(pkg_dir, *target_rel.split("/"))
        data = found.source.read(rel)
        if os.path.isfile(lp(target)):
            try:
                with open(lp(target), "rb") as f:
                    if f.read() == data:
                        continue
            except OSError:
                pass
            clash.append(target_rel)
            continue        # keep the one already there - other liveries use it too
        os.makedirs(lp(os.path.dirname(target)), exist_ok=True)
        with open(lp(target), "wb") as f:
            f.write(data)
    if clash:
        return (f"its settings ({PurePosixPath(clash[0]).parent}) have the same name as another livery's "
                f"but different values - MSFS can only use one, so the ones already installed were kept")
    return ""


def _copy_livery(found: FoundLivery, dest: str, skip_ini: bool = True,
                 progress: Callable[[int, int], None] | None = None) -> None:
    os.makedirs(lp(dest), exist_ok=True)
    n = len(found.files)
    for i, rel in enumerate(found.files):
        inner = rel[len(found.root) + 1:] if found.root else rel
        if skip_ini and inner.lower().endswith(".ini"):
            continue  # options files go to the WASM folder instead (PMDG)
        target = os.path.join(dest, *inner.split("/"))
        os.makedirs(lp(os.path.dirname(target)), exist_ok=True)
        found.source.copy_to(rel, target)
        if progress and (i % 5 == 0 or i == n - 1):
            progress(i + 1, n)


def _install_ini(src: Source, rel: str, aircraft: str, sim_version: str, atc_id: str = "") -> str | None:
    ac = AIRCRAFT[aircraft]
    if not ac.get("options_ini"):
        return None
    work = wasm_work_dir(sim_version, primary_package(aircraft))
    if not work:
        return None
    os.makedirs(lp(work), exist_ok=True)
    name = PurePosixPath(rel).name
    if name.lower() in ("options.ini", "option.ini") and atc_id:
        name = re.sub(r'[\\/*?:"<>|]', "", atc_id) + ".ini"
    with open(lp(os.path.join(work, name)), "wb") as f:
        f.write(src.read(rel))
    return f"{name} → {aircraft}"


def _same_name(a: str, b: str) -> bool:
    return re.sub(r"\s+", " ", a or "").strip().lower() == re.sub(r"\s+", " ", b or "").strip().lower()


def install_paths(paths: list[str], opts: InstallOptions, progress: ProgressFn | None = None,
                  ask_aircraft: Callable[[str], str | None] | None = None,
                  ask_duplicates: Callable[[list[str]], str] | None = None) -> InstallReport:
    """
    Install every livery found in the given zips / folders / .ini files.
    ask_aircraft(livery_name) is called (from the worker thread) when a livery
    can't be identified and no fallback is set; return None to skip it.
    ask_duplicates(labels) is called once, before copying, when liveries are already installed
    (opts.existing): return "replace" or "skip".
    Every livery goes into its aircraft's own Community folder, e.g. livery-manager-pmdg-738.
    """
    report = InstallReport()
    root_dir = opts.install_root or opts.community
    progress = progress or (lambda p, m: None)
    temp_dirs: list[str] = []
    sources: list[Source] = []
    touched_packages: set[str] = set()
    folder_cache: dict[str, str] = {}

    def folder_for(aircraft: str) -> str:
        if aircraft not in folder_cache:
            folder_cache[aircraft] = resolve_folder(aircraft, opts.community, opts.folder_overrides)[0]
        return folder_cache[aircraft]

    try:
        # 1. Open everything; zips inside zips are opened too (up to three levels).
        progress(0.02, "Reading files...")
        queue: list[Source] = []
        loose_ini: list[str] = []
        for p in paths:
            try:
                if os.path.isdir(p):
                    queue.append(FolderSource(p))
                elif archives.is_archive(p):
                    # .7z / .rar / zips Python can't read are unpacked first; other zips are read in place
                    queue.append(FolderSource(archives.unpack(p)) if archives.needs_unpacking(p) else ZipSource(p))
                elif p.lower().endswith(".ini"):
                    loose_ini.append(p)
                else:
                    report.skipped.append(f"{os.path.basename(p)} (not an archive, folder or .ini)")
            except archives.ArchiveError as e:
                report.errors.append(str(e))
            except (OSError, zipfile.BadZipFile) as e:
                report.errors.append(f"{os.path.basename(p)}: cannot open ({e})")

        work: list[FoundLivery] = []
        whole: list[tuple[Source, str, list[FoundLivery]]] = []
        ini_items: list[tuple[Source, str]] = []
        depth = 0
        while queue and depth < 3:
            next_queue: list[Source] = []
            for src in queue:
                sources.append(src)
                res = scan_source(src)
                report.skipped += res.problems
                work += res.liveries
                whole += res.packages
                ini_items += res.ini_files
                for s, rel in res.nested_zips:
                    tmp = tempfile.mkdtemp(prefix="msfslm_")
                    temp_dirs.append(tmp)
                    zpath = os.path.join(tmp, PurePosixPath(rel).name)
                    try:
                        s.copy_to(rel, zpath)
                        next_queue.append(ZipSource(zpath, label=f"{src.label} › {PurePosixPath(rel).name}"))
                    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as e:
                        report.errors.append(f"{rel}: cannot open nested zip ({e})")
            queue = next_queue
            depth += 1

        # 1b. Packs that bring their own cabin/cockpit or other parts: copied whole, as their own package.
        for src, proot, livs in whole:
            name = PurePosixPath(proot).name if proot else os.path.splitext(PurePosixPath(src.label).name)[0]
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .") or "livery-pack"
            aircraft = next((l.meta.aircraft for l in livs if l.meta.aircraft), None) or opts.fallback_aircraft
            if not aircraft and ask_aircraft:
                aircraft = ask_aircraft(name)
            if not aircraft:
                report.skipped.append(f"{name} (couldn't tell which aircraft it is for)")
                continue
            if opts.installed_aircraft is not None and aircraft not in opts.installed_aircraft:
                report.skipped.append(f"{name} - needs the {aircraft}, which isn't installed")
                continue
            dev_root = opts.install_roots.get(AIRCRAFT[aircraft]["developer"]) or root_dir
            dest = os.path.join(dev_root, name)
            progress(0.05, f"Installing {name}...")
            try:
                existed = os.path.isdir(lp(dest))
                if existed:
                    _rmtree(dest)
                pfiles = [f for f in src.files() if _under(f, proot)]
                for i, rel in enumerate(pfiles):
                    target = os.path.join(dest, *(rel[len(proot) + 1:] if proot else rel).split("/"))
                    os.makedirs(lp(os.path.dirname(target)), exist_ok=True)
                    src.copy_to(rel, target)
                    if i % 20 == 0:
                        progress(0.05 + 0.8 * i / max(1, len(pfiles)), f"Copying {name} ({i}/{len(pfiles)} files)")
                if not os.path.isfile(lp(os.path.join(dest, "layout.json"))):
                    write_layout(dest)
                for l in livs:
                    ac = l.meta.aircraft or aircraft
                    (report.replaced if existed else report.installed).append(
                        f"{l.meta.name}  [{ac}{' · ' + l.meta.variant if l.meta.variant else ''}]")
                report.extras.append(f"{name} - installed whole as its own folder: it brings its own "
                                     f"cabin, cockpit or other parts for the {aircraft}")
            except (OSError, NotImplementedError, RuntimeError, EOFError, zipfile.BadZipFile) as e:
                report.errors.append(f"{name}: {e}")

        # Shared texture folders (e.g. iniBuilds "Common_PAL"): not liveries for any aircraft, but
        # other liveries in the same download borrow textures from them. They go in with those liveries.
        referenced = set().union(*(f.refs for f in work)) if work else set()
        helpers = [f for f in work if not f.meta.aircraft and livery_folder_name(f).lower() in referenced]
        work = [f for f in work if f not in helpers]
        placed: dict[str, tuple[str, str, str]] = {}   # folder name -> (pkg_dir, liveries dir, aircraft) of a user

        # 1c. Already installed? Ask once for the whole batch: replace them, or skip them.
        dupes: dict[int, list] = {}
        for found in work:
            ac = found.meta.aircraft or opts.fallback_aircraft
            if ac:
                same = [l for l in opts.existing if l.aircraft == ac and _same_name(l.name, found.meta.name)]
                if same:
                    dupes[id(found)] = same
        replace_dupes = True
        if dupes and ask_duplicates:
            labels = [f"{f.meta.name}  [{f.meta.aircraft or opts.fallback_aircraft}]" for f in work if id(f) in dupes]
            replace_dupes = ask_duplicates(labels) == "replace"
            if not replace_dupes:
                for f in [f for f in work if id(f) in dupes]:
                    report.skipped.append(f"{f.meta.name} - already installed (skipped)")
                work = [f for f in work if id(f) not in dupes]

        total = max(1, len(work) + len(helpers))
        # 2. Install the liveries.
        for idx, found in enumerate(work):
            base_pct = 0.05 + 0.85 * idx / total
            span = 0.85 / total
            meta = found.meta
            aircraft = meta.aircraft or opts.fallback_aircraft
            if not aircraft and ask_aircraft:
                aircraft = ask_aircraft(meta.name)
            if not aircraft:
                report.skipped.append(f"{meta.name} (couldn't tell which aircraft it is for)")
                continue
            if opts.installed_aircraft is not None and aircraft not in opts.installed_aircraft:
                report.skipped.append(f"{meta.name} - needs the {aircraft}, which isn't installed")
                continue

            pkg_name, title = aircraft_package_name(aircraft), package_title(aircraft)
            dev_root = opts.install_roots.get(AIRCRAFT[aircraft]["developer"]) or root_dir
            if not os.path.isdir(lp(dev_root)):
                report.errors.append(f"{meta.name}: the {AIRCRAFT[aircraft]['developer']} install folder "
                                     f"isn't there ({dev_root}) - pick it again with Change…")
                continue
            pkg_dir = os.path.join(dev_root, pkg_name)
            liv_dir = os.path.join(pkg_dir, "SimObjects", "Airplanes", folder_for(aircraft), "liveries",
                                   source_vendor(found.root) or AIRCRAFT[aircraft]["vendor"])
            folder = livery_folder_name(found)
            dest = os.path.join(liv_dir, folder)
            progress(base_pct, f"Installing {meta.name}...")
            try:
                os.makedirs(lp(pkg_dir), exist_ok=True)
                write_manifest(pkg_dir, title)
                existed = False
                # Same folder name but a different livery already there: don't overwrite it.
                n = 2
                while os.path.isdir(lp(dest)) and _livery_name_at(dest) not in ("", meta.name):
                    dest = os.path.join(liv_dir, f"{folder}-{n}")
                    n += 1
                folder = os.path.basename(dest)
                # Earlier versions named folders after the livery: replace that copy, not add a second one.
                old = slugify(meta.name)
                for cand in {os.path.join(liv_dir, folder), os.path.join(liv_dir, old),
                             os.path.join(pkg_dir, HIDDEN_DIR, folder), os.path.join(pkg_dir, HIDDEN_DIR, old)}:
                    if os.path.isdir(lp(cand)) and _livery_name_at(cand) in ("", meta.name):
                        _rmtree(cand)
                        existed = True
                _copy_livery(found, dest, bool(AIRCRAFT[aircraft].get("options_ini")), lambda i, n: progress(base_pct + span * i / n,
                                                                 f"Copying {meta.name} ({i}/{n} files)"))
                note = _copy_extras(found, pkg_dir)
                if note:
                    report.skipped.append(f"{meta.name}: {note}")
                touched_packages.add(pkg_dir)
                # Replacing: other copies of the same livery in this app's packages (hidden, or in an
                # install folder used before) go too, so it isn't in the sim twice.
                for old_l in dupes.get(id(found), []) if replace_dupes else []:
                    if os.path.normcase(os.path.abspath(old_l.path)) != os.path.normcase(os.path.abspath(dest)) \
                            and os.path.isdir(lp(old_l.path)) and _is_managed(old_l.package_dir, old_l.package):
                        _rmtree(old_l.path)
                        write_layout(old_l.package_dir)
                        existed = True
                for r in found.refs:
                    placed.setdefault(r, (pkg_dir, liv_dir, aircraft))
                label = f"{meta.name}  [{aircraft}{' · ' + meta.variant if meta.variant else ''}]"
                (report.replaced if existed else report.installed).append(label)
                # Options .ini files shipped inside the livery.
                for rel in found.files:
                    if rel.lower().endswith(".ini"):
                        r = _install_ini(found.source, rel, aircraft, opts.sim_version, meta.atc_id)
                        if r:
                            report.configs.append(r)
            except (OSError, NotImplementedError, RuntimeError, EOFError, zipfile.BadZipFile) as e:
                report.errors.append(f"{meta.name}: {e}")

        # Shared texture folders, next to the liveries that use them.
        for found in helpers:
            folder = livery_folder_name(found)
            if folder.lower() not in placed:
                continue  # none of the liveries that use it were installed
            pkg_dir, liv_dir, aircraft = placed[folder.lower()]
            dest = os.path.join(liv_dir, folder)
            try:
                if os.path.isdir(lp(dest)):
                    _rmtree(dest)
                _copy_livery(found, dest, False)
                _copy_extras(found, pkg_dir)
                touched_packages.add(pkg_dir)
                report.extras.append(f"{folder} - textures shared by {aircraft} liveries")
            except (OSError, NotImplementedError, RuntimeError, EOFError, zipfile.BadZipFile) as e:
                report.errors.append(f"{folder}: {e}")

        # 3. Loose .ini files (dropped alone or sitting next to liveries in a zip).
        for src, rel in ini_items:
            ac = opts.fallback_aircraft
            if not ac:
                report.skipped.append(f"{PurePosixPath(rel).name} (pick an aircraft to install options files)")
                continue
            r = _install_ini(src, rel, ac, opts.sim_version)
            (report.configs.append(r) if r else report.skipped.append(
                f"{PurePosixPath(rel).name} (no options folder for {ac})"))
        for p in loose_ini:
            ac = opts.fallback_aircraft
            if not ac:
                report.skipped.append(f"{os.path.basename(p)} (pick an aircraft to install options files)")
                continue
            fs = FolderSource(os.path.dirname(p))
            r = _install_ini(fs, os.path.basename(p), ac, opts.sim_version)
            (report.configs.append(r) if r else report.skipped.append(
                f"{os.path.basename(p)} (no options folder for {ac})"))

        # 4. layout.json for every package we changed.
        for i, pkg_dir in enumerate(sorted(touched_packages)):
            progress(0.92 + 0.07 * i / max(1, len(touched_packages)), "Updating layout.json...")
            write_layout(pkg_dir)
        progress(1.0, "Done.")
    finally:
        for s in sources:
            s.close()
        for t in temp_dirs:
            shutil.rmtree(t, ignore_errors=True)
    return report


# --------------------------------------------------------------------------
# Scan installed liveries
# --------------------------------------------------------------------------

@dataclass
class InstalledLivery:
    name: str
    aircraft: str
    variant: str
    tags: list[str]
    path: str            # livery folder
    package: str         # package folder name
    package_dir: str
    managed: bool
    thumbnail: str | None
    atc_id: str = ""
    hidden: bool = False   # parked in the package's _hidden folder, so not in the sim


def _find_thumbnail(livery_dir: str) -> str | None:
    tdir = os.path.join(livery_dir, "thumbnail")
    for name in ("thumbnail_small.png", "thumbnail.png", "thumbnail_side.png", "thumbnail.jpg",
                 "thumbnail_small.jpg", "thumbnail_side.jpg"):
        for base in (tdir, livery_dir):
            p = os.path.join(base, name)
            if os.path.isfile(lp(p)):
                return p
    # Older layouts keep the thumbnail inside a texture folder.
    for d in _subdirs(livery_dir):
        if os.path.basename(d).lower().startswith("texture"):
            for name in ("thumbnail.png", "thumbnail.jpg"):
                p = os.path.join(d, name)
                if os.path.isfile(lp(p)):
                    return p
    return None


def _folder_aircraft_map(community: str, overrides: dict) -> dict[str, list[str]]:
    """Folder name (lower case) -> the aircraft that use it, with any folder overrides."""
    m: dict[str, list[str]] = {}
    for name in AIRCRAFT:
        for f in {resolve_folder(name, community, overrides)[0].lower(), AIRCRAFT[name]["folder"].lower()}:
            m.setdefault(f, [])
            if name not in m[f]:
                m[f].append(name)
    return m


def scan_installed(community: str, overrides: dict | None = None,
                   extra_roots: Iterable[str] = ()) -> list[InstalledLivery]:
    """Every livery for a known aircraft in Community (and any extra install location), except the default
    liveries that come inside the aircraft packages themselves."""
    out: list[InstalledLivery] = []
    if not community or not os.path.isdir(community):
        return out
    _managed_cache.clear()
    _extra_cache.clear()
    fmap = _folder_aircraft_map(community, overrides or {})
    # The same package can be reached twice: as a real folder in the install location and as a
    # link in Community (Addon Linker, MSFS Addons Linker, mklink...). Count it once, by where it
    # really is, and prefer the real folder over the link.
    by_real: dict[str, os.DirEntry] = {}
    seen = set()
    for root in [community, *extra_roots]:
        if not root or not os.path.isdir(root):
            continue
        key = _real_key(root)
        if key in seen:
            continue
        seen.add(key)
        try:
            entries = [d for d in os.scandir(root) if d.is_dir()]
        except OSError:
            continue
        for d in entries:
            k = _real_key(d.path)
            if k not in by_real or (_is_link(by_real[k].path) and not _is_link(d.path)):
                by_real[k] = d
    packages = list(by_real.values())
    _drop_dead_links(community)
    pkg_aircraft = {aircraft_package_name(a): a for a in AIRCRAFT}

    def add(liv: str, pkg, folder_aircraft: str | None, hidden: bool = False, folder: str | None = None) -> None:
        try:
            with open(os.path.join(liv, "livery.cfg"), "r", encoding="utf-8", errors="ignore") as f:
                cfg_text = f.read()
        except OSError:
            return
        json_text = None
        jp = os.path.join(liv, "livery.json")
        if os.path.isfile(jp):
            try:
                with open(jp, "r", encoding="utf-8", errors="ignore") as f:
                    json_text = f.read()
            except OSError:
                pass
        meta = identify(cfg_text, json_text, os.path.basename(liv))
        aircraft = folder_aircraft or settle_aircraft(meta.aircraft, folder, fmap)
        if not aircraft:
            return  # not a livery for one of our aircraft
        meta.aircraft = aircraft
        subs = _subdirs(liv)
        tex = []
        if AIRCRAFT[aircraft].get("engine_detect"):
            for d in subs:
                if os.path.basename(d).lower().startswith("texture"):
                    try:
                        tex += os.listdir(d)
                    except OSError:
                        pass
        add_derived_tags(meta, [os.path.basename(d) for d in subs], tex)
        out.append(InstalledLivery(
            name=meta.name, aircraft=aircraft, variant=meta.variant,
            tags=meta.tags, path=liv, package=pkg.name, package_dir=pkg.path,
            managed=_is_managed(pkg.path, pkg.name),
            thumbnail=_find_thumbnail(liv), atc_id=meta.atc_id, hidden=hidden,
        ))

    for pkg in packages:
        if pkg.name.lower() in BASE_PACKAGES:
            continue  # the aircraft itself, with its default liveries
        for liv in _subdirs(os.path.join(pkg.path, HIDDEN_DIR)):
            if os.path.isfile(os.path.join(liv, "livery.cfg")):
                add(liv, pkg, pkg_aircraft.get(pkg.name.lower()), hidden=True)
        airplanes = os.path.join(pkg.path, "SimObjects", "Airplanes")
        if not os.path.isdir(airplanes):
            continue
        try:
            ac_dirs = [d for d in os.scandir(airplanes) if d.is_dir()]
        except OSError:
            continue
        for acd in ac_dirs:
            if _is_aircraft_dir(acd.path):
                continue  # the aircraft itself (its own default liveries), whatever the package is called
            # "liveries" - some aircraft (iniBuilds A380) write it "Liveries"
            liv_root = next((d for d in _subdirs(acd.path) if os.path.basename(d).lower() == "liveries"), "")
            if not liv_root:
                continue
            # liveries/<vendor>/<livery>/livery.cfg  or  liveries/<livery>/livery.cfg
            candidates = []
            for d1 in _subdirs(liv_root):
                if os.path.isfile(os.path.join(d1, "livery.cfg")):
                    candidates.append(d1)
                else:
                    candidates += [d2 for d2 in _subdirs(d1) if os.path.isfile(os.path.join(d2, "livery.cfg"))]
            for liv in candidates:
                add(liv, pkg, None, folder=acd.name)
    out.sort(key=lambda l: (l.aircraft, l.name.lower()))
    return out


def _is_aircraft_dir(path: str) -> bool:
    """SimObjects/Airplanes/<folder> holding the aircraft itself, not just liveries."""
    if os.path.isfile(os.path.join(path, "aircraft.cfg")):
        return True
    return os.path.isdir(os.path.join(path, "presets")) and any(
        os.path.isdir(os.path.join(path, d)) for d in ("attachments", "model", "panel"))


_managed_cache: dict[str, bool] = {}


def _real_key(path: str) -> str:
    try:
        return os.path.normcase(os.path.realpath(path))
    except (OSError, ValueError):
        return os.path.normcase(os.path.abspath(path))


def _is_link(path: str) -> bool:
    """Symbolic link or (on Windows) a directory junction - what add-on linkers create."""
    return os.path.islink(path) or bool(getattr(os.path, "isjunction", lambda p: False)(path))


def _drop_dead_links(community: str) -> None:
    """Remove links in Community to one of our aircraft folders that no longer exists
    (the real folder was emptied and removed), so MSFS doesn't trip over them."""
    try:
        entries = list(os.scandir(community))
    except OSError:
        return
    for d in entries:
        if is_own_package_name(d.name) and _is_link(d.path) and not os.path.exists(d.path):
            try:
                os.unlink(d.path)
            except OSError:
                try:
                    os.rmdir(d.path)
                except OSError:
                    pass


def _remove_package(path: str) -> None:
    """Remove a package folder. If it is a link, remove the real folder and the link."""
    if _is_link(path):
        real = os.path.realpath(path)
        try:
            os.unlink(path)
        except OSError:
            try:
                os.rmdir(path)   # junctions
            except OSError:
                pass
        if os.path.isdir(real):
            _rmtree(real)
    else:
        _rmtree(path)


def _is_managed(package_dir: str, name: str) -> bool:
    """True for packages this app created (by name, or by the creator in manifest.json)."""
    if is_own_package_name(name) or name.lower().startswith("livery-manager-pmdg-"):
        return True
    if package_dir not in _managed_cache:
        try:
            with open(os.path.join(lp(package_dir), "manifest.json"), "r", encoding="utf-8") as f:
                _managed_cache[package_dir] = str(json.load(f).get("creator", "")).startswith(
                    (APP_NAME, *OLD_APP_NAMES))
        except (OSError, ValueError, AttributeError):
            _managed_cache[package_dir] = False
    return _managed_cache[package_dir]


def _subdirs(path: str) -> list[str]:
    try:
        return [d.path for d in os.scandir(path) if d.is_dir()]
    except OSError:
        return []


def _remove_layout_entries(package_dir: str, removed_dir: str) -> None:
    """Drop the deleted livery's files from a package's layout.json, leaving everything else untouched."""
    lpath = os.path.join(lp(package_dir), "layout.json")
    try:
        with open(lpath, "r", encoding="utf-8") as f:
            layout = json.load(f)
    except (OSError, ValueError):
        return
    rel = os.path.relpath(removed_dir, package_dir).replace("\\", "/").lower().rstrip("/") + "/"
    content = layout.get("content", [])
    kept = [e for e in content if not str(e.get("path", "")).replace("\\", "/").lower().startswith(rel)]
    if len(kept) == len(content):
        return
    removed_size = sum(int(e.get("size", 0) or 0) for e in content) - sum(int(e.get("size", 0) or 0) for e in kept)
    layout["content"] = kept
    with open(lpath, "w", encoding="utf-8") as f:
        json.dump(layout, f, indent=2)
    mpath = os.path.join(lp(package_dir), "manifest.json")
    try:
        with open(mpath, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        if "total_package_size" in manifest:
            total = max(0, int(str(manifest["total_package_size"]) or 0) - removed_size)
            manifest["total_package_size"] = str(total).zfill(20)
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
    except (OSError, ValueError):
        pass


def _vendor_of(liv: InstalledLivery) -> str:
    """The livery's current liveries/<vendor> folder name (kept when it moves), else the developer's."""
    parent = os.path.dirname(liv.path)
    if os.path.basename(os.path.dirname(parent)).lower() == "liveries":
        return os.path.basename(parent)
    return AIRCRAFT[liv.aircraft]["vendor"]


def _livery_links(path: str) -> tuple[str, set[str]]:
    """(iniBuilds Config/<name> it uses, neighbouring folders its texture.cfg borrows from)."""
    cname, refs = "", set()
    try:
        with open(lp(os.path.join(path, "livery.cfg")), "r", encoding="utf-8", errors="ignore") as f:
            cname = livery_config_name(f.read())
    except OSError:
        pass
    for d in [path, *_subdirs(path)]:
        tc = os.path.join(d, "texture.cfg")
        if os.path.isfile(lp(tc)):
            try:
                with open(lp(tc), "r", encoding="utf-8", errors="ignore") as f:
                    refs |= texture_refs(f.read())
            except OSError:
                pass
    return cname, refs


@dataclass
class OptionsFile:
    path: str
    label: str          # shown in the delete prompt, e.g. "9J-ZAA.ini (PMDG options)"


def livery_options(liv: InstalledLivery, library: list[InstalledLivery], sim_version: str
                   ) -> tuple[list[OptionsFile], list[str]]:
    """The livery's own options outside its folder, which Delete can remove too:
    PMDG <registration>.ini in the WASM work folder, iniBuilds Config/<airline>/ in its package.
    Returns (files it alone uses, notes about ones kept because another livery uses them)."""
    found: list[OptionsFile] = []
    kept: list[str] = []
    others = [l for l in library if l.path != liv.path]
    ac = AIRCRAFT.get(liv.aircraft, {})
    if ac.get("options_ini") and liv.atc_id:
        work = wasm_work_dir(sim_version, primary_package(liv.aircraft))
        want = re.sub(r'[\\/*?:"<>|]', "", liv.atc_id).lower() + ".ini"
        hit = None
        if work and os.path.isdir(lp(work)):
            hit = next((os.path.join(work, n) for n in os.listdir(lp(work)) if n.lower() == want), None)
        if hit:
            if any(primary_package(l.aircraft) == primary_package(liv.aircraft)
                   and l.atc_id.lower() == liv.atc_id.lower() for l in others):
                kept.append(f"{os.path.basename(hit)} is kept: another livery has the same registration.")
            else:
                found.append(OptionsFile(hit, f"{os.path.basename(hit)} (PMDG options for {liv.atc_id})"))
    cname, _refs = _livery_links(liv.path)
    if cname:
        cfg_dir = os.path.join(liv.package_dir, "Config", cname)
        if os.path.isdir(lp(cfg_dir)):
            users = [l for l in others if os.path.normcase(l.package_dir) == os.path.normcase(liv.package_dir)
                     and _livery_links(l.path)[0].lower() == cname.lower()]
            if users:
                kept.append(f"Config\\{cname} is kept: {users[0].name} uses it too.")
            else:
                found.append(OptionsFile(cfg_dir, f"Config\\{cname} (livery settings)"))
    return found, kept


def delete_livery(liv: InstalledLivery, options: Iterable[OptionsFile] = ()) -> str:
    """Delete a livery folder - and the options files picked in the prompt - then fix up its
    package. Returns a status message."""
    # Clear read-only flags and retry - files can be briefly locked by the sim or antivirus.
    for _ in range(3):
        for dirpath, dirs, files in os.walk(lp(liv.path)):
            for n in dirs + files:
                try:
                    os.chmod(os.path.join(dirpath, n), stat.S_IWRITE | stat.S_IREAD)
                except OSError:
                    pass
        _rmtree(liv.path)
        if not os.path.exists(lp(liv.path)):
            break
        time.sleep(1.0)
    if os.path.exists(lp(liv.path)):
        raise OSError("some files are in use - close MSFS and try again")
    removed = 0
    for opt in options:
        try:
            if os.path.isdir(lp(opt.path)):
                _rmtree(opt.path)
                try:
                    os.rmdir(lp(os.path.dirname(opt.path)))     # an empty Config/ goes too
                except OSError:
                    pass
            elif os.path.isfile(lp(opt.path)):
                os.remove(lp(opt.path))
            removed += 1
        except OSError:
            pass
    done = f"Deleted {liv.name}" + (" and its options" if removed else "")
    return _tidy_package(liv, done)


def _package_is_empty(package_dir: str) -> bool:
    """No livery or aircraft left, and nothing else either except the package's own files.
    Shared texture folders (a livery.cfg for no aircraft, e.g. Common_PAL) and iniBuilds Config/
    settings don't count: they only serve liveries that are gone."""
    own = {"manifest.json", "layout.json"}
    base = lp(package_dir)
    helper_dirs: list[str] = []
    for dirpath, _dirs, files in os.walk(base):
        rel = os.path.relpath(dirpath, base).replace("\\", "/").lower()
        if rel.startswith("contentinfo") or rel == "config" or rel.startswith("config/"):
            continue
        if any(rel == h or rel.startswith(h + "/") for h in helper_dirs):
            continue
        names = {f.lower() for f in files}
        if rel.startswith("simobjects") or rel.startswith(HIDDEN_DIR.lower()):
            if "aircraft.cfg" in names:
                return False
            if "livery.cfg" in names:
                try:
                    with open(os.path.join(dirpath, "livery.cfg"), "r", encoding="utf-8", errors="ignore") as f:
                        is_livery = bool(identify(f.read(), None, "").aircraft)
                except OSError:
                    is_livery = True
                if is_livery:
                    return False
                helper_dirs.append(rel)        # shared textures - skip what's inside
                continue
            if "texture.cfg" in names and not any(rel.startswith(h + "/") for h in helper_dirs):
                return False
        elif names - (own if rel == "." else set()):
            return False                       # some other content (docs, panels, ...)
    return True


def _tidy_package(liv: InstalledLivery, done: str) -> str:
    """After a livery folder left its package: drop empty folders, then remove the package if
    no livery is left in it, or bring its layout.json up to date."""
    parent = os.path.dirname(liv.path)
    while os.path.normcase(os.path.abspath(parent)) != os.path.normcase(os.path.abspath(liv.package_dir)):
        try:
            os.rmdir(lp(parent))
        except OSError:
            break
        parent = os.path.dirname(parent)
    if _package_is_empty(liv.package_dir):
        _remove_package(liv.package_dir)
        return f"{done} and removed the now-empty package {liv.package}."
    if os.path.exists(os.path.join(lp(liv.package_dir), "layout.json")):
        if liv.managed:
            write_layout(liv.package_dir)
        else:
            _remove_layout_entries(liv.package_dir, liv.path)
    return f"{done}."


# --------------------------------------------------------------------------
# Organise: move liveries installed elsewhere into the per-aircraft folders
# --------------------------------------------------------------------------

def _same_dir(a: str, b: str) -> bool:
    """Compare folders by where they really are, so an Addons Linker link and its target match."""
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def target_root(liv: InstalledLivery, cfg: dict | None) -> str:
    """The folder this livery's package should be in: its developer's install folder (from the
    settings), or - without settings - wherever its package is now."""
    if cfg is not None:
        root = install_root_for(cfg, AIRCRAFT[liv.aircraft]["developer"])
        if root:
            return root
    return os.path.dirname(liv.package_dir)


def in_wrong_folder(liv: InstalledLivery, cfg: dict) -> bool:
    """True when the livery isn't in the install folder chosen for its developer
    (e.g. after switching Fenix to another folder). Developer tool packs never count."""
    if keeps_together(liv.package, liv.package_dir):
        return False
    return not _same_dir(os.path.dirname(os.path.realpath(liv.package_dir)), target_root(liv, cfg))


def needs_organising(liv: InstalledLivery, cfg: dict | None = None) -> bool:
    """True for a livery that isn't in its aircraft's own folder (livery-manager-pmdg-738, ...)
    or - when cfg is given - not in the install folder chosen for its developer.
    Livery packs the developer's own tool manages (PMDG Operations Center, Fenix Installer)
    are left where they are."""
    pkg = liv.package.lower()
    if keeps_together(pkg, liv.package_dir):
        return False
    if cfg is not None and in_wrong_folder(liv, cfg):
        return True
    return not liv.hidden and pkg != aircraft_package_name(liv.aircraft)


def organise_liveries(liveries: list[InstalledLivery], community: str, overrides: dict | None = None,
                      progress: ProgressFn | None = None, cfg: dict | None = None) -> InstallReport:
    """Move each livery into its aircraft's folder - in its developer's install folder when cfg
    is given, else next to the package it is in now. Hidden liveries move into that folder's
    _hidden. Nothing is reinstalled: the livery folder itself is moved, options files stay put."""
    report = InstallReport()
    progress = progress or (lambda p, m: None)
    folders: dict[str, str] = {}
    touched: set[str] = set()
    todo = [l for l in liveries if needs_organising(l, cfg)]
    for i, liv in enumerate(todo):
        progress(0.05 + 0.85 * i / max(1, len(todo)), f"Moving {liv.name}...")
        if liv.aircraft not in folders:
            folders[liv.aircraft] = resolve_folder(liv.aircraft, community, overrides)[0]
        root = target_root(liv, cfg)
        if not os.path.isdir(lp(root)):
            report.errors.append(f"{liv.name}: the install folder isn't there ({root})")
            continue
        pkg_dir = os.path.join(root, aircraft_package_name(liv.aircraft))
        if liv.hidden:
            dest = os.path.join(pkg_dir, HIDDEN_DIR, os.path.basename(liv.path))
        else:
            dest = os.path.join(pkg_dir, "SimObjects", "Airplanes", folders[liv.aircraft], "liveries",
                                _vendor_of(liv), os.path.basename(liv.path))
        if _same_dir(liv.path, dest):
            continue
        base, n = dest, 2
        while os.path.exists(lp(dest)):          # another livery already uses this folder name
            dest, n = f"{base}-{n}", n + 1
        try:
            os.makedirs(lp(os.path.dirname(dest)), exist_ok=True)
            write_manifest(pkg_dir, package_title(liv.aircraft))
            cname, refs = _livery_links(liv.path)
            shutil.move(lp(liv.path), lp(dest))
            # Bring along what it needs from its old package: iniBuilds Config/<airline>/ settings and
            # shared texture folders (copied - other liveries there may still use them; the old
            # package goes once nothing but these is left in it).
            if cname:
                src_cfg = os.path.join(liv.package_dir, "Config", cname)
                dst_cfg = os.path.join(pkg_dir, "Config", cname)
                if os.path.isdir(lp(src_cfg)) and not os.path.exists(lp(dst_cfg)):
                    shutil.copytree(lp(src_cfg), lp(dst_cfg))
            if not liv.hidden:
                for d in _subdirs(os.path.dirname(liv.path)):
                    name = os.path.basename(d)
                    target = os.path.join(os.path.dirname(dest), name)
                    if name.lower() in refs and not (_livery_at(d) or LiveryMeta("", [])).aircraft and not os.path.exists(lp(target)):
                        shutil.copytree(lp(d), lp(target))
            touched.add(pkg_dir)
            _tidy_package(liv, "")
            report.installed.append(f"{liv.name}  [{liv.aircraft}]"
                                    + ("" if liv.package.lower() == aircraft_package_name(liv.aircraft)
                                       else f"  from {liv.package}"))
        except OSError as e:
            report.errors.append(f"{liv.name}: {e} - close MSFS and try again")
    for i, pkg_dir in enumerate(sorted(touched)):
        progress(0.92 + 0.07 * i / max(1, len(touched)), "Updating layout.json...")
        write_layout(pkg_dir)
    progress(1.0, "Done.")
    return report


# --------------------------------------------------------------------------
# Hide / show: park a livery outside the sim without deleting it
# --------------------------------------------------------------------------

def _free_path(path: str) -> str:
    base, n = path, 2
    while os.path.exists(lp(path)):              # another livery already uses this folder name
        path, n = f"{base}-{n}", n + 1
    return path


def set_hidden(liv: InstalledLivery, hide: bool, community: str, overrides: dict | None = None) -> str:
    """Hide: move the livery into <aircraft folder>/_hidden, which MSFS never loads.
    Show: move it back to SimObjects. Both are a quick move on the same drive, nothing is copied.
    A livery from another package is moved into its aircraft's own folder on the way."""
    if hide == liv.hidden:
        return f"{liv.name} is already {'hidden' if hide else 'shown'}."
    if keeps_together(liv.package, liv.package_dir):
        pkg_dir = liv.package_dir    # stays in PMDG's / Fenix's own pack, so their tool still finds it
    else:
        pkg_dir = os.path.join(os.path.dirname(liv.package_dir), aircraft_package_name(liv.aircraft))
    if hide:
        dest = os.path.join(pkg_dir, HIDDEN_DIR, os.path.basename(liv.path))
    else:
        folder = resolve_folder(liv.aircraft, community, overrides)[0]
        # back into the liveries/<vendor> folder it came from when that's clear (e.g. a pack's "simpixel")
        vendors = [os.path.basename(d) for d in _subdirs(os.path.join(pkg_dir, "SimObjects", "Airplanes", folder, "liveries"))]
        vendor = vendors[0] if len(vendors) == 1 else AIRCRAFT[liv.aircraft]["vendor"]
        dest = os.path.join(pkg_dir, "SimObjects", "Airplanes", folder, "liveries", vendor,
                            os.path.basename(liv.path))
    dest = _free_path(dest)
    try:
        os.makedirs(lp(os.path.dirname(dest)), exist_ok=True)
        if not keeps_together(liv.package, liv.package_dir):
            write_manifest(pkg_dir, package_title(liv.aircraft))
        shutil.move(lp(liv.path), lp(dest))
    except OSError as e:
        raise OSError(f"{e} - close MSFS and try again") from e
    same_pkg = os.path.normcase(os.path.abspath(pkg_dir)) == os.path.normcase(os.path.abspath(liv.package_dir))
    if same_pkg:
        parent = os.path.dirname(liv.path)   # drop the folders the livery left empty
        while os.path.normcase(os.path.abspath(parent)) != os.path.normcase(os.path.abspath(pkg_dir)):
            try:
                os.rmdir(lp(parent))
            except OSError:
                break
            parent = os.path.dirname(parent)
    else:
        _tidy_package(liv, "")   # leave the old package tidy (or remove it if now empty)
    write_layout(pkg_dir)
    # the object now points at where the livery went, so the move can be undone with it
    liv.path, liv.package_dir, liv.package, liv.hidden = dest, pkg_dir, os.path.basename(pkg_dir), hide
    return f"Hidden from the sim: {liv.name}" if hide else f"Back in the sim: {liv.name}"


# --------------------------------------------------------------------------
# Housekeeping
# --------------------------------------------------------------------------

def cleanup_stale_temp() -> None:
    """Remove temp folders left behind by an install that was interrupted."""
    base = tempfile.gettempdir()
    try:
        for d in os.scandir(base):
            if d.is_dir() and d.name.startswith(("msfslm_", "pmdglm_")) and time.time() - d.stat().st_mtime > 3600:
                shutil.rmtree(d.path, ignore_errors=True)
    except OSError:
        pass


def enable_long_paths() -> bool:
    """Ask Windows (with an admin prompt) to allow paths longer than 260 characters."""
    if not IS_WINDOWS:
        return False
    import ctypes
    cmd = r'/c reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f'
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd, None, 0)
    return rc > 32
