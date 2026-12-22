# Styles, scene orders and options

Every video starts from three choices, and you can mix them freely:

- **Style:** how it looks (`--style`)
- **Scene order:** what plays when (`--order`)
- **Opening:** the first shot (`--opening`)

```bash
url2reel make https://example.com --style bold --order products-first
```

They also work on a video you have already made. The screenshots and your edited words are kept:

```bash
url2reel build --project example-com-reel --style editorial --order phone-first
```

`make` and `build` save your choices in `storyboard.json`, so the next `build` uses them too.

## See before you render

Draw your own video in all six styles, side by side, in a few seconds. The picture is saved as `out/look/styles.png`:

```bash
url2reel styles --project example-com-reel
```

`frame` and `sheet` accept the same options as `build`, but only as a preview. They don't change `storyboard.json`:

```bash
url2reel frame 2 7 --project example-com-reel --style tech
```

## Styles

![The demo video in each style](images/styles.jpg)

| Style | Look | Headlines | Between scenes | Music |
|---|---|---|---|---|
| `glow` (default) | dark with a soft glow in the brand colour | words rise in | plain cuts | uplift |
| `light` | white and airy, dark text, light devices | lines slide in | a coloured panel wipes across | bright |
| `bold` | solid brand colour, square corners | big capitals that slam in, second line in a block | bars shoot up and away | uplift, faster |
| `editorial` | warm paper, light devices | serif, on the left, underlined | plain cuts | calm |
| `tech` | black with a moving grid | typed out, on the left | a short glitch | deep |
| `gradient` | flowing colours | second line in a rounded block | a flash of light | bright, faster |

All styles take their colours from the website. Text switches between white and dark by itself, so it stays readable on any brand colour.

## Scene orders

| Order | What plays |
|---|---|
| `classic` (default) | homepage, menus, page tour, resizing, phone, products, inner pages, photos, form |
| `phone-first` | phone, products, photos, then the desktop: homepage, menus, page tour, inner pages, resizing, form |
| `products-first` | homepage, products, photos, menus, page tour, inner pages, resizing, phone, form |
| `tour` | homepage, menus, page tour, inner pages, products, photos, resizing, phone, form |
| `quick` | homepage, phone, products (about 25 seconds when used with `make`) |

Every video starts with the opening and ends with the end card. Scenes the website has no material for are left out.

**Your own order:** list the scenes you want, separated by commas. Scenes you don't list are left out.

```bash
url2reel build --project example-com-reel --order products,hero,phone,form
```

The names are `hero` (homepage), `menu`, `tour`, `resize`, `phone`, `products`, `pages`, `photos` and `form`.

A left-out scene stays in `storyboard.json` with `"skip": "order"`, so choosing another order brings it back. Scenes you skipped yourself with `"skip": true` stay skipped.

## Openings

![The four openings](images/openings.jpg)

| Opening | First shot | Used by |
|---|---|---|
| `devices` | laptop, tablet and phone together | `classic` |
| `phone` | one big phone | `phone-first` |
| `products` | a moving wall of products or photos (needs at least 3 on the site) | `products-first` |
| `address` | the web address is typed, then the site appears | `tour`, `quick` |

## Single options

Use these on top of any style:

| Option | Values |
|---|---|
| `--accent "#c85a32"` | brand colour, when the one found on the site is wrong |
| `--bg "#101820"` | background colour, or two for a blend: `"#101820 #203040"` |
| `--font Brand-Bold.ttf` | headline font: a `.ttf` or `.otf` file, `inter` or `serif`. The file is copied into the video's folder. |
| `--headline` | `rise`, `pop`, `slide`, `reveal`, `type` |
| `--transition` | `cut`, `wipe`, `bars`, `flash`, `glitch` |
| `--music` | `uplift`, `bright`, `calm`, `deep`, or `none` for sound effects and voice only |

Only use fonts you have a licence for. A character your font lacks is drawn in Inter instead.

Choosing a new `--style` clears earlier `--bg`, `--headline` and `--transition` choices. It keeps the font and the brand colour. It also keeps music you chose yourself.

## Options in storyboard.json

The `style` block takes a few more settings:

```json
"style": {
  "name": "light",
  "align": "left",
  "highlight": "marker",
  "transition": "bars",
  "font": "fonts/Brand-Bold.ttf"
}
```

| Setting | Values |
|---|---|
| `name` | a style from the table above |
| `background` | `glow`, `soft`, `solid`, `paper`, `grid`, `mesh` |
| `bg` | `"#101820"` or `["#101820", "#203040"]` |
| `headline` | `rise`, `pop`, `slide`, `reveal`, `type` |
| `highlight` | how the line marked with `*` stands out: `color`, `marker`, `underline` |
| `kicker` | the small line above the headline: `lines`, `tag`, `rule`, `plain` |
| `case` | `normal`, `upper` |
| `align` | `center`, `left` |
| `size` | headline size in pixels (92 in `glow`; long lines shrink to fit) |
| `shape` | corners of labels, buttons and photos: `round`, `soft`, `square` |
| `devices` | `dark`, `light` |
| `transition` | `cut`, `wipe`, `bars`, `flash`, `glitch` |
| `font` | `inter`, `serif`, or a font file (path from the video's folder) |

Transitions play only where the picture really changes. When a scene hands its laptop or phone to the next one, the device stays in place and there is no transition.

Music sits in its own block. `auto` follows the style:

```json
"music": {"mood": "calm", "bpm": 96}
```
