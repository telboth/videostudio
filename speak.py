"""Text to speech with a time for every word. Used by voice.py and samples.py.

English: Kokoro-82M, voices such as am_fenrir. Norwegian: Canora Norwegian, voices no_ingrid and no_lars, files in norsk\\.
The newer Norwegian voices are in norsktale.py. They give no word times, so voice.py finds those by comparing with Lars.
"""
import ctypes, difflib, pathlib, re, sys
import numpy as np, torch
from norsktale import OLD_SPELLING, SPELLING, pronunciations, respell

SR, REPO = 24000, "hexgrad/Kokoro-82M"
ROOT = pathlib.Path(__file__).resolve().parent
NORSK = ROOT / "norsk"

class Espeak:
    """Calls the espeak-ng library that came with Kokoro, so the separate program is not needed."""
    def __init__(self, voice):
        import espeakng_loader
        self.lib = ctypes.CDLL(espeakng_loader.get_library_path())
        self.lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        self.lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]
        self.lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
        if self.lib.espeak_Initialize(2, 0, espeakng_loader.get_data_path().encode(), 0) <= 0: raise RuntimeError("espeak-ng could not start")
        if self.lib.espeak_SetVoiceByName(voice.encode()): raise RuntimeError(f"espeak-ng has no voice '{voice}'")
    def __call__(self, chunks):
        out = []
        for c in chunks:
            p, parts = ctypes.c_char_p(c.encode("utf-8")), []
            while p.value: parts.append((self.lib.espeak_TextToPhonemes(ctypes.byref(p), 1, 2) or b"").decode("utf-8").strip())   # UTF-8 in, IPA out
            out.append(" ".join(x for x in parts if x))
        return out

class English:
    def __init__(self, accent, model=None):
        from kokoro import KPipeline
        self.pipe = KPipeline(lang_code=accent, repo_id=REPO, model=model or True); self.model = self.pipe.model     # a = American, b = British
    def say(self, text, voice, speed):
        audio, words, shift = [], [], 0.0
        for part in self.pipe(text, voice=voice, speed=speed):       # long texts come in several parts
            for k in part.tokens:
                start, stop = (None if x is None else x + shift for x in (k.start_ts, k.end_ts))
                joined = words and not words[-1]["space"]
                if not any(c.isalnum() for c in k.text):             # punctuation belongs to the word before
                    if words: words[-1]["word"] += k.text; words[-1]["space"] = bool(k.whitespace)
                elif joined:                                         # second half of a split word
                    words[-1].update(word=words[-1]["word"] + k.text, end=stop, space=bool(k.whitespace))
                else: words.append({"word": k.text, "start": start, "end": stop, "space": bool(k.whitespace)})
            if words: words[-1]["space"] = True
            audio.append(np.asarray(part.audio)); shift += len(part.audio) / SR
        for w in words: del w["space"]
        return np.concatenate(audio), words

class Norwegian:
    def __init__(self):
        missing = [f for f in ("canora-norwegian.pth", "config.json", "g2p_no.py", "ingrid.pt", "lars.pt") if not (NORSK / f).exists()]
        if missing: sys.exit(f"The Norwegian voice is not complete. Missing in {NORSK}: {', '.join(missing)}")
        from kokoro import KModel
        sys.path.insert(0, str(NORSK)); import g2p_no
        g2p_no.Espeak = Espeak; self.g2p, self.own, self.packs = g2p_no.NorwegianG2P(), {**pronunciations(OLD_SPELLING), **pronunciations(SPELLING)}, {}
        self.model = KModel(repo_id=REPO, config=str(NORSK / "config.json"), model=str(NORSK / "canora-norwegian.pth")).to("cuda" if torch.cuda.is_available() else "cpu").eval()
    def respell(self, word): return respell(word, self.own)
    def sound(self, text): return self.g2p(text)[0]
    def say(self, text, voice, speed):
        if voice not in self.packs: self.packs[voice] = torch.load(NORSK / f"{voice.split('_', 1)[1]}.pt", weights_only=True, map_location="cpu")
        parts = [""]
        for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):   # the model takes about 500 sounds at a time
            if parts[-1] and len(self.sound(parts[-1] + " " + sentence)) > 380: parts.append("")
            parts[-1] = (parts[-1] + " " + sentence).strip()
        audio, words, shift = [], [], 0.0
        for part in parts:
            shown = part.split(); spoken = [self.respell(w) for w in shown]; ps = self.sound(" ".join(spoken))
            if not ps: continue
            if len(ps) > 510: sys.exit(f"A sentence is too long for the voice, please split it: {part[:60]}...")
            out = self.model(ps, self.packs[voice][len(ps) - 1], speed, return_output=True)
            clock = (np.concatenate([[0], np.cumsum(out.pred_dur.numpy())]) - 3).clip(0) / 40        # one step is 1/40 s, the first is silence
            for w, (a, b) in zip(shown, align(ps, [self.sound(w) for w in spoken])):
                if any(c.isalnum() for c in w): words.append({"word": w, "start": float(clock[a + 1]) + shift, "end": float(clock[b + 1]) + shift})
                elif words: words[-1]["word"] += w
            a = out.audio.numpy(); audio.append(a); shift += len(a) / SR
        if not audio: sys.exit(f"Nothing to say in: {text[:60]}")
        return np.concatenate(audio), words

def align(whole, single):
    """Finds each word in the sounds of the whole sentence. A word may become several ("2009") and sound a little different in context."""
    keep = lambda s: [(i, c) for i, c in enumerate(s) if c.isalpha() and c not in "ˈˌː"]
    long = keep(whole); short, edges = "", [0]
    for s in single: short += "".join(c for _, c in keep(s)); edges.append(len(short))
    spots, last = {0: 0, len(short): len(long)}, 0
    for m in difflib.SequenceMatcher(None, short, "".join(c for _, c in long), autojunk=False).get_matching_blocks():
        for k in range(m.size): spots[m.a + k] = m.b + k
    known = sorted(spots); at = [int(round(np.interp(e, known, [spots[k] for k in known]))) for e in edges]
    out = []
    for a, b in zip(at, at[1:]):
        a = max(a, last); b = max(b, min(a + 1, len(long))); last = b
        first = long[min(a, len(long) - 1)][0]; end = long[min(b, len(long)) - 1][0] + 1
        while end < len(whole) and whole[end] == "ː": end += 1
        while first > 0 and whole[first - 1] in "ˈˌ": first -= 1
        out.append((first, end))
    return out

class Speaker:
    """Loads each model once and picks the right one from the name of the voice."""
    def __init__(self): self.loaded = {}
    def say(self, text, voice, speed=1.0):
        kind = "no" if voice.startswith("no_") else voice[0]
        if kind not in self.loaded:
            other = next((s.model for k, s in self.loaded.items() if k != "no"), None)
            self.loaded[kind] = Norwegian() if kind == "no" else English(kind, other)
        return self.loaded[kind].say(text, voice, speed)
