"""
MSFS Addon Manager - main window.

Same glass look as MSFS Livery Manager: one canvas, a dark wallpaper, translucent panels and
cards, and dialogs drawn as glass sheets over a dimmed window.

Run:  python app.py        Needs: Pillow
"""

from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageFilter, ImageTk

import core
import livery_core as lcore
import sheets
from liveries import LIV, LIV_ROW_H, LDEV, LiveryMixin, Root
from kit import (ACCENT, AMBER, BLUE_TEXT, GREEN, ORANGE, RED, TEXT, TEXT2, TEXT3, Button, Entry, UIKit,
                 Toggle, app_badge, glass, hex_rgb, icon, make_wallpaper, open_in_explorer, resource_path,
                 rgb_hex, rounded, round_thumb, shadow)

SIDEBAR_W = 252
CARD_MIN, CARD_EXTRA, CARD_GAP = 250, 152, 18     # cards stretch to fill the row
TILE_MIN, TILE_GAP = 184, 14
ROW_H = 44
BAY_H, BAY_HEAD, BAY_GUTTER = 52, 48, 20
SIDE_ROW, SIDE_HEAD, SIDE_FOOT = 34, 42, 146   # sidebar row, heading (20 above + 8 below), footer
INSP_W = 320          # details panel on the right (unscaled)
INSP_MIN_LIST = 560   # the panel only opens when the list keeps at least this much room
NAME_MIN = 240            # the list never squeezes an add-on's name below this

# views
ALL, ON, OFF, ALWAYS, DUPES, COMMUNITY, DEPS = "all", "on", "off", "always", "dupes", "community", "deps"
MISSING = "missing"
ATTN = "attention"                      # missing libraries + same-name duplicates
SHOWS = {"Any": None, "Always on": "persistent", "Never enable": "never"}
LMV = "livery-manager"
TYPE = "type:"
TYPE_ICONS = {"Aircraft": "plane", "Livery": "tag", "Scenery": "pin", "Library": "box", "Utility": "gear",
              "Other": "layers"}
LM_PURPLE = (191, 90, 242)
FOLDER, PRESET = "folder:", "preset:"

IN_C, OUT_C = "In Community", "Not in Community"
BUILDS = {"MSFS 2024": "2024", "MSFS 2020": "2020"}
SORTS = {"name": "Name", "developer": "Developer", "recent": "Recently added", "size": "Size", "type": "Type"}


class Menu:
    """Glass drop-down menu. entries: (label, command[, style]) or None for a divider.
    style: 'danger', ('check', bool) or 'header'."""

    def __init__(self, app: "App", x, y, entries, width=250, align="left"):
        self.app, self.c, self.kit = app, app.c, app.kit
        s = self.kit.s
        self.tag = self.kit.tag("pop")
        W, H = app.size()
        catcher = self.kit.photo(("catch", W, H), lambda: Image.new("RGBA", (W, H), (0, 0, 0, 1)), slot="catch")
        self.c.create_image(0, 0, anchor="nw", image=catcher, tags=(self.tag, "pop"))
        self.c.tag_bind(self.tag, "<Button-1>", lambda e: None)
        rows = [(e, 10 if e is None else (24 if len(e) > 2 and e[2] == "header" else 30)) for e in entries]
        h = sum(r for _, r in rows) + 12
        if align == "right":
            x -= s(width)
        x = max(s(8), min(x, W - s(width) - s(8)))
        if y + s(h) > H - s(10):
            y = max(s(10), H - s(h) - s(10))
        img = self.kit.photo(("pop", width, h), lambda: glass(s(width), s(h), s(12), 245, 50, (48, 48, 52),
                                                               (s(18), 140, s(8))))
        pad = (img.width() - s(width)) // 2
        self.c.create_image(x - pad, y - pad, anchor="nw", image=img, tags=(self.tag, "pop"))
        cid = self.c.find_withtag(self.tag)[0]
        self.c.tag_bind(cid, "<Button-1>", lambda e: self.close())
        yy = y + s(6)
        for e, rh in rows:
            if e is None:
                self.c.create_line(x + s(14), yy + s(5), x + s(width - 14), yy + s(5), fill="#2A2E35",
                                   tags=(self.tag, "pop"))
            elif len(e) > 2 and e[2] == "header":
                self.c.create_text(x + s(16), yy + s(14), anchor="w", text=e[0].upper(), fill=TEXT3,
                                   font=self.kit.font(10, "bold"), tags=(self.tag, "pop"))
            else:
                label, cmd = e[0], e[1]
                style = e[2] if len(e) > 2 else None
                b = Button(self.kit, x + s(6), yy, width - 12, rh - 2, label, "row", align="left", radius=7,
                           font=self.kit.font(13), command=lambda c=cmd: (self.close(), c and c()),
                           tags=(self.tag, "pop"))
                if style == "danger":
                    self.c.itemconfigure(b.text_item, fill="#FF9A80")
                if isinstance(style, tuple) and style[0] == "check" and style[1]:
                    ic = self.kit.photo(("ico", "check", 14, ACCENT), lambda: icon("check", s(14), ACCENT))
                    self.c.create_image(x + s(width - 26), yy + s(rh / 2 - 1), image=ic, tags=(self.tag, "pop"))
            yy += s(rh)

    def close(self):
        self.c.delete(self.tag)


class App(LiveryMixin):
    def __init__(self):
        if core.IS_WINDOWS:
            try:
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # Per-Monitor V2
            except Exception:  # noqa: BLE001
                try:
                    ctypes.windll.shcore.SetProcessDpiAwareness(2)
                except Exception:  # noqa: BLE001
                    pass
        self.root = Root()                  # Tk window with drag & drop (when tkdnd loads)
        self.root.title(core.APP_NAME)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.update_file: str | None = None      # a downloaded update, installed when the app closes
        self.update_busy = False
        self.root.configure(bg="#16181C")
        try:
            self.root.iconbitmap(resource_path("icon.ico"))
        except Exception:  # noqa: BLE001
            pass
        self.c = tk.Canvas(self.root, highlightthickness=0, bd=0, bg="#16181C")
        self.c.pack(fill="both", expand=True)
        self.kit = UIKit(self.root, self.c)
        dpi = self._window_dpi()
        if dpi:
            self.kit.scale = max(1.0, dpi / 96.0)
        self._pending_scale = None
        s = self.kit.s
        self.root.geometry(f"{s(1360)}x{s(880)}")
        self.root.minsize(s(1100), s(720))
        self._dark_titlebar()

        self.cfg = core.load_config()
        self.addons: list[core.Addon] = []
        self.by_key: dict[str, core.Addon] = {}
        self.folders: list[str] = []
        self.community: list[core.CommunityItem] = []
        self.view = self.cfg.get("last_view") or ALL
        self.type_filter = "Any"
        self.tag_filter = "Any"
        self.show_filter = "Any"
        self.status_job = None
        self.build_filter = "Any"
        self.comm_filter = "All"
        self.search_text = ""
        self.pick: dict | None = None
        self.status_text = "Ready."
        self.scroll_y = 0
        self.side_scroll = 0
        self.content_h = 0
        self.sheets: list = []
        self.thumb_photos: dict = {}
        self.thumb_paths: dict[str, str] = {}      # addon path -> thumbnail ('' = none)
        self.thumb_jobs: queue.Queue = queue.Queue()
        self.ui_queue: queue.Queue = queue.Queue()
        self.grid_gen = 0
        self.size_cache = (0, 0)
        self.wall_src = make_wallpaper()
        self.busy = False
        self.warned_sim = False
        self.scan_token = 0
        self.items: list = []
        self.sel: set[str] = set()          # multi-select (add-on keys)
        self._drag = None                   # add-ons being dragged between the bays
        self.inspect_key: str | None = None # add-on shown in the details panel
        self.cursor_key: str | None = None  # keyboard position in the list
        self.flash: set[str] = set()        # add-ons just switched (highlighted for a moment)
        self.sel_anchor: str | None = None  # for Shift+click ranges
        self.undo_stack: list = []          # [(label, keys in Community before)]
        self.problems: dict = {}            # key -> [(dependency, 'off' | 'missing')]
        self.lm_dirs: list[str] = []        # MSFS Livery Manager install folders
        self.official_names: set[str] = set()
        self._sig = None                    # folder fingerprint for auto-refresh
        self.pos: list = []
        self.folded_groups: set[str] = set()

        self.c.bind("<Configure>", self._on_configure)
        self.c.bind("<B1-Motion>", lambda e: self.drag_motion(self.c.canvasx(e.x), self.c.canvasy(e.y)), add="+")
        self.c.bind("<ButtonRelease-1>", lambda e: self.drag_release(self.c.canvasx(e.x), self.c.canvasy(e.y)),
                    add="+")
        self.root.bind("<Configure>", self._on_root_configure, add="+")
        self.root.bind_all("<MouseWheel>", self._on_wheel)
        self.root.bind_all("<Button-4>", lambda e: self._wheel_at(e, -120))
        self.root.bind_all("<Button-5>", lambda e: self._wheel_at(e, 120))
        self.root.bind("<Escape>", self._escape)
        self.root.bind("<Control-f>", lambda e: hasattr(self, "search") and self.search.entry.focus_set())
        self.root.bind("<F5>", lambda e: self.refresh(full=True))
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Up>", lambda e: self._key_move(-1))
        self.root.bind("<Down>", lambda e: self._key_move(1))
        self.root.bind("<space>", self._key_space)
        self.root.bind("<Return>", self._key_enter)
        self.root.bind("<Control-f>", self._key_find)
        self.root.bind("<Control-F>", self._key_find)
        self.root.bind("<Control-Z>", lambda e: self.undo())
        self.root.bind("<Control-a>", self._select_all_key)
        threading.Thread(target=self._watch_folders, daemon=True).start()
        self._liv_init()
        threading.Thread(target=self._thumb_worker, daemon=True).start()
        threading.Thread(target=core.prune_thumb_cache, daemon=True).start()
        threading.Thread(target=lambda: __import__("archives").cleanup(), daemon=True).start()   # leftovers
        self.root.after(30, self._pump)
        self.root.after(200, self.first_run)

    # ================================================== basics
    def _dark_titlebar(self):
        if not core.IS_WINDOWS:
            return
        try:
            self.root.update()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            val = ctypes.c_int(1)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                    break
        except Exception:  # noqa: BLE001
            pass

    def _window_dpi(self):
        if not core.IS_WINDOWS:
            return None
        try:
            u = ctypes.windll.user32
            return int(u.GetDpiForWindow(u.GetParent(self.root.winfo_id()) or self.root.winfo_id())) or None
        except Exception:  # noqa: BLE001
            return None

    def _on_root_configure(self, e):
        if e.widget is not self.root:
            return
        if getattr(self, "_dpi_job", None):
            self.root.after_cancel(self._dpi_job)
        self._dpi_job = self.root.after(200, self._check_dpi)

    def _check_dpi(self):
        self._dpi_job = None
        dpi = self._window_dpi()
        if dpi:
            self.set_scale(max(1.0, dpi / 96.0))

    def set_scale(self, new):
        if abs(new - self.kit.scale) < 0.01:
            return
        if self.sheets:
            self._pending_scale = new
            return
        self._pending_scale = None
        k = self.kit
        ratio = new / k.scale
        k.scale = new
        k._imgs.clear()
        k._slots.clear()
        k._fonts.clear()
        self.thumb_photos.clear()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        self.root.minsize(k.s(1100), k.s(720))
        self.root.geometry(f"{int(w * ratio)}x{int(h * ratio)}")
        self.size_cache = None
        self.root.update_idletasks()
        self.layout()

    def size(self):
        return max(1, self.c.winfo_width()), max(1, self.c.winfo_height())

    def ui(self, fn):
        self.ui_queue.put(fn)

    def _pump(self):
        try:
            while True:
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
        self.root.after(30, self._pump)

    def bg(self, work, done=None):
        """Run work() in a thread; done(result) back on the UI thread."""
        def run():
            try:
                r = work()
            except Exception as e:  # noqa: BLE001
                r = e
            if done:
                self.ui(lambda: done(r))
        threading.Thread(target=run, daemon=True).start()

    def dim_image(self, W, H):
        return self.kit.photo(("dim", W, H), lambda: Image.new("RGBA", (W, H), (0, 0, 0, 140)), slot="dim")

    def wallpaper_at(self, x, y):
        W, H = self.size()
        return self.wall.getpixel((max(0, min(W - 1, int(x))), max(0, min(H - 1, int(y)))))[:3]

    def _escape(self, _e=None):
        pops = self.c.find_withtag("pop")
        if pops:
            self.c.delete("pop")
            return
        if self.sheets and self.sheets[-1].closable:
            self.sheets[-1].close()
        elif self.pick:
            self.end_pick(False)
        elif isinstance(self.root.focus_get(), tk.Entry):
            self.c.focus_set()
        elif self.insp:
            self.close_inspector()
        elif self.sel:
            self.clear_selection()
        elif self.liv_picked:
            self.liv_clear_picked()

    def save(self):
        core.save_config(self.cfg)

    def mainloop(self):
        self.root.mainloop()

    def quit(self):
        if self.update_file:                     # "Later": finish the update now that the app closes
            try:
                core.install_update(self.update_file)
            except OSError:
                pass
        self.root.destroy()

    # ================================================== updates
    def check_updates(self, manual=False):
        """Ask GitHub for the newest build. Quietly at start; with an answer either way when asked."""
        if self.update_busy:
            return
        if manual:
            self.set_status("Checking for updates…")

        def work():
            return core.check_update()

        def done(r):
            if isinstance(r, Exception):
                if manual:
                    self.alert("Couldn't check for updates", "GitHub couldn't be reached. Check your internet "
                               f"connection and try again.\n\n{r}")
                    self.set_status("Couldn't check for updates.")
                return
            if r is None:
                if manual:
                    b, when = core.build_stamp()
                    self.set_status("You have the newest version.")
                    self.alert("You're up to date", "This is the newest build" + (f" ({b}, {when})." if b else ".")
                               if core.is_frozen() else "You're running from source - nothing to update.")
                return
            self.offer_update(r)
        self.bg(work, done)

    def offer_update(self, info):
        if self.sheets:                          # don't interrupt a dialog: ask once it's closed
            self.root.after(4000, lambda: self.offer_update(info))
            return
        what = f"\n\nWhat's new: {info['notes']}" if info.get("notes") else ""
        size = f" ({core.human_size(info['size'])})" if info.get("size") else ""
        self.confirm("A new version is available", f"Built {info['date']}{size}.{what}\n\nIt downloads in the "
                     "background, then the app restarts. Your settings stay as they are.", "Update Now",
                     lambda: self.start_update(info), cancel_text="Later")

    def start_update(self, info):
        if self.update_busy:
            return
        if not core.is_frozen():
            self.alert("Can't update from source", "Updates replace MSFS Addon Manager.exe - you're running the "
                       "app from its source files. Download the new build from GitHub instead.")
            return
        if not core.can_replace_exe():
            self.alert("Can't update in this folder", "MSFS Addon Manager.exe is in a folder Windows protects "
                       f"({os.path.dirname(sys.executable)}), so it can't replace itself. Move the exe to a folder "
                       "of your own (e.g. Documents), or download the new build from GitHub.")
            return
        self.update_busy = True
        self.set_status("Downloading update…")

        def work():
            return core.download_update(info, lambda f: self.ui(
                lambda: self.set_status(f"Downloading update… {int(f * 100)}%")))

        def done(r):
            self.update_busy = False
            if isinstance(r, Exception):
                self.set_status("The update couldn't be downloaded.")
                self.alert("Couldn't download the update", str(r))
                return
            self.update_file = r
            self.set_status("Update ready - it's installed when the app restarts.")
            self.confirm("Update downloaded", "Restart MSFS Addon Manager now to finish? If you choose Later, it's "
                         "installed when you close the app.", "Restart Now", self.restart_for_update,
                         cancel_text="Later")
        self.bg(work, done)

    def restart_for_update(self):
        if self.busy:                            # an add-on switch is still running
            self.root.after(800, self.restart_for_update)
            return
        try:
            core.install_update(self.update_file)
        except OSError as e:
            self.alert("Couldn't install the update", str(e))
            return
        self.update_file = None
        self.root.destroy()

    # ================================================== data
    def roots(self) -> list[str]:
        r = [p for p in self.cfg["library_roots"] if p]
        # MSFS Livery Manager's install folders (outside Community) show up by themselves, so their
        # packages can be linked into Community - unless they're already inside a library folder.
        for d in self.lm_dirs:
            if not any(core.under(d, x) for x in r):
                r.append(d)
        return r

    def is_lm_root(self, path) -> bool:
        return any(core.norm(path) == core.norm(d) for d in self.lm_dirs) and \
            not any(core.norm(path) == core.norm(r) for r in self.cfg["library_roots"])

    def lm_blocked(self, a, what="moved or deleted") -> bool:
        if a.lm:
            self.alert("Livery package", f"“{self.caption(a)}” holds liveries installed by this app. It can be "
                       f"added to or removed from Community here, but it can't be {what} - manage its liveries "
                       "in the Liveries section instead.")
            return True
        return False

    def refresh(self, after=None, keep_scroll=True, quiet=False, full=False):
        """Rescan the library and Community. full: also rescan liveries even if their folders look unchanged."""
        comm = self.cfg.get("community_path")
        self.scan_token += 1
        token = self.scan_token
        if not quiet:
            self.set_status("Scanning your add-ons…")

        def work():
            lm = core.livery_install_dirs(self.cfg)
            self.lm_dirs = lm
            lcore.tidy_package_titles([p for p in (comm, *lm, *lcore.extra_install_roots(self.cfg)) if p])  # old titles
            addons, folders = core.scan_library(self.roots(), lm)
            items = core.scan_community(comm, addons, self.roots(), lm) if comm else []
            official = set()
            for d in core.official_candidates(comm or ""):
                try:
                    official |= {n.lower() for n in os.listdir(d)}
                except OSError:
                    pass
            installed, livs = self.liv_scan(comm, addons, full)
            return addons, folders, items, lm, official, installed, livs

        def done(r):
            if token != self.scan_token:
                return
            if isinstance(r, Exception):
                self.set_status(f"Scan failed: {r}")
                return
            everything, self.folders, self.community, self.lm_dirs, self.official_names, \
                self.installed_ac, self.liveries = r
            # livery packages live in the Liveries section, not among the add-ons (but they're linked)
            self.all_addons = everything
            self.addons = [a for a in everything if not a.lm]
            self.by_key = {}
            for a in everything:               # duplicates: the one that's on wins the key
                if a.key not in self.by_key or a.enabled:
                    self.by_key[a.key] = a
            self.sel &= set(self.by_key)
            self._check_view()
            self._compute_problems()
            self._sig = self._signature()
            text = after if isinstance(after, str) else None
            if not quiet or text:
                self.status_text = text or f"{len(self.addons)} add-ons in your library"
            self._liv_after_scan()
            self.rebuild(keep_scroll=keep_scroll)
            self._start_sizes()
            self._link_livery_packages()
            if callable(after):
                after()
        self.bg(work, done)

    def rescan_links(self):
        """Quick: only re-read Community (after switching add-ons)."""
        comm = self.cfg.get("community_path")
        self.community = core.scan_community(comm, getattr(self, "all_addons", self.addons), self.roots(),
                                             self.lm_dirs) if comm else []
        self._compute_problems()
        self._sig = self._signature()

    def _compute_problems(self):
        present = {i.name.lower() for i in self.community} | self.official_names
        self.problems = core.missing_deps(self.cfg, self.by_key, present)

    def _signature(self):
        paths = list(self.folders) + [p for p in (self.cfg.get("community_path"),) if p]
        return core.dir_signature(paths)

    def _watch_folders(self):
        """Auto-refresh: when folders change in Explorer (add-ons added, removed, renamed),
        rescan. Checks folder timestamps every few seconds, which costs next to nothing."""
        while True:
            time.sleep(3)
            try:
                if not self.cfg.get("auto_refresh", True) or self._sig is None or self.busy:
                    continue
                sig = self._signature()
                if sig != self._sig:
                    self._sig = sig
                    self.ui(lambda: (not self.busy) and self.refresh(keep_scroll=True, quiet=True))
            except Exception:  # noqa: BLE001
                pass

    def _check_view(self):
        v = self.view
        if v.startswith(PRESET) and v[len(PRESET):] not in self.cfg["presets"]:
            self.view = ALL
        if v.startswith(LIV) and v != LIV + "All" and not v[len(LIV):].startswith(LDEV) and \
                v[len(LIV):] not in lcore.AIRCRAFT:
            self.view = LIV + "All"
        if v.startswith(FOLDER) and v[len(FOLDER):] not in self.folders:
            self.view = ALL

    def size_of(self, a: core.Addon):
        e = self.cfg["sizes"].get(a.path)
        return e[1] if e and e[0] == a.mtime else None

    def _start_sizes(self):
        todo = [a for a in self.addons if self.size_of(a) is None]
        if not todo or getattr(self, "_sizing", False):
            return
        self._sizing = True

        def work():
            for i, a in enumerate(todo):
                self.cfg["sizes"][a.path] = [a.mtime, core.folder_size(a.path)]
                if i % 25 == 24:
                    self.ui(self._update_stats)
            known = {a.path for a in self.addons}
            for p in [p for p in self.cfg["sizes"] if p not in known]:
                self.cfg["sizes"].pop(p, None)
            self.ui(self.save)

        def done(_r):
            self._sizing = False
            self._update_stats()
            if self.cfg.get("sort") == "size":
                self.render_content(keep_scroll=True)
        self.bg(work, done)

    # ---- per add-on settings
    def m(self, a_or_key) -> dict:
        return core.meta(self.cfg, a_or_key if isinstance(a_or_key, str) else a_or_key.key)

    def caption(self, a: core.Addon) -> str:
        c = self.m(a).get("caption") or a.display
        if a.lm:                       # its own section says where it's from
            for suffix in (" (MSFS Livery Manager)", " (PMDG Livery Manager)"):
                if c.endswith(suffix):
                    c = c[:-len(suffix)]
        return c

    def tags_of(self, a) -> list[str]:
        return [t for t in self.m(a).get("tags", []) if t in self.cfg["tags"]]

    def presets_with(self, key) -> list[str]:
        return [p for p, keys in self.cfg["presets"].items() if key in keys]

    # ================================================== filtering
    def view_addons(self) -> list[core.Addon]:
        v = self.view
        show_hidden = self.cfg.get("show_hidden")
        out = []
        q = (self.search.get() if hasattr(self, "search") else self.search_text).strip().lower()
        preset_keys = core.preset_keys(self.cfg, self.by_key, v[len(PRESET):]) \
            if v.startswith(PRESET) and not self.pick else None
        for a in self.addons:
            m = self.m(a)
            if m.get("hidden") and not show_hidden:
                continue
            if v == ON and not a.enabled or v == OFF and a.enabled:
                continue
            if v == ALWAYS and not m.get("persistent"):
                continue
            if v == DUPES and not a.duplicate:
                continue
            if v == MISSING and a.key not in self.problems:
                continue
            if v == ATTN and a.key not in self.problems and not a.duplicate:
                continue
            if SHOWS.get(self.show_filter) and not m.get(SHOWS[self.show_filter]):
                continue
            if v == LMV and not a.lm:
                continue
            if v.startswith(TYPE) and (a.ctype if a.ctype in core.TYPE_FILTERS else "Other") != v[len(TYPE):]:
                continue
            if v.startswith(FOLDER) and not core.under(a.path, v[len(FOLDER):]):
                continue
            if preset_keys is not None and a.key not in preset_keys:
                continue
            if self.pick and self.pick.get("only") and a.key not in self.pick["chosen"]:
                continue
            if self.type_filter != "Any":
                t = a.ctype if a.ctype in core.TYPE_FILTERS else "Other"
                if t != self.type_filter:
                    continue
            if self.tag_filter != "Any" and self.tag_filter not in m.get("tags", []):
                continue
            if self.build_filter != "Any" and a.build != BUILDS[self.build_filter]:
                continue
            if q:
                hay = " ".join([a.name, a.title, a.creator, a.ctype, "msfs " + a.build, m.get("caption", ""), m.get("description", ""),
                                " ".join(m.get("tags", []))]).lower()
                if not all(w in hay for w in q.split()):
                    continue
            out.append(a)
        sort = self.cfg.get("sort", "name")
        if sort == "recent":
            out.sort(key=lambda a: -a.mtime)
        elif sort == "size":
            out.sort(key=lambda a: -(self.size_of(a) or 0))
        elif sort == "type":
            out.sort(key=lambda a: (a.ctype, self.caption(a).lower()))
        elif sort == "developer":     # A-Z by developer, add-ons with no developer last
            out.sort(key=lambda a: (not a.creator.strip(), a.creator.strip().lower(), self.caption(a).lower()))
        else:
            out.sort(key=lambda a: self.caption(a).lower())
        return out

    def is_addon_view(self):
        return self.view not in (COMMUNITY, DEPS) and not self.view.startswith(LIV)

    # ================================================== layout
    def _on_configure(self, e):
        if (e.width, e.height) == self.size_cache:
            return
        self.size_cache = (e.width, e.height)
        if getattr(self, "_resize_job", None):
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(90, self.layout)

    def layout(self):
        W, H = self.size()
        sw, sh = self.wall_src.size
        k = max(W / sw, H / sh)
        self.wall = self.wall_src.resize((int(sw * k) + 1, int(sh * k) + 1), Image.BICUBIC).crop((0, 0, W, H))
        self.wall_photo = ImageTk.PhotoImage(self.wall)
        self.c.delete("wall")
        self.c.delete("toast")
        self.c.create_image(0, 0, anchor="nw", image=self.wall_photo, tags=("wall",))
        self.c.tag_lower("wall")
        self.gx = self.kit.s(SIDEBAR_W + 24 + 20)
        self.gw = W - self.gx - self.kit.s(24)
        self.rebuild(keep_scroll=True)
        for sh_ in self.sheets:
            sh_.recenter()
            self.c.tag_raise(sh_.tag)

    def rebuild(self, keep_scroll=False):
        if hasattr(self, "search"):
            self.search_text = self.search.get()
        for e in getattr(self, "main_entries", []):
            e.destroy()
        self.main_entries = []
        self.c.delete("main")
        self.c.delete("pop")
        self.top_h = self.kit.s(150 if self.view != DEPS else 104)
        if self.is_addon_view() and self.eff_view() == "list":
            self.top_h += self.kit.s(30)
        W, _ = self.size()
        full = W - self.gx - self.kit.s(24)
        self.insp = self._inspected(full)
        self.gw = full - self.kit.s(INSP_W + 16) if self.insp else full
        self._build_sidebar()
        self._build_toolbar()
        self.render_content(keep_scroll=keep_scroll)
        if self.insp:
            self._build_inspector(self.insp)
        self._hide_main_entries(bool(self.sheets))

    # ================================================== sidebar
    def _side_rows(self):
        """Everything listed in the sidebar, top to bottom: (kind, label, view, right, depth, extra)."""
        rows = []
        n_on = sum(a.enabled for a in self.addons)
        n_attn = sum(1 for a in self.addons if a.key in self.problems or a.duplicate)
        rows.append(("mode", "ADD-ONS"))
        rows.append(("item", "All add-ons", ALL, (n_on, len(self.addons)) if self.addons else "", 0, "bays"))
        shown = [a for a in self.addons if self.cfg.get("show_hidden") or not self.m(a).get("hidden")]
        by_type = {}
        for a in shown:
            t = a.ctype if a.ctype in core.TYPE_FILTERS else "Other"
            by_type.setdefault(t, []).append(a)
        by_types = self.cfg.get("sidebar_mode") == "types"
        if by_type and by_types:
            for t in core.TYPE_FILTERS:
                if t in by_type and t != "Livery":          # livery packs are listed under LIVERIES
                    n_on = sum(a.enabled for a in by_type[t])
                    rows.append(("item", t, TYPE + t, (n_on, len(by_type[t])), 0, TYPE_ICONS[t]))
        if not by_types:
            rows += self._folder_rows()
        if n_attn:
            rows.append(("item", "Needs attention", ATTN, str(n_attn), 0, "warn"))
        if self.cfg.get("community_path"):
            liv_rows = self._liv_side_rows()
            packs = by_type.get("Livery", [])
            if packs:   # livery packs from elsewhere (not installed by the app) - switched like add-ons
                liv_rows.insert(2, ("item", "Livery Packs", TYPE + "Livery",
                                    (sum(a.enabled for a in packs), len(packs)), 0, "box"))
            rows += liv_rows
        rows.append(("head", "PRESETS", "plus"))
        for p in sorted(self.cfg["presets"], key=str.lower):
            n = len(core.preset_keys(self.cfg, self.by_key, p))
            rows.append(("item", p, PRESET + p, str(n), 0, "save"))
        if not self.cfg["presets"]:
            rows.append(("action", "New preset…", None, "", 0, "plus"))
        # foldable sections: a folded header hides everything up to the next header
        folded = set(self.cfg.get("side_collapsed", []))
        out, skip = [], False
        for r in rows:
            if r[0] in ("head", "mode"):
                skip = r[1] in folded
                out.append(r)
            elif not skip:
                out.append(r)
        return out

    def _folder_rows(self):
        """The library's folder tree (Livery Manager install folders stay out - they're under LIVERIES)."""
        rows = []
        side_folders = [f for f in self.folders if not any(core.under(f, d) for d in self.lm_dirs)]
        if side_folders:
            expanded = set(self.cfg.get("expanded", []))   # folders start folded until opened
            # one pass: each add-on counts towards its folder and every folder above it (up to its root)
            tally: dict[str, list[int]] = {}
            for a in self.addons:
                root_n, p = core.norm(a.root), a.folder
                while True:
                    t = tally.setdefault(core.norm(p), [0, 0])
                    t[0] += a.enabled
                    t[1] += 1
                    up = os.path.dirname(p)
                    if core.norm(p) == root_n or up == p:
                        break
                    p = up
            counts = {f: tuple(tally.get(core.norm(f), (0, 0))) for f in self.folders}
            parents = {os.path.dirname(o) for o in self.folders}
            roots = self.roots()
            for f in side_folders:
                root = next((r for r in roots if core.under(f, r)), None)
                if root is None:
                    continue
                rel = os.path.relpath(f, root)
                depth = 0 if rel == "." else rel.count(os.sep) + 1
                hidden = False
                p = f
                while core.norm(p) != core.norm(root):
                    p = os.path.dirname(p)
                    if p not in expanded:
                        hidden = True
                        break
                if hidden:
                    continue
                on, tot = counts[f]
                if self.cfg.get("hide_empty_folders") and not tot:
                    continue
                has_kids = f in parents
                if depth == 0:
                    lm_roots = [d for d in self.lm_dirs if self.is_lm_root(d)]
                    label = self.cfg["root_captions"].get(f) or (
                        ("Livery Packages" + (f" · {os.path.basename(f)}" if len(lm_roots) > 1 else ""))
                        if self.is_lm_root(f) else os.path.basename(f.rstrip("\\/")) or f)
                else:
                    label = os.path.basename(f)
                rows.append(("folder", label, FOLDER + f, (on, tot) if tot else "", depth,
                             (has_kids, f not in expanded, f)))
        return rows

    def set_sidebar_mode(self, mode):
        self.cfg["sidebar_mode"] = mode
        col = [c for c in self.cfg.get("side_collapsed", []) if c != "ADDONS"]   # show what was just picked
        self.cfg["side_collapsed"] = col
        if self.view.startswith(FOLDER if mode == "types" else TYPE) and self.view != TYPE + "Livery":
            self.view = ALL
        self.save()
        self.rebuild()

    def toggle_section(self, name):
        col = list(self.cfg.get("side_collapsed", []))
        col.remove(name) if name in col else col.append(name)
        self.cfg["side_collapsed"] = col
        self.save()
        self._render_side_list()

    def _build_sidebar(self):
        W, H = self.size()
        s, k = self.kit.s, self.kit
        x0, y0, w, h = s(12), s(12), SIDEBAR_W, H / k.scale - 24
        self.side_box = (x0, y0, x0 + s(w), y0 + s(h))
        self.panel(x0, y0, w, h, 16, ("main", "chrome"), 16, 34, (20, 70, 6), slot="sidebar")
        badge = k.photo(("badge", 34), lambda: app_badge(s(34)))
        self.c.create_image(x0 + s(16), y0 + s(20), anchor="nw", image=badge, tags=("main", "chrome"))
        self.c.create_text(x0 + s(60), y0 + s(19), anchor="nw", text="Addon Manager", fill=TEXT,
                           font=k.font(15, kind="semibold"), tags=("main", "chrome"))
        self.c.create_text(x0 + s(60), y0 + s(39), anchor="nw", text="MSFS 2024", fill=TEXT2,
                           font=k.font(11), tags=("main", "chrome"))
        self.side_top = y0 + s(74)
        self.side_bottom = y0 + s(h) - s(SIDE_FOOT)
        self._render_side_list()
        by = self.side_bottom + s(6)
        T = ("main", "chrome")
        self.c.create_line(x0 + s(16), by, x0 + s(w - 16), by, fill="#2A2E35", tags=T)
        broken = sum(1 for i in self.community if i.kind == "broken")
        foot = [("Community folder", COMMUNITY, f"⚠ {broken}" if broken else str(len(self.community)), "box",
                 lambda: self.select_view(COMMUNITY)),
                ("Dependencies", DEPS, "", "link", lambda: self.select_view(DEPS)),
                ("Settings", None, "", "gear", self.open_settings)]
        for n, (label, view, right, ic, cmd) in enumerate(foot):
            Button(k, x0 + s(8), by + s(8 + n * SIDE_ROW), w - 16, SIDE_ROW - 2, label,
                   "row_on" if view and self.view == view else "row", icon_name=ic, icon_size=14, align="left",
                   radius=6, font=k.font(13), right_text=right, command=cmd, tags=T)
        self.status_w = s(w - 36)
        self.stats_item = self.c.create_text(x0 + s(20), by + s(14 + 3 * SIDE_ROW), anchor="nw", text="",
                                             fill=TEXT3, font=k.font(11), tags=T)
        self._update_stats()

    def _render_side_list(self):
        s, k = self.kit.s, self.kit
        self.c.delete("side")
        x0 = self.side_box[0]
        w = SIDEBAR_W
        rows = self._side_rows()
        heights = [s(SIDE_HEAD if n else SIDE_HEAD - 14) if r[0] in ("head", "mode") else s(SIDE_ROW)
                   for n, r in enumerate(rows)]
        self.side_hits = []                  # (y1, y2, kind, value) of rows add-ons can be dropped on
        total = sum(heights) + s(8)
        avail = self.side_bottom - self.side_top
        self.side_scroll = max(0, min(self.side_scroll, max(0, total - avail)))
        y = self.side_top + s(4) - self.side_scroll
        tags = ("main", "chrome", "side")
        for r, rh in zip(rows, heights):
            if y < self.side_top or y + rh > self.side_bottom:
                y += rh
                continue
            kind = r[0]
            if kind in ("mode", "head"):
                # section heading: 20 px above (none for the first), text, fold arrow beside the text, and for
                # ADD-ONS the Folders | Types switch / for PRESETS a + on the right - all on one line
                folded = r[1] in self.cfg.get("side_collapsed", [])
                ht = k.tag("shead")
                cy = y + rh - s(14)                 # heading line centre: 8 px gap to the first row below
                hf = k.font(10.5, "bold")
                tw = hf.measure(r[1])
                self.c.create_rectangle(x0 + s(10), cy - s(11), x0 + s(20) + tw + s(22), cy + s(11), fill="",
                                        outline="", tags=tags + (ht,))
                self.c.create_text(x0 + s(20), cy, anchor="w", text=r[1], fill=TEXT3, font=hf, tags=tags + (ht,))
                chev = "chevron" if folded else "chevron_down"
                img = k.photo(("ico", chev, 10, (141, 150, 163)), lambda c=chev: icon(c, s(10), (141, 150, 163)))
                self.c.create_image(x0 + s(20) + tw + s(12), cy, image=img, tags=tags + (ht,))
                k.bind(ht, "<Button-1>", lambda e, n=r[1]: self.toggle_section(n))
                self.c.tag_bind(ht, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
                self.c.tag_bind(ht, "<Leave>", lambda e: self.c.configure(cursor=""))
                if kind == "mode":
                    mode = self.cfg.get("sidebar_mode", "folders")
                    sw = 146
                    sx = w - 10 - sw
                    seg = k.photo(("seg", sw, 26), lambda: rounded(s(sw), s(26), s(6), (15, 17, 20, 255),
                                                                    (42, 46, 53, 255)))
                    self.c.create_image(x0 + s(sx), cy, anchor="w", image=seg, tags=tags)
                    for j_, (label, m) in enumerate((("Folders", "folders"), ("Types", "types"))):
                        Button(k, x0 + s(sx + 2 + j_ * 71), cy - s(11), 71, 22, label,
                               "chip_on" if mode == m else "chip", radius=4, font=k.font(11.5, kind="semibold"),
                               command=lambda mm=m: self.set_sidebar_mode(mm), tags=tags)
                elif len(r) > 2 and r[2] == "plus":
                    Button(k, x0 + s(w - 10 - 26), cy - s(13), 26, 26, "", "plain", icon_name="plus", icon_size=13,
                           radius=4, command=self.new_preset, tags=tags)
            elif kind in ("item", "action"):
                _, label, view, right, depth, ic = r
                on = view is not None and self.view == view
                cmd = (lambda v=view: self.select_view(v)) if view else self.new_preset
                rt = k.tag("srow")
                Button(k, x0 + s(8), y, w - 16, 30, label, "row_on" if on else "row", align="left", radius=8,
                       icon_name=ic, icon_size=14, font=k.font(13), right_text=self._count(right), command=cmd,
                       tags=tags + (rt,), reserve=self._on_count_w(right))
                self._on_count(right, x0 + s(w - 8), y, on, tags + (rt,))
                if view and view.startswith(PRESET):
                    k.bind(rt, "<Button-3>", lambda e, n=view[len(PRESET):]: self.preset_menu(n, e.x, e.y, "left"))
                    self.side_hits.append((y, y + s(SIDE_ROW), "preset", view[len(PRESET):]))
            elif kind == "livdev":
                _, label, view, right, depth, (dev, folded) = r
                Button(k, x0 + s(8), y, 24, 30, "", "row", icon_name="chevron" if folded else "chevron_down",
                       icon_size=11, radius=7, command=lambda d=dev: self.toggle_livery_dev(d), tags=tags)
                b = Button(k, x0 + s(34), y, w - 42, 30, label, "row_on" if self.view == view else "row",
                           align="left", radius=6, font=k.font(13), right_text=right,
                           command=lambda v=view: self.select_view(v), tags=tags)
                if not right and self.view != view:      # no liveries for this developer yet
                    self.c.itemconfigure(b.text_item, fill=TEXT3)
            elif kind == "livac":
                _, label, view, right, depth, _x = r
                b = Button(k, x0 + s(48), y, w - 56, 30, label, "row_on" if self.view == view else "row",
                           align="left", radius=8, font=k.font(13), right_text=right,
                           command=lambda v=view: self.select_view(v), tags=tags)
                if not right and self.view != view:      # installed, but no liveries yet
                    self.c.itemconfigure(b.text_item, fill=TEXT3)
            elif kind == "folder":
                _, label, view, right, depth, (kids, folded, path) = r
                ind = min(depth, 5) * 14
                on = self.view == view
                if kids:
                    Button(k, x0 + s(8 + ind), y, 24, 30, "", "row", icon_name="chevron" if folded else "chevron_down",
                           icon_size=11, radius=7, command=lambda p=path: self.toggle_folder(p), tags=tags)
                col = self.cfg["folder_colors"].get(path)
                rt = k.tag("srow")
                self.side_hits.append((y, y + s(SIDE_ROW), "folder", path))
                b = Button(k, x0 + s(34 + ind), y, w - 42 - ind, 30, label, "row_on" if on else "row", align="left",
                           radius=6, font=k.font(13),
                           right_text=self._count(right), command=lambda v=view: self.select_view(v), tags=tags + (rt,),
                           reserve=self._on_count_w(right))
                self._on_count(right, x0 + s(w - 8), y, on, tags + (rt,))
                k.bind(rt, "<Button-3>", lambda e, p=path: self.folder_menu(p, e.x, e.y, "left"))
                if col and not on:
                    self.c.itemconfigure(b.text_item, fill=col)
            y += rh
        self.c.tag_raise("pop")

    @staticmethod
    def _count(right):
        """Sidebar count: (in the sim, total) reads "9/15"; the green lamp beside it is drawn by _on_count."""
        if isinstance(right, tuple):
            return f"{right[0]}/{right[1]}"
        return right

    def _on_count_w(self, right):
        """Real pixels the lamp takes left of the count, so labels stop before it."""
        return self.kit.s(14) if isinstance(right, tuple) and right[0] else 0

    def _on_count(self, right, x_right, y, selected, tags):
        if not (isinstance(right, tuple) and right[0]):
            return
        s, k = self.kit.s, self.kit
        x = x_right - s(12) - k.font(12).measure(self._count(right)) - s(7)
        lamp = k.photo(("slamp", selected), lambda: rounded(s(7), s(7), s(1.5), (255, 255, 255, 255) if selected
                                                            else (*GREEN, 255)))
        self.c.create_image(x, y + s(15), anchor="e", image=lamp, tags=tags)

    def _update_stats(self):
        try:
            on = [a for a in self.addons if a.enabled]
            sizes = [self.size_of(a) for a in on]
            known = sum(x for x in sizes if x)
            used = core.human_size(known) + (" +" if None in sizes else "")
            comm = self.cfg.get("community_path")
            free = core.free_space(comm) if comm else None
            fs = f" · {core.human_size(free)} free" if free is not None else ""
            if time.monotonic() < getattr(self, "status_until", 0):
                return                               # a message is showing on this line for a moment
            f = self.kit.font(11)
            txt = next((t for t in (f"{len(on)} in Community · {used} active{fs}", f"{len(on)} in Community · {used}{fs}",
                                    f"{len(on)} in sim · {used}{fs}") if f.measure(t) <= self.status_w),
                       self.kit.truncate(f"{len(on)} in sim · {used}{fs}", f, self.status_w))
            if not comm:
                txt = "Community folder not set"
            self.c.itemconfigure(self.stats_item, text=txt, fill=TEXT3)
        except (tk.TclError, AttributeError):
            pass

    def set_status(self, text):
        """Show a short message on the sidebar's bottom line for a few seconds, then the stats again."""
        self.status_text = text
        if not text:
            return
        self.status_until = time.monotonic() + 6
        if self.status_job:
            self.root.after_cancel(self.status_job)
        self.status_job = self.root.after(6100, lambda: (setattr(self, "status_job", None), self._update_stats()))
        try:
            self.c.itemconfigure(self.stats_item, text=self.kit.truncate(text, self.kit.font(11), self.status_w),
                                 fill=TEXT2)
        except (tk.TclError, AttributeError):
            pass

    def toggle_folder(self, path):
        exp = list(self.cfg.get("expanded", []))
        exp.remove(path) if path in exp else exp.append(path)
        self.cfg["expanded"] = exp
        self.save()
        self._render_side_list()

    def select_view(self, view):
        if self.pick:
            self.end_pick(False)
        if view != self.view and view.startswith(LIV):
            self.liv_variant, self.liv_winglet, self.liv_engine = "All", "Any", "Any"
        self.view = view
        self.sel.clear()
        self.liv_picked.clear()
        self.cfg["last_view"] = view if not view.startswith(FOLDER) and view != MISSING else ALL
        self.save()
        self.rebuild()

    # ================================================== toolbar
    def view_title(self):
        v = self.view
        if self.pick:
            return self.pick["title"]
        if self.is_livery_view():
            return self.liv_title()
        return {ALL: "All Add-ons", ATTN: "Needs Attention", ON: IN_C, OFF: OUT_C, ALWAYS: "Always On", DUPES: "Same Name",
                MISSING: "Missing Dependencies", LMV: "Livery Packages",
                COMMUNITY: "Community Folder", DEPS: "Dependencies"}.get(v) or (
            v[len(PRESET):] if v.startswith(PRESET) else ("Livery Packs" if v == TYPE + "Livery" else v[len(TYPE):]) if v.startswith(TYPE) else
            (self.cfg["root_captions"].get(v[len(FOLDER):]) or
             ("Livery Packages" if self.is_lm_root(v[len(FOLDER):]) else
              os.path.basename(v[len(FOLDER):].rstrip("\\/")))))

    def _build_toolbar(self):
        W, H = self.size()
        s, k = self.kit.s, self.kit
        x0 = self.gx - s(8)
        strip = self.wall.crop((x0, 0, W, self.top_h)).filter(ImageFilter.GaussianBlur(s(18)))
        strip = Image.alpha_composite(strip.convert("RGBA"), Image.new("RGBA", strip.size, (0, 0, 0, 30)))
        self.strip_photo = ImageTk.PhotoImage(strip)
        T = ("main", "chrome")
        self.c.create_image(x0, 0, anchor="nw", image=self.strip_photo, tags=T)
        line_end = self.gx + self.gw + s(8) if getattr(self, "insp", None) else W   # stops at the details panel
        self.c.create_line(x0, self.top_h - 1, line_end, self.top_h - 1, fill="#22262C", tags=T)
        self.count_item = self.c.create_text(self.gx, s(66), anchor="nw", text="", fill=TEXT2, font=k.font(13),
                                             tags=T)
        bx = W - s(24) - s(170)
        Button(k, bx, s(28), 170, 36, "Launch MSFS", "primary", icon_name="play", icon_size=14,
               command=self.launch, tags=T)
        bx -= s(46)
        Button(k, bx, s(28), 36, 36, "", "glass", icon_name="more", command=lambda: self.main_menu(bx + s(36)),
               tags=T)
        bx -= s(46)
        Button(k, bx, s(28), 36, 36, "", "glass", icon_name="refresh", command=lambda: self.refresh(full=True),
               tags=T)
        if self.is_addon_view():
            bx -= s(142)
            cont = k.photo(("seg", 134, 36), lambda: rounded(s(134), s(36), s(10), (255, 255, 255, 16),
                                                              (255, 255, 255, 26)))
            self.c.create_image(bx, s(28), anchor="nw", image=cont, tags=T)
            for i, (mode, ic) in enumerate((("bays", "bays"), ("grid", "grid"), ("list", "list"),
                                            ("gallery", "layers"))):
                Button(k, bx + s(4 + i * 32), s(32), 30, 28, "", "chip_on" if self.cfg.get("view") == mode
                       else "chip", icon_name=ic, icon_size=14, radius=7,
                       command=lambda m=mode: self.set_layout(m), tags=T)
        elif self.is_livery_view():
            bx -= s(78)
            cont = k.photo(("seg", 70, 36), lambda: rounded(s(70), s(36), s(10), (255, 255, 255, 16),
                                                             (255, 255, 255, 26)))
            self.c.create_image(bx, s(28), anchor="nw", image=cont, tags=T)
            for i, mode in enumerate(("grid", "list")):
                Button(k, bx + s(4 + i * 32), s(32), 30, 28, "", "chip_on" if self.cfg.get("livery_view") == mode
                       else "chip", icon_name=mode, icon_size=14, radius=7,
                       command=lambda m=mode: self.set_livery_layout(m), tags=T)
        title = self.view_title()
        tf = k.font(28, "bold", "display")
        room = (bx - s(10) - self.gx) / k.scale             # unscaled space left for title + search
        title_w = int(tf.measure(title) / k.scale) + 24
        search_w = int(max(170, min(248, room - min(title_w, 300))))
        bx -= s(search_w + 10)
        self.c.create_text(self.gx, s(26), anchor="nw", text=k.truncate(title, tf, bx - self.gx - s(14)),
                           fill=TEXT, font=tf, tags=T)
        under = self.wallpaper_at(bx + s(search_w / 2), s(46))
        self.search = Entry(k, bx, s(28), search_w, 36, under, placeholder="Search liveries" if self.is_livery_view() else "Search add-ons", icon_name="search",
                            text=self.search_text, on_change=self._search_soon, tags=T)
        self.main_entries = [self.search]
        if self.pick:
            self._build_pick_bar()
        elif self.sel and self.is_addon_view():
            self._build_selection_bar()
        elif self.liv_picked and self.is_livery_view():
            self._build_liv_selection_bar()
        elif self.is_livery_view():
            self._build_livery_bar()
        elif self.cfg.get("clean_saved") is not None and self.is_addon_view():
            self._build_clean_bar()
        elif self.view == COMMUNITY:
            self._build_community_bar()
        elif self.view != DEPS:
            self._build_filter_bar()
        if self.is_addon_view() and self.eff_view() == "list":
            self._build_list_header()

    def _chip_row(self, x, y, values, current, pick):
        s, k = self.kit.s, self.kit
        font = k.font(12.5, kind="semibold")
        widths = [max(50, int(font.measure(v) / k.scale) + 26) for v in values]
        total = sum(widths) + 8
        cont = k.photo(("seg", total, 32), lambda: rounded(s(total), s(32), s(9), (255, 255, 255, 16),
                                                           (255, 255, 255, 26)))
        self.c.create_image(x, y, anchor="nw", image=cont, tags=("main", "chrome"))
        cx = x + s(4)
        for v, w in zip(values, widths):
            Button(k, cx, y + s(4), w, 24, v, "chip_on" if v == current else "chip", radius=6, font=font,
                   command=lambda vv=v: pick(vv), tags=("main", "chrome"))
            cx += s(w)
        return x + s(total) + s(10)

    @staticmethod
    def _dd_label(title, current, default, compact):
        if compact:
            return f"{current if current != default else title}  ▾"
        return f"{title}: {current}  ▾"

    def _dropdown(self, x, y, title, current, options, pick, default="Any", compact=False):
        s, k = self.kit.s, self.kit
        font = k.font(12.5, kind="semibold")
        label = self._dd_label(title, current, default, compact)
        ww = int(font.measure(label) / k.scale) + 30
        Button(k, x, y, ww, 32, label, "chip_on" if current != default else "glass", radius=9, font=font,
               command=lambda: Menu(self, x, y + s(36), [(o, (lambda oo=o: pick(oo)), ("check", o == current))
                                                         for o in options], width=220),
               tags=("main", "chrome"))
        return x + s(ww) + s(8)

    def _bar_button(self, x_right, text, command, style="glass", icon_name=None, width=None):
        """Right-aligned button in the second toolbar row; returns the next x_right."""
        s, k = self.kit.s, self.kit
        font = k.font(12.5, kind="semibold")
        w = width or self._w_text(text, 44 if icon_name else 28)
        Button(k, x_right - s(w), s(100), w, 32, text, style, icon_name=icon_name, icon_size=13, radius=9,
               font=font, command=command, tags=("main", "chrome"))
        return x_right - s(w) - s(8)

    def _w_text(self, text, extra):
        k = self.kit
        return math.ceil(k.font(12.5, kind="semibold").measure(text) / k.scale) + extra + 2   # never a px short

    def _build_filter_bar(self):
        s, k = self.kit.s, self.kit
        y = s(100)
        v = self.view
        W, _ = self.size()
        if v.startswith(PRESET):
            name = v[len(PRESET):]
            full = [("Apply Preset", "check"), ("Add On Top", None), ("Remove", None), ("Edit", None), ("", "more")]
            short = [("Apply", "check"), ("Add", None), ("Remove", None), ("Edit", None), ("", "more")]
        else:
            full = short = [("", "more")]     # Add All / Remove All live in this menu

        def right_w(btns):
            return sum((40 if not t else self._w_text(t, 44 if ic else 28)) + 8 for t, ic in btns)

        sort_label = SORTS[self.cfg.get("sort", "name")]

        def left_w(compact):
            w = self._w_text(self._dd_label("Type", self.type_filter, "Any", compact), 30) + 8
            w += self._w_text(self._dd_label("Built for", self.build_filter, "Any", compact), 30) + 8
            if self.cfg["tags"]:
                w += self._w_text(self._dd_label("Tag", self.tag_filter, "Any", compact), 30) + 8
            w += self._w_text(self._dd_label("Show", self.show_filter, "Any", compact), 30) + 8
            w += self._w_text(self._dd_label("Sort", sort_label, "Name", compact), 30) + 8
            return w
        room = (W - s(24) - self.gx) / k.scale - 12
        for btns, compact in ((full, False), (short, False), (short, True)):
            if left_w(compact) + right_w(btns) <= room:
                break
        x = self.gx
        x = self._dropdown(x, y, "Type", self.type_filter, ["Any"] + core.TYPE_FILTERS, self.set_type_filter,
                           compact=compact)
        x = self._dropdown(x, y, "Built for", self.build_filter, ["Any"] + list(BUILDS), self.set_build_filter,
                           compact=compact)
        if self.cfg["tags"]:
            x = self._dropdown(x, y, "Tag", self.tag_filter, ["Any"] + sorted(self.cfg["tags"]), self.set_tag_filter,
                               compact=compact)
        x = self._dropdown(x, y, "Show", self.show_filter, list(SHOWS), self.set_show_filter, compact=compact)
        self._dropdown(x, y, "Sort", sort_label, list(SORTS.values()), self.set_sort, default="Name", compact=compact)
        xr = W - s(24)
        if v.startswith(PRESET):
            cmds = [lambda: self.apply_preset(name, "replace"), lambda: self.apply_preset(name, "add"),
                    lambda: self.apply_preset(name, "remove"), lambda: self.start_pick("preset", name),
                    lambda: self.preset_menu(name, W - s(24))]
            styles = ["primary", "glass", "glass", "glass", "glass"]
        else:
            cmds = [lambda: self.view_menu(W - s(24))]
            styles = ["glass"]
        for (t, ic), cmd, st in reversed(list(zip(btns, cmds, styles))):
            xr = self._bar_button(xr, t, cmd, st, icon_name=ic, width=40 if not t else None)

    def _build_pick_bar(self):
        s, k = self.kit.s, self.kit
        p = self.pick
        W, _ = self.size()
        bw = W - s(24) - self.gx
        img = k.photo(("pickbar", bw), lambda: rounded(bw, s(40), s(11), (*ACCENT, 46), (*ACCENT, 120)),
                      slot="pickbar")
        self.c.create_image(self.gx, s(96), anchor="nw", image=img, tags=("main", "chrome"))
        n = len(p["chosen"])
        self.c.create_text(self.gx + s(16), s(116), anchor="w", text=f"{p['hint']}  ·  {n} chosen", fill=TEXT,
                           font=k.font(13, kind="semibold"), tags=("main", "chrome"))
        xr = W - s(24) - s(6)
        font = k.font(12.5, kind="semibold")
        Button(k, xr - s(90), s(100), 90, 32, "Save", "primary", radius=9, font=font,
               command=lambda: self.end_pick(True), tags=("main", "chrome"))
        Button(k, xr - s(188), s(100), 90, 32, "Cancel", "glass", radius=9, font=font,
               command=lambda: self.end_pick(False), tags=("main", "chrome"))
        Button(k, xr - s(330), s(100), 134, 32, "Only chosen", "chip_on" if p.get("only") else "glass", radius=9,
               font=font, command=self._pick_only, tags=("main", "chrome"))

    def _build_list_header(self):
        s, k = self.kit.s, self.kit
        y = self.top_h - s(26)
        cols = self.list_columns()
        if not self.pick:
            shown = {a.key for a in self.items if isinstance(a, core.Addon)} if self.is_addon_view() else set()
            allsel = bool(shown) and shown <= self.sel
            self._checkbox(cols[0][1], y - self.kit.s(10), allsel, lambda: self.select_shown(not allsel), ("main", "chrome"),
                           partial=bool(self.sel & shown) and not allsel)
        for title, x, _w, key in cols:
            if not title:
                continue
            cur = self.cfg.get("sort") == key
            t = self.c.create_text(x, y, anchor="w", text=title.upper() + ("  ▾" if cur else ""),
                                   fill=TEXT2 if cur else TEXT3, font=k.font(10.5, "bold"), tags=("main", "chrome"))
            if key:
                self.c.tag_bind(t, "<Button-1>", lambda e, kk=key: self.set_sort(SORTS[kk]))

    def _build_community_bar(self):
        s = self.kit.s
        counts = {"All": len(self.community)}
        names = {"Linked": "managed", "Real Folders": "folder", "Broken": "broken", "Other Tools": "external",
                 "Liveries": "livery_manager"}
        for lbl, kind in names.items():
            counts[lbl] = sum(1 for i in self.community if i.kind == kind)
        values = [lbl for lbl in ["All", "Linked", "Real Folders", "Liveries", "Other Tools", "Broken"]
                  if lbl == "All" or counts[lbl]]
        cur = self.comm_filter if self.comm_filter in values else "All"
        W, _ = self.size()
        n_b = counts["Broken"]
        restore = self.cfg.get("clean_saved") is not None
        open_cmd = lambda: self.cfg.get("community_path") and open_in_explorer(self.cfg["community_path"])  # noqa: E731
        # (full label, short label, style, icon, command), right to left
        acts = [("Open Folder", "", "glass", "folder", open_cmd),
                ("Restore Community", "Restore", "primary", None, self.restore_clean) if restore
                else ("Clean Community…", "Clean…", "glass", None, self.clean_community)]
        if n_b:
            acts.append((f"Remove {n_b} Broken Link{'s' if n_b != 1 else ''}", f"Remove {n_b} Broken", "danger", None,
                         self.remove_broken))

        def right_w(short):
            return sum((40 if short and not sh and ic else self._w_text(sh if short else full, 44 if ic else 28)) + 8
                       for full, sh, _st, ic, _c in acts)
        chips_w = sum(max(50, self._w_text(v, 26)) for v in values) + 18
        room = (W - s(24) - self.gx) / self.kit.scale - 16
        dd_w = self._w_text(self._dd_label("Show", cur, "All", False), 30)
        for chips, short in ((True, False), (False, False), (True, True), (False, True)):
            if (chips_w if chips else dd_w) + right_w(short) <= room:
                break
        if chips:
            self._chip_row(self.gx, s(100), values, cur, self.set_comm_filter)
        else:
            self._dropdown(self.gx, s(100), "Show", cur, values, self.set_comm_filter, default="All")
        xr = W - s(24)
        for full, sh, st, ic, cmd in acts:
            text = sh if short else full
            xr = self._bar_button(xr, text, cmd, st, icon_name=ic, width=40 if not text else None)

    def set_type_filter(self, v):
        self.type_filter = v
        self.rebuild()

    def set_build_filter(self, v):
        self.build_filter = v
        self.rebuild()

    def set_tag_filter(self, v):
        self.tag_filter = v
        self.rebuild()

    def set_show_filter(self, v):
        self.show_filter = v
        self.rebuild()

    def set_comm_filter(self, v):
        self.comm_filter = v
        self.rebuild()

    def set_sort(self, label):
        self.cfg["sort"] = next(k for k, v in SORTS.items() if v == label)
        self.save()
        self.rebuild()

    def eff_view(self):
        """The add-on layout actually drawn: Two bays falls back to the list where one bay would be empty
        by definition (In / Not in Community views) and while picking for a preset or dependency."""
        v = self.cfg.get("view", "bays")
        if v == "bays" and (self.pick or self.view in (ON, OFF)):
            return "list"
        return v

    def set_layout(self, mode):
        self.cfg["view"] = mode
        self.save()
        self.rebuild()

    def _search_soon(self):
        if getattr(self, "_search_job", None):
            self.root.after_cancel(self._search_job)
        self._search_job = self.root.after(220, lambda: self.render_content())

    # ================================================== content (virtualised)
    def render_content(self, keep_scroll=False):
        s = self.kit.s
        self.grid_gen += 1
        try:
            while True:
                self.thumb_jobs.get_nowait()
        except queue.Empty:
            pass
        if not keep_scroll:
            self.scroll_y = 0
        self.content_top = self.top_h + s(18)
        v = self.view
        if v == COMMUNITY:
            kind_of = {"Linked": "managed", "Real Folders": "folder", "Broken": "broken", "Other Tools": "external",
                       "Liveries": "livery_manager"}
            q = self.search.get().strip().lower() if hasattr(self, "search") else ""
            self.items = [i for i in self.community
                          if (self.comm_filter == "All" or i.kind == kind_of.get(self.comm_filter))
                          and (not q or q in f"{i.name} {i.title}".lower())]
            self.kind = "community"
            count_txt = f"{len(self.items)} items in Community"
        elif v == DEPS:
            keys = [k for k, m in self.cfg["addons"].items() if (m.get("deps") or m.get("conflicts"))]
            q = self.search.get().strip().lower() if hasattr(self, "search") else ""
            self.items = sorted([self.by_key[k] for k in keys if k in self.by_key
                                 and (not q or q in self.caption(self.by_key[k]).lower())],
                                key=lambda a: self.caption(a).lower())
            self.kind = "deps"
            count_txt = f"{len(self.items)} add-ons with dependencies or conflicts"
        elif self.is_livery_view():
            self.items = self.liv_filtered()
            self.kind = "livery_list" if self.cfg.get("livery_view") == "list" else "livery"
            n = len(self.items)
            total = sum(1 for l in self.liveries if l.aircraft in set(self.visible_aircraft()))
            hidden = sum(l.hidden for l in self.items)
            count_txt = f"{n} {'livery' if n == 1 else 'liveries'}" + (f" of {total}" if n != total else "") + \
                (f"  ·  {hidden} hidden" if hidden else "")
            keys = {l.package.lower() for l in self.liv_in_view()}
            if keys and keys <= set(self.cfg.get("liveries_unlinked", [])):
                count_txt += "  ·  unlinked from Community"
        else:
            self.items = self.view_addons()
            self.kind = self.eff_view()
            total = len(self.addons)
            on = sum(a.enabled for a in self.items)
            count_txt = f"{len(self.items)} add-ons  ·  {on} in Community  ·  {len(self.items) - on} not" + \
                (f"  ·  of {total}" if len(self.items) != total else "")
        try:
            self.c.itemconfigure(self.count_item, text=count_txt if self.roots() or not self.is_addon_view() else "")
        except tk.TclError:
            pass
        k = self.kit
        if self.kind == "livery":
            self._liv_geometry()
        elif self.kind == "livery_list":
            self.cols, self.gap = 1, 0
            self.item_h = s(LIV_ROW_H) + s(6)
        elif self.kind in ("grid", "gallery"):
            mn, gap = (CARD_MIN, CARD_GAP) if self.kind == "grid" else (TILE_MIN, TILE_GAP)
            self.cols = max(1, (self.gw + s(gap)) // (s(mn) + s(gap)))
            self.gap = s(gap)
            self.cw = int((self.gw - (self.cols - 1) * self.gap) / self.cols / k.scale)   # unscaled card width
            if self.kind == "grid":
                self.th = int((self.cw - 24) * 0.5625)
                self.ch = self.th + CARD_EXTRA
            else:
                self.th = int((self.cw - 16) * 0.5625)
                self.ch = self.th + 74
            self.item_h = s(self.ch) + self.gap
        elif self.kind == "bays":
            self._bays_positions()
            return
        else:
            self.cols, self.gap = 1, 0
            self.item_h = s(ROW_H) + s(6) if self.kind != "deps" else s(62)
        # Positions: add-on views are split into "In Community" and "Not in Community" sections
        # (each can be folded), so what's loaded and what isn't is never mixed together.
        groups = [(None, self.items)]
        if self.is_addon_view() and not self.pick and self.view not in (ON, OFF):
            on = [a for a in self.items if a.enabled]
            off = [a for a in self.items if not a.enabled]
            groups = [(("hdr", IN_C, len(on)), on), (("hdr", OUT_C, len(off)), off)]
        self.pos = []
        y = 0
        hdr_h = s(46)
        for hdr, items in groups:
            if hdr:
                self.pos.append((hdr, self.gx, y))
                y += hdr_h
                if hdr[1] in self.folded_groups or not items:
                    if not items:
                        y += s(8)
                    continue
            for i, it in enumerate(items):
                r, col = divmod(i, self.cols)
                x = self.gx + col * (s(self.cw) + self.gap) if self.kind in ("grid", "gallery", "livery") else self.gx
                self.pos.append((it, x, y + r * self.item_h))
            y += -(-len(items) // self.cols) * self.item_h + (s(10) if hdr else 0)
        self.content_h = y + s(20)
        self._clamp_scroll()
        self.render_visible()

    def render_visible(self):
        self.c.delete("grid")
        W, H = self.size()
        if not self.items:
            self._empty_state()
            self._restack()
            return
        draw = {"grid": self._card, "gallery": self._tile, "list": self._row, "community": self._comm_row,
                "bays": self._bay_row,
                "deps": self._deps_row, "livery": self._liv_card,
                "livery_list": self._liv_row}[self.kind]
        if self.kind == "list":
            self._cols = self.list_columns()
        lo, hi = self.scroll_y - self.item_h, self.scroll_y + H - self.content_top + self.item_h
        for it, x, y in self.pos:
            if y < lo or y > hi:
                continue
            yy = self.content_top + y - self.scroll_y
            if isinstance(it, tuple) and it and it[0] == "hdr":
                self._group_header(it, yy)
            elif isinstance(it, tuple) and it and it[0] == "bay":
                self._bay_header(it, x, yy)
            else:
                draw(it, x, yy)
        if self.kind == "bays" and self._drag and self._drag.get("active") and not self._drag.get("dropped"):
            self._drag_draw()
        self._restack()

    def _group_header(self, hdr, y):
        s, k = self.kit.s, self.kit
        _, label, n = hdr
        on = label == IN_C
        tags = ("grid", k.tag("hdr"))
        folded = label in self.folded_groups
        col = GREEN if on else (142, 142, 150)
        chev = k.photo(("ico", "chevron" if folded else "chevron_down", 13, col),
                       lambda: icon("chevron" if folded else "chevron_down", s(13), col))
        cy = y + s(20)
        self.c.create_image(self.gx + s(4), cy, anchor="w", image=chev, tags=tags)
        dot = k.photo(("kdot", col), lambda: rounded(s(10), s(10), s(5), (*col, 255)))
        self.c.create_image(self.gx + s(24), cy, anchor="w", image=dot, tags=tags)
        t = self.c.create_text(self.gx + s(42), cy, anchor="w", text=label.upper(), fill=rgb_hex(col) if on else TEXT2,
                               font=k.font(12, "bold"), tags=tags)
        bb = self.c.bbox(t)
        hint = "MSFS loads these" if on else "Not loaded by MSFS"
        self.c.create_text(bb[2] + s(10), cy, anchor="w", text=f"{n}   ·   {hint}", fill=TEXT3, font=k.font(12),
                           tags=tags)
        self.c.create_line(self.gx, y + s(38), self.gx + self.gw, y + s(38), fill="#245C42" if on else "#2A2E35",
                           tags=tags)
        hit = self.c.create_rectangle(self.gx, y, self.gx + self.gw, y + s(36), outline="", fill="", tags=tags)
        for it in self.c.find_withtag(tags[1]):
            self.c.tag_bind(it, "<Button-1>", lambda e, l=label: self.toggle_group(l))
        self.c.tag_bind(tags[1], "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.c.tag_bind(tags[1], "<Leave>", lambda e: self.c.configure(cursor=""))
        self.c.tag_lower(hit, t)

    # ---- Two bays: Library (not in the sim) | move buttons | In the sim (Community)
    def _bays_positions(self):
        s = self.kit.s
        g = s(BAY_GUTTER)
        self.bay_w = (self.gw - g) // 2
        self.cols, self.gap = 1, 0
        self.item_h = s(BAY_H) + s(4)
        left = [a for a in self.items if not a.enabled]
        right = [a for a in self.items if a.enabled]
        xr = self.gx + self.bay_w + g
        self.pos = []
        hh = s(BAY_HEAD)
        for items, x, label in ((left, self.gx, "Library"), (right, xr, "In the sim")):
            self.pos.append((("bay", label, items), x, 0))
            for i, a in enumerate(items):
                self.pos.append((a, x, hh + i * self.item_h))
        self.content_h = hh + max(len(left), len(right), 1) * self.item_h + s(20)
        self._clamp_scroll()
        self.render_visible()

    def _bay_header(self, hdr, x, y):
        s, k = self.kit.s, self.kit
        _, label, items = hdr
        tags = ("grid",)
        sim = label == "In the sim"
        cy = y + s(18)
        tx = x + s(4)
        if sim:
            lamp = k.photo(("lamp", True), lambda: rounded(s(10), s(10), s(2), (*GREEN, 255)))
            self.c.create_image(tx, cy, anchor="w", image=lamp, tags=tags)
            tx += s(18)
        t = self.c.create_text(tx, cy, anchor="w", text=label, fill=TEXT, font=k.font(15, kind="semibold"), tags=tags)
        bb = self.c.bbox(t)
        self.c.create_text(bb[2] + s(10), cy, anchor="w", text="Community" if sim else "not in the sim",
                           fill=TEXT3, font=k.font(12.5), tags=tags)
        size = core.human_size(sum(self.size_of(a) or 0 for a in items))
        self.c.create_text(x + self.bay_w - s(4), cy, anchor="e", text=f"{len(items)}  ·  {size}", fill=TEXT2,
                           font=k.font(12.5), tags=tags)
        self.c.create_line(x, y + s(BAY_HEAD - 10), x + self.bay_w, y + s(BAY_HEAD - 10), fill="#2A2E35", tags=tags)
        if not items:
            msg = "Everything is in the sim" if not sim else "Nothing in the sim yet: drag add-ons here from " \
                                                             "your library"
            if not self.addons:
                msg = ""
            self.c.create_text(x + self.bay_w / 2, y + s(BAY_HEAD + 40), anchor="center", text=msg, fill=TEXT3,
                               font=k.font(12.5), width=self.bay_w - s(40), justify="center", tags=tags)

    def _bay_row(self, a, x, y):
        s, k = self.kit.s, self.kit
        tag, hit = k.tag("row"), k.tag("hit")
        tags = ("grid", tag)
        w = self.bay_w
        on = a.enabled
        bg, normal = self.panel(x, y, w / k.scale, BAY_H, 6, tags + (hit,), 12, 24, (8, 40, 3), slot="baybg")
        hover = k.photo(("glass", w, BAY_H, "hover"), lambda: glass(w, s(BAY_H), s(6), 28, 60)[0], slot="bayhover")
        k.bind(tag, "<Enter>", lambda e: self.c.itemconfigure(bg, image=hover))
        k.bind(tag, "<Leave>", lambda e: self.c.itemconfigure(bg, image=normal))
        if a.key in self.sel:
            edge = k.photo(("bayedge", w), lambda: rounded(w, s(BAY_H), s(6), (27, 42, 61, 255), (*ACCENT, 255)),
                           slot="bayedge")
            self.c.create_image(x, y, anchor="nw", image=edge, tags=tags + (hit,))
        self._marks(a, x, y, w, s(BAY_H), s(6), tags + (hit,))
        cy = y + s(BAY_H) / 2
        warn = a.key in self.problems
        col = RED if warn else GREEN

        def lamp_img():
            if on or warn:
                return rounded(s(10), s(10), s(2), (*col, 255))
            return rounded(s(10), s(10), s(2), (0, 0, 0, 0), (141, 150, 163, 255), bw=2)
        lamp = k.photo(("lamp", on, warn), lamp_img)
        self.c.create_image(x + s(16), cy, anchor="w", image=lamp, tags=tags + (hit,))
        size_txt = core.human_size(self.size_of(a))
        sf = k.font(12)
        right = x + w - s(44)
        sw = sf.measure(size_txt)
        self.c.create_text(right - s(6), cy, anchor="e", text=size_txt, fill=TEXT2, font=sf, tags=tags + (hit,))
        nx = x + s(38)
        room = right - s(18) - sw - nx
        nf = k.font(13.5, kind="semibold")
        self.c.create_text(nx, cy - s(8), anchor="w", text=k.truncate(self.caption(a), nf, room), fill=TEXT,
                           font=nf, tags=tags + (hit,))
        parts = [a.creator or a.name, a.ctype]
        parts += [t for t, f in (("Always on", self.m(a).get("persistent")), ("Never", self.m(a).get("never")),
                                 ("Same name", a.duplicate), ("Livery package", a.lm)) if f]
        sub_col = TEXT3
        if warn:
            parts = ["Needs " + ", ".join(self.dep_name(d) for d, _ in self.problems[a.key])]
            sub_col = "#FF9A80"
        self.c.create_text(nx, cy + s(10), anchor="w", text=k.truncate("  ·  ".join(p for p in parts if p),
                                                                        k.font(11.5), room),
                           fill=sub_col, font=k.font(11.5), tags=tags + (hit,))
        Button(k, x + w - s(38), cy - s(14), 30, 28, "", "plain", icon_name="more", icon_size=14,
               command=lambda: self.addon_menu(a, x + w - s(8), cy + s(16)), tags=tags)
        # in the bays a click selects and a drag moves to the other bay; details stay in the ⋯ menu
        k.bind(hit, "<ButtonPress-1>", lambda e: self.drag_press(a, e.x, e.y))
        k.bind(hit, "<Double-Button-1>", lambda e: self.open_addon(a))
        k.bind(hit, "<ButtonRelease-1>", lambda e: self._dragged() or self.toggle_sel(a.key))
        k.bind(hit, "<Control-ButtonRelease-1>", lambda e: self._dragged() or self.toggle_sel(a.key))
        k.bind(hit, "<Shift-ButtonRelease-1>", lambda e: self._dragged() or self.select_range(a.key))
        k.bind(hit, "<Button-3>", lambda e: self.context_menu(a, e))
        k.bind(hit, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        k.bind(hit, "<Leave>", lambda e: self.c.configure(cursor=""))

    def bay_counts(self):
        sel = [self.by_key[k_] for k_ in self.sel if k_ in self.by_key]
        return [a for a in sel if not a.enabled], [a for a in sel if a.enabled]

    def bay_move(self, to_sim: bool):
        to_on, to_off = self.bay_counts()
        keys = {a.key for a in (to_on if to_sim else to_off)}
        if not keys:
            return
        self.sel -= keys
        if to_sim:
            self.change(keys, set(), explicit=keys)
        else:
            self.change(set(), keys, explicit=keys)

    # ---- drag and drop between the bays
    def drag_press(self, a, x, y):
        same = [self.by_key[k_] for k_ in self.sel if k_ in self.by_key and self.by_key[k_].enabled == a.enabled]
        keys = [x_.key for x_ in same] if a.key in self.sel else [a.key]
        self._drag = {"keys": keys, "to_sim": not a.enabled, "x0": x, "y0": y, "x": x, "y": y, "active": False,
                      "label": self.caption(a) if len(keys) == 1 else f"{len(keys)} add-ons"}

    def _dragged(self):
        return bool(self._drag and self._drag.get("active"))

    def _bay_x(self, to_sim):
        return self.gx + self.bay_w + self.kit.s(BAY_GUTTER) if to_sim else self.gx

    def drag_motion(self, x, y):
        d = self._drag
        if not d or self.kind != "bays" or d.get("dropped"):
            return
        d["x"], d["y"] = x, y
        if not d["active"]:
            if abs(x - d["x0"]) + abs(y - d["y0"]) < self.kit.s(8):
                return
            d["active"] = True
        self._drag_draw()

    def _side_target(self):
        """(kind, value, row top) of the sidebar folder or preset under the pointer while dragging, else None."""
        d = self._drag
        x1, _, x2, _ = self.side_box
        if not (x1 <= d["x"] <= x2 and self.side_top <= d["y"] <= self.side_bottom):
            return None
        return next(((kind, val, y1) for y1, y2, kind, val in getattr(self, "side_hits", []) if y1 <= d["y"] < y2),
                    None)

    def _drag_over_target(self):
        d = self._drag
        tx = self._bay_x(d["to_sim"])
        return tx - self.kit.s(BAY_GUTTER) / 2 <= d["x"] <= tx + self.bay_w + self.kit.s(BAY_GUTTER) / 2 \
            and d["y"] >= self.top_h

    def _drag_draw(self):
        s, k = self.kit.s, self.kit
        d = self._drag
        self.c.delete("dragghost")
        _, H = self.size()
        side = self._side_target()
        over = self._drag_over_target() and not side
        # the outline sits outside the bay (in the margin / half the gap) so it never covers the bay's
        # title, lamp or numbers
        pad = s(BAY_GUTTER) // 2 - s(1)
        tx = self._bay_x(d["to_sim"]) - pad
        zw = self.bay_w + 2 * pad
        top = self.content_top - s(8)
        zone = k.photo(("dropzone", zw, H - top, over),
                       lambda: rounded(zw, H - top - s(6), s(6), (*(AMBER if over else ACCENT), 22 if over else 10),
                                       (*(AMBER if over else ACCENT), 255), bw=s(2)), slot="dropzone")
        if not side:
            self.c.create_image(tx, top, anchor="nw", image=zone, tags=("dragghost", "dropzone"))
        else:
            row = k.photo(("siderow_drop", SIDEBAR_W), lambda: rounded(s(SIDEBAR_W - 16), s(30), s(6),
                                                                      (*AMBER, 30), (*AMBER, 255), bw=s(2)))
            self.c.create_image(self.side_box[0] + s(8), side[2], anchor="nw", image=row, tags=("dragghost",))
        gw = min(self.bay_w, s(340))
        ghost = k.photo(("ghost", gw), lambda: rounded(gw, s(44), s(6), (37, 41, 48, 240), (*ACCENT, 255)),
                        slot="ghost")
        W, _ = self.size()
        gx = max(s(4), min(d["x"] - s(24), W - gw - s(8)))
        gy = max(s(4), min(d["y"] - s(22), H - s(52)))
        self.c.create_image(gx, gy, anchor="nw", image=ghost, tags=("dragghost",))
        arrow = "→  In the sim" if d["to_sim"] else "←  Library"
        if side:
            arrow = "Move to folder" if side[0] == "folder" else "Add to preset"
            over = True
        nf = k.font(13, kind="semibold")
        self.c.create_text(gx + s(14), gy + s(22), anchor="w", fill=TEXT, font=nf, tags=("dragghost",),
                           text=k.truncate(d["label"], nf, gw - s(28) - k.font(11.5).measure(arrow) - s(10)))
        self.c.create_text(gx + gw - s(14), gy + s(22), anchor="e", text=arrow, font=k.font(11.5),
                           fill=rgb_hex(AMBER) if over else TEXT3, tags=("dragghost",))
        self.c.tag_raise("dragghost")
        self.c.tag_lower("dropzone", "grid")     # under the rows: only the outline around the bay shows

    def drag_release(self, x, y):
        d = self._drag
        if not d:
            return
        if d.get("active"):
            d["x"], d["y"], d["dropped"] = x, y, True
            self.c.delete("dragghost")
            side = self._side_target()
            if side:
                items = [self.by_key[k_] for k_ in d["keys"] if k_ in self.by_key]
                if side[0] == "folder":
                    if all(a.lm for a in items):
                        self.lm_blocked(items[0], "moved")
                    else:
                        self.move_to_folder(items, side[1])
                else:
                    cur = set(self.cfg["presets"].get(side[1], []))
                    self.cfg["presets"][side[1]] = sorted(cur | {a.key for a in items})
                    self.save()
                    self.rebuild(keep_scroll=True)
                    self.toast(f"{len(items)} add-on{'s' if len(items) != 1 else ''} added to “{side[1]}”.")
            elif self.kind == "bays" and self._drag_over_target():
                keys = {k_ for k_ in d["keys"] if k_ in self.by_key}
                self.sel -= keys
                if d["to_sim"]:
                    self.change(keys, set(), explicit=keys)
                else:
                    self.change(set(), keys, explicit=keys)
        # cleared after the row's own release handler has seen that this was a drag
        def clear():
            self._drag = None
            self.c.delete("dragghost")
        self.root.after_idle(clear)

    def toggle_group(self, label):
        self.folded_groups.symmetric_difference_update({label})
        self.render_content(keep_scroll=True)

    def _empty_state(self):
        s, k = self.kit.s, self.kit
        W, H = self.size()
        cx, cy = self.gx + self.gw // 2, self.content_top + (H - self.content_top) // 2 - s(50)
        v = self.view
        if not self.cfg.get("community_path"):
            t1, t2 = "No Community folder", "Open Settings to choose your MSFS 2024 Community folder."
        elif self.is_livery_view():
            t1, t2 = self._liv_empty()
        elif v == DEPS:
            t1, t2 = "No dependencies yet", "Open an add-on and choose what it needs under Dependencies."
        elif v == COMMUNITY:
            t1, t2 = "Community is empty", "Add add-ons to Community and their links appear here."
        elif not self.roots():
            t1, t2 = "Add your add-ons folder", "Settings → Library: choose the folder that holds your add-ons."
        elif not self.addons:
            t1, t2 = "No add-ons found", "Put add-on folders (each with a manifest.json) in your library folder."
        elif v.startswith(PRESET):
            t1, t2 = "This preset is empty", "Click Edit to choose its add-ons."
        else:
            t1, t2 = "No results", "Try a different search or filter."
        tray = k.photo(("ico", "tray", 44, (110, 110, 122)), lambda: icon("tray", s(44), (110, 110, 122), 1.4))
        self.c.create_image(cx, cy - s(36), image=tray, tags=("grid",))
        self.c.create_text(cx, cy + s(8), text=t1, fill=TEXT, font=k.font(18, kind="semibold"), tags=("grid",))
        self.c.create_text(cx, cy + s(36), text=t2, fill=TEXT2, font=k.font(13), tags=("grid",))
        if not self.roots() and self.cfg.get("community_path") and self.is_addon_view():
            Button(k, cx - s(100), cy + s(64), 200, 36, "Choose Folder…", "primary", command=self.add_library_root,
                   tags=("grid",))

    # ---- items
    def _addon_switch(self, a, x, y, tags):
        """The card's switch: on/off normally, 'chosen' while picking for a preset or dependency."""
        if self.pick:
            if a.key == self.pick.get("target"):
                return
            Toggle(self.kit, x, y, a.key in self.pick["chosen"], lambda v, kk=a.key: self._pick_toggle(kk, v),
                   tags=tags)
        else:
            Toggle(self.kit, x, y, a.enabled, lambda v, aa=a: self.switch(aa, v), tags=tags)

    # ---- checkboxes & selection
    def _checkbox(self, x, y, checked, command, tags, partial=False, state="normal"):
        s, k = self.kit.s, self.kit

        def make():
            im = rounded(s(20), s(20), s(6), (*ACCENT, 255) if checked or partial else (255, 255, 255, 18),
                         (*ACCENT, 255) if checked or partial else (255, 255, 255, 150), sheen=False)
            if checked:
                ic = icon("check", s(14), (255, 255, 255))
                im.alpha_composite(ic, (s(3), s(3)))
            elif partial:
                from PIL import ImageDraw
                ImageDraw.Draw(im).rounded_rectangle((s(5), s(9), s(15), s(11)), radius=s(1), fill=(255, 255, 255, 255))
            return im
        img = k.photo(("checkbox", checked, partial), make)
        t = k.tag("cb")
        item = self.c.create_image(x, y, anchor="nw", image=img, tags=tags + (t,), state=state)
        k.bind(t, "<ButtonRelease-1>", lambda e: command())
        k.bind(t, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        return item

    def _card_checkbox(self, a, x, y, card_tag, tags):
        """Checkbox on a card's picture: always shown once something is selected, else on hover."""
        show = bool(self.sel) or a.key in self.sel
        item = self._checkbox(x, y, a.key in self.sel, lambda: self.toggle_sel(a.key), tags,
                              state="normal" if show else "hidden")
        if not show:
            self.kit.bind(card_tag, "<Enter>", lambda e: self.c.itemconfigure(item, state="normal"), )
            self.kit.bind(card_tag, "<Leave>", lambda e: self.c.itemconfigure(item, state="hidden"))

    def toggle_sel(self, key):
        self.sel.symmetric_difference_update({key})
        self.sel_anchor = key
        self.rebuild(keep_scroll=True)

    def select_range(self, key):
        order = [a.key for a in self.items if isinstance(a, core.Addon)] if self.is_addon_view() else []
        if self.sel_anchor in order and key in order:
            i, j = sorted((order.index(self.sel_anchor), order.index(key)))
            self.sel |= set(order[i:j + 1])
            self.rebuild(keep_scroll=True)
        else:
            self.toggle_sel(key)

    def select_shown(self, on=True):
        shown = {a.key for a in self.items if isinstance(a, core.Addon)} if self.is_addon_view() else set()
        if on:
            self.sel |= shown
        else:
            self.sel -= shown
        self.rebuild(keep_scroll=True)

    def _select_all_key(self, e=None):
        if self.sheets or self.pick or not (self.is_addon_view() or self.is_livery_view()):
            return
        try:
            if self.root.focus_get() is self.search.entry:
                return                         # Ctrl+A in the search box selects its text
        except (AttributeError, KeyError, tk.TclError):
            pass
        if self.is_livery_view():
            self.liv_pick_all(True)
        else:
            self.select_shown(True)
        return "break"

    def clear_selection(self):
        self.sel.clear()
        self.rebuild(keep_scroll=True)

    def sel_addons(self):
        return [self.by_key[k] for k in sorted(self.sel) if k in self.by_key]

    def _fit_buttons(self, room, variants):
        """First list of (label, icon) that fits in room (unscaled px)."""
        for btns in variants:
            if sum((40 if not t else self._w_text(t, 44 if ic else 28)) + 8 for t, ic in btns) <= room:
                return btns
        return variants[-1]

    def _accent_bar(self, col, text):
        s, k = self.kit.s, self.kit
        W, _ = self.size()
        bw = W - s(24) - self.gx
        img = k.photo(("bar", bw, col), lambda: rounded(bw, s(40), s(11), (*col, 46), (*col, 130)), slot="accentbar")
        self.c.create_image(self.gx, s(96), anchor="nw", image=img, tags=("main", "chrome"))
        t = self.c.create_text(self.gx + s(16), s(116), anchor="w", text=text, fill=TEXT,
                               font=k.font(13, kind="semibold"), tags=("main", "chrome"))
        return self.c.bbox(t)[2]

    def _build_selection_bar(self):
        s, k = self.kit.s, self.kit
        n = len(self.sel)
        tx = self._accent_bar(ACCENT, f"{n} selected")
        W, _ = self.size()
        room = (W - s(24) - s(6) - tx - s(20)) / k.scale
        full = [("Add to Community", "check"), ("Remove", None), ("Tags", None), ("Presets", None), ("Move…", None),
                ("", "more"), ("Clear", None)]
        short = [("Add", "check"), ("Remove", None), ("Tags", None), ("Presets", None), ("Move", None), ("", "more"),
                 ("", "close")]
        btns = self._fit_buttons(room, [full, short])
        xr = W - s(24) - s(6)
        cmds = [self.sel_add, self.sel_remove, lambda: self.sel_tag_menu(xr_of["Tags"]),
                lambda: self.sel_preset_menu(xr_of["Presets"]), self.sel_move, lambda: self.sel_more_menu(xr_of["more"]),
                self.clear_selection]
        names = ["Add", "Remove", "Tags", "Presets", "Move", "more", "Clear"]
        styles = ["primary"] + ["glass"] * 6
        xr_of = {}
        for (t, ic), cmd, st, nm in reversed(list(zip(btns, cmds, styles, names))):
            w = 40 if not t else self._w_text(t, 44 if ic else 28)
            xr_of[nm] = xr
            Button(k, xr - s(w), s(100), w, 32, t, st, icon_name=ic, icon_size=13, radius=9,
                   font=k.font(12.5, kind="semibold"), command=cmd, tags=("main", "chrome"))
            xr -= s(w) + s(8)

    def _build_clean_bar(self):
        s, k = self.kit.s, self.kit
        n = len(self.cfg.get("clean_saved") or [])
        tx = self._accent_bar(ORANGE, f"Community is cleaned  ·  {n} add-on{'s' if n != 1 else ''} waiting to go back")
        W, _ = self.size()
        room = (W - s(24) - s(6) - tx - s(20)) / k.scale
        btns = self._fit_buttons(room, [[("Restore Community", None), ("Keep As Is", None)],
                                        [("Restore", None), ("Keep", None)]])
        xr = W - s(24) - s(6)
        for (t, _ic), cmd, st in reversed(list(zip(btns, [self.restore_clean, self.keep_clean], ["primary", "glass"]))):
            w = self._w_text(t, 28)
            Button(k, xr - s(w), s(100), w, 32, t, st, radius=9, font=k.font(12.5, kind="semibold"), command=cmd,
                   tags=("main", "chrome"))
            xr -= s(w) + s(8)

    # ---- selection actions
    def sel_add(self):
        keys = set(self.sel)
        self.change(keys, set(), explicit=keys, label=None)

    def sel_remove(self):
        keys = set(self.sel)
        self.change(set(), keys, explicit=keys)

    def sel_tag_menu(self, x):
        s = self.kit.s
        items = self.sel_addons()
        if not self.cfg["tags"]:
            sheets.TagsSheet(self)
            return
        entries = []
        for t in sorted(self.cfg["tags"]):
            have = all(t in self.m(a).get("tags", []) for a in items)
            entries.append((t, lambda tt=t, hv=have: self._sel_set_tag(tt, not hv), ("check", have)))
        entries += [None, ("Manage Tags…", lambda: sheets.TagsSheet(self))]
        Menu(self, x, s(136), entries, width=240, align="right")

    def _sel_set_tag(self, tag, on):
        for a in self.sel_addons():
            tags = set(self.m(a).get("tags", []))
            tags = tags | {tag} if on else tags - {tag}
            core.set_meta(self.cfg, a.key, tags=sorted(tags))
        self.save()
        self.rebuild(keep_scroll=True)
        self.toast(f"{'Tagged' if on else 'Untagged'} {len(self.sel)} add-ons “{tag}”.")

    def sel_preset_menu(self, x):
        s = self.kit.s
        keys = set(self.sel)
        entries = []
        for p in sorted(self.cfg["presets"], key=str.lower):
            have = keys <= set(self.cfg["presets"][p])
            entries.append((p, lambda pp=p, hv=have: self._sel_set_preset(pp, not hv), ("check", have)))
        if entries:
            entries.append(None)
        entries.append(("New Preset From Selection…", self.new_preset_from_selection))
        Menu(self, x, s(136), entries, width=260, align="right")

    def _sel_set_preset(self, preset, on):
        cur = set(self.cfg["presets"].get(preset, []))
        self.cfg["presets"][preset] = sorted(cur | self.sel if on else cur - self.sel)
        self.save()
        self.rebuild(keep_scroll=True)
        self.toast(f"{len(self.sel)} add-ons {'added to' if on else 'removed from'} “{preset}”.")

    def new_preset_from_selection(self):
        keys = sorted(self.sel)

        def go(name):
            self.cfg["presets"][name] = keys
            self.cfg["preset_folders"][name] = []
            self.save()
            self.toast(f"Preset “{name}” created with {len(keys)} add-ons.")
            self.rebuild(keep_scroll=True)
        sheets.PromptSheet(self, "New Preset From Selection", f"A preset with the {len(keys)} selected add-ons.",
                           "Create", go, placeholder="e.g. Europe airports")

    def sel_move(self):
        items = [a for a in self.sel_addons() if not a.lm]
        if not items:
            self.lm_blocked(self.sel_addons()[0], "moved")
            return

        sheets.FolderPickSheet(self, f"Move {len(items)} add-ons to…", lambda dest: self.move_to_folder(items, dest))

    def move_to_folder(self, items, dest):
        items = [a for a in items if not a.lm]
        if not items:
            return

        def work():
            errs = []
            for a in items:
                if core.norm(a.folder) == core.norm(dest):
                    continue
                try:
                    core.move_addon(self.cfg, a, dest, self.cfg.get("community_path"))
                except OSError as e:
                    errs.append(f"{self.caption(a)}: {e}")
            return errs

        def done(errs):
            if isinstance(errs, Exception):
                errs = [str(errs)]
            if errs:
                self.alert("Some add-ons couldn't be moved", "\n".join(errs))
            self.sel -= {a.key for a in items}
            self.refresh(after=f"Moved {len(items) - len(errs)} add-ons.")
        self.set_status(f"Moving {len(items)} add-ons…")
        self.bg(work, done)

    def sel_more_menu(self, x, y=None):
        s = self.kit.s
        items = self.sel_addons()
        flag = lambda f: bool(items) and all(self.m(a).get(f) for a in items)  # noqa: E731
        Menu(self, x, y if y is not None else s(136), [
            ("Always On", lambda: self._sel_flag("persistent", not flag("persistent")), ("check", flag("persistent"))),
            ("Never Enable", lambda: self._sel_flag("never", not flag("never")), ("check", flag("never"))),
            ("Hide From Library", lambda: self._sel_flag("hidden", not flag("hidden")), ("check", flag("hidden"))),
            None,
            ("Regenerate layout.json", self.sel_regen),
            ("Select All Shown", lambda: self.select_shown(True)),
            None,
            ("Delete Add-ons…", self.sel_delete, "danger"),
        ], width=250, align="right" if y is None else "left")

    def _sel_flag(self, flag, on):
        other = {"persistent": "never", "never": "persistent"}.get(flag)
        for a in self.sel_addons():
            kw = {flag: on}
            if on and other:
                kw[other] = False
            core.set_meta(self.cfg, a.key, **kw)
        self.save()
        if flag == "persistent" and on:
            off = {a.key for a in self.sel_addons() if not a.enabled}
            if off:
                self.change(off, set(), explicit=off)
                return
        self.rebuild(keep_scroll=True)

    def sel_regen(self):
        items = [a for a in self.sel_addons() if not a.lm]
        if not items:
            return

        def work():
            for a in items:
                core.write_layout(a.path)

        def done(r):
            if isinstance(r, Exception):
                self.alert("Couldn't regenerate layout.json", str(r))
            else:
                self.toast(f"layout.json regenerated for {len(items)} add-ons.")
        self.confirm(f"Regenerate layout.json for {len(items)} add-ons?", "Rebuilds the file list MSFS reads for "
                     "each selected add-on.", "Regenerate", lambda: self.bg(work, done))

    def sel_delete(self):
        items = [a for a in self.sel_addons() if not a.lm]
        if not items:
            self.lm_blocked(self.sel_addons()[0], "deleted")
            return

        def go():
            def work():
                errs = []
                for a in items:
                    try:
                        core.delete_addon(self.cfg, a, self.cfg.get("community_path"))
                        core.forget(self.cfg, a.key)
                    except OSError as e:
                        errs.append(f"{self.caption(a)}: {e}")
                self.ui(self.save)
                return errs

            def done(errs):
                if isinstance(errs, Exception):
                    errs = [str(errs)]
                if errs:
                    self.alert("Some add-ons couldn't be deleted", "\n".join(errs))
                self.sel.clear()
                self.refresh(after=f"Deleted {len(items) - len(errs)} add-ons.")
            self.bg(work, done)
        names = "\n".join("• " + self.caption(a) for a in items[:8]) + (f"\n…and {len(items) - 8} more"
                                                                          if len(items) > 8 else "")
        self._sim_guard(lambda: self.confirm(f"Delete {len(items)} add-ons?", "These add-on folders will be "
                                             f"permanently deleted from your drive:\n{names}\n\nThis can't be undone.",
                                             "Delete", go, danger=True))

    # ---- right-click
    def context_menu(self, a, e):
        x, y = e.x, e.y
        if a.key in self.sel and len(self.sel) > 1:
            s = self.kit.s
            Menu(self, x, y, [
                (f"{len(self.sel)} selected", None, "header"),
                ("Add to Community", self.sel_add),
                ("Remove from Community", self.sel_remove),
                None,
                ("Tags…", lambda: self.sel_tag_menu(x + s(240))),
                ("Presets…", lambda: self.sel_preset_menu(x + s(260))),
                ("Move to Folder…", self.sel_move),
                ("More…", lambda: self.sel_more_menu(x, y)),
                None,
                ("Clear Selection", self.clear_selection),
            ], width=250)
        else:
            self.addon_menu(a, x, y, align="left")

    # ---- undo + toast
    def undo(self):
        if self.busy or self.sheets or not self.undo_stack:
            if not self.undo_stack:
                self.toast("Nothing to undo.")
            return
        label, prev = self.undo_stack.pop()
        if isinstance(prev, tuple) and prev[0] == "livs":     # a livery Hide / Show (one or many)
            _, livs, hide = prev
            back = [l for l in livs if os.path.isdir(l.path) and l.hidden == hide]
            if back:
                self.set_liveries_hidden(back, not hide, record=False)
                what = back[0].name if len(back) == 1 else f"{len(back)} liveries"
                self.toast(f"Undone - {what} {'is' if len(back) == 1 else 'are'} "
                           f"{'back in the sim' if hide else 'hidden again'}.")
            else:
                self.toast("Can't undo - those liveries have moved since.")
            return
        cur = {a.key for a in self.addons if a.enabled}
        plan = core.Plan(enable=sorted(k for k in prev - cur if k in self.by_key), disable=sorted(cur - prev))
        self.change(set(), set(), plan=plan, record=False,
                    after=lambda: self.toast("Undone - Community is back as it was before."))

    def toast(self, text, undo=False):
        s, k = self.kit.s, self.kit
        self.c.delete("toast")
        if getattr(self, "_toast_job", None):
            self.root.after_cancel(self._toast_job)
        W, H = self.size()
        f = k.font(13, kind="semibold")
        text = k.truncate(text, f, self.gw - s(200))
        tw = int(f.measure(text) / k.scale)
        w = tw + 40 + (84 if undo else 0)
        x = self.gx + (self.gw - s(w)) // 2
        y = H - s(74)
        img = k.photo(("toast", w), lambda: shadow(s(w), s(48), s(24), s(20), 150, s(8))[0], slot="toast-sh")
        pad = (img.width() - s(w)) // 2
        self.c.create_image(x - pad, y - pad, anchor="nw", image=img, tags=("toast",))
        body = k.photo(("toastbody", w), lambda: rounded(s(w), s(48), s(24), (44, 44, 48, 248), (255, 255, 255, 40)),
                       slot="toast")
        self.c.create_image(x, y, anchor="nw", image=body, tags=("toast",))
        self.c.create_text(x + s(20), y + s(24), anchor="w", text=text, fill=TEXT, font=f, tags=("toast",))
        if undo:
            Button(k, x + s(w - 92), y + s(8), 78, 32, "Undo", "primary", radius=16,
                   font=k.font(12.5, kind="semibold"), command=lambda: (self.c.delete("toast"), self.undo()),
                   tags=("toast",))
        self._restack()
        self._toast_job = self.root.after(8000 if undo else 4000, lambda: self.c.delete("toast"))

    # ---- Clean Community
    def clean_community(self):
        keys = {a.key for a in self.addons if a.enabled}
        if not keys:
            self.alert("Community is already clean", "None of your library add-ons are in Community.")
            return

        def go():
            self.cfg["clean_saved"] = sorted(keys)
            self.save()
            self.change(set(), set(), plan=core.Plan(disable=sorted(keys)),
                        after=lambda: self.toast(f"Community cleaned - {len(keys)} add-ons taken out.", undo=False))
        self._sim_guard(lambda: self.confirm(
            "Clean Community?", f"All {len(keys)} add-ons this app put in Community are taken out (Always-on ones "
            "too), so MSFS starts clean - handy before a sim update or to track down a problem.\n\nLiveries and "
            "real folders in Community stay. Restore puts the same add-ons back.", "Clean", go))

    def restore_clean(self):
        saved = {k for k in (self.cfg.get("clean_saved") or []) if k in self.by_key}
        cur = {a.key for a in self.addons if a.enabled}
        self.cfg["clean_saved"] = None
        self.save()
        self.change(set(), set(), plan=core.Plan(enable=sorted(saved - cur)),
                    after=lambda: self.toast(f"Community restored - {len(saved)} add-ons are back."))

    def keep_clean(self):
        self.cfg["clean_saved"] = None
        self.save()
        self.rebuild(keep_scroll=True)

    def folder_label(self, a) -> str:
        """Where an add-on lives, as shown on rows and cards: its folder path inside the library."""
        if a.lm and any(core.under(a.path, d) for d in self.lm_dirs):
            return "Livery Packages"
        rel = os.path.relpath(a.folder, a.root)
        return "" if rel == "." else rel.replace("\\", " › ").replace("/", " › ")

    def dep_name(self, key):
        a = self.by_key.get(key)
        return self.caption(a) if a else key

    def _hit(self, tag, a):
        self.kit.bind(tag, "<ButtonRelease-1>", lambda e: not self.pick and self.inspect(a))
        self.kit.bind(tag, "<Control-ButtonRelease-1>", lambda e: not self.pick and self.toggle_sel(a.key))
        self.kit.bind(tag, "<Shift-ButtonRelease-1>", lambda e: not self.pick and self.select_range(a.key))
        self.kit.bind(tag, "<Button-3>", lambda e: not self.pick and self.context_menu(a, e))
        self.kit.bind(tag, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.kit.bind(tag, "<Leave>", lambda e: self.c.configure(cursor=""))

    def _marks(self, a, x, y, w, h, r, tags):
        """Overlays drawn on a row / card (sizes in real pixels): a brief green or grey glow right after it was
        switched, and a white ring on the keyboard position or the add-on shown in the details panel."""
        k = self.kit
        if a.key in self.flash:
            col = GREEN if a.enabled else (200, 200, 210)
            img = k.photo(("flash", w, h, r, a.enabled), lambda: rounded(w, h, r, (*col, 40), (*col, 230)))
            self.c.create_image(x, y, anchor="nw", image=img, tags=tags)
        if a.key == self.cursor_key or (self.insp is not None and a.key == self.inspect_key):
            img = k.photo(("focusring", w, h, r), lambda: rounded(w, h, r, (255, 255, 255, 10), (255, 255, 255, 190)))
            self.c.create_image(x, y, anchor="nw", image=img, tags=tags)

    def _thumb(self, a, x, y, w, h, tags):
        s, k = self.kit.s, self.kit
        ph = k.photo(("thumbph", w, h), lambda: rounded(s(w), s(h), s(10), (255, 255, 255, 14)))
        item = self.c.create_image(x, y, anchor="nw", image=ph, tags=tags)
        tp = self.thumb_paths.get(a.path)
        key = (tp, w, h)
        if tp and key in self.thumb_photos:
            self.c.itemconfigure(item, image=self.thumb_photos[key])
        elif tp is None or tp:
            self.thumb_jobs.put((a.path, w, h, item, self.grid_gen))
        if not tp:
            ic = {"Aircraft": "plane", "Livery": "plane", "Scenery": "pin", "Library": "box"}.get(a.ctype, "layers")
            pl = k.photo(("ico", ic, 34, (90, 92, 110)), lambda: icon(ic, s(34), (90, 92, 110)))
            self.c.create_image(x + s(w) / 2, y + s(h) / 2, image=pl, tags=tags + ("thumbicon",))
        return item

    def _badges(self, a, x, y, tags):
        """Small pills on the thumbnail: Always on, Same name, Never."""
        s, k = self.kit.s, self.kit
        m = self.m(a)
        pills = []
        if m.get("persistent"):
            pills.append(("Always on", (48, 209, 88)))
        if m.get("never"):
            pills.append(("Never", (255, 69, 58)))
        if a.duplicate:
            pills.append(("Same name", (255, 159, 10)))
        if m.get("hidden"):
            pills.append(("Hidden", (160, 160, 170)))
        if a.key in self.problems:
            pills.append(("Needs library", (255, 159, 10)))
        if a.lm:
            pills.append(("Liveries", LM_PURPLE))
        for label, col in pills:
            f = k.font(10.5, kind="semibold")
            w = int(f.measure(label) / k.scale) + 18
            img = k.photo(("pill", label, w), lambda w=w, col=col: rounded(s(w), s(20), s(10), (0, 0, 0, 175),
                                                                          (*col, 160)))
            self.c.create_image(x, y, anchor="nw", image=img, tags=tags)
            self.c.create_text(x + s(w) / 2, y + s(10), text=label, fill=rgb_hex(col), font=f, tags=tags)
            x += s(w) + s(5)

    def _tag_dots(self, a, x, y, maxw, tags):
        s, k = self.kit.s, self.kit
        for t in self.tags_of(a):
            f = k.font(10.5, kind="semibold")
            w = int(f.measure(t) / k.scale) + 16
            if x + s(w) > maxw:
                break
            col = hex_rgb(self.cfg["tags"][t])
            img = k.photo(("tagpill", t, w, col), lambda w=w, col=col: rounded(s(w), s(18), s(9), (*col, 60),
                                                                              (*col, 140)))
            self.c.create_image(x, y, anchor="nw", image=img, tags=tags)
            self.c.create_text(x + s(w) / 2, y + s(9), text=t, fill="#FFFFFF", font=f, tags=tags)
            x += s(w) + s(4)
        return x

    def _sub(self, a):
        bits = [a.ctype]
        if a.creator:
            bits.insert(0, a.creator)
        if a.version:
            bits.append(f"v{a.version}")
        bits.append(a.build)
        return "  ·  ".join(bits)

    def _card(self, a: core.Addon, x, y):
        s, k = self.kit.s, self.kit
        tag, hit = k.tag("card"), k.tag("hit")
        tags = ("grid", tag)
        cw, th, ch = self.cw, self.th, self.ch
        on = a.enabled and not self.pick
        tint = GREEN if on else (255, 255, 255)
        bg, normal = self.panel(x, y, cw, ch, 16, tags + (hit,), 30 if on else 18, 90 if on else 36, (16, 80, 8),
                                tint=tint)
        hover = k.photo(("glass", cw, ch, 16, 30, 70, on), lambda: glass(s(cw), s(ch), s(16), 44 if on else 30,
                                                                         110 if on else 70, tint)[0])
        k.bind(tag, "<Enter>", lambda e: self.c.itemconfigure(bg, image=hover))
        k.bind(tag, "<Leave>", lambda e: self.c.itemconfigure(bg, image=normal))
        self._marks(a, x, y, s(cw), s(ch), s(16), tags + (hit,))
        self._thumb(a, x + s(12), y + s(12), cw - 24, th, tags + (hit,))
        self._badges(a, x + s(52) if not self.pick else x + s(20), y + s(20), tags + (hit,))
        if not self.pick:
            self._card_checkbox(a, x + s(20), y + s(20), tag, tags)
        if a.enabled and not self.pick:
            dot = k.photo(("ondot",), lambda: rounded(s(12), s(12), s(6), (*GREEN, 255), (255, 255, 255, 200)))
            self.c.create_image(x + s(cw - 30), y + s(22), anchor="nw", image=dot, tags=tags + (hit,))
        ty = y + s(12 + th + 12)
        nf = k.font(14, kind="semibold")
        self.c.create_text(x + s(14), ty, anchor="nw", text=k.truncate(self.caption(a), nf, s(cw - 28), 2),
                           fill=TEXT, font=nf, tags=tags + (hit,))
        self.c.create_text(x + s(14), ty + s(42), anchor="nw", text=k.truncate(self._sub(a), k.font(12), s(cw - 28)),
                           fill=rgb_hex(BLUE_TEXT), font=k.font(12), tags=tags + (hit,))
        nx = self._tag_dots(a, x + s(14), ty + s(64), x + s(cw - 14), tags + (hit,))
        folder = self.folder_label(a)
        sz = self.size_of(a)
        info = "  ·  ".join([p for p in (folder, core.human_size(sz) if sz is not None else "") if p])
        if nx > x + s(14):
            info = core.human_size(sz) if sz is not None else ""
            nx += s(4)
        room = x + s(cw - 14) - nx
        if info and room > s(30):
            self.c.create_text(nx, ty + s(73), anchor="w", text=k.truncate(info, k.font(11), room),
                               fill=TEXT3, font=k.font(11), tags=tags + (hit,))
        by = y + s(ch) - s(44)
        self._addon_switch(a, x + s(14), by + s(1), tags)
        if not self.pick:
            lf = k.font(12, kind="semibold")
            self.c.create_text(x + s(68), by + s(15), anchor="w",
                               text=k.truncate(IN_C if a.enabled else OUT_C, lf, s(cw - 68 - 90)),
                               fill="#3DD68C" if a.enabled else TEXT3, font=lf, tags=tags + (hit,))
            Button(k, x + s(cw - 12 - 34 - 6 - 34), by, 34, 30, "", "glass", icon_name="folder", icon_size=14,
                   command=lambda: open_in_explorer(a.path), tags=tags)
            Button(k, x + s(cw - 12 - 34), by, 34, 30, "", "glass", icon_name="more", icon_size=14,
                   command=lambda: self.addon_menu(a, x + s(cw - 12), by + s(34)), tags=tags)
        else:
            self.c.create_text(x + s(68), by + s(15), anchor="w",
                               text="Chosen" if a.key in self.pick["chosen"] else "", fill=TEXT,
                               font=k.font(12.5, kind="semibold"), tags=tags + (hit,))
        self._hit(hit, a)

    def _tile(self, a, x, y):
        s, k = self.kit.s, self.kit
        tag, hit = k.tag("tile"), k.tag("hit")
        tags = ("grid", tag)
        cw, th, ch = self.cw, self.th, self.ch
        on = a.enabled and not self.pick
        tint = GREEN if on else (255, 255, 255)
        bg, normal = self.panel(x, y, cw, ch, 14, tags + (hit,), 30 if on else 16, 90 if on else 32, (12, 70, 6),
                                tint=tint)
        hover = k.photo(("glass", cw, ch, 14, 30, 70, on), lambda: glass(s(cw), s(ch), s(14), 44 if on else 30,
                                                                         110 if on else 70, tint)[0])
        k.bind(tag, "<Enter>", lambda e: self.c.itemconfigure(bg, image=hover))
        k.bind(tag, "<Leave>", lambda e: self.c.itemconfigure(bg, image=normal))
        self._marks(a, x, y, s(cw), s(ch), s(14), tags + (hit,))
        self._thumb(a, x + s(8), y + s(8), cw - 16, th, tags + (hit,))
        if not self.pick:
            self._card_checkbox(a, x + s(14), y + s(14), tag, tags)
        nf = k.font(12.5, kind="semibold")
        self.c.create_text(x + s(10), y + s(th + 16), anchor="nw",
                           text=k.truncate(self.caption(a), nf, s(cw - 20)), fill=TEXT, font=nf, tags=tags + (hit,))
        self._addon_switch(a, x + s(10), y + s(th + 38), tags)
        if not self.pick:
            self.c.create_text(x + s(64), y + s(th + 52), anchor="w", text=IN_C if a.enabled else a.ctype,
                               fill="#3DD68C" if a.enabled else TEXT3, font=k.font(11), tags=tags + (hit,))
        self._hit(hit, a)

    def list_columns(self):
        """(title, x, width, sort key) for the list view. Widths are unscaled.

        The name always keeps at least NAME_MIN; when the window is narrow the less important
        columns drop out (Folder, then Version, then Type), Status shrinks to a dot, then Size goes."""
        s, k = self.kit.s, self.kit
        x = self.gx + s(14)
        avail = (self.gw - s(14) - s(10)) / k.scale - 94           # room right of checkbox + switch (unscaled)
        cols = {"Type": 96, "Built for": 84, "Version": 76, "Size": 80, "Folder": 170}
        order = ["Type", "Built for", "Version", "Size", "Folder"]
        actions = 80 if not self.pick else 0
        steps = [("drop", "Folder"), ("drop", "Version"), ("drop", "Built for"), ("drop", "Type"), ("drop", "Size")]
        while avail - actions - sum(cols.values()) - 10 < NAME_MIN and steps:
            how, col = steps.pop(0)
            if how == "drop":
                cols.pop(col, None)
            else:
                cols[col] = 30
        name_w = max(80, avail - actions - sum(cols.values()) - 10)
        out = [("", x, 82, None), ("Name", x + s(94), name_w, "name")]
        cx = x + s(94 + name_w + 10)
        keys = {"Type": "type", "Size": "size"}
        for t in order:
            if t in cols:
                out.append((t, cx, cols[t], keys.get(t)))
                cx += s(cols[t])
        out.append(("", cx, actions, None))
        return out

    def _row(self, a, x, y):
        s, k = self.kit.s, self.kit
        tag, hit = k.tag("row"), k.tag("hit")
        tags = ("grid", tag)
        w = self.gw
        on = a.enabled and not self.pick
        tint = GREEN if on else (255, 255, 255)
        bg, normal = self.panel(self.gx, y, w / k.scale, ROW_H, 11, tags + (hit,), 30 if on else 12, 60 if on else 24,
                                (8, 40, 3), slot="rowbg-on" if on else "rowbg", tint=tint)
        hover = k.photo(("glass", w, ROW_H, 30, on), lambda: glass(w, s(ROW_H), s(11), 44 if on else 28, 80 if on else 60,
                                                                   tint)[0], slot="rowhover-on" if on else "rowhover")
        k.bind(tag, "<Enter>", lambda e: self.c.itemconfigure(bg, image=hover))
        k.bind(tag, "<Leave>", lambda e: self.c.itemconfigure(bg, image=normal))
        if a.key in self.sel:
            edge = k.photo(("seledge", w), lambda: rounded(w, s(ROW_H), s(11), (*ACCENT, 34), (*ACCENT, 230)),
                           slot="seledge")
            self.c.create_image(self.gx, y, anchor="nw", image=edge, tags=tags + (hit,))
        self._marks(a, self.gx, y, w, s(ROW_H), s(11), tags + (hit,))
        cols = self._cols
        cy = y + s(ROW_H) / 2
        if not self.pick:
            self._checkbox(cols[0][1], cy - s(10), a.key in self.sel, lambda: self.toggle_sel(a.key), tags)
        self._addon_switch(a, cols[0][1] + s(32), cy - s(14), tags)
        name = self.caption(a)
        nf = k.font(13, kind="semibold")
        nx = cols[1][1]
        full = s(cols[1][2])
        tagw = sum(int(k.font(10.5, kind="semibold").measure(t)) + s(20) for t in self.tags_of(a))
        name_max = full - min(tagw + s(8), full * 0.35) if tagw else full
        tx = self.c.create_text(nx, cy - s(7), anchor="w", text=k.truncate(name, nf, name_max),
                                fill=TEXT if a.enabled or self.pick else "#B9C0CA", font=nf, tags=tags + (hit,))
        bb = self.c.bbox(tx)
        self._tag_dots(a, bb[2] + s(8), cy - s(16), nx + full, tags + (hit,))
        sub = a.creator or a.name
        marks = [t for t, on in (("Always on", self.m(a).get("persistent")), ("Never", self.m(a).get("never")),
                                 ("Same name", a.duplicate), ("Livery package", a.lm)) if on]
        if a.key in self.problems:
            marks.append("Needs " + ", ".join(self.dep_name(d) for d, _ in self.problems[a.key]))
        self.c.create_text(nx, cy + s(9), anchor="w", text=k.truncate("  ·  ".join([sub] + marks), k.font(11),
                                                                       s(cols[1][2])),
                           fill=TEXT3, font=k.font(11), tags=tags + (hit,))
        vals = {"Type": a.ctype, "Version": a.version, "Size": core.human_size(self.size_of(a)),
                "Folder": self.folder_label(a), "Built for": f"MSFS {a.build}"}
        for t, cx, cw, _key in cols[2:]:
            if t in vals:
                self.c.create_text(cx, cy, anchor="w", text=k.truncate(vals[t], k.font(12), s(cw - 10)),
                                   fill=TEXT2, font=k.font(12), tags=tags + (hit,))
        if not self.pick:
            ex = cols[-1][1]
            Button(k, ex + s(6), cy - s(14), 32, 28, "", "plain", icon_name="folder", icon_size=14,
                   command=lambda: open_in_explorer(a.path), tags=tags)
            Button(k, ex + s(42), cy - s(14), 32, 28, "", "plain", icon_name="more", icon_size=14,
                   command=lambda: self.addon_menu(a, ex + s(74), cy + s(16)), tags=tags)
        self._hit(hit, a)

    def _row_panel(self, y, h=ROW_H):
        k = self.kit
        tags = ("grid", k.tag("row"))
        self.panel(self.gx, y, self.gw / k.scale, h, 11, tags, 12, 24, (8, 40, 3), slot=f"rowbg{h}")
        return tags

    def _comm_row(self, item: core.CommunityItem, x, y):
        s, k = self.kit.s, self.kit
        tags = self._row_panel(y)
        cy = y + s(ROW_H) / 2
        label, col = {"managed": ("Linked by Addon Manager", GREEN), "external": ("Link from another tool", BLUE_TEXT),
                      "broken": ("Broken link", RED), "folder": ("Real folder in Community", ORANGE),
                      "livery_manager": ("Livery package", LM_PURPLE)}[item.kind]
        liv_pkg = item.kind == "managed" and item.addon_key in self.by_key and self.by_key[item.addon_key].lm
        if liv_pkg:
            label, col = "Liveries · linked automatically", LM_PURPLE
        dot = k.photo(("kdot", col), lambda: rounded(s(10), s(10), s(5), (*col, 255)))
        self.c.create_image(self.gx + s(18), cy, anchor="w", image=dot, tags=tags)
        name = item.title or item.name
        nf = k.font(13, kind="semibold")
        self.c.create_text(self.gx + s(38), cy - s(8), anchor="w", text=k.truncate(name, nf, self.gw * 0.45),
                           fill=TEXT, font=nf, tags=tags)
        sub = item.name if item.title else (item.ctype or "")
        if item.target and item.kind not in ("managed", "livery_manager"):
            sub = ("→ " + item.target) if item.kind != "broken" else f"→ {item.target} (missing)"
        if item.kind == "livery_manager":
            sub = item.name + "  ·  managed in Liveries"
        self.c.create_text(self.gx + s(38), cy + s(9), anchor="w", text=k.truncate(sub, k.font(11), self.gw * 0.55),
                           fill=TEXT3, font=k.font(11), tags=tags)
        self.c.create_text(self.gx + self.gw * 0.6, cy, anchor="w", text=label, fill=rgb_hex(col), font=k.font(12),
                           tags=tags)
        xr = self.gx + self.gw - s(10)
        font = k.font(12, kind="semibold")
        if item.kind == "broken":
            Button(k, xr - s(126), cy - s(15), 126, 30, "Remove Link", "danger", font=font,
                   command=lambda: self.remove_links([item]), tags=tags)
        elif item.kind == "folder":
            Button(k, xr - s(150), cy - s(15), 150, 30, "Move to Library…", "glass", font=font,
                   command=lambda: self.move_into_library(item), tags=tags)
        elif item.kind == "managed" and item.addon_key in self.by_key and not liv_pkg:
            Button(k, xr - s(96), cy - s(15), 96, 30, "Remove", "glass", font=font,
                   command=lambda: self.switch(self.by_key[item.addon_key], False), tags=tags)
        else:
            Button(k, xr - s(84), cy - s(15), 84, 30, "Open", "glass", font=font,
                   command=lambda: open_in_explorer(item.target or item.path), tags=tags)

    def _deps_row(self, a, x, y):
        s, k = self.kit.s, self.kit
        tags = self._row_panel(y, 56)
        m = self.m(a)
        nf = k.font(13, kind="semibold")
        self.c.create_text(self.gx + s(18), y + s(17), anchor="w", text=k.truncate(self.caption(a), nf, self.gw * 0.5),
                           fill=TEXT, font=nf, tags=tags)
        names = lambda keys: ", ".join(self.caption(self.by_key[x]) if x in self.by_key else x for x in keys)
        bits = []
        if m.get("deps"):
            bits.append("Needs: " + names(m["deps"]))
        if m.get("conflicts"):
            bits.append("Turns off: " + names(m["conflicts"]))
        self.c.create_text(self.gx + s(18), y + s(38), anchor="w", text=k.truncate("   ·   ".join(bits), k.font(11.5),
                                                                                   self.gw - s(180)),
                           fill=TEXT2, font=k.font(11.5), tags=tags)
        Toggle(k, self.gx + self.gw - s(150), y + s(14), a.enabled, lambda v, aa=a: self.switch(aa, v), tags=tags)
        Button(k, self.gx + self.gw - s(92), y + s(13), 80, 30, "Edit", "glass", font=k.font(12, kind="semibold"),
               command=lambda: self.open_addon(a), tags=tags)

    def panel(self, x, y, w, h, r, tags, fill_a, border_a, shadow_spec, slot=None, tint=(255, 255, 255)):
        s, k = self.kit.s, self.kit
        blur, alpha, dy = shadow_spec
        sh = k.photo(("shadow", w, int(h), r, shadow_spec), lambda: shadow(s(w), s(h), s(r), s(blur), alpha, s(dy))[0],
                     slot=slot and slot + "-shadow")
        pad = (sh.width() - s(w)) // 2
        self.c.create_image(x - pad, y - pad, anchor="nw", image=sh, tags=tags, state="disabled")
        body = k.photo(("glass", w, int(h), r, fill_a, border_a, tuple(tint)),
                       lambda: glass(s(w), s(h), s(r), fill_a, border_a, tuple(tint))[0], slot=slot)
        return self.c.create_image(x, y, anchor="nw", image=body, tags=tags), body

    def _restack(self):
        self.c.tag_raise("chrome")
        self.c.tag_raise("toast")
        for sh_ in self.sheets:
            self.c.tag_raise(sh_.tag)
        self.c.tag_raise("pop")

    # ---- scrolling
    def _on_wheel(self, e):
        self._wheel_at(e, -e.delta)

    def _wheel_at(self, e, delta):
        if self.c.find_withtag("pop"):
            return
        if self.sheets:
            top = self.sheets[-1]
            if hasattr(top, "on_wheel"):
                top.on_wheel(delta)
            return
        x = self.c.canvasx(e.x_root - self.c.winfo_rootx())
        if hasattr(self, "side_box") and x < self.side_box[2]:
            step = delta / 120 * self.kit.s(64) if abs(delta) >= 120 else delta * self.kit.s(3)
            old = self.side_scroll
            self.side_scroll = max(0, self.side_scroll + step)
            if self.side_scroll != old:
                self._render_side_list()
            return
        self._scroll_by(delta)

    def _scroll_by(self, delta):
        step = delta / 120 * self.kit.s(100) if abs(delta) >= 120 else delta * self.kit.s(3)
        old = self.scroll_y
        self.scroll_y += step
        self._clamp_scroll()
        dy = old - self.scroll_y
        if dy:
            self.c.move("grid", 0, dy)
            if getattr(self, "_scroll_job", None):
                self.root.after_cancel(self._scroll_job)
            self._scroll_job = self.root.after(45, self.render_visible)

    def _clamp_scroll(self):
        W, H = self.size()
        visible = H - self.content_top
        self.scroll_y = max(0, min(self.scroll_y, max(0, self.content_h - visible)))

    # ---- thumbnails
    def _thumb_worker(self):
        s = self.kit.s
        while True:
            path, w, h, item, gen = self.thumb_jobs.get()
            if gen != self.grid_gen:
                continue
            tp = self.thumb_paths.get(path)
            if tp is None:
                tp = core.find_thumbnail(path) or ""
                self.thumb_paths[path] = tp
            if not tp:
                continue
            key = (tp, w, h)
            if key not in self.thumb_photos:
                cached = core.thumb_cache_file(tp, s(w), s(h))
                im = None
                if cached and os.path.isfile(cached):
                    try:
                        im = Image.open(cached)
                        im.load()
                    except Exception:  # noqa: BLE001
                        im = None
                if im is None:
                    try:
                        im = round_thumb(tp, s(w), s(h), s(10))
                    except Exception:  # noqa: BLE001
                        self.thumb_paths[path] = ""
                        continue
                    if cached:
                        try:
                            im.save(cached + ".tmp", "PNG")
                            os.replace(cached + ".tmp", cached)
                        except OSError:
                            pass
            else:
                im = None
            self.ui(lambda k_=key, it=item, g=gen, i=im: self._set_thumb(k_, it, g, i))

    def _set_thumb(self, key, item, gen, pil):
        if key not in self.thumb_photos and pil is not None:
            self.thumb_photos[key] = ImageTk.PhotoImage(pil)
        if gen == self.grid_gen and key in self.thumb_photos:
            try:
                self.c.itemconfigure(item, image=self.thumb_photos[key])
                # drop the placeholder icon drawn on top
                x1, y1, x2, y2 = self.c.bbox(item)
                for i in self.c.find_overlapping(x1 + 2, y1 + 2, x2 - 2, y2 - 2):
                    if "thumbicon" in self.c.gettags(i):
                        self.c.delete(i)
            except (tk.TclError, TypeError):
                pass

    # ================================================== switching
    def _sim_guard(self, go):
        if self.cfg.get("warn_sim_running", True) and not self.warned_sim and core.sim_running():
            def ok():
                self.warned_sim = True
                go()
            self.confirm("MSFS 2024 is running", "Changes take effect the next time MSFS starts. Switching add-ons "
                         "while it runs can also make it misbehave. Continue anyway?\n\nThis warning can be "
                         "turned off in Settings.", "Continue", ok)
        else:
            go()

    def switch(self, a: core.Addon, on: bool):
        if self.busy:
            return
        self.change({a.key} if on else set(), set() if on else {a.key}, explicit={a.key}, label=self.caption(a))

    def change(self, want_on, want_off, explicit=(), label=None, after=None, plan=None, record=True):
        """Turn add-ons on/off with dependencies, conflicts and 'never' worked out first.
        plan: an exact plan to apply as is (undo, Clean Community). Every change can be undone."""
        comm = self.cfg.get("community_path")
        if not comm or not os.path.isdir(comm):
            self.alert("Community folder not found", "Choose your MSFS 2024 Community folder in Settings.",
                       on_close=self.open_settings)
            self.render_visible()
            return
        exact = plan is not None
        if plan is None:
            plan = core.resolve(self.cfg, self.by_key, set(want_on), set(want_off), set(explicit))
        before = {a.key for a in self.addons if a.enabled}
        if not plan.enable and not plan.disable:
            blocked = [k for k in want_on if k in self.by_key and self.m(k).get("never")]
            self.set_status("Set to “Never enable”." if blocked else "Nothing to change.")
            self.render_visible()
            if after:
                after()
            return

        def go():
            self.busy = True
            self.set_status("Switching add-ons…")
            # show the result straight away; the rescan afterwards puts right anything that didn't work
            changed = {k_: True for k_ in plan.enable} | {k_: False for k_ in plan.disable}
            for k_, v_ in changed.items():
                if k_ in self.by_key:
                    self.by_key[k_].enabled = v_
            self.flash = set(changed)
            self.render_visible()

            def work():
                return core.apply_plan(self.cfg, self.by_key, plan, comm,
                                       lambda f, msg: self.ui(lambda: self.set_status(msg)))

            def done(res):
                self.busy = False
                if isinstance(res, Exception):
                    self.alert("Couldn't switch add-ons", str(res))
                    res = core.Result()
                self.rescan_links()
                extra = [] if exact else [k for k in res.done_on + res.done_off if k not in set(want_on) | set(want_off)]
                msg = res.message()
                if label and len(res.done_on) + len(res.done_off) == 1:
                    msg = f"{label} {'added to' if res.done_on else 'removed from'} Community."
                elif res.done_on or res.done_off:
                    bits = []
                    if res.done_on:
                        bits.append(f"{len(res.done_on)} added to")
                    if res.done_off:
                        bits.append(f"{len(res.done_off)} removed from")
                    msg = " and ".join(bits) + " Community."
                if extra:
                    msg += f" Includes {len(extra)} linked add-on{'s' if len(extra) != 1 else ''}."
                self.set_status(msg)
                self.rebuild(keep_scroll=True)
                gen = self._flash_gen = getattr(self, "_flash_gen", 0) + 1
                self.root.after(1400, lambda: gen == self._flash_gen and self._end_flash())
                if record and (res.done_on or res.done_off):
                    self.undo_stack = (self.undo_stack + [(msg, before)])[-25:]
                    if not after:
                        self.toast(msg, undo=True)
                if res.errors:
                    self.alert("Some add-ons couldn't be switched", "\n".join("• " + e for e in res.errors))
                if after:
                    after()
            self.bg(work, done)
        self._sim_guard(go)

    def _end_flash(self):
        if self.flash:
            self.flash = set()
            self.render_visible()

    def bulk(self, on: bool):
        keys = {a.key for a in self.view_addons()}
        n = len(keys)
        if not n:
            return
        if on:
            self.change(keys, set(), explicit=set())
        else:
            keys = {k for k in keys if not self.m(k).get("persistent")}
            self.confirm(f"Remove {len(keys)} add-ons from Community?", "Every add-on shown here is taken out of the "
                         "Community folder (Always-on add-ons stay). They stay in your library - nothing is deleted.",
                         "Remove", lambda: self.change(set(), keys))

    def all_off(self):
        keys = {a.key for a in self.addons if a.enabled and not self.m(a).get("persistent")}
        self.confirm("Remove everything from Community?", f"{len(keys)} add-ons will be taken out of Community. "
                     "Always-on add-ons and liveries stay. Nothing is deleted.", "Remove",
                     lambda: self.change(set(), keys))

    # ---- memory slot
    def save_memory(self):
        self.cfg["memory"] = sorted(a.key for a in self.addons if a.enabled)
        self.save()
        self.set_status(f"Saved the current selection ({len(self.cfg['memory'])} add-ons).")

    def restore_memory(self):
        keys = set(self.cfg.get("memory", []))
        if not keys:
            self.alert("Nothing saved yet", "Use Save Current Selection first.")
            return
        on = {a.key for a in self.addons if a.enabled}
        persistent = {k for k in self.by_key if self.m(k).get("persistent")}
        self.change(keys, on - keys - persistent)

    # ================================================== presets
    def new_preset(self, empty=False):
        def make(name):
            if name in self.cfg["presets"]:
                self.confirm("Replace preset?", f"A preset called “{name}” already exists. Replace it?", "Replace",
                             lambda: make2(name))
            else:
                make2(name)

        def make2(name):
            self.cfg["presets"][name] = [] if empty else sorted(a.key for a in self.addons if a.enabled)
            self.cfg["preset_folders"][name] = [] if empty else core.full_folders(self.by_key, self.folders)
            self.save()
            if empty:
                self.view = PRESET + name
                self.start_pick("preset", name)
            else:
                self.select_view(PRESET + name)
        n = sum(a.enabled for a in self.addons)
        sheets.PromptSheet(self, "New Empty Preset" if empty else "New Preset",
                           "Give it a name, then choose its add-ons." if empty else
                           f"Saves the {n} add-ons that are on now. Apply it later to switch to exactly this set.",
                           "Create", make, placeholder="e.g. Airliners, Europe, Bush flying")

    def apply_preset(self, name, mode):
        on, off = core.preset_plan(self.cfg, self.by_key, name, mode)
        self.change(on, off, explicit=set() if mode != "replace" else set(),
                    after=lambda: self.set_status(f"Preset “{name}” {'applied' if mode == 'replace' else 'added' if mode == 'add' else 'removed from Community'}."))

    def preset_menu(self, name, x, y=None, align="right"):
        s = self.kit.s
        Menu(self, x, s(136) if y is None else y, [
            ("Apply Preset", lambda: self.apply_preset(name, "replace")),
            ("Add On Top", lambda: self.apply_preset(name, "add")),
            ("Edit…", lambda: self.start_pick("preset", name)),
            None,
            ("Save Current Selection Into It", lambda: self.update_preset(name)),
            ("Rename…", lambda: self.rename_preset(name)),
            ("Duplicate", lambda: self.duplicate_preset(name)),
            None,
            ("Delete Preset…", lambda: self.delete_preset(name), "danger"),
        ], width=270, align=align)

    def update_preset(self, name):
        n = sum(a.enabled for a in self.addons)
        self.confirm(f"Update “{name}”?", f"The preset will hold the {n} add-ons that are on now.", "Update",
                     lambda: (self.cfg["presets"].__setitem__(name, sorted(a.key for a in self.addons if a.enabled)),
                              self.cfg["preset_folders"].__setitem__(name, core.full_folders(self.by_key, self.folders)),
                              self.save(), self.rebuild(keep_scroll=True),
                              self.set_status(f"Preset “{name}” updated.")))

    def rename_preset(self, name):
        def go(new):
            if new == name:
                return
            if new in self.cfg["presets"]:
                self.alert("Name taken", f"There's already a preset called “{new}”.")
                return
            self.cfg["presets"][new] = self.cfg["presets"].pop(name)
            if name in self.cfg["preset_folders"]:
                self.cfg["preset_folders"][new] = self.cfg["preset_folders"].pop(name)
            for lst in self.cfg["preset_lists"].values():
                lst[:] = [new if p == name else p for p in lst]
            if self.cfg.get("launch_preset") == name:
                self.cfg["launch_preset"] = new
            self.save()
            self.select_view(PRESET + new)
        sheets.PromptSheet(self, "Rename Preset", f"New name for “{name}”.", "Rename", go, text=name)

    def duplicate_preset(self, name):
        new, i = f"{name} copy", 2
        while new in self.cfg["presets"]:
            new, i = f"{name} copy {i}", i + 1
        self.cfg["presets"][new] = list(self.cfg["presets"][name])
        self.cfg["preset_folders"][new] = list(self.cfg["preset_folders"].get(name, []))
        self.save()
        self.select_view(PRESET + new)

    def delete_preset(self, name):
        def go():
            self.cfg["presets"].pop(name, None)
            self.cfg["preset_folders"].pop(name, None)
            for lst in self.cfg["preset_lists"].values():
                lst[:] = [p for p in lst if p != name]
            if self.cfg.get("launch_preset") == name:
                self.cfg["launch_preset"] = ""
            self.save()
            self.select_view(ALL)
        self.confirm(f"Delete “{name}”?", "Only the preset is deleted - your add-ons and what's on stay as they are.",
                     "Delete", go, danger=True)

    # ================================================== pick mode (choose add-ons for a preset / dependency)
    def start_pick(self, kind, target):
        if kind == "preset":
            chosen = set(self.cfg["presets"].get(target, []))
            title, hint = f"Edit “{target}”", "Switch on the add-ons this preset should hold"
        else:
            a = self.by_key.get(target)
            name = self.caption(a) if a else target
            if kind == "deps":
                chosen, title, hint = set(core.deps_of(self.cfg, target)), f"Needs for {name}", \
                    "Switch on what it needs - they turn on with it"
            elif kind == "conflicts":
                chosen, title, hint = set(core.conflicts_of(self.cfg, target)), f"Conflicts for {name}", \
                    "Switch on add-ons to turn off when it turns on"
            else:
                chosen, title, hint = set(core.dependents_of(self.cfg, target)), f"Used by {name}", \
                    f"Switch on add-ons that need {name}"
        self.pick = {"kind": kind, "target": target, "chosen": chosen, "title": title, "hint": hint,
                     "only": False, "return_view": self.view}
        self.view = ALL
        self.rebuild()

    def _pick_toggle(self, key, v):
        (self.pick["chosen"].add if v else self.pick["chosen"].discard)(key)
        self.c.delete("main")
        for e in self.main_entries:
            e.destroy()
        self.search_text = self.search.get()
        self.main_entries = []
        self._build_sidebar()
        self._build_toolbar()
        self.render_visible()

    def _pick_only(self):
        self.pick["only"] = not self.pick["only"]
        self.rebuild()

    def end_pick(self, save):
        p = self.pick
        self.pick = None
        if save and p:
            kind, target, chosen = p["kind"], p["target"], sorted(p["chosen"])
            if kind == "preset":
                self.cfg["presets"][target] = chosen
                self.cfg["preset_folders"][target] = []
                self.set_status(f"Preset “{target}” saved with {len(chosen)} add-ons.")
            elif kind == "deps":
                core.set_meta(self.cfg, target, deps=[k for k in chosen if k != target])
            elif kind == "conflicts":
                core.set_meta(self.cfg, target, conflicts=[k for k in chosen if k != target])
            elif kind == "dependents":
                for k in set(self.by_key) | set(self.cfg["addons"]):
                    deps = core.deps_of(self.cfg, k)
                    if k in chosen and target not in deps:
                        core.set_meta(self.cfg, k, deps=deps + [target])
                    elif k not in chosen and target in deps:
                        core.set_meta(self.cfg, k, deps=[d for d in deps if d != target])
            self.save()
        self.view = p["return_view"] if p else self.view
        self.rebuild()
        if p and p["kind"] != "preset" and p["target"] in self.by_key:
            self.root.after(60, lambda: self.open_addon(self.by_key[p["target"]]))

    # ================================================== menus
    def view_menu(self, x):
        """The ⋯ button next to the filters: bulk actions for what's shown (and the folder's own actions)."""
        s = self.kit.s
        shown = self.view_addons()
        n_out = sum(1 for a in shown if not a.enabled)
        n_in = sum(1 for a in shown if a.enabled and not self.m(a).get("persistent"))   # Always-on stays
        items = []          # only what applies: nothing to add when everything shown is in already, and so on
        if n_out:
            items.append((f"Add {'All ' if n_out == len(shown) and n_out > 1 else ''}{n_out} to Community",
                          lambda: self.bulk(True)))
        if n_in:
            items.append((f"Remove {'All ' if n_out == 0 and n_in > 1 else ''}{n_in} From Community…",
                          lambda: self.bulk(False)))
        if not items:
            items.append(("Nothing here to add or remove", None))
        if self.view.startswith(FOLDER):
            path = self.view[len(FOLDER):]
            items += [None, ("Folder", None, "header"), ("Folder Options…", lambda: self.folder_menu(path, x))]
        Menu(self, x, s(136), items, width=320, align="right")

    def main_menu(self, x):
        s = self.kit.s
        Menu(self, x, s(70), [
            ("Presets", None, "header"),
            ("New Preset From What's On…", self.new_preset),
            ("New Empty Preset…", lambda: self.new_preset(empty=True)),
            ("Apply Several Presets…", lambda: sheets.MultiPresetSheet(self)),
            None,
            ("Selection", None, "header"),
            ("Save Current Selection", self.save_memory),
            ("Restore Saved Selection", self.restore_memory),
            ("Remove Everything From Community…", self.all_off),
            ("Undo Last Change", self.undo) if self.undo_stack else ("Nothing to Undo", None),
            None,
            ("Restore Community", self.restore_clean) if self.cfg.get("clean_saved") is not None
            else ("Clean Community…", self.clean_community),
            ("Manage Tags…", lambda: sheets.TagsSheet(self)),
            ("Show Hidden Add-ons", self.toggle_hidden, ("check", bool(self.cfg.get("show_hidden")))),
            ("Install Add-ons…", self.open_addon_installer),
            ("Check for Updates…", lambda: self.check_updates(manual=True)),
            ("Settings…", self.open_settings),
        ], width=280, align="right")

    def toggle_hidden(self):
        self.cfg["show_hidden"] = not self.cfg.get("show_hidden")
        self.save()
        self.rebuild()

    def addon_menu(self, a: core.Addon, x, y, align="right"):
        m = self.m(a)
        Menu(self, x, y, [
            ("Remove from Community", lambda: self.switch(a, False)) if a.enabled
            else ("Add to Community", lambda: self.switch(a, True)),
            ("Deselect" if a.key in self.sel else "Select", lambda: self.toggle_sel(a.key)),
            None,
            ("Details…", lambda: self.open_addon(a)),
            ("Open Folder", lambda: open_in_explorer(a.path)),
            ("Open manifest.json", lambda: open_in_explorer(os.path.join(a.path, "manifest.json"))),
            None,
            ("Always On", lambda: self.set_flag(a, "persistent"), ("check", bool(m.get("persistent")))),
            ("Never Enable", lambda: self.set_flag(a, "never"), ("check", bool(m.get("never")))),
            ("Hide From Library", lambda: self.set_flag(a, "hidden"), ("check", bool(m.get("hidden")))),
            None,
            ("Choose What It Needs…", lambda: self.start_pick("deps", a.key)),
            ("Make It Needed By…", lambda: self.start_pick("dependents", a.key)),
            ("Choose What It Turns Off…", lambda: self.start_pick("conflicts", a.key)),
            ("Tags…", lambda: sheets.AddonTagsSheet(self, a)),
            ("Presets…", lambda: sheets.AddonPresetsSheet(self, a)),
        ] + ([] if a.lm else [
            None,
            ("Move to Folder…", lambda: self.move_addon(a)),
            ("Regenerate layout.json", lambda: self.regen_layout(a)),
            ("Delete Add-on…", lambda: self.delete_addon(a), "danger"),
        ]), width=260, align=align)

    def set_flag(self, a, flag):
        val = not self.m(a).get(flag)
        kw = {flag: val}
        if flag == "persistent" and val:
            kw["never"] = False
        if flag == "never" and val:
            kw["persistent"] = False
        core.set_meta(self.cfg, a.key, **kw)
        self.save()
        if flag == "persistent" and val and not a.enabled:
            self.change({a.key}, set(), explicit={a.key})
        elif flag == "never" and val and a.enabled:
            self.confirm("Remove it from Community now?", f"{self.caption(a)} is in Community. Take it out now?", "Remove",
                         lambda: self.change(set(), {a.key}), cancel_text="Leave It",
                         on_cancel=lambda: self.rebuild(keep_scroll=True))
        else:
            self.rebuild(keep_scroll=True)

    def folder_menu(self, path, x, y=None, align="right"):
        s = self.kit.s
        if any(core.under(path, d) for d in self.lm_dirs):
            Menu(self, x, s(136) if y is None else y, [
                ("Open Folder", lambda: open_in_explorer(path)),
                ("Livery package - managed in Liveries", None, "header"),
            ], width=290, align=align)
            return
        is_root = any(core.norm(path) == core.norm(r) for r in self.roots())
        entries = [
            ("Open Folder", lambda: open_in_explorer(path)),
            ("New Folder Inside…", lambda: self.new_folder(path)),
            ("Folder Colour…", lambda: sheets.ColorSheet(self, path)),
        ]
        if is_root:
            entries.append(("Rename in Sidebar…", lambda: self.caption_root(path)))
        entries.append(None)
        entries.append(("Delete Folder (If Empty)…", lambda: self.delete_folder(path), "danger"))
        Menu(self, x, s(136) if y is None else y, entries, width=270, align=align)

    # ================================================== add-on actions
    def open_addon(self, a):
        sheets.AddonSheet(self, a)

    # ================================================== details panel
    def _inspected(self, full_w):
        k = self.inspect_key
        if not k or self.pick or not self.is_addon_view() or k not in self.by_key:
            return None
        if full_w / self.kit.scale - INSP_W - 16 < INSP_MIN_LIST:
            return None
        return self.by_key[k]

    def inspect(self, a):
        """Show an add-on in the details panel (or the full details window when there's no room for it)."""
        W, _ = self.size()
        self.cursor_key = a.key
        self.c.focus_set()                  # so Space / arrows go to the list, not the search box
        if (W - self.gx - self.kit.s(24)) / self.kit.scale - INSP_W - 16 < INSP_MIN_LIST:
            self.render_visible()
            self.open_addon(a)
            return
        if self.inspect_key == a.key and self.insp:
            return
        self.inspect_key = a.key
        self.rebuild(keep_scroll=True)

    def close_inspector(self):
        self.inspect_key = None
        self.rebuild(keep_scroll=True)

    def _build_inspector(self, a):
        s, k = self.kit.s, self.kit
        W, H = self.size()
        T = ("main", "chrome", "insp")
        pw = INSP_W
        x = W - s(24) - s(pw)
        y = s(146)
        ph = (H - y) / k.scale - 24
        self.panel(x, y, pw, ph, 16, T, 20, 40, (16, 80, 8), slot="insp")
        Button(k, x + s(pw - 12 - 30), y + s(12), 30, 30, "", "plain", icon_name="close", icon_size=13,
               command=self.close_inspector, tags=T)
        cx, inner = x + s(16), pw - 32
        cy = y + s(16)
        if ph > 560:
            th = int(inner * 0.5625)
            self._thumb(a, cx, cy + s(34), inner, th, T)
            cy += s(34 + th + 14)
        else:
            cy += s(40)
        nf = k.font(16, kind="semibold")
        name = k.truncate(self.caption(a), nf, s(inner), 2)
        t = self.c.create_text(cx, cy, anchor="nw", text=name, fill=TEXT, font=nf, width=s(inner), tags=T)
        cy = self.c.bbox(t)[3] + s(4)
        self.c.create_text(cx, cy, anchor="nw", text=k.truncate(a.creator or a.name, k.font(12), s(inner)),
                           fill=rgb_hex(BLUE_TEXT), font=k.font(12), tags=T)
        cy += s(30)
        # in / out of Community
        box = k.photo(("inspbox", inner), lambda: rounded(s(inner), s(46), s(11), (255, 255, 255, 12),
                                                          (255, 255, 255, 22)))
        self.c.create_image(cx, cy, anchor="nw", image=box, tags=T)
        Toggle(k, cx + s(10), cy + s(9), a.enabled, lambda v: self.switch(a, v), tags=T)
        lf = k.font(13, kind="semibold")
        self.c.create_text(cx + s(66), cy + s(23), anchor="w", text=IN_C if a.enabled else OUT_C,
                           fill="#3DD68C" if a.enabled else TEXT2, font=lf, tags=T)
        cy += s(60)
        m = self.m(a)
        facts = [("Type", a.ctype), ("Built for", f"MSFS {a.build}"), ("Version", a.version or "-"),
                 ("Size", core.human_size(self.size_of(a)) or "…"), ("Folder", self.folder_label(a) or "-")]
        flags = [t for t, on in (("Always on", m.get("persistent")), ("Never enable", m.get("never")),
                                 ("Same name as another add-on", a.duplicate), ("Hidden", m.get("hidden"))) if on]
        if flags:
            facts.append(("Marked", ", ".join(flags)))
        needs = core.deps_of(self.cfg, a.key, self.by_key)
        if needs:
            facts.append(("Needs", ", ".join(self.dep_name(d) for d in needs)))
        used = core.dependents_of(self.cfg, a.key, self.by_key)
        if used:
            facts.append(("Needed by", ", ".join(self.dep_name(d) for d in used)))
        presets = self.presets_with(a.key)
        if presets:
            facts.append(("Presets", ", ".join(presets)))
        if self.tags_of(a):
            facts.append(("Tags", ", ".join(self.tags_of(a))))
        bottom = y + s(ph) - s(60)
        f, lf2 = k.font(12), k.font(11.5)
        for label, val in facts:
            if cy + s(22) > bottom:
                break
            self.c.create_text(cx, cy, anchor="nw", text=label, fill=TEXT3, font=lf2, tags=T)
            lines = 2 if label in ("Needs", "Needed by", "Presets", "Marked") else 1
            vt = self.c.create_text(cx + s(84), cy, anchor="nw", text=k.truncate(val, f, s(inner - 84), lines),
                                    fill=TEXT2, font=f, width=s(inner - 84), tags=T)
            cy = max(cy + s(22), self.c.bbox(vt)[3] + s(6))
        if a.key in self.problems:
            missing = ", ".join(self.dep_name(d) for d, _ in self.problems[a.key])
            if cy + s(40) < bottom:
                self.c.create_text(cx, cy + s(4), anchor="nw", text=k.truncate("⚠ Missing: " + missing, f, s(inner), 2),
                                   fill="#FFC75A", font=f, width=s(inner), tags=T)
        by = y + s(ph) - s(48)
        bf = k.font(12.5, kind="semibold")
        Button(k, cx, by, 104, 32, "Folder", "glass", icon_name="folder", icon_size=14, font=bf, radius=9,
               command=lambda: open_in_explorer(a.path), tags=T)
        Button(k, cx + s(112), by, inner - 112 - 42, 32, "All Details…", "glass", font=bf, radius=9,
               command=lambda: self.open_addon(a), tags=T)
        Button(k, cx + s(inner - 34), by, 34, 32, "", "glass", icon_name="more", icon_size=14, radius=9,
               command=lambda: self.addon_menu(a, cx + s(inner), by + s(36)), tags=T)

    # ================================================== keyboard
    def _keys_ok(self):
        return not (self.sheets or self.pick or self.busy or self.c.find_withtag("pop")) and self.is_addon_view()

    def _list_order(self):
        return [it for it, _x, _y in self.pos if isinstance(it, core.Addon)]

    def _key_move(self, step):
        if not self._keys_ok():
            return
        order = self._list_order()
        if not order:
            return
        keys = [a.key for a in order]
        i = keys.index(self.cursor_key) + step if self.cursor_key in keys else (0 if step > 0 else len(keys) - 1)
        i = max(0, min(len(keys) - 1, i))
        self.cursor_key = keys[i]
        if self.c.focus_get() is not self.c:
            self.c.focus_set()
        # keep it in view
        _H = self.size()[1]
        y = next(yy for it, _x, yy in self.pos if it is order[i])
        view_h = _H - self.content_top - self.kit.s(20)
        if y < self.scroll_y:
            self.scroll_y = y
        elif y + self.item_h > self.scroll_y + view_h:
            self.scroll_y = y + self.item_h - view_h
        self._clamp_scroll()
        if self.insp:
            self.inspect_key = self.cursor_key
            self.rebuild(keep_scroll=True)
        else:
            self.render_visible()
        return "break"

    def _key_space(self, e=None):
        if isinstance(self.root.focus_get(), tk.Entry) or not self._keys_ok():
            return
        a = self.by_key.get(self.cursor_key)
        if a and any(x is a for x in self._list_order()):
            self.switch(a, not a.enabled)
        return "break"

    def _key_enter(self, e=None):
        if isinstance(self.root.focus_get(), tk.Entry) or not self._keys_ok():
            return
        a = self.by_key.get(self.cursor_key)
        if a:
            self.inspect(a)
        return "break"

    def _key_find(self, e=None):
        if hasattr(self, "search") and not self.sheets:
            self.search.entry.focus_set()
            self.search.entry.select_range(0, "end")
        return "break"

    def regen_layout(self, a):
        if self.lm_blocked(a, "changed"):
            return
        def work():
            return core.write_layout(a.path)

        def done(r):
            if isinstance(r, Exception):
                self.alert("Couldn't regenerate layout.json", str(r))
            else:
                self.set_status(f"layout.json regenerated for {self.caption(a)} ({core.human_size(r)}).")
        self.confirm("Regenerate layout.json?", f"Rebuilds the file list MSFS reads for {self.caption(a)} - useful "
                     "after you've changed files inside it.",
                     "Regenerate", lambda: (self.set_status("Regenerating layout.json…"), self.bg(work, done)))

    def delete_addon(self, a):
        if self.lm_blocked(a, "deleted"):
            return
        def go():
            def work():
                core.delete_addon(self.cfg, a, self.cfg.get("community_path"))
                core.forget(self.cfg, a.key)
                self.ui(self.save)

            def done(r):
                if isinstance(r, Exception):
                    self.alert("Couldn't delete it", str(r))
                self.refresh(after=f"Deleted {self.caption(a)}." if not isinstance(r, Exception) else None)
            self.bg(work, done)
        self._sim_guard(lambda: self.confirm(
            f"Delete “{self.caption(a)}”?", f"The add-on folder will be permanently deleted from your drive:\n"
            f"{a.path}\n\nThis can't be undone.", "Delete", go, danger=True))

    def move_addon(self, a):
        if self.lm_blocked(a, "moved"):
            return
        def go(dest):
            if core.norm(dest) == core.norm(a.folder):
                return

            def work():
                return core.move_addon(self.cfg, a, dest, self.cfg.get("community_path"))

            def done(r):
                if isinstance(r, Exception):
                    self.alert("Couldn't move it", str(r))
                    return
                self.refresh(after=f"Moved {self.caption(a)}.")
            self.set_status(f"Moving {self.caption(a)}…")
            self.bg(work, done)
        sheets.FolderPickSheet(self, f"Move “{self.caption(a)}” to…", go, exclude_inside=a.path)

    def move_into_library(self, item):
        if not self.cfg["library_roots"]:
            self.alert("No library folder", "Add a library folder in Settings first.")
            return

        def go(dest):
            def work():
                return core.move_into_library(item, dest, self.cfg)

            def done(r):
                if isinstance(r, Exception):
                    self.alert("Couldn't move it", str(r))
                self.refresh(after=None if isinstance(r, Exception) else f"Moved {item.name} into your library - "
                                                                            "it stays on.")
            self.set_status(f"Moving {item.name}…")
            self.bg(work, done)
        self._sim_guard(lambda: sheets.FolderPickSheet(
            self, f"Move “{item.name}” to…", go,
            note="The folder moves into your library and a link takes its place, so it stays on."))

    def move_to_community(self, a):
        if self.lm_blocked(a, "moved"):
            return
        def go():
            def work():
                return core.move_to_community(self.cfg, a, self.cfg.get("community_path"))

            def done(r):
                if isinstance(r, Exception):
                    self.alert("Couldn't move it", str(r))
                self.refresh(after=None if isinstance(r, Exception) else f"Moved {self.caption(a)} into Community.")
            self.bg(work, done)
        self._sim_guard(lambda: self.confirm(
            f"Move “{self.caption(a)}” into Community?", "The real folder moves into the Community folder, so it's "
            "always on and no longer managed here.", "Move", go))

    def remove_links(self, items):
        def work():
            errs = []
            for i in items:
                try:
                    core.remove_link(i.path)
                except OSError as e:
                    errs.append(f"{i.name}: {e}")
            return errs

        def done(errs):
            if isinstance(errs, Exception):
                errs = [str(errs)]
            if errs:
                self.alert("Some links couldn't be removed", "\n".join(errs))
            self.refresh(after=f"Removed {len(items) - len(errs)} broken link{'s' if len(items) != 1 else ''}.")
        self.bg(work, done)

    def remove_broken(self):
        items = [i for i in self.community if i.kind == "broken"]
        self.confirm(f"Remove {len(items)} broken links?", "These links point to folders that no longer exist. "
                     "Only the links are removed.", "Remove", lambda: self.remove_links(items), danger=True)

    # ---- folders
    def new_folder(self, parent):
        def go(name):
            p = os.path.join(parent, name)
            try:
                os.makedirs(p)
            except OSError as e:
                self.alert("Couldn't create the folder", str(e))
                return
            self.refresh(after=f"Created {name}.")
        sheets.PromptSheet(self, "New Folder", f"Inside {os.path.basename(parent.rstrip(os.sep)) or parent}.",
                           "Create", go, placeholder="e.g. Airports")

    def delete_folder(self, path):
        try:
            has_files = any(files for _, _, files in os.walk(path))
        except OSError:
            has_files = True
        if has_files:
            self.alert("Folder isn't empty", "Only empty folders can be deleted here. Move or delete its add-ons first.")
            return
        if any(core.norm(path) == core.norm(r) for r in self.roots()):
            self.alert("This is a library folder", "Remove it from Settings → Library instead.")
            return

        def go():
            try:
                shutil_rm(path)
            except OSError as e:
                self.alert("Couldn't delete it", str(e))
            self.view = ALL
            self.refresh()
        self.confirm(f"Delete “{os.path.basename(path)}”?", "The empty folder will be deleted.", "Delete", go,
                     danger=True)

    def caption_root(self, path):
        def go(name):
            if name.strip():
                self.cfg["root_captions"][path] = name.strip()
            else:
                self.cfg["root_captions"].pop(path, None)
            self.save()
            self.rebuild(keep_scroll=True)
        sheets.PromptSheet(self, "Rename in Sidebar", "Only the name shown here changes, not the folder on disk. "
                           "Leave empty for the folder's own name.", "Save", go,
                           text=self.cfg["root_captions"].get(path, ""), allow_empty=True)

    def add_library_root(self):
        d = filedialog.askdirectory(parent=self.root, title="Choose the folder that holds your add-ons")
        if not d:
            return
        d = os.path.normpath(d)
        comm = self.cfg.get("community_path")
        if comm and (core.under(d, comm) or core.under(comm, d)):
            self.alert("Not the Community folder", "Your library must be a separate folder - the manager links "
                       "add-ons from it into Community.")
            return
        if d not in self.cfg["library_roots"]:
            self.cfg["library_roots"].append(d)
            self.save()
        self.refresh()

    # ================================================== launch
    def launch(self):
        if core.sim_running():
            self.alert("MSFS 2024 is already running", "Close it first if you want to switch add-ons before starting.")
            return
        if self.cfg.get("ask_preset_on_launch", True):
            sheets.LaunchSheet(self)
        else:
            self.do_launch(self.cfg.get("launch_preset", ""))

    def do_launch(self, preset):
        def start():
            self.set_status("Starting MSFS 2024…")
            threading.Thread(target=core.launch_in_background,
                             args=(self.cfg, lambda m: self.ui(lambda: self.set_status(m))), daemon=True).start()
            if self.cfg.get("close_after_launch"):
                self.root.after(2500, self.quit)
        if preset and preset in self.cfg["presets"]:
            on, off = core.preset_plan(self.cfg, self.by_key, preset, "replace")
            self.change(on, off, after=start)
        else:
            start()

    # ================================================== sheets plumbing / dialogs
    def push_sheet(self, sheet):
        self.sheets.append(sheet)
        self._hide_main_entries(True)
        for sh_ in self.sheets[:-1]:
            for e in sh_.entries:
                self.c.itemconfigure(e.win, state="hidden")
        self.c.configure(cursor="")

    def pop_sheet(self, sheet):
        if sheet in self.sheets:
            self.sheets.remove(sheet)
        if self.sheets:
            for e in self.sheets[-1].entries:
                self.c.itemconfigure(e.win, state="normal")
        else:
            self._hide_main_entries(False)
            if self._pending_scale:
                self.root.after(50, lambda: self.set_scale(self._pending_scale or self.kit.scale))

    def _hide_main_entries(self, hide):
        for e in getattr(self, "main_entries", []):
            try:
                self.c.itemconfigure(e.win, state="hidden" if hide else "normal")
            except tk.TclError:
                pass

    def _text_h(self, text, size, kind="text", width=404) -> int:
        k = self.kit
        item = self.c.create_text(-10000, -10000, text=text, anchor="nw", font=k.font(size, kind=kind), width=k.s(width))
        x0, y0, x1, y1 = self.c.bbox(item) or (0, 0, 0, 0)
        self.c.delete(item)
        return int((y1 - y0) / k.scale) + 1

    def _dialog(self, title, message, max_h=None, on_close=None, extra_h=0):
        title_h = self._text_h(title, 17, "semibold")
        msg_y = 26 + title_h + 10
        h = msg_y + self._text_h(message, 13) + 24 + extra_h + 34 + 24
        if max_h:
            h = min(max_h, h)
        sh_ = sheets.Sheet(self, 460, h, on_close=on_close)
        sh_.text(28, 26, title, 17, kind="semibold", width=404)
        sh_.text(28, msg_y, message, 13, TEXT2, width=404)
        return sh_, h

    def alert(self, title, message, button="OK", on_close=None):
        lines = message.split("\n")
        cut = 0
        while len(lines) - cut > 4 and 26 + self._text_h(title, 17, "semibold") + 10 + self._text_h(
                "\n".join(lines[:len(lines) - cut] + (["  …and 0 more"] if cut else [])), 13) + 82 > 560:
            cut += max(1, (len(lines) - cut) // 8)
        if cut:
            message = "\n".join(lines[:len(lines) - cut] + [f"  …and {cut} more"])
        sh_, h = self._dialog(title, message, max_h=560, on_close=on_close)
        sh_.button(460 - 28 - 96, h - 58, 96, 34, button, "primary", command=sh_.close)

    def confirm(self, title, message, ok_text, on_ok, danger=False, cancel_text="Cancel", on_cancel=None,
                switch=None):
        """switch=(label, detail, start_value): adds an on/off row; on_ok then gets its value."""
        row_h = (36 + self._text_h(switch[1], 11.5, width=330) + 14) if switch else 0
        sh_, h = self._dialog(title, message, extra_h=row_h)
        if switch:
            label, detail, start = switch
            state = {"on": bool(start)}
            ry = h - 58 - 16 - row_h + 12
            sh_.separator(28, ry - 8, 404)
            sh_.text(28, ry + 4, label, 13, kind="semibold")
            sh_.text(28, ry + 24, detail, 11.5, TEXT3, width=330)
            Toggle(self.kit, sh_.X(460 - 28 - 46), sh_.Y(ry + 4), state["on"],
                   command=lambda v: state.__setitem__("on", bool(v)), tags=(sh_.tag,))
            plain_ok = on_ok
            on_ok = lambda: plain_ok(state["on"])  # noqa: E731
        sh_.button(460 - 28 - 110, h - 58, 110, 34, ok_text, "danger" if danger else "primary",
                   command=lambda: (sh_.close(), on_ok()))
        cw = max(96, int(self.kit.font(13).measure(cancel_text) / self.kit.scale) + 36)
        sh_.button(460 - 28 - 110 - 10 - cw, h - 58, cw, 34, cancel_text, "glass",
                   command=lambda: (sh_.close(), on_cancel and on_cancel()))

    # ================================================== startup
    def first_run(self):
        threading.Thread(target=lcore.cleanup_stale_temp, daemon=True).start()
        if core.import_livery_settings(self.cfg):
            self.root.after(1500, lambda: self.toast("Your MSFS Livery Manager settings were brought over."))
        self.save()
        # settings are in, so the old app's own AppData folder goes (its contents move into ours)
        threading.Thread(target=core.retire_livery_app_folders, daemon=True).start()
        self.layout()
        if not self.cfg.get("community_path"):
            path, found = core.detect_community("")
            if path:
                self.cfg.update(community_path=path, sim_version=found)
                self.save()
        if not self.cfg.get("setup_done"):
            sheets.WelcomeSheet(self)
            return
        self._auto_backup()
        self.refresh(keep_scroll=False)
        if self.cfg.get("check_updates", True) and core.is_frozen():
            self.root.after(6000, self.check_updates)

    def _auto_backup(self):
        days, folder = int(self.cfg.get("backup_days") or 0), self.cfg.get("backup_dir")
        if days and folder and time.time() - float(self.cfg.get("last_backup") or 0) > days * 86400:
            try:
                core.backup_config(self.cfg, folder)
                self.cfg["last_backup"] = time.time()
                self.save()
            except OSError:
                pass

    def open_settings(self):
        sheets.SettingsSheet(self)


def shutil_rm(path):
    """Delete an empty folder tree (sub-folders only, no files)."""
    for dirpath, _dirnames, _files in os.walk(path, topdown=False):
        os.rmdir(dirpath)


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
