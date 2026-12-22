"""Scene orders: which scenes play, in which order, and how the video opens.

An order only arranges the scenes a site has material for. The words in the scenes are never touched, so an order
can be changed after the storyboard has been edited.
"""

# name used in an order -> how to recognise that scene in a storyboard
NAMES = {
    "hero": lambda s: s["type"] == "hero",
    "menu": lambda s: s["type"] == "nav",
    "tour": lambda s: s["type"] == "scroll" and s.get("device") == "laptop",
    "resize": lambda s: s["type"] == "resize",
    "phone": lambda s: s["type"] == "scroll" and s.get("device", "phone") == "phone",
    "products": lambda s: s["type"] == "cards",
    "pages": lambda s: s["type"] == "pages",
    "photos": lambda s: s["type"] == "gallery",
    "form": lambda s: s["type"] == "form",
}
ALIAS = {"home": "hero", "homepage": "hero", "nav": "menu", "scroll": "tour", "mobile": "phone", "cards": "products",
         "gallery": "photos", "contact": "form"}

OPENINGS = {
    "devices": "laptop, tablet and phone together",
    "phone": "one big phone",
    "products": "a moving wall of the site's products or photos",
    "address": "the web address is typed, then the site appears",
}

ORDERS = {
    "classic": dict(about="Homepage, menus, resizing, phone, products, form.", opening="devices", hit="after-resize",
                    scenes=["hero", "menu", "tour", "resize", "phone", "products", "pages", "photos", "form"]),
    "phone-first": dict(about="Starts on the phone, turns to the desktop halfway.", opening="phone", hit="hero",
                        scenes=["phone", "products", "photos", "hero", "menu", "tour", "pages", "resize", "form"]),
    "products-first": dict(about="Opens on what the site sells, then shows the site.", opening="products", hit="phone",
                           scenes=["hero", "products", "photos", "menu", "tour", "pages", "resize", "phone", "form"]),
    "tour": dict(about="Types the address and walks through page after page.", opening="address", hit="phone",
                 scenes=["hero", "menu", "tour", "pages", "products", "photos", "resize", "phone", "form"]),
    "quick": dict(about="Only the essentials, about 25 seconds.", opening="address", hit="phone", seconds=25.0,
                  scenes=["hero", "phone", "products"], only=True),
}


def key(s):
    return next((n for n, f in NAMES.items() if f(s)), None)

def parse(name):
    """A ready-made order's name, or a list such as "products,hero,phone,form" -> order dict."""
    if name in ORDERS:
        return ORDERS[name]
    parts = [ALIAS.get(p.strip().lower(), p.strip().lower()) for p in name.split(",") if p.strip()]
    bad = [p for p in parts if p not in NAMES]
    if bad or not parts:
        raise SystemExit(f"unknown order {name!r}.\nReady-made orders: {', '.join(ORDERS)}\n"
                         f"Or list scenes yourself, separated by commas: {', '.join(NAMES)}")
    return dict(opening=None, hit="phone", scenes=list(dict.fromkeys(parts)), only=True)

def check_opening(name):
    if name not in OPENINGS:
        raise SystemExit(f"unknown opening {name!r}. Openings: {', '.join(OPENINGS)}")
    return name

def arrange(scenes, order=None, opening=None):
    """Return the scenes in the new order. Scenes an order leaves out stay in the list with "skip": "order", so
    choosing another order later brings them back. Scenes skipped by hand stay skipped."""
    S = list(scenes)
    if order:
        o = parse(order)
        opening = opening or o["opening"]
        rank = {n: i for i, n in enumerate(o["scenes"])}
        first = [s for s in S if s["type"] == "hook"]
        last = [s for s in S if s["type"] == "endcard"]
        groups = []                                         # [rank, scenes]: a scene the order doesn't know stays with the one before it
        for s in S:
            if s in first or s in last:
                continue
            if s.get("skip") == "order":
                s.pop("skip")
            k = key(s)
            if k is None and groups:
                groups[-1][1].append(s)
            else:
                if k is not None and k not in rank and o.get("only"):
                    s["skip"] = s.get("skip") or "order"
                groups.append([rank.get(k, len(rank)), [s]])
        S = first + [s for _, g in sorted(groups, key=lambda x: x[0]) for s in g] + last
        live = [s for s in S if not s.get("skip")]
        for s in S:                                         # one big musical moment on the way, one at the end card
            s.pop("hit", None)
        if last:
            last[-1]["hit"] = True
        for i, s in enumerate(live):
            before = live[i - 1]["type"] if i else ""
            if (o["hit"] == "after-resize" and key(s) == "phone" and before == "resize") or (i > 1 and key(s) == o["hit"]):
                s["hit"] = True
                break
    if opening:
        check_opening(opening)
        for s in S:
            if s["type"] == "hook":
                s["opening"] = opening
                if opening == "devices":
                    s.pop("opening")
                break
    return S
