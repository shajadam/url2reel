# storyboard.json reference

`plan` writes it; you edit it; `render` reads it. Scenes play back to back in list order.

## Contents
- Top-level fields
- Timing rules (hits, device hand-offs)
- Coordinates
- Scene types: hook, hero, nav, scroll, resize, cards, gallery, pages, form, statement, endcard
- Voiceover fields
- Recipes

## Top-level fields

```json
{
  "site_name": "Hillcrest Health College",       // used when there is no logo
  "domain": "hillcrest.example",             // URL pill + browser bar
  "fps": 30,
  "style": {"name": "glow"},                      // the look: see styles.md
  "music": {"mood": "auto"},                      // auto follows the style, or: uplift | bright | calm | deep | none, with "bpm": 120
  "theme": {"accent": "#0eadee"},                 // brand colour, as "#rrggbb" or [r, g, b]; background, glows and highlights derive from it
                                                  // optional: "accent2": [r,g,b] (light highlight), "bg": [[top],[bottom]]
  "logo": "logo.png",                             // optional override, path inside captures/
  "scenes": [ ... ]
}
```
`accent` comes from the site's filled buttons (they count far more than text colours). `bg` is set when the site has a big dark brand band, such as a green header or footer; otherwise the background is derived from the accent. Orange, gold and green accents get a near-black tinted background, because darkened yellow reads as olive. If the brand colour is grey or black, the default navy/cyan look stays. Set `theme.accent` / `theme.bg` yourself if you know the brand better than the capture does.

## Timing rules

- `dur` is in seconds. Every animation inside a scene scales with its own duration: entries in the first ~0.5 s, exits in the last ~0.45 s, and the headline leaves at `dur − 0.42`.
- `"hit": true` puts a scene's start on a musical downbeat (bars at 1 s + n × 240/bpm). The previous scene stretches or shrinks to make room. A hit gets an impact, a snare roll and a riser into it, and the score's breakdown runs before the first hit. Use hits for at most 2–3 big moments: by default the jump to the phone after `resize`, and the `endcard`.
- **Device hand-off:** when one scene ends on a device and the next starts on the same one, neither animates it. The device stays put across the cut. This applies to laptop → laptop (hook → hero → nav → laptop scroll → resize) and phone → phone (resize morph → phone scroll → form). Keep these runs together; they are what makes the reel feel like one continuous shot.
- `resize` morphs its window into a phone only when the next scene starts on a phone (`scroll` with `device: phone`, or `form`).
- When the device carries over but the page changes (phone scroll of `home` → phone scroll or `form` on `contact`), the new page slides in over the old one, like tapping a link.
- Each scene draws only during its own time. Cuts are hard, with a whoosh, unless a device hands off.
- Typical lengths: hook 3.5–4 · hero 5–6 · nav 3.2–4 · laptop scroll 3.5–4.5 · resize 7–7.6 · phone scroll 7–10 · cards 5–6 · pages 4–5 · gallery 3.5–4 · form 4–4.5 · statement 2.5–3.5 · endcard 5–6.

## Coordinates

- Callout `at` and scroll `y` are **CSS pixels of the captured page** at that device's width: desktop 1440, tablet 820, mobile 390. `y` is from the top of the full page.
- Heading, image, card and form rects in `captures/manifest.json` use the same system: `pages.<slug>.<desktop|tablet|mobile>.headings[].rect = [x, y, w, h]`.
- Tall captures are 2 px per CSS px (`captures/home/desktop_tall.png` etc.). Fold captures are 2× for desktop and tablet, 3× for mobile.
- `pill: [x, y]` (canvas px, 1080 × 1920) overrides where a callout's label sits. Keep text inside y 250–1520 and x < 960 in the lower half, where Reels and Shorts draw their own buttons and captions.

## Common fields (every scene)
| field | meaning |
|---|---|
| `type` | scene type (below) |
| `dur` | seconds |
| `kicker` | small spaced caps line above the headline (≤ 30 chars reads best) |
| `lines` | 1–2 headline lines; prefix `*` to draw a line in the accent colour (`"*every screen"`) |
| `hit` | snap the start to a downbeat (see above) |
| `skip` | `true` leaves the scene out without deleting it (`"order"` = left out by `--order`, see styles.md) |
| `vo`, `vo_at` | voiceover line and its offset (default 0.35 s) |

## Scene types

### hook: the first frame
`opening` picks the shot: `devices` (default, described below), `phone`, `products` or `address`. See styles.md.

A laptop, tablet and phone show the home page, and the headline is on screen from frame 0 (no fade-in: the first frame has to stop the thumb). The URL pill sits at the bottom. If the next scene starts on a laptop, the camera pushes into the laptop.
Fields: `kicker`, `lines`.

### hero: desktop home with slider and callouts
Cycles the captured slider states (push transition inside the slider band) and ends back on slide 0.
`callouts: [{"label": "...", "at": [x, y], "pill": [x, y]?}]`: the callouts share the scene's time evenly. Three is the most that reads in 6 s.

### nav: header zoom with menu hovers
The camera zooms 1.8× on the header (`zoom`), and a cursor opens each dropdown in turn.
`menus: [{"index": i, "label": "4 colleges, one campus", "at": [x, y]?}]`: `index` into `manifest.menus` (each has `label`, `items`, `box`, `hover`). Two or three menus. Each label gets a callout whose dot sits inside the bottom of its dropdown; `at` (desktop CSS px) moves the dot. The planner's label is just "<Menu> menu", because a mega menu's `items` mix links, headings and promo text and the count is not a page count. `focus: [x, y]` (desktop CSS px) overrides where the zoom centres.

### scroll: scroll a page on any device
`device`: `laptop` | `tablet` | `phone` · `page`: a slug from `manifest.pages` (default `home`)
`stops: [{"y": css_scroll, "chip": "Programs"?, "label": "callout text"?, "at": [x, y]?, "pill": [x, y]?}]`: the scroll eases from stop to stop with motion blur, holding at each one. `chip`s form a row under a laptop or tablet that lights up as each stop arrives. `label` + `at` show a callout during the hold (`at` is a page point; it moves with the scroll).
Phone only: `menu: true` opens the captured mobile menu first (a tap on the hamburger, then a swipe to close; adds about 2.5 s) and `menu_label` adds a callout to it.
`end_top`: scroll back to the top at the end. It's automatic when the next scene is `resize`, so the window starts at the top.
Set `y` to put the thing you're showing in the upper third: about `heading_y − 330` on a laptop and `heading_y − 180` on a phone. Check with `url2reel probe --scene N`.
**Timing:** the stops share the scene's time after the menu (2.9 s when `menu` is on, else 0.45 s). Each stop is about half travel and half hold, and a callout is readable only during the hold. Allow about 1.9 s per stop: a 9 s phone scroll with the menu fits 3 stops, and without the menu it fits 4. The planner enforces this budget.

### resize: responsive design, live
The laptop turns into a bare browser window, and its right edge is dragged from 1440 to 1024, 768 and 390 px using the real reflow screenshots (`captures/resize/`). A px readout and Desktop / Tablet / Mobile chips follow the width. Then the window morphs into a phone, if the next scene is on a phone. `chips` renames the three chips.

### cards: repeated items (courses, products, services, rooms)
Optionally shows the page on a tablet first (`show_page`, about 2 s, plus `page_callout: {"label", "at"}` in tablet CSS px). Then the cards fly in: a 2 × 2 grid for up to 4, or two drifting conveyor rows for 5–10.
`page`, `items: [[x, y, w, h], ...]` (desktop CSS rects; the planner fills them from the largest repeated-card group), `max` (10), `chips` (labels under the cards, e.g. categories). `_titles` is for your reference only: the card titles the planner saw. Grid cards (≤ 4) are shown whole, up to 1.45× as tall as wide, and the grid shrinks to fit. Conveyor cards are cut at 1.2× their width, so trim `h` to frame the part you want (photo + title). `show_page` is off by default for the home page; a tablet shot of the home hero again adds nothing.

### gallery: photo mosaic
`page`, `images: [[x, y, w, h], ...]`: 9 gives a 3 × 3 grid, 6 gives 3 × 2, 4 gives 2 × 2. Tiles are centre-cropped to 4:3 and pop in with a spring. The planner skips blank and flat crops, but check the sheet anyway.

### pages: montage of inner pages
`pages: [{"page": slug, "label": "Contact"}]` (2–5). Browser windows with the right URL rise in one after another, the previous one stacking back. The label pill names the current page.

### form: the conversion moment on a phone
`page` (needs a mobile capture with a form), `form` (index, default 0), `max_fields` (5).
A focus ring steps through the fields (scrolling to keep each in view), then a finger taps the submit button. The planner only uses forms with a real submit button (type=submit with words, or a button saying send/apply/book …). Calculators and filters with many plain buttons are skipped. Show those with a phone `scroll` of their page instead. `fields_label` and `submit_label` add callouts. `typing: ["Asha Menon", "asha@example.com", ...]` types sample text into the fields, drawn in the video only. Use obviously fictional sample data.

### statement: kinetic text alone
`kicker`, `lines` (larger, mid-screen), `sub` (one supporting line). Use it for a single strong claim the site makes, or as a breather between dense scenes. One per reel at most.

### endcard
Logo card (the header logo shot alone on transparency, on a white card or, for a light logo, the brand's dark colour; `logo` in the storyboard overrides it with an image in captures/) · `kicker` · `big` (shrinks to fit; up to about 18 characters stays big, anything longer reads like a subtitle) · `url` (defaults to the domain) · `cta` (a pill with →) · `contact` (one line: phone · @handle). It flashes in on a downbeat (`hit: true`), and the music resolves on it. Give it 5–6 s so the URL can be read.

## Voiceover
Add `"vo": "one sentence"` to the scenes that should speak, then run `url2reel vo --project P --voice <voice>` after `render` and before `score`. It reports each clip's length against the room it has. Shorten any line that's too long, or lengthen the scene. Speech runs about 2.5 words per second, so a 6 s scene fits about 12 words. The music ducks about 9 dB under speech. Voices: `en-IN-NeerjaNeural`, `en-IN-PrabhatNeural`, `en-US-AriaNeural`, `en-GB-SoniaNeural`, `ml-IN-SobhanaNeural`, `ml-IN-MidhunNeural`, `hi-IN-SwaraNeural`, `ta-IN-PallaviNeural` (list them all: `python3 -m edge_tts --list-voices`).

## Recipes
- **30-second cut:** `plan --duration 30`, or keep hook (3.5) · hero (4.5) · resize (6.4) · phone scroll (7) · endcard (5) and drop the rest.
- **Mobile-first brand:** put the phone scroll before `resize`, and drop `nav`.
- **No responsive story** (desktop-only site): drop `resize`, and give the phone scroll no `hit`.
- **Shop:** cards (products) → form (checkout or contact) → endcard with an offer the site states.
