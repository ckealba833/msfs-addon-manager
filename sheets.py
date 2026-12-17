"""
MSFS Addon Manager - dialogs (glass sheets drawn over the dimmed window).
"""

from __future__ import annotations

import math
import os
import threading
import time
from tkinter import filedialog

from PIL import ImageDraw, ImageTk

import core
import livery_core as lcore
from kit import (BLUE_TEXT, GREEN, TEXT, TEXT2, TEXT3, Button, Toggle, app_badge, hex_rgb,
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
                             tags=(sh.tag, self.tag))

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
# Welcome
# ======================================================================

class WelcomeSheet(Sheet):
    def __init__(self, app):
        super().__init__(app, 500, 430, closable=False)
        self.step1()

    def clear(self):
        for e in self.entries:
            e.destroy()
        self.entries = []
        ids = self.c.find_withtag(self.tag)
        for i in ids[2:]:          # keep the dim layer and the panel
            self.c.delete(i)

    def head(self, title, msg):
        s = self.kit.s
        badge = self.kit.photo(("badge", 64), lambda: app_badge(s(64)))
        self.c.create_image(self.X(250), self.Y(66), image=badge, tags=(self.tag,))
        self.text(250, 112, title, 20, kind="semibold", anchor="n")
        self.text(250, 144, msg, 13, TEXT2, anchor="n", width=420, justify="center")

    def step1(self):
        cfg = self.app.cfg
        if cfg.get("community_path"):
            self.step2()
            return
        self.head("Welcome to MSFS Addon Manager", "Which version of MSFS 2024 do you have?\n"
                                                     "This is used to find your Community folder.")
        self.button(70, 222, 360, 40, "Microsoft Store / Xbox App", "primary", command=lambda: self.pick("MS_STORE"))
        self.button(70, 272, 360, 40, "Steam", "glass", command=lambda: self.pick("STEAM"))
        self.button(70, 322, 360, 40, "Choose Community folder…", "plain", command=lambda: self.pick("CUSTOM"))

    def pick(self, version):
        path = None
        if version != "CUSTOM":
            path, _ = core.detect_community(version)
        if not path:
            path = filedialog.askdirectory(parent=self.app.root, title="Select your MSFS 2024 Community folder")
            if not path:
                return
        self.app.cfg.update(sim_version=version, community_path=os.path.normpath(path))
        self.app.save()
        self.clear()
        self.step2()

    def step2(self):
        self.head("Where are your add-ons?", "Keep your add-ons in a folder of your own (sub-folders are fine). "
                  "Switching one on links it into Community - nothing is copied.")
        self.button(70, 232, 360, 40, "Choose Add-ons Folder…", "primary", command=self.choose)
        self.text(250, 290, "Already have add-ons in Community? After this, open\nTools → Community Folder and use "
                  "“Move to Library…”.", 12, TEXT3, anchor="n", justify="center", width=420)
        self.button(70, 352, 360, 40, "Later", "plain", command=self.done)

    def choose(self):
        d = filedialog.askdirectory(parent=self.app.root, title="Choose the folder that holds your add-ons")
        if not d:
            return
        d = os.path.normpath(d)
        comm = self.app.cfg.get("community_path", "")
        if comm and (core.under(d, comm) or core.under(comm, d)):
            self.app.alert("Not the Community folder", "Pick a separate folder - the manager links add-ons from it "
                           "into Community.")
            return
        if d not in self.app.cfg["library_roots"]:
            self.app.cfg["library_roots"].append(d)
        self.app.save()
        self.close()
        self.app.ask_root_style(d, lambda: self.app.refresh(keep_scroll=False))

    def done(self):
        self.close()
        self.app.refresh(keep_scroll=False)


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
            self.app.confirm("Turn it off now?", f"{self.app.caption(a)} is set to Never enable but is on.",
                             "Turn Off", lambda: self.app.change(set(), {a.key}), cancel_text="Leave On",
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
        self.button(540 - 28 - 130 - 8 - 120 - 8 - 100, by, 100, 34, "Turn Off", "glass",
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
    TABS = ["General", "Library", "Liveries", "Launch", "Official Folder", "Backup"]

    def __init__(self, app):
        H = min(640, int(app.size()[1] / app.kit.scale) - 40)
        super().__init__(app, self.W, H)
        self.H = H
        c = app.cfg
        self.v = {k: c.get(k) for k in ("sim_version", "community_path", "link_type", "auto_disable_deps",
                                        "warn_sim_running", "copy_from_community", "hide_empty_folders",
                                        "preset_auto_new", "launch_target", "launch_exe", "fast_launch",
                                        "ask_preset_on_launch", "close_after_launch", "official_enabled",
                                        "official_path", "official_library", "backup_dir", "backup_days",
                                        "auto_refresh", "show_all_aircraft")}
        self.folder_values: dict[str, str] = {}      # typed aircraft folder names, kept while switching tabs
        self.folder_entries: dict = {}
        self.liv_dev = app.liv_dev_of(app.liv_sel()) or lcore.DEVELOPERS[0]
        self.v["library_roots"] = list(c["library_roots"])
        self.v["flat_roots"] = list(c.get("flat_roots", []))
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
         "Official Folder": self._official, "Backup": self._backup, "Liveries": self._liveries}[self.tab](110)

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
        rows = (("auto_disable_deps", "Turn off unused dependencies",
                 "When nothing that needs a library is on any more, turn the library off too"),
                ("warn_sim_running", "Warn when MSFS is running", "Ask before switching add-ons while the sim runs"),
                ("preset_auto_new", "New add-ons join folder presets",
                 "If a folder was fully on when a preset was saved, add-ons added to it later join the preset"),
                ("hide_empty_folders", "Hide empty folders", "Don't list library folders that hold no add-ons"))
        for i, (key, label, detail) in enumerate(rows):
            if i:
                self.c.create_line(self.X(44), self.Y(y + i * 54), self.X(W - 44), self.Y(y + i * 54), fill="#45454A",
                                   tags=self.T())
            self.switch(44, y + i * 54 + 9, W - 88, key, label, detail)

    def _library(self, y):
        W = self.W
        self.sec(28, y, "Your add-ons folders")
        self.txt(28, y + 18, "Every add-on in these folders (and their sub-folders) is listed. Each add-on is a "
                             "folder with a manifest.json.", 11.5, TEXT2, width=W - 56)
        roots = self.v["library_roots"]
        top = y + 52
        h = max(1, len(roots)) * 50 + 8
        h = min(h, self.H - top - 262)
        self.c.create_image(self.X(28), self.Y(top), anchor="nw", tags=self.T(), image=self.kit.photo(
            ("grp", W - 56, h), lambda: rounded(self.kit.s(W - 56), self.kit.s(h), self.kit.s(12), (255, 255, 255, 14),
                                                (255, 255, 255, 22), sheen=False)))
        if not roots:
            self.txt(44, top + 16, "No folders yet.", 12.5, TEXT3)
        for i, r in enumerate(roots):
            ry = top + 4 + i * 50
            if ry + 50 > top + h:
                break
            cap = self.app.cfg["root_captions"].get(r)
            self.txt(44, ry + 8, cap or os.path.basename(r.rstrip("\\/")) or r, 13, kind="semibold")
            self.txt(44, ry + 27, self.kit.truncate(r.replace("\\", "/"), self.kit.font(11), self.kit.s(W - 440)), 11,
                     TEXT3)
            self.btn(W - 28 - 16 - 90, ry + 10, 90, "Remove", lambda rr=r: self._remove_root(rr), "danger", h=30)
            flat = r in self.v["flat_roots"]
            sx = W - 28 - 16 - 90 - 14 - 194
            img = self.kit.photo(("seg", 194, 30), lambda: rounded(self.kit.s(194), self.kit.s(30), self.kit.s(8),
                                                                   (255, 255, 255, 16), (255, 255, 255, 26)))
            self.c.create_image(self.X(sx), self.Y(ry + 10), anchor="nw", image=img, tags=self.T())
            for j, (label, val) in enumerate((("Folders", False), ("By type", True))):
                Button(self.kit, self.X(sx + 3 + j * 94), self.Y(ry + 13), 94, 24, label,
                       "chip_on" if flat == val else "chip", radius=6, font=self.kit.font(12, kind="semibold"),
                       command=lambda rr=r, vv=val: self._set_flat(rr, vv), tags=self.T())
        y = top + h + 12
        self.btn(28, y, 160, "Add Folder…", self._add_root)
        y += 56
        self.sec(28, y, "Taking folders out of Community")
        self.group(28, y + 18, W - 56, 58)
        self.switch(44, y + 27, W - 88, "copy_from_community", "Copy, then delete (instead of move)",
                    "Slower, but safer when Community and the library are on different drives")
        y += 90
        self.group(28, y, W - 56, 58)
        self.switch(44, y + 9, W - 88, "auto_refresh", "Refresh automatically",
                    "Rescan when add-ons are added, removed or renamed in Explorer")

    def _liveries(self, y):
        from kit import Entry  # noqa: PLC0415
        W, k, s = self.W, self.kit, self.kit.s
        app, cfg = self.app, self.app.cfg
        self.group(28, y, W - 56, 58)
        self.switch(44, y + 9, W - 88, "show_all_aircraft", "Show all aircraft",
                    "Off: aircraft that aren't installed are hidden and can't get liveries")
        y += 74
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
        self.btn(28, self.H - 58, 170, "Organise Liveries…", lambda: (self.close(), app.offer_organise()))
        self.btn(206, self.H - 58, 150, "Fix Long Paths…", self._fix_long_paths)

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

    def _official(self, y):
        W = self.W
        self.txt(28, y, "Advanced. Move add-ons you bought out of MSFS's Official folder into a folder of your own "
                        "(e.g. on another drive) and switch them like any other add-on - their links go into the real "
                        "Official folder instead of Community. Turned-off ones look missing to the sim, which may "
                        "offer to download them again: that's expected.", 12, TEXT2, width=W - 56)
        y += 92
        self.group(28, y, W - 56, 58)
        self.switch(44, y + 9, W - 88, "official_enabled", "Link add-ons into the Official folder", "")
        y += 76
        self.sec(28, y, "MSFS Official folder")
        self.field("official_path", 28, y + 18, W - 56 - 220, "…\\Official\\OneStore  or  …\\Official\\Steam")
        self.btn(W - 28 - 210, y + 18, 100, "Browse…", lambda: self._browse("official_path", "Select the Official "
                                                                             "folder (OneStore or Steam)"))
        self.btn(W - 28 - 104, y + 18, 104, "Auto-detect", self._detect_official)
        y += 70
        self.sec(28, y, "Your folder for these add-ons")
        self.field("official_library", 28, y + 18, W - 56 - 110, "e.g. D:\\MSFS Official Addons")
        self.btn(W - 28 - 100, y + 18, 100, "Browse…", lambda: self._browse("official_library",
                                                                             "Choose your folder for Official add-ons"))
        self.txt(28, y + 60, "Must not be inside one of your other library folders.", 11.5, TEXT3)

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

    def _detect_official(self):
        self._read_fields()
        c = core.official_candidates(self.v.get("community_path") or "")
        if c:
            self.v["official_path"] = c[0]
            self._draw()
        else:
            self.app.alert("Couldn't find it", "No Official\\OneStore or Official\\Steam folder next to Community.")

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
                self.app.ask_root_style(d, self._draw, flat_list=self.v["flat_roots"])
                return
        self._draw()

    def _set_flat(self, r, flat):
        self._read_fields()
        lst = self.v["flat_roots"]
        if flat and r not in lst:
            lst.append(r)
        elif not flat and r in lst:
            lst.remove(r)
        self._draw()

    def _remove_root(self, r):
        on = [a for a in self.app.addons if a.enabled and core.under(a.path, r)]
        if on:
            self.app.alert("Add-ons are on", f"{len(on)} add-ons in this folder are on. Turn them off first, or their "
                           "links stay in Community.")
            return
        self._read_fields()
        self.v["library_roots"] = [x for x in self.v["library_roots"] if x != r]
        self.v["flat_roots"] = [x for x in self.v["flat_roots"] if x != r]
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
            self.app.refresh()
        self.app.confirm("Restore settings?", "Your current presets, tags and settings are replaced by the backup.",
                         "Restore", go, danger=True)

    def save(self):
        self._read_fields()
        v, cfg, app = self.v, self.app.cfg, self.app
        comm = v.get("community_path") or ""
        if comm and not os.path.isdir(comm):
            app.alert("Folder not found", "That Community folder doesn't exist.")
            return
        if v.get("official_enabled"):
            if not v.get("official_path") or not os.path.isdir(v["official_path"]):
                app.alert("Official folder not found", "Set the MSFS Official folder (Official Folder tab).")
                return
            lib = v.get("official_library") or ""
            if not lib or not os.path.isdir(lib):
                app.alert("Folder not found", "Choose your folder for Official add-ons (Official Folder tab).")
                return
            if any(core.under(lib, r) or core.under(r, lib) for r in v["library_roots"]):
                app.alert("Overlapping folders", "Your Official add-ons folder can't be inside another library folder.")
                return
        elif cfg.get("official_enabled") and any(i.kind == "official" for i in app.community):
            app.alert("Official add-ons are on", "Turn off the add-ons linked into the Official folder before "
                      "switching this off - and move them back into Official if MSFS should find them again.")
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
        for k_, val in v.items():
            if k_ == "backup_days":
                val = int(val or 0)
            cfg[k_] = val
        app.save()
        self.close()
        app.refresh()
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
        self.separate = bool(app.cfg.get("separate_install_folders"))
        # folder rows: one shared "Install to" row, or one per developer
        self.rows = list(lcore.DEVELOPERS) if self.separate else [None]
        self.H = self.H0 + self.R * len(self.rows)
        super().__init__(app, self.W, self.H, closable=True)
        self.items: list[str] = []
        self.busy = False
        cur = app.liv_sel() if app.liv_sel() in app.visible_aircraft() else "Ask me"
        self.fallback = fallback or cur
        self.roots = {r: lcore.install_root_for(app.cfg, r or lcore.DEVELOPERS[0]) for r in self.rows}
        self.text(28, 24, "Install Liveries", 20, kind="semibold")
        self.text(28, 56, "Each livery is matched to its aircraft and variant automatically.", 13, TEXT2)
        self.button(self.W - 28 - 30, 22, 30, 30, "", "plain", icon_name="close", command=self.try_close)
        self.list_tag = self.kit.tag("list")
        self.zone_y, self.zone_h = 90, 150
        self._draw_zone()
        by = self.zone_y + self.zone_h + 12
        self.button(28, by, 112, 32, "Add Zips…", "glass", command=self.browse_zips)
        self.button(148, by, 120, 32, "Add Folder…", "glass", command=self.browse_folder)
        self.button(276, by, 100, 32, "Add .ini…", "glass", command=self.browse_ini)
        self.button(self.W - 28 - 80, by, 80, 32, "Clear", "plain", command=self.clear)

        gy = by + 48
        R = self.R
        self.group(28, gy, self.W - 56, R * (2 + len(self.rows)))
        # row 1 - where unrecognised liveries go
        self.text(44, gy + 18, "Unrecognised liveries & .ini files", 13)
        self.fb_btn = None
        self._draw_fallback(gy)
        # row 2 - one folder for everything, or a folder per developer
        self.separator(44, gy + R, self.W - 88)
        self.text(44, gy + R + 9, "Separate folder for each developer", 13)
        self.text(44, gy + R + 29, "e.g. PMDG in Community, Fenix in a folder that's linked in automatically" if not self.separate
                  else "Turn off to install every developer's liveries to one folder", 11.5, TEXT3)
        Toggle(self.kit, self.X(self.W - 28 - 16 - 46), self.Y(gy + R + 13), self.separate,
               command=self._set_separate, tags=(self.tag,))
        # folder rows - where liveries are installed
        self.root_texts = {}
        for i, row in enumerate(self.rows, start=2):
            ry = gy + R * i
            self.separator(44, ry, self.W - 88)
            self.text(44, ry + 9, f"Install {lcore.developer_name(row)} liveries to" if row else "Install to", 13)
            self.root_texts[row] = self.text(44, ry + 29, "", 11.5, TEXT3)
            self._show_root(row)
            self.button(self.W - 28 - 16 - 96, ry + 12, 96, 30, "Change…", "glass", font=self.kit.font(12.5),
                        command=lambda r=row: self.change_root(r))
            self.button(self.W - 28 - 16 - 96 - 8 - 64, ry + 12, 64, 30, "Reset", "plain", font=self.kit.font(12.5),
                        command=lambda r=row: self.reset_root(r))

        py = gy + (2 + len(self.rows)) * R + 18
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
            msg = "Drop livery zips, folders or .ini files here" if self.app.dnd_ok else "Add livery zips, folders or .ini files"
            self.c.create_text(cx, cy + s(14), text=msg, fill=TEXT, font=self.kit.font(14, kind="semibold"), tags=tags)
            self.c.create_text(cx, cy + s(36), text="Packs with several liveries and zips inside zips work too.",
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

    def _show_root(self, row):
        root = self.roots.get(row) or "Community folder not set"
        is_comm = os.path.normcase(root) == os.path.normcase(self.app.cfg.get("community_path", ""))
        label = ("Community folder · " if is_comm else "") + root.replace("\\", "/")
        font, width = self.kit.font(11.5), self.kit.s(self.W - 56 - 32 - 200)   # room for Reset + Change…
        if font.measure(label) > width:  # keep the end of the path - it's the useful part
            while label and font.measure("…" + label) > width:
                label = label[1:]
            label = "…" + label
        self.c.itemconfigure(self.root_texts[row], text=label)

    def reset_root(self, row):
        """Back to the Community folder."""
        comm = self.app.cfg.get("community_path", "")
        if comm:
            self._set_root(row, comm)

    def change_root(self, row):
        """row: a developer name, or None for the one shared folder."""
        d = filedialog.askdirectory(parent=self.app.root,
                                    title=f"Install {lcore.developer_name(row)} liveries to…" if row
                                    else "Install liveries to…",
                                    initialdir=self.roots.get(row) or self._initialdir())
        if d:
            self._set_root(row, d)

    def _remember_roots(self):
        """Keep every folder used so far in the scan, so liveries left behind still show."""
        cfg = self.app.cfg
        past = list(cfg.get("past_install_paths") or [])
        for p in [cfg.get("install_path"), *(cfg.get("install_paths") or {}).values()]:
            if p and p not in past:
                past.append(p)
        cfg["past_install_paths"] = past

    def _set_root(self, row, d):
        self._remember_roots()
        self.roots[row] = os.path.normpath(d)
        comm = self.app.cfg.get("community_path", "")
        value = "" if os.path.normcase(self.roots[row]) == os.path.normcase(os.path.normpath(comm or ".")) \
            else self.roots[row]              # Community folder = the default, nothing to remember
        if row:
            paths = dict(self.app.cfg.get("install_paths") or {})
            paths.pop(row, None) if not value else paths.__setitem__(row, value)
            self.app.cfg["install_paths"] = paths
        else:
            self.app.cfg["install_path"] = value
        self.app.save()
        self._show_root(row)
        self.app.offer_move()                 # move liveries to the new folder, or just rescan

    def _set_separate(self, on):
        if self.busy:
            return
        cfg = self.app.cfg
        self._remember_roots()
        cfg["separate_install_folders"] = bool(on)
        if on and not cfg.get("install_paths") and cfg.get("install_path"):
            # start every developer from the shared folder, so nothing changes until a folder is picked
            cfg["install_paths"] = {d: cfg["install_path"] for d in lcore.DEVELOPERS}
        self.app.save()
        items, fallback = list(self.items), self.fallback
        self.app.root.after(180, lambda: (self.close(), InstallSheet(self.app, items, fallback),
                                          self.app.offer_move()))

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
            if os.path.isdir(p) or p.lower().endswith((".zip", ".ini")):
                if p not in self.items:
                    self.items.append(p)
            else:
                bad.append(os.path.basename(p))
        self._render_list()
        if self.items and not self.busy:
            self.set_status(f"{len(self.items)} item{'s' if len(self.items) != 1 else ''} ready to install.")
        if bad:
            self.set_status("Skipped (not a zip, folder or .ini): " + ", ".join(bad[:3]) + ("…" if len(bad) > 3 else ""))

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
        f = filedialog.askopenfilenames(parent=self.app.root, title="Select livery zips",
                                        initialdir=self._initialdir(), filetypes=[("Zip files", "*.zip")])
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

    # ---- install
    def start(self):
        if self.busy:
            return
        if not self.items:
            self.set_status("Add some livery zips or folders first.")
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
            install_roots={d: lcore.install_root_for(self.app.cfg, d) for d in lcore.DEVELOPERS})
        self._set_busy(True)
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

    def _worker(self, items, opts):
        try:
            report = lcore.install_paths(items, opts, lambda p, m: self.app.ui(lambda: self.set_status(m, p)),
                                        self._ask)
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
        self.app.refresh()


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
