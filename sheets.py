"""
MSFS Addon Manager - dialogs (glass sheets drawn over the dimmed window).
"""

from __future__ import annotations

import math
import os
import threading
import tkinter as tk
import time
from tkinter import filedialog

from PIL import ImageDraw, ImageTk

import core
import livery_core as lcore
from kit import (ACCENT, BLUE_TEXT, GREEN, ORANGE, TEXT, TEXT2, TEXT3, Button, Toggle, hex_rgb,
                 open_in_explorer, rgb_hex, rounded, round_thumb)
from kit import Popover, Progress, icon
from kit import Sheet as _BaseSheet


class Sheet(_BaseSheet):
    """Glass sheet + a few helpers used by every dialog here."""

    def chips(self, x, y, w, items, chosen, on_click, max_lines=3, tag=None, colors=None, on_style="chip_on"):
        """Wrapping row of on/off chips. Returns the height used."""
        k = self.kit
        font = k.font(12.5, kind="semibold")
        cx, cy, lines = x, y, 1
        tags = (self.tag,) + ((tag,) if tag else ())
        for it in items:
            w_ = int(font.measure(it) / k.scale) + 26
            if cx + w_ > x + w and cx > x:
                lines += 1
                if lines > max_lines:
                    break
                cx, cy = x, cy + 34
            b = Button(k, self.X(cx), self.Y(cy), w_, 28, it, on_style if it in chosen else "glass", radius=8,
                       font=font, command=lambda i=it: on_click(i), tags=tags)
            if colors and it in colors and it in chosen:
                self.c.itemconfigure(b.text_item, fill=colors[it])
            cx += w_ + 6
        return cy - y + 30

    def section(self, x, y, title):
        self.text(x, y, title.upper(), 10.5, TEXT3, weight="bold")


class ListArea:
    """Scrollable rows inside a sheet. draw(i, x, y, tags) draws row i at sheet coords."""

    def __init__(self, sheet: Sheet, x, y, w, h, row_h, count, draw):
        self.sh, self.x, self.y, self.w, self.h = sheet, x, y, w, h
        self.row_h, self.count, self.draw = row_h, count, draw
        self.off = 0
        self.tag = sheet.kit.tag("list")
        sheet.group(x, y, w, h)
        self.render()

    def render(self):
        sh = self.sh
        sh.c.delete(self.tag)
        tags = (self.tag,)
        first = int(self.off // self.row_h)
        n_vis = int(self.h // self.row_h) + 1
        for i in range(first, min(self.count, first + n_vis)):
            ry = self.y + 4 + i * self.row_h - self.off
            if ry < self.y or ry + self.row_h > self.y + self.h + 1:
                continue
            self.draw(i, self.x, ry, tags)
        if self.count * self.row_h > self.h:
            frac = self.h / (self.count * self.row_h + 8)
            bar_h = max(24, self.h * frac)
            pos = self.off / max(1, self.count * self.row_h + 8 - self.h) * (self.h - bar_h)
            sh.c.create_line(sh.X(self.x + self.w - 6), sh.Y(self.y + 4 + pos), sh.X(self.x + self.w - 6),
                             sh.Y(self.y + pos + bar_h - 4), fill="#6A6A72", width=sh.kit.s(3), capstyle="round",
                             tags=(*(sh.T() if hasattr(sh, "T") else (sh.tag,)), self.tag))

    def wheel(self, delta):
        step = self.row_h * (delta / 120 if abs(delta) >= 120 else delta / 40)
        self.off = max(0, min(self.off + step, max(0, self.count * self.row_h + 8 - self.h)))
        self.render()

    def set_count(self, n):
        self.count = n
        self.off = min(self.off, max(0, n * self.row_h + 8 - self.h))
        self.render()


# ======================================================================
# Small dialogs
# ======================================================================

class PromptSheet(Sheet):
    def __init__(self, app, title, message, ok_text, on_ok, text="", placeholder="", allow_empty=False):
        h = 26 + 30 + app._text_h(message, 13) + 18 + 36 + 26 + 34 + 24
        super().__init__(app, 460, h)
        self.on_ok, self.allow_empty = on_ok, allow_empty
        self.text(28, 26, title, 17, kind="semibold")
        self.text(28, 56, message, 13, TEXT2, width=404)
        ey = 56 + app._text_h(message, 13) + 16
        self.e = self.entry(28, ey, 404, 36, text=text, placeholder=placeholder)
        self.e.entry.focus_set()
        self.e.entry.select_range(0, "end")
        self.e.entry.bind("<Return>", lambda e: self.ok())
        self.button(460 - 28 - 110, h - 58, 110, 34, ok_text, "primary", command=self.ok)
        self.button(460 - 28 - 110 - 10 - 96, h - 58, 96, 34, "Cancel", "glass", command=self.close)

    def ok(self):
        v = self.e.get().strip()
        if not v and not self.allow_empty:
            return
        if any(ch in v for ch in '\\/:*?"<>|'):
            self.app.set_status('Names can\'t contain \\ / : * ? " < > |')
            return
        self.close()
        self.on_ok(v)


class ColorSheet(Sheet):
    def __init__(self, app, folder):
        super().__init__(app, 420, 210)
        self.folder = folder
        self.text(28, 26, "Folder Colour", 17, kind="semibold")
        self.text(28, 54, os.path.basename(folder.rstrip(os.sep)) or folder, 13, TEXT2)
        s = self.kit.s
        for i, col in enumerate(core.TAG_COLORS):
            x = 28 + i * 36
            img = self.kit.photo(("swatch", col), lambda c=col: rounded(s(28), s(28), s(14), (*hex_rgb(c), 255),
                                                                       (255, 255, 255, 90)))
            it = self.c.create_image(self.X(x), self.Y(90), anchor="nw", image=img, tags=(self.tag,))
            self.c.tag_bind(it, "<Button-1>", lambda e, c=col: self.pick(c))
        self.button(28, 210 - 58, 120, 34, "No Colour", "plain", command=lambda: self.pick(None))
        self.button(420 - 28 - 96, 210 - 58, 96, 34, "Close", "glass", command=self.close)

    def pick(self, col):
        if col:
            self.app.cfg["folder_colors"][self.folder] = col
        else:
            self.app.cfg["folder_colors"].pop(self.folder, None)
        self.app.save()
        self.close()
        self.app.rebuild(keep_scroll=True)


class FolderPickSheet(Sheet):
    """Pick a folder in the library (to move an add-on into)."""

    def __init__(self, app, title, on_pick, exclude_inside=None, note=None):
        H = min(560, int(app.size()[1] / app.kit.scale) - 60)
        super().__init__(app, 520, H)
        self.on_pick = on_pick
        self.text(28, 24, title, 17, kind="semibold", width=420)
        self.button(520 - 28 - 30, 20, 30, 30, "", "plain", icon_name="close", command=self.close)
        top = 60
        if note:
            self.text(28, 56, note, 12, TEXT2, width=464)
            top = 62 + app._text_h(note, 12, width=464)
        roots = app.roots()
        self.rows = []
        for f in app.folders:
            if exclude_inside and core.under(f, exclude_inside):
                continue
            if any(core.under(f, d) for d in app.lm_dirs):
                continue
            root = next((r for r in roots if core.under(f, r)), None)
            if not root:
                continue
            rel = os.path.relpath(f, root)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            label = (app.cfg["root_captions"].get(f) or os.path.basename(f.rstrip("\\/")) or f) if depth == 0 \
                else os.path.basename(f)
            self.rows.append((f, label, depth))
        self.area = ListArea(self, 28, top + 8, 464, H - top - 8 - 78, 34, len(self.rows), self._row)
        self.button(28, H - 58, 150, 34, "New Folder…", "glass", command=self.new_folder)
        self.button(520 - 28 - 96, H - 58, 96, 34, "Cancel", "glass", command=self.close)

    def _row(self, i, x, y, tags):
        f, label, depth = self.rows[i]
        ind = min(depth, 6) * 16
        Button(self.kit, self.X(x + 6 + ind), self.Y(y), 464 - 20 - ind, 30, label, "row", icon_name="folder",
               icon_size=14, align="left", radius=8, font=self.kit.font(13, kind="semibold" if depth == 0 else "text"),
               command=lambda p=f: (self.close(), self.on_pick(p)), tags=(self.tag,) + tags)

    def on_wheel(self, d):
        self.area.wheel(d)

    def new_folder(self):
        base = self.app.cfg["library_roots"][0] if self.app.cfg["library_roots"] else None
        if not base:
            return
        d = filedialog.askdirectory(parent=self.app.root, title="Create or choose a folder in your library",
                                    initialdir=base)
        if not d:
            return
        if not any(core.under(d, r) for r in self.app.roots()):
            self.app.alert("Outside your library", "Choose a folder inside one of your library folders.")
            return
        self.close()
        self.on_pick(os.path.normpath(d))


# ======================================================================
# Install add-ons (drag & drop outside Livery Manager, or ⋯ → Install Add-ons…)
# ======================================================================
def _cleanup_unpacked_later(app):
    """Unpacked .7z / .rar folders go once no install window is open any more."""
    def go():
        if not any(isinstance(sh, (InstallSheet, AddonInstallSheet)) for sh in app.sheets):
            import archives  # noqa: PLC0415
            threading.Thread(target=archives.cleanup, daemon=True).start()
    app.root.after(200, go)


class AddonInstallSheet(Sheet):
    """Add-ons found in dropped zips / folders go into a library folder you pick."""
    W = 640
    R = 46

    def __init__(self, app, initial=None):
        self.H = min(600, int(app.size()[1] / app.kit.scale) - 40)
        super().__init__(app, self.W, self.H, closable=True)
        self.found: list = []
        self.busy = False
        self.add_to_comm = bool(app.cfg.get("install_add_to_community", False))
        v = app.view
        self.dest = v[len("folder:"):] if v.startswith("folder:") and v[len("folder:"):] in app.folders else (
            app.cfg.get("addon_install_dir") if app.cfg.get("addon_install_dir") in app.folders else None)
        if self.dest and not self._dest_ok(self.dest):
            self.dest = None
        self.text(28, 24, "Install Add-ons", 20, kind="semibold")
        self.text(28, 56, "Zip, 7z or rar files, or folders, with a manifest.json - put into a folder of your library.", 13,
                  TEXT2, width=self.W - 56)
        self.button(self.W - 28 - 30, 22, 30, 30, "", "plain", icon_name="close", command=self.try_close)
        self.dyn = self.kit.tag("dyn")
        self._draw()
        if initial:
            self.add(initial)

    def T(self):
        return (self.tag, self.dyn)

    # ---- drawing
    def _draw(self):
        self.c.delete(self.dyn)
        W, H, k = self.W, self.H, self.kit
        top = 92
        list_h = H - top - 12 - 44 - 2 * 54 - 16 - 70
        if not self.found:
            self.group(28, top, W - 56, list_h)
            self._t(W / 2, top + list_h / 2 - 12, "Drop add-on archives or folders here", 15, TEXT2, anchor="center",
                    kind="semibold")
            self._t(W / 2, top + list_h / 2 + 14, "or use Add Files… / Add Folder… below", 12, TEXT3, anchor="center")
        else:
            rows_fit = max(1, int((list_h - 8) // self.R))
            list_h = min(len(self.found), rows_fit) * self.R + 8 if len(self.found) <= rows_fit else list_h
            self.area = ListArea(self, 28, top, W - 56, list_h, self.R, len(self.found), self._row)
        by = top + list_h + 12
        for x, w, label, cmd, st in ((28, 112, "Add Files…", self.browse_zips, "glass"),
                                     (148, 124, "Add Folder…", self.browse_folder, "glass")):
            Button(k, self.X(x), self.Y(by), w, 32, label, st, radius=9, font=k.font(12.5, kind="semibold"),
                   command=cmd, tags=self.T())
        if self.found:
            Button(k, self.X(W - 28 - 80), self.Y(by), 80, 32, "Clear", "plain", radius=9,
                   font=k.font(12.5, kind="semibold"), command=self.clear, tags=self.T())
        gy = by + 44
        self._group(28, gy, W - 56, 2 * 54)
        self._t(44, gy + 9, "Install to", 13, TEXT, kind="semibold")
        label = self._dest_label()
        self._t(44, gy + 29, k.truncate(label, k.font(11.5), k.s(W - 88 - 130)), 11.5,
                TEXT3 if self.dest else rgb_hex(ORANGE))
        Button(k, self.X(W - 44 - 116), self.Y(gy + 11), 116, 30, "Choose…", "glass", radius=9,
               font=k.font(12.5, kind="semibold"), command=self.choose_dest, tags=self.T())
        self.c.create_line(self.X(44), self.Y(gy + 54), self.X(W - 44), self.Y(gy + 54), fill="#45454A",
                           tags=self.T())
        self._t(44, gy + 54 + 9, "Add to Community after installing", 13, TEXT, kind="semibold")
        self._t(44, gy + 54 + 29, "Off: they're installed but stay out of the sim until you add them", 11.5, TEXT3)
        Toggle(k, self.X(W - 44 - 46), self.Y(gy + 54 + 13), self.add_to_comm, self._set_comm, tags=self.T())
        self.status = self._t(28, H - 50, self._summary(), 12, TEXT2)
        Button(k, self.X(W - 28 - 140), self.Y(H - 58), 140, 36, "Installing…" if self.busy else "Install",
               "primary", radius=10, font=k.font(13, kind="semibold"), command=self.start, tags=self.T())

    def _t(self, x, y, t, size, color, anchor="nw", kind="text"):
        return self.c.create_text(self.X(x), self.Y(y), anchor=anchor, text=t, fill=color,
                                  font=self.kit.font(size, kind=kind), tags=self.T())

    def _group(self, x, y, w, h):
        s = self.kit.s
        img = self.kit.photo(("grp", w, h), lambda: rounded(s(w), s(h), s(12), (255, 255, 255, 14),
                                                          (255, 255, 255, 22), sheen=False))
        self.c.create_image(self.X(x), self.Y(y), anchor="nw", image=img, tags=self.T())

    def group(self, x, y, w, h):
        self._group(x, y, w, h)

    def _row(self, i, x, y, tags):
        f = self.found[i]
        k, W = self.kit, self.W
        have = self._existing(f)
        if i:
            self.c.create_line(self.X(44), self.Y(y - 2), self.X(W - 44), self.Y(y - 2), fill="#45454A",
                               tags=self.T() + tags)
        f1, f2 = k.font(13, kind="semibold"), k.font(11)
        self.c.create_text(self.X(44), self.Y(y + 6), anchor="nw", fill=TEXT, font=f1, tags=self.T() + tags,
                           text=k.truncate(f.title, f1, k.s(W - 88 - 110)))
        sub = f"{f.name}  ·  {f.ctype}  ·  {core.human_size(f.size)}" + ("  ·  already installed" if have else "")
        self.c.create_text(self.X(44), self.Y(y + 25), anchor="nw", fill=rgb_hex(ORANGE) if have else TEXT3, font=f2,
                           tags=self.T() + tags, text=k.truncate(sub, f2, k.s(W - 88 - 110)))
        Button(k, self.X(W - 44 - 90), self.Y(y + 8), 90, 30, "Remove", "plain", radius=9,
               font=k.font(12, kind="semibold"), command=lambda n=i: self.remove(n), tags=self.T() + tags)

    def _dest_label(self):
        if not self.dest:
            return "Choose a folder of your library" if self.app.roots() else \
                "No library folder yet - add one in Settings → Library"
        root = next((r for r in self.app.roots() if core.under(self.dest, r)), None)
        if root:
            cap = self.app.cfg["root_captions"].get(root) or os.path.basename(root.rstrip("\\/")) or root
            rel = os.path.relpath(self.dest, root)
            return cap + ("" if rel == "." else " › " + rel.replace(os.sep, " › ")) + "   ·   " + \
                self.dest.replace("\\", "/")
        return self.dest.replace("\\", "/")

    def _summary(self):
        if not self.found:
            return ""
        n = len(self.found)
        size = core.human_size(sum(f.size for f in self.found))
        dup = sum(1 for f in self.found if self._existing(f))
        return f"{n} add-on{'s' if n != 1 else ''} · {size}" + (f" · {dup} already installed" if dup else "")

    def _existing(self, f):
        return self.app.by_key.get(f.name.lower())

    def on_wheel(self, d):
        if getattr(self, "area", None) is not None and self.found:
            self.area.wheel(d)

    # ---- choosing
    def _dest_ok(self, p):
        """A library folder, and not one of the livery install folders (those hold only livery packages)."""
        return (any(core.under(p, r) for r in self.app.roots())
                and not any(core.under(p, d) for d in self.app.lm_dirs))

    def _set_comm(self, on):
        self.add_to_comm = bool(on)
        self.app.cfg["install_add_to_community"] = self.add_to_comm
        self.app.save()

    def choose_dest(self, then=None):
        if self.busy:
            return
        if not self.app.roots():
            self.app.alert("No library folder", "Add the folder that holds your add-ons in Settings → Library first.")
            return

        def pick(p):
            self.dest = p
            self.app.cfg["addon_install_dir"] = p
            self.app.save()
            self._draw()
            if then:
                then()
        FolderPickSheet(self.app, "Install the add-ons into…", pick,
                        note="Pick a folder of your library (or make a new one).")

    def add(self, paths):
        if self.busy or not paths:
            return
        self.set_status("Looking for add-ons… (big .7z / .rar files take a moment to unpack)")
        errors: dict = {}

        def done(res):
            if isinstance(res, Exception):
                self.set_status(f"Couldn't read that: {res}")
                return
            found, empty = res
            self.set_status("")
            have = {f.name.lower() for f in self.found}
            self.found += [f for f in found if f.name.lower() not in have]
            self._draw()
            problems = [errors[e] for e in empty if e in errors]
            plain = [e for e in empty if e not in errors]
            lines = list(problems)
            if plain:
                names = ", ".join(os.path.basename(e.rstrip("\\/")) for e in plain[:3]) + \
                    (f" and {len(plain) - 3} more" if len(plain) > 3 else "")
                lines.append(f"{names}: no folder with a manifest.json in it. Liveries go in the Livery Manager "
                             "section (drop them there).")
            if lines:
                self.app.alert("Couldn't read that" if problems and not plain else "No add-on found",
                               "\n\n".join(lines[:6]))
        self.app.bg(lambda: core.find_addons(paths, errors), done)

    def remove(self, i):
        if not self.busy and 0 <= i < len(self.found):
            del self.found[i]
            self._draw()

    def clear(self):
        if not self.busy:
            self.found = []
            self._draw()

    def browse_zips(self):
        f = filedialog.askopenfilenames(parent=self.app.root, title="Select add-on archives",
                                        filetypes=[("Archives", "*.zip *.7z *.rar"), ("All files", "*.*")])
        if f:
            self.add(list(f))

    def browse_folder(self):
        d = filedialog.askdirectory(parent=self.app.root, title="Select an add-on folder")
        if d:
            self.add([os.path.normpath(d)])

    def set_status(self, t):
        try:
            self.c.itemconfigure(self.status, text=t)
        except (tk.TclError, AttributeError):
            pass

    def try_close(self):
        if self.busy:
            self.set_status("Installing… please wait for it to finish.")
            return
        self.close()

    def close(self):
        super().close()
        _cleanup_unpacked_later(self.app)

    # ---- installing
    def start(self):
        if self.busy:
            return
        if not self.found:
            self.set_status("Add some add-ons first.")
            return
        if not self.dest or not os.path.isdir(self.dest) or not self._dest_ok(self.dest):
            self.dest = None
            self.choose_dest(then=self.start)
            return
        dupes = [f for f in self.found if self._existing(f)]
        if dupes:
            shown = "\n".join(f"•  {f.title}" for f in dupes[:6]) + (f"\n…and {len(dupes) - 6} more"
                                                                    if len(dupes) > 6 else "")
            self.app.confirm(f"{'This add-on is' if len(dupes) == 1 else f'{len(dupes)} add-ons are'} already "
                             "installed", shown + "\n\nReplace swaps the installed copy for this one (and puts it in "
                             "the folder you picked). Skip leaves them as they are; the rest still installs.",
                             "Replace", lambda: self._run(replace=True), cancel_text="Skip",
                             on_cancel=lambda: self._run(replace=False))
            return
        self._run(replace=False)

    def _run(self, replace):
        app, cfg = self.app, self.app.cfg
        todo, skipped, relink = [], [], set()
        real_in_comm = {i.name.lower() for i in app.community if i.kind == "folder"}
        for f in self.found:
            old = self._existing(f)
            if f.name.lower() in real_in_comm and not old:
                skipped.append(f"{f.title} - already in Community as a folder (move it into your library first)")
            elif old and not replace:
                skipped.append(f"{f.title} - already installed (skipped)")
            else:
                todo.append((f, old))
        if not todo:
            self._finish([], skipped, [], set())
            return
        self.busy = True
        self._draw()
        total = max(1, sum(f.size for f, _ in todo))
        dest = self.dest
        community = cfg.get("community_path") or ""

        def work():
            done_bytes, installed, errors = 0, [], []
            for f, old in todo:
                try:
                    base, last = done_bytes, [-1]

                    def prog(b, base=base, f=f, last=last):
                        pct = int((base + b) * 100 / total)
                        if pct != last[0]:                   # one screen update per percent, not per chunk
                            last[0] = pct
                            app.ui(lambda: self.set_status(f"Installing {f.title}…  {pct}%"))
                    if old is not None:                      # Replace (the old copy comes back if this fails)
                        if core.replace_addon(cfg, old, f, dest, community, prog):
                            relink.add(old.key)
                    else:
                        core.install_addon(f, dest, prog)
                    installed.append(f)
                except OSError as e:
                    errors.append(f"{f.title}: {e}")
                done_bytes += f.size
            return installed, errors

        def done(res):
            self.busy = False
            if isinstance(res, Exception):
                res = ([], [str(res)])
            installed, errors = res
            self._finish(installed, skipped, errors, relink)
        app.bg(work, done)

    def _finish(self, installed, skipped, errors, relink):
        app = self.app
        keys = {f.name.lower() for f in installed}
        want = (keys if self.add_to_comm else set()) | (relink & keys)
        lines = []
        if installed:
            lines.append(f"Installed {len(installed)} add-on{'s' if len(installed) != 1 else ''} into "
                         f"{self._dest_label().split('   ·   ')[0]}.")
        lines += [f"Skipped: {x}" for x in skipped]
        lines += [f"Couldn't install {x}" for x in errors]
        msg = "\n".join(lines) or "Nothing was installed."
        self.close()

        def after():
            if want:
                ready = {k_ for k_ in want if k_ in app.by_key}
                if ready:
                    app.change(ready, set(), explicit=ready, record=False)
            app.alert("Add-ons installed" if installed and not errors else "Install finished", msg)
        app.refresh(full=True, after=after)


# ======================================================================
# Welcome
# ======================================================================

class WelcomeSheet(Sheet):
    """First-launch setup: seven short steps, each one changeable later in Settings."""
    W, H = 620, 560
    STEPS = ["MSFS 2024", "Add-ons", "Community", "Liveries", "Launch", "Safety", "Done"]
    BACKUPS = [(0, "Off"), (1, "Daily"), (7, "Weekly"), (30, "Monthly")]

    def __init__(self, app):
        super().__init__(app, self.W, self.H, closable=False)
        c = app.cfg
        self.body = self.kit.tag("body")
        self.v = {k: c.get(k) for k in ("sim_version", "community_path", "sidebar_mode", "install_path",
                                        "separate_install_folders", "launch_target", "launch_exe", "fast_launch",
                                        "ask_preset_on_launch", "close_after_launch", "warn_sim_running",
                                        "backup_days", "backup_dir", "check_updates")}
        self.v["install_paths"] = dict(c.get("install_paths") or {})
        self.v["library_roots"] = list(c.get("library_roots") or [])
        if not self.v["community_path"]:
            path, found = core.detect_community("")
            if path:
                self.v.update(community_path=path, sim_version=found)
        self.v["sim_version"] = self.v["sim_version"] or "MS_STORE"
        self.imported = bool(c.get("install_path") or c.get("separate_install_folders"))
        self.moving = False
        self.moved_note = ""
        self.step = 0
        self._draw()

    # ---- helpers (everything drawn per step carries self.body)
    def T(self):
        return (self.tag, self.body)

    def txt(self, x, y, t, size=13, color=TEXT, **kw):
        kw.setdefault("anchor", "nw")
        return self.c.create_text(self.X(x), self.Y(y), text=t, fill=color, font=self.kit.font(
            size, kind=kw.pop("kind", "text")), width=self.kit.s(kw.pop("width")) if "width" in kw else 0,
            tags=self.T(), **kw)

    def btn(self, x, y, w, label, cmd, style="glass", h=32, **kw):
        return Button(self.kit, self.X(x), self.Y(y), w, h, label, style, command=cmd, radius=9,
                      font=self.kit.font(12.5, kind="semibold"), tags=self.T(), **kw)

    def grp(self, x, y, w, h):
        s = self.kit.s
        img = self.kit.photo(("grp", w, h), lambda: rounded(s(w), s(h), s(12), (255, 255, 255, 14),
                                                          (255, 255, 255, 22), sheen=False))
        self.c.create_image(self.X(x), self.Y(y), anchor="nw", image=img, tags=self.T())

    def line(self, y):
        self.c.create_line(self.X(44), self.Y(y), self.X(self.W - 44), self.Y(y), fill="#45454A", tags=self.T())

    def seg(self, x, y, w, opts, cur, pick):
        s = self.kit.s
        img = self.kit.photo(("seg", w, 34), lambda: rounded(s(w), s(34), s(9), (255, 255, 255, 16),
                                                             (255, 255, 255, 26)))
        self.c.create_image(self.X(x), self.Y(y), anchor="nw", image=img, tags=self.T())
        cw = (w - 8) / len(opts)
        for i, (val, label) in enumerate(opts):
            Button(self.kit, self.X(x + 4 + i * cw), self.Y(y + 4), cw, 26, label, "chip_on" if cur == val else "chip",
                   radius=7, font=self.kit.font(12.5, kind="semibold"), command=lambda vv=val: pick(vv),
                   tags=self.T())

    def switch(self, y, key, label, detail=""):
        W = self.W
        self.txt(44, y + 2, label, 13, kind="semibold")
        if detail:
            self.txt(44, y + 22, detail, 11.5, TEXT3, width=W - 88 - 70)
        Toggle(self.kit, self.X(W - 44 - 46), self.Y(y), bool(self.v.get(key)),
               lambda val: self.v.__setitem__(key, val), tags=self.T())

    def path_row(self, y, label, path, change, reset=None, empty="Not set"):
        """A labelled path with Change… (and Reset) - inside a group box."""
        W = self.W
        self.txt(44, y + 9, label, 13, kind="semibold")
        shown = path.replace("\\", "/") if path else empty
        font, width = self.kit.font(11.5), self.kit.s(W - 88 - (180 if reset else 110))
        if font.measure(shown) > width:
            while shown and font.measure("…" + shown) > width:
                shown = shown[1:]
            shown = "…" + shown
        self.txt(44, y + 29, shown, 11.5, TEXT3 if path else rgb_hex(ORANGE))
        self.btn(W - 44 - 96, y + 11, 96, "Change…", change, h=30)
        if reset:
            self.btn(W - 44 - 96 - 8 - 64, y + 11, 64, "Reset", reset, "plain", h=30)

    def set(self, key, val):
        self.v[key] = val
        self._draw()

    def ask_dir(self, title, initial=None):
        d = filedialog.askdirectory(parent=self.app.root, title=title, initialdir=initial or None)
        return os.path.normpath(d) if d else None

    # ---- frame
    def _draw(self):
        self.c.delete(self.body)
        W, H, k, s = self.W, self.H, self.kit, self.kit.s
        n = len(self.STEPS)
        # progress dots
        for i in range(n):
            col = ACCENT if i == self.step else ((120, 120, 130) if i < self.step else (70, 70, 76))
            d = k.photo(("sdot", col, i == self.step), lambda col=col, cur=(i == self.step): rounded(
                s(22 if cur else 8), s(8), s(4), (*col, 255)))
            self.c.create_image(self.X(28 + i * 16 + (0 if i <= self.step else 14)), self.Y(30), anchor="w", image=d,
                                tags=self.T())
        self.txt(W - 28, 24, f"Step {self.step + 1} of {n} · {self.STEPS[self.step]}", 11.5, TEXT3, anchor="ne")
        getattr(self, f"_s{self.step}")()
        # footer
        last = self.step == n - 1
        if self.step:
            self.btn(28, H - 58, 90, "Back", self._back, "plain", h=36)
        if 0 < self.step < n - 1:
            self.btn(W - 28 - 120 - 10 - 80, H - 58, 80, "Skip", self._next, "plain", h=36)
        self.btn(W - 28 - 120, H - 58, 120, "Finish" if last else "Next", self._finish if last else self._next,
                 "primary", h=36)

    def head(self, title, msg):
        self.txt(28, 58, title, 22, kind="semibold")
        self.txt(28, 92, msg, 12.5, TEXT2, width=self.W - 56)

    def _back(self):
        if not self.moving:
            self.step -= 1
            if self.step == 2 and not self._community_folders():
                self.step -= 1
            self._draw()

    def _next(self):
        if self.moving:
            return
        if self.step == 0 and not (self.v.get("community_path") and os.path.isdir(self.v["community_path"])):
            self.app.alert("Community folder needed", "Pick your MSFS 2024 Community folder to go on.")
            return
        if self.step == 1:
            self._commit()          # so Community can be checked and add-ons moved into the library
        self.step += 1
        if self.step == 2 and not self._community_folders():
            self.step += 1          # nothing real in Community - skip that step
        self._draw()

    def _commit(self):
        cfg = self.app.cfg
        for k_, val in self.v.items():
            cfg[k_] = val
        self.app.save()

    def _finish(self):
        if self.moving:
            return
        self._commit()
        if self.v.get("backup_days") and self.v.get("backup_dir"):
            os.makedirs(self.v["backup_dir"], exist_ok=True)
        self.app.cfg["setup_done"] = True
        self.app.save()
        self.close()
        self.app.refresh(full=True, keep_scroll=False)

    # ---- 1  MSFS 2024 + Community
    def _s0(self):
        W = self.W
        self.head("Welcome to MSFS Addon Manager", "Let's set it up - it takes a minute, and everything can be "
                  "changed later in Settings. First: which MSFS 2024 do you have?")
        self.seg(28, 140, W - 56, [("MS_STORE", "Microsoft Store / Xbox"), ("STEAM", "Steam"),
                                   ("CUSTOM", "Somewhere else")], self.v["sim_version"], self._pick_version)
        self.grp(28, 192, W - 56, 58)
        self.path_row(192, "Community folder", self.v.get("community_path"), self._change_comm,
                      empty="Not found - click Change… to pick it")
        self.txt(28, 266, "Add-ons are switched on by linking them into this folder - nothing is copied.", 11.5, TEXT3,
                 width=W - 56)

    def _pick_version(self, val):
        self.v["sim_version"] = val
        if val != "CUSTOM":
            path, _ = core.detect_community(val)
            if path:
                self.v["community_path"] = path
        self._draw()

    def _change_comm(self):
        d = self.ask_dir("Select your MSFS 2024 Community folder", self.v.get("community_path"))
        if d:
            self.set("community_path", d)

    # ---- 2  add-ons folders + sidebar
    def _s1(self):
        W = self.W
        self.head("Where are your add-ons?", "Keep your add-ons in folders of your own (sub-folders are fine). "
                  "Adding one to Community links it there.")
        roots = self.v["library_roots"]
        rows = max(1, min(4, len(roots)))
        self.grp(28, 140, W - 56, rows * 46 + 8)
        if not roots:
            self.txt(44, 158, "No folder yet.", 12.5, TEXT3)
        for i, r in enumerate(roots[:4]):
            ry = 144 + i * 46
            if i:
                self.line(ry)
            name = os.path.basename(r.rstrip("\\/")) or r
            self.txt(44, ry + 6, self.kit.truncate(name, self.kit.font(13), self.kit.s(W - 88 - 110)), 13,
                     kind="semibold")
            self.txt(44, ry + 24, self.kit.truncate(r.replace("\\", "/"), self.kit.font(11), self.kit.s(W - 88 - 110)),
                     11, TEXT3)
            self.btn(W - 44 - 90, ry + 8, 90, "Remove", lambda rr=r: self._remove_root(rr), "plain", h=30)
        y = 140 + rows * 46 + 20
        self.btn(28, y, 150, "Add Folder…", self._add_root, "primary" if not roots else "glass")
        if len(roots) > 4:
            self.txt(190, y + 8, f"+ {len(roots) - 4} more", 12, TEXT3)
        y += 58
        self.txt(28, y, "SHOW ADD-ONS IN THE SIDEBAR BY", 10.5, TEXT3, kind="semibold")
        self.seg(28, y + 18, W - 56, [("folders", "Your folders"), ("types", "Type (Aircraft, Scenery…)")],
                 self.v.get("sidebar_mode") or "folders", lambda val: self.set("sidebar_mode", val))

    def _add_root(self):
        d = self.ask_dir("Choose a folder that holds your add-ons")
        if not d:
            return
        comm = self.v.get("community_path") or ""
        if comm and (core.under(d, comm) or core.under(comm, d)):
            self.app.alert("Not the Community folder", "Pick a separate folder - the manager links add-ons from it "
                           "into Community.")
            return
        if any(core.under(d, r) or core.under(r, d) for r in self.v["library_roots"]):
            self.app.alert("Already included", "That folder is inside (or contains) one you've added.")
            return
        self.v["library_roots"].append(d)
        self._draw()

    def _remove_root(self, r):
        self.v["library_roots"].remove(r)
        self._draw()

    # ---- 3  real folders in Community
    def _community_folders(self):
        comm = self.v.get("community_path")
        if not comm or not os.path.isdir(comm) or not self.v["library_roots"]:
            return []
        try:
            return [i for i in core.scan_community(comm, [], self.v["library_roots"]) if i.kind == "folder"]
        except OSError:
            return []

    def _s2(self):
        W = self.W
        items = self._community_folders()
        n = len(items)
        self.head("Add-ons already in Community", f"{n} add-on{'s are' if n != 1 else ' is'} sitting in Community as "
                  "real folders. Move them into your library so the app can switch them - they stay in the sim "
                  "(a link takes their place).")
        self.grp(28, 150, W - 56, min(5, n) * 30 + 12)
        for i, it in enumerate(items[:5]):
            self.txt(44, 158 + i * 30, self.kit.truncate(it.title or it.name, self.kit.font(12.5),
                                                         self.kit.s(W - 88)), 12.5)
        y = 150 + min(5, n) * 30 + 12 + 8
        if n > 5:
            self.txt(28, y, f"+ {n - 5} more", 12, TEXT3)
            y += 22
        roots = self.v["library_roots"]
        self.txt(28, y + 8, "Move them into", 12.5, TEXT2)
        self.dest = getattr(self, "dest", None) if getattr(self, "dest", None) in roots else roots[0]
        if len(roots) > 1:
            self.seg(140, y, W - 168, [(r, os.path.basename(r.rstrip("\\/")) or r) for r in roots[:3]], self.dest,
                     self._set_dest)
        else:
            self.txt(140, y + 8, self.kit.truncate(roots[0].replace("\\", "/"), self.kit.font(12.5),
                                                   self.kit.s(W - 168)), 12.5)
        y += 50
        if self.moved_note:
            self.txt(28, y, self.moved_note, 12.5, rgb_hex(GREEN), width=W - 56)
        else:
            self.btn(28, y, 220, "Moving…" if self.moving else f"Move {n} Into My Library", self._move_all, "primary")
            self.txt(260, y + 8, "Close MSFS first.", 11.5, TEXT3)

    def _set_dest(self, r):
        self.dest = r
        self._draw()

    def _move_all(self):
        if self.moving:
            return
        items, dest, cfg = self._community_folders(), self.dest, self.app.cfg
        self.moving = True
        self._draw()

        def work():
            done, errs = 0, []
            for it in items:
                try:
                    core.move_into_library(it, dest, cfg)
                    done += 1
                except Exception as e:  # noqa: BLE001
                    errs.append(f"{it.name}: {e}")
            return done, errs

        def finished(r):
            self.moving = False
            done, errs = r if isinstance(r, tuple) else (0, [str(r)])
            self.moved_note = f"Moved {done} add-on{'s' if done != 1 else ''} into your library - they stay in the sim."
            if errs:
                self.moved_note += f" {len(errs)} couldn't be moved (see Tools → Community Folder)."
            if self in self.app.sheets:
                self._draw()
        self.app.bg(work, finished)

    # ---- 4  liveries
    def _s3(self):
        W = self.W
        self.head("Liveries", "Where should liveries you install go? A folder outside Community is linked into it "
                  "automatically." + ("  Brought over from MSFS Livery Manager." if self.imported else ""))
        sep = bool(self.v.get("separate_install_folders"))
        mode = "separate" if sep else ("own" if self.v.get("install_path") else "community")
        self.seg(28, 140, W - 56, [("community", "Community folder"), ("own", "A folder of my own"),
                                   ("separate", "A folder per developer")], mode, self._liv_mode)
        rows = list(lcore.DEVELOPERS) if sep else ([None] if mode == "own" else [])
        if rows:
            self.grp(28, 190, W - 56, 58 * len(rows))
            for i, row in enumerate(rows):
                ry = 190 + i * 58
                if i:
                    self.line(ry)
                path = (self.v["install_paths"].get(row) if row else self.v.get("install_path")) or ""
                self.path_row(ry, f"{lcore.developer_name(row)} liveries" if row else "Install liveries to",
                              path, lambda r=row: self._liv_dir(r),
                              reset=(lambda r=row: self._liv_set(r, "")) if row else None,
                              empty="Community folder")
        else:
            self.txt(28, 196, "Liveries go straight into Community. You can change this any time in Settings → "
                     "Liveries.", 12, TEXT3, width=W - 56)

    def _liv_mode(self, mode):
        if mode == "community":
            self.v.update(separate_install_folders=False, install_path="")
        elif mode == "own":
            self.v["separate_install_folders"] = False
            if not self.v.get("install_path"):
                self._liv_dir(None)
                return
        else:
            self.v["separate_install_folders"] = True
            if not self.v["install_paths"] and self.v.get("install_path"):
                self.v["install_paths"] = {d: self.v["install_path"] for d in lcore.DEVELOPERS}
        self._draw()

    def _liv_dir(self, row):
        d = self.ask_dir(f"Install {lcore.developer_name(row)} liveries to…" if row else "Install liveries to…")
        if d:
            self._liv_set(row, d)
        else:
            self._draw()

    def _liv_set(self, row, path):
        comm = self.v.get("community_path") or ""
        if path and comm and core.norm(path) == core.norm(comm):
            path = ""
        if row:
            p = dict(self.v["install_paths"])
            p.pop(row, None) if not path else p.__setitem__(row, path)
            self.v["install_paths"] = p
        else:
            self.v["install_path"] = path
        self._draw()

    # ---- 5  launch
    def _s4(self):
        W = self.W
        self.head("Launching MSFS", "The Launch MSFS button can start the sim for you - with a preset applied first "
                  "if you like.")
        self.seg(28, 140, W - 56, [("", "Same as my version"), ("STEAM", "Steam"), ("MS_STORE", "Microsoft Store"),
                                   ("CUSTOM", "My own program")], self.v.get("launch_target") or "",
                 lambda val: self.set("launch_target", val))
        y = 190
        if self.v.get("launch_target") == "CUSTOM":
            self.grp(28, y, W - 56, 58)
            self.path_row(y, "Program", self.v.get("launch_exe"), self._pick_exe)
            y += 72
        self.grp(28, y, W - 56, 3 * 54)
        rows = (("fast_launch", "Fast launch", "Skip the intro videos (-FastLaunch)"),
                ("ask_preset_on_launch", "Choose a preset before launch", "Shows the preset list when you click Launch"),
                ("close_after_launch", "Close Addon Manager after launch", ""))
        for i, (key, label, detail) in enumerate(rows):
            if i:
                self.line(y + i * 54)
            self.switch(y + i * 54 + 9, key, label, detail)

    def _pick_exe(self):
        f = filedialog.askopenfilename(parent=self.app.root, title="Choose the program that starts MSFS 2024",
                                       filetypes=[("Programs", "*.exe"), ("All files", "*.*")])
        if f:
            self.set("launch_exe", os.path.normpath(f))

    # ---- 6  safety
    def _s5(self):
        W = self.W
        self.head("Safety & updates", "A few things that keep your setup safe and current.")
        self.grp(28, 130, W - 56, 2 * 54)
        self.switch(139, "warn_sim_running", "Warn if MSFS is running",
                    "Switching add-ons while the sim runs can break your flight")
        self.line(184)
        self.switch(193, "check_updates", "Check for updates when the app starts",
                    "Offers new builds from GitHub - installed when you say so")
        self.txt(28, 256, "AUTOMATIC SETTINGS BACKUP", 10.5, TEXT3, kind="semibold")
        self.txt(28, 272, "Presets, tags, dependencies and folders - not the add-ons themselves.", 11.5, TEXT3)
        days = int(self.v.get("backup_days") or 0)
        self.seg(28, 294, W - 56, self.BACKUPS, days if days in dict(self.BACKUPS) else 7, self._set_backup)
        if days:
            if not self.v.get("backup_dir"):
                self.v["backup_dir"] = os.path.join(os.path.expanduser("~"), "Documents", "MSFS Addon Manager Backups")
            self.grp(28, 344, W - 56, 58)
            self.path_row(344, "Backup folder", self.v.get("backup_dir"), self._backup_dir)

    def _set_backup(self, days):
        self.set("backup_days", days)

    def _backup_dir(self):
        d = self.ask_dir("Choose a backup folder", self.v.get("backup_dir"))
        if d:
            self.set("backup_dir", d)

    # ---- 7  summary
    def _s6(self):
        W, v = self.W, self.v

        def where(p):
            return "Community folder" if not p else p.replace("\\", "/")
        n_roots = len(v["library_roots"])
        if v.get("separate_install_folders"):
            liv = "A folder per developer"
        else:
            liv = where(v.get("install_path"))
        launch = {"": "Same as my version", "STEAM": "Steam", "MS_STORE": "Microsoft Store",
                  "CUSTOM": "My own program"}.get(v.get("launch_target") or "", "")
        rows = [("MSFS 2024", {"MS_STORE": "Microsoft Store / Xbox", "STEAM": "Steam"}.get(v["sim_version"], "Custom")),
                ("Community", where(v.get("community_path"))),
                ("Add-ons", f"{n_roots} folder{'s' if n_roots != 1 else ''}" if n_roots else "None yet - add one in Settings"),
                ("Sidebar", "Your folders" if (v.get("sidebar_mode") or "folders") == "folders" else "By type"),
                ("Liveries", liv),
                ("Launch", launch + (" · fast launch" if v.get("fast_launch") else "")),
                ("MSFS running", "Warn me" if v.get("warn_sim_running") else "Don't warn"),
                ("Updates", "Check when the app starts" if v.get("check_updates") else "Only when I ask"),
                ("Backups", dict(self.BACKUPS).get(int(v.get("backup_days") or 0), "Off"))]
        self.head("You're all set", "Here's how it's set up. Everything can be changed in Settings.")
        self.grp(28, 130, W - 56, len(rows) * 34 + 12)
        for i, (k_, val) in enumerate(rows):
            y = 140 + i * 34
            self.txt(44, y + 4, k_, 12.5, TEXT3)
            self.txt(170, y + 4, self.kit.truncate(val, self.kit.font(12.5), self.kit.s(W - 170 - 44)), 12.5)
        self.btn(28 + 100, self.H - 58, 140, "Open Settings", self._open_settings, h=36)

    def _open_settings(self):
        self._finish()
        self.app.open_settings()


# ======================================================================
# Add-on details
# ======================================================================

class AddonSheet(Sheet):
    W = 700

    def __init__(self, app, a: core.Addon):
        H = min(700, int(app.size()[1] / app.kit.scale) - 30)
        super().__init__(app, self.W, H)
        self.a, self.H = a, H
        self.cfg = app.cfg
        m = core.meta(app.cfg, a.key)
        self.flags = {f: bool(m.get(f)) for f in ("persistent", "never", "hidden")}
        self.tags_sel = set(m.get("tags", []))
        self.presets_sel = set(app.presets_with(a.key))
        s, k = self.kit.s, self.kit
        W = self.W
        # thumbnail
        self.thumb_item = self.c.create_image(self.X(28), self.Y(26), anchor="nw", tags=(self.tag,),
                                              image=k.photo(("thumbph", 220, 124),
                                                            lambda: rounded(s(220), s(124), s(10), (255, 255, 255, 14))))
        app.bg(lambda: core.find_thumbnail(a.path), self._thumb_found)
        self.button(W - 28 - 30, 20, 30, 30, "", "plain", icon_name="close", command=self.close)
        x2 = 268
        self.text(x2, 24, k.truncate(app.caption(a), k.font(19, kind="semibold"), s(W - x2 - 70), 2), 19,
                  kind="semibold", width=W - x2 - 70)
        sub = "  ·  ".join(p for p in (a.creator, a.ctype, f"v{a.version}" if a.version else "",
                                        f"built for MSFS {a.build}") if p)
        self.text(x2, 78, sub, 12.5, rgb_hex(BLUE_TEXT), width=W - x2 - 28)
        state = ("In Community" if a.enabled else "Not in Community") + f"  ·  {core.human_size(app.size_of(a))}"
        if a.enabled and a.link_name:
            state += f"  ·  linked as “{a.link_name}”"
        self.text(x2, 100, state, 12, rgb_hex(GREEN) if a.enabled else TEXT2, width=W - x2 - 28)
        p = self.text(x2, 122, k.truncate(a.path.replace("\\", "/"), k.font(11), s(W - x2 - 28)), 11, TEXT3)
        self.c.tag_bind(p, "<Button-1>", lambda e: open_in_explorer(a.path))
        warn = []
        if a.duplicate:
            warn.append("Another add-on has the same folder name - only one of them can be on.")
        if a.key in app.problems:
            off = [app.dep_name(d) for d, why in app.problems[a.key] if why == "off"]
            gone = [d for d, why in app.problems[a.key] if why == "missing"]
            if off:
                warn.append("Needs " + ", ".join(off) + " - not in Community.")
            if gone:
                warn.append("Needs " + ", ".join(gone) + " - not installed.")
        if warn:
            self.text(x2, 140, k.truncate("  ".join(warn), k.font(11), s(W - x2 - 28)), 11, "#FF9F0A")

        y = 166
        self.section(28, y, "Name shown")
        self.section(368, y, "Link name in Community")
        self.e_caption = self.entry(28, y + 18, 320, 34, text=m.get("caption", ""), placeholder=a.display)
        self.e_link = self.entry(368, y + 18, W - 368 - 28, 34, text=m.get("link_name", ""), placeholder=a.name)
        if a.lm:
            self.e_link.set("")
            self.e_link.entry.configure(state="disabled")
        y += 64
        self.section(28, y, "Description")
        self.section(368, y, "Web page")
        self.e_desc = self.entry(28, y + 18, 320, 34, text=m.get("description", ""),
                                 placeholder="Your own notes")
        self.e_url = self.entry(368, y + 18, W - 368 - 28 - 76, 34, text=m.get("url", ""), placeholder="https://")
        self.button(W - 28 - 68, y + 18, 68, 34, "Open", "glass", command=self.open_url)
        y += 66
        # switches
        self.group(28, y, W - 56, 56)
        third = (W - 56) / 3
        self.flag_toggles = {}
        for i, (f, label) in enumerate((("persistent", "Always on"), ("never", "Never enable"), ("hidden", "Hidden"))):
            fx = 28 + 16 + i * third
            self.text(fx, y + 19, label, 13, kind="semibold")
            self.flag_toggles[f] = Toggle(k, self.X(fx + third - 46 - 32), self.Y(y + 14), self.flags[f],
                                          lambda v, ff=f: self._flag(ff, v), tags=(self.tag,))
        y += 70
        self.y_tags = y
        self.chips_tag = k.tag("chips")
        self._draw_chips()
        # bottom actions
        by = H - 58
        bf = k.font(12.5, kind="semibold")
        x = 28
        for label, ic, cmd, style in (("Folder", "folder", lambda: open_in_explorer(a.path), "glass"),
                                      ("Move…", None, self.move, "glass"),
                                      ("More", "more", self.more, "glass")):
            w = int(bf.measure(label) / k.scale) + (46 if ic else 30)
            self.button(x, by, w, 34, label, style, icon_name=ic, icon_size=14, font=bf, command=cmd)
            x += w + 8
        self.button(W - 28 - 110, by, 110, 34, "Save", "primary", command=self.save)
        self.button(W - 28 - 110 - 10 - 96, by, 96, 34, "Cancel", "glass", command=self.close)

    def _thumb_found(self, path):
        if isinstance(path, Exception) or not path or self not in self.app.sheets:
            return
        s = self.kit.s
        try:
            self.thumb_photo = ImageTk.PhotoImage(round_thumb(path, s(220), s(124), s(10)))
            self.c.itemconfigure(self.thumb_item, image=self.thumb_photo)
        except Exception:  # noqa: BLE001
            pass

    def _flag(self, f, v):
        self.flags[f] = v
        other = {"persistent": "never", "never": "persistent"}.get(f)
        if v and other and self.flags[other]:
            self.flags[other] = False
            self.flag_toggles[other].toggle()
            self.flags[other] = False

    def _draw_chips(self):
        self.c.delete(self.chips_tag)
        app, a, W = self.app, self.a, self.W
        y = self.y_tags
        T = self.chips_tag
        self.text_t(28, y, "TAGS")
        tags = sorted(self.cfg["tags"])
        if tags:
            h = self.chips(28, y + 18, W - 56 - 100, tags, self.tags_sel, self._tag, max_lines=2, tag=T,
                           colors={t: self.cfg["tags"][t] for t in tags})
        else:
            self.c.create_text(self.X(28), self.Y(y + 24), anchor="nw", text="No tags yet.", fill=TEXT3,
                               font=self.kit.font(12), tags=(self.tag, T))
            h = 28
        Button(self.kit, self.X(W - 28 - 92), self.Y(y + 18), 92, 28, "Manage…", "plain", radius=8,
               font=self.kit.font(12.5), command=lambda: TagsSheet(app, on_close=self._redraw_after),
               tags=(self.tag, T))
        y += 18 + h + 14
        self.text_t(28, y, "PRESETS")
        presets = sorted(self.cfg["presets"], key=str.lower)
        if presets:
            h = self.chips(28, y + 18, W - 56, presets, self.presets_sel, self._preset, max_lines=2, tag=T,
                           on_style="row_on")
        else:
            self.c.create_text(self.X(28), self.Y(y + 24), anchor="nw", text="No presets yet.", fill=TEXT3,
                               font=self.kit.font(12), tags=(self.tag, T))
            h = 28
        y += 18 + h + 14
        names = lambda keys: ", ".join(app.caption(app.by_key[x]) if x in app.by_key else x for x in keys) or "Nothing"
        rows = (("NEEDS", "Turns on with it", core.deps_of(self.cfg, a.key, app.by_key), "deps"),
                ("NEEDED BY", "Needs this one", core.dependents_of(self.cfg, a.key, app.by_key), "dependents"),
                ("TURNS OFF", "When this turns on", core.conflicts_of(self.cfg, a.key), "conflicts"))
        gw = W - 56
        self.c.create_image(self.X(28), self.Y(y), anchor="nw", tags=(self.tag, T), image=self.kit.photo(
            ("grp", gw, 104), lambda: rounded(self.kit.s(gw), self.kit.s(104), self.kit.s(12), (255, 255, 255, 14),
                                             (255, 255, 255, 22), sheen=False)))
        cw = gw / 3
        for i, (title, hint, keys, kind) in enumerate(rows):
            cx = 28 + i * cw + 16
            if i:
                self.c.create_line(self.X(28 + i * cw), self.Y(y + 12), self.X(28 + i * cw), self.Y(y + 92),
                                   fill="#45454A", tags=(self.tag, T))
            self.text_t(cx, y + 12, title)
            self.c.create_text(self.X(cx), self.Y(y + 30), anchor="nw",
                               text=self.kit.truncate(names(keys) if keys else hint, self.kit.font(12),
                                                      self.kit.s(cw - 32), 2),
                               fill=TEXT if keys else TEXT3, font=self.kit.font(12), tags=(self.tag, T))
            Button(self.kit, self.X(cx), self.Y(y + 66), 92, 28, "Choose…", "glass", radius=8,
                   font=self.kit.font(12), command=lambda kk=kind: self.choose(kk), tags=(self.tag, T))

    def text_t(self, x, y, t):
        self.c.create_text(self.X(x), self.Y(y), anchor="nw", text=t, fill=TEXT3, font=self.kit.font(10.5, "bold"),
                           tags=(self.tag, self.chips_tag))

    def _redraw_after(self):
        self.tags_sel &= set(self.cfg["tags"])
        self._draw_chips()

    def _tag(self, t):
        self.tags_sel.symmetric_difference_update({t})
        self._draw_chips()

    def _preset(self, p):
        self.presets_sel.symmetric_difference_update({p})
        self._draw_chips()

    def open_url(self):
        u = self.e_url.get().strip()
        if u:
            import webbrowser
            webbrowser.open(u if "://" in u else "https://" + u)

    def store(self) -> bool:
        """Write the edits into the config. False if something couldn't be applied."""
        app, a, cfg = self.app, self.a, self.cfg
        link = self.e_link.get().strip()
        if link and any(ch in link for ch in '\\/:*?"<>|'):
            app.alert("Invalid link name", 'Link names can\'t contain \\ / : * ? " < > |')
            return False
        try:
            core.rename_link(cfg, a, link or a.name, cfg.get("community_path", ""))
        except OSError as e:
            app.alert("Couldn't rename the link", str(e))
            return False
        core.set_meta(cfg, a.key, caption=self.e_caption.get().strip(), description=self.e_desc.get().strip(),
                      url=self.e_url.get().strip(), tags=sorted(self.tags_sel), **self.flags)
        for p, keys in cfg["presets"].items():
            if p in self.presets_sel and a.key not in keys:
                keys.append(a.key)
            elif p not in self.presets_sel and a.key in keys:
                keys.remove(a.key)
        app.save()
        return True

    def save(self):
        if not self.store():
            return
        self.close()
        a = self.a
        if self.flags["persistent"] and not a.enabled:
            self.app.change({a.key}, set(), explicit={a.key})
        elif self.flags["never"] and a.enabled:
            self.app.confirm("Remove it from Community now?", f"{self.app.caption(a)} is set to Never enable but is "
                             "in Community.", "Remove", lambda: self.app.change(set(), {a.key}), cancel_text="Leave It",
                             on_cancel=lambda: self.app.rebuild(keep_scroll=True))
        else:
            self.app.rebuild(keep_scroll=True)

    def choose(self, kind):
        if not self.store():
            return
        self.close()
        self.app.start_pick(kind, self.a.key)

    def move(self):
        if self.app.lm_blocked(self.a, "moved"):
            return
        self.close()
        self.app.move_addon(self.a)

    def more(self):
        from app import Menu
        app, a = self.app, self.a
        s = self.kit.s
        Menu(app, self.X(28), self.Y(self.H - 58) - s(196), [
            ("Open manifest.json", lambda: open_in_explorer(os.path.join(a.path, "manifest.json"))),
            ("Regenerate layout.json", lambda: (self.close(), app.regen_layout(a))),
            ("Move Into Community…", lambda: (self.close(), app.move_to_community(a))),
            None,
            ("Delete Add-on…", lambda: (self.close(), app.delete_addon(a)), "danger"),
        ], width=260)


class AddonTagsSheet(Sheet):
    def __init__(self, app, a):
        tags = sorted(app.cfg["tags"])
        super().__init__(app, 480, 250 if tags else 200)
        self.a, self.sel = a, set(core.meta(app.cfg, a.key).get("tags", []))
        self.text(28, 24, "Tags", 17, kind="semibold")
        self.text(28, 52, app.caption(a), 13, TEXT2, width=424)
        self.ctag = self.kit.tag("c")
        self.tags = tags
        self._draw()
        h = 250 if tags else 200
        self.button(28, h - 58, 120, 34, "Manage Tags…", "plain", command=lambda: (self.close(), TagsSheet(app)))
        self.button(480 - 28 - 96, h - 58, 96, 34, "Save", "primary", command=self.save)
        self.button(480 - 28 - 96 - 10 - 90, h - 58, 90, 34, "Cancel", "glass", command=self.close)

    def _draw(self):
        self.c.delete(self.ctag)
        if not self.tags:
            self.c.create_text(self.X(28), self.Y(90), anchor="nw", text="No tags yet - create some with Manage Tags.",
                               fill=TEXT3, font=self.kit.font(12.5), tags=(self.tag, self.ctag))
            return
        self.chips(28, 86, 424, self.tags, self.sel, self._t, max_lines=3, tag=self.ctag,
                   colors={t: self.app.cfg["tags"][t] for t in self.tags})

    def _t(self, t):
        self.sel.symmetric_difference_update({t})
        self._draw()

    def save(self):
        core.set_meta(self.app.cfg, self.a.key, tags=sorted(self.sel))
        self.app.save()
        self.close()
        self.app.rebuild(keep_scroll=True)


class AddonPresetsSheet(Sheet):
    def __init__(self, app, a):
        super().__init__(app, 480, 270)
        self.a = a
        self.presets = sorted(app.cfg["presets"], key=str.lower)
        self.sel = set(app.presets_with(a.key))
        self.text(28, 24, "Presets", 17, kind="semibold")
        self.text(28, 52, app.caption(a), 13, TEXT2, width=424)
        self.ctag = self.kit.tag("c")
        self._draw()
        self.button(28, 270 - 58, 64, 34, "All", "plain", command=lambda: self._all(True))
        self.button(96, 270 - 58, 70, 34, "None", "plain", command=lambda: self._all(False))
        self.button(480 - 28 - 96, 270 - 58, 96, 34, "Save", "primary", command=self.save)
        self.button(480 - 28 - 96 - 10 - 90, 270 - 58, 90, 34, "Cancel", "glass", command=self.close)

    def _draw(self):
        self.c.delete(self.ctag)
        if not self.presets:
            self.c.create_text(self.X(28), self.Y(90), anchor="nw", text="No presets yet.", fill=TEXT3,
                               font=self.kit.font(12.5), tags=(self.tag, self.ctag))
            return
        self.chips(28, 86, 424, self.presets, self.sel, self._p, max_lines=3, tag=self.ctag, on_style="row_on")

    def _p(self, p):
        self.sel.symmetric_difference_update({p})
        self._draw()

    def _all(self, on):
        self.sel = set(self.presets) if on else set()
        self._draw()

    def save(self):
        for p, keys in self.app.cfg["presets"].items():
            if p in self.sel and self.a.key not in keys:
                keys.append(self.a.key)
            elif p not in self.sel and self.a.key in keys:
                keys.remove(self.a.key)
        self.app.save()
        self.close()
        self.app.rebuild(keep_scroll=True)


# ======================================================================
# Tags
# ======================================================================

class TagsSheet(Sheet):
    def __init__(self, app, on_close=None):
        H = min(520, int(app.size()[1] / app.kit.scale) - 60)
        super().__init__(app, 500, H, on_close=on_close)
        self.H = H
        self.text(28, 24, "Tags", 17, kind="semibold")
        self.text(28, 52, "Colour-coded labels to sort and filter your add-ons. Click a colour to change it.", 12.5,
                  TEXT2, width=444)
        self.names = sorted(app.cfg["tags"])
        self.area = ListArea(self, 28, 92, 444, H - 92 - 132, 40, len(self.names), self._row)
        self.e = self.entry(28, H - 116, 300, 34, placeholder="New tag name")
        self.e.entry.bind("<Return>", lambda e: self.add())
        self.button(336, H - 116, 136, 34, "Add Tag", "glass", icon_name="plus", icon_size=13, command=self.add)
        self.button(500 - 28 - 96, H - 58, 96, 34, "Done", "primary", command=self.done)

    def _row(self, i, x, y, tags):
        s, k = self.kit.s, self.kit
        name = self.names[i]
        col = self.app.cfg["tags"][name]
        T = (self.tag,) + tags
        img = k.photo(("swatch", col), lambda: rounded(s(22), s(22), s(11), (*hex_rgb(col), 255), (255, 255, 255, 90)))
        sw = self.c.create_image(self.X(x + 14), self.Y(y + 6), anchor="nw", image=img, tags=T)
        self.c.tag_bind(sw, "<Button-1>", lambda e, n=name: self.cycle(n))
        self.c.create_text(self.X(x + 48), self.Y(y + 17), anchor="w", text=name, fill=TEXT,
                           font=k.font(13, kind="semibold"), tags=T)
        n = sum(1 for m in self.app.cfg["addons"].values() if name in m.get("tags", []))
        self.c.create_text(self.X(x + 444 - 120), self.Y(y + 17), anchor="e", text=f"{n} add-on{'s' if n != 1 else ''}",
                           fill=TEXT3, font=k.font(12), tags=T)
        Button(k, self.X(x + 444 - 108), self.Y(y + 3), 92, 28, "Delete", "danger", radius=8, font=k.font(12),
               command=lambda nm=name: self.delete(nm), tags=T)

    def on_wheel(self, d):
        self.area.wheel(d)

    def cycle(self, name):
        cols = core.TAG_COLORS
        cur = self.app.cfg["tags"][name]
        self.app.cfg["tags"][name] = cols[(cols.index(cur) + 1) % len(cols)] if cur in cols else cols[0]
        self.app.save()
        self.area.render()

    def add(self):
        name = self.e.get().strip()
        if not name or name in self.app.cfg["tags"]:
            return
        self.app.cfg["tags"][name] = core.TAG_COLORS[len(self.app.cfg["tags"]) % len(core.TAG_COLORS)]
        self.app.save()
        self.e.set("")
        self.names = sorted(self.app.cfg["tags"])
        self.area.set_count(len(self.names))

    def delete(self, name):
        self.app.cfg["tags"].pop(name, None)
        for m in self.app.cfg["addons"].values():
            if name in m.get("tags", []):
                m["tags"] = [t for t in m["tags"] if t != name]
        if self.app.tag_filter == name:
            self.app.tag_filter = "Any"
        self.app.save()
        self.names = sorted(self.app.cfg["tags"])
        self.area.set_count(len(self.names))

    def done(self):
        self.close()
        self.app.rebuild(keep_scroll=True)


# ======================================================================
# Several presets at once
# ======================================================================

class MultiPresetSheet(Sheet):
    def __init__(self, app):
        H = min(560, int(app.size()[1] / app.kit.scale) - 60)
        super().__init__(app, 540, H)
        self.H = H
        self.names = sorted(app.cfg["presets"], key=str.lower)
        self.sel: set[str] = set()
        self.text(28, 24, "Apply Several Presets", 17, kind="semibold")
        self.button(540 - 28 - 30, 20, 30, 30, "", "plain", icon_name="close", command=self.close)
        self.text(28, 52, "Switch on the presets to combine. Save a combination you use often as a list.", 12.5,
                  TEXT2, width=484)
        self.area = ListArea(self, 28, 92, 484, H - 92 - 132, 40, len(self.names), self._row)
        y = H - 114
        self.button(28, y, 110, 32, "Load List ▾", "glass", font=self.kit.font(12.5), command=self.load_list)
        self.button(146, y, 110, 32, "Save List…", "glass", font=self.kit.font(12.5), command=self.save_list)
        self.button(264, y, 120, 32, "Delete List ▾", "plain", font=self.kit.font(12.5), command=self.delete_list)
        by = H - 58
        self.button(540 - 28 - 130, by, 130, 34, "Apply", "primary", command=lambda: self.go("replace"))
        self.button(540 - 28 - 130 - 8 - 120, by, 120, 34, "Add On Top", "glass", command=lambda: self.go("add"))
        self.button(540 - 28 - 130 - 8 - 120 - 8 - 100, by, 100, 34, "Remove", "glass",
                    command=lambda: self.go("remove"))

    def _row(self, i, x, y, tags):
        name = self.names[i]
        T = (self.tag,) + tags
        n = len(core.preset_keys(self.app.cfg, self.app.by_key, name))
        self.c.create_text(self.X(x + 16), self.Y(y + 17), anchor="w", text=name, fill=TEXT,
                           font=self.kit.font(13, kind="semibold"), tags=T)
        self.c.create_text(self.X(x + 484 - 76), self.Y(y + 17), anchor="e", text=f"{n} add-ons", fill=TEXT3,
                           font=self.kit.font(12), tags=T)
        Toggle(self.kit, self.X(x + 484 - 62), self.Y(y + 3), name in self.sel,
               lambda v, nm=name: (self.sel.add if v else self.sel.discard)(nm), tags=T)

    def on_wheel(self, d):
        self.area.wheel(d)

    def go(self, mode):
        if not self.sel:
            return
        app = self.app
        keys = set()
        for p in self.sel:
            keys |= core.preset_keys(app.cfg, app.by_key, p)
        persistent = {k for k in app.by_key if app.m(k).get("persistent")}
        on = {a.key for a in app.addons if a.enabled}
        if mode == "replace":
            want_on, want_off = keys | persistent, on - keys - persistent
        elif mode == "add":
            want_on, want_off = keys, set()
        else:
            want_on, want_off = set(), keys - persistent
        self.close()
        app.change(want_on, want_off)

    def load_list(self):
        from app import Menu
        lists = self.app.cfg["preset_lists"]
        if not lists:
            self.app.set_status("No saved lists yet.")
            return
        Menu(self.app, self.X(28), self.Y(self.H - 78), [(n, lambda nn=n: self._load(nn)) for n in sorted(lists)])

    def _load(self, name):
        self.sel = {p for p in self.app.cfg["preset_lists"].get(name, []) if p in self.app.cfg["presets"]}
        self.area.render()

    def save_list(self):
        if not self.sel:
            self.app.set_status("Switch on some presets first.")
            return
        chosen = sorted(self.sel)

        def go(name):
            self.app.cfg["preset_lists"][name] = chosen
            self.app.save()
            self.app.set_status(f"Saved list “{name}”.")
        PromptSheet(self.app, "Save Preset List", ", ".join(chosen), "Save", go)

    def delete_list(self):
        from app import Menu
        lists = self.app.cfg["preset_lists"]
        if not lists:
            return
        Menu(self.app, self.X(264), self.Y(self.H - 78),
             [(n, lambda nn=n: (lists.pop(nn, None), self.app.save()), "danger") for n in sorted(lists)])


# ======================================================================
# Launch
# ======================================================================

class LaunchSheet(Sheet):
    def __init__(self, app):
        H = min(520, int(app.size()[1] / app.kit.scale) - 60)
        super().__init__(app, 480, H)
        self.H = H
        self.options = [""] + sorted(app.cfg["presets"], key=str.lower)
        cur = app.cfg.get("launch_preset", "")
        self.choice = cur if cur in self.options else ""
        self.text(28, 24, "Launch MSFS 2024", 17, kind="semibold")
        self.text(28, 52, "Pick the add-ons to fly with. The preset is applied, then the sim starts.", 12.5, TEXT2,
                  width=424)
        self.area = ListArea(self, 28, 90, 424, H - 90 - 132, 38, len(self.options), self._row)
        self.ask = bool(app.cfg.get("ask_preset_on_launch", True))
        self.text(28, H - 108, "Ask every time", 13, kind="semibold")
        self.text(28, H - 88, "Off: launch straight away with this choice", 11.5, TEXT3)
        Toggle(self.kit, self.X(480 - 28 - 46), self.Y(H - 110), self.ask, lambda v: setattr(self, "ask", v),
               tags=(self.tag,))
        self.button(480 - 28 - 130, H - 58, 130, 34, "Launch", "primary", icon_name="play", icon_size=13,
                    command=self.go)
        self.button(480 - 28 - 130 - 10 - 90, H - 58, 90, 34, "Cancel", "glass", command=self.close)

    def _row(self, i, x, y, tags):
        opt = self.options[i]
        label = opt or "Keep what's on now"
        Button(self.kit, self.X(x + 6), self.Y(y), 424 - 20, 32, label, "row_on" if opt == self.choice else "row",
               align="left", radius=8, font=self.kit.font(13), command=lambda o=opt: self._pick(o),
               right_text=(f"{len(core.preset_keys(self.app.cfg, self.app.by_key, opt))} add-ons" if opt else ""),
               tags=(self.tag,) + tags)

    def _pick(self, o):
        self.choice = o
        self.area.render()

    def on_wheel(self, d):
        self.area.wheel(d)

    def go(self):
        self.app.cfg["launch_preset"] = self.choice
        self.app.cfg["ask_preset_on_launch"] = self.ask
        self.app.save()
        self.close()
        self.app.do_launch(self.choice)


# ======================================================================
# Settings
# ======================================================================

class SettingsSheet(Sheet):
    W = 680
    TABS = ["General", "Library", "Liveries", "Aircraft Folders", "Launch", "Backup", "Updates"]

    def __init__(self, app):
        H = min(760, int(app.size()[1] / app.kit.scale) - 40)   # taller screens: more room for lists
        super().__init__(app, self.W, H)
        self.H = H
        c = app.cfg
        self.v = {k: c.get(k) for k in ("sim_version", "community_path", "link_type", "auto_disable_deps",
                                        "warn_sim_running", "copy_from_community", "hide_empty_folders",
                                        "preset_auto_new", "launch_target", "launch_exe", "fast_launch",
                                        "ask_preset_on_launch", "close_after_launch", "backup_dir", "backup_days",
                                        "auto_refresh", "show_all_aircraft", "install_path", "check_updates",
                                        "separate_install_folders")}
        self.v["install_paths"] = dict(c.get("install_paths") or {})
        self.folder_values: dict[str, str] = {}      # typed aircraft folder names, kept while switching tabs
        self.folder_entries: dict = {}
        self.liv_dev = app.liv_dev_of(app.liv_sel()) or lcore.DEVELOPERS[0]
        self.v["library_roots"] = list(c["library_roots"])
        self.v["sim_version"] = self.v["sim_version"] or "MS_STORE"
        self.tab = "General"
        self.text(28, 24, "Settings", 20, kind="semibold")
        self.button(self.W - 28 - 30, 22, 30, 30, "", "plain", icon_name="close", command=self.close)
        self.text(self.W - 28 - 30 - 12, 37, f"v{core.APP_VERSION} · by {core.APP_AUTHOR}", 11, TEXT3, anchor="e")
        self.tabs_tag = self.kit.tag("tabs")
        self.body = self.kit.tag("body")
        self.fields: dict = {}
        self._draw()
        self.button(self.W - 28 - 110, H - 58, 110, 34, "Save", "primary", command=self.save)
        self.button(self.W - 28 - 110 - 10 - 90, H - 58, 90, 34, "Cancel", "glass", command=self.close)

    # ---- drawing
    def _read_fields(self):
        for name, e in getattr(self, "folder_entries", {}).items():
            self.folder_values[name] = e.get()
            e.destroy()
            if e in self.entries:
                self.entries.remove(e)
        self.folder_entries = {}
        for key, e in self.fields.items():
            self.v[key] = e.get().strip()
            e.destroy()
            if e in self.entries:
                self.entries.remove(e)
        self.fields = {}

    def _draw(self):
        self._read_fields()
        self.c.delete(self.tabs_tag)
        self.c.delete(self.body)
        k = self.kit
        font = k.font(12.5, kind="semibold")
        x = 28
        for t in self.TABS:
            w = int(font.measure(t) / k.scale) + 28
            Button(k, self.X(x), self.Y(64), w, 30, t, "chip_on" if t == self.tab else "chip", radius=8, font=font,
                   command=lambda tt=t: self._set_tab(tt), tags=(self.tag, self.tabs_tag))
            x += w + 6
        {"General": self._general, "Library": self._library, "Launch": self._launch,
         "Backup": self._backup, "Liveries": self._liveries, "Aircraft Folders": self._aircraft_folders,
         "Updates": self._updates}[self.tab](110)

    def _set_tab(self, t):
        if t != self.tab:
            self.tab = t
            self._draw()

    def T(self):
        return (self.tag, self.body)

    def group(self, x, y, w, h):
        """Grouped box that belongs to the current tab (removed when the tab changes)."""
        s = self.kit.s
        img = self.kit.photo(("grp", w, h), lambda: rounded(s(w), s(h), s(12), (255, 255, 255, 14),
                                                              (255, 255, 255, 22), sheen=False))
        return self.c.create_image(self.X(x), self.Y(y), anchor="nw", image=img, tags=self.T())

    def txt(self, x, y, t, size=13, color=TEXT, **kw):
        return self.c.create_text(self.X(x), self.Y(y), anchor=kw.pop("anchor", "nw"), text=t, fill=color,
                                  font=self.kit.font(size, kw.pop("weight", "normal"), kw.pop("kind", "text")),
                                  width=self.kit.s(kw["width"]) if "width" in kw else 0, tags=self.T())

    def sec(self, x, y, t):
        self.txt(x, y, t.upper(), 10.5, TEXT3, weight="bold")

    def field(self, key, x, y, w, placeholder=""):
        from kit import Entry
        e = Entry(self.kit, self.X(x), self.Y(y), w, 34, self.PANEL_RGB, text=self.v.get(key) or "",
                  placeholder=placeholder, tags=self.T())
        self.entries.append(e)
        self.fields[key] = e
        return e

    def btn(self, x, y, w, label, cmd, style="glass", h=34):
        return Button(self.kit, self.X(x), self.Y(y), w, h, label, style, font=self.kit.font(12.5), command=cmd,
                      tags=self.T())

    def seg(self, x, y, w, opts, key):
        s = self.kit.s
        img = self.kit.photo(("seg", w, 34), lambda: rounded(s(w), s(34), s(9), (255, 255, 255, 16), (255, 255, 255, 26)))
        self.c.create_image(self.X(x), self.Y(y), anchor="nw", image=img, tags=self.T())
        cw = (w - 8) / len(opts)
        for i, (val, label) in enumerate(opts):
            Button(self.kit, self.X(x + 4 + i * cw), self.Y(y + 4), cw, 26, label,
                   "chip_on" if (self.v.get(key) or "") == val else "chip", radius=7,
                   font=self.kit.font(12.5, kind="semibold"), command=lambda vv=val: self._set(key, vv), tags=self.T())

    def _set(self, key, val):
        self._read_fields()
        self.v[key] = val
        self._draw()

    def switch(self, x, y, w, key, label, detail=""):
        self.txt(x, y + 2, label, 13, kind="semibold")
        if detail:
            self.txt(x, y + 22, detail, 11.5, TEXT3, width=w - 70)
        Toggle(self.kit, self.X(x + w - 46), self.Y(y), bool(self.v.get(key)),
               lambda v: self.v.__setitem__(key, v), tags=self.T())

    # ---- tabs
    def _general(self, y):
        W = self.W
        self.sec(28, y, "MSFS 2024 version")
        self.seg(28, y + 18, W - 56, [("MS_STORE", "Microsoft Store / Xbox"), ("STEAM", "Steam"),
                                      ("CUSTOM", "Custom folder")], "sim_version")
        y += 70
        self.sec(28, y, "Community folder")
        self.field("community_path", 28, y + 18, W - 56 - 220, "C:\\…\\Community")
        self.btn(W - 28 - 210, y + 18, 100, "Browse…", lambda: self._browse("community_path",
                                                                             "Select your MSFS 2024 Community folder"))
        self.btn(W - 28 - 104, y + 18, 104, "Auto-detect", self._detect)
        y += 70
        self.sec(28, y, "Link type")
        self.seg(28, y + 18, W - 56, [("junction", "Junction (recommended)"), ("symlink", "Symbolic link")],
                 "link_type")
        self.txt(28, y + 58, "Junctions need no administrator rights. Symbolic links are needed when add-ons are on "
                             "a network drive (they need admin rights or Windows Developer Mode).", 11.5, TEXT3,
                 width=W - 56)
        y += 100
        self.group(28, y, W - 56, 4 * 54)
        rows = (("auto_disable_deps", "Remove unused dependencies",
                 "When nothing that needs a library is in Community any more, take the library out too"),
                ("warn_sim_running", "Warn when MSFS is running", "Ask before switching add-ons while the sim runs"),
                ("preset_auto_new", "New add-ons join folder presets",
                 "If a folder was fully on when a preset was saved, add-ons added to it later join the preset"),
                ("hide_empty_folders", "Hide empty folders", "Don't list library folders that hold no add-ons"))
        for i, (key, label, detail) in enumerate(rows):
            if i:
                self.c.create_line(self.X(44), self.Y(y + i * 54), self.X(W - 44), self.Y(y + i * 54), fill="#45454A",
                                   tags=self.T())
            self.switch(44, y + i * 54 + 9, W - 88, key, label, detail)
        self.btn(28, self.H - 58, 170, "Run Setup Again…", self._rerun_setup)

    def _updates(self, y):
        W = self.W
        self.group(28, y, W - 56, 58)
        self.switch(44, y + 9, W - 88, "check_updates", "Check for updates when the app starts",
                    "Looks for a newer build on GitHub and offers to install it")
        y += 80
        b, when = core.build_stamp()
        self.sec(28, y, "This version")
        self.txt(28, y + 20, f"MSFS Addon Manager {core.APP_VERSION}" + (f" · build {b} · {when}" if b else
                 " · running from source"), 12.5, TEXT2, width=W - 56)
        self.btn(28, y + 50, 170, "Check Now", lambda: (self.close(), self.app.check_updates(manual=True)), "primary")
        self.txt(28, y + 104, "Updates download in the background and are installed when the app restarts. "
                 "Your settings, presets and liveries stay as they are.", 11.5, TEXT3, width=W - 56)

    def _rerun_setup(self):
        self.close()                     # unsaved changes here are dropped; setup starts from what's saved
        WelcomeSheet(self.app)

    def _library(self, y):
        """Folders list scrolls when there are many; the rest is laid out from the bottom up, so it never
        reaches Cancel / Save."""
        W = self.W
        self.sec(28, y, "Your add-ons folders")
        self.txt(28, y + 18, "Every add-on in these folders (and their sub-folders) is listed. Each add-on is a "
                             "folder with a manifest.json.", 11.5, TEXT2, width=W - 56)
        roots = self.v["library_roots"]
        top = y + 56
        bottom = self.H - 58 - 16                       # top of the footer buttons, less a gap
        below = 48 + 18 + 58 + 14 + 58                  # Add Folder row + section + two switch boxes
        room = bottom - below - top - 12
        R = 50
        rows_fit = max(1, int((room - 8) // R))            # whole rows only - no half-empty row at the end
        h = min(max(1, len(roots)), rows_fit) * R + 8
        if not roots:
            self.group(28, top, W - 56, h)
            self.txt(44, top + 18, "No folders yet - add the folder (or folders) that hold your add-ons.", 12.5,
                     TEXT3)
        else:
            def row(i, x, ry, tags):
                r = roots[i]
                if i:
                    self.c.create_line(self.X(44), self.Y(ry - 2), self.X(W - 44), self.Y(ry - 2), fill="#45454A",
                                       tags=self.T() + tags)
                cap = self.app.cfg["root_captions"].get(r) or os.path.basename(r.rstrip("\\/")) or r
                f1, f2 = self.kit.font(13, kind="semibold"), self.kit.font(11)
                for t, yy, f, col in ((cap, 8, f1, TEXT), (r.replace("\\", "/"), 27, f2, TEXT3)):
                    self.c.create_text(self.X(44), self.Y(ry + yy), anchor="nw", fill=col, font=f,
                                       text=self.kit.truncate(t, f, self.kit.s(W - 88 - 110)), tags=self.T() + tags)
                Button(self.kit, self.X(W - 28 - 16 - 90 - (8 if len(roots) * R + 8 > h else 0)), self.Y(ry + 10),
                       90, 30, "Remove", "danger", radius=9, font=self.kit.font(12.5, kind="semibold"),
                       command=lambda rr=r: self._remove_root(rr), tags=self.T() + tags)
            self.area = ListArea(self, 28, top, W - 56, h, R, len(roots), row)
        y = top + h + 12
        self.btn(28, y, 160, "Add Folder…", self._add_root)
        if len(roots) * R + 8 > h:
            self.txt(200, y + 9, f"{len(roots)} folders · scroll the list to see them all", 11.5, TEXT3)
        y = bottom - (18 + 58 + 14 + 58)
        self.sec(28, y, "Taking folders out of Community")
        self.group(28, y + 18, W - 56, 58)
        self.switch(44, y + 27, W - 88, "copy_from_community", "Copy, then delete (instead of move)",
                    "Slower, but safer when Community and the library are on different drives")
        y += 18 + 58 + 14
        self.group(28, y, W - 56, 58)
        self.switch(44, y + 9, W - 88, "auto_refresh", "Refresh automatically",
                    "Rescan when add-ons are added, removed or renamed in Explorer")

    def on_wheel(self, d):
        if getattr(self, "area", None) is not None and self.tab == "Library":
            self.area.wheel(d)

    def _liveries(self, y):
        W = self.W
        app = self.app
        self.sec(28, y, "Install liveries to")
        y += 18
        rows = list(lcore.DEVELOPERS) if self.v.get("separate_install_folders") else [None]
        R = 54
        self.group(28, y, W - 56, R * (1 + len(rows)))
        self.txt(44, y + 9, "Separate folder for each developer", 13, kind="semibold")
        self.txt(44, y + 29, "Turn off to install every developer's liveries to one folder" if len(rows) > 1 else
                 "e.g. PMDG in Community, Fenix in a folder that's linked in automatically", 11.5, TEXT3)
        Toggle(self.kit, self.X(W - 28 - 16 - 46), self.Y(y + 13), bool(self.v.get("separate_install_folders")),
               self._set_separate_v, tags=self.T())
        for i, row in enumerate(rows, start=1):
            ry = y + R * i
            self.c.create_line(self.X(44), self.Y(ry), self.X(W - 44), self.Y(ry), fill="#45454A", tags=self.T())
            self.txt(44, ry + 9, f"{lcore.developer_name(row)} liveries" if row else "All liveries", 13,
                     kind="semibold")
            self.txt(44, ry + 29, self._dest_label(row, W - 56 - 32 - 200), 11.5, TEXT3)
            self.btn(W - 28 - 16 - 96, ry + 12, 96, "Change…", lambda r=row: self._change_dest(r), h=30)
            self.btn(W - 28 - 16 - 96 - 8 - 64, ry + 12, 64, "Reset", lambda r=row: self._set_dest(r, ""), "plain",
                     h=30)
        y += R * (1 + len(rows)) + 8
        self.txt(28, y, "Folders outside Community are linked into it automatically. When you save a new folder, "
                 "you're offered to move the liveries already installed.", 11.5, TEXT3, width=W - 56)
        y += 50
        self.group(28, y, W - 56, 58)
        self.switch(44, y + 9, W - 88, "show_all_aircraft", "Show all aircraft",
                    "Off: aircraft that aren't installed are hidden and can't get liveries")
        self.btn(28, self.H - 58, 170, "Organise Liveries…", lambda: (self.close(), app.offer_organise()))
        self.btn(206, self.H - 58, 150, "Fix Long Paths…", self._fix_long_paths)

    # ---- install folders (kept in self.v until Save)
    def _dest_of(self, row):
        if row:
            return (self.v.get("install_paths") or {}).get(row) or ""
        return self.v.get("install_path") or ""

    def _dest_label(self, row, width):
        p = self._dest_of(row)
        comm = self.v.get("community_path") or self.app.cfg.get("community_path") or ""
        label = ("Community folder · " + comm.replace("\\", "/")) if not p else p.replace("\\", "/")
        font, wpx = self.kit.font(11.5), self.kit.s(width)
        if font.measure(label) > wpx:          # keep the end of the path - it's the useful part
            while label and font.measure("…" + label) > wpx:
                label = label[1:]
            label = "…" + label
        return label

    def _set_dest(self, row, path):
        comm = self.v.get("community_path") or self.app.cfg.get("community_path") or ""
        if path and comm and core.norm(path) == core.norm(comm):
            path = ""                            # the Community folder is the default: nothing to remember
        if row:
            paths = dict(self.v.get("install_paths") or {})
            paths.pop(row, None) if not path else paths.__setitem__(row, os.path.normpath(path))
            self.v["install_paths"] = paths
        else:
            self.v["install_path"] = os.path.normpath(path) if path else ""
        self._draw()

    def _change_dest(self, row):
        self._read_fields()
        d = filedialog.askdirectory(parent=self.app.root,
                                    title=f"Install {lcore.developer_name(row)} liveries to…" if row
                                    else "Install liveries to…",
                                    initialdir=self._dest_of(row) or self.v.get("community_path") or None)
        if d:
            self._set_dest(row, d)

    def _set_separate_v(self, on):
        self.v["separate_install_folders"] = bool(on)
        if on and not self.v.get("install_paths") and self.v.get("install_path"):
            # start every developer from the shared folder, so nothing changes until a folder is picked
            self.v["install_paths"] = {d: self.v["install_path"] for d in lcore.DEVELOPERS}
        self._draw()

    def _aircraft_folders(self, y):
        from kit import Entry  # noqa: PLC0415
        W, k, s = self.W, self.kit, self.kit.s
        app, cfg = self.app, self.app.cfg
        self.sec(28, y, "Aircraft folders")
        self.txt(28, y + 18, "Only change a folder if an aircraft's liveries don't appear in the sim.", 11.5, TEXT2)
        y += 44
        font = k.font(12.5, kind="semibold")
        x = 28
        for dev in lcore.DEVELOPERS:
            n = sum(1 for a in lcore.aircraft_of_developer(dev) if a in app.installed_ac)
            label = f"{lcore.developer_name(dev)}  {n}/{len(lcore.aircraft_of_developer(dev))}"
            ww = int(font.measure(label) / k.scale) + 28
            Button(k, self.X(x), self.Y(y), ww, 28, label, "chip_on" if dev == self.liv_dev else "chip", radius=8,
                   font=font, command=lambda d=dev: self._set_liv_dev(d), tags=self.T())
            x += ww + 6
        y += 40
        names = lcore.aircraft_of_developer(self.liv_dev)
        rows = len(names)
        avail = self.H - y - 58 - 58
        row_h = max(30, min(38, avail // max(1, rows)))
        img = k.photo(("grp", W - 56, rows * row_h + 8), lambda: rounded(
            s(W - 56), s(rows * row_h + 8), s(12), (255, 255, 255, 14), (255, 255, 255, 22), sheen=False))
        self.c.create_image(self.X(28), self.Y(y), anchor="nw", image=img, tags=self.T())
        overrides = cfg.get("folder_overrides", {})
        comm = self.v.get("community_path") or cfg.get("community_path")
        for i, name in enumerate(names):
            ry = y + 4 + i * row_h
            folder = self.folder_values.get(name) or lcore.resolve_folder(name, comm, overrides)[0]
            self.c.create_text(self.X(44), self.Y(ry + row_h / 2), anchor="w", text=lcore.short_name(name),
                               fill=TEXT, font=k.font(13), tags=self.T())
            where = app.installed_ac.get(name)
            self.c.create_text(self.X(170), self.Y(ry + row_h / 2), anchor="w", text=where or "Not installed",
                               fill=rgb_hex(GREEN) if where else TEXT3, font=k.font(12), tags=self.T())
            e = Entry(k, self.X(300), self.Y(ry + (row_h - 28) / 2), W - 56 - 300 - 90 + 28, 28, self.PANEL_RGB,
                      text=folder, font=k.font(12.5), tags=self.T())
            self.entries.append(e)
            self.folder_entries[name] = e
            Button(k, self.X(W - 28 - 12 - 60), self.Y(ry + (row_h - 26) / 2), 60, 26, "Reset", "plain",
                   font=k.font(12), command=lambda n=name: self._reset_folder(n), tags=self.T())
            if i < rows - 1:
                self.c.create_line(self.X(44), self.Y(ry + row_h), self.X(W - 44), self.Y(ry + row_h), fill="#45454A",
                                   tags=self.T())

    def _set_liv_dev(self, dev):
        if dev != self.liv_dev:
            self._read_fields()
            self.liv_dev = dev
            self._draw()

    def _reset_folder(self, name):
        overrides = dict(self.app.cfg.get("folder_overrides", {}))
        overrides.pop(name, None)
        self.folder_values.pop(name, None)
        if name in self.folder_entries:
            comm = self.v.get("community_path") or self.app.cfg.get("community_path")
            self.folder_entries[name].set(lcore.resolve_folder(name, comm, overrides)[0])

    def _fix_long_paths(self):
        if not lcore.IS_WINDOWS:
            self.app.alert("Windows only", "This setting only exists on Windows.")
            return
        self.app.confirm("Enable long file paths?",
                         "Some liveries have very deep folder paths that Windows refuses to copy. This turns on "
                         "Windows' LongPathsEnabled setting. Windows will ask for administrator permission.",
                         "Enable", lambda: self.app.alert(
                             "Long paths", "Done - restart your PC for it to take full effect."
                             if lcore.enable_long_paths() else "The change was cancelled or not allowed."))

    def _launch(self, y):
        W = self.W
        self.sec(28, y, "Start MSFS 2024 with")
        self.seg(28, y + 18, W - 56, [("", "Same as version"), ("MS_STORE", "Microsoft Store"), ("STEAM", "Steam"),
                                      ("CUSTOM", "Custom program")], "launch_target")
        y += 70
        if self.v.get("launch_target") == "CUSTOM":
            self.sec(28, y, "Program")
            self.field("launch_exe", 28, y + 18, W - 56 - 110, "C:\\…\\FlightSimulator2024.exe")
            self.btn(W - 28 - 100, y + 18, 100, "Browse…", self._browse_exe)
            y += 70
        self.group(28, y, W - 56, 3 * 54)
        rows = (("fast_launch", "Fast launch", "Skip the intro videos (-FastLaunch)"),
                ("ask_preset_on_launch", "Choose a preset before launch",
                 "Shows the preset list when you click Launch MSFS"),
                ("close_after_launch", "Close Addon Manager after launch", ""))
        for i, (key, label, detail) in enumerate(rows):
            if i:
                self.c.create_line(self.X(44), self.Y(y + i * 54), self.X(W - 44), self.Y(y + i * 54), fill="#45454A",
                                   tags=self.T())
            self.switch(44, y + i * 54 + 9, W - 88, key, label, detail)

    def _backup(self, y):
        W = self.W
        self.txt(28, y, "Backs up your settings: presets, tags, dependencies, captions and folders (not the add-ons "
                        "themselves).", 12, TEXT2, width=W - 56)
        y += 46
        self.sec(28, y, "Backup folder")
        self.field("backup_dir", 28, y + 18, W - 56 - 110, "Choose a folder")
        self.btn(W - 28 - 100, y + 18, 100, "Browse…", lambda: self._browse("backup_dir", "Choose a backup folder"))
        y += 70
        self.sec(28, y, "Automatic backup")
        self.seg(28, y + 18, W - 56, [(0, "Off"), (1, "Daily"), (7, "Weekly"), (30, "Monthly")], "backup_days")
        last = self.app.cfg.get("last_backup")
        if last:
            self.txt(28, y + 60, "Last backup: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(last)), 11.5, TEXT3)
        y += 96
        self.btn(28, y, 140, "Back Up Now", self._backup_now)
        self.btn(176, y, 140, "Restore…", self._restore)
        self.btn(324, y, 190, "Open Settings Folder", lambda: open_in_explorer(core.app_data_dir()))

    # ---- actions
    def _browse(self, key, title):
        self._read_fields()
        d = filedialog.askdirectory(parent=self.app.root, title=title, initialdir=self.v.get(key) or None)
        if d:
            self.v[key] = os.path.normpath(d)
        self._draw()

    def _browse_exe(self):
        self._read_fields()
        f = filedialog.askopenfilename(parent=self.app.root, title="Program that starts MSFS 2024",
                                       filetypes=[("Programs", "*.exe *.bat"), ("All files", "*.*")])
        if f:
            self.v["launch_exe"] = os.path.normpath(f)
        self._draw()

    def _detect(self):
        self._read_fields()
        path, found = core.detect_community(self.v["sim_version"] if self.v["sim_version"] != "CUSTOM" else "")
        if path:
            self.v["community_path"], self.v["sim_version"] = path, found
            self._draw()
        else:
            self.app.alert("Couldn't find it", "The Community folder couldn't be found automatically. Use Browse….")

    def _add_root(self):
        self._read_fields()
        d = filedialog.askdirectory(parent=self.app.root, title="Choose a folder that holds your add-ons")
        if d:
            d = os.path.normpath(d)
            comm = self.v.get("community_path") or ""
            if comm and (core.under(d, comm) or core.under(comm, d)):
                self.app.alert("Not the Community folder", "Your library must be a separate folder.")
            elif any(core.under(d, r) or core.under(r, d) for r in self.v["library_roots"]):
                self.app.alert("Already included", "That folder is inside (or contains) one of your library folders.")
            else:
                self.v["library_roots"].append(d)
        self._draw()

    def _remove_root(self, r):
        on = [a for a in self.app.addons if a.enabled and core.under(a.path, r)]
        if on:
            self.app.alert("Add-ons are in Community", f"{len(on)} add-ons in this folder are in Community. Remove them "
                           "first, or their "
                           "links stay in Community.")
            return
        self._read_fields()
        self.v["library_roots"] = [x for x in self.v["library_roots"] if x != r]
        self._draw()

    def _backup_now(self):
        self._read_fields()
        folder = self.v.get("backup_dir")
        if not folder:
            self.app.alert("No backup folder", "Choose a backup folder first.")
            return
        try:
            out = core.backup_config(self.app.cfg, folder)
            self.app.cfg["last_backup"] = time.time()
            self.app.save()
            self.app.alert("Backed up", out)
        except OSError as e:
            self.app.alert("Backup failed", str(e))

    def _restore(self):
        f = filedialog.askopenfilename(parent=self.app.root, title="Choose a settings backup",
                                       initialdir=self.v.get("backup_dir") or None,
                                       filetypes=[("Addon Manager backup", "*.zip")])
        if not f:
            return

        def go():
            try:
                self.app.cfg = core.restore_config(f)
            except (OSError, ValueError, KeyError) as e:
                self.app.alert("Couldn't restore", str(e))
                return
            self.close()
            self.app.refresh(full=True)
        self.app.confirm("Restore settings?", "Your current presets, tags and settings are replaced by the backup.",
                         "Restore", go, danger=True)

    def save(self):
        self._read_fields()
        v, cfg, app = self.v, self.app.cfg, self.app
        comm = v.get("community_path") or ""
        if comm and not os.path.isdir(comm):
            app.alert("Folder not found", "That Community folder doesn't exist.")
            return
        community = v.get("community_path") or ""
        old = cfg.get("folder_overrides", {})
        overrides = {}
        for name in lcore.AIRCRAFT:
            val = (self.folder_values[name] if name in self.folder_values else old.get(name, "")).strip()
            if val and val != lcore.resolve_folder(name, community, {})[0]:
                overrides[name] = val
        cfg["folder_overrides"] = overrides
        changed_link_type = v.get("link_type") != cfg.get("link_type")
        dest_keys = ("install_path", "separate_install_folders", "install_paths")
        moved_dest = any(v.get(k_) != cfg.get(k_) for k_ in dest_keys)
        if moved_dest:   # keep every folder used so far in the scan, so liveries left behind still show
            past = list(cfg.get("past_install_paths") or [])
            for p in [cfg.get("install_path"), *(cfg.get("install_paths") or {}).values()]:
                if p and p not in past:
                    past.append(p)
            cfg["past_install_paths"] = past
        for k_, val in v.items():
            if k_ == "backup_days":
                val = int(val or 0)
            cfg[k_] = val
        app.save()
        self.close()
        for sh in app.sheets:            # an open installer shows the new destination
            if isinstance(sh, InstallSheet):
                sh.show_dest()
        if moved_dest:
            app.offer_move()             # move liveries to the new folder (or just rescan)
        else:
            app.refresh(full=True)
        if changed_link_type and any(a.enabled for a in app.addons):
            app.alert("Link type changed", "New links use the new type. Add-ons already on keep their current links "
                      "(both work) until you switch them off and on again.")


# ======================================================================
# Liveries: install (ported from MSFS Livery Manager)
# ======================================================================

class InstallSheet(Sheet):
    W, H0 = 640, 532
    R = 54                                       # row height in the options group

    def __init__(self, app, initial: list[str], fallback: str | None = None):
        self.H = self.H0 + self.R
        super().__init__(app, self.W, self.H, closable=True)
        self.items: list[str] = []
        self.checking = 0                        # drops still being checked for non-livery add-ons
        self.busy = False
        cur = app.liv_sel() if app.liv_sel() in app.visible_aircraft() else "Ask me"
        self.fallback = fallback or cur
        self.text(28, 24, "Install Liveries", 20, kind="semibold")
        self.text(28, 56, "Each livery is matched to its aircraft and variant automatically.", 13, TEXT2)
        self.button(self.W - 28 - 30, 22, 30, 30, "", "plain", icon_name="close", command=self.try_close)
        self.list_tag = self.kit.tag("list")
        self.zone_y, self.zone_h = 90, 150
        self._draw_zone()
        by = self.zone_y + self.zone_h + 12
        self.button(28, by, 112, 32, "Add Files…", "glass", command=self.browse_zips)
        self.button(148, by, 120, 32, "Add Folder…", "glass", command=self.browse_folder)
        self.button(276, by, 100, 32, "Add .ini…", "glass", command=self.browse_ini)
        self.button(self.W - 28 - 80, by, 80, 32, "Clear", "plain", command=self.clear)

        gy = by + 48
        R = self.R
        self.group(28, gy, self.W - 56, R * 2)
        # row 1 - where unrecognised liveries go
        self.text(44, gy + 18, "Unrecognised liveries & .ini files", 13)
        self.fb_btn = None
        self._draw_fallback(gy)
        # row 2 - where they're installed (chosen in Settings → Liveries)
        self.separator(44, gy + R, self.W - 88)
        self.text(44, gy + R + 9, "Installs to", 13)
        self.dest_text = self.text(44, gy + R + 29, "", 11.5, TEXT3)
        self.button(self.W - 28 - 16 - 150, gy + R + 12, 150, 30, "Change in Settings…", "glass",
                    font=self.kit.font(12.5), command=self._open_settings)
        self.show_dest()

        py = gy + 2 * R + 18
        self.progress = Progress(self.kit, self.X(28), self.Y(py), self.W - 56, tags=(self.tag,))
        self.status = self.text(28, py + 14, "Ready.", 12, TEXT2)
        self.install_btn = self.button(self.W - 28 - 140, self.H - 58, 140, 36, "Install", "primary",
                                       command=self.start)
        self.close_btn = self.button(self.W - 28 - 140 - 10 - 96, self.H - 58, 96, 36, "Close", "glass",
                                     command=self.try_close)
        self.add(initial)

    # ---- drawing
    def _draw_zone(self):
        s = self.kit.s
        w, h = self.W - 56, self.zone_h

        def zone():
            img = rounded(s(w), s(h), s(14), (255, 255, 255, 10))
            d = ImageDraw.Draw(img)
            dash, gap, r = s(8), s(6), s(14)
            col = (255, 255, 255, 60)
            for x in range(int(r), int(s(w) - r), dash + gap):  # dashed edge
                d.line([(x, 1), (min(x + dash, s(w) - r), 1)], fill=col, width=max(1, s(1.2)))
                d.line([(x, s(h) - 2), (min(x + dash, s(w) - r), s(h) - 2)], fill=col, width=max(1, s(1.2)))
            for y in range(int(r), int(s(h) - r), dash + gap):
                d.line([(1, y), (1, min(y + dash, s(h) - r))], fill=col, width=max(1, s(1.2)))
                d.line([(s(w) - 2, y), (s(w) - 2, min(y + dash, s(h) - r))], fill=col, width=max(1, s(1.2)))
            for bb, st in (((0, 0, 2 * r, 2 * r), 180), ((s(w) - 2 * r - 1, 0, s(w) - 1, 2 * r), 270),
                           ((0, s(h) - 2 * r - 1, 2 * r, s(h) - 1), 90),
                           ((s(w) - 2 * r - 1, s(h) - 2 * r - 1, s(w) - 1, s(h) - 1), 0)):
                d.arc(bb, st, st + 90, fill=col, width=max(1, s(1.2)))
            return img
        img = self.kit.photo(("zone", w, h), zone)
        self.c.create_image(self.X(28), self.Y(self.zone_y), anchor="nw", image=img, tags=(self.tag,))

    def _render_list(self):
        s = self.kit.s
        self.c.delete(self.list_tag)
        tags = (self.tag, self.list_tag)
        if not self.items:
            tray = self.kit.photo(("ico", "tray", 38, (150, 152, 166)), lambda: icon("tray", s(38), (150, 152, 166), 1.4))
            cx, cy = self.X(self.W / 2), self.Y(self.zone_y + self.zone_h / 2)
            self.c.create_image(cx, cy - s(26), image=tray, tags=tags)
            msg = ("Drop livery archives, folders or .ini files here" if self.app.dnd_ok
                   else "Add livery archives (.zip, .7z, .rar), folders or .ini files")
            self.c.create_text(cx, cy + s(14), text=msg, fill=TEXT, font=self.kit.font(14, kind="semibold"), tags=tags)
            self.c.create_text(cx, cy + s(36), text="Zip, 7z and rar work - packs with several liveries and zips inside zips too.",
                               fill=TEXT3, font=self.kit.font(12), tags=tags)
            return
        maxrows = 4
        for i, p in enumerate(self.items[:maxrows]):
            y = self.zone_y + 14 + i * 30
            kind = "folder" if os.path.isdir(p) else ("ini" if p.lower().endswith(".ini") else "zip")
            badge = {"folder": "FOLDER", "zip": "ZIP", "ini": "INI"}[kind]
            self.c.create_text(self.X(46), self.Y(y + 13), anchor="w", text=badge, fill=rgb_hex((100, 170, 255)),
                               font=self.kit.font(10, "bold"), tags=tags)
            self.c.create_text(self.X(104), self.Y(y + 13), anchor="w",
                               text=self.kit.truncate(os.path.basename(p), self.kit.font(13), s(self.W - 200)),
                               fill=TEXT, font=self.kit.font(13), tags=tags)
            Button(self.kit, self.X(self.W - 28 - 40), self.Y(y + 1), 24, 24, "", "plain", icon_name="close",
                   icon_size=12, command=lambda pp=p: self.remove(pp), tags=tags)
        if len(self.items) > maxrows:
            self.c.create_text(self.X(46), self.Y(self.zone_y + 14 + maxrows * 30 + 6), anchor="w",
                               text=f"+ {len(self.items) - maxrows} more", fill=TEXT2, font=self.kit.font(12),
                               tags=tags)

    def _draw_fallback(self, gy):
        if self.fb_btn:
            self.c.delete(self.fb_btn.tag)
        label = self.fallback
        w = max(110, int(self.kit.font(13).measure(label) / self.kit.scale) + 40)
        self.fb_btn = self.button(self.W - 28 - 12 - w, gy + 10, w, 30, label + "  ▾", "glass",
                                  font=self.kit.font(13),
                                  command=lambda: Popover(self.app, self.X(self.W - 28 - 12 - 230), self.Y(gy + 44),
                                                          ["Ask me"] + self.app.visible_aircraft(), self.fallback,
                                                          lambda o: self._set_fallback(o, gy)))

    def _set_fallback(self, o, gy):
        self.fallback = o
        self._draw_fallback(gy)

    def show_dest(self):
        """One line: where liveries go - a folder, the Community folder, or per developer."""
        cfg = self.app.cfg
        comm = cfg.get("community_path") or ""

        def name(p):
            return "Community folder" if not p or core.norm(p) == core.norm(comm or ".") else p.replace("\\", "/")
        if cfg.get("separate_install_folders"):
            label = "  ·  ".join(f"{lcore.developer_name(d)}: {name(lcore.install_root_for(cfg, d))}"
                                 for d in lcore.DEVELOPERS)
        else:
            label = name(cfg.get("install_path"))
        font, width = self.kit.font(11.5), self.kit.s(self.W - 56 - 32 - 160)
        if font.measure(label) > width:
            label = self.kit.truncate(label, font, width)
        try:
            self.c.itemconfigure(self.dest_text, text=label)
        except tk.TclError:
            pass

    def _open_settings(self):
        if self.busy:
            return
        self.app.open_settings()
        sh = self.app.sheets[-1] if self.app.sheets else None
        if isinstance(sh, SettingsSheet):
            sh._set_tab("Liveries")

    def set_status(self, text, frac=None):
        if self not in self.app.sheets:
            return  # sheet already closed
        self.c.itemconfigure(self.status, text=text)
        if frac is not None:
            self.progress.set(frac)

    # ---- items
    def add(self, paths):
        bad = []
        for p in paths:
            p = os.path.normpath(p)
            if os.path.isdir(p) or p.lower().endswith((".zip", ".7z", ".rar", ".ini")):
                if p not in self.items:
                    self.items.append(p)
            else:
                bad.append(os.path.basename(p))
        self._render_list()
        if self.items and not self.busy:
            self.set_status(f"{len(self.items)} item{'s' if len(self.items) != 1 else ''} ready to install.")
        if bad:
            self.set_status("Skipped (not a zip, folder or .ini): " + ", ".join(bad[:3]) + ("…" if len(bad) > 3 else ""))
        new = [os.path.normpath(p) for p in paths if os.path.normpath(p) in self.items]
        if new:
            self._check_not_liveries(new)

    def _check_not_liveries(self, paths):
        """Aircraft, scenery and other add-ons don't belong here: they're taken off the list and offered to the
        add-on installer instead."""
        self.checking += 1

        def done(res):
            self.checking -= 1
            if isinstance(res, Exception) or not res or self not in self.app.sheets:
                return
            for p in res:
                if p in self.items:
                    self.items.remove(p)
            self._render_list()
            names = [f"{f.title}  ({f.ctype})" for fs in res.values() for f in fs]
            shown = "\n".join("•  " + n for n in names[:6]) + (f"\n…and {len(names) - 6} more" if len(names) > 6 else "")
            paths_ = list(res)
            self.set_status(f"{len(self.items)} item{'s' if len(self.items) != 1 else ''} ready to install."
                            if self.items else "Only liveries can be installed here.")

            def to_addons():
                if not self.items:
                    self.close()
                self.app.open_addon_installer(paths_)
            self.app.confirm(f"{'That is' if len(names) == 1 else 'These are'} not a livery", shown + "\n\nOnly "
                             "liveries install here. Install " + ("it" if len(names) == 1 else "them") +
                             " as an add-on instead, into a folder of your library?", "As Add-on", to_addons,
                             cancel_text="Leave Out")
        self.app.bg(lambda: core.non_livery_drops(paths), done)

    def remove(self, p):
        if not self.busy and p in self.items:
            self.items.remove(p)
            self._render_list()

    def clear(self):
        if not self.busy:
            self.items.clear()
            self.progress.set(0)
            self.set_status("Ready.")
            self._render_list()

    def _initialdir(self):
        return self.app.cfg.get("last_browse_dir") or os.path.expanduser("~")

    def _remember(self, path):
        self.app.cfg["last_browse_dir"] = os.path.dirname(path) if os.path.isfile(path) else path
        self.app.save()

    def browse_zips(self):
        f = filedialog.askopenfilenames(parent=self.app.root, title="Select livery archives",
                                        initialdir=self._initialdir(),
                                        filetypes=[("Livery archives", "*.zip *.7z *.rar"), ("All files", "*.*")])
        if f:
            self._remember(f[0])
            self.add(list(f))

    def browse_folder(self):
        d = filedialog.askdirectory(parent=self.app.root, title="Select a livery folder", initialdir=self._initialdir())
        if d:
            self._remember(d)
            self.add([d])

    def browse_ini(self):
        f = filedialog.askopenfilenames(parent=self.app.root, title="Select options files",
                                        initialdir=self._initialdir(), filetypes=[("Options files", "*.ini")])
        if f:
            self._remember(f[0])
            self.add(list(f))

    def try_close(self):
        if self.busy:
            self.set_status("Installing… please wait for it to finish.")
            return
        self.close()

    def close(self):
        super().close()
        _cleanup_unpacked_later(self.app)

    # ---- install
    def start(self):
        if self.busy:
            return
        if self.checking:                        # still checking what was dropped: try again in a moment
            self.set_status("Checking what you added…")
            self.app.root.after(300, self.start)
            return
        if not self.items:
            self.set_status("Add some livery archives or folders first.")
            return
        community = self.app.cfg.get("community_path")
        if not community or not os.path.isdir(community):
            self.set_status("Community folder not found - check Settings.")
            return
        opts = lcore.InstallOptions(
            community=community, sim_version=self.app.cfg.get("sim_version", ""),
            fallback_aircraft=self.fallback if self.fallback in lcore.AIRCRAFT else None,
            installed_aircraft=self.app.install_allowed(),
            folder_overrides=self.app.cfg.get("folder_overrides", {}),
            install_root=community,
            install_roots={d: lcore.install_root_for(self.app.cfg, d) for d in lcore.DEVELOPERS},
            existing=list(self.app.liveries))
        self._set_busy(True)
        self.t0 = time.time()
        threading.Thread(target=self._worker, args=(list(self.items), opts), daemon=True).start()

    def _set_busy(self, busy):
        self.busy = busy
        self.closable = not busy
        self.install_btn.set_text("Installing…" if busy else "Install")
        self.install_btn.set_enabled(not busy)
        self.close_btn.set_enabled(not busy)

    def _ask(self, name):
        result, done = {"value": None}, threading.Event()
        self.app.ui(lambda: PickAircraftSheet(self.app, name, result, done))
        done.wait()
        return result["value"]

    def _ask_dupes(self, labels):
        """From the install thread: some liveries are installed already - replace them or skip them?"""
        result, done = {"value": "skip"}, threading.Event()

        def show():
            n = len(labels)
            shown = "\n".join("•  " + x for x in labels[:6]) + (f"\n…and {n - 6} more" if n > 6 else "")
            self.app.confirm(f"{'This livery is' if n == 1 else f'{n} liveries are'} already installed", shown +
                             "\n\nReplace replaces the installed copy (also a hidden one, or one in another "
                             "install folder). Skip leaves them as they are; everything else still installs.",
                             "Replace", lambda: result.__setitem__("value", "replace"), cancel_text="Skip")
            sh = self.app.sheets[-1] if self.app.sheets else None
            if sh is not None:      # however it closes, the install goes on (closing = Skip)
                sh.on_close = lambda: self.app.root.after(50, done.set)
            else:
                done.set()
        self.app.ui(show)
        done.wait()
        return result["value"]

    def _worker(self, items, opts):
        try:
            report = lcore.install_paths(items, opts, lambda p, m: self.app.ui(lambda: self.set_status(m, p)),
                                        self._ask, self._ask_dupes)
        except Exception as e:  # noqa: BLE001
            report = lcore.InstallReport(errors=[f"Unexpected error: {e}"])
        self.app.ui(lambda: self._finish(report))

    def _finish(self, report: lcore.InstallReport):
        self._set_busy(False)
        n = len(report.installed) + len(report.replaced)
        ok = n or report.configs
        self.set_status((f"Installed {n} {'livery' if n == 1 else 'liveries'}." if n else "Done.")
                        if ok else "Nothing was installed.", 1.0 if ok else 0)
        if ok and not report.errors:
            self.items.clear()
            self._render_list()
        self.app.alert("Installation complete" if ok and not report.errors else "Installation finished with issues",
                       report.summary())
        t0 = getattr(self, "t0", time.time())
        self.app.refresh(full=True, after=lambda: self.app.relink_new_installs(t0))


class PickAircraftSheet(Sheet):
    def __init__(self, app, livery_name: str, result: dict, done: threading.Event):
        names = app.visible_aircraft()
        rows = math.ceil(len(names) / 3)
        h = 170 + rows * 42
        super().__init__(app, 520, h, closable=False)
        self.result, self.done = result, done
        self.text(28, 24, "Which aircraft is this livery for?", 17, kind="semibold")
        self.text(28, 54, livery_name, 13, TEXT2, width=464)
        for i, n in enumerate(names):
            r, c = divmod(i, 3)
            self.button(28 + c * 158, 92 + r * 42, 150, 34, n, "glass",
                        command=lambda nn=n: self.finish(nn))
        self.button(520 - 28 - 96, h - 56, 96, 34, "Skip", "plain", command=lambda: self.finish(None))

    def finish(self, v):
        self.result["value"] = v
        self.close()
        self.done.set()
