"""On-screen widgets for the reel: backgrounds, headlines, transitions, pills, callouts, chip rows, URL pill, keyframes.

All colours and options are read from gfx at call time (gfx.FG, gfx.LOOK ...), so set_look() must run first.
Headline lines starting with '*' are highlighted (colour, marker block or underline, depending on the style).
"""
import functools, math
import numpy as np
from PIL import Image, ImageDraw

import gfx as G
from gfx import (W, H, WHITE, INK, prog, lerp, eo3, eo5, eio, eback, text, text_w, over, over_c,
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

@functools.lru_cache(maxsize=4)
def _plain_base(top, bot, grain=0.0):
    """Two-colour vertical blend, with optional paper grain (a trace of noise also hides banding)."""
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    a = np.array(top, np.float32) * (1 - y) + np.array(bot, np.float32) * y
    n = np.random.default_rng(7).normal(0, max(0.6, grain), (H, W, 1)).astype(np.float32)
    return Image.fromarray(np.clip(a + n, 0, 255).astype(np.uint8)).convert("RGBA")

def _bg_glow(t, energy):
    cv = _bg_base(G.BG_TOP, G.BG_BOT, G.DOTS).copy()
    over_c(cv, glow(1200, G.ACCENT, min(1.0, 0.42 * energy)), 860 + 120 * math.sin(t * 0.35), 520 + 90 * math.cos(t * 0.27))
    over_c(cv, glow(1300, G.GLOW2, 0.38), 180 + 110 * math.cos(t * 0.31), 1500 + 120 * math.sin(t * 0.22))
    return cv

def _bg_soft(t, energy):
    cv = _plain_base(G.BG_TOP, G.BG_BOT).copy()
    over_c(cv, glow(1300, G.ACCENT, min(0.5, 0.24 * energy)), 900 + 120 * math.sin(t * 0.35), 620 + 90 * math.cos(t * 0.27))
    over_c(cv, glow(1300, G.GLOW2, 0.2), 140 + 110 * math.cos(t * 0.31), 1480 + 120 * math.sin(t * 0.22))
    return cv

def _bg_solid(t, energy):
    cv = _plain_base(G.BG_TOP, G.BG_BOT).copy()
    up, down = G.mix(G.BG_TOP, WHITE, 0.09), G.mix(G.BG_BOT, (0, 0, 0), 0.10)
    over_c(cv, disc(1000, up), 960 + 60 * math.sin(t * 0.4), 480 + 70 * math.cos(t * 0.33))
    over_c(cv, ring(900, 130, down), 90 + 70 * math.cos(t * 0.3), 1560 + 60 * math.sin(t * 0.37))
    return cv

def _bg_paper(t, energy):
    cv = _plain_base(G.BG_TOP, G.BG_BOT, 2.4).copy()
    over_c(cv, disc(860, G.ACCENT + (30,)), 800 + 40 * math.sin(t * 0.3), 1080 + 50 * math.cos(t * 0.24))
    return cv

def _bg_grid(t, energy):
    cv = _plain_base(G.BG_TOP, G.BG_BOT).copy()
    hz = 1190                                                      # horizon of the moving floor
    over_c(cv, glow(1500, G.ACCENT, min(0.8, 0.34 * energy)), 540, hz + 40)
    lay = Image.new("RGBA", (W, H - hz), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i in range(-16, 17):
        d.line((540 + i * 46, 0, 540 + i * 330, H - hz), fill=G.ACCENT + (46,), width=2)
    for i in range(14):
        z = (i + 1 - (t * 0.9) % 1.0) / 14.0                       # 0 = at the viewer, 1 = at the horizon
        if z > 0.02:
            y = (H - hz) * (0.1 / (z + 0.1) - 0.0909) / 0.9091
            d.line((0, y, W, y), fill=G.ACCENT + (int(12 + 66 * (1 - z)),), width=2)
    cv.alpha_composite(lay, (0, hz))
    return cv

def _bg_mesh(t, energy):
    gh, gw = 48, 27
    yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
    xx /= gw - 1; yy = yy / (gh - 1) * H / W
    pts = [(0.15 + 0.25 * math.sin(t * 0.5), 0.25 + 0.2 * math.cos(t * 0.4)), (0.9 + 0.2 * math.cos(t * 0.45), 0.5 + 0.3 * math.sin(t * 0.38)),
           (0.2 + 0.3 * math.cos(t * 0.36), 1.25 + 0.25 * math.sin(t * 0.5)), (0.85 + 0.25 * math.sin(t * 0.42), 1.6 + 0.2 * math.cos(t * 0.47))]
    num, den = 0.0, 1e-6
    for (px, py), c in zip(pts, G.MESH):
        w = np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / 0.32)[..., None]
        num = num + w * np.array(c, np.float32); den = den + w
    return Image.fromarray(np.clip(num / den, 0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC).convert("RGBA")

BACKGROUNDS = {"glow": _bg_glow, "soft": _bg_soft, "solid": _bg_solid, "paper": _bg_paper, "grid": _bg_grid, "mesh": _bg_mesh}

def background(t, energy=1.0):
    return BACKGROUNDS[G.LOOK["background"]](t, energy)


# ---------------------------------------------------------------- transitions (only at cuts where no device carries over)
T_HALF = 0.36          # seconds a transition lasts on each side of the cut

def transition(cv, k):
    """k = seconds from the cut (negative = before). The screen is fully covered at k = 0, where the scenes swap."""
    kind = G.LOOK["transition"]
    if kind == "wipe":
        d = ImageDraw.Draw(cv)
        for (a, b), col in (((-0.34, -0.10), G.TRANS2), ((-0.28, -0.05), G.TRANS1)):      # second panel leads in and trails out
            x = lerp(-W - 240, 0, eio(prog(k, a, b))) if k < 0 else lerp(0, W + 240, eio(prog(k, -b, -a)))
            if -W - 239 < x < W + 239:
                d.polygon([(x - 120, 0), (x + W + 120, 0), (x + W, H), (x - 240, H)] if k < 0 else
                          [(x - 0, 0), (x + W + 240, 0), (x + W + 120, H), (x - 120, H)], fill=col + (255,))
    elif kind == "bars":
        d = ImageDraw.Draw(cv)
        n = 5
        for i in range(n):
            col = G.TRANS1 if i % 2 == 0 else G.mix(G.TRANS1, G.TRANS2, 0.10)
            x0, x1 = round(i * W / n), round((i + 1) * W / n)
            if k < 0:
                p = eio(prog(k, -0.34 + i * 0.03, -0.16 + i * 0.03)); y0, y1 = H * (1 - p), H
            else:
                p = eio(prog(k, 0.04 + i * 0.03, 0.22 + i * 0.03)); y0, y1 = 0, H * (1 - p)
            if y1 - y0 >= 1:
                d.rectangle((x0, y0, x1 - 1, y1), fill=col + (255,))
    elif kind == "flash" and 0 <= k < 0.25:
        flash(cv, k)

def flash(cv, k):
    c = tuple(min(255, int(v * 0.3 + 190)) for v in G.ACCENT2)
    cv.alpha_composite(Image.new("RGBA", (W, H), c + (int(120 * (1 - k / 0.25) ** 2),)))

GLITCH = 0.34          # long enough to catch the old headline leaving and the new one arriving

def glitch(im, k, seed):
    """Colour split and torn strips for a few frames around a cut. im = finished RGB frame."""
    rng = np.random.default_rng(seed)
    s = 1 - abs(k) / GLITCH
    if s <= 0 or rng.random() < 0.3:          # flickers: some frames stay clean
        return im
    a = np.asarray(im).copy()
    dx = int(6 + 26 * s)
    a[..., 0] = np.roll(a[..., 0], dx, axis=1)
    a[..., 2] = np.roll(a[..., 2], -dx, axis=1)
    for _ in range(int(4 + 8 * s)):
        y = int(rng.integers(0, H - 40)); h = int(rng.integers(12, 130))
        a[y:y + h] = np.roll(a[y:y + h], int(rng.integers(-160, 160) * s), axis=1)
    return Image.fromarray(a)


# ---------------------------------------------------------------- text blocks
LEFT = 64              # left margin when headlines are left-aligned

def _case(t):
    return t.upper() if G.LOOK["case"] == "upper" else t

def _kicker(cv, u, t_in, out, kicker, y, instant):
    style, left = G.LOOK["kicker"], G.LOOK["align"] == "left"
    ka = (1.0 if instant else eo3(prog(u, t_in, t_in + 0.45))) * (1 - out)
    ksz, tr = (28, 0.12) if style == "tag" else (30, 0.16)
    while text_w(kicker, "semi", ksz, tr) > (860 if style == "tag" else 900) and ksz > 20:
        ksz -= 2
    ks = text(kicker, "semi", ksz, G.ON_FG if style == "tag" else G.ACCENT2, tracking=tr)
    kw = ks.size[0]
    pad = int(ksz * 0.12) + 2
    cy = y + 18 + 16 * (1 - ka) - 30 * out
    if style == "tag":
        tw, th = kw - 2 * pad + 48, 54
        cx = LEFT + tw / 2 if left else W / 2
        over_c(cv, rrect(int(tw), th, G.pill_radius(th), G.ACCENT2), cx, cy - 4, alpha=ka)
        over_c(cv, ks, cx + tr * ksz / 2, cy - 4, alpha=ka)
        return
    rule = 64 if style == "rule" else 0
    cx = LEFT + (rule + 20 if rule else 0) - pad + kw / 2 if left else W / 2 + (rule / 2 + 10 if rule else 0)
    over_c(cv, ks, cx, cy, alpha=ka)
    if rule:
        rl = int(rule * ka)
        if rl > 2:
            over(cv, rrect(rl, 4, 1, G.RULE), cx - kw / 2 + pad - 20 - rule, y + 16 - 30 * out, alpha=ka)
    elif style == "lines":
        rl = int(44 * ka)
        if rl > 2:
            bar = rrect(rl, 3, 1, G.RULE + (200,))
            if not left:
                over(cv, bar, cx - kw / 2 - 16 - rl + 10, y + 17 - 30 * out, alpha=ka)
            over(cv, bar, cx + kw / 2 + 6, y + 17 - 30 * out, alpha=ka)

def headline(cv, u, t_in, t_out, kicker, lines, y=258, size=None, instant=False):
    """Kicker + 1-2 line title. The words come in from t_in (how depends on the style); the block lifts out over
    t_out..t_out+0.35. instant=True has everything on screen from the first frame."""
    if u < t_in or u > t_out + 0.4 or (not kicker and not lines):
        return
    L = G.LOOK
    anim, left, hl = L["headline"], L["align"] == "left", L["highlight"]
    size = size or int(L["size"])
    out = eio(prog(u, t_out, t_out + 0.35))
    if kicker:
        _kicker(cv, u, t_in, out, kicker, y, instant)
    rows = [(_case(raw.lstrip("*")), raw.startswith("*")) for raw in (lines or []) if raw.strip("* ")]
    kind = "bold" if all(G.face("bold", t) == "bold" for t, _ in rows) else "base"
    maxw = 950 if left or hl == "marker" else 980
    laid, k = [], 0
    for li, (line, hot) in enumerate(rows):
        sz = size
        while text_w(line, kind, sz) > maxw and sz > 40:
            sz -= 4
        words = [line] if anim == "type" else line.split(" ")
        space = sz * 0.25
        widths = [text_w(w_, kind, sz) for w_ in words]
        total = sum(widths) + space * (len(words) - 1)
        x = LEFT + (20 if hot and hl == "marker" else 0) if left else W / 2 - total / 2
        laid.append(dict(hot=hot, sz=sz, words=words, space=space, widths=widths, total=total, x=x,
                         y=y + 50 + li * int(sz * (1.18 if hl == "marker" else 1.08)),
                         k0=k, asc=G.metrics(kind, sz)[0], cap=G.cap_h(kind, sz)))
        k += len(words)
    step = {"pop": 0.09, "slide": 0.10}.get(anim, 0.065)

    def start(row, wi, li):
        return t_in + 0.1 + ((li * 0.14) if anim in ("slide", "reveal") else (row["k0"] + wi) * step)

    # highlight shapes go under all the text
    for li, r in enumerate(laid):
        if not r["hot"] or hl == "color":
            continue
        t0 = start(r, 0, li) + (0.0 if hl == "marker" else 0.3)
        p = 1.0 if instant else eo3(prog(u, t0, t0 + 0.35))
        base = r["y"] + r["asc"]
        if hl == "marker":
            drop = 0.13 if L["case"] == "upper" else 0.27
            y0, h = base - r["cap"] - 0.15 * r["sz"], r["cap"] + (0.15 + drop) * r["sz"]
            box, bx, col, rad = int((r["total"] + 44) * p), r["x"] - 22, G.MARK_BG, G.corner(18)
        else:
            y0, h = base + 0.11 * r["sz"], max(6, 0.085 * r["sz"])
            box, bx, col, rad = int(r["total"] * p), r["x"], G.RULE, 2
        if box > 4:
            over(cv, rrect(box, int(h), min(rad, box // 2), col), bx, y0 - 40 * out, alpha=1 - out)

    typed = 10 ** 6
    if anim == "type" and not instant:
        n = sum(len(r["words"][0]) for r in laid)
        typed = int(n * prog(u, t_in + 0.08, t_in + 0.08 + min(1.1, 0.04 * n)))
    for li, r in enumerate(laid):
        sz, x = r["sz"], r["x"]
        pad = int(sz * 0.12) + 2
        col = (G.MARK_FG if hl == "marker" else G.ACCENT2 if hl == "color" else G.FG) if r["hot"] else G.FG
        if anim == "type":
            line = r["words"][0]
            part = line[:max(0, typed)]
            last = 0 <= typed <= len(line) or li == len(laid) - 1
            if part:
                over(cv, text(part, kind, sz, col), x - pad, r["y"] - pad - 40 * out, alpha=1 - out)
            if last and typed >= 0 and (typed < len(line) or int(u * 2.4) % 2 == 0):
                over(cv, rrect(max(6, int(sz * 0.09)), int(r["cap"] * 1.14), 1, G.ACCENT), x + text_w(part, kind, sz) + sz * 0.10,
                     r["y"] + r["asc"] - r["cap"] * 1.07 - 40 * out, alpha=1 - out)
            typed -= len(line)
            if typed <= 0 and not instant:
                break
            continue
        for wi, word in enumerate(r["words"]):
            t0 = start(r, wi, li)
            spr = text(word, kind, sz, col)
            px, py = x - pad, r["y"] - pad
            if instant:
                over(cv, spr, px, py - 40 * out, alpha=1 - out)
            elif anim == "pop":
                p = prog(u, t0, t0 + 0.26)
                if p > 0:
                    over_c(cv, spr, px + spr.size[0] / 2, py + spr.size[1] / 2 - 40 * out, alpha=min(1, p * 2.5) * (1 - out), scale=lerp(1.7, 1.0, eo5(p)))
            elif anim == "slide":
                p = eo3(prog(u, t0, t0 + 0.55))
                over(cv, spr, px + (-150 if li % 2 == 0 else 150) * (1 - p), py - 40 * out, alpha=p * (1 - out))
            elif anim == "reveal":                       # each line rises out of an invisible edge
                p = eo5(prog(u, t0 + wi * 0.04, t0 + wi * 0.04 + 0.7))
                h = int(spr.size[1] * p)
                if h > 1:
                    over(cv, spr.crop((0, 0, spr.size[0], h)), px, py + spr.size[1] - h - 40 * out, alpha=1 - out)
            else:
                p = eo3(prog(u, t0, t0 + 0.5))
                over(cv, spr, px, py + 46 * (1 - p) - 40 * out, alpha=p * (1 - out))
            x += r["widths"][wi] + r["space"]

def pill(label, size=30, fg=None, bg=None, dot=True, h=64, kind="semi", dot_color=None):
    line = G.PILL_LINE if bg is None else None
    fg, bg = fg or G.PILL_FG, bg or G.PILL_BG
    kind = G.face(kind, label)
    tw = text_w(label, kind, size)
    pw = int(tw + (2 * 28 if not dot else 28 + 28 + 26))
    im = rrect(pw, h, G.pill_radius(h), bg).copy()
    if line:
        ImageDraw.Draw(im).rounded_rectangle((1, 1, pw - 2, h - 2), G.pill_radius(h), outline=line + (255,), width=2)
    x = 28
    if dot:
        over_c(im, disc(16, dot_color or G.PILL_DOT), 28 + 8, h / 2)
        x = 28 + 26
    t = text(label, kind, size, fg)
    pad = int(size * 0.12) + 2
    asc, desc = G.metrics(kind, size)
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
        for c, w_ in ([(G.LINE_CASE, 7)] if G.LINE_CASE else []) + [(G.LINE, 3)]:
            col = c + (int(220 * a),)
            dr.line((tx - x0b, ty - y0b, tx - x0b, vy - y0b), fill=col, width=w_)
            if lp > 0.62:
                hx = tx + (edge - tx) * prog(lp, 0.62, 1.0)
                dr.line((tx - x0b, py - y0b, hx - x0b, py - y0b), fill=col, width=w_)
        cv.alpha_composite(lay, (x0b, y0b))
    ds = eback(pin) if pin < 1 else 1
    over_c(cv, disc(22, G.ACCENT), tx, ty, alpha=a * min(1, pin * 3), scale=max(0.05, ds))
    over_c(cv, ring(22, 3, WHITE), tx, ty, alpha=a * min(1, pin * 3), scale=max(0.05, ds))
    rp = ((u - t0) % 1.1) / 1.1
    over_c(cv, ring(int(22 + 50 * rp), 3, G.ACCENT2), tx, ty, alpha=a * (1 - rp) * 0.9 * min(1, pin * 2))
    pp = prog(u, t0 + 0.25, t0 + 0.7)
    if pp > 0:
        sh, pad = shadow(pw, ph, G.pill_radius(ph), 16, 0.45)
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
            sprites.append(pill(lab, size=size, fg=(G.FG if not on else G.ON_FG),
                                bg=(G.CHIP_BG if not on else G.ACCENT2), dot=False, h=int(size * 1.93)))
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
    t = text(label, "semi", size, G.FG)
    lk = lock_icon(int(size * 0.62), tuple(min(255, c + 60) for c in G.ACCENT2) if G.FG == WHITE else G.ACCENT2)
    h = int(size * 2.0)
    pw = int(text_w(label, "semi", size) + size * 2.6)
    over_c(cv, rrect(pw, h, G.pill_radius(h), G.URL_BG), cx, cy, alpha=a)
    ol = Image.new("RGBA", (pw, h), (0, 0, 0, 0))
    ImageDraw.Draw(ol).rounded_rectangle((0, 0, pw - 1, h - 1), G.pill_radius(h), outline=G.ACCENT2 + (140,), width=2)
    over_c(cv, ol, cx, cy, alpha=a)
    x0 = cx - pw / 2 + size * 0.9
    over(cv, lk, x0, cy - lk.size[1] / 2 - 2, alpha=a)
    pad = int(size * 0.12) + 2
    asc, desc = G.metrics("semi", size)
    over(cv, t, x0 + size * 0.85 - pad, cy - (asc + desc) / 2 - pad, alpha=a)

def fit_text(label, kind, size, max_w, color=None, tracking=0.0):
    while text_w(label, kind, size, tracking) > max_w and size > 18:
        size -= 2
    return text(label, kind, size, color or G.FG, tracking)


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

G._CLEAR_TOO += [_bg_base, _plain_base]
