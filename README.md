# url2reel

Turn any website address into a vertical promo video for Instagram Reels, YouTube Shorts and TikTok.

```bash
url2reel make https://example.com
```

That one command opens the site in a hidden Chrome window, takes screenshots on desktop, tablet and phone, plans the scenes, animates them, composes music and sound effects, and saves a finished 1080 × 1920 MP4.

![Frames from a video of the demo site](docs/images/demo-frames.jpg)

*Frames from a video of the fictional shop in [`examples/demo-site`](examples/demo-site), after editing the words.*

It runs on your own computer. You don't need an account, an API key or a subscription.

## What the video shows

- The site on a laptop, tablet and phone, with your headline over it
- The hero slider and the drop-down menus, with callouts pointing at real buttons
- The browser being resized live from desktop to phone width
- The phone menu opening, and the page scrolling on a phone
- Product or service cards, photos, inner pages and the contact form
- An end card with the logo, web address and contact details

The planner only uses scenes the site has material for. Colours come from the site too.

## Styles

Six looks, five scene orders and four opening shots, and you can mix them freely:

![The same video in six styles](docs/images/styles.jpg)

```bash
url2reel make https://example.com --style bold --order products-first
```

- **Styles:** `glow` (default), `light`, `bold`, `editorial`, `tech`, `gradient`
- **Scene orders:** `classic` (default), `phone-first`, `products-first`, `tour`, `quick`, or your own list such as `products,hero,phone,form`
- **Openings:** `devices`, `phone`, `products`, `address`

You can also set the brand colour, background, headline font, headline animation, scene change and music. [docs/styles.md](docs/styles.md) explains every option.

## What you need

| | Why | How to get it |
|---|---|---|
| **Python 3.9 or newer** | runs the tool | [python.org/downloads](https://www.python.org/downloads/) |
| **Google Chrome**, Chromium or Microsoft Edge | takes the screenshots | [google.com/chrome](https://www.google.com/chrome/) |
| **Internet connection** | opens the website | |

These Python packages are installed for you in the next step:

| Package | Used for |
|---|---|
| `numpy` | music, sound effects and image maths |
| `Pillow` | drawing every frame |
| `imageio-ffmpeg` | makes the MP4; it brings its own FFmpeg, so you don't install FFmpeg yourself |
| `websocket-client` | controls Chrome |
| `edge-tts` (optional) | voiceover |

The fonts are included.

**Tested on macOS** with Python 3.9. It has code for Windows and Linux, but has not been tested on them yet.

## Install

**macOS or Linux**

```bash
git clone https://github.com/shajadam/url2reel.git
cd url2reel
python3 -m venv .venv
source .venv/bin/activate
pip install .
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/shajadam/url2reel.git
cd url2reel
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install .
```

Check that it works:

```bash
url2reel --version
```

When you open a new terminal later, run the `activate` line again before using `url2reel`.

## Make a video

**1. Give it the address.**

```bash
url2reel make https://example.com
```

Screenshots take about 3 to 6 minutes, and the video itself about a minute more. Everything goes into a new folder named after the site:

```
example-com-reel/
├── captures/          screenshots and page details
├── storyboard.json    the scenes, their timing and all the words
└── out/
    ├── <Site-Name>-Reel.mp4    the finished video
    └── look/check.png          frames from the finished video
```

**2. Change the words.** The first version has general headlines such as "A first impression that lands". The video gets much better when they say something only this business can say. Open `storyboard.json` in any text editor. Each scene looks like this:

```json
{
  "type": "hook",
  "dur": 4.0,
  "kicker": "FERNHILL POTTERY",
  "lines": ["Made slowly,", "*used daily"]
}
```

- `kicker` is the small line above the headline.
- `lines` is the headline. A `*` at the start puts that line in the brand colour.
- `dur` is the length in seconds.
- `label` (inside `callouts` and `stops`) is the text of a callout.
- To remove a scene, add `"skip": true` to it. To reorder scenes, move them.

**3. Make it again.** This reuses the screenshots, so it takes about a minute.

```bash
url2reel build --project example-com-reel
```

**4. Try another look or order.** This keeps your words and screenshots:

```bash
url2reel styles --project example-com-reel
```

It draws your own video in all six styles side by side, in `out/look/styles.png`. Then build the one you like:

```bash
url2reel build --project example-com-reel --style editorial --order phone-first
```

Repeat until you like it. [docs/copy.md](docs/copy.md) has advice on writing the words, and [docs/storyboard.md](docs/storyboard.md) lists every scene type and setting.

### Useful options for `make`

| Option | What it does |
|---|---|
| `--style bold` | the look: see [Styles](#styles) |
| `--order phone-first` | the scene order |
| `--opening address` | the first shot |
| `--duration 45` | target length in seconds (default 60; 25 for `--order quick`) |
| `--pages /about/ /contact/` | choose the inner pages yourself |
| `--hide ".chat-bubble,.cookie-bar"` | hide parts of the page, by CSS selector |
| `--domain example.com` | address to show in the video when you capture a local or staging copy |
| `--name my-video` | file name of the finished video |
| `--project some/folder` | where to put everything |
| `--recapture` | take the screenshots again after the site has changed |

### Try it on the demo site

```bash
cd examples/demo-site
python3 -m http.server 8000
```

Then, in a second terminal (activate the environment there too):

```bash
url2reel make http://127.0.0.1:8000/ --domain fernhillpottery.example --project fernhill-reel
```

## Voiceover (optional)

```bash
pip install edge-tts
```

Add a line such as `"vo": "Every piece is made by hand."` to the scenes that should speak, then:

```bash
url2reel build --project example-com-reel --voice en-IN-NeerjaNeural
```

The music drops while the voice speaks. List every voice with `python -m edge_tts --list-voices`. The voices are free, but they come from Microsoft's online service, so the text you want spoken is sent to Microsoft.

## Step by step

`make` and `build` run these for you. Run them one at a time for more control, from inside the video's folder or with `--project`.

| Command | What it does |
|---|---|
| `url2reel capture <url>` | takes the screenshots |
| `url2reel plan` | drafts `storyboard.json`; an existing one is kept unless you add `--force` |
| `url2reel styles` | lists the styles, orders and options, and draws your video in every style |
| `url2reel sheet --joins` | one picture with frames around every cut, without rendering the video |
| `url2reel frame 6.2 14` | full-size stills at those seconds |
| `url2reel probe --scene 4` | shows where that scene's callouts land on the page; scenes count from 0 |
| `url2reel render` | makes the picture, without sound |
| `url2reel vo` | records the voiceover |
| `url2reel score` | makes the music and sound effects |
| `url2reel mux` | joins picture and sound |
| `url2reel check` | tests the finished file: size, length, loudness, and that it plays through |

For a shot the tool doesn't have, you can write your own scene in Python: see [docs/custom-scenes.md](docs/custom-scenes.md).

## If something goes wrong

| Problem | Try this |
|---|---|
| `url2reel: command not found` | Activate the environment again (see Install), or run `python -m url2reel` instead. |
| Chrome was not found | Install Chrome, or set `URL2REEL_CHROME` to the full path of your browser. |
| Chrome did not start (Docker, or running as root) | Set `URL2REEL_CHROME_ARGS=--no-sandbox`. |
| A cookie bar or chat bubble is in the video | Run `make` again with `--hide "<css selector>" --recapture`. |
| A callout points at the wrong place | Check it with `url2reel probe --scene N`, then change its `at` numbers in `storyboard.json`. |
| Images are blank | The site was slow to load. Run `make` again with `--recapture`. |
| The site shows a captcha or "access denied" | It blocks automated browsers, so this tool can't capture it. |

## Good to know

- **It only looks.** It opens public pages and never fills in or sends a form on the real site. Typing shown in the video is drawn on top of a screenshot.
- **Use sites you own or have permission to promote,** and check that every claim in your headlines is true.
- **On-screen text** can be in Latin, Greek or Cyrillic letters. Malayalam, Hindi, Arabic and similar scripts don't work on screen yet, but the voiceover can speak them.
- **The music is generated by the tool itself,** not taken from a music library.

## Licences

url2reel is under the [MIT licence](LICENSE): use it, change it and share it, including commercially, as long as you keep the licence text with it. The bundled fonts are separate, under the SIL Open Font License: [Inter](url2reel/reel/fonts/OFL-Inter.txt) and [Fraunces](url2reel/reel/fonts/OFL-Fraunces.txt).
