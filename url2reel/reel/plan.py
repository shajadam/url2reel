"""Draft a storyboard.json from a capture manifest.

Picks the scenes the captures support, places callouts and scroll stops on real elements, and fills the
copy from what the site says about itself (title, headings, CTA, contact links). The copy is a starting
point: rewrite headlines and labels for the site before rendering (see docs/copy.md).

Durations target ~60 s by default; --duration trims or stretches by dropping low-priority scenes.
"""
import json, os, re, sys, urllib.parse
import numpy as np
from PIL import Image

CAP_DIR = None     # set by plan() so image picks can be checked against the captures

def clean_title(title, host):
    t = re.split(r"\s+[|–—\-:·•]\s+", title or "")[0].strip()
    if not t or len(t) > 40:
        t = host.split(".")[0].replace("-", " ").title()
    return t

STOP = {"of", "at", "the", "and", "for", "in", "to", "with", "a", "an", "&", "on", "by", "our", "your"}

def fmt_phone(p):
    """+919048226611 -> +91 90482 26611; +14155550123 -> +1 415 555 0123; anything else as the site wrote it."""
    d = re.sub(r"[^\d+]", "", p)
    if re.fullmatch(r"\+91\d{10}", d):
        return f"+91 {d[3:8]} {d[8:]}"
    if re.fullmatch(r"\+971\d{9}", d):
        return f"+971 {d[4:6]} {d[6:9]} {d[9:]}"
    if re.fullmatch(r"\+1\d{10}", d):
        return f"+1 {d[2:5]} {d[5:8]} {d[8:]}"
    if re.fullmatch(r"0?\d{10}", d) and p.strip() == d:
        return f"{d[:-6]} {d[-6:-3]} {d[-3:]}" if len(d) == 11 else f"{d[:5]} {d[5:]}"
    return p.strip()


def menu_label(m):
    """'Institutions menu' (title-cased if the site shouts in caps). Item counts are not used: mega menus
    mix links, headings and promo text, so a count would often be wrong."""
    name = m["label"].strip()
    if name.isupper():
        name = name.title()
    return short(name + " menu", 30) if len(name) <= 24 else "Drop-down menu"


def short(s, n=26):
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) <= n:
        return s
    words = s[:n + 1].split(" ")[:-1] or [s[:n]]
    while len(words) > 1 and words[-1].lower().strip(",.:;–-") in STOP:
        words.pop()
    return " ".join(words).rstrip(",.:;–-")

def chip_word(s):
    s = re.sub(r"^(our|the|welcome to|explore|discover|meet)\s+", "", (s or "").strip(), flags=re.I)
    return short(s.title() if s.isupper() else s, 20)

def section_heads(info, view_h, margin=0.55):
    """Section titles in page order: not repeated card titles (same y as a sibling), not off-canvas, not in the
    footer, big enough (when font sizes were captured), spaced at least `margin` viewports apart."""
    hs = [h for h in info.get("headings", []) if 3 <= len(h["text"]) <= 70]
    css_w = info.get("css_w", 1440)
    foot = (info.get("footer") or [0, 1e9])[1]
    out = []
    for h in hs:
        x, y, w, hh = h["rect"]
        if x < 0 or x + w > css_w + 2 or y < view_h * 0.5 or y >= foot - 10:
            continue
        twins = [g for g in hs if g is not h and g["tag"] == h["tag"] and abs(g["rect"][1] - y) < 22]
        if twins:
            continue
        out.append(h)
    if out and all(h.get("fs") for h in out):
        top = sorted((h["fs"] for h in out), reverse=True)[:5]
        ref = top[len(top) // 2]
        out = [h for h in out if h["fs"] >= 0.75 * ref]
    out.sort(key=lambda h: h["rect"][1])
    spaced, last = [], -1e9
    for h in out:
        if h["rect"][1] - last >= view_h * margin:
            spaced.append(h); last = h["rect"][1]
    return spaced

def evenly(items, n):
    if len(items) <= n:
        return items
    idx = sorted(set(round(i * (len(items) - 1) / (n - 1)) for i in range(n)))
    return [items[i] for i in idx]

def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()

def mobile_heads(mob, desk_heads):
    """The desktop's section titles, found again on the mobile page by their text."""
    by = {}
    for h in mob.get("headings", []):
        by.setdefault(norm(h["text"]), h)
    out = [by[norm(h["text"])] for h in desk_heads if norm(h["text"]) in by]
    out = [h for h in out if h["rect"][1] > 844 * 0.7]
    return out if len(out) >= 2 else section_heads(mob, 844, margin=0.85)

def label_of(t, n=28):
    return short(re.sub(r"[“”\"'‘’]", "", t or ""), n)

MENU_SECONDS = 2.9        # the phone scroll's menu open + swipe-closed
STOP_SECONDS = 1.9        # per scroll stop: ~0.9 s of travel, ~1 s still with its callout

def phone_stop_budget(dur, menu):
    return max(1, int((dur - (MENU_SECONDS if menu else 0) - 0.4) // STOP_SECONDS))

def best_cards(man):
    best = None
    for slug, pg in man["pages"].items():
        d = pg.get("desktop")
        if not d:
            continue
        for gi, g in enumerate(d.get("cards", [])):
            items = [it for it in g["items"] if 180 <= it["rect"][2] <= 720 and 150 <= it["rect"][3] <= 1100]
            if len(items) < 3:
                continue
            score = len(items) + (1.5 if slug != "home" else 0)
            if not best or score > best[0]:
                best = (score, slug, gi, items)
    return best

def looks_like_photo(slug, rect, man):
    """Reject blank / unloaded / flat crops: real photos have texture."""
    if not CAP_DIR:
        return True
    info = man["pages"][slug]["desktop"]
    try:
        im = Image.open(os.path.join(CAP_DIR, info["tall"]))
    except Exception:
        return True
    k = im.size[0] / info["css_w"]
    x, y, w, h = rect
    c = im.crop((int(x * k), int(y * k), int((x + w) * k), int((y + h) * k))).convert("L").resize((64, 48))
    a = np.asarray(c, np.float32)
    return a.std() > 22 and 18 < a.mean() < 240

def pick_gallery(man, avoid=()):
    cands = []
    for slug, pg in man["pages"].items():
        d = pg.get("desktop")
        if not d:
            continue
        imgs = []
        for im in d.get("images", []):
            x, y, w, h = im["rect"]
            if w < 160 or h < 110 or y < 120 or not (0.6 <= w / h <= 2.3):
                continue
            if any(abs(x - a[0]) < 20 and abs(y - a[1]) < 20 for a in imgs):
                continue
            if any(abs(x - a[0]) < 40 and abs(y - a[1]) < 40 for a in avoid):
                continue
            if not looks_like_photo(slug, (x, y, w, h), man):
                continue
            imgs.append((x, y, w, h))
        score = len(imgs) + (6 if re.search(r"galler|photo|life|campus|portfolio|work", slug) else 0)
        cands.append((score, slug, imgs))
    cands.sort(reverse=True)
    if not cands or len(cands[0][2]) < 4:
        return None
    _, slug, imgs = cands[0]
    k = 9 if len(imgs) >= 9 else (6 if len(imgs) >= 6 else 4)
    step = len(imgs) / k
    return slug, [imgs[int(i * step)] for i in range(k)]

def pick_form(man):
    best = None
    for slug, pg in man["pages"].items():
        m = pg.get("mobile")
        if not m:
            continue
        for fi, f in enumerate(m.get("forms", [])):
            sub = (f.get("submit") or {}).get("text", "")
            # a form scene needs a real submit button; calculators/filters (many buttons, numeric ones) are not forms
            if len(f["fields"]) < 2 or not re.search(r"[A-Za-z]{3}", sub) or f.get("kind") == "widget":
                continue
            score = len(f["fields"]) + (5 if re.search(r"contact|apply|enquir|book|quote|register|admission|reserv", slug + " " + str(pg.get("title", "")), re.I) else 0) + (2 if f.get("submit") else 0)
            if not best or score > best[0]:
                best = (score, slug, fi, f)
    return best

def page_label(man, slug):
    if man["pages"][slug].get("label"):
        return short(man["pages"][slug]["label"], 24)
    t = man["pages"][slug].get("title", "") or slug
    lab = re.split(r"\s+[|–—\-:·•]\s+", t)[0].strip()
    return short(lab if len(lab) > 2 else slug.replace("-", " ").title(), 24)

LOCAL_HOST = re.compile(r"^(localhost|127\.|0\.0\.0\.0|\[::1\]|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)|\.(local|localhost|test)(:|$)|:\d+$")

def plan(man, target=60.0, cap_dir=None, domain=None, order=None, opening=None):
    global CAP_DIR
    CAP_DIR = cap_dir
    host = urllib.parse.urlparse(man["url"]).netloc
    if not domain:
        domain = host[4:] if host.startswith("www.") else host
        if LOCAL_HOST.search(host):
            print(f"WARNING: the site was captured from {host}, which would show in the video's URL bars and end card. "
                  f"Re-run plan with --domain <public domain>, or set \"domain\" in storyboard.json.")
    site = man.get("site", {})
    name = clean_title(site.get("title") or man["pages"]["home"].get("title"), domain)
    home = man["pages"]["home"]
    dsk, mob = home.get("desktop", {}), home.get("mobile", {})
    S = []
    S.append({"type": "hook", "dur": 4.0, "kicker": name.upper()[:34], "lines": ["One site.", "*Every screen."], "prio": 0})

    # hero callouts on the desktop fold
    co = []
    band = man.get("slider_band")
    if len(man.get("slides") or []) >= 2 and band:
        co.append({"label": "Full-width hero slider", "at": [1300, (band[0] + band[1]) / 4]})
    ctas = sorted(dsk.get("ctas") or [], key=lambda c: (not c.get("filled"), -c["rect"][0]))
    for c in ctas[:1]:
        x, y, w, h = c["rect"]
        if y < 200:
            co.append({"label": short(f"{c['text']}, one click away", 34), "at": [x + w / 2, y + h / 2]})
    h1 = [h for h in dsk.get("headings", []) if h["tag"] == "h1" and h["rect"][1] < 800]
    if h1 and len(co) < 3:
        x, y, w, h = h1[0]["rect"]
        co.append({"label": "A clear headline", "at": [x + min(w, 600) / 2, y + h / 2]})
    S.append({"type": "hero", "dur": 6.0, "kicker": "THE HOMEPAGE", "lines": ["A first impression", "*that lands"],
              "callouts": co, "prio": 0})

    menus = [m for m in (man.get("menus") or []) if m]
    if menus:
        want = [{"index": i, "label": menu_label(m)}
                for i, m in enumerate(menus[:3])]
        S.append({"type": "nav", "dur": 3.6, "kicker": "SMART NAVIGATION", "lines": ["Everything,", "*one hover away"],
                  "menus": want, "prio": 4})

    dheads = section_heads(dsk, 900) if dsk else []
    if dsk:
        st = evenly([h for h in dheads if len(h["text"]) <= 40] or dheads, 4)
        if len(st) >= 2:
            S.append({"type": "scroll", "device": "laptop", "page": "home", "dur": 4.0, "kicker": "HOMEPAGE TOUR",
                      "lines": ["Every section,", "*clearly laid out"],
                      "stops": [{"y": max(0, h["rect"][1] - 330), "chip": chip_word(label_of(h["text"]))} for h in st], "prio": 5})

    resize = bool(man.get("resize"))
    if resize:
        S.append({"type": "resize", "dur": 7.6, "kicker": "RESPONSIVE DESIGN", "lines": ["Adapts to", "*every screen"], "prio": 1})

    if mob:
        has_menu = bool(man.get("mobile_menu"))
        n_stops = phone_stop_budget(10.0 if has_menu else 8.0, has_menu)
        st = evenly(mobile_heads(mob, dheads), max(1, n_stops - (1 if mob.get("footer") else 0)))
        stops = [{"y": max(0, h["rect"][1] - 180), "label": label_of(h["text"], 20),
                  "at": [max(8, h["rect"][0] - 4), h["rect"][1] + h["rect"][3] / 2]} for h in st]
        if mob.get("footer"):
            fx, fy, fw, fh = mob["footer"]
            stops.append({"y": mob["page_h"] - 844, "label": "Contact in the footer", "at": [12, max(fy + 60, mob["page_h"] - 600)]})
        S.append({"type": "scroll", "device": "phone", "page": "home", "dur": 10.0 if man.get("mobile_menu") else 8.0,
                  "menu": bool(man.get("mobile_menu")), "menu_label": "Slide-out menu" if man.get("mobile_menu") else None,
                  "kicker": "MOBILE EXPERIENCE", "lines": ["Made for", "*the thumb"], "stops": stops, "hit": resize, "prio": 1})

    cards = best_cards(man)
    if cards:
        _, slug, gi, items = cards
        titles = [it["title"] for it in items[:10]]
        kick = page_label(man, slug)
        if slug == "home":
            top = min(it["rect"][1] for it in items)
            above = [h for h in man["pages"]["home"]["desktop"].get("headings", []) if top - 700 < h["rect"][1] < top]
            kick = label_of(above[-1]["text"], 24) if above else "Highlights"
        S.append({"type": "cards", "page": slug, "group": gi, "items": [it["rect"] for it in items[:10]], "dur": 6.0,
                  "kicker": kick.upper(), "lines": [f"{len(items)} to choose from" if len(items) > 3 else "Everything you need,", "*in one place"],
                  "show_page": slug != "home", "chips": None, "_titles": titles, "prio": 2})

    inner = [s for s in man["pages"] if s != "home" and man["pages"][s].get("desktop")]
    if len(inner) >= 3:
        S.append({"type": "pages", "dur": 5.0, "kicker": "EVERY PAGE", "lines": ["Consistent design,", "*page after page"],
                  "pages": [{"page": s, "label": page_label(man, s)} for s in inner[:4]], "prio": 6})

    avoid = [tuple(r) for r in (S[-1]["items"] if S and S[-1]["type"] == "cards" else [])]
    gal = pick_gallery(man, avoid=[])
    if gal:
        slug, rects = gal
        S.append({"type": "gallery", "page": slug, "images": rects, "dur": 4.0, "kicker": "GALLERY",
                  "lines": ["A closer", "*look"], "prio": 7})

    form = pick_form(man)
    if form:
        _, slug, fi, f = form
        S.append({"type": "form", "page": slug, "form": fi, "dur": 4.5, "kicker": page_label(man, slug).upper(),
                  "lines": ["Get in touch", "*in seconds"], "fields_label": f"Simple {min(5, len([x for x in f['fields'] if x['rect'][0] > -50 and x['rect'][2] > 20]))}-field form",
                  "submit_label": short(f"{((f.get('submit') or {}).get('text') or 'Send').strip().capitalize()} in one tap", 30), "prio": 3})

    phones = site.get("phones") or []
    socials = site.get("socials") or {}
    handle = ""
    if socials.get("instagram"):
        handle = "@" + urllib.parse.urlparse(socials["instagram"]).path.strip("/").split("/")[0]
    contact = "   ·   ".join([x for x in [fmt_phone(phones[0]) if phones else "", handle] if x and x != "@"])
    cta = ((ctas or [{}])[0].get("text") or "Visit the website").strip()
    S.append({"type": "endcard", "dur": 6.0, "kicker": "VISIT TODAY", "big": short(name, 30), "cta": short(cta, 22),
              "contact": contact, "hit": True, "prio": 0})

    # another scene order: arrange first, so the scenes it leads with are the last to be dropped
    parked = []                                   # left out by the order; kept in the file so another order can use them
    if order or opening:
        import orders
        S = orders.arrange(S, order, opening)
        parked = [s for s in S if s.get("skip")]
        S = [s for s in S if not s.get("skip")]
        if order:
            for s in [s for s in S if s["type"] not in ("hook", "endcard")][:3]:
                s["prio"] = min(s["prio"], 2)

    # fit the target length: drop low-priority scenes, then scale
    def total():
        return sum(s["dur"] for s in S)
    while total() > target + 3:
        cand = [s for s in S if s["prio"] >= 3]
        if not cand:
            break
        S.remove(max(cand, key=lambda s: s["prio"]))
    if total() > target + 1:
        k = (target - 10.0) / (total() - 10.0)    # keep hook + end card full length
        for s in S:
            if s["type"] not in ("hook", "endcard"):
                s["dur"] = round(max(2.6, s["dur"] * k), 2)
    S[-1:-1] = parked
    for s in S:
        if s["type"] == "scroll" and s.get("device") == "phone" and s.get("stops"):
            n = phone_stop_budget(s["dur"], s.get("menu"))
            if len(s["stops"]) > n:                       # keep the first stops and the last (footer)
                s["stops"] = s["stops"][:max(0, n - 1)] + s["stops"][-1:]
        s.pop("prio", None)
        for k in [k for k, v in s.items() if v is None]:
            s.pop(k)
    theme = {"accent": site.get("accent")}
    if site.get("dark_bg"):
        c = site["dark_bg"]
        theme["bg"] = [[int(v * 0.72) for v in c], [min(255, int(v * 1.05)) for v in c]]
    return {"site_name": name, "domain": domain, "fps": 30, "style": {"name": "glow"}, "music": {"mood": "auto"},
            "theme": theme, "scenes": S}

def main():
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    target = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    man = json.load(open(os.path.join(d, "captures", "manifest.json"), encoding="utf-8"))
    sb = plan(man, target, os.path.join(d, "captures"))
    p = os.path.join(d, "storyboard.json")
    json.dump(sb, open(p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(p, f"{sum(s['dur'] for s in sb['scenes']):.1f}s:", " · ".join(s["type"] for s in sb["scenes"]))

if __name__ == "__main__":
    main()
