#!/usr/bin/env python3
"""Capture everything a website demo reel needs, from any URL, with headless Chrome.

    python3 capture.py https://example.com --out captures [--pages /courses/ /contact/] [--max-pages 6]
                       [--hide ".chat-widget,.promo-bar"] [--no-resize]

Writes captures/manifest.json plus PNGs:
  home/desktop_fold.png  home/desktop_tall.png   (1440 css wide, 2x)
  home/tablet_fold.png   home/tablet_tall.png    (820 css, 2x)
  home/mobile_fold.png   home/mobile_tall.png    (390 css; fold 3x, tall 2x)
  home/slide_N.png       hero slider states (desktop fold, 2x) + slider band rows in the manifest
  home/menu_N.png        desktop dropdown-open states (2x) + dropdown boxes and item lists
  home/mobile_menu.png   mobile menu opened (3x)
  resize/wNNNN.png       the home page at widths 1440 -> 390 (1x, 900 css tall): a real reflow sequence
  pages/<slug>/...       inner pages: desktop/tablet/mobile fold + tall
  logo.png               the header logo at 4x
Manifest also lists headings, images, repeated cards, forms (field rects), CTAs, contact links and an accent colour,
all in CSS px of the full page, so a film can crop and point at real elements.

Only public pages are visited; nothing is typed into or submitted on the site.
"""
import argparse, json, os, re, sys, time, urllib.parse
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cdp import Chrome

IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
IPAD = ("Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
DEV = {
    "desktop": dict(w=1440, h=900, scale=2, mobile=False, ua=None),
    "tablet": dict(w=820, h=1180, scale=2, mobile=True, ua=IPAD),
    "mobile": dict(w=390, h=844, scale=3, mobile=True, ua=IPHONE),
}

# --------------------------------------------------------------------------- page scripts
HIDE_FLOATING = r"""((extra) => {
  const vw = innerWidth, vh = innerHeight; let n = 0;
  const kill = e => { e.setAttribute('data-promo-hidden','1'); e.style.setProperty('display','none','important'); n++; };
  if (extra) document.querySelectorAll(extra).forEach(kill);
  for (const e of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(e);
    if (cs.position !== 'fixed') continue;
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const vis = r.right > 0 && r.left < vw && r.bottom > 0 && r.top < vh && cs.visibility !== 'hidden' && parseFloat(cs.opacity) > 0.05;
    if (!vis) continue;
    const header = r.top <= 2 && r.width > vw * 0.6 && r.height < vh * 0.3;
    if (header) continue;
    const txt = (e.innerText || '').toLowerCase();
    const cookie = /cookie|consent|gdpr/.test(txt) && r.height < vh * 0.7;
    const area = r.width * r.height / (vw * vh);
    if (area < 0.2 || cookie) kill(e);
  }
  return n;
})"""

STOP_MOTION = r"""(() => { let n = 0;
  document.querySelectorAll('*').forEach(e => { try { if (e.swiper && e.swiper.autoplay) { e.swiper.autoplay.stop(); n++; } } catch (_) {} });
  try { if (window.jQuery) { const $ = window.jQuery;
    $('.slick-initialized').each(function () { try { $(this).slick('slickPause'); n++; } catch (_) {} });
    $('.owl-carousel').each(function () { try { $(this).trigger('stop.owl.autoplay'); n++; } catch (_) {} }); } } catch (_) {}
  try { if (window.Flickity) document.querySelectorAll('.flickity-enabled').forEach(e => { const f = Flickity.data(e); if (f) { f.stopPlayer(); n++; } }); } catch (_) {}
  try { document.querySelectorAll('.splide').forEach(e => { if (e.splide && e.splide.Components.Autoplay) { e.splide.Components.Autoplay.pause(); n++; } }); } catch (_) {}
  document.querySelectorAll('video').forEach(v => { try { v.pause(); } catch (_) {} });
  return n; })()"""

PAUSE_ANIM = """(() => { if (document.getElementById('promo-pause')) return 0; const s = document.createElement('style'); s.id = 'promo-pause';
  s.textContent = '*,*::before,*::after{animation-play-state:paused!important}'; document.head.appendChild(s); return 1; })()"""

# Finish every animation and transition that has an end (headline reveals, fades, slide-ins) so a
# screenshot never catches one half-drawn; endless ones (marquees, spinners) stay paused by PAUSE_ANIM.
FINISH_ANIM = r"""(() => { let n = 0;
  for (const a of document.getAnimations()) { try { const t = a.effect && a.effect.getComputedTiming();
    if (t && isFinite(t.endTime) && t.endTime > 0 && a.playState !== 'finished') { a.finish(); n++; } } catch (_) {} }
  return n; })()"""

SCROLL_ALL = """(async () => { const h = () => document.documentElement.scrollHeight;
  for (let y = 0; y < h(); y += 260) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 90)); }
  window.scrollTo(0, h()); await new Promise(r => setTimeout(r, 900)); window.scrollTo(0, 0);
  await new Promise(r => setTimeout(r, 1200)); return h(); })()"""

LAYOUT = r"""(() => {
  const vw = innerWidth;
  const R = e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top + scrollY), Math.round(r.width), Math.round(r.height)]; };
  const vis = e => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0.05; };
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const headings = [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(h => ({tag: h.tagName.toLowerCase(), text: clean(h.innerText).slice(0, 90), rect: R(h), fs: parseFloat(getComputedStyle(h).fontSize) || 0})).filter(h => h.text);
  const images = [...document.querySelectorAll('img')].filter(vis).filter(i => i.getBoundingClientRect().width >= 80)
     .map(i => ({rect: R(i), alt: clean(i.alt).slice(0, 60), src: (i.currentSrc || i.src || '').split('/').pop().slice(0, 60)}));
  // repeated cards: a heading + an image inside a narrowish box, 3+ siblings sharing a class
  const groups = {};
  for (const h of document.querySelectorAll('h2,h3,h4,h5')) {
    if (!vis(h)) continue; let e = h;
    for (let i = 0; i < 7 && e; i++) { e = e.parentElement; if (!e) break;
      const r = e.getBoundingClientRect();
      if (r.width > vw * 0.6 || r.height > 1100) break;
      if (e.querySelector('img')) { const key = (e.className && e.className.baseVal === undefined ? e.className : e.tagName).toString().slice(0, 80) + '|' + Math.round(r.width / 20);
        (groups[key] = groups[key] || []).push({title: clean(h.innerText).slice(0, 90), rect: R(e)}); break; } } }
  const cards = Object.entries(groups).filter(([k, v]) => v.length >= 3).map(([k, v]) => ({cls: k, items: v}))
     .sort((a, b) => b.items.length - a.items.length).slice(0, 6);
  const forms = [];
  for (const f of document.querySelectorAll('form')) {
    const fields = [...f.querySelectorAll('input,select,textarea')].filter(vis).filter(i => !/^(hidden|submit|button|image|reset|checkbox|radio)$/i.test(i.type || ''))
      .filter(i => { const r = i.getBoundingClientRect(); return r.right > 0 && r.left < innerWidth && r.width > 20; })   // skip off-screen honeypots
      .map(i => { let lab = ''; if (i.id) { const l = document.querySelector('label[for="' + i.id + '"]'); if (l) lab = clean(l.innerText); }
        if (!lab) { const l = i.closest('label'); if (l) lab = clean(l.innerText); }
        if (!lab) { const p = i.closest('p,div'); const l = p && p.querySelector('label'); if (l) lab = clean(l.innerText); }
        return {label: (lab || i.placeholder || i.name || i.type || '').slice(0, 40), type: i.tagName.toLowerCase() === 'textarea' ? 'textarea' : (i.type || i.tagName.toLowerCase()), rect: R(i)}; });
    // the real submit: an explicit type=submit first, then a button whose words say "send", else none
    // (calculators and filters have many plain buttons — "15", "+", "Next" — that must not count)
    const btns = [...f.querySelectorAll('button,input[type=submit],input[type=button],[role=button]')].filter(vis);
    const word = /send|submit|apply|book|enquir|inquir|request|register|sign ?up|subscribe|contact|get (a |my |your )?(quote|call|started|in touch)|reserve|join|order|pay|check ?out|donate|message|search/i;
    const sub = btns.filter(b => (b.type || '').toLowerCase() === 'submit' && /[a-z]{3}/i.test(b.innerText || b.value || '')).pop()
             || btns.filter(b => word.test(b.innerText || b.value || '')).pop() || null;
    const kind = btns.length > 4 && !sub ? 'widget' : 'form';
    if (fields.length >= 2) forms.push({fields, kind, buttons: btns.length,
                                         submit: sub ? {text: clean(sub.innerText || sub.value).slice(0, 30), rect: R(sub)} : null});
  }
  const ctas = [...document.querySelectorAll('header a, header button, nav a, [class*=header] a, [class*=header] button')].filter(vis)
     .filter(a => a.getBoundingClientRect().top < 220)
     .filter(a => { const cs = getComputedStyle(a); const bg = cs.backgroundColor; return (bg && !/rgba\(0, 0, 0, 0\)|transparent/.test(bg)) || /apply|book|get started|contact|buy|shop|sign up|enquire|enroll|register|donate|order|demo|quote/i.test(a.innerText || ''); })
     .map(a => { const bg = getComputedStyle(a).backgroundColor; return {text: clean(a.innerText).slice(0, 40), rect: R(a),
        filled: !!bg && !/rgba\(0, 0, 0, 0\)|transparent/.test(bg)}; }).filter(a => a.text).slice(0, 4);
  const footer = document.querySelector('footer');
  return {page_h: document.documentElement.scrollHeight, title: document.title, headings, images, cards, forms, ctas,
          footer: footer && vis(footer) ? R(footer) : null};
})()"""

FREEZE_VH = r"""((vh) => {
  // rewrite vh/svh/dvh/lvh lengths in every readable stylesheet and inline style to px at the current height
  const re = /(-?\d*\.?\d+)(?:s|d|l)?vh\b/g;
  const conv = v => v.replace(re, (m, n) => (parseFloat(n) * vh / 100).toFixed(2) + 'px');
  let n = 0;
  const fix = st => { const t = st.cssText; if (t && /\d(?:s|d|l)?vh\b/.test(t)) { st.cssText = conv(t); n++; } };
  const walk = rules => { for (const r of rules) { if (r.style) fix(r.style); if (r.cssRules) walk(r.cssRules); } };
  for (const s of document.styleSheets) { try { walk(s.cssRules); } catch (e) {} }
  document.querySelectorAll('[style]').forEach(e => fix(e.style));
  return n;
})(innerHeight)"""

SITE_INFO = r"""(() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const links = [...document.querySelectorAll('a[href]')].filter(a => typeof a.href === 'string');  // SVG <a> has an SVGAnimatedString href
  let phones = [...new Set(links.filter(a => a.href.startsWith('tel:')).map(a => decodeURIComponent(a.href.slice(4)).trim()))].slice(0, 4);
  const emails = [...new Set(links.filter(a => a.href.startsWith('mailto:')).map(a => a.href.slice(7).split('?')[0]))].slice(0, 3);
  const socials = {};
  for (const a of links) { const m = a.href.match(/\/\/(?:www\.)?(instagram\.com|facebook\.com|youtube\.com|linkedin\.com|twitter\.com|x\.com|tiktok\.com|wa\.me|api\.whatsapp\.com|whatsapp\.com)\/?([^?#]*)/i);
    const key = m && m[1].toLowerCase().replace(/^api\./, '').replace(/\.(com|me)$/, '').replace(/^wa$/, 'whatsapp');
    if (m && !socials[key]) socials[key] = a.href; }
  // a WhatsApp link is a phone number too (wa.me/<digits>)
  if (!phones.length) for (const a of links) { const w = a.href.match(/wa\.me\/(\d{8,15})|[?&]phone=(\d{8,15})/); if (w) { phones.push('+' + (w[1] || w[2])); break; } }
  const nav = [...document.querySelectorAll('header a, nav a, [class*=header] a, [class*=menu] a')]
     .map(a => { const r = a.getBoundingClientRect(); return {text: clean(a.innerText || a.textContent), href: a.href, top: r.width > 0 && r.top < 220 && r.top >= 0}; })
     .filter(a => a.text && a.href && !a.href.startsWith('javascript') && !a.href.startsWith('tel:') && !a.href.startsWith('mailto:'));
  // accent colour: most common saturated background among buttons/links, else link colour
  const cnt = {};
  const add = (c, w) => { const m = c && c.match(/rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)/); if (!m) return; if (m[4] !== undefined && +m[4] < 0.5) return;
    const [r, g, b] = [+m[1], +m[2], +m[3]]; const mx = Math.max(r, g, b), mn = Math.min(r, g, b); const s = mx ? (mx - mn) / mx : 0;
    if (s < 0.35 || mx < 60 || mx > 252 && mn > 230) return; const k = `${r},${g},${b}`; cnt[k] = (cnt[k] || 0) + w; };
  const shown = e => e.offsetWidth > 0 && e.offsetHeight > 0;
  // filled buttons / CTAs are the brand colour far more reliably than text colours, so they weigh much more
  document.querySelectorAll('button, .btn, [class*=button], [class*=btn], [class*=cta], input[type=submit]')
    .forEach(e => { if (shown(e)) add(getComputedStyle(e).backgroundColor, 10); });
  document.querySelectorAll('a, h1, h2, h3, [class*=title]').forEach(e => { if (shown(e)) add(getComputedStyle(e).color, 1); });
  const best = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0];
  // brand background: the dark, saturated colour that covers the most area in big bands (header, footer, sections)
  const bgc = {};
  document.querySelectorAll('header, footer, section, main > *, body > div, [class*=section], [class*=hero], [class*=banner], [class*=band]').forEach(e => {
    const r = e.getBoundingClientRect(); const area = r.width * Math.min(r.height, 1500);
    if (r.width < innerWidth * 0.6 || area < innerWidth * 120) return;
    const m = getComputedStyle(e).backgroundColor.match(/rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)/);
    if (!m || (m[4] !== undefined && +m[4] < 0.9)) return;
    const [R, G, B] = [+m[1], +m[2], +m[3]]; const mx = Math.max(R, G, B), mn = Math.min(R, G, B);
    if (mx > 115 || mx < 14 || (mx - mn) / mx < 0.3) return;
    const k = `${R},${G},${B}`; bgc[k] = (bgc[k] || 0) + area; });
  const dark = Object.entries(bgc).sort((a, b) => b[1] - a[1])[0];
  return {title: document.title, phones, emails, socials, nav, accent: best ? best[0].split(',').map(Number) : null,
          dark_bg: dark && dark[1] >= innerWidth * 500 ? dark[0].split(',').map(Number) : null,
          lang: document.documentElement.lang || ''};
})()"""

MENUS = r"""(() => { const out = [];
  const lis = [...document.querySelectorAll('nav li, header li, [class*=menu] li')];
  const seen = new Set();
  for (const li of lis) {
    const a = li.querySelector(':scope > a, :scope > span, :scope > button, :scope > div > a'); if (!a) continue;
    const r = a.getBoundingClientRect(); if (!r.width || r.top > 260 || r.top < 0) continue;
    const sub = li.querySelector(':scope > ul, :scope > div, .sub-menu, .dropdown-menu, [class*=submenu], [class*=dropdown], [class*=mega]');
    if (!sub) continue;
    const key = Math.round(r.left) + ',' + Math.round(r.top); if (seen.has(key)) continue; seen.add(key);
    const items = [...new Set([...sub.querySelectorAll('a')].map(x => (x.textContent || '').replace(/\s+/g, ' ').trim()).filter(Boolean))].slice(0, 24);
    const label = (a.innerText || a.textContent || '').replace(/\s+/g, ' ').trim();
    if (label && items.length) out.push({label, hover: [r.left + r.width / 2, r.top + r.height / 2], rect: [r.left, r.top, r.width, r.height], items});
  }
  return out.slice(0, 6); })()"""

FIND_NEXT = r"""(() => {
  const sels = ['.swiper-button-next', '.slick-next', '.flickity-prev-next-button.next', '.owl-next', '.wd-btn-arrow.wd-next',
    '.carousel-control-next', '.splide__arrow--next', '.elementor-swiper-button-next', '[class*="arrow-next"]', '[class*="next-arrow"]',
    '[class*="slider"] [class*="next"]', '[aria-label*="next" i]', '[class*="arrow"][class*="right"]'];
  for (const s of sels) for (const e of document.querySelectorAll(s)) {
    const r = e.getBoundingClientRect();
    if (r.width > 8 && r.height > 8 && r.top > 0 && r.top < innerHeight * 0.95) { e.setAttribute('data-promo-next', '1'); return s; } }
  return null; })()"""

HAMBURGER = r"""(() => {
  const sels = ['[class*="mobile-nav"] a', '[class*="mobile-nav"] button', '[class*="hamburger"]', '[class*="burger"]', '.menu-toggle',
    'button[aria-label*="menu" i]', 'a[aria-label*="menu" i]', '[class*="nav-toggle"]', '[class*="menu-icon"]', '[aria-controls*="menu" i]',
    '[class*="navbar-toggler"]', '[class*="toggle-menu"]', '[class*="menu-btn"]'];
  for (const s of sels) for (const e of document.querySelectorAll(s)) {
    const r = e.getBoundingClientRect();
    if (r.width > 8 && r.height > 8 && r.top >= 0 && r.top < 180) { e.click(); return [s, r.left + r.width / 2, r.top + r.height / 2]; } }
  return null; })()"""

LOGO = r"""(() => {
  const c = [...document.querySelectorAll('header img, [class*=logo] img, a[rel=home] img, img[class*=logo], img[alt*=logo i], [class*=logo] svg, header svg')]
     .filter(e => { const r = e.getBoundingClientRect(); return r.width > 30 && r.height > 15 && r.top < 220 && r.top >= 0; });
  if (!c.length) {   // text wordmark: the leftmost short link in the header (usually to home / #top)
    const hdr = [...document.querySelectorAll('header a, [class*=header] a, nav a, [class*=logo], [class*=brand]')].filter(e => {
      const r = e.getBoundingClientRect(); const t = (e.innerText || '').trim();
      return r.width > 30 && r.height > 12 && r.top < 160 && r.top >= 0 && t.length > 1 && t.length <= 24; });
    hdr.sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
    const href = e => e.getAttribute && (e.getAttribute('href') || '');
    const w = hdr.find(e => /logo|brand/i.test(e.className) || /^(\/|#|#top|#hero|#home|\.\/|index\.html)?$/.test(href(e))) || null;
    if (w) c.push(w);
  }
  if (!c.length) return null;
  let L = c[0];
  // an icon image with the brand name beside it in the same link/logo box: shoot the whole lockup
  const up = L.parentElement && L.parentElement.closest('a, [class*=logo], [class*=brand]');
  if (up) { const ru = up.getBoundingClientRect(), rl = L.getBoundingClientRect(), t = (up.innerText || '').trim();
    if (t.length > 1 && t.length <= 60 && ru.width > rl.width * 1.3 && ru.width < innerWidth * 0.5 && ru.height < 220 && ru.top >= 0) L = up; }
  window.__logo = L; const r = L.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()"""

ISOLATE_LOGO = r"""(() => { const L = window.__logo; if (!L) return false;
  // hide everything but the logo so it can be shot on a transparent background
  const st = document.createElement('style');
  st.textContent = '* { visibility: hidden !important; } html, body { background: transparent !important; }';
  document.head.appendChild(st);
  [L, ...L.querySelectorAll('*')].forEach(e => e.style.setProperty('visibility', 'visible', 'important'));
  return true; })()"""


# --------------------------------------------------------------------------- helpers
def log(*a):
    print(*a, flush=True)

def slugify(url):
    p = urllib.parse.urlparse(url).path.strip("/")
    p = re.sub(r"\.(html?|php|aspx?)$", "", p, flags=re.I)          # contact.html -> contact
    if re.fullmatch(r"(index|default)", p, re.I):
        p = ""
    return re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-") or "home"

class Capturer:
    def __init__(self, out, hide="", port=None):
        self.out = out
        self.hide = hide
        self.c = Chrome(port)

    def shot(self, path, **kw):
        """Screenshot with finite animations finished first (see FINISH_ANIM)."""
        try:
            self.c.js(FINISH_ANIM); time.sleep(0.12)
        except Exception:
            pass
        self.c.shot(path, **kw)

    def setdev(self, d, height=None):
        v = DEV[d]
        self.c.viewport(v["w"], height or v["h"], v["scale"], v["mobile"], v["ua"])

    def load(self, d, url, wait=3.0):
        self.setdev(d)
        self.c.goto(url, wait=wait)
        self.clean()
        self.c.js(STOP_MOTION)
        self.c.js(SCROLL_ALL)
        self.clean()
        self.c.js(STOP_MOTION)

    def clean(self):
        try:
            return self.c.js(HIDE_FLOATING + "(" + json.dumps(self.hide) + ")")
        except Exception as e:
            log("  (hide failed:", e, ")")

    def fold(self, d, path, scale=None):
        v = DEV[d]
        self.c.js("window.scrollTo(0,0)"); time.sleep(0.5)
        if scale and scale != v["scale"]:
            self.c.viewport(v["w"], v["h"], scale, v["mobile"], v["ua"]); time.sleep(0.6)
        self.shot(os.path.join(self.out, path), clip={"x": 0, "y": 0, "width": v["w"], "height": v["h"]})
        if scale and scale != v["scale"]:
            self.setdev(d); time.sleep(0.4)

    def tall(self, d, path, scale=2):
        """Full page: grow the viewport to the page height, grab <=12k px chunks, stitch.
        (A single full-page capture taller than ~16k device px comes back garbled.)"""
        v = DEV[d]
        # Growing the viewport would also grow every 100vh hero / sticky section, so first pin vh units
        # to px at the device's real viewport height.
        try:
            n = self.c.js(FREEZE_VH)
            if n:
                log(f"  pinned {n} vh-sized rules to {v['h']}px")
        except Exception as e:
            log(f"  (could not pin vh units: {e})")
        H0 = int(self.c.js("document.documentElement.scrollHeight"))
        H = min(H0, 30000)
        self.c.viewport(v["w"], H, scale, v["mobile"], v["ua"]); time.sleep(2.0)
        H1 = int(self.c.js("document.documentElement.scrollHeight"))
        H = min(H1, 30000)
        if H1 > H0 * 1.1 + 200:
            log(f"  WARNING {d}: page grew from {H0}px to {H1}px when the window was made tall (script-sized sections?). "
                f"Check {path}; sections may be stretched or blank.")
        if H1 >= 30000:
            log(f"  WARNING {d}: page is taller than 30000px; the capture stops there.")
        self.c.js("window.scrollTo(0,0)"); time.sleep(0.4)
        chunk = int(12000 / scale)
        parts = []
        tmp = os.path.join(self.out, "_chunk.png")
        for y in range(0, H, chunk):
            hh = min(chunk, H - y)
            self.shot(tmp, clip={"x": 0, "y": y, "width": v["w"], "height": hh})
            parts.append(Image.open(tmp).convert("RGB"))
        os.remove(tmp)
        img = Image.new("RGB", (parts[0].size[0], sum(p.size[1] for p in parts)))
        yy = 0
        for p in parts:
            img.paste(p, (0, yy)); yy += p.size[1]
        img.save(os.path.join(self.out, path))
        layout = self.c.js(LAYOUT)          # measured at full height: rects are page coordinates
        self.setdev(d); time.sleep(0.8)
        return H, layout

    # ------------------------------------------------------------------ home extras
    def slides(self, url):
        self.load("desktop", url, wait=3)
        self.c.js(PAUSE_ANIM)
        sel = self.c.js(FIND_NEXT)
        files = []
        self.c.js("window.scrollTo(0,0)"); time.sleep(0.4)
        base = os.path.join(self.out, "home/slide_0.png")
        self.shot(base, clip={"x": 0, "y": 0, "width": 1440, "height": 900}); files.append("home/slide_0.png")
        if not sel:
            return files, None, None
        a0 = np.asarray(Image.open(base).convert("L"), dtype=np.int16)
        for i in range(1, 6):
            self.c.js("document.querySelector('[data-promo-next]').click()"); time.sleep(1.9)
            self.c.js(STOP_MOTION)
            p = os.path.join(self.out, f"home/slide_{i}.png")
            self.shot(p, clip={"x": 0, "y": 0, "width": 1440, "height": 900})
            a = np.asarray(Image.open(p).convert("L"), dtype=np.int16)
            if np.abs(a - a0).mean() < 2.0:      # looped back to the first slide
                os.remove(p); break
            files.append(f"home/slide_{i}.png")
        if len(files) < 2:
            return files, None, sel
        # slider band = rows that change between states (largest contiguous run)
        diff = np.zeros(a0.shape[0])
        for f in files[1:]:
            a = np.asarray(Image.open(os.path.join(self.out, f)).convert("L"), dtype=np.int16)
            diff = np.maximum(diff, np.abs(a - a0).mean(1))
        rows = diff > 4
        best, cur = (0, 0), None
        for i, v in enumerate(list(rows) + [False]):
            if v and cur is None:
                cur = i
            if not v and cur is not None:
                if i - cur > best[1] - best[0]:
                    best = (cur, i)
                cur = None
        band = [int(best[0]), int(best[1])] if best[1] - best[0] > 200 else None
        return files, band, sel

    def menus(self, url):
        self.load("desktop", url, wait=3)
        self.c.js(PAUSE_ANIM)
        items = self.c.js(MENUS) or []
        self.c.js("window.scrollTo(0,0)"); time.sleep(0.5)
        self.c.mouse(720, 880); time.sleep(0.5)
        basep = os.path.join(self.out, "home/menu_base.png")
        self.shot(basep, clip={"x": 0, "y": 0, "width": 1440, "height": 900})
        base = np.asarray(Image.open(basep).convert("L"), dtype=np.int16)
        out = []
        for i, m in enumerate(items[:5]):
            self.c.mouse(*m["hover"]); time.sleep(1.0)
            p = os.path.join(self.out, f"home/menu_{i}.png")
            self.shot(p, clip={"x": 0, "y": 0, "width": 1440, "height": 900})
            a = np.asarray(Image.open(p).convert("L"), dtype=np.int16)
            d = np.abs(a - base) > 24
            y_min = int((m["rect"][1] + m["rect"][3]) * 2) - 10
            d[:max(0, y_min)] = False
            ys, xs = np.where(d)
            self.c.mouse(720, 880); time.sleep(0.6)
            if len(xs) < 400:
                os.remove(p); continue
            box = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
            out.append(dict(m, file=f"home/menu_{i}.png", box=box))
        return out

    def resize_seq(self, url):
        os.makedirs(os.path.join(self.out, "resize"), exist_ok=True)
        self.c.viewport(1440, 900, 1, False)
        self.c.goto(url, wait=3)
        self.clean(); self.c.js(STOP_MOTION); self.c.js(SCROLL_ALL); self.clean(); self.c.js(STOP_MOTION)
        self.c.js(PAUSE_ANIM)
        widths = list(range(1440, 389, -30)) + [390]
        for w in widths:
            self.c.viewport(w, 900, 1, False); time.sleep(0.45)
            self.c.js(STOP_MOTION)
            self.c.js("window.scrollTo(0,0)")
            self.shot(os.path.join(self.out, f"resize/w{w:04d}.png"))
        return widths

    def mobile_menu(self, url):
        self.load("mobile", url, wait=3)
        self.c.js("window.scrollTo(0,0)"); time.sleep(0.4)
        hit = self.c.js(HAMBURGER)
        if not hit:
            return None
        time.sleep(1.3)
        self.shot(os.path.join(self.out, "home/mobile_menu.png"), clip={"x": 0, "y": 0, "width": 390, "height": 844})
        return {"file": "home/mobile_menu.png", "tap": [hit[1], hit[2]], "selector": hit[0]}

    def logo(self, url):
        self.setdev("desktop"); self.c.goto(url, wait=2.5); self.clean()
        r = self.c.js(LOGO)
        if not r:
            return None
        self.c.viewport(1440, 900, 4, False); time.sleep(1.0)
        r = self.c.js(LOGO) or r
        clip = {"x": r[0], "y": r[1], "width": r[2], "height": r[3]}
        self.shot(os.path.join(self.out, "logo.png"), clip=clip)          # as it sits in the header
        try:                                                                  # and on its own, transparent
            if self.c.js(ISOLATE_LOGO):
                self.c.send("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
                time.sleep(0.3)
                self.shot(os.path.join(self.out, "logo_alpha.png"), clip=clip)
                self.c.send("Emulation.setDefaultBackgroundColorOverride")
                a = np.asarray(Image.open(os.path.join(self.out, "logo_alpha.png")).convert("RGBA"))[..., 3]
                if (a > 128).mean() < 0.02:                                   # nothing came through (e.g. CSS background logo)
                    os.remove(os.path.join(self.out, "logo_alpha.png"))
        except Exception as e:
            log("  (transparent logo failed:", e, ")")
        return "logo.png"

    def page(self, url, slug, devices=("desktop", "tablet", "mobile"), fold_only=()):
        os.makedirs(os.path.join(self.out, slug), exist_ok=True)
        rec = {"url": url}
        for d in devices:
            self.load(d, url, wait=2.5)
            rec["title"] = self.c.js("document.title")
            fold = f"{slug}/{d}_fold.png"
            self.fold(d, fold)
            v = DEV[d]
            if d in fold_only:
                rec[d] = dict(css_w=v["w"], view_h=v["h"], fold=fold, fold_scale=v["scale"])
                log(f"  {slug} {d}: fold")
                continue
            H, lay = self.tall(d, f"{slug}/{d}_tall.png", scale=2)
            rec[d] = dict(css_w=v["w"], view_h=v["h"], fold=fold, fold_scale=v["scale"], tall=f"{slug}/{d}_tall.png",
                          tall_scale=2, **{k: lay[k] for k in ("page_h", "headings", "images", "cards", "forms", "ctas", "footer")})
            log(f"  {slug} {d}: {H}px tall, {len(lay['headings'])} headings, {len(lay['images'])} images, "
                f"{sum(len(g['items']) for g in lay['cards'])} cards, {len(lay['forms'])} forms")
        return rec

    def close(self):
        self.c.close()


# What a promo wants to show, best first: pages with forms, listings, then story pages.
KEYWORDS = ["apply", "contact", "book", "enquir", "quote", "register", "admission", "reserv",
            "course", "program", "product", "service", "shop", "menu", "pricing", "plan", "feature", "rooms",
            "gallery", "portfolio", "work", "project", "facilit", "about", "team"]

def pick_pages(nav, home, n):
    """Choose up to n inner pages: header links first, varied sections, listing pages over detail pages."""
    host = urllib.parse.urlparse(home).netloc
    best = {}
    for i, a in enumerate(nav):
        u = a["href"].split("#")[0]
        p = urllib.parse.urlparse(u)
        if p.netloc != host or p.path.strip("/") == "" or slugify(u) == "home" or re.search(r"\.(pdf|jpe?g|png|webp|zip|docx?)$", p.path, re.I):
            continue
        if re.search(r"/(wp-content|cart|checkout|my-account|login|wp-admin|feed|tag|author)/", p.path + "/"):
            continue
        key = (a["text"] + " " + p.path).lower()
        kw = [len(KEYWORDS) - j for j, k in enumerate(KEYWORDS) if k in key]
        score = (max(kw) if kw else 0) + (12 if a.get("top") else 0) - 2.5 * (p.path.strip("/").count("/")) - len(p.path) / 40
        if u not in best or score > best[u][0]:
            best[u] = (score, i, u, p.path.strip("/"))
    ranked = sorted(best.values(), key=lambda x: (-x[0], x[1]))
    out, groups = [], set()
    for score, i, u, path in ranked:                 # one page per section first
        g = re.split(r"[/-]", path)[0]
        if g in groups:
            continue
        groups.add(g); out.append(u)
        if len(out) == n:
            return out
    for score, i, u, path in ranked:
        if u not in out:
            out.append(u)
            if len(out) == n:
                break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default="captures")
    ap.add_argument("--pages", nargs="*", default=None, help="inner pages (paths or URLs); default: picked from the nav")
    ap.add_argument("--max-pages", type=int, default=5)
    ap.add_argument("--hide", default="", help="extra CSS selectors to hide (chat bubbles, promo bars)")
    ap.add_argument("--no-resize", action="store_true")
    ap.add_argument("--port", type=int, default=None, help="Chrome debugging port (default: a free one)")
    a = ap.parse_args()
    for st in (sys.stdout, sys.stderr):              # Windows consoles default to a legacy code page
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8", errors="replace")
    url = a.url if "://" in a.url else "https://" + a.url
    os.makedirs(os.path.join(a.out, "home"), exist_ok=True)
    t0 = time.time()
    cap = Capturer(a.out, a.hide, a.port)
    man = {"url": url, "captured": time.strftime("%Y-%m-%d %H:%M"), "devices": {k: {"w": v["w"], "h": v["h"]} for k, v in DEV.items()}}
    try:
        log("home page")
        cap.setdev("desktop"); cap.c.goto(url, wait=3); cap.clean()
        info = cap.c.js(SITE_INFO)
        man["site"] = info
        man["pages"] = {"home": cap.page(url, "home")}
        log("hero slider"); files, band, sel = cap.slides(url)
        man["slides"] = files; man["slider_band"] = band; man["slider_next"] = sel
        log(f"  {len(files)} slide states, band rows {band}")
        log("menus"); man["menus"] = cap.menus(url); log(f"  {[m['label'] for m in man['menus']]}")
        log("mobile menu"); man["mobile_menu"] = cap.mobile_menu(url); log(f"  {man['mobile_menu']}")
        log("logo"); man["logo"] = cap.logo(url)
        if not a.no_resize:
            log("resize sequence"); man["resize"] = {"dir": "resize", "widths": cap.resize_seq(url), "h": 900}
        pages = [urllib.parse.urljoin(url, p) for p in a.pages] if a.pages is not None else pick_pages(info["nav"], url, a.max_pages)
        labels = {}
        for n_ in sorted(info["nav"], key=lambda n_: not n_.get("top")):
            labels.setdefault(n_["href"].split("#")[0], n_["text"])
        for p in pages:
            slug = slugify(p)
            log("page", slug)
            try:
                man["pages"][slug] = cap.page(p, "pages/" + slug, fold_only=("tablet",))
                man["pages"][slug]["label"] = labels.get(p, "")
            except Exception as e:
                log("  failed:", e)
    except RuntimeError as e:
        if "home" not in man.get("pages", {}):
            raise SystemExit(f"Capture failed: {e}")
        raise
    finally:
        cap.close()
    json.dump(man, open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    log("done in %.0fs -> %s/manifest.json" % (time.time() - t0, a.out))

if __name__ == "__main__":
    main()
