"""Drawing kit for website demo reels: easing, text sprites, rounded shapes, shadows, glows,
device mockups (phone / tablet / laptop / browser window), page views with motion blur, cursor and taps.

Colours come from a theme set at run time (set_theme), derived from the site's accent colour.
"""
import colorsys, functools, math, os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1080, 1920

WHITE = (255, 255, 255)
INK = (14, 22, 34)
# set by set_theme(); defaults are a navy / cyan look
ACCENT = (22, 180, 238)
ACCENT2 = (110, 220, 255)
BG_TOP = (6, 21, 40)
BG_BOT = (8, 30, 58)
DOTS = (120, 190, 255)
GLOW2 = (60, 90, 230)


def _hsv(rgb):
    return colorsys.rgb_to_hsv(*[c / 255 for c in rgb])

def _rgb(h, s, v):
    return tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v))))

def set_theme(accent=None, bg=None, accent2=None):
    """Derive the palette from the brand accent. Greys/blacks fall back to the navy/cyan default."""
    global ACCENT, ACCENT2, BG_TOP, BG_BOT, DOTS, GLOW2
    if accent:
        h, s, v = _hsv(accent)
        if s < 0.25 or v < 0.2:           # no usable hue: keep defaults
            return
        ACCENT = _rgb(h, max(s, 0.6), max(v, 0.82))
        ACCENT2 = tuple(accent2) if accent2 else _rgb(h, s * 0.5, 1.0)
        if 0.05 <= h <= 0.45:
            # orange, gold, yellow, green: darkened at full saturation these turn brown/olive, so use a
            # near-neutral charcoal tinted by the hue, and keep the brand colour for the glow and highlights
            BG_TOP = _rgb(h, 0.30, 0.065)
            BG_BOT = _rgb(h, 0.30, 0.10)
            DOTS = _rgb(h, 0.25, 1.0)
            GLOW2 = _rgb(h - 0.035 if h < 0.2 else h + 0.05, 0.8, 0.62)
        else:
            # blue, cyan, violet, magenta, red darken into rich deep tones
            BG_TOP = _rgb(h + 0.03, min(0.85, s * 0.9), 0.15)
            BG_BOT = _rgb(h + 0.04, min(0.85, s * 0.9), 0.23)
            DOTS = _rgb(h, 0.45, 1.0)
            GLOW2 = _rgb(h + 0.08, 0.7, 0.9)
    if bg:
        BG_TOP, BG_BOT = tuple(bg[0]), tuple(bg[1])

# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x

def prog(t, a, b):
    if b <= a:
        return 1.0 if t >= a else 0.0
    return clamp((t - a) / (b - a))

def lerp(a, b, x):
    return a + (b - a) * x

def eo3(x):  # ease out cubic
    return 1 - (1 - x) ** 3

def eo5(x):
    return 1 - (1 - x) ** 5

def ei3(x):
    return x ** 3

def eio(x):  # ease in-out cubic
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2

def eback(x, s=1.7):
    c3 = s + 1
    return 1 + c3 * (x - 1) ** 3 + s * (x - 1) ** 2

def spring(x, k=7.0, damp=5.5):
    """0->1 with a small overshoot settle."""
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    return 1 - math.exp(-damp * x) * math.cos(k * x)


# ---------------------------------------------------------------- fonts / text
FONTS = {
    "bold": os.path.join(HERE, "fonts", "InterDisplay-Bold.otf"),
    "semi": os.path.join(HERE, "fonts", "InterDisplay-SemiBold.otf"),
    "reg": os.path.join(HERE, "fonts", "Inter-Regular.otf"),
}

@functools.lru_cache(None)
def font(kind, size):
    return ImageFont.truetype(FONTS[kind], size)

@functools.lru_cache(maxsize=1024)
def text(txt, kind="bold", size=60, color=WHITE, tracking=0.0):
    """RGBA sprite of one line. Box height = ascent+descent so baselines line up across sprites."""
    f = font(kind, size)
    asc, desc = f.getmetrics()
    pad = int(size * 0.12) + 2
    if tracking:
        w = sum(f.getlength(ch) for ch in txt) + tracking * size * (len(txt) - 1)
    else:
        w = f.getlength(txt)
    im = Image.new("RGBA", (int(math.ceil(w)) + 2 * pad, asc + desc + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = color if len(color) == 4 else color + (255,)
    if tracking:
        x = pad
        for ch in txt:
            d.text((x, pad), ch, font=f, fill=col)
            x += f.getlength(ch) + tracking * size
    else:
        d.text((pad, pad), txt, font=f, fill=col)
    return im

def text_w(txt, kind, size, tracking=0.0):
    f = font(kind, size)
    if tracking:
        return sum(f.getlength(ch) for ch in txt) + tracking * size * (len(txt) - 1)
    return f.getlength(txt)


# ---------------------------------------------------------------- compositing
def with_alpha(im, a):
    if a >= 0.999:
        return im
    if a <= 0.001:
        return None
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    return im

def over(canvas, sprite, x, y, alpha=1.0):
    """Alpha-composite RGBA sprite onto RGBA canvas at (x, y) (top-left), clipping to bounds."""
    if sprite is None:
        return
    x, y = int(round(x)), int(round(y))
    sw, sh = sprite.size
    cw, ch = canvas.size
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(cw, x + sw), min(ch, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    if alpha < 0.999:
        sprite = with_alpha(sprite, alpha)
        if sprite is None:
            return
    if (x0, y0, x1, y1) != (x, y, x + sw, y + sh):
        sprite = sprite.crop((x0 - x, y0 - y, x1 - x, y1 - y))
    canvas.alpha_composite(sprite, (x0, y0))

def over_c(canvas, sprite, cx, cy, alpha=1.0, scale=1.0):
    """Composite centred at (cx, cy), optionally scaled."""
    if sprite is None:
        return
    if abs(scale - 1.0) > 0.002:
        w = max(1, int(sprite.size[0] * scale)); h = max(1, int(sprite.size[1] * scale))
        sprite = sprite.resize((w, h), Image.BILINEAR)
    over(canvas, sprite, cx - sprite.size[0] / 2, cy - sprite.size[1] / 2, alpha)

def rgba(im):
    return im if im.mode == "RGBA" else im.convert("RGBA")


# ---------------------------------------------------------------- shapes
@functools.lru_cache(maxsize=512)
def rr_mask(w, h, r, ss=3):
    big = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), int(r * ss), fill=255)
    return big.resize((w, h), Image.LANCZOS)

@functools.lru_cache(maxsize=512)
def rrect(w, h, r, color):
    col = color if len(color) == 4 else color + (255,)
    im = Image.new("RGBA", (w, h), col[:3] + (0,))
    m = rr_mask(w, h, r)
    if col[3] < 255:
        m = m.point(lambda v: v * col[3] // 255)
    im.putalpha(m)
    return im

@functools.lru_cache(maxsize=256)
def ring(d, width, color):
    ss = 3
    big = Image.new("L", (d * ss, d * ss), 0)
    ImageDraw.Draw(big).ellipse((0, 0, d * ss - 1, d * ss - 1), outline=255, width=int(width * ss))
    m = big.resize((d, d), Image.LANCZOS)
    im = Image.new("RGBA", (d, d), color[:3] + (0,)); im.putalpha(m)
    return im

@functools.lru_cache(maxsize=256)
def disc(d, color):
    ss = 3
    big = Image.new("L", (d * ss, d * ss), 0)
    ImageDraw.Draw(big).ellipse((0, 0, d * ss - 1, d * ss - 1), fill=255)
    m = big.resize((d, d), Image.LANCZOS)
    col = color if len(color) == 4 else color + (255,)
    if col[3] < 255:
        m = m.point(lambda v: v * col[3] // 255)
    im = Image.new("RGBA", (d, d), col[:3] + (0,)); im.putalpha(m)
    return im

@functools.lru_cache(maxsize=256)
def shadow(w, h, r, blur, opacity, color=(0, 0, 0)):
    pad = int(blur * 2.5)
    m = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(m).rounded_rectangle((pad, pad, pad + w, pad + h), r, fill=int(255 * opacity))
    m = m.filter(ImageFilter.GaussianBlur(blur))
    im = Image.new("RGBA", m.size, color + (0,)); im.putalpha(m)
    return im, pad

@functools.lru_cache(maxsize=64)
def glow(d, color, strength=1.0):
    """Soft radial glow sprite."""
    yy, xx = np.mgrid[0:d, 0:d].astype(np.float32)
    r = np.hypot(xx - d / 2, yy - d / 2) / (d / 2)
    a = np.clip(1 - r, 0, 1) ** 2.2 * 255 * strength
    im = Image.new("RGBA", (d, d), color + (0,))
    im.putalpha(Image.fromarray(a.astype(np.uint8)))
    return im

def round_img(img, r):
    """RGB/RGBA image -> RGBA with rounded corners."""
    im = rgba(img).copy()
    m = rr_mask(im.size[0], im.size[1], r)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), m))
    return im


# ---------------------------------------------------------------- devices
# Each builder returns (overlay RGBA with a transparent screen hole, (sx, sy) screen offset, screen radius).

@functools.lru_cache(maxsize=64)
def phone_frame(sw, sh):
    b = max(8, int(sw * 0.042))
    sr = int(sw * 0.125)
    W_, H_ = sw + 2 * b, sh + 2 * b
    pad = 6
    im = Image.new("RGBA", (W_ + 2 * pad, H_ + 2 * pad), (0, 0, 0, 0))
    ss = 3
    big = Image.new("RGBA", (im.size[0] * ss, im.size[1] * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    # side buttons
    bx = pad * ss
    for (y0, y1, side) in [(0.17, 0.22, 0), (0.25, 0.33, 0), (0.35, 0.43, 0), (0.26, 0.38, 1)]:
        x = bx - 3 * ss if side == 0 else bx + W_ * ss - 1 * ss
        d.rounded_rectangle((x, (pad + H_ * y0) * ss, x + 4 * ss, (pad + H_ * y1) * ss), 2 * ss, fill=(40, 44, 52, 255))
    # body + rim highlight
    d.rounded_rectangle((bx, bx, bx + W_ * ss, bx + H_ * ss), (sr + b) * ss, fill=(58, 63, 72, 255))
    d.rounded_rectangle((bx + 2 * ss, bx + 2 * ss, bx + (W_ - 2) * ss, bx + (H_ - 2) * ss), (sr + b - 2) * ss, fill=(10, 11, 14, 255))
    # screen hole
    d.rounded_rectangle(((pad + b) * ss, (pad + b) * ss, (pad + b + sw) * ss, (pad + b + sh) * ss), sr * ss, fill=(0, 0, 0, 0))
    # dynamic island
    iw, ih = sw * 0.30, sw * 0.085
    ix, iy = pad + b + (sw - iw) / 2, pad + b + sw * 0.03
    d.rounded_rectangle((ix * ss, iy * ss, (ix + iw) * ss, (iy + ih) * ss), ih / 2 * ss, fill=(0, 0, 0, 255))
    im = big.resize(im.size, Image.LANCZOS)
    return im, (pad + b, pad + b), sr

@functools.lru_cache(maxsize=64)
def tablet_frame(sw, sh):
    b = max(10, int(sw * 0.045))
    sr = int(sw * 0.035)
    W_, H_ = sw + 2 * b, sh + 2 * b
    pad = 4
    ss = 3
    big = Image.new("RGBA", ((W_ + 2 * pad) * ss, (H_ + 2 * pad) * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    p = pad * ss
    d.rounded_rectangle((p, p, p + W_ * ss, p + H_ * ss), (sr + b) * ss, fill=(70, 75, 84, 255))
    d.rounded_rectangle((p + 2 * ss, p + 2 * ss, p + (W_ - 2) * ss, p + (H_ - 2) * ss), (sr + b - 2) * ss, fill=(14, 15, 19, 255))
    d.rounded_rectangle(((pad + b) * ss, (pad + b) * ss, (pad + b + sw) * ss, (pad + b + sh) * ss), sr * ss, fill=(0, 0, 0, 0))
    cx, cy = pad + W_ / 2, pad + b / 2
    d.ellipse(((cx - 3) * ss, (cy - 3) * ss, (cx + 3) * ss, (cy + 3) * ss), fill=(40, 46, 60, 255))
    im = big.resize((W_ + 2 * pad, H_ + 2 * pad), Image.LANCZOS)
    return im, (pad + b, pad + b), sr

@functools.lru_cache(maxsize=64)
def laptop_frame(sw, sh):
    bs = max(8, int(sw * 0.022))           # side bezel
    bt = int(bs * 1.35)                     # top bezel
    bb = int(bs * 1.5)                      # bottom bezel
    lid_w, lid_h = sw + 2 * bs, sh + bt + bb
    base_w = int(lid_w * 1.10)
    base_h = max(10, int(sw * 0.026))
    W_ = base_w
    H_ = lid_h + base_h
    ss = 3
    big = Image.new("RGBA", (W_ * ss, H_ * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    lx = (W_ - lid_w) // 2
    r = int(sw * 0.018)
    d.rounded_rectangle((lx * ss, 0, (lx + lid_w) * ss, (lid_h + r) * ss), r * ss, fill=(68, 72, 80, 255))
    d.rounded_rectangle(((lx + 2) * ss, 2 * ss, (lx + lid_w - 2) * ss, (lid_h + r) * ss), (r - 1) * ss, fill=(12, 13, 16, 255))
    # screen hole
    d.rectangle(((lx + bs) * ss, bt * ss, (lx + bs + sw) * ss, (bt + sh) * ss), fill=(0, 0, 0, 0))
    # camera
    cx = lx + lid_w / 2
    d.ellipse(((cx - 2.5) * ss, (bt / 2 - 2.5) * ss, (cx + 2.5) * ss, (bt / 2 + 2.5) * ss), fill=(45, 50, 62, 255))
    # base: aluminium slab with slight gradient
    by = lid_h
    for i in range(base_h * ss):
        k = i / (base_h * ss)
        c = int(lerp(214, 150, k ** 0.8))
        inset = int((k ** 2.2) * 26 * ss)
        d.line(((inset, by * ss + i), (W_ * ss - inset, by * ss + i)), fill=(c, c + 2, c + 6, 255))
    # front notch
    nw = lid_w * 0.16
    d.rounded_rectangle(((W_ - nw) / 2 * ss, by * ss, (W_ + nw) / 2 * ss, (by + base_h * 0.38) * ss), int(base_h * 0.3 * ss), fill=(150, 154, 162, 255))
    im = big.resize((W_, H_), Image.LANCZOS)
    return im, (lx + bs, bt), 0

@functools.lru_cache(maxsize=64)
def browser_frame(sw, sh, url=""):
    bar = 46
    W_, H_ = sw, sh + bar
    r = 14
    ss = 3
    big = Image.new("RGBA", (W_ * ss, H_ * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, W_ * ss - 1, H_ * ss - 1), r * ss, fill=(233, 236, 241, 255))
    d.rectangle((0, bar * ss, W_ * ss, H_ * ss), fill=(0, 0, 0, 0))
    # traffic lights
    for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        x = 18 + i * 20
        d.ellipse(((x - 6) * ss, (bar / 2 - 6) * ss, (x + 6) * ss, (bar / 2 + 6) * ss), fill=c + (255,))
    im = big.resize((W_, H_), Image.LANCZOS)
    # url pill (only when wide enough)
    pw = min(sw - 110, 360)
    if pw > 60 and url:
        pill = rrect(int(pw), 28, 14, (255, 255, 255))
        over(im, pill, 90 + (sw - 110 - pw) / 2, (bar - 28) / 2)
        f = font("semi", 15)
        label = url
        while label and f.getlength(label + "…") > pw - 40:
            label = label[:-1]
        if label != url:
            label = label + "…"
        t = text(label, "semi", 15, (60, 66, 78))
        lock = lock_icon(12, (90, 96, 110))
        tw = t.size[0] + 16
        x0 = 90 + (sw - 110 - pw) / 2 + (pw - tw) / 2
        over(im, lock, x0, bar / 2 - 7)
        over(im, t, x0 + 14, bar / 2 - t.size[1] / 2)
    # outline
    m = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(m).rounded_rectangle((0, 0, W_ - 1, H_ - 1), r, outline=(255, 255, 255, 60), width=1)
    im.alpha_composite(m)
    return im, (0, bar), r

@functools.lru_cache(maxsize=32)
def lock_icon(s, color):
    ss = 4
    big = Image.new("RGBA", (s * ss, int(s * 1.25) * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    col = color + (255,)
    d.rounded_rectangle((0, int(0.45 * s * ss), s * ss - 1, int(1.25 * s * ss) - 1), int(0.18 * s * ss), fill=col)
    d.arc((int(0.18 * s * ss), 0, int(0.82 * s * ss), int(0.9 * s * ss)), 180, 360, fill=col, width=int(0.16 * s * ss))
    d.line((int(0.18 * s * ss) + 2, int(0.45 * s * ss), int(0.18 * s * ss) + 2, int(0.5 * s * ss)), fill=col, width=int(0.16 * s * ss))
    return big.resize((s, int(s * 1.25)), Image.LANCZOS)

def device(kind, screen_rgb, sw, sh, url=""):
    """Compose screen content into a device. Returns (RGBA image, screen offset)."""
    if kind == "phone":
        fr, (sx, sy), sr = phone_frame(sw, sh)
    elif kind == "tablet":
        fr, (sx, sy), sr = tablet_frame(sw, sh)
    elif kind == "laptop":
        fr, (sx, sy), sr = laptop_frame(sw, sh)
    else:
        fr, (sx, sy), sr = browser_frame(sw, sh, url)
    im = Image.new("RGBA", fr.size, (0, 0, 0, 0))
    scr = screen_rgb if screen_rgb.size == (sw, sh) else screen_rgb.resize((sw, sh), Image.BILINEAR)
    if sr:
        im.paste(scr.convert("RGB"), (sx, sy), rr_mask(sw, sh, sr))
    else:
        im.paste(scr.convert("RGB"), (sx, sy))
    im.alpha_composite(fr)
    return im, (sx, sy)

def drop_shadow(canvas, x, y, w, h, r, blur=40, opacity=0.55, dy=30):
    sh, pad = shadow(int(w), int(h), int(r), blur, opacity)
    over(canvas, sh, x - pad, y - pad + dy)


# ---------------------------------------------------------------- pages (big screenshots)
class Page:
    """A screenshot of a page. css_w = layout width in CSS px. Views are cached per output width."""
    def __init__(self, path, css_w):
        self.img = Image.open(path).convert("RGB")
        self.css_w = css_w
        self.k = self.img.size[0] / css_w  # image px per css px
        self._cache = {}

    @property
    def css_h(self):
        return self.img.size[1] / self.k

    def scaled(self, out_w):
        out_w = int(out_w)
        if out_w not in self._cache:
            if len(self._cache) > 6:
                self._cache.pop(next(iter(self._cache)))
            h = int(round(self.img.size[1] * out_w / self.img.size[0]))
            self._cache[out_w] = self.img.resize((out_w, h), Image.LANCZOS)
        return self._cache[out_w]

    def view(self, out_w, view_css_h, scroll_css, blur_px=0):
        """RGB window of the page: out_w px wide, showing view_css_h css px from scroll_css."""
        big = self.scaled(out_w)
        s = out_w / self.css_w
        oh = int(round(view_css_h * s))
        y = int(round(scroll_css * s))
        y = max(0, min(big.size[1] - oh, y))
        v = big.crop((0, y, out_w, y + oh))
        if blur_px >= 2:
            v = vblur(v, int(blur_px))
        return v

    def crop_css(self, x, y, w, h):
        k = self.k
        return self.img.crop((int(x * k), int(y * k), int((x + w) * k), int((y + h) * k)))


def vblur(img, n):
    """Vertical motion blur of length n px (box)."""
    a = np.asarray(img, dtype=np.float32)
    c = np.cumsum(np.pad(a, ((n, n), (0, 0), (0, 0)), mode="edge"), axis=0)
    h = a.shape[0]
    half = n // 2
    out = (c[n + half: n + half + h] - c[n - (n - half): n - (n - half) + h]) / n
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------- pointer + tap
@functools.lru_cache(maxsize=8)
def cursor_sprite(s=44):
    ss = 4
    pts = [(0, 0), (0, 0.78), (0.2, 0.6), (0.34, 0.92), (0.46, 0.87), (0.32, 0.56), (0.58, 0.56)]
    big = Image.new("RGBA", (int(s * 0.7) * ss + 8, s * ss + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    P = [(4 + x * s * ss, 4 + y * s * ss) for x, y in pts]
    d.polygon(P, fill=(255, 255, 255, 255))
    d.line(P + [P[0]], fill=(10, 10, 12, 255), width=int(2.2 * ss), joint="curve")
    im = big.resize((big.size[0] // ss, big.size[1] // ss), Image.LANCZOS)
    sh = im.getchannel("A").filter(ImageFilter.GaussianBlur(3)).point(lambda v: v * 0.45)
    out = Image.new("RGBA", (im.size[0] + 8, im.size[1] + 8), (0, 0, 0, 0))
    shl = Image.new("RGBA", im.size, (0, 0, 0, 0)); shl.putalpha(sh)
    out.alpha_composite(shl, (3, 5)); out.alpha_composite(im, (0, 0))
    return out

def tap(canvas, x, y, t, t0, color=WHITE):
    """Finger tap: a dot that presses and a ring that expands."""
    k = t - t0
    if k < -0.25 or k > 0.7:
        return
    if k < 0:   # approach: dot fades in
        a = prog(k, -0.25, 0)
        over_c(canvas, disc(54, color + (110,)), x, y, alpha=a)
        return
    p = prog(k, 0, 0.6)
    over_c(canvas, disc(54, color + (150,)), x, y, alpha=1 - prog(k, 0.15, 0.45), scale=1 - 0.2 * prog(k, 0, 0.1))
    d = int(54 + 120 * eo3(p))
    over_c(canvas, ring(d, 4, color), x, y, alpha=(1 - p) * 0.9)
