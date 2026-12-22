"""Scene library for website demo reels.

Every scene is drawn in its own local time u (0 .. dur), so the timeline can stretch a scene without
breaking it. A scene's spec comes from storyboard.json; its pictures come from the capture manifest.

Scenes that hand a device to their neighbour (laptop -> laptop, phone -> phone) skip their enter/exit
animation so the device stays put across the cut. Add a new scene type with @scene("name") in a
project's custom_scenes.py.
"""
import functools, math
import numpy as np
from PIL import Image, ImageDraw

import gfx as G
from gfx import (W, H, WHITE, INK, prog, lerp, eo3, eio, eback, spring, text, text_w, over, over_c, rrect,
                 disc, ring, shadow, glow, round_img, rr_mask, device, laptop_frame, browser_frame, drop_shadow,
                 cursor_sprite, tap, lock_icon)
from ui import (headline, callout, chip_row, url_pill, place_pill, keyframes, keyvel, pill, pill_width, fit_text,
                SAFE_BOT, SAFE_RIGHT)

REGISTRY = {}

def scene(name):
    def deco(cls):
        REGISTRY[name] = cls
        cls.kind = name
        return cls
    return deco

def clamp(x, a, b):
    return a if x < a else b if x > b else x

def spread(n, a, b, gap=0.2):
    """n back-to-back windows in [a, b]."""
    if n <= 0:
        return []
    seg = (b - a) / n
    return [(a + i * seg, a + (i + 1) * seg - gap) for i in range(n)]


# ======================================================================= geometry
def lap_geom(sw=920, cx=540, top=640):
    sh = int(round(sw * 900 / 1440))
    fr, (sx, sy), _ = laptop_frame(sw, sh)
    x0 = cx - fr.size[0] / 2
    return dict(sw=sw, sh=sh, x0=x0, y0=top, sx=x0 + sx, sy=top + sy, fw=fr.size[0], fh=fr.size[1])

LAP = lap_geom()
LK = LAP["sw"] / 1440.0

DEV = {   # screen rect on the canvas and the CSS viewport it shows
    "laptop": dict(css_w=1440, view_h=900, sw=LAP["sw"], sh=LAP["sh"], sx=LAP["sx"], sy=LAP["sy"], frame="laptop"),
    "tablet": dict(css_w=820, view_h=1180, sw=520, sh=748, sx=(W - 520) / 2, sy=610, frame="tablet"),
    "phone": dict(css_w=390, view_h=844, sw=420, sh=909, sx=(W - 420) / 2, sy=600, frame="phone"),
}

def lap_pt(x, y, dy=0):
    return (LAP["sx"] + x * LK, LAP["sy"] + y * LK + dy)

def dev_pt(kind, x_css, y_css, scroll=0, dy=0):
    d = DEV[kind]
    k = d["sw"] / d["css_w"]
    return (d["sx"] + x_css * k, d["sy"] + (y_css - scroll) * k + dy)

def phone_pill(label, tgt, above=False):
    """Where a callout label goes on phone scenes. Short labels sit in the empty gutter left of the phone
    (never covering the screen); longer ones sit in a band over the bottom of the phone screen, the least
    important area (or just above the target with above=True, e.g. for a button being tapped)."""
    pw = pill_width(label)
    if pw <= DEV["phone"]["sx"] - 30:
        return (20 + pw / 2, clamp(tgt[1], 640, SAFE_BOT - 60))
    px = clamp(tgt[0] + 60, pw / 2 + 40, SAFE_RIGHT - pw / 2 - 10)
    if above:
        return (px, clamp(tgt[1] - 110, 640, SAFE_BOT - 60))
    return (px, max(SAFE_BOT - 55, min(tgt[1] + 120, SAFE_BOT - 55)) if tgt[1] > SAFE_BOT - 200 else SAFE_BOT - 55)

def dev_box(kind):
    d = DEV[kind]
    if kind == "laptop":
        return (d["sx"], d["sy"], d["sx"] + d["sw"], LAP["y0"] + LAP["fh"])
    return (d["sx"], d["sy"], d["sx"] + d["sw"], d["sy"] + d["sh"])

def place_device(cv, kind, screen, alpha=1.0, dy=0.0, scale=1.0, url="", shadow_op=0.55, at=None, frame=None):
    """Draw a device whose screen top-left sits at DEV[kind] (or `at`), shifted by dy and scaled about its centre."""
    if alpha <= 0.01:
        return
    d = DEV[kind]
    sw, sh = screen.size
    im, (ox, oy) = device(frame or d["frame"], screen, sw, sh, url)
    sx, sy = at if at else (d["sx"], d["sy"])
    cx = sx - ox + im.size[0] / 2
    cy = sy - oy + im.size[1] / 2 + dy
    if shadow_op > 0:
        sh_, pad = shadow(im.size[0] - 20, im.size[1] - 20, 40, 36, shadow_op)
        over_c(cv, sh_, cx, cy + 34, alpha=alpha, scale=scale)
    over_c(cv, im, cx, cy, alpha=alpha, scale=scale)

def lap_cam(cv, src2x, z, F, P, alpha=1.0):
    """Laptop seen through a camera zoom: canvas point F is drawn at P, scaled by z. Returns the transform."""
    g = LAP
    def T(x, y):
        return (P[0] + (x - F[0]) * z, P[1] + (y - F[1]) * z)
    fr, (ox, oy), _ = laptop_frame(g["sw"], g["sh"])
    fx, fy = T(g["x0"], g["y0"])
    frs = fr.resize((int(fr.size[0] * z), int(fr.size[1] * z)), Image.BILINEAR) if abs(z - 1) > 1e-3 else fr
    sx, sy = T(g["sx"], g["sy"])
    sw, sh = g["sw"] * z, g["sh"] * z
    vx0, vy0, vx1, vy1 = max(0, sx), max(0, sy), min(W, sx + sw), min(H, sy + sh)
    drop_shadow(cv, fx + 10, fy + 10, frs.size[0] - 20, frs.size[1] - 20, 40, blur=36, opacity=0.55 * alpha, dy=34)
    if vx1 > vx0 and vy1 > vy0:
        kx = src2x.size[0] / sw
        box = ((vx0 - sx) * kx, (vy0 - sy) * kx, (vx1 - sx) * kx, (vy1 - sy) * kx)
        part = src2x.resize((int(vx1 - vx0), int(vy1 - vy0)), Image.LANCZOS, box=box, reducing_gap=2.0)
        over(cv, part.convert("RGBA"), vx0, vy0, alpha)
    over(cv, frs, fx, fy, alpha)
    return T


# ======================================================================= base
class Scene:
    enter_dev = None      # device on screen when the scene starts (shared with the previous scene's exit_dev)
    exit_dev = None
    kind = "scene"

    def __init__(self, spec, ctx):
        self.s, self.ctx = spec, ctx
        self.dur = float(spec["dur"])
        self.start = float(spec.get("start", 0.0))
        self.prev = self.next = None
        self.setup()

    def setup(self):
        pass

    def link(self):
        """Called once prev/next are known."""
        pass

    def get(self, k, d=None):
        v = self.s.get(k)
        return d if v is None else v

    @property
    def cont_in(self):
        return bool(self.prev and self.enter_dev and self.prev.exit_dev == self.enter_dev)

    @property
    def cont_out(self):
        return bool(self.next and self.exit_dev and self.next.enter_dev == self.exit_dev)

    def page_swap(self, u, scr, T=0.45):
        """The device carries over the cut but the page changes: slide the new page in over the old one,
        the way a tap on a link would, instead of an instant swap."""
        p = self.prev
        if not (self.cont_in and p is not None and hasattr(p, "screen") and getattr(p, "slug", None)
                and getattr(p, "slug", None) != getattr(self, "slug", None)) or u >= T:
            return scr
        if getattr(self, "_old", None) is None:
            o = p.screen(p.dur)
            self._old = (o[0] if isinstance(o, tuple) else o).convert("RGB")
        e = eio(prog(u, 0.0, T))
        w = scr.size[0]
        old = Image.blend(self._old.resize(scr.size), Image.new("RGB", scr.size, (0, 0, 0)), 0.4 * e)
        out = Image.new("RGB", scr.size)
        out.paste(old, (int(-0.3 * w * e), 0))
        out.paste(scr.convert("RGB"), (int(round(w * (1 - e))), 0))
        return out

    def anim(self, u):
        """(alpha, dy, scale) for the scene's main object: rises in unless continuous, sinks out unless continuous."""
        a, dy, sc = 1.0, 0.0, 1.0
        if not self.cont_in:
            p = eo3(prog(u, 0.0, 0.55))
            a *= min(1.0, p * 1.4); dy += 240 * (1 - p)
        if not self.cont_out:
            q = eio(prog(u, self.dur - 0.45, self.dur))
            a *= 1 - q; sc *= 1 - 0.1 * q; dy -= 60 * q
        return a, dy, sc

    def head(self, cv, u, **kw):
        headline(cv, u, 0.0, self.dur - 0.42, self.get("kicker", ""), self.get("lines", []), **kw)

    def draw(self, cv, u):
        raise NotImplementedError

    def cues(self):
        return []


# ======================================================================= hook
@scene("hook")
class Hook(Scene):
    """The opening. The title is on screen from the first frame; `opening` picks what moves under it."""

    def setup(self):
        self.opening = self.get("opening", "devices")
        if self.opening not in ("devices", "phone", "products", "address"):
            raise SystemExit(f"unknown opening {self.opening!r}. Openings: devices, phone, products, address")
        if self.opening == "products":
            self.rows = self.wall()
            if not self.rows:
                self.opening = "devices"               # nothing to build the wall from
        self.exit_dev = {"phone": "phone", "products": None}.get(self.opening, "laptop")
        if self.opening == "address":
            self.t_go = max(1.1, self.dur * 0.42)      # the moment "enter" is pressed

    def draw(self, cv, u):
        getattr(self, self.opening)(cv, u)
        headline(cv, u, 0, self.dur - 0.7, self.get("kicker", ""), self.get("lines", []), instant=True)
        if u < 1.2:
            p = prog(u, 0.1, 1.1)
            over_c(cv, glow(300, WHITE, 0.35), lerp(100, 980, eio(p)), 400, alpha=math.sin(p * math.pi))
        if self.opening in ("devices", "products"):
            url_pill(cv, self.ctx.domain, 540, 1500, a=(1 - prog(u, self.dur - 0.8, self.dur - 0.5)))

    # ---- laptop, tablet and phone
    def devices(self, cv, u):
        D = self.dur
        push = self.cont_out
        z = eio(prog(u, D - 0.65, D)) if push else 0.0
        fade = 0.0 if push else eio(prog(u, D - 0.45, D))
        grow = eo3(prog(u, 0, D - 0.6))
        sw = int(round(lerp(lerp(740, 770, grow), LAP["sw"], z)))
        top = lerp(lerp(700, 690, grow), LAP["y0"], z)
        g = lap_geom(sw, 540, top)
        A = 1 - fade
        place_device(cv, "laptop", self.ctx.desk_home(sw), alpha=A, at=(g["sx"], g["sy"]))
        ta = (1 - z) * A
        if ta > 0.01:
            tx = lerp(-70, 36, eo3(prog(u, 0, 0.9))) - 400 * z
            ty = 1010 + 6 * math.sin(u * 1.3) + 200 * z
            place_device(cv, "tablet", self.ctx.fold_small("home", "tablet", 300), alpha=ta, at=(tx, ty))
            px = lerp(900, 838, eo3(prog(u, 0.1, 1.0))) + 400 * z
            py = 1040 + 6 * math.cos(u * 1.2) + 200 * z
            place_device(cv, "phone", self.ctx.page("home", "mobile").view(196, 844, 0), alpha=ta, at=(px, py))

    # ---- one big phone; settles exactly where the phone scenes draw theirs
    def phone(self, cv, u):
        D = self.dur
        d = DEV["phone"]
        z = eio(prog(u, D - 1.0, D))
        fade = 0.0 if self.cont_out else eio(prog(u, D - 0.45, D))
        scr = self.ctx.page("home", "mobile").view(d["sw"], d["view_h"], 0).resize((d["sw"], d["sh"]), Image.BILINEAR)
        sc = lerp(1.17 - 0.03 * prog(u, 0, D), 1.0, z)
        dy = lerp(108 + 10 * math.sin(u * 1.4) - 40 * eo3(prog(u, 0, 0.8)) + 40, 0, z)
        place_device(cv, "phone", scr, alpha=1 - fade, dy=dy, scale=sc)
        a = 1 - prog(u, D - 1.1, D - 0.7)
        if a > 0.01:
            sp = pill(self.ctx.domain, size=40, h=88, dot=False)
            sh_, pad = shadow(sp.size[0], sp.size[1], G.pill_radius(88), 22, 0.5)
            over_c(cv, sh_, 540, 1424 + 12, alpha=a)
            over_c(cv, sp, 540, 1424, alpha=a)

    # ---- moving wall of products or photos
    def wall(self):
        specs = [x for x in self.ctx.sb["scenes"] if x["type"] in ("cards", "gallery")]
        specs.sort(key=lambda x: x["type"] != "cards")
        for sp in specs:
            slug = sp.get("page", "home")
            rects = sp.get("items") or sp.get("images")
            if not rects and sp["type"] == "cards":
                rects = [it["rect"] for it in self.ctx.pinfo(slug, "desktop")["cards"][sp.get("group", 0)]["items"]]
            if not rects or len(rects) < 3:
                continue
            pg = self.ctx.page(slug, "desktop")
            photos = [i["rect"] for i in self.ctx.pinfo(slug, "desktop").get("images") or [] if i.get("rect")]
            tw, th = 400, 400
            tiles = []
            for (x, y, w, h) in rects[:10]:
                inside = [r for r in photos if r[0] >= x - 4 and r[1] >= y - 4 and r[0] + r[2] <= x + w + 4
                          and r[1] + r[3] <= y + h + 4 and r[2] * r[3] > 0.3 * w * h]
                if inside:                                   # only the photo, so no product name is cut in half
                    x, y, w, h = max(inside, key=lambda r: r[2] * r[3])
                c = pg.crop_css(x, y, w, min(h, w))
                k = max(tw / c.size[0], th / c.size[1])
                c = c.resize((int(math.ceil(c.size[0] * k)), int(math.ceil(c.size[1] * k))), Image.LANCZOS)
                ox = (c.size[0] - tw) // 2
                tiles.append(round_img(c.crop((ox, 0, ox + tw, th)), G.corner(22)))
            n = len(tiles)
            return [[tiles[i % n] for i in range(5)], [tiles[(i + n // 2 + (n % 2 == 0)) % n] for i in range(5)]]
        return None

    def products(self, cv, u):
        D = self.dur
        out = eio(prog(u, D - 0.5, D))
        for ri, row in enumerate(self.rows):
            sgn = -1 if ri == 0 else 1
            x = (-60 if ri == 0 else -760) + sgn * (70 * u + 500 * out)
            for t in row:
                if -t.size[0] < x < W:
                    sh_, pad = shadow(t.size[0], t.size[1], G.corner(22), 18, 0.45)
                    y = 600 + ri * 426
                    over(cv, sh_, x - pad, y - pad + 14, alpha=1 - out)
                    over(cv, t, x, y, alpha=1 - out)
                x += t.size[0] + 26

    # ---- type the address, then the site opens
    def address(self, cv, u):
        D, go = self.dur, self.t_go
        fade = 0.0 if self.cont_out else eio(prog(u, D - 0.45, D))
        p = eo3(prog(u, go + 0.12, go + 0.85))
        if p > 0:
            place_device(cv, "laptop", self.ctx.desk_home(LAP["sw"]), alpha=min(1, p * 1.5) * (1 - fade), dy=520 * (1 - p))
        a = 1 - prog(u, D - 0.8, D - 0.45)
        if a <= 0.01:
            return
        dom = self.ctx.domain
        size = 54
        while text_w(dom, "semi", size) > 700 and size > 26:
            size -= 2
        bw, bh = 900, 124
        m = eio(prog(u, go + 0.05, go + 0.65))
        y, sc = lerp(960, 1424, m), lerp(1.0, 0.8, m) * (1 - 0.03 * math.sin(math.pi * prog(u, go - 0.08, go + 0.12)))
        n = len(dom) if u >= go - 0.2 else 1 + int((len(dom) - 1) * prog(u, 0.1, go - 0.25))
        bar = rrect(bw, bh, G.pill_radius(bh), (255, 255, 255)).copy()
        lk = lock_icon(28, (96, 104, 118))
        over(bar, lk, 46, bh / 2 - lk.size[1] / 2 - 2)
        t = text(dom[:n], "semi", size, INK)
        pad = int(size * 0.12) + 2
        over(bar, t, 98 - pad, bh / 2 - t.size[1] / 2 + 1)
        if u < go + 0.1 and (n < len(dom) or int(u * 3) % 2 == 0):
            over(bar, rrect(4, int(size * 1.1), 1, G.readable(G.ACCENT, WHITE, 3.0)), 98 + text_w(dom[:n], "semi", size) + 5, bh / 2 - size * 0.55)
        over_c(bar, disc(76, G.readable(G.ACCENT, WHITE, 3.0)), bw - 68, bh / 2)
        arr = text("→", "base", 44, WHITE)
        over_c(bar, arr, bw - 68, bh / 2)
        sh_, _ = shadow(bw, bh, G.pill_radius(bh), 30, 0.5)
        over_c(cv, sh_, 540, y + 20, alpha=a, scale=sc)
        over_c(cv, bar, 540, y, alpha=a, scale=sc)

    def cues(self):
        if self.opening == "address":
            return [("tap", 0.15 + i * 0.16) for i in range(int((self.t_go - 0.45) / 0.16))] + [("click", self.t_go), ("swipe", self.t_go + 0.1)]
        return []


# ======================================================================= hero (desktop home, slider + callouts)
@scene("hero")
class Hero(Scene):
    enter_dev = exit_dev = "laptop"

    def setup(self):
        n = len(self.ctx.man.get("slides") or [])
        self.band = self.ctx.man.get("slider_band")
        k = min(3, n) if n >= 2 else 0
        seq = list(range(k)) + [0]           # 0 -> 1 -> 2 -> back to 0, so the next scene matches
        span = self.dur - 1.6
        self.trans = [(1.0 + (j + 0.5) * span / k - 0.3, seq[j], seq[j + 1]) for j in range(k)] if k else []
        self.ct = spread(len(self.get("callouts", [])), 0.7, self.dur - 0.45)

    def screen(self, u, sw):
        cur, nxt, p = 0, None, 0.0
        for ts, a, b in self.trans:
            if u >= ts + 0.6:
                cur = b
            elif u >= ts:
                cur, nxt, p = a, b, eio(prog(u, ts, ts + 0.6))
        base = self.ctx.slide(cur, sw).copy()
        if nxt is not None:
            other = self.ctx.slide(nxt, sw)
            if self.band:
                k = sw / self.ctx.slide_px_w
                y0, y1 = int(self.band[0] * k), int(self.band[1] * k)
                dx = int(p * sw)
                band = Image.new("RGB", (sw, y1 - y0))
                band.paste(base.crop((dx, y0, sw, y1)), (0, 0))
                if dx > 0:
                    band.paste(other.crop((0, y0, dx, y1)), (sw - dx, 0))
                base.paste(band, (0, y0))
            else:
                base = Image.blend(base, other, p)
        return base

    def draw(self, cv, u):
        a, dy, sc = self.anim(u)
        place_device(cv, "laptop", self.screen(u, LAP["sw"]), alpha=a, dy=dy, scale=sc)
        self.head(cv, u)
        for (t0, t1), c in zip(self.ct, self.get("callouts", [])):
            tgt = lap_pt(*c["at"], dy=dy)
            at = c.get("pill") or place_pill(c["label"], tgt, box=dev_box("laptop"))
            callout(cv, u, t0, t1, c["label"], tgt, at)

    def cues(self):
        return [("pop", t0 + 0.25) for t0, _ in self.ct] + [("swipe", ts) for ts, _, _ in self.trans]


# ======================================================================= nav (zoom on the header, hover dropdowns)
@scene("nav")
class Nav(Scene):
    enter_dev = exit_dev = "laptop"

    def setup(self):
        menus = self.ctx.man.get("menus") or []
        want = self.get("menus") or [{"index": i} for i in range(min(3, len(menus)))]
        self.items = []
        for w_ in want:
            m = dict(menus[w_["index"]])
            m["index"] = w_["index"]
            m["callout"] = w_.get("label") or f"{m['label'].strip().title() if m['label'].isupper() else m['label'].strip()} menu"
            m["at"] = w_.get("at")
            self.items.append(m)
        n = max(1, len(self.items))
        D = self.dur
        self.zoom = float(self.get("zoom", 1.8))
        self.z_in, self.z_out = (0.15, 0.85), (D - 0.7, D - 0.05)
        step = (self.z_out[0] - 0.55) / n
        self.hov = [0.55 + i * step for i in range(len(self.items))]
        self.hov_end = [self.hov[i + 1] - 0.05 if i + 1 < len(self.items) else self.z_out[0] - 0.05
                        for i in range(len(self.items))]
        if self.items:
            fx = sum(m["hover"][0] for m in self.items) / len(self.items)
            fy = sum((m["box"][1] + m["box"][3]) / 4 for m in self.items) / len(self.items)
        else:
            fx, fy = 720, 250
        self.F_css = self.get("focus") or (clamp(fx, 480, 960), clamp(fy, 180, 420))
        keys = [(0.0, (1200, 700))]
        for i, m in enumerate(self.items):
            arrive = max(keys[-1][0] + 0.15, self.hov[i] - 0.05)
            keys.append((arrive, tuple(m["hover"])))
            leave = (self.hov[i + 1] - 0.35) if i + 1 < len(self.items) else self.hov_end[i]
            keys.append((max(arrive + 0.1, leave), tuple(m["hover"])))
        keys.append((self.z_out[0] + 0.3, (980, 640)))
        self.path = keys

    def draw(self, cv, u):
        a, _, _ = self.anim(u)
        k = eio(prog(u, *self.z_in)) - eio(prog(u, *self.z_out))
        z = 1 + (self.zoom - 1) * k
        F0 = lap_pt(*self.F_css)
        c0 = (LAP["x0"] + LAP["fw"] / 2, LAP["y0"] + LAP["fh"] / 2)
        F = (lerp(c0[0], F0[0], k), lerp(c0[1], F0[1], k))
        P = (540, lerp(c0[1], 930, k))
        menu = None
        for i, th in enumerate(self.hov):
            if th <= u < self.hov_end[i] + 0.05:
                menu = self.items[i]["index"]
        T = lap_cam(cv, self.ctx.menu_state(menu), z, F, P, alpha=a)
        cx = keyframes(u, [(t, p[0]) for t, p in self.path])
        cy = keyframes(u, [(t, p[1]) for t, p in self.path])
        X, Y = T(*lap_pt(cx + 4, cy + 6))
        ca = prog(u, 0.0, 0.2) * (1 - prog(u, self.z_out[0] + 0.2, self.z_out[0] + 0.45)) * a
        over(cv, cursor_sprite(int(40 * math.sqrt(z))), X - 3, Y - 3, alpha=ca)
        for i, m in enumerate(self.items):
            b = m["box"]               # dropdown box in 2x px of the desktop fold
            at = m.get("at") or ((b[0] + b[2]) / 4, b[3] / 2 - min(22, (b[3] - b[1]) / 2 * 0.2))
            tx, ty = T(*lap_pt(*at))
            ty = min(ty, 1380)
            lab = m["callout"]
            pw = pill_width(lab)
            px = clamp(tx, pw / 2 + 40, W - pw / 2 - 40)
            callout(cv, u, self.hov[i] + 0.05, self.hov_end[i], lab, (tx, ty), (px, min(ty + 110, SAFE_BOT - 60)))
        self.head(cv, u)

    def cues(self):
        return [("click", t) for t in self.hov]


# ======================================================================= scroll (any device, any page)
@scene("scroll")
class Scroll(Scene):
    """Scroll a page on a laptop, tablet or phone, stopping at sections. Stops carry chips and/or callouts.
    Phone scrolls can open the mobile menu first (menu: true)."""

    def setup(self):
        self.dev = self.get("device", "phone")
        self.enter_dev = self.exit_dev = self.dev
        self.slug = self.get("page", "home")
        self.pg = self.ctx.page(self.slug, self.dev)
        self.url = self.ctx.page_url(self.slug)
        d = DEV[self.dev]
        self.k = d["sw"] / d["css_w"]
        self.maxs = max(0.0, self.pg.css_h - d["view_h"])
        mm = self.ctx.man.get("mobile_menu")
        self.menu = bool(self.get("menu")) and self.dev == "phone" and bool(mm)
        if self.menu:
            self.tap_css = mm["tap"]

    def link(self):
        D = self.dur
        end_top = self.get("end_top", bool(self.next and self.next.kind == "resize"))
        t_s = 2.9 if self.menu else 0.45
        t_e = D - (1.1 if end_top else 0.5)
        stops = self.get("stops", [])
        keys = [(t_s, 0.0)]
        self.ct = []
        if stops:
            seg = (t_e - t_s) / len(stops)
            for i, st in enumerate(stops):
                y = clamp(float(st["y"]), 0, self.maxs)
                mv = clamp(seg * 0.5, 0.5, 0.95)
                arrive = t_s + i * seg + mv
                keys += [(arrive, y), (t_s + (i + 1) * seg, y)]
                self.ct.append((arrive - 0.05, t_s + (i + 1) * seg - 0.05))
        if end_top:
            keys.append((D - 0.1, 0.0))
        self.keys = keys

    def screen(self, u):
        d = DEV[self.dev]
        s = keyframes(u, self.keys)
        v = keyvel(u, self.keys) * self.k
        scr = self.pg.view(d["sw"], d["view_h"], s, blur_px=min(60, v * 0.4))
        if scr.size != (d["sw"], d["sh"]):
            scr = scr.resize((d["sw"], d["sh"]), Image.BILINEAR)
        if self.menu:
            op = eo3(prog(u, 0.85, 1.25)) * (1 - eo3(prog(u, 2.35, 2.7)))
            if op > 0.001:
                scr = Image.blend(scr, Image.new("RGB", scr.size, (0, 0, 0)), 0.45 * op)
                mi = self.ctx.menu_small(d["sw"], d["sh"])
                rw = int(round(op * d["sw"]))
                if rw > 0:
                    if self.tap_css[0] < 195:
                        scr.paste(mi.crop((d["sw"] - rw, 0, d["sw"], d["sh"])), (0, 0))
                    else:
                        scr.paste(mi.crop((0, 0, rw, d["sh"])), (d["sw"] - rw, 0))
        return scr, s

    def draw(self, cv, u):
        a, dy, sc = self.anim(u)
        scr, s = self.screen(u)
        scr = self.page_swap(u, scr)
        place_device(cv, self.dev, scr, alpha=a, dy=dy, scale=sc)
        if self.menu:
            tap(cv, *dev_pt("phone", *self.tap_css, dy=dy), u, 0.75)
            if 2.15 < u < 2.75:     # swipe the drawer closed
                p = eio(prog(u, 2.2, 2.65))
                sgn = -1 if self.tap_css[0] < 195 else 1
                x0, y0 = dev_pt("phone", 195 - sgn * 60, 420, dy=dy)
                over_c(cv, disc(54, (255, 255, 255, 120)), x0 + sgn * 200 * p, y0, alpha=math.sin(math.pi * prog(u, 2.15, 2.75)))
            if self.get("menu_label"):
                tgt = dev_pt("phone", 12, 300, dy=dy)
                callout(cv, u, 1.0, 2.2, self.get("menu_label"), tgt, phone_pill(self.get("menu_label"), tgt))
        stops = self.get("stops", [])
        chips = [st.get("chip") for st in stops if st.get("chip")]
        if chips:
            act = -1
            for i, st in enumerate([st for st in stops if st.get("chip")]):
                if s >= min(float(st["y"]), self.maxs) - 10 and u < self.keys[-1][0]:
                    act = i
            y = (LAP["y0"] + LAP["fh"] + 75) if self.dev == "laptop" else (dev_box(self.dev)[3] + 30)
            ca = a * (1 - prog(u, self.keys[-1][0] - 0.6 if len(self.keys) > 1 else self.dur - 0.6, self.keys[-1][0] - 0.25))
            chip_row(cv, u, 0.15, chips, act, min(y, SAFE_BOT - 70), a=ca)
        for (t0, t1), st in zip(self.ct, stops):
            if not st.get("label") or not st.get("at"):
                continue
            tx, ty = dev_pt(self.dev, st["at"][0], st["at"][1], s, dy=dy)
            if self.dev == "phone":
                at = st.get("pill") or phone_pill(st["label"], (tx, ty))
            else:
                at = st.get("pill") or place_pill(st["label"], (tx, ty), box=dev_box(self.dev))
            callout(cv, u, t0, t1, st["label"], (tx, ty), at)
        self.head(cv, u)

    def cues(self):
        c = [("pop", t0 + 0.25) for (t0, _), st in zip(self.ct, self.get("stops", [])) if st.get("label") and st.get("at")]
        if self.menu:
            c += [("tap", 0.75), ("swipe", 2.2)]
        return c


# ======================================================================= resize (drag the window 1440 -> 390)
@scene("resize")
class Resize(Scene):
    enter_dev = "laptop"

    def link(self):
        self.morph = bool(self.next and self.next.enter_dev == "phone")
        self.exit_dev = "phone" if self.morph else None
        k = self.dur / (7.6 if self.morph else 6.4)
        base = [(0.7, 1440), (1.9, 1024), (2.35, 1024), (3.4, 768), (3.85, 768), (5.05, 390), (5.5, 390)]
        self.keys = [(t * k, w) for t, w in base]
        self.ticks = [self.keys[1][0], self.keys[3][0], self.keys[5][0]]
        self.m0 = 5.55 * k
        self.m1 = self.m0 + 1.25
        self.phone_url = self.next.url if self.morph and hasattr(self.next, "url") else self.ctx.domain
        self.slug = "home"

    def screen(self, u):
        d = DEV["phone"]
        return self.ctx.page("home", "mobile").view(d["sw"], d["view_h"], 0).resize((d["sw"], d["sh"]), Image.LANCZOS)

    def draw(self, cv, u):
        g, D = LAP, self.dur
        sh = g["sh"]
        Wc = keyframes(u, self.keys)
        a_in = 1.0 if self.cont_in else eo3(prog(u, 0, 0.5))
        a_out = 1.0 if self.morph else 1 - eio(prog(u, D - 0.45, D))
        A = a_in * a_out
        if not self.morph or u < self.m0:
            fade = eio(prog(u, 0.0, 0.6)) if self.cont_in else 1.0      # laptop -> bare browser window
            cw = self.ctx.resize_width_at(Wc)
            ww = int(round(Wc * LK))
            content = self.ctx.resize_cap(cw).resize((ww, sh), Image.LANCZOS)
            if fade < 1:
                fr, _, _ = laptop_frame(g["sw"], g["sh"])
                drop_shadow(cv, g["x0"] + 10, g["y0"] + 10, fr.size[0] - 20, fr.size[1] - 20, 40, blur=36, opacity=0.55 * (1 - fade), dy=34)
                over(cv, fr, g["x0"], g["y0"], alpha=1 - fade)
            bfr, (bx, by), br = browser_frame(ww, sh, self.ctx.domain)
            x, y = g["sx"], g["sy"] - by
            drop_shadow(cv, x, y, ww, sh + by, 14, blur=30, opacity=0.5 * fade * A, dy=24)
            lay = Image.new("RGBA", bfr.size, (0, 0, 0, 0))
            lay.paste(content, (0, by))
            lay.alpha_composite(bfr)
            if fade < 1:
                over(cv, Image.merge("RGBA", (*content.split(), Image.new("L", content.size, 255))), x, g["sy"], alpha=A)
                over(cv, bfr, x, y, alpha=fade * A)
            else:
                m = rr_mask(lay.size[0], lay.size[1], br)
                lay.putalpha(Image.fromarray(np.minimum(np.asarray(lay.getchannel("A")), np.asarray(m))))
                over(cv, lay, x, y, alpha=A)
            t_hold = self.keys[-1][0]
            ca = prog(u, self.keys[0][0] - 0.25, self.keys[0][0] - 0.05) * (1 - prog(u, t_hold + 0.1, t_hold + 0.35)) * A
            if ca > 0:
                over_c(cv, resize_cursor(), x + ww + 2, g["sy"] + sh * 0.5, alpha=ca)
            ra = eo3(prog(u, self.keys[0][0] - 0.2, self.keys[0][0] + 0.3)) * (1 - prog(u, t_hold + 0.3, t_hold + 0.7)) * A
            if ra > 0:
                over_c(cv, text(f"{int(round(Wc))} px", "bold", 84, G.FG), 540, 1336, alpha=ra)
                act = 0 if Wc > 1024.5 else (1 if Wc > 767.5 else 2)
                chip_row(cv, u, self.keys[0][0] - 0.1, self.get("chips", ["Desktop", "Tablet", "Mobile"]), act, 1408, a=ra)
        else:
            m = eio(prog(u, self.m0, self.m1))
            P = DEV["phone"]
            ww0 = 390 * LK
            x = lerp(g["sx"], P["sx"], m); y = lerp(g["sy"], P["sy"], m)
            sw = int(round(lerp(ww0, P["sw"], m))); shh = int(round(lerp(sh, P["sh"], m)))
            hcss = shh * 390.0 / sw
            a_cap = self.ctx.resize_cap(self.ctx.resize_width_at(390))
            a_cap = a_cap.crop((0, 0, a_cap.size[0], int(round(min(a_cap.size[1], hcss * a_cap.size[0] / 390))))).resize((sw, shh), Image.LANCZOS)
            b_cap = self.ctx.page("home", "mobile").view(sw, hcss, 0).resize((sw, shh), Image.LANCZOS)
            mix = Image.blend(a_cap, b_cap, eio(prog(m, 0.3, 0.7)))
            if m < 0.5:
                bfr, (bx, by), br = browser_frame(sw, shh, self.ctx.domain)
                lay = Image.new("RGBA", bfr.size, (0, 0, 0, 0)); lay.paste(mix, (0, by)); lay.alpha_composite(bfr)
                drop_shadow(cv, x, y - by, sw, shh + by, 14, blur=30, opacity=0.5, dy=24)
                over(cv, lay, x, y - by)
                pa = prog(m, 0.2, 0.5)
                if pa > 0:
                    im, (ox, oy) = device("phone", mix, sw, shh)
                    over(cv, im, x - ox, y - oy, alpha=pa)
            else:
                place_device(cv, "phone", mix, at=(x, y))
        self.head(cv, u)

    def cues(self):
        return [("click", self.keys[0][0] - 0.1)] + [("tick", t) for t in self.ticks] + ([("whoosh", self.m0)] if self.morph else [])


@functools.lru_cache(maxsize=2)
def resize_cursor():
    ss, s = 4, 46
    big = Image.new("RGBA", (s * ss, s * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    c = s * ss / 2
    L, hw, sw_ = s * ss * 0.42, s * ss * 0.16, s * ss * 0.06
    pts = [(c - L, c), (c - L + hw * 1.4, c - hw), (c - L + hw * 1.4, c - sw_), (c + L - hw * 1.4, c - sw_),
           (c + L - hw * 1.4, c - hw), (c + L, c), (c + L - hw * 1.4, c + hw), (c + L - hw * 1.4, c + sw_),
           (c - L + hw * 1.4, c + sw_), (c - L + hw * 1.4, c + hw)]
    d.polygon(pts, fill=(255, 255, 255, 255))
    d.line(pts + [pts[0]], fill=(0, 0, 0, 255), width=int(2 * ss))
    return big.resize((s, s), Image.LANCZOS)


# ======================================================================= cards (repeated items: products, courses, services)
@scene("cards")
class Cards(Scene):
    def setup(self):
        slug = self.get("page", "home")
        items = self.get("items")
        if not items:
            grp = self.ctx.pinfo(slug, "desktop")["cards"][self.get("group", 0)]
            items = [it["rect"] for it in grp["items"]]
        items = items[: self.get("max", 10)]
        pg = self.ctx.page(slug, "desktop")
        n = len(items)
        self.grid = n <= 4
        hmax = 1.45 if self.grid else 1.2
        if self.grid:
            # fit whole cards (photo + title) in the space between the headline and the safe bottom
            r = [min(h / w, hmax) for (x, y, w, h) in items]
            rows = [max(r[:2])] + ([max(r[2:4])] if n > 2 else [])
            cw = int(min(440, (880 - 30 * (len(rows) - 1)) / sum(rows)))
        else:
            cw = 330
        self.cards = []
        for (x, y, w, h) in items:
            h = min(h, w * hmax)
            c = pg.crop_css(x, y, w, h)
            self.cards.append(round_img(c.resize((cw, max(10, int(cw * h / w))), Image.LANCZOS), G.corner(16)))
        self.cw = cw
        self.show_page = bool(self.get("show_page", True)) and self.ctx.has_fold(slug, "tablet")
        self.slug = slug
        self.t_cards = 2.0 if self.show_page else 0.25
        if self.grid:
            self.rows = [self.cards[:2], self.cards[2:4]]
        else:
            h = (n + 1) // 2
            self.rows = [self.cards[:h], self.cards[h:]]
        self.row_h = [max([c.size[1] for c in r] or [0]) for r in self.rows]
        # leave room for the chip row under the cards (y 620 + rows + gaps + chips must end above SAFE_BOT)
        rows_n = sum(1 for r in self.rows if r)
        room = SAFE_BOT - 80 - 620 - 30 * rows_n       # chips sit at bottom + 10 and need bottom < SAFE_BOT - 70
        if self.get("chips") and sum(self.row_h) > room:
            k = room / max(1, sum(self.row_h))
            self.cards = [c.resize((max(1, int(c.size[0] * k)), max(1, int(c.size[1] * k))), Image.LANCZOS) for c in self.cards]
            self.cw = int(self.cw * k)
            if self.grid:
                self.rows = [self.cards[:2], self.cards[2:4]]
            else:
                h = (n + 1) // 2
                self.rows = [self.cards[:h], self.cards[h:]]
            self.row_h = [max([c.size[1] for c in r] or [0]) for r in self.rows]

    def draw(self, cv, u):
        D = self.dur
        out = eio(prog(u, D - 0.6, D))
        if self.show_page:
            a_in = eo3(prog(u, 0.0, 0.6))
            back = eio(prog(u, 1.9, 2.5))
            scr = self.ctx.fold_small(self.slug, "tablet", DEV["tablet"]["sw"])
            place_device(cv, "tablet", scr, alpha=a_in * (1 - 0.72 * back) * (1 - out), scale=lerp(1.12, 1.0, a_in) * (1 - 0.1 * back))
            pc = self.get("page_callout")
            if pc:
                tgt = dev_pt("tablet", *pc["at"])
                callout(cv, u, 0.7, 1.85, pc["label"], tgt, place_pill(pc["label"], tgt, box=dev_box("tablet")))
        t0c = self.t_cards
        y = 620
        bottom = y
        for ri, cs in enumerate(self.rows):
            if not cs:
                continue
            dirn = -1 if ri == 0 else 1
            if self.grid:
                x = (W - (len(cs) * self.cw + (len(cs) - 1) * 28)) / 2
                drift = 0
            else:
                x = 40 if ri == 0 else -300
                drift = 115 * (u - t0c) * dirn
            for i, c in enumerate(cs):
                t0 = t0c + ri * 0.15 + i * 0.09
                p = eo3(prog(u, t0, t0 + 0.55))
                if p > 0:
                    a = p * (1 - out)
                    yy = y + 140 * (1 - p) - 120 * out * (1 if ri == 0 else -1)
                    sh_, pad = shadow(c.size[0], c.size[1], G.corner(16), 18, 0.5)
                    over(cv, sh_, x + drift - pad, yy - pad + 14, alpha=a)
                    over(cv, c, x + drift, yy, alpha=a)
                x += self.cw + (28 if self.grid else 24)
            y += self.row_h[ri] + 30
            bottom = y
        chips = self.get("chips")
        if chips and bottom + 10 < SAFE_BOT - 60:
            chip_row(cv, u, t0c + 0.9, chips, -1, max(bottom + 10, 1300), a=1 - out, size=28)
        self.head(cv, u)

    def cues(self):
        n = sum(len(r) for r in self.rows)
        return [("pop", self.t_cards + 0.2 + i * 0.18) for i in range(min(n, 6))]


# ======================================================================= gallery (photo mosaic)
@scene("gallery")
class Gallery(Scene):
    def setup(self):
        slug = self.get("page", "home")
        rects = self.get("images", [])
        n = len(rects)
        if n >= 9:
            self.cols, take, tw = 3, 9, 312
        elif n >= 6:
            self.cols, take, tw = 3, 6, 312
        else:
            self.cols, take, tw = 2, min(4, n), 470
        th = int(tw * 3 / 4)
        pg = self.ctx.page(slug, "desktop")
        self.tiles = []
        for (x, y, w, h) in rects[:take]:
            c = pg.crop_css(x, y, w, h)
            cw, ch = c.size
            tw_ = min(cw, int(ch * 4 / 3)); th_ = int(tw_ * 3 / 4)
            c = c.crop(((cw - tw_) // 2, (ch - th_) // 2, (cw - tw_) // 2 + tw_, (ch - th_) // 2 + th_))
            self.tiles.append(round_img(c.resize((tw, th), Image.LANCZOS), G.corner(14)))
        self.tw, self.th = tw, th
        rng = np.random.default_rng(3)
        self.order = list(rng.permutation(len(self.tiles)))

    def draw(self, cv, u):
        D = self.dur
        out = eio(prog(u, D - 0.55, D))
        z = 1 + 0.06 * prog(u, 0, D)
        rows = (len(self.tiles) + self.cols - 1) // self.cols
        for i, tl in enumerate(self.tiles):
            col, row = i % self.cols, i // self.cols
            cx = 540 + (col - (self.cols - 1) / 2) * (self.tw + 16) * z
            cy = 990 + (row - (rows - 1) / 2) * (self.th + 16) * z
            t0 = 0.1 + self.order.index(i) * 0.08
            p = prog(u, t0, t0 + 0.5)
            if p <= 0:
                continue
            s = (0.6 + 0.4 * spring(p)) * z
            over_c(cv, tl, cx, cy - 120 * out, alpha=min(1, p * 3) * (1 - out), scale=s)
        self.head(cv, u)

    def cues(self):
        return [("pop", 0.1 + i * 0.08) for i in range(len(self.tiles))]


# ======================================================================= pages (montage of inner pages in browser windows)
@scene("pages")
class Pages(Scene):
    def setup(self):
        self.items = self.get("pages", [])
        n = max(1, len(self.items))
        self.seg = (self.dur - 0.5) / n
        self.ent = [0.1 + i * self.seg for i in range(len(self.items))]

    def draw(self, cv, u):
        D = self.dur
        out = eio(prog(u, D - 0.5, D))
        sw, sh = 960, 600
        sx, sy = (W - sw) / 2, 700
        cur = 0
        for i, it in enumerate(self.items):
            e = self.ent[i]
            if u < e:
                break
            cur = i
            nxt = self.ent[i + 1] if i + 1 < len(self.items) else None
            if nxt is not None and u > nxt + 0.9:
                continue
            p = eo3(prog(u, e, e + 0.5))
            r = eio(prog(u, nxt, nxt + 0.5)) if nxt is not None else 0.0
            a = min(1, p * 1.6) * (1 - 0.65 * r) * (1 - out) * (1 - prog(u, (nxt or 99) + 0.6, (nxt or 99) + 0.9))
            dy = 520 * (1 - p) - 80 * r
            place_device(cv, "laptop", self.ctx.fold_small(it["page"], "desktop", sw), alpha=a, dy=dy, scale=1 - 0.08 * r,
                         url=self.ctx.page_url(it["page"]), at=(sx, sy), frame="browser", shadow_op=0.5)
        if self.items:
            lab = self.items[cur].get("label", "")
            e = self.ent[cur]
            q = eo3(prog(u, e + 0.15, e + 0.5))
            if lab:
                over_c(cv, pill(lab, size=32, h=68), 540, 1400 + 20 * (1 - q), alpha=q * (1 - out))
        self.head(cv, u)

    def cues(self):
        return [("swipe", e) for e in self.ent[1:]]


# ======================================================================= form (focus each field, tap submit)
@scene("form")
class Form(Scene):
    enter_dev = exit_dev = "phone"

    def setup(self):
        slug = self.get("page")
        self.slug = slug
        info = self.ctx.pinfo(slug, "mobile")
        form = info["forms"][self.get("form", 0)]
        vis = [f for f in form["fields"] if f["rect"][0] > -50 and f["rect"][2] > 20]   # skip off-screen honeypots
        self.fields = vis[: self.get("max_fields", 5)]
        self.submit = form.get("submit")
        self.pg = self.ctx.page(slug, "mobile")
        self.url = self.ctx.page_url(slug)
        d = DEV["phone"]
        self.k = d["sw"] / d["css_w"]
        maxs = max(0.0, self.pg.css_h - d["view_h"])
        D = self.dur
        self.t_sub = D - 1.0 if self.submit else None
        t_b = (self.t_sub - 0.4) if self.submit else D - 0.6
        n = max(1, len(self.fields))
        seg = (t_b - 0.6) / n
        self.focus = [0.6 + i * seg for i in range(len(self.fields))]
        s0 = clamp(self.fields[0]["rect"][1] - 200, 0, maxs) if self.fields else 0
        keys = [(0.0, s0)]
        cur = s0
        for t, f in zip(self.focus, self.fields):
            fy = f["rect"][1]
            if not (cur + 110 < fy < cur + d["view_h"] - 180):
                tgt = clamp(fy - 300, 0, maxs)
                keys += [(max(keys[-1][0] + 0.05, t - 0.35), cur), (t, tgt)]
                cur = tgt
        if self.submit:
            sy_ = self.submit["rect"][1]
            if not (cur + 110 < sy_ < cur + d["view_h"] - 160):
                tgt = clamp(sy_ - 520, 0, maxs)
                keys += [(max(keys[-1][0] + 0.05, self.t_sub - 0.6), cur), (self.t_sub - 0.15, tgt)]
        self.keys = keys

    def draw(self, cv, u):
        D = self.dur
        a, dy, sc = self.anim(u)
        d = DEV["phone"]
        s = keyframes(u, self.keys)
        scr = self.pg.view(d["sw"], d["view_h"], s).resize((d["sw"], d["sh"]), Image.BILINEAR).convert("RGBA")
        k = self.k
        for i, (tf, f) in enumerate(zip(self.focus, self.fields)):
            tn = self.focus[i + 1] if i + 1 < len(self.focus) else (self.t_sub if self.submit else D)
            if tf <= u:
                x, y, w, h = f["rect"]
                if u < tn:                                   # focus ring on the active field only
                    fa = eo3(prog(u, tf, tf + 0.2))
                    ol = Image.new("RGBA", scr.size, (0, 0, 0, 0))
                    ImageDraw.Draw(ol).rounded_rectangle(((x - 2) * k, (y - s - 2) * k, (x + w + 2) * k, (y + h - s + 2) * k),
                                                         min(12, h / 2) * k, outline=G.ACCENT + (int(255 * fa),), width=4)
                    scr.alpha_composite(ol)
                typed = (self.get("typing") or [None] * 9)[i] if i < len(self.get("typing") or []) else None
                if typed and f["type"] not in ("select", "select-one"):
                    nch = int(len(typed) * prog(u, tf + 0.15, min(tn - 0.1, tf + 0.15 + 0.06 * len(typed))))
                    if u >= tf + 0.15:                       # typing replaces the placeholder: fill with the field's own colour
                        try:
                            fill = scr.getpixel((int((x + w * 0.75) * k), int((y - s + 5) * k)))
                            ImageDraw.Draw(scr).rounded_rectangle(((x + 3) * k, (y - s + 3) * k, (x + w - 3) * k, (y + h - s - 3) * k),
                                                                  max(1, min(12, h / 2) - 3) * k, fill=fill)
                        except (IndexError, ValueError):
                            pass
                    if nch:
                        sz = int(15 * k)
                        ts = text(typed[:nch], "reg", sz, INK)
                        ty = (y - s + 12) * k if h > 70 else (y - s + h / 2) * k - ts.size[1] / 2   # textarea: first line
                        over(scr, ts, (x + 12) * k - int(sz * 0.12) - 2, ty)
        place_device(cv, "phone", self.page_swap(u, scr.convert("RGB")), alpha=a, dy=dy, scale=sc)
        if self.submit:
            sx, sy, sw, shh = self.submit["rect"]
            tap(cv, *dev_pt("phone", sx + sw / 2, sy + shh / 2, s, dy=dy), u, self.t_sub)
        fl = self.get("fields_label")
        if fl and self.fields:
            # the dot follows the focused field (the form scrolls, so field 0 leaves the screen); the pill stays put
            cur = max([i for i, t in enumerate(self.focus) if u >= t] or [0])
            fc, f0 = self.fields[cur]["rect"], self.fields[0]["rect"]
            tgt = dev_pt("phone", fc[0] - 2, fc[1] + fc[3] / 2, s, dy=dy)
            anchor = dev_pt("phone", f0[0] + 8, f0[1] + f0[3] / 2, self.keys[0][1], dy=0)   # fixed pill spot
            callout(cv, u, 0.7, (self.t_sub or D) - 0.6, fl, tgt, self.get("fields_pill") or phone_pill(fl, anchor))
        sl = self.get("submit_label")
        if sl and self.submit:
            sx, sy, sw, shh = self.submit["rect"]
            tgt = dev_pt("phone", sx + sw / 2, sy + shh / 2, s, dy=dy)
            callout(cv, u, self.t_sub - 0.15, D - 0.35, sl, tgt, self.get("submit_pill") or phone_pill(sl, tgt, above=True))
        self.head(cv, u)

    def cues(self):
        c = [("tap", t) for t in self.focus]
        if self.submit:
            c.append(("tap", self.t_sub))
        return c


# ======================================================================= statement (kinetic text only)
@scene("statement")
class Statement(Scene):
    def draw(self, cv, u):
        headline(cv, u, 0.0, self.dur - 0.42, self.get("kicker", ""), self.get("lines", []), y=700, size=110)
        sub = self.get("sub")
        if sub:
            q = eo3(prog(u, 0.6, 1.1)) * (1 - eio(prog(u, self.dur - 0.42, self.dur - 0.1)))
            over_c(cv, fit_text(sub, "semi", 40, 940, G.FG_SUB), 540, 1180 + 20 * (1 - q), alpha=q)


# ======================================================================= end card
@scene("endcard")
class EndCard(Scene):
    def draw(self, cv, u):
        p = prog(u, 0.0, 0.7)
        lc = self.ctx.logo_card()
        if lc is not None:
            ly = 560 + (300 - lc.size[1]) / 2 + 80
            sh_, pad = shadow(lc.size[0], lc.size[1], G.corner(36), 30, 0.55)
            s = 0.85 + 0.15 * spring(p)
            over_c(cv, sh_, 540, ly + 24, alpha=min(1, p * 2), scale=s)
            over_c(cv, lc, 540, ly, alpha=min(1, p * 2), scale=s)
            if 0.8 < u < 1.8:
                kk = prog(u, 0.8, 1.8)
                over_c(cv, glow(360, WHITE, 0.4), lerp(150, 930, eio(kk)), ly, alpha=math.sin(math.pi * kk))
        else:
            over_c(cv, fit_text(self.ctx.site_name, "bold", 90, 960), 540, 660, alpha=min(1, p * 2))
        q = eo3(prog(u, 0.45, 1.0))
        if self.get("kicker"):
            over_c(cv, fit_text(self.get("kicker"), "semi", 40, 940, G.ACCENT2, tracking=0.2), 540, 905 + 30 * (1 - q), alpha=q)
        q2 = eo3(prog(u, 0.6, 1.2))
        if self.get("big"):
            over_c(cv, fit_text(self.get("big"), "bold", 150, 980), 540, 1010 + 40 * (1 - q2), alpha=q2)
        q3 = eo3(prog(u, 1.0, 1.5))
        url_pill(cv, self.get("url", self.ctx.domain), 540, 1190 + 30 * (1 - q3), a=q3, size=40)
        q4 = eo3(prog(u, 1.3, 1.8))
        if self.get("cta"):
            cta = pill(self.get("cta") + "  →", size=40, fg=G.ON_FG, bg=G.ACCENT2, dot=False, h=92, kind="bold")
            pulse = 1 + 0.035 * math.sin(max(0, u - 1.8) * 5.0) * prog(u, 1.8, 2.2)
            sh2, pad2 = shadow(cta.size[0], cta.size[1], G.pill_radius(92), 22, 0.5, color=tuple(int(c * 0.3) for c in G.ACCENT))
            over_c(cv, sh2, 540, 1330 + 14, alpha=q4, scale=pulse)
            over_c(cv, cta, 540, 1330 + 30 * (1 - q4), alpha=q4, scale=pulse)
        q5 = eo3(prog(u, 1.6, 2.1))
        if self.get("contact"):
            over_c(cv, fit_text(self.get("contact"), "semi", 30, 960, G.FG_DIM), 540, 1450 + 20 * (1 - q5), alpha=q5)
