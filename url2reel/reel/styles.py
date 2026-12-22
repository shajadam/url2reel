"""Styles: how the video looks. A style is a named set of the options below; any option can be changed on its own.

storyboard.json:
    "style": {"name": "bold"}
    "style": {"name": "editorial", "align": "center", "transition": "wipe", "font": "fonts/Brand-Bold.ttf"}

Only data and small helpers live here. Colours are worked out in gfx.set_look(), drawing happens in ui.py.
"""
import os, re, shutil

# first value = what "glow" uses
OPTIONS = {
    "background": ("glow", "soft", "solid", "paper", "grid", "mesh"),
    "headline": ("rise", "pop", "slide", "reveal", "type"),
    "highlight": ("color", "marker", "underline"),
    "kicker": ("lines", "tag", "rule", "plain"),
    "case": ("normal", "upper"),
    "align": ("center", "left"),
    "shape": ("round", "soft", "square"),
    "devices": ("dark", "light"),
    "transition": ("cut", "wipe", "bars", "flash", "glitch"),
}
FREE = ("name", "font", "bg", "size")            # keys whose value is not picked from a list
MOODS = ("uplift", "bright", "calm", "deep", "none")

DEFAULT = dict(background="glow", headline="rise", highlight="color", kicker="lines", case="normal", align="center",
               shape="round", devices="dark", transition="cut", font="inter", size=92, mood="uplift", bpm=120)

STYLES = {
    "glow": dict(about="Dark background with a soft brand-coloured glow. The original look."),
    "light": dict(about="White and airy with dark text. Clinics, schools, shops.",
                  background="soft", headline="slide", kicker="tag", devices="light", transition="wipe", mood="bright"),
    "bold": dict(about="Solid brand colour, big capitals, fast bars between scenes. Sales, gyms, food.",
                 background="solid", headline="pop", highlight="marker", kicker="plain", case="upper", shape="square",
                 transition="bars", size=100, bpm=126),
    "editorial": dict(about="Warm paper, serif headlines on the left, calm music. Hotels, architects, studios.",
                      background="paper", headline="reveal", highlight="underline", kicker="rule", align="left", shape="soft",
                      devices="light", font="serif", size=96, mood="calm", bpm=96),
    "tech": dict(about="Black with a moving grid and typed headlines. Software, electronics, agencies.",
                 background="grid", headline="type", kicker="plain", align="left", shape="square", transition="glitch",
                 size=88, mood="deep", bpm=124),
    "gradient": dict(about="Colours that flow across the screen. Apps, events, fashion.",
                     background="mesh", highlight="marker", kicker="tag", transition="flash", mood="bright", bpm=124),
}


def names():
    return ", ".join(STYLES)

def block(sb):
    """The storyboard's style setting as a dict ("bold" and {"name": "bold"} mean the same)."""
    st = sb.get("style") or {}
    return {"name": st} if isinstance(st, str) else dict(st)

def resolve(sb):
    """Storyboard -> every look option, filled in from the style. Stops with a clear message on a typo."""
    st = block(sb)
    name = st.pop("name", "glow")
    if name not in STYLES:
        raise SystemExit(f"unknown style {name!r}. Styles: {names()}")
    look = dict(DEFAULT)
    look.update({k: v for k, v in STYLES[name].items() if k != "about"})
    for k, v in st.items():
        if k in OPTIONS:
            if v not in OPTIONS[k]:
                raise SystemExit(f'style option "{k}" can be {", ".join(OPTIONS[k])}; got {v!r}')
        elif k not in FREE:
            raise SystemExit(f'unknown style option "{k}". Options: {", ".join([*OPTIONS, "font", "bg", "size"])}')
        look[k] = v
    look["name"] = name
    m = sb.get("music") or {}
    mood = m.get("mood", "auto")
    if mood != "auto":
        look["mood"] = mood
    if look["mood"] not in MOODS:
        raise SystemExit(f"unknown music {look['mood']!r}. Music: {', '.join(MOODS)}")
    if m.get("bpm", "auto") != "auto":
        look["bpm"] = m["bpm"]
    elif mood not in ("auto", STYLES[name].get("mood", "uplift")):
        look["bpm"] = 96 if mood == "calm" else 120        # music picked by hand: use its own speed, not the style's
    return look


def parse_color(v):
    """'#c85a32', 'c85a32', '#c53', '200,90,50' or [200, 90, 50] -> (200, 90, 50). None stays None."""
    if v is None or v == "":
        return None
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return tuple(max(0, min(255, int(c))) for c in v)
    s = str(v).strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", s):
        s = "".join(c * 2 for c in s)
    if re.fullmatch(r"[0-9a-fA-F]{6}", s):
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    if re.fullmatch(r"\s*\d+\s*,\s*\d+\s*,\s*\d+\s*", s):
        return tuple(max(0, min(255, int(c))) for c in s.split(","))
    raise SystemExit(f"{v!r} is not a colour. Use a form like #c85a32")

def parse_bg(v):
    """One colour, or two separated by a space or slash (top and bottom) -> [top, bottom] or None."""
    if v is None or v == "":
        return None
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple, str)):
        c = [parse_color(x) for x in v]
    elif isinstance(v, str):
        c = [parse_color(x) for x in re.split(r"[\s/]+", v.strip())]
    else:
        c = [parse_color(v)]
    return c if len(c) == 2 else [c[0], None]


def apply(sb, project, style=None, accent=None, bg=None, font=None, headline=None, transition=None, music=None, copy_font=True):
    """Put command-line choices into a storyboard dict. Returns the list of things changed."""
    changed = []
    st = block(sb)
    if style:
        if style not in STYLES:
            raise SystemExit(f"unknown style {style!r}. Styles: {names()}")
        st = {"name": style, **({"font": st["font"]} if st.get("font") else {})}    # a new style replaces old tweaks, not the brand font
        if sb.get("music") in (None, {"mood": "uplift", "bpm": 120}):               # never chosen by hand: follow the style
            sb["music"] = {"mood": "auto"}
        changed.append(f"style {style}")
    if headline:
        st["headline"] = headline; changed.append(f"headline {headline}")
    if transition:
        st["transition"] = transition; changed.append(f"transition {transition}")
    if bg:
        parse_bg(bg); st["bg"] = bg; changed.append(f"background {bg}")
    if font:
        if font not in ("inter", "serif"):
            src = os.path.abspath(os.path.expanduser(font))
            if not os.path.exists(src):
                raise SystemExit(f"font not found: {font}\nGive a .ttf or .otf file, or one of: inter, serif")
            from PIL import ImageFont
            try:
                ImageFont.truetype(src, 40)
            except OSError:
                raise SystemExit(f"{font} is not a font this tool can read. Use a .ttf or .otf file.")
            if copy_font:                                   # keep the video's folder complete on its own
                d = os.path.join(project, "fonts")
                os.makedirs(d, exist_ok=True)
                dst = os.path.join(d, os.path.basename(src))
                if os.path.abspath(dst) != src:
                    shutil.copyfile(src, dst)
                font = "fonts/" + os.path.basename(src)
            else:
                font = src
        st["font"] = font; changed.append(f"font {os.path.basename(font)}")
    if st:
        sb["style"] = st
    if accent:
        c = parse_color(accent)
        sb["theme"] = {**(sb.get("theme") or {}), "accent": "#%02x%02x%02x" % c}
        changed.append(f"colour {sb['theme']['accent']}")
    if music:
        sb["music"] = {**{k: v for k, v in (sb.get("music") or {}).items() if k != "bpm"}, "mood": music}
        changed.append(f"music {music}")
    if changed:
        resolve(sb)                                         # stop now, not in the middle of a render, if something is wrong
    return changed
