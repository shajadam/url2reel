"""Original score + sound effects for a demo reel, synthesised with NumPy: no samples, no licences.

Reads out/cues.json (written by the engine) and writes out/score.wav (48 kHz stereo, about -14 LUFS).
The groove sits on a bar grid starting at bar0; scenes marked "hit" were snapped to downbeats by the
engine, so the drops land on them. Sections: intro, groove, breakdown (the 4 bars before the first hit),
full, build (2 bars before the end card), outro chord on the end card.
Moods: uplift (Bm G D A), bright (D A Bm G), calm (D Bm G A, softer drums, ~96 BPM).
Voiceover clips listed in cues["vo"] (with a "wav" path) are mixed in and the music ducks under them.
"""
import json, os, re, subprocess, sys, wave
import numpy as np

SR = 48000
N = 0
BEAT = 0.5
BAR0 = 1.0
rng = np.random.default_rng(7)

def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)

def bar_t(b, beat=0.0):
    return BAR0 + b * 4 * BEAT + beat * BEAT

# ------------------------------------------------------------------ helpers
def buf():
    return np.zeros((N, 2), np.float32)

def add(dst, sig, t0, gain=1.0, pan=0.0):
    """Mix mono or stereo signal into dst at time t0 with equal-power pan."""
    i0 = int(round(t0 * SR))
    if i0 >= N:
        return
    if sig.ndim == 1:
        l = np.cos((pan + 1) * np.pi / 4); r = np.sin((pan + 1) * np.pi / 4)
        sig = np.stack([sig * l * 1.414, sig * r * 1.414], 1)
    s0 = max(0, -i0)
    i0 = max(0, i0)
    n = min(len(sig) - s0, N - i0)
    if n > 0:
        dst[i0:i0 + n] += sig[s0:s0 + n] * gain

def fft_filter(x, lo=None, hi=None, slope=1.0):
    """Zero-phase spectral band filter on a whole signal (mono or stereo)."""
    n = len(x)
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR)
    g = np.ones_like(f)
    if hi:
        g *= 1 / np.sqrt(1 + (f / hi) ** (4 * slope))
    if lo:
        g *= 1 / np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** (4 * slope))
    if x.ndim == 2:
        g = g[:, None]
    return np.fft.irfft(X * g, n, axis=0).astype(np.float32)

def env_ad(n, a, d, sustain=0.0):
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / d)
    return (e * (1 - sustain) + sustain * np.minimum(1, t / max(a, 1e-4))).astype(np.float32)

def noise(n):
    return rng.standard_normal(n).astype(np.float32)

# ------------------------------------------------------------------ instruments
def pluck(m, dur=0.5, bright=1.0):
    n = int(dur * SR); t = np.arange(n) / SR
    f = midi(m); out = np.zeros(n, np.float32)
    K = int(min(24, 9000 / f))
    for k in range(1, K + 1):
        out += (np.sin(2 * np.pi * f * k * t) / k * np.exp(-t * (5 + k * 2.2 / bright))).astype(np.float32)
    out *= np.minimum(1, t / 0.003)
    return out * 0.5

def bell(m, dur=1.6):
    n = int(dur * SR); t = np.arange(n) / SR; f = midi(m)
    out = (np.sin(2 * np.pi * f * t) * np.exp(-t * 2.2) + 0.45 * np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 4)
           + 0.25 * np.sin(2 * np.pi * f * 3.01 * t) * np.exp(-t * 7) + 0.12 * np.sin(2 * np.pi * f * 4.2 * t) * np.exp(-t * 10))
    return (out * np.minimum(1, t / 0.002)).astype(np.float32) * 0.5

def pad_note(m, dur, detune=0.09):
    n = int(dur * SR); t = np.arange(n) / SR
    out = np.zeros((n, 2), np.float32)
    for ch, dt in ((0, -detune), (1, detune)):
        for d2 in (0, dt * 0.5):
            f = midi(m + dt + d2)
            K = int(min(28, 6000 / f))
            ph = rng.uniform(0, 2 * np.pi)
            for k in range(1, K + 1):
                out[:, ch] += (np.sin(2 * np.pi * f * k * t + ph * k) / k).astype(np.float32)
    a = np.minimum(1, t / 0.35) * np.minimum(1, (dur - t) / 0.4)
    return out * a[:, None].astype(np.float32) * 0.12

def bass_note(m, dur):
    n = int(dur * SR); t = np.arange(n) / SR; f = midi(m)
    out = np.sin(2 * np.pi * f * t) * 0.9 + np.sin(2 * np.pi * f / 2 * t) * 0.5
    for k in range(2, 7):
        out += np.sin(2 * np.pi * f * k * t) / (k * 1.6) * np.exp(-t * 6)
    e = np.minimum(1, t / 0.004) * np.minimum(1, (dur - t) / 0.02)
    return (out * e).astype(np.float32) * 0.42

def kick(level=1.0):
    n = int(0.42 * SR); t = np.arange(n) / SR
    f = 46 + 110 * np.exp(-t * 32)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t * 7.5)
    click = noise(n) * np.exp(-t * 600) * 0.25
    return ((body + click) * level).astype(np.float32)

def clap():
    n = int(0.35 * SR); t = np.arange(n) / SR
    e = np.zeros(n)
    for d in (0, 0.011, 0.022):
        e += np.exp(-np.maximum(0, t - d) * 90) * (t >= d)
    e += 0.35 * np.exp(-t * 14)
    return fft_filter((noise(n) * e).astype(np.float32), lo=900, hi=5200) * 0.9

def hat(open_=False):
    n = int((0.25 if open_ else 0.06) * SR); t = np.arange(n) / SR
    return fft_filter(noise(n) * np.exp(-t * (16 if open_ else 70)), lo=7000) * (0.32 if open_ else 0.26)

def snare():
    n = int(0.2 * SR); t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30) * 0.5
    nz = fft_filter(noise(n), lo=1500, hi=9000) * np.exp(-t * 22)
    return (tone + nz).astype(np.float32) * 0.6

# ------------------------------------------------------------------ sfx
def whoosh(dur=0.7, peak=0.6, lo=300, hi=6000):
    n = int(dur * SR); t = np.arange(n) / SR
    x = noise(n)
    out = np.zeros(n, np.float32); blk = 1024
    for i in range(0, n, blk):
        p = i / n
        c = lo * (hi / lo) ** (np.sin(np.pi * min(1, p / (peak * 2))) if p < peak else np.sin(np.pi * (0.5 + (p - peak) / (2 * (1 - peak)))))
        seg = x[i:i + blk * 2]
        out[i:i + blk] = fft_filter(seg, lo=c * 0.5, hi=c * 1.6)[:min(blk, n - i)]
    e = np.where(t < dur * peak, (t / (dur * peak)) ** 2, np.exp(-(t - dur * peak) / (dur * 0.18)))
    st = np.stack([out * e, np.roll(out, 90) * e], 1)
    return st.astype(np.float32) * 0.9

def click():
    n = int(0.03 * SR); t = np.arange(n) / SR
    return ((np.sin(2 * np.pi * 2600 * t) * 0.4 + noise(n) * 0.3) * np.exp(-t * 400)).astype(np.float32)

def pop():
    n = int(0.12 * SR); t = np.arange(n) / SR
    f = 520 + 700 * np.exp(-t * 60)
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 38) * np.minimum(1, t / 0.002)).astype(np.float32) * 0.5

def tap_s():
    n = int(0.09 * SR); t = np.arange(n) / SR
    return ((np.sin(2 * np.pi * 320 * t) * 0.7 + fft_filter(noise(n), lo=2000) * 0.25) * np.exp(-t * 55)).astype(np.float32)

def tick():
    n = int(0.05 * SR); t = np.arange(n) / SR
    return (np.sin(2 * np.pi * 1850 * t) * np.exp(-t * 120)).astype(np.float32) * 0.5

def riser(dur):
    n = int(dur * SR); t = np.arange(n) / SR
    p = t / dur
    f = 180 * (8 ** p)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.12 + np.sin(2 * np.pi * np.cumsum(f * 1.5) / SR) * 0.06
    nz = noise(n); out = np.zeros(n, np.float32); blk = 2048
    for i in range(0, n, blk):
        c = 400 * (20 ** (i / n))
        out[i:i + blk] = fft_filter(nz[i:i + blk * 2], lo=c * 0.6, hi=c * 2.5)[:min(blk, n - i)]
    e = p ** 2.2
    s = (tone + out * 0.5) * e
    return np.stack([s, np.roll(s, 120)], 1).astype(np.float32) * 0.8

def impact():
    n = int(2.2 * SR); t = np.arange(n) / SR
    f = 38 + 70 * np.exp(-t * 14)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2)
    crash = fft_filter(noise(n), lo=3000) * np.exp(-t * 3.0) * 0.35
    snap = noise(n) * np.exp(-t * 80) * 0.4
    s = (boom + crash + snap).astype(np.float32)
    return np.stack([s, s * 0.98 + np.roll(crash, 200) * 0.1], 1).astype(np.float32) * 0.85

# ------------------------------------------------------------------ reverb
def reverb(x, decay=1.8, mix=1.0):
    n = int(decay * 1.4 * SR); t = np.arange(n) / SR
    ir = np.stack([noise(n), noise(n)], 1) * np.exp(-t * 6.9 / decay)[:, None]
    ir = fft_filter(ir, lo=200, hi=7000)
    ir /= np.sqrt((ir ** 2).sum(0, keepdims=True))
    L = len(x) + n
    nfft = 1 << (L - 1).bit_length()
    out = np.fft.irfft(np.fft.rfft(x, nfft, axis=0) * np.fft.rfft(ir, nfft, axis=0), nfft, axis=0)[:len(x)]
    return (out * mix).astype(np.float32)

# ------------------------------------------------------------------ arrangement
MOODS = {
    "uplift": [(47, [59, 62, 66, 71]), (43, [55, 59, 62, 67]), (50, [57, 62, 66, 69]), (45, [57, 61, 64, 69])],
    "bright": [(50, [57, 62, 66, 69]), (45, [57, 61, 64, 69]), (47, [59, 62, 66, 71]), (43, [55, 59, 62, 67])],
    "calm":   [(50, [57, 62, 66, 69]), (47, [59, 62, 66, 71]), (43, [55, 59, 62, 67]), (45, [57, 61, 64, 69])],
    "deep":   [(38, [57, 62, 65, 69]), (46, [58, 62, 65, 70]), (43, [55, 58, 62, 67]), (45, [57, 60, 64, 69])],     # D minor
}

def compose(cues, vo_clips):
    global N, BEAT, BAR0
    dur = float(cues["duration"])
    N = int(SR * dur)
    BEAT = 60.0 / float(cues.get("bpm", 120))
    BAR0 = float(cues.get("bar0", 1.0))
    mood = cues.get("mood", "uplift")
    chords = MOODS.get(mood, MOODS["uplift"])
    calm, deep, silent = mood == "calm", mood == "deep", mood == "none"
    hits = sorted(h for h in cues.get("hits", [0.0]))
    end = float(cues.get("end") or dur - 4)
    drops = [h for h in hits if 3.0 < h < end - 0.5]
    first = drops[0] if drops else None
    barlen = 4 * BEAT
    nbars = max(1, int(round((end - BAR0) / barlen)))

    def section(t):
        if t < BAR0 + 2 * barlen:
            return "intro"
        if t >= end - 2 * barlen:
            return "build"
        if first is not None and first - 4 * barlen <= t < first:
            return "break"
        if first is not None and t >= first:
            return "full"
        if first is None and t > dur * 0.45:
            return "full"
        return "groove"

    drums, bass, music, sfx = buf(), buf(), buf(), buf()
    kicks = []
    add(sfx, impact(), 0.0, 0.8)
    add(sfx, riser(0.95), 0.05, 0.45)
    for b in range(nbars):
        t0 = bar_t(b)
        sec = section(t0)
        bass_m, tones = chords[b % 4]
        pg = {"intro": 0.8, "groove": 0.8, "break": 1.2, "full": 0.9, "build": 0.9}[sec] * (1.25 if calm else 1)
        for m in tones[:3]:
            add(music, pad_note(m, barlen + 0.05), t0, pg)
        pat = [0, 1, 2, 3, 2, 1, 2, 3, 0, 1, 2, 3, 1, 2, 3, 2]
        ag = {"intro": 0.45, "groove": 0.55, "break": 0.5, "full": 0.6, "build": 0.6}[sec] * (0.8 if calm else 1)
        step = BEAT / (2 if calm else 4)
        for i, k in enumerate(pat[: (8 if calm else 16)]):
            add(music, pluck(tones[k] + 12, 0.45, bright=(1.3 if sec in ("full", "build") else 0.9) * (0.6 if deep else 1)), t0 + i * step,
                ag * (1.0 if i % 4 == 0 else 0.7), pan=(-0.35 if i % 2 else 0.35))
        if sec != "break":
            for q in range(4):
                if calm and q % 2 == 1:
                    continue
                tk = t0 + q * BEAT
                add(drums, kick(0.7 if sec == "intro" or calm else 1.0), tk, 0.9); kicks.append(tk)
        elif first is not None and t0 < first - barlen * 0.6:
            add(drums, kick(0.6), t0, 0.7); kicks.append(t0)
        if sec in ("groove", "full", "build") and not calm:
            for q in (1, 3):
                add(drums, clap(), t0 + q * BEAT, 0.4 if deep else 0.55, pan=0.05)
        if sec in ("groove", "full", "build", "break"):
            for e in range(8):
                th = t0 + e * BEAT / 2
                if e % 2 == 1:
                    add(drums, hat(open_=(sec in ("full", "build") and not calm)), th, (0.5 if sec != "break" else 0.35) * (0.6 if calm else 1), pan=0.3)
                elif sec in ("full", "build") and not calm:
                    add(drums, hat(), th, 0.3, pan=-0.3)
        if sec not in ("break", "intro"):
            for e in range(8):
                add(bass, bass_note(bass_m if e % 4 != 3 else bass_m + 12, BEAT / 2 * 0.92), t0 + e * BEAT / 2, 0.9 * (0.7 if calm else 1))
        elif sec == "intro":
            add(bass, bass_note(bass_m, barlen), t0, 0.7)
        if sec == "full" and b % 2 == 0:
            motif = [tones[3] + 12, tones[2] + 12, tones[1] + 12, tones[2] + 12]
            for i, m in enumerate(motif):
                add(music, bell(m, 1.4), t0 + i * BEAT, 0.32, pan=(-0.2 + 0.13 * i))
    # snare rolls + risers into every hit after the opening
    for h in hits[1:]:
        a = h - 2 * BEAT * 2
        n = int((h - a) / (BEAT / 4))
        for i in range(n):
            add(drums, snare(), a + i * BEAT / 4, (0.15 + 0.5 * (i / n) ** 2) * (0.6 if calm else 1))
        add(sfx, riser(min(2.1, h - 0.2)), h - min(2.1, h - 0.2), 0.6)
        add(sfx, impact(), h, 0.55 if h < end - 0.1 else 0.9)
        add(drums, kick(1.0), h, 1.0)
    # outro: tonic add9 chord + bell arpeggio over the end card
    tail = max(2.0, dur - end)
    for m in (50, 57, 62, 65, 69, 76) if deep else (50, 57, 62, 66, 69, 76):
        add(music, pad_note(m, tail, detune=0.12), end, 1.1)
    add(bass, bass_note(38, min(3.5, tail)), end, 0.9)
    for i, m in enumerate([74, 77, 81, 86, 81, 77] if deep else [74, 78, 81, 86, 81, 78]):
        if end + 0.25 + i * 0.5 < dur - 1:
            add(music, bell(m, 2.2), end + 0.25 + i * 0.5, 0.28, pan=(-0.4 + 0.16 * i))
    # sidechain duck from kicks
    duck = np.ones(N, np.float32)
    tt = np.arange(int(0.3 * SR)) / SR
    shape = 1 - 0.55 * np.exp(-tt / 0.09)
    for k in kicks:
        i0 = int(k * SR); n = min(len(shape), N - i0)
        if n > 0:
            duck[i0:i0 + n] = np.minimum(duck[i0:i0 + n], shape[:n])
    music *= duck[:, None]; bass *= duck[:, None]
    # picture-synced effects
    for t in cues.get("whoosh", []):
        add(sfx, whoosh(0.75), t - 0.1, 0.42)
    for t in cues.get("click", []):
        add(sfx, click(), t, 0.5)
    for i, t in enumerate(cues.get("pop", [])):
        add(sfx, pop(), t, 0.3, pan=(-0.3 if i % 2 else 0.3))
    for t in cues.get("tap", []):
        add(sfx, tap_s(), t, 0.55)
    for t in cues.get("tick", []):
        add(sfx, tick(), t, 0.6)
    for t in cues.get("swipe", []):
        add(sfx, whoosh(0.4, peak=0.5, lo=800, hi=5000), t, 0.25)
    music = fft_filter(music, lo=120, hi=11000)
    wet = reverb(music * 0.5 + drums * 0.08 + sfx * 0.15, decay=2.0)
    bed = drums * 0.85 + bass * 0.9 + music * 0.8 + wet * 0.35
    fx = sfx * 0.9
    if silent:                                 # no music: only the sounds that belong to the picture
        bed = np.zeros_like(bed)
    # voiceover: duck the bed by ~9 dB under speech
    voice = buf()
    if vo_clips:
        for clip in vo_clips:
            add(voice, clip["data"], clip["t"], 1.0)
        env = np.abs(voice).max(1)
        win = int(0.25 * SR)
        env = np.convolve(env > 0.01, np.ones(win) / win, mode="same")
        env = np.clip(env * 3, 0, 1).astype(np.float32)
        bed *= (1 - 0.65 * env)[:, None]
        fx *= (1 - 0.4 * env)[:, None]
    tt = np.arange(N) / SR
    fade = np.clip((dur - tt) / 2.0, 0, 1) ** 1.5
    return (bed + fx) * fade[:, None], voice

def limiter(x, ceiling_db=-1.5, block=128, release=0.08):
    thr = 10 ** (ceiling_db / 20)
    n = len(x)
    nb = (n + block - 1) // block
    a = np.abs(x).max(1)
    pk = np.array([a[i * block:(i + 1) * block].max(initial=0) for i in range(nb)])
    need = np.minimum(1, thr / np.maximum(pk, 1e-9))
    need = np.minimum(need, np.r_[need[1:], 1])
    g = np.empty(nb); cur = 1.0
    rel = np.exp(-block / (release * SR))
    for i in range(nb):
        cur = need[i] if need[i] < cur else need[i] + (cur - need[i]) * rel
        g[i] = cur
    gs = np.interp(np.arange(n), np.arange(nb) * block + block / 2, g)
    return (x * gs[:, None]).astype(np.float32)

def write_wav(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())

def read_wav(path):
    with wave.open(path, "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        a = np.frombuffer(w.readframes(n), np.int16).astype(np.float32) / 32768
    a = a.reshape(-1, ch)
    if sr != SR:
        idx = np.arange(0, len(a), sr / SR)
        a = np.stack([np.interp(idx, np.arange(len(a)), a[:, c]) for c in range(ch)], 1)
    return a if ch == 2 else np.repeat(a, 2, 1)

def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def loudness(path):
    """(integrated LUFS, true peak dBFS) measured by ffmpeg's ebur128 filter."""
    r = subprocess.run([ffmpeg(), "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    I = float(re.search(r"I:\s+(-?[\d.]+) LUFS", tail).group(1))
    m = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    tp = float(m.group(1)) if m and m.group(1) != "-inf" else -99.0
    return I, tp

def make(cues_path, out_path, target=-14.0):
    cues = json.load(open(cues_path, encoding="utf-8"))
    clips = []
    for v in cues.get("vo", []):
        if v.get("wav") and os.path.exists(v["wav"]):
            clips.append({"t": v["t"], "data": read_wav(v["wav"]).astype(np.float32) * float(v.get("gain", 1.0))})
    bed, voice = compose(cues, clips)
    pk = np.abs(bed).max() + 1e-9
    bed = bed / pk * 0.7
    if clips:
        voice = voice / (np.abs(voice).max() + 1e-9) * 0.75
    gain = 1.0
    for _ in range(4):                        # normalise to the target loudness (limiter trims peaks)
        mix = limiter((bed + voice) * gain, -1.5)
        write_wav(out_path, mix)
        I, tp = loudness(out_path)
        if abs(I - target) < 0.4:
            break
        gain *= 10 ** ((target - I) / 20)
    print(f"{out_path}: {I:.1f} LUFS, true peak {tp:.1f} dBFS")
    return I, tp

if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    make(os.path.join(d, "out", "cues.json"), os.path.join(d, "out", "score.wav"))
