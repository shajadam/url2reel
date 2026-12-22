# Custom scenes

When a site needs a shot the library lacks (a pricing table zoom, a before/after slider, a map, a video embed, a product configurator), add a scene type for that project instead of editing the tool. Put it in `P/custom_scenes.py`; the engine imports it before building the timeline, so the new `type` can be used in `storyboard.json`.

```python
# P/custom_scenes.py
from scenes import scene, Scene, place_device, dev_pt, DEV, lap_pt, LAP
from ui import headline, callout, chip_row, pill, fit_text, keyframes, place_pill
from gfx import prog, eo3, eio, spring, over_c, text, round_img, W, H
import gfx as G                      # colours: G.FG, G.FG_DIM, G.ACCENT, G.ACCENT2 (read at draw time, after the style is set)
from PIL import Image

@scene("zoom")                        # storyboard: {"type": "zoom", "page": "pricing", "rect": [x, y, w, h], "dur": 4, ...}
class Zoom(Scene):
    enter_dev = exit_dev = None      # or "laptop" / "phone" / "tablet" to join a device hand-off

    def setup(self):                  # runs once per process; load and crop here, not in draw()
        pg = self.ctx.page(self.get("page", "home"), "desktop")
        x, y, w, h = self.get("rect")
        self.card = round_img(pg.crop_css(x, y, w, h).resize((900, int(900 * h / w)), Image.LANCZOS), 24)

    def draw(self, cv, u):            # u = seconds into this scene, 0 .. self.dur
        a, dy, sc = self.anim(u)      # standard rise-in / sink-out (skipped across device hand-offs)
        over_c(cv, self.card, W / 2, 980 + dy, alpha=a, scale=sc * (1 + 0.04 * prog(u, 0, self.dur)))
        self.head(cv, u)              # kicker + lines from the storyboard

    def cues(self):                   # sound effects at local times
        return [("pop", 0.3)]         # whoosh | click | pop | tap | tick | swipe
```

## What a scene can use
- `self.ctx`: the project.
  - `page(slug, dev)` gives a `Page` (full-page capture), with `.view(out_w, view_css_h, scroll_css, blur_px)`, `.crop_css(x, y, w, h)` and `.css_h`.
  - `fold_small(slug, dev, width)`, `img(rel_path)`, `pinfo(slug, dev)` (manifest data), `man` (the whole manifest), `domain`, `page_url(slug)`, `logo_card()`, `slide(i, width)`, `menu_state(i)`, `resize_cap(width)`.
- Geometry: `DEV[kind]` gives each device's screen rect (`sx, sy, sw, sh`) and CSS width. `place_device(cv, kind, screen_img, alpha, dy, scale, url, at=(x, y), frame="browser")` draws one. `dev_pt(kind, x_css, y_css, scroll)` maps a page point to the canvas.
- Widgets: `headline`, `callout(cv, u, t0, t1, label, target_xy, pill_xy)`, `chip_row`, `pill`, `url_pill`, `fit_text`, `keyframes(u, [(t, v), ...])`.
- Easing: `prog(u, a, b)` (0→1 clamp), `eo3`, `eio`, `eback`, `spring`.
- Neighbours: `self.prev` and `self.next` (with `.kind`, `.enter_dev`, `.exit_dev`) and `self.cont_in` / `self.cont_out`. Override `link()` to decide things that depend on them.

## Rules that keep scenes working
- Do the expensive work (crops, resizes) in `setup()` or behind `functools.lru_cache`. `draw()` runs 30 times a second, in several worker processes.
- Derive all timing from `self.dur`, so the timeline can stretch the scene when it snaps a hit to the beat.
- Keep text inside y 250–1520, and x < 960 below the middle of the frame.
- For text and lines on the background use `G.FG` (main text), `G.FG_DIM` (quieter text) and `G.ACCENT2` (highlight), not fixed white. They change with the style, so the scene stays readable on light backgrounds. `G.corner(16)` gives photo corners that match the style.
- Render one still (`url2reel frame`) and look at it before rendering the whole film.
