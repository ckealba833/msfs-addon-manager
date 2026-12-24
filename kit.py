"""
MSFS Addon Manager - glass UI kit (shared look with MSFS Livery Manager).

The whole window is one canvas: a dark wallpaper with translucent "glass" panels,
cards and controls composited on top. Dialogs are glass sheets over a dimmed window.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

IS_WINDOWS = os.name == "nt"

# ======================================================================
# Design tokens (Apple dark-mode inspired)
# ======================================================================
TEXT = "#F5F5F7"
TEXT2 = "#A1A1AC"
TEXT3 = "#6E6E7A"
ACCENT = (10, 132, 255)
GREEN = (48, 209, 88)
WHITE = (255, 255, 255)

SS = 3                     # supersampling for smooth shapes
ORANGE = (255, 159, 10)
RED = (255, 69, 58)
BLUE_TEXT = (100, 170, 255)

SS = 3                     # supersampling for smooth shapes


def rgb_hex(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3])


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def blend(top, bottom, alpha):
    return tuple(int(t * alpha + b * (1 - alpha)) for t, b in zip(top[:3], bottom[:3]))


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


def resource_path(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


BUNDLED_FONTS = ("GoogleSans-Regular.ttf", "GoogleSans-SemiBold.ttf", "GoogleSans-Bold.ttf")
_fonts_loaded = False


def load_bundled_fonts() -> None:
    """Make the bundled Google Sans available to this process only (nothing is installed)."""
    global _fonts_loaded
    if _fonts_loaded or os.name != "nt":
        return
    _fonts_loaded = True
    try:
        import ctypes
        add = ctypes.windll.gdi32.AddFontResourceExW
        for name in BUNDLED_FONTS:
            path = resource_path(os.path.join("fonts", name))
            if os.path.isfile(path):
                add(path, 0x10, 0)          # FR_PRIVATE
    except (OSError, AttributeError):
        pass                                # falls back to Segoe UI


def open_in_explorer(path: str) -> None:
    try:
        if IS_WINDOWS:
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except OSError:
        pass

# ======================================================================
# Image factories (pure PIL)
# ======================================================================

def make_wallpaper(w=1600, h=1000) -> Image.Image:
    """Plain dark-gray backdrop with a barely-there top light so the glass still reads."""
    sw, sh = 320, 200
    im = Image.new("RGB", (sw, sh), (24, 24, 26))
    glow = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(glow).ellipse((-sw * 0.3, -sh * 0.9, sw * 1.3, sh * 0.7), fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(50))
    im = Image.composite(Image.new("RGB", (sw, sh), (34, 34, 37)), im, glow)
    im = im.resize((w, h), Image.BICUBIC)
    noise = Image.effect_noise((w, h), 6).convert("L")   # light grain stops banding
    return Image.blend(im, Image.merge("RGB", (noise, noise, noise)), 0.02)


def rounded(w, h, r, fill, border=None, bw=1.0, sheen=True) -> Image.Image:
    """Rounded rectangle with an optional glass edge that is brighter at the top."""
    W, H = max(1, int(w * SS)), max(1, int(h * SS))
    R = int(r * SS)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, W - 1, H - 1), radius=R, fill=fill)
    if border:
        edge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(edge).rounded_rectangle((0, 0, W - 1, H - 1), radius=R, outline=border,
                                               width=max(1, int(bw * SS)))
        if sheen:  # fade the edge towards the bottom - reads as light catching the glass
            grad = Image.linear_gradient("L").resize((W, H)).point(lambda v: 255 - int(v * 0.55))
            edge.putalpha(ImageChops.multiply(edge.getchannel("A"), grad))
        im = Image.alpha_composite(im, edge)
    return im.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS)


def shadow(w, h, r, blur, alpha, dy=0) -> tuple[Image.Image, int]:
    pad = int(blur * 2.5) + abs(dy)
    im = Image.new("RGBA", (int(w + pad * 2), int(h + pad * 2)), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((pad, pad + dy, pad + w, pad + h + dy), radius=r, fill=(0, 0, 0, alpha))
    return im.filter(ImageFilter.GaussianBlur(blur)), pad


def glass(w, h, r, fill_a=18, border_a=40, tint=WHITE, shadow_spec=None) -> tuple[Image.Image, int]:
    """Glass panel (+ optional soft drop shadow). Returns (image, padding)."""
    body = rounded(w, h, r, (*tint, fill_a), (255, 255, 255, border_a))
    # Soft light falling on the top of the glass.
    sheen_h = max(1, int(min(h * 0.45, 140 * h / max(h, 1))))
    grad = Image.linear_gradient("L").resize((int(w), sheen_h)).point(lambda v: int((255 - v) * 0.07))
    light = Image.new("RGBA", (int(w), int(h)), (255, 255, 255, 0))
    mask = Image.new("L", (int(w), int(h)), 0)
    mask.paste(grad, (0, 0))
    light.putalpha(ImageChops.multiply(mask, body.getchannel("A").point(lambda v: 255 if v else 0)))
    body = Image.alpha_composite(body, light)
    if not shadow_spec:
        return body, 0
    sh, pad = shadow(w, h, r, *shadow_spec)
    sh.alpha_composite(body, (pad, pad))
    return sh, pad


def icon(name: str, size: int, color=(245, 245, 247), stroke=1.8) -> Image.Image:
    """Line icons drawn at 4x and scaled down."""
    k = 4
    S = size * k
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = (*color[:3], 255)
    w = max(1, int(stroke * k * size / 18))
    m = S / 2

    def line(pts):
        d.line(pts, fill=c, width=w, joint="curve")
        for p in (pts[0], pts[-1]):
            d.ellipse((p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2), fill=c)

    if name == "plus":
        line([(m, S * 0.2), (m, S * 0.8)]); line([(S * 0.2, m), (S * 0.8, m)])
    elif name == "search":
        r = S * 0.27
        d.ellipse((S * 0.16, S * 0.16, S * 0.16 + 2 * r, S * 0.16 + 2 * r), outline=c, width=w)
        line([(S * 0.62, S * 0.62), (S * 0.84, S * 0.84)])
    elif name == "refresh":
        bb = (S * 0.2, S * 0.2, S * 0.8, S * 0.8)
        d.arc(bb, 40, 330, fill=c, width=w)
        ax, ay = m + S * 0.3 * math.cos(math.radians(330)), m + S * 0.3 * math.sin(math.radians(330))
        d.polygon([(ax + S * 0.13, ay - S * 0.02), (ax - S * 0.06, ay - S * 0.15), (ax - S * 0.05, ay + S * 0.1)], fill=c)
    elif name == "gear":
        for i in range(8):
            a = math.radians(i * 45)
            x, y = m + math.cos(a) * S * 0.33, m + math.sin(a) * S * 0.33
            d.ellipse((x - S * 0.09, y - S * 0.09, x + S * 0.09, y + S * 0.09), fill=c)
        d.ellipse((S * 0.2, S * 0.2, S * 0.8, S * 0.8), fill=c)
        d.ellipse((S * 0.37, S * 0.37, S * 0.63, S * 0.63), fill=(0, 0, 0, 0))
    elif name == "folder":
        d.rounded_rectangle((S * 0.12, S * 0.3, S * 0.88, S * 0.8), radius=S * 0.08, outline=c, width=w)
        d.line([(S * 0.14, S * 0.3), (S * 0.18, S * 0.22), (S * 0.42, S * 0.22), (S * 0.48, S * 0.3)], fill=c, width=w)
    elif name == "trash":
        line([(S * 0.18, S * 0.27), (S * 0.82, S * 0.27)])
        line([(S * 0.4, S * 0.27), (S * 0.42, S * 0.17), (S * 0.58, S * 0.17), (S * 0.6, S * 0.27)])
        d.polygon([(S * 0.26, S * 0.33), (S * 0.74, S * 0.33), (S * 0.69, S * 0.86), (S * 0.31, S * 0.86)],
                  outline=c, width=w)
        line([(S * 0.44, S * 0.44), (S * 0.45, S * 0.75)]); line([(S * 0.56, S * 0.44), (S * 0.55, S * 0.75)])
    elif name == "close":
        line([(S * 0.28, S * 0.28), (S * 0.72, S * 0.72)]); line([(S * 0.72, S * 0.28), (S * 0.28, S * 0.72)])
    elif name == "chevron":
        line([(S * 0.4, S * 0.25), (S * 0.65, m), (S * 0.4, S * 0.75)])
    elif name == "chevron_down":
        line([(S * 0.25, S * 0.4), (m, S * 0.65), (S * 0.75, S * 0.4)])
    elif name == "check":
        line([(S * 0.22, S * 0.52), (S * 0.42, S * 0.72), (S * 0.8, S * 0.3)])
    elif name == "tray":
        line([(m, S * 0.12), (m, S * 0.58)]); line([(S * 0.32, S * 0.42), (m, S * 0.6), (S * 0.68, S * 0.42)])
        line([(S * 0.14, S * 0.6), (S * 0.14, S * 0.84), (S * 0.86, S * 0.84), (S * 0.86, S * 0.6)])
    elif name in ("eye", "eye_off"):
        d.arc((S * 0.06, S * 0.22, S * 0.94, S * 1.08), 200, 340, fill=c, width=w)
        d.arc((S * 0.06, S * -0.08, S * 0.94, S * 0.78), 20, 160, fill=c, width=w)
        d.ellipse((m - S * 0.13, m - S * 0.13, m + S * 0.13, m + S * 0.13), outline=c, width=w)
        if name == "eye_off":
            line([(S * 0.16, S * 0.16), (S * 0.84, S * 0.84)])
    elif name == "plane":
        d.rounded_rectangle((m - S * 0.06, S * 0.08, m + S * 0.06, S * 0.9), radius=S * 0.06, fill=c)
        d.polygon([(m - S * 0.05, S * 0.38), (S * 0.06, S * 0.56), (S * 0.06, S * 0.62), (m - S * 0.05, S * 0.53),
                   (m + S * 0.05, S * 0.53), (S * 0.94, S * 0.62), (S * 0.94, S * 0.56), (m + S * 0.05, S * 0.38)], fill=c)
        d.polygon([(m - S * 0.04, S * 0.76), (S * 0.3, S * 0.86), (S * 0.3, S * 0.9), (m + S * 0.0, S * 0.84),
                   (S * 0.7, S * 0.9), (S * 0.7, S * 0.86), (m + S * 0.04, S * 0.76)], fill=c)
    elif name == "layers":
        for k_, a in ((0.0, 255), (0.17, 200), (0.34, 150)):
            cy = S * (0.34 + k_)
            pts = [(m, cy - S * 0.2), (S * 0.9, cy), (m, cy + S * 0.2), (S * 0.1, cy)]
            d.polygon(pts, fill=(*color[:3], a) if k_ == 0 else None, outline=(*color[:3], a), width=w)
    elif name == "link":
        for ox in (-0.13, 0.13):
            d.rounded_rectangle((m + S * ox - S * 0.24, m - S * 0.13, m + S * ox + S * 0.24, m + S * 0.13),
                                radius=S * 0.13, outline=c, width=w)
    elif name == "link_off":
        for ox in (-0.13, 0.13):
            d.rounded_rectangle((m + S * ox - S * 0.24, m - S * 0.13, m + S * ox + S * 0.24, m + S * 0.13),
                                radius=S * 0.13, outline=c, width=w)
        line([(S * 0.2, S * 0.2), (S * 0.8, S * 0.8)])
    elif name == "tag":
        d.polygon([(S * 0.14, S * 0.14), (S * 0.5, S * 0.14), (S * 0.88, S * 0.52), (S * 0.52, S * 0.88),
                   (S * 0.14, S * 0.5)], outline=c, width=w)
        d.ellipse((S * 0.28, S * 0.28, S * 0.38, S * 0.38), fill=c)
    elif name == "play":
        d.polygon([(S * 0.3, S * 0.18), (S * 0.82, m), (S * 0.3, S * 0.82)], fill=c)
    elif name == "more":
        for ox in (0.25, 0.5, 0.75):
            d.ellipse((S * ox - S * 0.07, m - S * 0.07, S * ox + S * 0.07, m + S * 0.07), fill=c)
    elif name == "grid":
        for ox in (0.16, 0.56):
            for oy in (0.16, 0.56):
                d.rounded_rectangle((S * ox, S * oy, S * ox + S * 0.28, S * oy + S * 0.28), radius=S * 0.05,
                                    outline=c, width=w)
    elif name == "list":
        for oy in (0.25, 0.5, 0.75):
            d.ellipse((S * 0.14, S * oy - S * 0.05, S * 0.24, S * oy + S * 0.05), fill=c)
            line([(S * 0.36, S * oy), (S * 0.86, S * oy)])
    elif name == "pin":
        d.ellipse((S * 0.28, S * 0.1, S * 0.72, S * 0.54), outline=c, width=w)
        d.ellipse((S * 0.43, S * 0.25, S * 0.57, S * 0.39), fill=c)
        line([(m, S * 0.54), (m, S * 0.9)])
    elif name == "box":
        d.polygon([(m, S * 0.12), (S * 0.86, S * 0.3), (S * 0.86, S * 0.72), (m, S * 0.9), (S * 0.14, S * 0.72),
                   (S * 0.14, S * 0.3)], outline=c, width=w)
        line([(S * 0.14, S * 0.3), (m, S * 0.48), (S * 0.86, S * 0.3)]); line([(m, S * 0.48), (m, S * 0.9)])
    elif name == "warn":
        d.polygon([(m, S * 0.12), (S * 0.9, S * 0.86), (S * 0.1, S * 0.86)], outline=c, width=w)
        line([(m, S * 0.4), (m, S * 0.6)]); d.ellipse((m - w * 0.7, S * 0.7, m + w * 0.7, S * 0.7 + w * 1.4), fill=c)
    elif name == "save":
        d.rounded_rectangle((S * 0.16, S * 0.16, S * 0.84, S * 0.84), radius=S * 0.08, outline=c, width=w)
        d.rectangle((S * 0.32, S * 0.16, S * 0.66, S * 0.36), outline=c, width=w)
    elif name == "rocket":
        d.ellipse((S * 0.34, S * 0.1, S * 0.66, S * 0.72), outline=c, width=w)
        d.polygon([(S * 0.34, S * 0.5), (S * 0.2, S * 0.75), (S * 0.36, S * 0.68)], fill=c)
        d.polygon([(S * 0.66, S * 0.5), (S * 0.8, S * 0.75), (S * 0.64, S * 0.68)], fill=c)
        line([(m, S * 0.78), (m, S * 0.92)])
    return im.resize((size, size), Image.LANCZOS)


def app_badge(size: int) -> Image.Image:
    """Two bays mark: an empty bay (your library) and a filled amber bay (the sim).
    Drawn on a 100-unit grid; big sizes add the move arrow between the bays."""
    S = size * SS
    k = S / 100
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    R = lambda *v: tuple(round(x * k) for x in v)
    d.rounded_rectangle(R(0, 0, 100, 100), radius=round(22 * k), fill=(22, 24, 28, 255))
    sw = 7 if size < 48 else 5                       # thicker outline so it survives 16 px
    d.rounded_rectangle(R(14 + sw / 2, 22 + sw / 2, 44 - sw / 2, 78 - sw / 2), radius=round(4 * k),
                        outline=(230, 233, 238, 255), width=max(1, round(sw * k)))
    d.rounded_rectangle(R(56, 22, 86, 78), radius=round(5 * k), fill=(255, 176, 32, 255))
    if size >= 48:
        w = max(1, round(6 * k))
        d.line(R(30, 50, 54, 50), fill=(230, 233, 238, 255), width=w)
        d.line(R(54, 50, 66, 50), fill=(22, 24, 28, 255), width=w)
        d.line(R(58, 41, 67, 50, 58, 59), fill=(22, 24, 28, 255), width=w, joint="curve")
    return im.resize((size, size), Image.LANCZOS)


def round_thumb(path: str, w: int, h: int, r: int) -> Image.Image:
    with Image.open(lp(path)) as im:
        im.draft("RGB", (w * 2, h * 2))     # JPEG: decode at reduced size - must come before loading
        im = im.convert("RGB")
        iw, ih = im.size
        target = w / h
        if iw / ih > target:
            nw = int(ih * target)
            im = im.crop(((iw - nw) // 2, 0, (iw - nw) // 2 + nw, ih))
        else:
            nh = int(iw / target)
            im = im.crop((0, (ih - nh) // 2, iw, (ih - nh) // 2 + nh))
        im = im.resize((w, h), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=r * SS, fill=255)
    im.putalpha(mask.resize((w, h), Image.LANCZOS))
    return im


# ======================================================================
# Canvas widget kit
# ======================================================================

class UIKit:
    """Shared helpers: scaling, fonts, image cache, unique tags."""

    def __init__(self, root: tk.Tk, canvas: tk.Canvas):
        self.root, self.c = root, canvas
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self._imgs: dict = {}
        self._slots: dict = {}
        self._n = 0
        self.shortened: dict[str, str] = {}   # button tag -> label that didn't fit
        self._binds: list = []
        self._binds_checked = 0
        load_bundled_fonts()
        fams = set(tkfont.families(root))

        def pick(*names):
            return next((n for n in names if n in fams), "TkDefaultFont")
        gs = "Google Sans 18pt"
        self.f_display = pick(gs, "Google Sans", "Segoe UI Variable Display", "Segoe UI")
        self.f_text = pick(gs, "Google Sans", "Segoe UI Variable Text", "Segoe UI")
        self.f_semibold = pick(gs + " SemiBold", "Google Sans SemiBold", "Segoe UI Variable Display Semibold",
                               "Segoe UI Semibold", self.f_display)
        self._fonts: dict = {}

    def s(self, v):
        return int(round(v * self.scale))

    def font(self, size, weight="normal", kind="text"):
        key = (size, weight, kind)
        if key not in self._fonts:
            fam = {"text": self.f_text, "display": self.f_display, "semibold": self.f_semibold}[kind]
            if kind == "semibold" and fam == self.f_display:
                weight = "bold"
            self._fonts[key] = tkfont.Font(root=self.root, family=fam, size=-self.s(size), weight=weight)
        return self._fonts[key]

    def photo(self, key, factory, slot=None):
        """Cached PhotoImage. Images that depend on the window size pass a `slot`, so only the
        newest size is kept instead of one full-window image per size the window passed through."""
        if slot is not None:
            old = self._slots.get(slot)
            if old is not None and old != key:
                self._imgs.pop(old, None)
            self._slots[slot] = key
        if key not in self._imgs:
            img = factory()
            if isinstance(img, tuple):  # glass() returns (image, padding)
                img = img[0]
            self._imgs[key] = ImageTk.PhotoImage(img)
        return self._imgs[key]

    def tag(self, prefix="w"):
        self._n += 1
        return f"{prefix}{self._n}"

    def bind(self, tag, sequence, fn):
        """canvas.tag_bind that is undone once the tag's items are gone. Tk keeps every bound
        callback until it is unbound, so a library redrawn many times would otherwise keep
        thousands of dead ones in memory."""
        funcid = self.c.tag_bind(tag, sequence, fn)
        self._binds.append((tag, sequence, funcid))
        if len(self._binds) - self._binds_checked > 800:
            self.prune_binds()

    def prune_binds(self):
        # every tag still on the canvas, in one call to Tk
        live = set(self.c.tk.splitlist(self.c.tk.eval(
            f"lsort -unique [concat {{*}}[lmap i [{self.c._w} find all] {{{self.c._w} gettags $i}}]]")))
        alive = []
        for tag, seq, funcid in self._binds:
            if tag in live:
                alive.append((tag, seq, funcid))
            else:
                try:
                    self.c.tag_unbind(tag, seq, funcid)
                except tk.TclError:
                    pass
        self._binds = alive
        self._binds_checked = len(alive)

    def truncate(self, text, font, width, lines=1):
        words, out, cur = text.split(), [], ""
        for i, w in enumerate(words):
            trial = (cur + " " + w).strip()
            if font.measure(trial) <= width:
                cur = trial
                continue
            if cur:
                out.append(cur)
            cur = w
            if len(out) == lines:
                break
        if len(out) < lines and cur:
            out.append(cur)
            cur = ""
        rest = " ".join(words[len(" ".join(out).split()):])
        if rest and out:
            last = out[-1]
            while last and font.measure(last + "…") > width:
                last = last[:-1]
            out[-1] = last.rstrip() + "…"
        out = [l if font.measure(l) <= width else self._clip(l, font, width) for l in out]
        return "\n".join(out[:lines])

    @staticmethod
    def _clip(t, font, width):
        while t and font.measure(t + "…") > width:
            t = t[:-1]
        return t + "…"


BUTTON_STYLES = {
    #            fill rgba (normal, hover, pressed)                       text color
    "primary": (((*ACCENT, 255), (40, 148, 255, 255), (0, 104, 220, 255)), "#FFFFFF", None),
    "glass":   (((255, 255, 255, 26), (255, 255, 255, 44), (255, 255, 255, 18)), TEXT, 40),
    "danger":  (((255, 69, 58, 40), (255, 69, 58, 70), (255, 69, 58, 30)), "#FF6961", 50),
    "plain":   (((255, 255, 255, 0), (255, 255, 255, 22), (255, 255, 255, 14)), TEXT, None),
    "chip":    (((255, 255, 255, 0), (255, 255, 255, 18), (255, 255, 255, 12)), TEXT2, None),
    "chip_on": (((255, 255, 255, 52), (255, 255, 255, 60), (255, 255, 255, 44)), TEXT, 30),
    "row":     (((255, 255, 255, 0), (255, 255, 255, 14), (255, 255, 255, 10)), TEXT, None),
    "row_on":  (((*ACCENT, 210), (*ACCENT, 225), (*ACCENT, 190)), "#FFFFFF", None),
}


class Button:
    def __init__(self, kit: UIKit, x, y, w, h, text="", style="glass", icon_name=None, command=None,
                 tags=(), radius=None, font=None, align="center", right_text=None, icon_size=16, reserve=0):
        """reserve: extra real pixels kept free on the right (for something drawn beside right_text)."""
        self.kit, self.c = kit, kit.c
        self.tag = kit.tag("btn")
        self.tags = (self.tag, *tags)
        self.style, self.command = style, command
        self.w, self.h = w, h
        self.radius = radius if radius is not None else h / 2
        self.enabled = True
        fills, tcol, border_a = BUTTON_STYLES[style]
        s = kit.s
        self.imgs = []
        for i, f in enumerate(fills):
            key = ("btn", style, i, w, h, self.radius)
            self.imgs.append(kit.photo(key, lambda f=f: rounded(s(w), s(h), s(self.radius), f,
                                                                (255, 255, 255, border_a) if border_a else None)))
        self.bg = self.c.create_image(x, y, anchor="nw", image=self.imgs[0], tags=self.tags)
        font = font or kit.font(13, kind="semibold")
        icol = tuple(int(tcol[i:i + 2], 16) for i in (1, 3, 5))
        ic = kit.photo(("ico", icon_name, icon_size, icol), lambda: icon(icon_name, s(icon_size), icol)) \
            if icon_name else None
        if text:
            # never let a label run past the button (or into its count on the right)
            room = s(w) - s(24) - (s(icon_size) + s(7) if ic else 0)
            if right_text:
                room -= kit.font(12).measure(str(right_text)) + s(10)
            room -= reserve
            if font.measure(text) > room:
                if not style.startswith("row"):    # sidebar rows shorten long names on purpose
                    kit.shortened[self.tag] = text  # (checked by the layout tests: a cut-off button label)
                text = kit.truncate(text, font, max(room, s(20)))
        tw = font.measure(text) if text else 0
        gap = s(7) if (ic and text) else 0
        iw = s(icon_size) if ic else 0
        total = tw + gap + iw
        if align == "left":
            cx = x + s(12)
        else:
            cx = x + (s(w) - total) / 2
        cy = y + s(h) / 2
        self.items = [self.bg]
        if ic:
            self.items.append(self.c.create_image(cx, cy, anchor="w", image=ic, tags=self.tags))
        if text:
            self.text_item = self.c.create_text(cx + iw + gap, cy, anchor="w", text=text, fill=tcol, font=font,
                                                tags=self.tags)
            self.items.append(self.text_item)
        if right_text is not None:
            self.c.create_text(x + s(w) - s(12), cy, anchor="e", text=right_text,
                               fill="#FFFFFF" if style == "row_on" else TEXT3,
                               font=kit.font(12), tags=self.tags)
        kit.bind(self.tag, "<Enter>", self._enter)
        kit.bind(self.tag, "<Leave>", self._leave)
        kit.bind(self.tag, "<ButtonPress-1>", self._press)
        kit.bind(self.tag, "<ButtonRelease-1>", self._release)
        self._inside = False

    def _enter(self, _e):
        self._inside = True
        if self.enabled:
            self.c.itemconfigure(self.bg, image=self.imgs[1])
            self.c.configure(cursor="hand2")

    def _leave(self, _e):
        self._inside = False
        self.c.itemconfigure(self.bg, image=self.imgs[0])
        self.c.configure(cursor="")

    def _press(self, _e):
        if self.enabled:
            self.c.itemconfigure(self.bg, image=self.imgs[2])

    def _release(self, e):
        if not self.enabled:
            return
        self.c.itemconfigure(self.bg, image=self.imgs[1] if self._inside else self.imgs[0])
        x1, y1, x2, y2 = self.c.bbox(self.bg)
        if x1 <= self.c.canvasx(e.x) <= x2 and y1 <= self.c.canvasy(e.y) <= y2 and self.command:
            self.c.configure(cursor="")
            self.command()

    def set_text(self, text):
        if hasattr(self, "text_item"):
            self.c.itemconfigure(self.text_item, text=text)

    def set_enabled(self, on: bool):
        self.enabled = on
        for it in self.items:
            if self.c.type(it) == "text":
                off = "#BFD9FF" if self.style == "primary" else TEXT3
                self.c.itemconfigure(it, fill=BUTTON_STYLES[self.style][1] if on else off)


class Entry:
    """Pill text field: glass background image + borderless tk.Entry on top."""

    def __init__(self, kit: UIKit, x, y, w, h, under_rgb, placeholder="", tags=(), icon_name=None,
                 text="", on_change=None, font=None):
        s = kit.s
        self.kit, self.c = kit, kit.c
        self.tag = kit.tag("ent")
        bg_rgb = blend(WHITE, under_rgb, 24 / 255)
        self.bg_img = kit.photo(("ent", w, h, under_rgb), lambda: rounded(
            s(w), s(h), s(h / 2 if h < 40 else 10), (*bg_rgb, 255), (255, 255, 255, 36)))
        self.c.create_image(x, y, anchor="nw", image=self.bg_img, tags=(self.tag, *tags))
        pad = s(12)
        if icon_name:
            ic = kit.photo(("ico", icon_name, 15, (161, 161, 172)), lambda: icon(icon_name, s(15), (161, 161, 172)))
            self.c.create_image(x + pad, y + s(h) / 2, anchor="w", image=ic, tags=(self.tag, *tags))
            pad += s(22)
        self.placeholder = placeholder
        self.font = font or kit.font(13)
        self.var = tk.StringVar(value=text)
        self.entry = tk.Entry(self.c, textvariable=self.var, relief="flat", bd=0, highlightthickness=0,
                              bg=rgb_hex(bg_rgb), fg=TEXT, insertbackground=TEXT, font=self.font,
                              disabledbackground=rgb_hex(bg_rgb), selectbackground=rgb_hex(ACCENT))
        self.win = self.c.create_window(x + pad, y + s(h) / 2, anchor="w", window=self.entry,
                                        width=s(w) - pad - s(12), height=s(h) - s(8), tags=(self.tag, *tags))
        self._ph = False
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)
        self.on_change = on_change
        self.entry.bind("<KeyRelease>", lambda e: on_change and not self._ph and on_change())
        self._focus_out()

    def _focus_in(self, _e=None):
        if self._ph:
            self._ph = False
            self.var.set("")
            self.entry.configure(fg=TEXT)

    def _focus_out(self, _e=None):
        if not self.var.get() and self.placeholder:
            self._ph = True
            self.var.set(self.placeholder)
            self.entry.configure(fg=TEXT3)

    def get(self):
        return "" if self._ph else self.var.get()

    def set(self, v):
        self._ph = False
        self.entry.configure(fg=TEXT)
        self.var.set(v)
        if not v:
            self._focus_out()

    def destroy(self):
        self.entry.destroy()


class Toggle:
    def __init__(self, kit: UIKit, x, y, value=False, command=None, tags=()):
        s = kit.s
        self.kit, self.c, self.value, self.command = kit, kit.c, value, command
        self.tag = kit.tag("tgl")
        self.off = kit.photo("tgl_off", lambda: rounded(s(46), s(28), s(14), (255, 255, 255, 46)))
        self.on = kit.photo("tgl_on", lambda: rounded(s(46), s(28), s(14), (*GREEN, 255)))

        def knob():
            sh, pad = shadow(s(24), s(24), s(12), s(2), 90, s(1))
            sh.alpha_composite(rounded(s(24), s(24), s(12), (255, 255, 255, 255)), (pad, pad))
            return sh
        self.knob_img = kit.photo("tgl_knob", knob)
        self.kpad = (self.knob_img.width() - s(24)) // 2
        self.x, self.y = x, y
        self.track = self.c.create_image(x, y, anchor="nw", image=self.on if value else self.off,
                                         tags=(self.tag, *tags))
        self.knob = self.c.create_image(0, 0, anchor="nw", image=self.knob_img, tags=(self.tag, *tags))
        self._place()
        kit.bind(self.tag, "<Button-1>", lambda e: self.toggle())
        kit.bind(self.tag, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        kit.bind(self.tag, "<Leave>", lambda e: self.c.configure(cursor=""))

    def _place(self):
        s = self.kit.s
        kx = self.x + (s(20) if self.value else s(2)) - self.kpad
        self.c.coords(self.knob, kx, self.y + s(2) - self.kpad)
        self.c.itemconfigure(self.track, image=self.on if self.value else self.off)

    def toggle(self):
        self.value = not self.value
        self._place()
        if self.command:
            self.command(self.value)


class Progress:
    def __init__(self, kit: UIKit, x, y, w, tags=()):
        s = kit.s
        self.kit, self.c, self.x, self.y, self.w = kit, kit.c, x, y, w
        self.tags = tags
        self.track = kit.photo(("ptrack", w), lambda: rounded(s(w), s(6), s(3), (255, 255, 255, 30)))
        self.c.create_image(x, y, anchor="nw", image=self.track, tags=tags)
        self.fill_item = None
        self._imgs = {}

    def set(self, frac):
        s = self.kit.s
        px = max(0, min(s(self.w), int(s(self.w) * frac)))
        px = (px // 4) * 4
        if self.fill_item:
            self.c.delete(self.fill_item)
            self.fill_item = None
        if px < s(6):
            return
        if px not in self._imgs:
            self._imgs[px] = ImageTk.PhotoImage(rounded(px, s(6), s(3), (*ACCENT, 255)))
        self.fill_item = self.c.create_image(self.x, self.y, anchor="nw", image=self._imgs[px], tags=self.tags)


# ======================================================================
# Sheets (modal glass dialogs drawn over a dimmed window)
# ======================================================================

class Sheet:
    PANEL_RGB = (40, 40, 43)   # what the glass panel roughly looks like, for text fields

    def __init__(self, app: "object", w, h, on_close=None, closable=True):
        self.app, self.kit, self.c = app, app.kit, app.c
        self.tag = app.kit.tag("sheet")
        self.w, self.h = w, h
        self.entries: list[Entry] = []
        self.on_close = on_close
        self.closable = closable
        s = self.kit.s
        W, H = app.size()
        self.dim = self.c.create_image(0, 0, anchor="nw", image=app.dim_image(W, H), tags=(self.tag,))
        self.c.tag_bind(self.dim, "<Button-1>", lambda e: None)
        self.x = (W - s(w)) // 2
        self.y = max(s(20), (H - s(h)) // 2)
        img = self.kit.photo(("sheet", w, h), lambda: glass(
            s(w), s(h), s(18), fill_a=228, border_a=52, tint=(44, 44, 47), shadow_spec=(s(30), 150, s(16))))
        pad = (img.width() - s(w)) // 2
        self.c.create_image(self.x - pad, self.y - pad, anchor="nw", image=img, tags=(self.tag,))
        app.push_sheet(self)

    # coordinates relative to the panel
    def X(self, v):
        return self.x + self.kit.s(v)

    def Y(self, v):
        return self.y + self.kit.s(v)

    def text(self, x, y, txt, size=13, color=TEXT, kind="text", anchor="nw", width=None, weight="normal",
             justify="left"):
        return self.c.create_text(self.X(x), self.Y(y), text=txt, fill=color, anchor=anchor, justify=justify,
                                  font=self.kit.font(size, weight, kind),
                                  width=self.kit.s(width) if width else 0, tags=(self.tag,))

    def button(self, x, y, w, h, text, style="glass", command=None, **kw):
        return Button(self.kit, self.X(x), self.Y(y), w, h, text, style, command=command, tags=(self.tag,), **kw)

    def entry(self, x, y, w, h, **kw):
        e = Entry(self.kit, self.X(x), self.Y(y), w, h, self.PANEL_RGB, tags=(self.tag,), **kw)
        self.entries.append(e)
        return e

    def group(self, x, y, w, h):
        s = self.kit.s
        img = self.kit.photo(("grp", w, h), lambda: rounded(s(w), s(h), s(12), (255, 255, 255, 14),
                                                              (255, 255, 255, 22), sheen=False))
        return self.c.create_image(self.X(x), self.Y(y), anchor="nw", image=img, tags=(self.tag,))

    def separator(self, x, y, w):
        return self.c.create_line(self.X(x), self.Y(y), self.X(x + w), self.Y(y), fill="#45454A",
                                  tags=(self.tag,))

    def close(self, *_):
        for e in self.entries:
            e.destroy()
        self.c.delete(self.tag)
        self.app.pop_sheet(self)
        if self.on_close:
            self.on_close()

    def recenter(self):
        s = self.kit.s
        W, H = self.app.size()
        nx, ny = (W - s(self.w)) // 2, max(s(20), (H - s(self.h)) // 2)
        self.c.move(self.tag, nx - self.x, ny - self.y)
        self.c.coords(self.dim, 0, 0)
        self.c.itemconfigure(self.dim, image=self.app.dim_image(W, H))
        self.x, self.y = nx, ny


class Popover:
    """A small glass list that drops down from an anchor point."""

    def __init__(self, app: "object", x, y, options: list[str], current: str, on_pick):
        self.app, self.c, self.kit = app, app.c, app.kit
        s = self.kit.s
        self.tag = self.kit.tag("pop")
        W, H = app.size()
        catcher = self.kit.photo(("catch", W, H), lambda: Image.new("RGBA", (W, H), (0, 0, 0, 1)), slot="catch")
        self.c.create_image(0, 0, anchor="nw", image=catcher, tags=(self.tag,))
        self.c.tag_bind(self.tag, "<Button-1>", lambda e: None)
        row_h, w = 30, 230
        h = row_h * len(options) + 12
        y = min(y, H - s(h) - s(10))
        img = self.kit.photo(("pop", w, h), lambda: glass(s(w), s(h), s(12), 245, 50, (48, 48, 52),
                                                           (s(18), 140, s(8))))
        pad = (img.width() - s(w)) // 2
        self.c.create_image(x - pad, y - pad, anchor="nw", image=img, tags=(self.tag,))
        cid = self.c.find_withtag(self.tag)[0]
        self.c.tag_bind(cid, "<Button-1>", lambda e: self.close())
        for i, opt in enumerate(options):
            Button(self.kit, x + s(6), y + s(6 + i * row_h), w - 12, row_h - 2, opt,
                   "row_on" if opt == current else "row", align="left", radius=7,
                   font=self.kit.font(13), command=lambda o=opt: (self.close(), on_pick(o)), tags=(self.tag,))

    def close(self):
        self.c.delete(self.tag)


