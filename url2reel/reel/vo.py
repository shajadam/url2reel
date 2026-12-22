"""Optional voiceover with edge-tts (free Microsoft neural voices; needs internet, sends the script text to the service).

Each scene's "vo" line in storyboard.json becomes one clip placed at the scene start + vo_at (default 0.35 s).
Writes out/vo/NN.wav and adds the paths to out/cues.json so score.py mixes them and ducks the music.

Voices: en-IN-NeerjaNeural, en-IN-PrabhatNeural, en-US-AriaNeural, en-GB-RyanNeural, ml-IN-SobhanaNeural,
ml-IN-MidhunNeural, hi-IN-SwaraNeural ... (python3 -m edge_tts --list-voices)
"""
import json, os, subprocess, sys, wave

def ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def wav_len(p):
    with wave.open(p, "rb") as w:
        return w.getnframes() / w.getframerate()

def make(d, voice="en-IN-NeerjaNeural", rate="+0%"):
    out = os.path.join(d, "out")
    cues_p = os.path.join(out, "cues.json")
    tl = json.load(open(os.path.join(out, "timeline.json"), encoding="utf-8"))["scenes"]
    cues = json.load(open(cues_p, encoding="utf-8"))
    vdir = os.path.join(out, "vo")
    os.makedirs(vdir, exist_ok=True)
    problems = []
    for v in cues.get("vo", []):
        i = v["scene"]
        mp3 = os.path.join(vdir, f"{i:02d}.mp3")
        wav = os.path.join(vdir, f"{i:02d}.wav")
        r = subprocess.run([sys.executable, "-m", "edge_tts", "--voice", voice, "--rate", rate, "--text", v["text"],
                            "--write-media", mp3], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not os.path.exists(mp3):
            raise SystemExit("edge-tts failed: " + (r.stderr or r.stdout)[-400:])
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", mp3, "-ar", "48000", "-ac", "2", wav], check=True)
        v["wav"] = wav
        L = wav_len(wav)
        scene_room = tl[i]["start"] + tl[i]["dur"] - v["t"] - 0.2
        nxt = [c["t"] for c in cues["vo"] if c["t"] > v["t"]]
        film_end = tl[-1]["start"] + tl[-1]["dur"]
        # a line may run on across a cut, but must end before the next line and before the film ends
        room = (min(nxt) - v["t"] - 0.2) if nxt else (film_end - v["t"] - 0.3)
        note = "  (runs on into the next scene)" if scene_room < L <= room else ""
        print(f"  scene {i} ({tl[i]['type']}): {L:.2f}s, scene has {scene_room:.2f}s{note}  {v['text']!r}")
        if L > room:
            what = "the next line starts" if nxt else "the film ends"
            problems.append(f"scene {i} line is {L - room:.2f}s too long ({what} first): shorten it, raise --rate, or lengthen the scene")
    json.dump(cues, open(cues_p, "w", encoding="utf-8"), indent=1)
    for p in problems:
        print("WARNING:", p)
    return problems

if __name__ == "__main__":
    make(sys.argv[1], *(sys.argv[2:]))
