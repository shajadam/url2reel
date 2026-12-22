#!/usr/bin/env python3
"""url2reel: turn a website address into a 1080x1920 promo video (Instagram Reels, YouTube Shorts, TikTok).

Make a video:
    url2reel make https://example.com

Change the words in example-com-reel/storyboard.json, then make the video again:
    url2reel build --project example-com-reel

Change how it looks and in which order it plays (add these to make or build):
    --style bold --order phone-first --accent "#c85a32"
    url2reel styles                         lists every style, order and option
    url2reel styles --project <folder>      also draws your video in every style, side by side

Step by step:
    capture  <url>                screenshots of the site on desktop, tablet and phone
    plan                          draft storyboard.json (scenes, timing, words)
    sheet    [--joins]            contact sheet of the film, without rendering it
    frame    6.2 14 33.5          full-size stills at these seconds
    probe    --scene 4            shows where callouts land on the page
    render                        the picture, without sound
    vo       [--voice NAME]       optional voiceover from the scenes' "vo" lines
    score                         original music and sound effects at -14 LUFS
    mux      [--name my-reel]     joins picture and sound into the final MP4
    check                         tests the finished MP4

--project is the folder for one video. make and capture default to <site>-reel; the others to the current folder.
"""
import argparse, json, os, re, subprocess, sys, time, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "reel"))


def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def proj(a):
    if not a.project:                       # make/capture: a folder named after the site; other steps: the current folder
        if getattr(a, "url", None):
            u = a.url if "://" in a.url else "https://" + a.url
            host = re.sub(r"^www\.", "", urllib.parse.urlparse(u).netloc.lower())
            a.project = re.sub(r"[^a-z0-9]+", "-", host).strip("-") + "-reel"
        else:
            a.project = "."
    return os.path.abspath(os.path.expanduser(a.project))

def need(p, *names):
    """Stop with a useful message when a step runs before the files it needs exist."""
    first = {"captures/manifest.json": "url2reel make <url>", "storyboard.json": "url2reel plan",
             "out/video_only.mp4": "url2reel render", "out/cues.json": "url2reel render", "out/score.wav": "url2reel score"}
    for n in names:
        if not os.path.exists(os.path.join(p, *n.split("/"))):
            raise SystemExit(f"{n} not found in {p}\nRun `{first[n]}` first, or point --project at the video's folder.")

def look_dir(p):
    d = os.path.join(p, "out", "look")
    os.makedirs(d, exist_ok=True)
    return d

def final_path(p, name=None):
    if not name:
        sb = json.load(open(os.path.join(p, "storyboard.json"), encoding="utf-8"))
        name = re.sub(r"[^A-Za-z0-9]+", "-", sb.get("site_name") or sb.get("domain") or "site").strip("-") + "-Reel"
    return os.path.join(p, "out", name + ".mp4")


def choices(a):
    """The style options given on the command line."""
    return {k: getattr(a, k, None) for k in ("style", "accent", "bg", "font", "headline", "transition", "music")}

def tweak(a, p, save=False):
    """A function that puts the command line's style and order choices into a storyboard, or None if there are none."""
    import orders, styles
    c, order, opening = choices(a), getattr(a, "order", None), getattr(a, "opening", None)
    if not (any(c.values()) or order or opening):
        return None
    def fn(sb):
        done = styles.apply(sb, p, copy_font=save, **c)
        if order or opening:
            sb["scenes"] = orders.arrange(sb["scenes"], order, opening)
            done += [f"{n} {v}" for n, v in (("order", order), ("opening", opening)) if v]
        return done
    return fn

def save_choices(a, p):
    """make/build: write the choices into storyboard.json, so every later build uses them too."""
    fn = tweak(a, p, save=True)
    if not fn:
        return
    path = os.path.join(p, "storyboard.json")
    sb = json.load(open(path, encoding="utf-8"))
    done = fn(sb)
    json.dump(sb, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"Saved in storyboard.json: {', '.join(done)}")


# ---------------------------------------------------------------- steps
def do_capture(a):
    p = proj(a)
    cmd = [sys.executable, os.path.join(HERE, "capture.py"), a.url, "--out", os.path.join(p, "captures"), "--max-pages", str(a.max_pages)]
    if a.pages is not None:
        cmd += ["--pages", *a.pages]
    if a.hide:
        cmd += ["--hide", a.hide]
    if a.no_resize:
        cmd += ["--no-resize"]
    if subprocess.run(cmd).returncode != 0:        # capture.py has already said what went wrong
        raise SystemExit(1)

def do_plan(a):
    import plan
    p = proj(a)
    need(p, "captures/manifest.json")
    man = json.load(open(os.path.join(p, "captures", "manifest.json"), encoding="utf-8"))
    import orders
    order, opening = getattr(a, "order", None), getattr(a, "opening", None)
    seconds = a.duration or (orders.parse(order).get("seconds") if order else None) or 60.0
    sb = plan.plan(man, seconds, os.path.join(p, "captures"), getattr(a, "domain", None), order, opening)
    import styles
    styles.apply(sb, p, **choices(a))
    path = os.path.join(p, "storyboard.json")
    if os.path.exists(path) and not a.force:
        path = os.path.join(p, "storyboard.draft.json")
        print("storyboard.json exists; wrote the new plan to storyboard.draft.json (use --force to overwrite)")
    json.dump(sb, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    live = [s for s in sb["scenes"] if not s.get("skip")]
    print(path, f"{sum(s['dur'] for s in live):.1f}s:", " · ".join(s["type"] for s in live))

def do_sheet(a):
    import engine
    p = proj(a)
    need(p, "captures/manifest.json", "storyboard.json")
    P = engine.load(p, quiet=False, tweak=tweak(a, p))
    if a.joins:
        ts = engine.join_times(P)
    else:
        import numpy as np
        ts = [round(float(t), 2) for t in np.arange(0, P.duration, a.step)]
    out = engine.sheet(p, ts, os.path.join(look_dir(p), "joins.png" if a.joins else "sheet.png"))
    print(out, f"({len(ts)} frames, film {P.duration:.2f}s)")
    for s in P.timeline():
        print(f"  {s['start']:6.2f}  {s['dur']:5.2f}  {s['type']:9s} {s['kicker']}")

def do_frame(a):
    import engine
    p = proj(a)
    need(p, "captures/manifest.json", "storyboard.json")
    for f in engine.stills(p, a.times, look_dir(p), tweak(a, p)):
        print(f)

def do_styles(a):
    """List the styles, orders and options. With a video folder: also draw that video in every style."""
    import orders, styles
    print("Styles (--style)")
    for n, st in styles.STYLES.items():
        print(f"  {n:15s} {st['about']}")
    print("\nScene orders (--order)")
    for n, o in orders.ORDERS.items():
        print(f"  {n:15s} {o['about']}")
    print(f"  or your own list  --order products,hero,phone,form   ({', '.join(orders.NAMES)})")
    print("\nOpening shots (--opening)")
    for n, t in orders.OPENINGS.items():
        print(f"  {n:15s} {t[0].upper() + t[1:]}")
    print("\nSingle options, on top of any style")
    print('  --accent "#c85a32"     brand colour')
    print('  --bg "#101820"         background colour; two for a blend: "#101820 #203040"')
    print("  --font Brand-Bold.ttf  headline font: a .ttf or .otf file, or inter, serif")
    print(f"  --headline             {', '.join(styles.OPTIONS['headline'])}")
    print(f"  --transition           {', '.join(styles.OPTIONS['transition'])}")
    print(f"  --music                {', '.join(styles.MOODS)}")
    print("More options for storyboard.json: docs/styles.md")
    p = os.path.abspath(os.path.expanduser(a.project or "."))
    if all(os.path.exists(os.path.join(p, *f.split("/"))) for f in ("captures/manifest.json", "storyboard.json")):
        import engine
        print("\nYour video in every style:", engine.style_sheet(p, os.path.join(look_dir(p), "styles.png")))
    elif a.project:
        need(p, "captures/manifest.json", "storyboard.json")

def do_probe(a):
    """Draw storyboard callout points (or --at points) on the page captures, with a CSS-px grid, so placement
    can be checked and measured before rendering. One tile per scroll stop (exactly what the screen shows at
    that hold) and one per free point."""
    from PIL import Image, ImageDraw
    sys.path.insert(0, os.path.join(HERE, "reel"))
    import gfx
    p = proj(a)
    need(p, "captures/manifest.json", *(["storyboard.json"] if a.scene is not None else []))
    man = json.load(open(os.path.join(p, "captures", "manifest.json"), encoding="utf-8"))
    page, dev, pts, stops = a.page, a.device, [], []
    alias = {"phone": "mobile", "laptop": "desktop"}
    if a.scene is not None:
        sb = json.load(open(os.path.join(p, "storyboard.json"), encoding="utf-8"))
        sc = [x for x in sb["scenes"] if not x.get("skip")][a.scene]
        page = sc.get("page", "home")
        dev = alias.get(sc.get("device"), sc.get("device")) or ("tablet" if sc["type"] == "cards" else "desktop")
        for c in sc.get("callouts", []) + [m for m in sc.get("menus", []) if m.get("at")]:
            pts.append((c["at"], c.get("label", "")))
        if sc.get("page_callout"):
            pts.append((sc["page_callout"]["at"], sc["page_callout"]["label"]))
        stops = sc.get("stops", [])
        print(f"scene {a.scene}: {sc['type']} on {dev}, page {page!r}")
    dev = alias.get(dev, dev)
    for xy in a.at or []:
        pts.append(((xy[0], xy[1]), f"{xy[0]:g},{xy[1]:g}"))
    info = man["pages"][page][dev]
    rel = info.get("tall") or info["fold"]
    img = Image.open(os.path.join(p, "captures", rel)).convert("RGB")
    css_w, vh = info["css_w"], info["view_h"]
    k = img.size[0] / css_w
    tw = int(min(960, css_w * 1.25))
    f = tw / css_w
    font = gfx.font("semi", 15)

    def tile(y0, y1, dots, title):
        y0, y1 = max(0, y0), min(img.size[1] / k, y1)
        t = img.crop((0, int(y0 * k), img.size[0], int(y1 * k))).resize((tw, max(1, int((y1 - y0) * f))), Image.LANCZOS)
        d = ImageDraw.Draw(t, "RGBA")
        for gx in range(0, css_w + 1, 50):
            d.line([(gx * f, 0), (gx * f, t.size[1])], fill=(255, 0, 160, 70 if gx % 100 else 130))
        for gy in range(int(y0 // 50) * 50, int(y1) + 1, 50):
            yy = (gy - y0) * f
            d.line([(0, yy), (tw, yy)], fill=(255, 0, 160, 70 if gy % 100 else 130))
            if gy % 100 == 0:
                d.text((3, yy + 1), str(gy), font=font, fill=(255, 0, 160, 255))
        for gx in range(100, css_w, 100):
            d.text((gx * f + 2, 2), str(gx), font=font, fill=(255, 0, 160, 255))
        for (x, y), lab in dots:
            cx, cy = x * f, (y - y0) * f
            d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=(255, 40, 40, 230), outline=(255, 255, 255, 255), width=2)
            txt = f"{lab}  ({x:g}, {y:g})"
            tl = d.textlength(txt, font=font)
            tx = cx + 13 if cx + 13 + tl < tw - 4 else max(2, cx - 13 - tl)
            d.text((tx, cy - 9), txt, font=font, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0, 255))
        hd = Image.new("RGB", (tw, 28), (20, 20, 26))
        ImageDraw.Draw(hd).text((6, 5), title, font=font, fill=(230, 230, 240))
        out = Image.new("RGB", (tw, t.size[1] + 28)); out.paste(hd, (0, 0)); out.paste(t, (0, 28))
        return out

    tiles = []
    for i, st in enumerate(stops):
        dots = [(st["at"], st.get("label", ""))] if st.get("at") else []
        tiles.append(tile(st["y"], st["y"] + vh, dots, f"stop {i}: screen at y={st['y']:g} (shows {st['y']:g}-{st['y'] + vh:g})"))
    for (x, y), lab in pts:
        tiles.append(tile(y - 300, y + 300, [((x, y), lab)], f"{lab or 'point'} at ({x:g}, {y:g})"))
    if not tiles:
        tiles.append(tile(a.y, a.y + vh, [], f"{page} {dev} from y={a.y:g}"))
    W_ = sum(t.size[0] for t in tiles) + 12 * (len(tiles) - 1)
    sheet = Image.new("RGB", (W_, max(t.size[1] for t in tiles)), (12, 12, 16))
    x = 0
    for t in tiles:
        sheet.paste(t, (x, 0)); x += t.size[0] + 12
    out = os.path.join(look_dir(p), "probe.png")
    sheet.save(out)
    print(out, f"({len(tiles)} tiles; grid every 50 CSS px of the {css_w}px-wide {dev} page)")

def do_render(a):
    import engine
    p = proj(a)
    need(p, "captures/manifest.json", "storyboard.json")
    engine.render_video(p, workers=a.workers)

def need_voice():
    try:
        import edge_tts                     # noqa: F401  (optional dependency)
    except ImportError:
        raise SystemExit('Voiceover needs edge-tts. Install it with: pip install edge-tts\n'
                         'Or take the "vo" lines out of storyboard.json to make the video without a voice.')

def do_vo(a):
    need_voice()
    import vo
    p = proj(a)
    need(p, "out/cues.json")
    vo.make(p, a.voice, a.rate)

def do_score(a):
    import score
    p = proj(a)
    need(p, "out/cues.json")
    score.make(os.path.join(p, "out", "cues.json"), os.path.join(p, "out", "score.wav"))

def do_mux(a):
    p = proj(a)
    need(p, "storyboard.json", "out/video_only.mp4", "out/score.wav")
    out = final_path(p, a.name)
    def join(gain_db=0.0):
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", os.path.join(p, "out", "video_only.mp4"),
                        "-i", os.path.join(p, "out", "score.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                        "-bsf:v", "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1",
                        *(["-af", f"volume={gain_db:.2f}dB"] if gain_db else []),
                        "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", "-shortest", out], check=True)
    join()
    import score
    peak = score.loudness(out)[1]
    if peak > -1.0:                                 # AAC can push peaks up a little: turn the sound down by that much
        join(-1.2 - peak)
    print(out, f"{os.path.getsize(out) / 1e6:.1f} MB")
    return out

def probe(path):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", path], capture_output=True, text=True, encoding="utf-8", errors="replace")
    info = {}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video: (\w+).*?, (\d+)x(\d+).*?, ([\d.]+) fps", r.stderr)
    if m:
        info.update(vcodec=m.group(1), w=int(m.group(2)), h=int(m.group(3)), fps=float(m.group(4)))
    m = re.search(r"Audio: (\w+).*?, (\d+) Hz", r.stderr)
    if m:
        info.update(acodec=m.group(1), sr=int(m.group(2)))
    return info

def do_check(a):
    """Measure the delivered file and pull frames from it (not from the renderer) at every join."""
    import engine, score
    from PIL import Image
    p = proj(a)
    need(p, "captures/manifest.json", "storyboard.json")
    out = final_path(p, a.name) if not a.file else os.path.abspath(a.file)
    if not os.path.exists(out):
        raise SystemExit(f"{out} not found. Run `url2reel build` first, or pass the same --name you used before.")
    P = engine.load(p)
    ok = True
    info = probe(out)
    r = subprocess.run([ffmpeg(), "-v", "error", "-xerror", "-i", out, "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    dec = r.returncode == 0 and not r.stderr.strip()
    print(f"file      {out}")
    print(f"decode    {'OK' if dec else 'FAILED ' + r.stderr[-300:]}")
    ok &= dec
    print(f"format    {info.get('w')}x{info.get('h')} {info.get('vcodec')} {info.get('fps')} fps, audio {info.get('acodec')} {info.get('sr')} Hz")
    ok &= info.get("w") == 1080 and info.get("h") == 1920 and info.get("acodec") == "aac"
    dl = info.get("duration", 0)
    print(f"duration  {dl:.2f}s (timeline {P.duration:.2f}s)")
    ok &= abs(dl - P.duration) < 0.12
    I, tp = score.loudness(out)
    print(f"loudness  {I:.1f} LUFS integrated, true peak {tp:.1f} dBFS (target -14 LUFS, peak <= -1)")
    ok &= -16.5 < I < -12.0 and tp <= -0.8
    ts = engine.join_times(P)
    ims = []
    for t in ts:
        t = min(t, dl - 0.1)
        rr = subprocess.run([ffmpeg(), "-v", "error", "-ss", f"{t:.3f}", "-i", out, "-frames:v", "1", "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], capture_output=True)
        ims.append(Image.frombytes("RGB", (1080, 1920), rr.stdout[:1080 * 1920 * 3]) if len(rr.stdout) >= 1080 * 1920 * 3
                   else Image.new("RGB", (1080, 1920), (255, 0, 0)))
    sheet = engine.make_sheet(ims, ts, os.path.join(look_dir(p), "check.png"))
    print(f"frames    {sheet} ({len(ts)} frames decoded from the delivered file: both sides of every cut)")
    print("RESULT    " + ("PASS" if ok else "CHECK FAILED: see above"))
    return ok

def do_build(a):
    """Storyboard -> finished, checked MP4. Run again after every edit to storyboard.json."""
    p = proj(a)
    need(p, "captures/manifest.json", "storyboard.json")
    if a.cmd == "build" or not getattr(a, "planned", False):
        save_choices(a, p)
    t0 = time.time()
    sb = json.load(open(os.path.join(p, "storyboard.json"), encoding="utf-8"))
    voice = any(s.get("vo") for s in sb["scenes"] if not s.get("skip"))
    if voice:
        need_voice()                                # say so before the render, not after it
    print("== render"); do_render(a)
    if voice:
        print("== voiceover"); do_vo(a)
    print("== score"); do_score(a)
    print("== mux"); out = do_mux(a)
    print("== check"); ok = do_check(a)
    print(f"\nVideo:  {out}  (built in {time.time() - t0:.0f}s)")
    print(f"Words:  {os.path.join(p, 'storyboard.json')}")
    print(f'Edit the words, then run:  url2reel build --project "{p}"')
    return ok

def do_make(a):
    p = proj(a)
    if tweak(a, p):                                 # a typo should show now, not after minutes of screenshots
        import orders, styles
        styles.apply({"scenes": []}, p, copy_font=False, **choices(a))
        if a.order: orders.parse(a.order)
        if a.opening: orders.check_opening(a.opening)
    os.makedirs(p, exist_ok=True)
    if not os.path.exists(os.path.join(p, "captures", "manifest.json")) or a.recapture:
        print("== capture (a few minutes)", flush=True); do_capture(a)
    if not os.path.exists(os.path.join(p, "storyboard.json")):
        print("== plan"); a.force = a.planned = True; do_plan(a)
    return do_build(a)


def main():
    for st in (sys.stdout, sys.stderr):              # Windows consoles default to a legacy code page
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8", errors="replace")
    from url2reel import __version__
    ap = argparse.ArgumentParser(prog="url2reel", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"url2reel {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="command")

    def look_opts(s):
        import styles
        g = s.add_argument_group("style and order", "url2reel styles lists every choice")
        g.add_argument("--style", help="look of the video: " + ", ".join(styles.STYLES))
        g.add_argument("--order", help="ready-made scene order (classic, phone-first, products-first, tour, quick) or your own list, "
                                       "e.g. products,hero,phone,form")
        g.add_argument("--opening", help="first shot: devices, phone, products, address")
        g.add_argument("--accent", help='brand colour, e.g. "#c85a32"')
        g.add_argument("--bg", help='background colour, or two for a blend: "#101820 #203040"')
        g.add_argument("--font", help="headline font: a .ttf or .otf file, or inter, serif")
        g.add_argument("--headline", choices=styles.OPTIONS["headline"], help="how headlines come in")
        g.add_argument("--transition", choices=styles.OPTIONS["transition"], help="how scenes change")
        g.add_argument("--music", choices=styles.MOODS, help="none keeps only the sound effects and the voice")

    def build_opts(s):
        look_opts(s)
        s.add_argument("--workers", type=int, default=None, help="parallel render processes (default: CPU cores - 2)")
        s.add_argument("--voice", default="en-US-AriaNeural", help="edge-tts voice, used when scenes have vo lines")
        s.add_argument("--rate", default="+0%", help="speaking speed, e.g. +10%%")
        s.add_argument("--name", default=None, help="file name of the finished video, without .mp4")
        s.add_argument("--file", default=None, help=argparse.SUPPRESS)

    def add(name, fn, url=False):
        s = sub.add_parser(name)
        if url:
            s.add_argument("url")
        s.add_argument("--project", default=None, help="folder for this video")
        s.set_defaults(fn=fn)
        return s

    for name, fn in (("capture", do_capture), ("make", do_make)):
        s = add(name, fn, url=True)
        s.add_argument("--pages", nargs="*", default=None, help="inner pages to visit, e.g. /about/ /contact/ (default: picked from the menu)")
        s.add_argument("--max-pages", type=int, default=5, help="how many inner pages to pick (default: 5)")
        s.add_argument("--hide", default="", help='CSS selectors to hide, e.g. ".chat-bubble,.promo-bar"')
        s.add_argument("--no-resize", action="store_true", help="skip the responsive-resize shots")
        if name == "make":
            s.add_argument("--duration", type=float, default=None, help="target length in seconds (default: 60; 25 for --order quick)")
            s.add_argument("--domain", default=None, help="address to show in the video, for local or staging sites")
            s.add_argument("--recapture", action="store_true", help="take the screenshots again")
            build_opts(s)
    build_opts(add("build", do_build))
    s = add("plan", do_plan); look_opts(s); s.add_argument("--duration", type=float, default=None); s.add_argument("--force", action="store_true")
    s.add_argument("--domain", default=None, help="domain to show in the video (for local/staging captures)")
    add("styles", do_styles)
    s = add("sheet", do_sheet); look_opts(s); s.add_argument("--step", type=float, default=1.0); s.add_argument("--joins", action="store_true")
    s = add("frame", do_frame); look_opts(s); s.add_argument("times", nargs="+", type=float)
    s = add("probe", do_probe); s.add_argument("--scene", type=int, default=None, help="storyboard scene index (0-based, skipped scenes not counted)")
    s.add_argument("--page", default="home"); s.add_argument("--device", default="mobile")
    s.add_argument("--at", nargs=2, type=float, action="append", help="x y in CSS px (repeatable)")
    s.add_argument("--y", type=float, default=0.0, help="with no points: show the screen from this scroll position")
    s = add("render", do_render); s.add_argument("--workers", type=int, default=None)
    s = add("vo", do_vo); s.add_argument("--voice", default="en-US-AriaNeural"); s.add_argument("--rate", default="+0%")
    add("score", do_score)
    s = add("mux", do_mux); s.add_argument("--name", default=None)
    s = add("check", do_check); s.add_argument("--name", default=None); s.add_argument("--file", default=None)
    a = ap.parse_args()
    r = a.fn(a)
    if a.cmd in ("check", "build", "make") and r is False:
        sys.exit(1)

if __name__ == "__main__":
    main()
