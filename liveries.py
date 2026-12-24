"""
MSFS Addon Manager - liveries (formerly the standalone MSFS Livery Manager).

Mixed into App: the LIVERIES section of the sidebar (developers and aircraft), the livery cards with
their filters, hide / show / delete, Organise, and drag & drop to install from anywhere in the window.
The livery logic itself lives in livery_core.py, unchanged from MSFS Livery Manager.
"""

from __future__ import annotations

import os
import re
import tkinter as tk

import core
import livery_core as lcore
from kit import ACCENT, TEXT, TEXT2, TEXT3, Button, glass, icon, open_in_explorer, rgb_hex, rounded

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:  # noqa: BLE001
    HAS_DND = False

LIV = "liv:"            # views: "liv:All", "liv:dev:PMDG", "liv:PMDG 737-800"
LDEV = "dev:"
LIV_CARD_MIN, LIV_EXTRA, LIV_GAP = 284, 168, 18   # 284: Folder + Hide + Delete always fit
LIV_ROW_H = 56                     # list view row height (unscaled)
LIV_NAME_MIN = 220                 # the name column never gets narrower than this


if HAS_DND:
    class Root(tk.Tk, TkinterDnD.DnDWrapper):
        """Tk window with drag & drop when the tkdnd library loads - and without it when it doesn't."""

        def __init__(self):
            super().__init__()
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd_ok = True
            except Exception:  # noqa: BLE001
                self.dnd_ok = False
else:
    class Root(tk.Tk):
        dnd_ok = False


def parse_drop(data: str) -> list[str]:
    return [m.group(1) or m.group(2) for m in re.finditer(r"\{([^}]*)\}|(\S+)", data)]


def has_filters(aircraft: str) -> bool:
    if aircraft not in lcore.AIRCRAFT:
        return False
    ac = lcore.AIRCRAFT[aircraft]
    return len(lcore.variants_of(aircraft)) > 1 or bool(ac.get("winglets")) or bool(ac.get("engines"))


def winglet_title(aircraft: str) -> str:
    return "Wingtips" if lcore.AIRCRAFT[aircraft]["developer"] == "Fenix" else "Winglets"


class LiveryMixin:
    # ================================================== state
    def _liv_init(self):
        self.liveries: list[lcore.InstalledLivery] = []
        self.installed_ac: dict[str, str] = {}
        self.liv_variant, self.liv_winglet, self.liv_engine = "All", "Any", "Any"
        self.busy_hide = False
        self.liv_picked: set[str] = set()        # multi-select (livery folder paths, normcased)
        self.liv_anchor: str | None = None       # for Shift+click ranges
        self.drop_tag = None
        self._organise_offered = False
        self.dnd_ok = bool(getattr(self.root, "dnd_ok", False))
        if self.dnd_ok:
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind("<<DropEnter>>", self._drop_enter)
            self.root.dnd_bind("<<DropLeave>>", lambda e: self._drop_leave())
            self.root.dnd_bind("<<Drop>>", self._drop)

    def is_livery_view(self) -> bool:
        return self.view.startswith(LIV)

    def liv_sel(self) -> str:
        return self.view[len(LIV):] if self.is_livery_view() else "All"

    @staticmethod
    def liv_dev_of(name: str) -> str:
        if name.startswith(LDEV):
            return name[len(LDEV):]
        return lcore.AIRCRAFT.get(name, {}).get("developer", "")

    def visible_aircraft(self) -> list[str]:
        """Aircraft shown: the installed ones, or all of them if detection found nothing
        (that means detection failed, not that you own none) or 'Show all aircraft' is on."""
        if self.cfg.get("show_all_aircraft") or not self.installed_ac:
            return list(lcore.AIRCRAFT)
        return [a for a in lcore.AIRCRAFT if a in self.installed_ac]

    def install_allowed(self) -> set | None:
        if self.cfg.get("show_all_aircraft") or not self.installed_ac:
            return None
        return set(self.installed_ac)

    def _liv_sig(self, comm, library, livs):
        """Fingerprint of every folder the livery scan depends on: Community, the install folders, and
        the folders holding each livery (and the ones above them). Moving, adding or deleting a livery
        changes one of their timestamps; nothing else needs a rescan."""
        extra = lcore.extra_install_roots(self.cfg)
        paths = {comm, *extra}
        for l in livs:
            vendor = os.path.dirname(l.path)
            paths |= {vendor, os.path.dirname(vendor), os.path.dirname(os.path.dirname(vendor)), l.package_dir,
                      os.path.join(l.package_dir, lcore.HIDDEN_DIR)}
        for root in extra:
            try:
                paths |= {e.path for e in os.scandir(root) if e.is_dir()}
            except OSError:
                pass
        return (tuple(sorted(library)), repr(sorted(self.cfg.get("folder_overrides", {}).items())),
                core.dir_signature(sorted(p for p in paths if p)))

    def liv_scan(self, comm, addons=(), full=False):
        """Runs in the refresh thread: (installed aircraft, liveries). Aircraft in the add-on library
        count as installed even while they're switched off. Reuses the last result while none of the
        livery folders changed (a full refresh always rescans)."""
        if not comm or not os.path.isdir(comm):
            return {}, []
        try:
            library = [(a.name, a.path) for a in addons if a.ctype == "Aircraft" and not a.lm]
            cache = getattr(self, "_liv_cache", None)
            if not full and cache and cache[0] == self._liv_sig(comm, library, cache[2]):
                return cache[1], cache[2]
            installed = lcore.detect_installed_aircraft(comm, library)
            livs = lcore.scan_installed(comm, self.cfg.get("folder_overrides", {}), lcore.extra_install_roots(self.cfg))
            self._liv_cache = (self._liv_sig(comm, library, livs), installed, livs)
            return installed, livs
        except Exception:  # noqa: BLE001
            return {}, []

    def _liv_after_scan(self):
        if self.liv_picked:                      # forget picked liveries that are gone or have moved
            self.liv_picked &= {self._lk(l) for l in self.liveries}
        sel = self.liv_sel()
        if self.is_livery_view() and sel != "All":
            visible = self.visible_aircraft()
            ok = sel in visible or (sel.startswith(LDEV) and any(self.liv_dev_of(a) == sel[len(LDEV):] for a in visible))
            if not ok:
                self.view = LIV + "All"
        if not self.sheets and not self.cfg.get("organise_dismissed") and not self._organise_offered and self.liveries:
            self._organise_offered = True
            self.offer_organise(auto=True)

    # ================================================== sidebar
    def _liv_side_rows(self):
        visible = self.visible_aircraft()
        shown = set(visible)
        counts: dict[str, int] = {}
        for l in self.liveries:
            if l.aircraft in shown:
                counts[l.aircraft] = counts.get(l.aircraft, 0) + 1
        rows = [("head", "LIVERY MANAGER"),
                ("item", "All Liveries", LIV + "All", str(sum(counts.values())), 0, "tag")]
        expanded = set(self.cfg.get("livery_expanded", []))   # developers start folded until opened
        for dev in lcore.DEVELOPERS:
            items = [a for a in lcore.aircraft_of_developer(dev) if a in shown]
            if not items:
                continue
            n = sum(counts.get(a, 0) for a in items)
            folded = dev not in expanded
            rows.append(("livdev", lcore.developer_name(dev), LIV + LDEV + dev, str(n) if n else "", 0, (dev, folded)))
            if not folded:
                unl = set(self.cfg.get("liveries_unlinked", []))
                for a in items:
                    c = counts.get(a, 0)
                    pk = {l.package.lower() for l in self.liveries if l.aircraft == a}
                    off = bool(pk) and pk <= unl
                    rows.append(("livac", lcore.short_name(a), LIV + a, (f"{c} · off" if off else str(c)) if c else "",
                                 1, None))
        return rows

    def toggle_livery_dev(self, dev):
        exp = list(self.cfg.get("livery_expanded", []))
        exp.remove(dev) if dev in exp else exp.append(dev)
        self.cfg["livery_expanded"] = exp
        self.save()
        self._render_side_list()

    # ================================================== filtering
    def liv_title(self):
        sel = self.liv_sel()
        if sel == "All":
            return "All Liveries"
        if sel.startswith(LDEV):
            return f"{lcore.developer_name(sel[len(LDEV):])} Liveries"
        return sel

    def liv_filtered(self):
        sel = self.liv_sel()
        q = (self.search.get() if hasattr(self, "search") else self.search_text).strip().lower()
        visible = set(self.visible_aircraft())
        out = []
        for l in self.liveries:
            if l.aircraft not in visible:
                continue
            if sel.startswith(LDEV):
                if self.liv_dev_of(l.aircraft) != sel[len(LDEV):]:
                    continue
            elif sel != "All" and l.aircraft != sel:
                continue
            if self.liv_variant != "All" and self.liv_variant not in l.variant.split(" · "):
                continue
            if self.liv_winglet != "Any" and lcore.winglet_of(l.aircraft, l.tags) != self.liv_winglet:
                continue
            # "Both" liveries (iniBuilds A380) fit either engine, so they show under each one too
            if self.liv_engine != "Any" and lcore.engine_of(l.aircraft, l.tags) not in (self.liv_engine, "Both"):
                continue
            if q and q not in f"{l.name} {l.atc_id} {l.package} {l.aircraft}".lower():
                continue
            out.append(l)
        return out

    def _liv_set(self, attr, v):
        setattr(self, attr, v)
        self.rebuild()

    # ================================================== toolbar row
    def _build_livery_bar(self):
        """Filters on the left, actions on the right. Measured first, then made smaller step by step
        (variant chips become a dropdown, then shorter labels, then icon buttons) so nothing ever overlaps."""
        s, k = self.kit.s, self.kit
        W, _ = self.size()
        sel = self.liv_sel()
        y = s(100)
        # ---- right: actions
        keys = self.liv_packages()
        link = bool(keys & set(self.cfg.get("liveries_unlinked", [])))
        link_cmd = self.toggle_liveries_linked
        acts = []          # (full, short, icon, style, command)
        if keys:
            acts.append(("Link to Community" if link else "Unlink From Community", "Link" if link else "Unlink",
                         "link" if link else "link_off", "glass", link_cmd))
        acts.append(("Organise…", "Organise…", "layers", "glass", lambda: self.offer_organise()))
        acts.append(("Install Liveries", "Install", "plus", "primary", lambda: self.open_installer()))

        def right_w(mode):
            if mode == "icons":
                return sum(40 + 8 for _ in acts[:-1]) + self._w_text(acts[-1][1], 44)
            return sum(self._w_text(a[0 if mode == "full" else 1], 44) + 8 for a in acts)

        # ---- left: filters
        filters = []       # (title, current, options, attr)
        variants = []
        if has_filters(sel):
            ac = lcore.AIRCRAFT[sel]
            variants = lcore.variants_of(sel) if len(lcore.variants_of(sel)) > 1 else []
            if ac.get("engines"):
                filters.append(("Engines", self.liv_engine, ["Any"] + lcore.engine_options(sel), "liv_engine"))
            if ac.get("winglets"):
                filters.append((winglet_title(sel), self.liv_winglet, ["Any"] + lcore.winglet_options(sel),
                                "liv_winglet"))

        def left_w(chips, compact):
            w = 0
            if variants:
                if chips:
                    w += sum(max(50, self._w_text(v, 26)) for v in ["All"] + variants) + 8 + 10
                else:
                    w += self._w_text(self._dd_label("Variant", self.liv_variant, "All", compact), 30) + 8
            for title, cur, _o, _a in filters:
                w += self._w_text(self._dd_label(title, cur, "Any", compact), 30) + 8
            return w

        room = (W - s(24) - self.gx) / k.scale - 16
        tries = [(True, False, "full"), (False, False, "full"), (False, True, "full"), (False, True, "short"),
                 (False, True, "icons")]
        for chips, compact, mode in tries:
            if left_w(chips, compact) + right_w(mode) <= room:
                break
        x = self.gx
        if variants:
            if chips:
                x = self._chip_row(x, y, ["All"] + variants, self.liv_variant, lambda v: self._liv_set("liv_variant", v))
            else:
                x = self._dropdown(x, y, "Variant", self.liv_variant, ["All"] + variants,
                                   lambda v: self._liv_set("liv_variant", v), default="All", compact=compact)
        for title, cur, opts, attr in filters:
            x = self._dropdown(x, y, title, cur, opts, lambda v, a=attr: self._liv_set(a, v), compact=compact)
        xr = W - s(24)
        for i, (full, short, ic, st, cmd) in enumerate(reversed(acts)):
            last = i == 0
            if mode == "icons" and not last:
                xr = self._bar_button(xr, "", cmd, st, icon_name=ic, width=40)
            else:
                text = full if mode == "full" else short
                xr = self._bar_button(xr, text, cmd, st, icon_name=ic if (st == "primary" or ic.startswith("link"))
                                      else None)

    # ================================================== cards
    def _liv_geometry(self):
        s, k = self.kit.s, self.kit
        self.cols = max(1, (self.gw + s(LIV_GAP)) // (s(LIV_CARD_MIN) + s(LIV_GAP)))
        self.gap = s(LIV_GAP)
        self.cw = int((self.gw - (self.cols - 1) * self.gap) / self.cols / k.scale)
        self.th = int((self.cw - 24) * 0.5625)
        self.ch = self.th + LIV_EXTRA
        self.item_h = s(self.ch) + self.gap

    def _liv_card(self, liv: lcore.InstalledLivery, x, y):
        s, k = self.kit.s, self.kit
        tag = k.tag("card")
        tags = ("grid", tag)
        cw, th, ch = self.cw, self.th, self.ch
        bg, normal = self.panel(x, y, cw, ch, 16, tags, 18, 36, (16, 80, 8))
        hover = k.photo(("glass", cw, ch, 16, 30, 70), lambda: glass(s(cw), s(ch), s(16), 30, 70)[0])
        picked = self._lk(liv) in self.liv_picked
        if picked:
            ring = k.photo(("pickring", cw, ch), lambda: rounded(s(cw), s(ch), s(16), (*ACCENT, 34), (*ACCENT, 255)))
            self.c.create_image(x, y, anchor="nw", image=ring, tags=tags)
        tw = cw - 24
        ph = k.photo(("thumbph", tw, th), lambda: rounded(s(tw), s(th), s(10), (255, 255, 255, 14)))
        item = self.c.create_image(x + s(12), y + s(12), anchor="nw", image=ph, tags=tags)
        if liv.thumbnail:
            self.thumb_paths[liv.path] = liv.thumbnail
            key = (liv.thumbnail, tw, th)
            if key in self.thumb_photos:
                self.c.itemconfigure(item, image=self.thumb_photos[key])
            else:
                self.thumb_jobs.put((liv.path, tw, th, item, self.grid_gen))
        else:
            pl = k.photo(("ico", "plane", 40, (90, 92, 110)), lambda: icon("plane", s(40), (90, 92, 110)))
            self.c.create_image(x + s(12) + s(tw) / 2, y + s(12) + s(th) / 2, image=pl, tags=tags)
        ty = y + s(12 + th + 12)
        nf = k.font(14, kind="semibold")
        self.c.create_text(x + s(14), ty, anchor="nw", text=k.truncate(liv.name, nf, s(cw - 28), 2), fill=TEXT,
                           font=nf, tags=tags)
        sub = liv.aircraft + (f"  ·  {liv.variant}" if liv.variant else "")
        self.c.create_text(x + s(14), ty + s(42), anchor="nw", text=k.truncate(sub, k.font(12), s(cw - 28), 2),
                           fill=rgb_hex((100, 170, 255)), font=k.font(12), tags=tags)
        if liv.hidden:
            pk = "Hidden · not in the sim"
        elif self.liv_unlinked(liv):
            pk = "Unlinked · not in the sim"
        else:
            pk = "Installed by Addon Manager" if liv.managed else lcore.source_label(liv.package, liv.package_dir)
        self.c.create_text(x + s(14), ty + s(77), anchor="nw", text=k.truncate(pk, k.font(11), s(cw - 28)),
                           fill=rgb_hex((255, 190, 90)) if liv.hidden or self.liv_unlinked(liv) else TEXT3,
                           font=k.font(11), tags=tags)
        if liv.hidden:
            dim = k.photo(("thumbdim", tw, th), lambda: rounded(s(tw), s(th), s(10), (18, 18, 20, 150)))
            self.c.create_image(x + s(12), y + s(12), anchor="nw", image=dim, tags=tags)
            badge = k.photo(("hidbadge",), lambda: rounded(s(78), s(26), s(13), (0, 0, 0, 170)))
            self.c.create_image(x + s(22), y + s(22), anchor="nw", image=badge, tags=tags)
            eo = k.photo(("ico", "eye_off", 14, (255, 255, 255)), lambda: icon("eye_off", s(14), (255, 255, 255)))
            self.c.create_image(x + s(32), y + s(35), anchor="w", image=eo, tags=tags)
            self.c.create_text(x + s(51), y + s(35), anchor="w", text="Hidden", fill="#FFFFFF",
                               font=k.font(11, kind="semibold"), tags=tags)
        show_cb = bool(self.liv_picked)
        cb = self._checkbox(x + s(12 + tw - 30), y + s(22), picked, lambda: self.liv_toggle(liv), tags,
                            state="normal" if show_cb else "hidden")

        def enter(e):
            self.c.itemconfigure(bg, image=hover)
            self.c.itemconfigure(cb, state="normal")

        def leave(e):
            self.c.itemconfigure(bg, image=normal)
            if not self.liv_picked:
                self.c.itemconfigure(cb, state="hidden")
        k.bind(tag, "<Enter>", enter)
        k.bind(tag, "<Leave>", leave)
        self._liv_click_binds(tag, liv)
        by = y + s(ch) - s(44)
        bf = k.font(12, kind="semibold")
        Button(k, x + s(12), by, 84, 30, "Folder", "glass", icon_name="folder", icon_size=14, font=bf,
               command=lambda: open_in_explorer(liv.path), tags=tags)
        Button(k, x + s(102), by, 78, 30, "Show" if liv.hidden else "Hide", "glass",
               icon_name="eye" if liv.hidden else "eye_off", icon_size=14, font=bf,
               command=lambda: self.set_livery_hidden(liv, not liv.hidden), tags=tags)
        Button(k, x + s(cw - 12 - 82), by, 82, 30, "Delete", "danger", icon_name="trash", icon_size=14, font=bf,
               command=lambda: self.confirm_delete_livery(liv), tags=tags)

    # ================================================== list rows
    def set_livery_layout(self, mode):
        self.cfg["livery_view"] = mode
        self.save()
        self.rebuild()

    def _liv_columns(self):
        """List columns that fit: name always, then registration, variant and source while there's room."""
        s = self.kit.s
        w = self.gw / self.kit.scale
        fixed = 12 + 32 + 72 + 14     # left pad + checkbox + thumbnail + gap
        actions = 3 * 36 + 12
        room = w - fixed - actions
        cols = []
        for title, cw in (("Registration", 110), ("Variant", 230), ("Source", 200)):
            if room - cw >= LIV_NAME_MIN:
                cols.append((title, cw))
                room -= cw
        name_w = room
        x = self.gx + s(fixed)
        out = [("Name", x, name_w)]
        x += s(name_w)
        for title, cw in cols:
            out.append((title, x, cw))
            x += s(cw)
        return out, self.gx + self.gw - s(actions)

    def _liv_row(self, liv: lcore.InstalledLivery, x, y):
        s, k = self.kit.s, self.kit
        tags = self._row_panel(y, LIV_ROW_H)
        cols, ax = self._liv_columns()
        cy = y + s(LIV_ROW_H) / 2
        if self._lk(liv) in self.liv_picked:
            ring = k.photo(("pickrow", self.gw), lambda: rounded(self.gw, s(LIV_ROW_H), s(11), (*ACCENT, 34),
                                                               (*ACCENT, 255)))
            self.c.create_image(self.gx, y, anchor="nw", image=ring, tags=tags)
        self._checkbox(self.gx + s(12), cy - s(10), self._lk(liv) in self.liv_picked, lambda: self.liv_toggle(liv),
                       tags)
        rt = self.kit.tag("livrow")
        self.c.addtag_overlapping(rt, self.gx, y, self.gx + self.gw, y + s(LIV_ROW_H))
        self._liv_click_binds(rt, liv)
        tw, th = 72, 40
        tx, ty = self.gx + s(44), cy - s(th) / 2
        ph = k.photo(("thumbph", tw, th), lambda: rounded(s(tw), s(th), s(8), (255, 255, 255, 14)))
        item = self.c.create_image(tx, ty, anchor="nw", image=ph, tags=tags)
        if liv.thumbnail:
            self.thumb_paths[liv.path] = liv.thumbnail
            key = (liv.thumbnail, tw, th)
            if key in self.thumb_photos:
                self.c.itemconfigure(item, image=self.thumb_photos[key])
            else:
                self.thumb_jobs.put((liv.path, tw, th, item, self.grid_gen))
        else:
            pl = k.photo(("ico", "plane", 20, (90, 92, 110)), lambda: icon("plane", s(20), (90, 92, 110)))
            self.c.create_image(tx + s(tw) / 2, cy, image=pl, tags=tags + ("thumbicon",))
        if liv.hidden:
            dim = k.photo(("thumbdim", tw, th), lambda: rounded(s(tw), s(th), s(8), (18, 18, 20, 150)))
            self.c.create_image(tx, ty, anchor="nw", image=dim, tags=tags)
            eo = k.photo(("ico", "eye_off", 14, (255, 255, 255)), lambda: icon("eye_off", s(14), (255, 255, 255)))
            self.c.create_image(tx + s(tw) / 2, cy, image=eo, tags=tags)
        _, nx, nw = cols[0]
        nf = k.font(13, kind="semibold")
        self.c.create_text(nx, cy - s(8), anchor="w", text=k.truncate(liv.name, nf, s(nw - 12)),
                           fill="#C9C9D1" if liv.hidden else TEXT, font=nf, tags=tags)
        shown = {t for t, _x, _w in cols}
        sub = [liv.aircraft]
        if "Variant" not in shown and liv.variant:
            sub.append(liv.variant)
        if "Registration" not in shown and liv.atc_id:
            sub.append(liv.atc_id)
        if liv.hidden:
            sub.append("Hidden · not in the sim")
        elif self.liv_unlinked(liv):
            sub.append("Unlinked · not in the sim")
        off = liv.hidden or self.liv_unlinked(liv)
        self.c.create_text(nx, cy + s(10), anchor="w", text=k.truncate("  ·  ".join(sub), k.font(11), s(nw - 12)),
                           fill=rgb_hex((255, 190, 90)) if off else TEXT3, font=k.font(11), tags=tags)
        source = "Installed by Addon Manager" if liv.managed else lcore.source_label(liv.package, liv.package_dir)
        vals = {"Registration": liv.atc_id or "-", "Variant": liv.variant or "-", "Source": source}
        for title, cx, cw in cols[1:]:
            self.c.create_text(cx, cy, anchor="w", text=k.truncate(vals[title], k.font(12), s(cw - 12)),
                               fill=TEXT2, font=k.font(12), tags=tags)
        Button(k, ax + s(6), cy - s(14), 32, 28, "", "plain", icon_name="folder", icon_size=14,
               command=lambda: open_in_explorer(liv.path), tags=tags)
        Button(k, ax + s(42), cy - s(14), 32, 28, "", "plain", icon_name="eye" if liv.hidden else "eye_off",
               icon_size=14, command=lambda: self.set_livery_hidden(liv, not liv.hidden), tags=tags)
        Button(k, ax + s(78), cy - s(14), 32, 28, "", "plain", icon_name="trash", icon_size=14,
               command=lambda: self.confirm_delete_livery(liv), tags=tags)

    # ================================================== multi-select
    @staticmethod
    def _lk(liv) -> str:
        return os.path.normcase(os.path.normpath(liv.path))

    def _liv_shown(self):
        return [it for it in self.items if isinstance(it, lcore.InstalledLivery)]

    def liv_picked_list(self):
        return [l for l in self.liveries if self._lk(l) in self.liv_picked]

    def _on_button(self):
        """Whether the click under the mouse is on one of the card's own buttons (or a checkbox)."""
        cur = self.c.find_withtag("current")
        return bool(cur) and any(t.startswith(("btn", "cb")) for t in self.c.gettags(cur[0]))

    def _liv_click_binds(self, tag, liv):
        k = self.kit
        k.bind(tag, "<Control-ButtonRelease-1>", lambda e: self._on_button() or self.liv_toggle(liv))
        k.bind(tag, "<Shift-ButtonRelease-1>", lambda e: self._on_button() or self.liv_range(liv))
        # once something is picked, a plain click on a card / row picks too
        k.bind(tag, "<ButtonRelease-1>", lambda e: (self.liv_picked and not self._on_button()
                                                    and self.liv_toggle(liv)))

    def liv_toggle(self, liv):
        key = self._lk(liv)
        self.liv_picked.symmetric_difference_update({key})
        self.liv_anchor = key
        self.rebuild(keep_scroll=True)
        return True

    def liv_range(self, liv):
        order = [self._lk(l) for l in self._liv_shown()]
        key = self._lk(liv)
        if self.liv_anchor in order and key in order:
            i, j = sorted((order.index(self.liv_anchor), order.index(key)))
            self.liv_picked |= set(order[i:j + 1])
            self.rebuild(keep_scroll=True)
        else:
            self.liv_toggle(liv)
        return True

    def liv_pick_all(self, on=True):
        shown = {self._lk(l) for l in self._liv_shown()}
        self.liv_picked = (self.liv_picked | shown) if on else (self.liv_picked - shown)
        self.rebuild(keep_scroll=True)

    def liv_clear_picked(self):
        self.liv_picked.clear()
        self.rebuild(keep_scroll=True)

    def _build_liv_selection_bar(self):
        s, k = self.kit.s, self.kit
        picked = self.liv_picked_list()
        n = len(picked)
        tx = self._accent_bar(ACCENT, f"{n} {'livery' if n == 1 else 'liveries'} selected")
        W, _ = self.size()
        room = (W - s(24) - s(6) - tx - s(20)) / k.scale
        shown = self._liv_shown()
        all_on = bool(shown) and {self._lk(l) for l in shown} <= self.liv_picked
        n_vis = sum(1 for l in picked if not l.hidden)
        n_hid = n - n_vis
        acts = []           # (full label, short label, icon, style, command)
        if n_vis:
            acts.append((f"Hide {n_vis}" if n_hid else "Hide", "Hide", "eye_off", "glass",
                         lambda: self.set_liveries_hidden([l for l in self.liv_picked_list() if not l.hidden], True)))
        if n_hid:
            acts.append((f"Show {n_hid}" if n_vis else "Show", "Show", "eye", "glass",
                         lambda: self.set_liveries_hidden([l for l in self.liv_picked_list() if l.hidden], False)))
        acts.append(("Delete…", "Delete…", "trash", "danger", self.confirm_delete_picked))
        if not all_on:
            acts.append(("Select All Shown", "All", None, "glass", lambda: self.liv_pick_all(True)))
        acts.append(("Clear", "", "close", "glass", self.liv_clear_picked))
        variants = [[(f, ic) for f, _s, ic, _st, _c in acts], [(sh, ic) for _f, sh, ic, _st, _c in acts]]
        btns = self._fit_buttons(room, variants)
        xr = W - s(24) - s(6)
        for (t, ic), (_f, _s, _ic, st, cmd) in reversed(list(zip(btns, acts))):
            w = 40 if not t else self._w_text(t, 44 if ic else 28)
            Button(k, xr - s(w), s(100), w, 32, t, st, icon_name=ic, icon_size=13, radius=9,
                   font=k.font(12.5, kind="semibold"), command=cmd, tags=("main", "chrome"))
            xr -= s(w) + s(8)

    def confirm_delete_picked(self):
        livs = self.liv_picked_list()
        if not livs:
            return
        if len(livs) == 1:
            self.confirm_delete_livery(livs[0])
            return
        opts, kept = {}, []
        for l in livs:
            o, k_ = lcore.livery_options(l, self.liveries, self.cfg.get("sim_version", ""))
            if o:
                opts[self._lk(l)] = o
            kept += k_
        names = "\n".join(f"•  {l.name}  ({l.aircraft})" for l in livs[:6]) + (
            f"\n…and {len(livs) - 6} more" if len(livs) > 6 else "")
        msg = f"{len(livs)} liveries will be deleted from your drive. This can't be undone.\n\n{names}"
        if kept:
            msg += "\n\n" + " ".join(dict.fromkeys(kept))
        if not opts:
            self.confirm(f"Delete {len(livs)} liveries?", msg, "Delete", lambda: self._delete_liveries(livs, {}),
                         danger=True)
            return
        n_o = sum(len(v) for v in opts.values())
        self.confirm(f"Delete {len(livs)} liveries?", msg, "Delete",
                     lambda also: self._delete_liveries(livs, opts if also else {}), danger=True,
                     switch=("Also delete their options", f"{n_o} options file{'s' if n_o != 1 else ''}", False))

    def _delete_liveries(self, livs, opts):
        self.set_status(f"Deleting {len(livs)} liveries…")

        def work():
            done, errs = 0, []
            for l in livs:
                try:
                    lcore.delete_livery(l, opts.get(self._lk(l), []))
                    done += 1
                except OSError as e:
                    errs.append(f"{l.name}: {e}")
            return done, errs

        def finished(res):
            done, errs = res if isinstance(res, tuple) else (0, [str(res)])
            self.liv_picked.clear()
            msg = f"Deleted {done} {'livery' if done == 1 else 'liveries'}."
            self.refresh(full=True, after=msg, quiet=True)
            if errs:
                self.alert("Some liveries couldn't be deleted", "\n".join(errs[:8]) +
                           (f"\n…and {len(errs) - 8} more" if len(errs) > 8 else "") +
                           "\n\nClose MSFS and try again.")
        self.bg(work, finished)

    def _liv_empty(self):
        sel = self.liv_sel()
        dnd = "Drop livery archives here, or click Install Liveries."
        plain = "Click Install Liveries to add some."
        if sel != "All" and not any((self.liv_dev_of(l.aircraft) == sel[len(LDEV):]) if sel.startswith(LDEV)
                                    else l.aircraft == sel for l in self.liveries):
            name = lcore.developer_name(sel[len(LDEV):]) if sel.startswith(LDEV) else sel
            return f"No {name} liveries yet", dnd if self.dnd_ok else plain
        if self.liveries:
            return "No results", "Try a different search or filter."
        return "No liveries yet", dnd if self.dnd_ok else plain

    # ================================================== actions
    def open_addon_installer(self, paths=None):
        import sheets  # noqa: PLC0415
        if not self.cfg.get("library_roots"):
            self.alert("No library folder", "Add the folder that holds your add-ons in Settings → Library first.",
                       on_close=self.open_settings)
            return
        sheets.AddonInstallSheet(self, paths or [])

    def open_installer(self, paths=None):
        import sheets  # noqa: PLC0415
        if not self.cfg.get("community_path"):
            self.alert("Community folder not set", "Choose your MSFS 2024 Community folder in Settings first.",
                       on_close=self.open_settings)
            return
        sheets.InstallSheet(self, paths or [])

    def confirm_delete_livery(self, liv):
        extra = "" if liv.managed else f"\n\nIt's inside “{liv.package}”, which wasn't installed by this app."
        options, kept = lcore.livery_options(liv, self.liveries, self.cfg.get("sim_version", ""))
        if kept:
            extra += "\n\n" + " ".join(kept)
        message = f"The {liv.aircraft} livery will be deleted from your drive. This can't be undone.{extra}"
        if not options:
            self.confirm(f"Delete “{liv.name}”?", message, "Delete", lambda: self._delete_livery(liv), danger=True)
            return
        self.confirm(f"Delete “{liv.name}”?", message, "Delete",
                     lambda also: self._delete_livery(liv, options if also else []), danger=True,
                     switch=("Also delete its options", "\n".join(o.label for o in options), False))

    def set_livery_hidden(self, liv, hide, record=True):
        self.set_liveries_hidden([liv], hide, record)

    def set_liveries_hidden(self, livs, hide, record=True):
        """Hide or show one or many liveries (one background job, one undo step)."""
        livs = [l for l in livs if l.hidden != hide]
        if self.busy_hide or not livs:
            return
        self.busy_hide = True
        word = "Hiding" if hide else "Showing"
        self.set_status(f"{word} {livs[0].name}…" if len(livs) == 1 else f"{word} {len(livs)} liveries…")
        comm, over = self.cfg.get("community_path"), self.cfg.get("folder_overrides", {})

        def work():
            ok, errs = [], []
            for i, l in enumerate(livs):
                try:
                    lcore.set_hidden(l, hide, comm, over)
                    ok.append(l)
                except OSError as e:
                    errs.append(f"{l.name}: {e}")
                if len(livs) > 1:
                    self.ui(lambda i=i: self.set_status(f"{word} liveries… {i + 1} of {len(livs)}"))
            return ok, errs

        def done(res):
            self.busy_hide = False
            ok, errs = res if isinstance(res, tuple) else ([], [str(res)])
            if len(livs) > 1:
                self.liv_picked.clear()
            if ok and record:
                label = (f"{'Hidden' if hide else 'Shown'}: {ok[0].name}" if len(ok) == 1 else
                         f"{'Hid' if hide else 'Showed'} {len(ok)} liveries")
                self.undo_stack = (self.undo_stack + [(label, ("livs", ok, hide))])[-25:]
                self.refresh(full=True, after=lambda: self.toast(label, undo=True), quiet=True)
            else:
                self.refresh(full=True, after=("Done." if ok else ""), quiet=True)
            if errs:
                self.alert(f"Couldn't {'hide' if hide else 'show'} " + ("it" if len(livs) == 1 else
                           f"{len(errs)} of them"), "\n".join(errs[:8]) + "\n\nClose MSFS and try again.")
        self.bg(work, done)

    def _delete_livery(self, liv, options=()):
        self.set_status(f"Deleting {liv.name}…")

        def work():
            try:
                return lcore.delete_livery(liv, options)
            except OSError as e:
                return f"Couldn't delete {liv.name}: {e}"
        self.bg(work, lambda msg: self.refresh(full=True, after=str(msg), quiet=True))

    def _package_folders(self):
        """Every folder that can hold this app's livery packages: Community and all install folders."""
        comm = self.cfg.get("community_path")
        return list(dict.fromkeys(p for p in [comm, *self.lm_dirs, *lcore.extra_install_roots(self.cfg)] if p))

    def offer_organise(self, auto=False):
        todo = [l for l in self.liveries if lcore.needs_organising(l, self.cfg)]
        if not todo:
            names = lcore.tidy_package_titles(self._package_folders())   # clean names, nothing to move
            if names:
                self.alert("Liveries organised", f"Cleaned up the names of {names} livery "
                           f"package{'s' if names != 1 else ''} (they no longer end in “(MSFS Livery Manager)”). "
                           "Everything was already in the right folders.")
                self.refresh(full=True, quiet=True)
                return
            if not auto:
                self.alert("Nothing to organise", "All your liveries are already in their aircraft folders "
                                                  "(livery-manager-pmdg-738, livery-manager-fenix-320 and so on), in "
                                                  "the install folder chosen for each developer.")
            return
        packages = list(dict.fromkeys(l.package for l in todo))
        where = ", ".join(packages[:3]) + (f" and {len(packages) - 3} more" if len(packages) > 3 else "")
        n = len(todo)
        self.confirm(f"Organise {n} existing {'livery' if n == 1 else 'liveries'}?",
                     f"Found {n} {'livery' if n == 1 else 'liveries'} outside the per-aircraft folders or outside "
                     f"the install folder chosen for their developer, in {where}. Move "
                     f"{'it' if n == 1 else 'them'} into one folder per aircraft, in that install folder? Nothing "
                     f"needs reinstalling. Liveries from PMDG Operations Center and the Fenix Installer stay where "
                     f"they are.\n\nClose MSFS first.",
                     "Organise", lambda: self._organise_liveries(todo), cancel_text="Not now",
                     on_cancel=(lambda: self._dismiss_organise()) if auto else None)

    def offer_move(self):
        """After an install folder changed: offer to move liveries now in the wrong folder."""
        todo = [l for l in self.liveries if lcore.in_wrong_folder(l, self.cfg)]
        if not todo:
            self.refresh(full=True, quiet=True)
            return False
        lines = []
        for dev in lcore.DEVELOPERS:
            n = sum(1 for l in todo if lcore.AIRCRAFT[l.aircraft]["developer"] == dev)
            if n:
                dest = lcore.install_root_for(self.cfg, dev)
                is_comm = core.norm(dest) == core.norm(self.cfg.get("community_path") or ".")
                lines.append(f"• {lcore.developer_name(dev)}: {n} {'livery' if n == 1 else 'liveries'} to "
                             f"{'the Community folder' if is_comm else dest}")
        n = len(todo)
        self.confirm(f"Move {n} existing {'livery' if n == 1 else 'liveries'}?",
                     "\n".join(lines) + "\n\nHidden liveries move too and stay hidden. Liveries from PMDG Operations "
                     "Center and the Fenix Installer stay where they are. If you keep them where they are, they "
                     "still show in the library.\n\nClose MSFS first.",
                     "Move", lambda: self._organise_liveries(todo), cancel_text="Don't Move",
                     on_cancel=lambda: self.refresh(full=True, quiet=True))
        return True

    def _dismiss_organise(self):
        self.cfg["organise_dismissed"] = True
        self.save()

    def _organise_liveries(self, todo):
        self.set_status("Organising liveries…")

        folders = self._package_folders()

        def work():
            try:
                rep = lcore.organise_liveries(todo, self.cfg.get("community_path"), self.cfg.get("folder_overrides", {}),
                                              lambda p, m: self.ui(lambda: self.set_status(m)), cfg=self.cfg)
            except Exception as e:  # noqa: BLE001
                rep = lcore.InstallReport(errors=[f"Unexpected error: {e}"])
            return rep, lcore.tidy_package_titles(folders)    # and every package gets its clean name

        def done(res):
            report, names = res if isinstance(res, tuple) else (lcore.InstallReport(errors=[str(res)]), 0)
            ok = report.installed and not report.errors
            extra = (f"\n\nCleaned up the names of {names} livery package{'s' if names != 1 else ''}."
                     if names else "")
            self.alert("Liveries organised" if ok else "Organise finished with issues", report.summary("Moved") + extra)
            self.refresh(full=True, quiet=True)
        self.bg(work, done)

    # ================================================== auto-link livery packages
    def _link_livery_packages(self):
        """Livery packages installed outside Community reach the sim through links - made here, so
        there's nothing to switch on. (Hide/Show works per livery inside the package.)"""
        unlinked = set(self.cfg.get("liveries_unlinked", []))
        todo = {k for k, a in self.by_key.items() if a.lm and not a.enabled and k not in unlinked}
        if todo and not self.busy:
            self.change(todo, set(), explicit=todo, record=False,
                        after=lambda: self.set_status(f"Linked {len(todo)} livery "
                                                      f"package{'s' if len(todo) != 1 else ''} into Community."))

    # ================================================== link / unlink
    def liv_packages(self, livs=None) -> set[str]:
        """Livery packages (keys) behind these liveries that are linked into Community - the ones that can be
        unlinked. Packages that are real folders inside Community can't be."""
        livs = self.liv_in_view() if livs is None else livs
        out = set()
        for l in livs:
            k = l.package.lower()
            a = self.by_key.get(k)
            if a is not None and a.lm and not core.under(a.path, self.cfg.get("community_path") or "\0"):
                out.add(k)
        return out

    def liv_in_view(self):
        """Every livery of the aircraft / developer picked in the sidebar (ignoring search and filters)."""
        sel = self.liv_sel()
        visible = set(self.visible_aircraft())
        if sel == "All":
            return [l for l in self.liveries if l.aircraft in visible]
        if sel.startswith(LDEV):
            return [l for l in self.liveries if self.liv_dev_of(l.aircraft) == sel[len(LDEV):]]
        return [l for l in self.liveries if l.aircraft == sel]

    def liv_unlinked(self, liv) -> bool:
        return liv.package.lower() in set(self.cfg.get("liveries_unlinked", []))

    def set_liveries_linked(self, keys: set[str], link: bool):
        if not keys or self.busy:
            return
        unl = set(self.cfg.get("liveries_unlinked", []))
        unl = (unl - keys) if link else (unl | keys)
        self.cfg["liveries_unlinked"] = sorted(unl)
        self.save()
        what = self.liv_title()
        if link:
            self.change(keys, set(), explicit=keys, record=False,
                        after=lambda: self.toast(f"{what} linked - MSFS loads them again."))
        else:
            self.change(set(), keys, explicit=keys, record=False,
                        after=lambda: self.toast(f"{what} unlinked - MSFS won't load them. Nothing was deleted."))

    def toggle_liveries_linked(self):
        keys = self.liv_packages()
        if not keys:
            return
        unl = set(self.cfg.get("liveries_unlinked", []))
        if keys & unl:                      # some or all unlinked -> link them all
            self.set_liveries_linked(keys & unl, True)
            return
        n = sum(1 for l in self.liv_in_view() if l.package.lower() in keys)
        self.confirm(f"Unlink {self.liv_title()}?",
                     f"{n} {'livery' if n == 1 else 'liveries'} will be taken out of Community, so MSFS won't load "
                     "them. They stay installed - link them again any time.\n\nInstalling new liveries for an "
                     "unlinked aircraft links it again.", "Unlink",
                     lambda: self.set_liveries_linked(keys, False))

    def relink_new_installs(self, t0):
        """After installing: unlinked packages that just got new liveries are linked again (you'd expect to see
        what you just installed in the sim)."""
        unl = set(self.cfg.get("liveries_unlinked", []))
        fresh = set()
        for l in self.liveries:
            k = l.package.lower()
            if k in unl:
                try:
                    st = os.stat(l.path)
                except OSError:
                    continue
                if max(st.st_mtime, st.st_ctime) >= t0 - 2:
                    fresh.add(k)
        if fresh:
            self.cfg["liveries_unlinked"] = sorted(unl - fresh)
            self.save()
            self._link_livery_packages()

    # ================================================== drag & drop
    def drop_for_liveries(self) -> bool:
        """Drops install liveries in the Livery Manager section (Livery Packs included), add-ons elsewhere.
        An open installer decides for itself."""
        import sheets  # noqa: PLC0415
        if self.sheets:
            return isinstance(self.sheets[-1], sheets.InstallSheet)
        return self.is_livery_view() or self.view == "type:Livery"

    def _drop_enter(self, e):
        import sheets  # noqa: PLC0415
        if self.sheets and not isinstance(self.sheets[-1], (sheets.InstallSheet, sheets.AddonInstallSheet)):
            return e.action
        liv = self.drop_for_liveries()
        if not self.drop_tag:
            s, k = self.kit.s, self.kit
            W, H = self.size()
            self.drop_tag = "dropzone"
            self.c.create_image(0, 0, anchor="nw", image=self.dim_image(W, H), tags=(self.drop_tag,))
            bw, bh = 420, 220
            img = k.photo(("dropbox", bw, bh), lambda: glass(s(bw), s(bh), s(22), 60, 120, ACCENT, (s(30), 120, 0)))
            pad = (img.width() - s(bw)) // 2
            self.c.create_image(W // 2 - s(bw) // 2 - pad, H // 2 - s(bh) // 2 - pad, anchor="nw", image=img,
                                tags=(self.drop_tag,))
            tray = k.photo(("ico", "tray", 48, (255, 255, 255)), lambda: icon("tray", s(48), (255, 255, 255)))
            self.c.create_image(W // 2, H // 2 - s(30), image=tray, tags=(self.drop_tag,))
            self.c.create_text(W // 2, H // 2 + s(30), text="Drop to install liveries" if liv else
                               "Drop to install add-ons", fill="#FFFFFF", font=k.font(20, kind="semibold"),
                               tags=(self.drop_tag,))
            self.c.create_text(W // 2, H // 2 + s(60), text="Livery archives (.zip, .7z, .rar), folders or .ini files" if liv else
                               "Archives (.zip, .7z, .rar) or folders with a manifest.json", fill="#D8E6FF", font=k.font(13),
                               tags=(self.drop_tag,))
        return e.action

    def _drop_leave(self):
        if self.drop_tag:
            self.c.delete(self.drop_tag)
            self.drop_tag = None

    def _drop(self, e):
        import sheets  # noqa: PLC0415
        self._drop_leave()
        paths = parse_drop(e.data)
        if self.sheets and isinstance(self.sheets[-1], (sheets.InstallSheet, sheets.AddonInstallSheet)):
            self.sheets[-1].add(paths)
        elif not self.sheets:
            if self.drop_for_liveries():
                self.open_installer(paths)
            else:
                self.open_addon_installer(paths)
        return e.action
