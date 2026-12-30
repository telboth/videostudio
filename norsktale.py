"""The voices from VoxCPM2, Norwegian and the user's own, which also read English (no_kari in Norwegian films is en_kari in English ones): four designed ones in stemmer\\stemmer.json, and those the user has added in stemmer\\egne.json.

Used by app.py, run.py and voice.py for the list of voices. Started on its own to read aloud:
        voice-voxcpm\\Scripts\\python.exe norsktale.py film out\\used.yaml out          one sound file per scene in out\\tale, and tale.json
        voice-voxcpm\\Scripts\\python.exe norsktale.py samples voices\\request.json    the same text with several voices
"""
import hashlib, json, os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent
PLACE, SPELLING, OLD_SPELLING = ROOT / "stemmer", ROOT / "stemmer" / "uttale.txt", ROOT / "norsk" / "uttale.txt"
PYTHON = ROOT / "voice-voxcpm" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
OWN = PLACE / "egne.json"                                             # own voices never leave this PC, so they have a list of their own
OLD = {"no_ingrid": "Ingrid, norsk kvinne", "no_lars": "Lars, norsk mann"}
LOUD = -18.0                                                         # LUFS, the same for every voice and every scene

def voices():
    """{name: {title, file, text, replaces, pace}} for the voices this model reads, or {} when it is not installed. Own voices are there twice, once for each language."""
    if not PYTHON.exists() or not (PLACE / "stemmer.json").exists(): return {}
    mine = owned(); all_ = {**json.loads((PLACE / "stemmer.json").read_text(encoding="utf-8")), **mine, **{twin(n, "en"): {**x, "pace": x.get("pace_en")} for n, x in mine.items()}}
    return {n: x for n, x in all_.items() if (PLACE / x["file"]).exists()}

def twin(name, tongue):
    """The same own voice in the other language."""
    return tongue + "_" + name.split("_", 1)[1]

def owned():
    """The voices the user has added."""
    try: return json.loads(OWN.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def keep(all_):
    PLACE.mkdir(exist_ok=True); part = OWN.with_suffix(".part"); part.write_text(json.dumps(all_, ensure_ascii=False, indent=1), encoding="utf-8"); os.replace(part, OWN)

SHORTEST, LONGEST = 8, 30                                           # seconds of speech in a recording
def prepare(sound):
    """Makes a recording ready: silence at both ends removed, at most 30 seconds, usual loudness. Returns (wav, seconds, advice, error)."""
    with tempfile.TemporaryDirectory() as d:
        raw, cut, out = (os.path.join(d, n) for n in ("raw", "cut.wav", "out.wav")); pathlib.Path(raw).write_bytes(sound)
        def loud(f): return {k: float(m[1]) for k in ("mean", "max") if (m := re.search(k + r"_volume: (-?[\d.]+) dB", ffmpeg("-i", f, "-af", "volumedetect", "-vn", "-f", "null", "-")))}
        try:
            before = loud(raw); quiet = min(-30.0, before.get("mean", -99) - 18)      # what counts as silence follows the recording itself
            trim = f"silenceremove=start_periods=1:start_threshold={quiet:.0f}dB:start_silence=0.15"
            ffmpeg("-i", raw, "-vn", "-ac", 1, "-ar", 48000, "-af", f"highpass=f=60,{trim},areverse,{trim},areverse,atrim=0:{LONGEST}", "-c:a", "pcm_s16le", cut)
            seconds = max(0, os.path.getsize(cut) - 78) / 96000
            if before.get("max", -99) < -40 or seconds < 0.5: return None, seconds, [], "Opptaket er nesten stille. Sjekk at riktig mikrofon er valgt."
            if seconds < SHORTEST: return None, seconds, [], f"Opptaket har bare {seconds:.0f} sekunder tale. Det må være minst {SHORTEST}, og gjerne 20."
            found = re.findall(r"I:\s+(-?[\d.]+) LUFS", ffmpeg("-i", cut, "-af", "ebur128", "-f", "null", "-")); gain = min(30.0, LOUD - float(found[-1])) if found else 0
            ffmpeg("-i", cut, "-af", f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false:latency=true", "-c:a", "pcm_s16le", out)
        except SystemExit: return None, 0, [], "Lydfilen kunne ikke leses. Bruk WAV, MP3 eller M4A."
        advice = []
        if before.get("max", 0) > -0.1 and before.get("mean", -99) > -16: advice.append("Lyden er trolig for høy og kan være forvrengt. Gå litt lenger fra mikrofonen.")
        if before.get("mean", 0) < -38: advice.append("Opptaket er svakt. Lyden er skrudd opp, men da blir også støyen høyere. Gå gjerne nærmere mikrofonen.")
        if seconds < 15: advice.append("Opptaket er kort. 20 til 30 sekunder gir en likere stemme.")
        return pathlib.Path(out).read_bytes(), seconds, advice, None

def add(title, wav):
    """Adds a voice from a recording that is ready. Returns its name."""
    mark = hashlib.sha1(wav + os.urandom(4)).hexdigest()[:8]; short = re.sub(r"[^a-z0-9]+", "-", title.lower().translate(str.maketrans({"æ": "ae", "ø": "o", "å": "a"}))).strip("-")[:20]; name = f"no_{short or 'stemme'}-{mark}"
    PLACE.mkdir(exist_ok=True); (PLACE / f"{name[3:]}.wav").write_bytes(wav)
    keep({**owned(), name: {"title": f"{title}, egen stemme", "file": f"{name[3:]}.wav", "text": "", "replaces": None, "pace": None}}); return name

def drop(name):
    """Removes an own voice for good, with the recording and the samples."""
    all_ = owned(); look = all_.pop(name, None)
    if look: keep(all_); [p.unlink(missing_ok=True) for p in (PLACE / look["file"], *(ROOT / "voices").glob(f"{name}-*.wav"), *(ROOT / "voices").glob(f"{twin(name, 'en')}-*.wav"))]

def titles(): return {n: x["title"] for n, x in voices().items() if n.startswith("no_")} or OLD
def english(): return {n: x["title"] for n, x in voices().items() if n.startswith("en_")}

def current(voice):
    """Videos made with Lars or Ingrid get the new voice that took over. Tempo 0.95 suited the old ones, the new ones read calmly already."""
    have = voices(); new = next((n for n, x in have.items() if x.get("replaces") == voice["name"]), None)
    if voice["name"].startswith("en_") and voice["name"] not in have: return {**voice, "name": "am_fenrir"}      # an own voice that was deleted, in an English film
    if not new and have and voice["name"].startswith("no_") and voice["name"] not in have and voice["name"] not in OLD: return {**voice, "name": next(iter(have))}      # an own voice that was deleted
    return {**voice, "name": new, "speed": 1.0 if voice.get("speed", 1) == 0.95 else voice.get("speed", 1)} if new else voice

def pace(name):
    """Words per minute at tempo 1."""
    return voices().get(name, {}).get("pace") or (165 if name.startswith(("no_", "en_")) else 195)

def pronunciations(path):
    """Own spellings for words the voice gets wrong. One per line: dashboard = dæsjbård"""
    if not path.exists(): return {}
    pairs = (l.split("=", 1) for l in path.read_text(encoding="utf-8").splitlines() if "=" in l and not l.lstrip().startswith("#"))
    return {a.strip().lower(): b.strip() for a, b in pairs if a.strip() and b.strip()}

def respell(word, own):
    m = re.match(r"(\W*)(.*?)(\W*)$", word, re.S); low = m[2].lower(); new = own.get(low)
    if not new:                                                      # laptopen, serverne ... follow the word itself
        new = next((own[low[:-len(e)]] + e for e in ("ens", "enes", "ene", "ne", "en", "et", "er", "s", "n") if low.endswith(e) and low[:-len(e)] in own), None)
    if not new and re.search(r"[-/]", m[2]):                         # pie-diagram, Pie/Doughnut: each part on its own
        parts = re.split(r"([-/])", m[2]); fixed = [respell(p, own) if p not in ("", "-", "/") else p for p in parts]; new = "".join(fixed) if fixed != parts else None
    return m[1] + new + m[3] if new else word

def correct(pairs, replace=True):
    """Puts words in the list of pronunciations. Returns those that were added or changed."""
    old = SPELLING.read_text(encoding="utf-8") if SPELLING.exists() else ""; have = pronunciations(SPELLING); done = {}
    for word, says in pairs.items():
        word, says = " ".join(str(word).split()), " ".join(str(says).split())
        if not re.fullmatch(r"[^\W_][\w'’./-]{0,39}", word) or not re.fullmatch(r"[^\W\d_](?:[^\W\d_]|['’ -]){0,59}", says) or have.get(word.lower()) == says or (word.lower() in have and not replace): continue
        done[word] = says
    if done:
        gone = {w.lower() for w in done}; keep = [l for l in old.splitlines() if l.lstrip().startswith("#") or "=" not in l or l.split("=", 1)[0].strip().lower() not in gone]
        SPELLING.parent.mkdir(exist_ok=True); part = SPELLING.with_suffix(".part"); part.write_text("\n".join(keep + [f"{w} = {x}" for w, x in done.items()]) + "\n", encoding="utf-8"); os.replace(part, SPELLING)
    return done

def pieces(text, most=300):
    """Whole sentences together, but not so much at a time that the voice loses its way."""
    out = [""]
    for s in re.split(r"(?<=[.!?…])\s+", " ".join(text.split())):
        if out[-1] and len(out[-1]) + len(s) > most: out.append("")
        out[-1] = f"{out[-1]} {s}".strip()
    return out

def ffmpeg(*args):
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, **extra)
    if r.returncode: sys.exit(f"STOPPED: ffmpeg could not finish the voice. {r.stderr.strip().splitlines()[-1:]}")
    return r.stderr

def finish(a, sr, target, speed):
    """Tempo without changing the pitch, then the same loudness for all."""
    import soundfile as sf
    raw, part = f"{target}.raw.wav", f"{target}.part.wav"; sf.write(raw, a, sr); tempo = f"atempo={speed}," if abs(speed - 1) > 0.001 else ""
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", ffmpeg("-i", raw, "-af", f"{tempo}apad=pad_dur=0.5,ebur128", "-f", "null", "-")); now = float(found[-1]) if found else LOUD
    gain = min(24.0, LOUD - now) if now > -60 else 0.0
    ffmpeg("-i", raw, "-af", f"{tempo}volume={gain:.2f}dB,alimiter=limit=0.89:level=false:latency=true", "-ar", sr, "-ac", 1, "-c:a", "pcm_s16le", part)
    os.replace(part, target); os.remove(raw)

class Reader:
    def __init__(self):
        import torch
        from voxcpm import VoxCPM
        from media import find_ffmpeg
        if not find_ffmpeg(): sys.exit("ffmpeg not found. Open a new terminal and try again.")
        if not torch.cuda.is_available(): print("WARNING: no graphics card found, the voice will be slow", flush=True)
        self.model = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False); self.sr = self.model.tts_model.sample_rate      # no compiler on Windows
        self.torch, self.all, self.own = torch, voices(), pronunciations(SPELLING)
    def read(self, text, name, seed):
        import numpy as np
        look = self.all[name]; ref = str(PLACE / look["file"]); more = {"prompt_wav_path": ref, "prompt_text": look["text"]} if look.get("text") else {}
        self.torch.manual_seed(seed)
        a = np.asarray(self.model.generate(text=" ".join(respell(w, self.own if name.startswith("no_") else {}) for w in text.split()), reference_wav_path=ref, cfg_value=2.0, inference_timesteps=10, **more), np.float32).reshape(-1)
        loud = np.where(np.abs(a) > max(0.004, 0.02 * float(np.abs(a).max(initial=0))))[0]
        return a[max(0, loud[0] - self.sr // 50): loud[-1] + self.sr // 20] if len(loud) else a[:0]
    def say(self, text, name, speed, target, reading=1):
        import numpy as np
        parts = []
        for piece in pieces(text):
            expected = 0.6 + len(piece) / ((self.all[name].get("pace") or 165) * 6.2 / 60); tries = []
            for n in range(3):                                       # now and then the voice stops too early or goes on talking
                a = self.read(piece, name, reading * 1000 + n); off = abs(np.log(max(len(a) / self.sr, 0.01) / expected)); tries.append((off, n, a))
                if off < np.log(1.9) or re.search(r"\d", piece) and len(a) / self.sr > expected * 0.6 and len(a) / self.sr < expected * 4: break
                print(f"The voice read '{piece[:40]}' in {len(a) / self.sr:.1f} s, about {expected:.1f} s was expected. Trying again.", flush=True)
            parts += [min(tries)[2], np.zeros(int(0.35 * self.sr), np.float32)]
        a = np.concatenate(parts[:-1])
        if not len(a): sys.exit(f"The voice gave no sound for: {text[:60]}")
        finish(a, self.sr, target, speed)

def signature(beat, voice):
    """The same scene, voice and tempo gives the same file, so only what has changed is read again."""
    look = voices()[voice["name"]]; own = pronunciations(SPELLING) if voice["name"].startswith("no_") else {}; text = " ".join(respell(w, own) for w in beat["voice"].split()); f = PLACE / look["file"]
    return hashlib.sha1(json.dumps([text, voice["name"], voice.get("speed", 1), beat.get("reading", 1), look.get("text"), f.stat().st_size, LOUD]).encode()).hexdigest()[:12]

def film(used, out):
    import yaml
    spec = yaml.safe_load(open(used, encoding="utf-8")); voice = current(spec["voice"]); place = pathlib.Path(out) / "tale"; place.mkdir(parents=True, exist_ok=True)
    files = {b["id"]: place / f"{signature(b, voice)}.wav" for b in spec["beats"]}; todo = [b for b in spec["beats"] if not files[b["id"]].exists()]
    print(f"{len(todo)} of {len(files)} scenes to read", flush=True); reader = Reader() if todo else None
    for n, b in enumerate(todo, 1):
        reader.say(b["voice"], voice["name"], voice.get("speed", 1), files[b["id"]], b.get("reading", 1)); print(f"PROGRESS {100 * n // len(todo)} %", flush=True)
    for p in sorted(place.glob("*.wav"), key=lambda p: p.stat().st_mtime)[:-300]:
        if p not in files.values(): p.unlink(missing_ok=True)
    (pathlib.Path(out) / "tale.json").write_text(json.dumps({i: p.name for i, p in files.items()}), encoding="utf-8")

def samples(request):
    r = json.load(open(request, encoding="utf-8")); reader = Reader(); usual = reader.own
    for n, job in enumerate(r["jobs"], 1):
        reader.own = {**usual, **{w.lower(): x for w, x in job.get("own", {}).items()}}      # a pronunciation that is only being tried
        reader.say(r["text"], job["voice"], r["speed"], job["file"])
        mine, me, field = owned(), twin(job["voice"], "no"), "pace" if job["voice"].startswith("no_") else "pace_en"
        if me in mine and not mine[me].get(field) and len(r["text"].split()) >= 10:      # how fast a new voice reads decides how much text fits in a film
            import soundfile as sf
            mine[me][field] = round(min(260, max(90, len(r["text"].split()) / sf.info(job["file"]).duration / r["speed"] * 60))); keep(mine)
        print(f"DONE {n}/{len(r['jobs'])}: {job['voice']}", flush=True)

if __name__ == "__main__":
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    film(*sys.argv[2:4]) if sys.argv[1] == "film" else samples(sys.argv[2])
