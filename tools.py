"""
MSFS Addon Manager - ModelLib / MaterialLibs conflict fixer (no UI).

Two scenery add-ons that ship a file (modelLib.bgl) or folder (MaterialLibs/...) with the same
name at the same place clash: MSFS loads only one, so the other add-on loses objects or
materials. The fixer gives each copy a unique name and updates the add-on's layout.json.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field

import core
from core import lp


# --------------------------------------------------------------------------
# ModelLib / MaterialLibs conflict fixers
# --------------------------------------------------------------------------

@dataclass
class Conflict:
    addon_key: str
    addon: str
    addon_path: str
    rel: str            # path inside the add-on, e.g. scenery/global/scenery/modelLib.bgl
    shared_with: list[str] = field(default_factory=list)
    blocked: str = ""   # why it can't be renamed


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:40] or "addon"


def scan_conflicts(addons: list[core.Addon], target: str, folder_mode: bool) -> list[Conflict]:
    """Find add-ons that have the same file (or folder) at the same place - MSFS loads only one of
    them, so the other add-on's objects or materials go missing."""
    target_l = target.lower()
    hits: dict[str, list[tuple[core.Addon, str]]] = {}
    for a in addons:
        for dirpath, dirnames, files in os.walk(lp(a.path)):
            names = dirnames if folder_mode else files
            for n in names:
                if n.lower() == target_l:
                    rel = os.path.relpath(os.path.join(dirpath, n), lp(a.path)).replace("\\", "/")
                    hits.setdefault(rel.lower(), []).append((a, rel))
            if folder_mode:
                dirnames[:] = [d for d in dirnames if d.lower() != target_l]
    out = []
    for _relkey, users in hits.items():
        if len(users) < 2:
            continue
        for a, rel in users:
            c = Conflict(a.key, a.display, a.path, rel, [u.display for u, _ in users if u is not a])
            if not folder_mode and os.path.exists(os.path.join(os.path.dirname(os.path.join(a.path, rel)),
                                                               "bglindex.out")):
                c.blocked = "bglindex.out present - can't rename safely"
            out.append(c)
    out.sort(key=lambda c: (c.rel.lower(), c.addon.lower()))
    return out


def fix_conflicts(items: list[Conflict], folder_mode: bool, backup: bool = True) -> list[str]:
    """Give each add-on's copy a unique name and update its layout.json. Returns a log."""
    log = []
    for c in items:
        if c.blocked:
            log.append(f"SKIP  {c.addon}: {c.blocked}")
            continue
        full = os.path.join(c.addon_path, c.rel)
        d, n = os.path.split(full)
        stem, ext = os.path.splitext(n) if not folder_mode else (n, "")
        new_name = f"{stem}_{_slug(os.path.basename(c.addon_path))}{ext}"
        new_full = os.path.join(d, new_name)
        new_rel = os.path.relpath(new_full, c.addon_path).replace("\\", "/")
        layout = os.path.join(c.addon_path, "layout.json")
        try:
            if backup and os.path.exists(layout):
                shutil.copy2(lp(layout), lp(layout) + time.strftime(".%Y%m%d-%H%M%S.bak"))
            os.rename(lp(full), lp(new_full))
        except OSError as e:
            log.append(f"FAIL  {c.addon}: {e} (nothing changed)")
            continue
        try:
            with open(lp(layout), "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            old_l = c.rel.lower()
            for entry in data.get("content", []):
                p = entry.get("path", "")
                if folder_mode and (p.lower() + "/").startswith(old_l + "/"):
                    entry["path"] = new_rel + p[len(c.rel):]
                elif not folder_mode and p.lower() == old_l:
                    entry["path"] = new_rel
            with open(lp(layout), "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            log.append(f"OK    {c.addon}: {c.rel} → {new_rel}")
        except (OSError, ValueError) as e:
            log.append(f"WARN  {c.addon}: renamed, but layout.json couldn't be updated ({e}) - "
                       f"use Regenerate layout.json on it")
    try:
        d = os.path.join(core.app_data_dir(), "Logs")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, time.strftime("fixer %Y-%m-%d %H-%M-%S.txt")), "w", encoding="utf-8") as f:
            f.write("\n".join(log))
    except OSError:
        pass
    return log


