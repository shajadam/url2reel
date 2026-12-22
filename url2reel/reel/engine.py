"""Reel engine: loads a project (captures/manifest.json + storyboard.json), lays out the timeline,
renders frames and writes the sound-cue list the score is built from.

A project folder looks like:
  captures/            from capture.py (manifest.json + PNGs)
  storyboard.json      from plan.py, then edited (copy, order, durations)
  custom_scenes.py     optional: extra @scene types for this site
  out/                 renders, cues.json, final video
"""
import functools, importlib.util, json, math, os, subprocess, sys, time, urllib.parse
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import gfx as G
from gfx import W, H, Page, prog, text, font, glow, over_c, round_img, rrect
import styles
import ui
import scenes as S

PROJ = None   # the loaded Project (one per process)


class Project:
    def __init__(self, d, tweak=None):
        self.dir = os.path.abspath(d)
        self.cap = os.path.join(self.dir, "captures")
        self.out = os.path.join(self.dir, "out")
        self.man = json.load(open(os.path.join(self.cap, "manifest.json"), encoding="utf-8"))
        self.sb = json.load(open(os.path.join(self.dir, "storyboard.json"), encoding="utf-8"))
        self.fps = int(self.sb.get("fps", 30))
        if tweak:                       # preview other choices without saving them
            tweak(self.sb)
        self.look = styles.resolve(self.sb)
        self.bpm = float(self.look["bpm"])
        self.bar0 = float(self.sb.get("music", {}).get("bar0", 1.0))
        th = dict(self.sb.get("theme") or {})
        if not th.get("accent"):
            th["accent"] = (self.man.get("site") or {}).get("accent")
        G.set_look(self.look, th, self.dir)
        host = urllib.parse.urlparse(self.man["url"]).netloc
        self.domain = self.sb.get("domain") or (host[4:] if host.startswith("www.") else host)
        self.site_name = self.sb.get("site_name") or self.domain
        self.slide_px_w = 2880
        custom = os.path.join(self.dir, "custom_scenes.py")
        if os.path.exists(custom):
            spec = importlib.util.spec_from_file_location("custom_scenes", custom)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        self.build()

    # ------------------------------------------------------------------ timeline
    def build(self):
        specs = [dict(s) for s in self.sb["scenes"] if not s.get("skip")]
        bar = 240.0 / self.bpm

        def layout():
            t = 0.0
            for s in specs:
                s["start"] = t
                t += float(s["dur"])
        layout()
        self.notes = []
        for i, s in enumerate(specs):            # big moments land on a downbeat
            if s.get("hit") and i > 0:
                tgt = self.bar0 + round((s["start"] - self.bar0) / bar) * bar
                if float(specs[i - 1]["dur"]) + (tgt - s["start"]) < 1.5:
                    tgt += bar
                was = float(specs[i - 1]["dur"])
                specs[i - 1]["dur"] = was + (tgt - s["start"])
                if abs(tgt - s["start"]) > 0.2 * was:
                    self.notes.append(f"the {s['type']} hit moved the cut by {tgt - s['start']:+.2f}s, so the "
                                      f"{specs[i - 1]['type']} scene before it runs {specs[i - 1]['dur']:.2f}s instead of {was:.2f}s "
                                      f"(bars are {bar:.2f}s at {self.bpm:g} bpm; change durations to land closer to a bar)")
                layout()
        self.scenes = []
        for s in specs:
            cls = S.REGISTRY.get(s["type"])
            if cls is None:
                raise SystemExit(f"unknown scene type {s['type']!r} (known: {', '.join(sorted(S.REGISTRY))})")
            self.scenes.append(cls(s, self))
        for a, b in zip(self.scenes, self.scenes[1:]):
            a.next, b.prev = b, a
        for sc in self.scenes:
            sc.link()
        self.duration = self.scenes[-1].start + self.scenes[-1].dur
        self.cuts = [b.start for a, b in zip(self.scenes, self.scenes[1:]) if not a.cont_out]     # nothing carries over

    def timeline(self):
        return [{"type": s.kind, "start": round(s.start, 3), "dur": round(s.dur, 3), "hit": bool(s.s.get("hit")),
                 "kicker": s.get("kicker", "")} for s in self.scenes]

    # ------------------------------------------------------------------ assets
    def path(self, rel):
        return os.path.join(self.cap, rel)

    @functools.lru_cache(maxsize=64)
    def img(self, rel):
        return Image.open(self.path(rel)).convert("RGB")

    def pinfo(self, slug, dev):
        dev = {"phone": "mobile", "laptop": "desktop"}.get(dev, dev)
        try:
            return self.man["pages"][slug][dev]
        except KeyError:
            raise SystemExit(f"no {dev} capture for page {slug!r}; captured pages: {', '.join(self.man['pages'])}")

    def page_url(self, slug):
        """What a browser bar shows for a page: the storyboard's domain (so a local or staging capture
        still reads as the public site) plus the page's path."""
        u = self.man["pages"].get(slug, {}).get("url", self.man["url"])
        p = urllib.parse.urlparse(u)
        return self.domain + (p.path.rstrip("/") if p.path not in ("", "/") else "")

    def has_fold(self, slug, dev):
        dev = {"phone": "mobile", "laptop": "desktop"}.get(dev, dev)
        return slug in self.man["pages"] and dev in self.man["pages"][slug]

    @functools.lru_cache(maxsize=32)
    def page(self, slug, dev):
        info = self.pinfo(slug, dev)
        return Page(self.path(info["tall"]), info["css_w"])

    @functools.lru_cache(maxsize=32)
    def fold_small(self, slug, dev, w):
        info = self.pinfo(slug, dev)
        im = self.img(info["fold"])
        return im.resize((int(w), int(round(w * im.size[1] / im.size[0]))), Image.LANCZOS)

    @functools.lru_cache(maxsize=16)
    def slide(self, i, sw):
        slides = self.man.get("slides") or []
        im = self.img(slides[i]) if i < len(slides) else self.img(self.pinfo("home", "desktop")["fold"])
        self.slide_px_w = im.size[0]
        return im.resize((sw, int(round(sw * im.size[1] / im.size[0]))), Image.LANCZOS)

    def desk_home(self, sw):
        return self.slide(0, sw)

    @functools.lru_cache(maxsize=8)
    def menu_state(self, idx):
        """Desktop fold (2x) with menu idx open: slide 0 + that capture's header rows and dropdown box."""
        slides = self.man.get("slides") or []
        base = (self.img(slides[0]) if slides else self.img(self.pinfo("home", "desktop")["fold"])).copy()
        if idx is None:
            return base
        m = self.man["menus"][idx]
        im = self.img(m["file"])
        hh = int((m["rect"][1] + m["rect"][3]) * 2 + 24)
        base.paste(im.crop((0, 0, im.size[0], hh)), (0, 0))
        x0, y0, x1, y1 = m["box"]
        box = (max(0, x0 - 30), max(0, y0 - 4), min(im.size[0], x1 + 30), min(im.size[1], y1 + 40))
        base.paste(im.crop(box), box[:2])
        return base

    @functools.lru_cache(maxsize=1)
    def resize_widths(self):
        r = self.man.get("resize") or {}
        return sorted(r.get("widths", []))

    def resize_width_at(self, wc):
        ws = self.resize_widths()
        if not ws:
            raise SystemExit("no resize captures (capture.py was run with --no-resize)")
        cand = [w for w in ws if w <= wc + 0.5]
        return max(cand) if cand else ws[0]

    @functools.lru_cache(maxsize=48)
    def resize_cap(self, w):
        return Image.open(self.path(f"resize/w{w:04d}.png")).convert("RGB")

    @functools.lru_cache(maxsize=4)
    def menu_small(self, sw, sh):
        im = self.img(self.man["mobile_menu"]["file"])
        return im.resize((sw, sh), Image.LANCZOS)

    @functools.lru_cache(maxsize=1)
    def logo_card(self):
        rel = self.sb.get("logo") or self.man.get("logo")
        alpha = None if self.sb.get("logo") else self.path("logo_alpha.png")
        if alpha and os.path.exists(alpha):
            # the logo shot alone on transparency: put it on a card that contrasts with it
            la = Image.open(alpha).convert("RGBA")
            a = np.asarray(la)
            m = a[..., 3] > 128
            lum = float((a[..., :3][m].astype(np.float32) * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1).mean()) if m.any() else 0
            if lum > 165:     # light logo (white strokes for a dark header): brand-dark card
                bgc = styles.parse_color((self.sb.get("theme", {}).get("bg") or [[18, 20, 24]])[0])
                bgc = tuple(max(0, min(255, int(c * 1.6 + 6))) for c in bgc)   # a step lighter than the background
            else:
                bgc = (255, 255, 255)
            lg = Image.new("RGB", la.size, bgc)
            lg.paste(la, (0, 0), la)
        elif not rel or not os.path.exists(self.path(rel)):
            return None
        else:
            lg = Image.open(self.path(rel)).convert("RGB")
            bgc = lg.getpixel((1, 1))
        w = 640
        h = int(lg.size[1] * w / lg.size[0])
        if h > 300:
            h = 300; w = int(lg.size[0] * h / lg.size[1])
        card = Image.new("RGB", (w + 80, h + 60), bgc)
        card.paste(lg.resize((w, h), Image.LANCZOS), (40, 30))
        return round_img(card, G.corner(36))

    # ------------------------------------------------------------------ frames
    def render(self, t):
        end = next((s for s in self.scenes if s.kind == "endcard"), None)
        energy = 1.0
        if end:
            energy += 0.6 * prog(t, end.start, end.start + 1) * (1 - prog(t, self.duration - 2, self.duration))
        cv = ui.background(t, energy)
        for sc in self.scenes:
            if sc.start <= t < sc.start + sc.dur or (sc is self.scenes[-1] and t >= sc.start):
                sc.draw(cv, t - sc.start)
        for sc in self.scenes:
            if sc.s.get("flash", sc.kind == "endcard"):
                k = t - sc.start
                if 0 <= k < 0.25 and self.look["transition"] in ("cut", "glitch"):
                    ui.flash(cv, k)
        near = min((t - c for c in self.cuts), key=abs, default=9.0)
        if abs(near) < ui.T_HALF:
            ui.transition(cv, near)
        im = cv.convert("RGB")
        if self.look["transition"] == "glitch" and abs(near) < ui.GLITCH:
            im = ui.glitch(im, near, int(round(t * self.fps)))
        return im

    # ------------------------------------------------------------------ sound cues
    def cues(self):
        c = {"duration": round(self.duration, 3), "bpm": self.bpm, "bar0": self.bar0, "mood": self.look["mood"],
             "hits": [0.0], "end": None, "whoosh": [], "click": [], "pop": [], "tap": [], "tick": [], "swipe": [], "vo": []}
        for i, sc in enumerate(self.scenes):
            if sc.s.get("hit") and i > 0:
                c["hits"].append(round(sc.start, 3))
            elif i > 0:
                c["whoosh"].append(round(sc.start - 0.05, 3))
            if sc.kind == "endcard":
                c["end"] = round(sc.start, 3)
            for kind, u in sc.cues():
                c.setdefault(kind, []).append(round(sc.start + u, 3))
            if sc.s.get("vo"):
                c["vo"].append({"scene": i, "t": round(sc.start + float(sc.s.get("vo_at", 0.35)), 3), "text": sc.s["vo"]})
        if c["end"] is None:
            c["end"] = round(self.duration - 4.0, 3)
        return c


def load(d, quiet=True, tweak=None):
    global PROJ
    PROJ = Project(d, tweak)
    if not quiet:
        for n in PROJ.notes:
            print("NOTE:", n)
    return PROJ


# ====================================================================== rendering helpers
def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def _init(d):
    load(d)

def _render_range(args):
    i0, i1, path = args
    P = PROJ
    cmd = [ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(P.fps),
           "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-g", str(P.fps * 2),
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(i0, i1):
        p.stdin.write(P.render(i / P.fps).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed on " + path)
    return path

def render_video(d, workers=None, draft=False):
    """Render out/video_only.mp4 (+ cues.json, timeline.json). draft=True renders at 15 fps for a quick look."""
    import multiprocessing as mp
    P = load(d, quiet=False)
    os.makedirs(P.out, exist_ok=True)
    workers = workers or max(2, (os.cpu_count() or 4) - 2)
    n = int(round(P.duration * P.fps))
    seg = os.path.join(P.out, "seg")
    os.makedirs(seg, exist_ok=True)
    k = workers * 2
    bounds = [(n * j // k, n * (j + 1) // k, os.path.join(seg, f"part{j:02d}.mp4")) for j in range(k)]
    t0 = time.time()
    ctx = mp.get_context("spawn")
    with ctx.Pool(workers, initializer=_init, initargs=(d,)) as pool:
        for i, pth in enumerate(pool.imap_unordered(_render_range, bounds)):
            print(f"  segment {i + 1}/{k} done ({time.time() - t0:.0f}s)", flush=True)
    lst = os.path.join(seg, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for _, _, pth in bounds:
            f.write(f"file '{os.path.basename(pth)}'\n")   # relative to list.txt
    vo = os.path.join(P.out, "video_only.mp4")
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vo], check=True)
    for _, _, pth in bounds:
        os.remove(pth)
    os.remove(lst)
    os.rmdir(seg)
    json.dump(P.cues(), open(os.path.join(P.out, "cues.json"), "w", encoding="utf-8"), indent=1)
    json.dump({"duration": P.duration, "fps": P.fps, "scenes": P.timeline()}, open(os.path.join(P.out, "timeline.json"), "w", encoding="utf-8"), indent=1)
    print(f"video_only.mp4: {P.duration:.2f}s, {n} frames in {time.time() - t0:.0f}s")
    return vo

def stills(d, ts, outdir, tweak=None):
    P = load(d, tweak=tweak)
    os.makedirs(outdir, exist_ok=True)
    paths = []
    for t in ts:
        p = os.path.join(outdir, f"f_{float(t):06.2f}.png")
        P.render(float(t)).save(p)
        paths.append(p)
    return paths

def sheet(d, ts, path, cols=6, w=240, label=True):
    P = PROJ if PROJ and PROJ.dir == os.path.abspath(d) else load(d)
    ims = [P.render(float(t)).resize((w, int(w * H / W)), Image.BILINEAR) for t in ts]
    return make_sheet(ims, ts, path, cols, w)

def _style_row(args):
    """Four frames of a video in one style: the opening, the homepage, a phone or product scene, the end card."""
    d, name, w = args
    P = load(d, tweak=lambda sb: styles.apply(sb, d, style=name, copy_font=False))
    want = [("hook",), ("hero", "nav"), ("scroll", "cards", "form"), ("endcard",)]
    ims, used = [], []
    for kinds in want:
        sc = next((s for k in kinds for s in P.scenes if s.kind == k and s not in used and (k != "scroll" or s.dev == "phone")), P.scenes[-1])
        used.append(sc)
        ims.append(P.render(sc.start + sc.dur * 0.55).resize((w, int(w * H / W)), Image.LANCZOS))
    return name, ims

def style_sheet(d, path, w=250):
    """One picture with the video in every style, one style per column."""
    import multiprocessing as mp
    jobs = [(os.path.abspath(d), n, w) for n in styles.STYLES]
    with mp.get_context("spawn").Pool(min(len(jobs), max(2, (os.cpu_count() or 4) - 2))) as pool:
        cols = pool.map(_style_row, jobs, chunksize=1)
    hh = int(w * H / W)
    sh = Image.new("RGB", (len(cols) * (w + 14) + 14, 46 + 4 * (hh + 14)), (255, 255, 255))
    d_ = ImageDraw.Draw(sh)
    for i, (name, ims) in enumerate(cols):
        x = 14 + i * (w + 14)
        d_.text((x + w / 2, 24), name, font=font("semi", 24), fill=(20, 24, 32), anchor="mm")
        for j, im in enumerate(ims):
            sh.paste(im, (x, 46 + j * (hh + 14)))
    sh.save(path)
    return path

def make_sheet(ims, ts, path, cols=6, w=240):
    hh = int(w * H / W)
    rows = (len(ims) + cols - 1) // cols
    sh = Image.new("RGB", (cols * (w + 6), rows * (hh + 30)), (30, 30, 30))
    d = ImageDraw.Draw(sh)
    for i, (t, im) in enumerate(zip(ts, ims)):
        x, y = (i % cols) * (w + 6), (i // cols) * (hh + 30)
        sh.paste(im.resize((w, hh)), (x, y + 26))
        d.text((x + 4, y + 4), f"{float(t):.2f}s", fill=(255, 255, 0), font=font("semi", 20))
    sh.save(path)
    return path

def join_times(P):
    """Times worth looking at: both sides of every cut, the middle of each scene, first and last frame."""
    ts = [0.0]
    for sc in P.scenes:
        ts += [sc.start + 0.15, sc.start + sc.dur * 0.5, sc.start + sc.dur - 0.12]
    ts.append(P.duration - 1.0 / P.fps)
    return sorted(set(round(t, 2) for t in ts if 0 <= t < P.duration))
