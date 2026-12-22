"""On-screen widgets for the reel: background, headlines, pills, callouts, chip rows, URL pill, keyframes.

All colours are read from gfx at call time (gfx.ACCENT etc.), so set_theme() must run first.
Headline lines starting with '*' are drawn in the light accent colour.
"""
import functools, math
import numpy as np
from PIL import Image, ImageDraw

import gfx as G
from gfx import (W, H, WHITE, INK, prog, lerp, eo3, eio, eback, text, text_w, font, over, over_c,
                 rrect, ring, disc, shadow, glow, lock_icon)

SAFE_TOP, SAFE_BOT = 250, 1520        # Reels / Shorts UI covers the rest
SAFE_RIGHT = 960                       # action buttons on the right in the lower half


# ---------------------------------------------------------------- background
@functools.lru_cache(maxsize=4)
def _bg_base(top, bot, dots):
    y = np.linspace(0, 1, H)[:, None]
    a = np.array(top, np.float32) * (1 - y[..., None]) + np.array(bot, np.float32) * y[..., None]
    a = np.repeat(a, W, axis=1)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = 1 - 0.35 * np.clip(np.hypot((xx - W / 2) / (W * 0.75), (yy - H / 2) / (H * 0.6)) - 0.3, 0, 1)
    im = Image.fromarray(np.clip(a * v[..., None], 0, 255).astype(np.uint8)).convert("RGBA")
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for gy in range(20, H, 44):
        for gx in range(20, W, 44):
            d.ellipse((gx - 1.3, gy - 1.3, gx + 1.3, gy + 1.3), fill=dots + (26,))
    im.alpha_composite(lay)
    return im

def background(t, energy=1.0):
    cv = _bg_base(G.BG_TOP, G.BG_BOT, G.DOTS).copy()
    over_c(cv, glow(1200, G.ACCENT, min(1.0, 0.42 * energy)), 860 + 120 * math.sin(t * 0.35), 520 + 90 * math.cos(t * 0.27))
    over_c(cv, glow(1300, G.GLOW2, 0.38), 180 + 110 * math.cos(t * 0.31), 1500 + 120 * math.sin(t * 0.22))
    return cv


# ---------------------------------------------------------------- text blocks
def _split(line):
    if line.startswith("*"):
        return line[1:], G.ACCENT2
    return line, WHITE

def headline(cv, u, t_in, t_out, kicker, lines, y=258, size=92, instant=False):
    """Kicker + 1-2 line title. Words rise in one by one from t_in; the block lifts out over t_out..t_out+0.35."""
    if u < t_in or u > t_out + 0.4 or (not kicker and not lines):
        return
    out = eio(prog(u, t_out, t_out + 0.35))
    ka = (1.0 if instant else eo3(prog(u, t_in, t_in + 0.45))) * (1 - out)
    if kicker:
        ksz = 30
        while text_w(kicker, "semi", ksz, 0.16) > 900 and ksz > 20:
            ksz -= 2
        ks = text(kicker, "semi", ksz, G.ACCENT2, tracking=0.16)
        kw = ks.size[0]
        over_c(cv, ks, W / 2, y + 18 + 16 * (1 - ka) - 30 * out, alpha=ka)
        rl = int(44 * ka)
        if rl > 2:
            bar = rrect(rl, 3, 1, G.ACCENT + (200,))
            over(cv, bar, W / 2 - kw / 2 - 16 - rl + 10, y + 17 - 30 * out, alpha=ka)
            over(cv, bar, W / 2 + kw / 2 + 6, y + 17 - 30 * out, alpha=ka)
    k = 0
    for li, raw in enumerate(lines or []):
        line, col = _split(raw)
        sz = size
        while text_w(line, "bold", sz) > 980 and sz > 40:
            sz -= 4
        words = line.split(" ")
        space = sz * 0.25
        widths = [text_w(w_, "bold", sz) for w_ in words]
        x = W / 2 - (sum(widths) + space * (len(words) - 1)) / 2
        ly = y + 50 + li * int(sz * 1.08)
        for wi, word in enumerate(words):
            t0 = t_in + 0.1 + k * 0.065
            p = 1.0 if instant else eo3(prog(u, t0, t0 + 0.5))
            spr = text(word, "bold", sz, col)
            pad = int(sz * 0.12) + 2
            over(cv, spr, x - pad, ly - pad + 46 * (1 - p) - 40 * out, alpha=p * (1 - out))
            x += widths[wi] + space
            k += 1

def pill(label, size=30, fg=INK, bg=WHITE, dot=True, h=64, kind="semi", dot_color=None):
    tw = text_w(label, kind, size)
    pw = int(tw + (2 * 28 if not dot else 28 + 28 + 26))
    im = rrect(pw, h, h // 2, bg).copy()
    x = 28
    if dot:
        over_c(im, disc(16, dot_color or G.ACCENT), 28 + 8, h / 2)
        x = 28 + 26
    t = text(label, kind, size, fg)
    pad = int(size * 0.12) + 2
    f = font(kind, size); asc, desc = f.getmetrics()
    over(im, t, x - pad, (h - asc - desc) / 2 - pad + 1)
    return im

def pill_width(label, size=30, dot=True):
    return text_w(label, "semi", size) + (2 * 28 if not dot else 28 + 28 + 26)

def place_pill(label, target, side="auto", box=None):
    """Pick a pill centre near `target` that stays in the safe zone. box = device rect (x0, y0, x1, y1)."""
    pw = pill_width(label)
    tx, ty = target
    if box and side == "auto":
        x0, y0, x1, y1 = box
        side = "above" if ty < (y0 + y1) / 2 and y0 - 75 > 520 else "below"
    if side == "above" and box:
        py = box[1] - 72
    elif side == "below" and box:
        py = min(box[3] + 95, SAFE_BOT - 60)
    else:
        py = ty + 150
    py = max(560, min(SAFE_BOT - 60, py))
    px = max(pw / 2 + 40, min(SAFE_RIGHT - pw / 2 - 10 if py > 1100 else W - pw / 2 - 40, tx + (60 if side in ("above", "below") else 0)))
    return (px, py)

def callout(cv, u, t0, t1, label, target, at):
    """Pulsing target dot + elbow leader + white pill centred at `at`."""
    if u < t0 or u > t1 + 0.35:
        return
    pin = prog(u, t0, t0 + 0.55)
    a = 1 - prog(u, t1, t1 + 0.3)
    tx, ty = target
    px, py = at
    sp = pill(label)
    pw, ph = sp.size
    lp = eo3(prog(u, t0 + 0.1, t0 + 0.45))
    edge = px - pw / 2 if tx < px - pw / 2 else (px + pw / 2 if tx > px + pw / 2 else tx)
    x0b, y0b = int(max(0, min(tx, edge, px) - 6)), int(max(0, min(ty, py) - 6))
    x1b, y1b = int(min(W, max(tx, edge, px) + 6)), int(min(H, max(ty, py) + 6))
    if x1b > x0b and y1b > y0b:
        lay = Image.new("RGBA", (x1b - x0b, y1b - y0b), (0, 0, 0, 0))
        dr = ImageDraw.Draw(lay)
        vy = ty + (py - ty) * min(1, lp * 1.6)
        col = (255, 255, 255, int(220 * a))
        dr.line((tx - x0b, ty - y0b, tx - x0b, vy - y0b), fill=col, width=3)
        if lp > 0.62:
            hx = tx + (edge - tx) * prog(lp, 0.62, 1.0)
            dr.line((tx - x0b, py - y0b, hx - x0b, py - y0b), fill=col, width=3)
        cv.alpha_composite(lay, (x0b, y0b))
    ds = eback(pin) if pin < 1 else 1
    over_c(cv, disc(22, G.ACCENT), tx, ty, alpha=a * min(1, pin * 3), scale=max(0.05, ds))
    over_c(cv, ring(22, 3, WHITE), tx, ty, alpha=a * min(1, pin * 3), scale=max(0.05, ds))
    rp = ((u - t0) % 1.1) / 1.1
    over_c(cv, ring(int(22 + 50 * rp), 3, G.ACCENT2), tx, ty, alpha=a * (1 - rp) * 0.9 * min(1, pin * 2))
    pp = prog(u, t0 + 0.25, t0 + 0.7)
    if pp > 0:
        sh, pad = shadow(pw, ph, ph // 2, 16, 0.45)
        s = 0.6 + 0.4 * eback(pp)
        over_c(cv, sh, px, py + 10, alpha=a * pp, scale=s)
        over_c(cv, sp, px, py, alpha=a * min(1, pp * 2), scale=s)

def chip_row(cv, u, t0, labels, active, y, a=1.0, size=30):
    """Row of chips centred on the canvas; `active` index is lit. Shrinks to fit 1000 px."""
    if a <= 0.01 or not labels:
        return
    while True:
        sprites = []
        for i, lab in enumerate(labels):
            on = (i == active)
            sprites.append(pill(lab, size=size, fg=(WHITE if not on else INK),
                                bg=((255, 255, 255, 38) if not on else G.ACCENT2), dot=False, h=int(size * 1.93)))
        gap = 16
        total = sum(s.size[0] for s in sprites) + gap * (len(sprites) - 1)
        if total <= 1000 or size <= 20:
            break
        size -= 2
    x = W / 2 - total / 2
    for i, s in enumerate(sprites):
        p = eo3(prog(u, t0 + i * 0.08, t0 + i * 0.08 + 0.4))
        over(cv, s, x, y + 30 * (1 - p), alpha=p * a)
        x += s.size[0] + gap

def url_pill(cv, label, cx, cy, a=1.0, size=38):
    if a <= 0.01 or not label:
        return
    while text_w(label, "semi", size) > 820 and size > 22:
        size -= 2
    t = text(label, "semi", size, WHITE)
    lk = lock_icon(int(size * 0.62), tuple(min(255, c + 60) for c in G.ACCENT2))
    h = int(size * 2.0)
    pw = int(text_w(label, "semi", size) + size * 2.6)
    over_c(cv, rrect(pw, h, h // 2, (255, 255, 255, 34)), cx, cy, alpha=a)
    ol = Image.new("RGBA", (pw, h), (0, 0, 0, 0))
    ImageDraw.Draw(ol).rounded_rectangle((0, 0, pw - 1, h - 1), h // 2, outline=G.ACCENT2 + (140,), width=2)
    over_c(cv, ol, cx, cy, alpha=a)
    x0 = cx - pw / 2 + size * 0.9
    over(cv, lk, x0, cy - lk.size[1] / 2 - 2, alpha=a)
    pad = int(size * 0.12) + 2
    f = font("semi", size); asc, desc = f.getmetrics()
    over(cv, t, x0 + size * 0.85 - pad, cy - (asc + desc) / 2 - pad, alpha=a)

def fit_text(label, kind, size, max_w, color=WHITE, tracking=0.0):
    while text_w(label, kind, size, tracking) > max_w and size > 18:
        size -= 2
    return text(label, kind, size, color, tracking)


# ---------------------------------------------------------------- keyframes
def keyframes(t, keys, ease=eio):
    """keys = [(time, value), ...] piecewise eased."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return lerp(v0, v1, ease(prog(t, t0, t1)))
    return keys[-1][1]

def keyvel(t, keys, ease=eio, dt=1 / 30):
    return abs(keyframes(t + dt / 2, keys, ease) - keyframes(t - dt / 2, keys, ease))
