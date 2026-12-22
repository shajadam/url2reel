"""Minimal Chrome DevTools Protocol driver: headless Google Chrome + websocket-client.

No Playwright/Puppeteer needed. Used by capture.py.
"""
import base64, itertools, json, os, shlex, shutil, subprocess, tempfile, time, urllib.request
import websocket

def _win(*parts):
    return [os.path.join(os.environ[v], *parts) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(v)]

CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "/snap/bin/chromium", "/usr/bin/microsoft-edge",
    *_win("Google", "Chrome", "Application", "chrome.exe"),
    *_win("Chromium", "Application", "chrome.exe"),
    *_win("Microsoft", "Edge", "Application", "msedge.exe"),
]

def find_chrome():
    own = os.environ.get("URL2REEL_CHROME")
    if own:
        if os.path.exists(own):
            return own
        raise SystemExit(f"URL2REEL_CHROME points to a file that does not exist: {own}")
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"):
        p = shutil.which(name)
        if p:
            return p
    raise SystemExit("Google Chrome, Chromium or Microsoft Edge was not found. Install one, or set URL2REEL_CHROME to its full path.")


def free_port():
    import socket
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0))
        return s_.getsockname()[1]


class Chrome:
    def __init__(self, port=None):
        port = port or free_port()      # never share a debugging port with another capture
        self.profile = tempfile.mkdtemp(prefix="promo-cdp-")
        self.proc = subprocess.Popen([find_chrome(), "--headless=new", f"--remote-debugging-port={port}",
                                      f"--user-data-dir={self.profile}", "--no-first-run", "--no-default-browser-check",
                                      "--hide-scrollbars", "--mute-audio", "--disable-extensions",
                                      *shlex.split(os.environ.get("URL2REEL_CHROME_ARGS", "")), "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        page = None
        for _ in range(150):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                page = [t for t in tabs if t.get("type") == "page"][0]
                break
            except Exception:
                time.sleep(0.2)
        if not page:
            self.proc.terminate()
            raise SystemExit("Chrome did not start. Inside Docker or as root, set URL2REEL_CHROME_ARGS=--no-sandbox.")
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], max_size=None, timeout=180)
        self.ids = itertools.count(1)
        self.send("Page.enable"); self.send("Runtime.enable")

    def send(self, method, **params):
        i = next(self.ids)
        self.ws.send(json.dumps({"id": i, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == i:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def js(self, expr):
        r = self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            ex = r["exceptionDetails"]
            desc = (ex.get("exception") or {}).get("description") or ex.get("text", "")
            raise RuntimeError(f"JS error at line {ex.get('lineNumber')}:{ex.get('columnNumber')}: {desc[:800]}")
        return r.get("result", {}).get("value")

    def viewport(self, w, h, scale=1, mobile=False, ua=None):
        self.send("Emulation.setDeviceMetricsOverride", width=int(w), height=int(h), deviceScaleFactor=scale, mobile=mobile)
        self.send("Emulation.setTouchEmulationEnabled", enabled=bool(mobile), maxTouchPoints=5 if mobile else 1)
        if ua:
            self.send("Emulation.setUserAgentOverride", userAgent=ua)

    def goto(self, url, wait=3.0, timeout=45):
        err = self.send("Page.navigate", url=url).get("errorText")
        if err and err != "net::ERR_ABORTED":           # typo in the address, no internet, bad certificate ...
            raise RuntimeError(f"could not open {url} ({err})")
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.js("document.readyState") == "complete":
                    break
            except Exception:
                pass
            time.sleep(0.3)
        time.sleep(wait)

    def mouse(self, x, y):
        self.send("Input.dispatchMouseEvent", type="mouseMoved", x=float(x), y=float(y))

    def shot(self, path, clip=None):
        p = {"format": "png"}
        if clip:
            p["clip"] = dict(clip, scale=1)
        r = self.send("Page.captureScreenshot", **p)
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))
        return path

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        shutil.rmtree(self.profile, ignore_errors=True)
