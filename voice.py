"""Reads the script aloud. Writes voice.wav and timing.json, with the start and end of every word.

Usage:  voice-kokoro\\Scripts\\python.exe voice.py script.yaml out
"""
import json, pathlib, sys
import numpy as np, soundfile as sf, yaml
import norsktale, timing
from speak import SR as KOKORO, Speaker

spec = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
GAP = spec["voice"].get("gap", 0.10)                                 # pause between beats, in seconds
voice = norsktale.current(spec["voice"]); new = voice["name"] in norsktale.voices(); name, speed, speaker = voice["name"], voice.get("speed", 1), Speaker()
SR, made = KOKORO, {}
if new:                                                              # already read aloud by norsktale.py
    made = json.load(open(out / "tale.json", encoding="utf-8")); SR = sf.info(out / "tale" / next(iter(made.values()))).samplerate

def whole(words, end):
    """Kokoro sometimes leaves out a time in English. The neighbours decide it."""
    for n, w in enumerate(words):
        if w["start"] is None: w["start"] = words[n - 1]["end"] if n else 0.0
        if w["end"] is None: w["end"] = next((x["start"] for x in words[n + 1:] if x["start"] is not None), end)
    return words

def read(beat):
    if not new: return speaker.say(beat["voice"], name, speed)
    a, _ = sf.read(out / "tale" / made[beat["id"]], dtype="float32")
    try:
        guide, words = speaker.say(beat["voice"], "no_lars" if name.startswith("no_") else "am_fenrir", 1.0); words = whole(words, len(guide) / KOKORO); loud = np.where(np.abs(guide) > 0.012)[0]; i, j = max(0, loud[0] - 480), min(len(guide), loud[-1] + 1200)
        words = [{**w, "start": max(0, w["start"] - i / KOKORO), "end": max(0, w["end"] - i / KOKORO)} for w in words]
        return a, timing.carry(words, guide[i:j], KOKORO, a, SR)
    except (SystemExit, Exception) as e:
        print(f"WARNING: rough word times in scene {beat['id']}: {e}", flush=True); return a, timing.spread(beat["voice"], len(a) / SR)

audio, beats, t = [], [], 0.0
for beat in spec["beats"]:
    a, words = read(beat)
    loud = np.where(np.abs(a) > 0.012)[0]                            # trim silence at both ends
    i, j = max(0, loud[0] - SR // 50), min(len(a), loud[-1] + SR // 20)
    for n, w in enumerate(words):                                    # Kokoro sometimes leaves out a time
        if w["start"] is None: w["start"] = words[n - 1]["end"] if n else i / SR
        if w["end"] is None: w["end"] = next((x["start"] for x in words[n + 1:] if x["start"] is not None), len(a) / SR)
    for w in words:
        w["start"] = round(t + max(0, w["start"] - i / SR), 3)
        w["end"] = round(t + w["end"] - i / SR, 3)
    length = (j - i) / SR
    beats.append({"id": beat["id"], "start": round(t, 3), "end": round(t + length, 3), "words": words})
    audio += [a[i:j], np.zeros(int(GAP * SR), np.float32)]
    t += length + GAP

wav = np.concatenate(audio)
sf.write(out / "voice.wav", wav, SR)
json.dump({"duration": round(len(wav) / SR, 3), "beats": beats}, open(out / "timing.json", "w"), indent=1)
print(f"{len(wav) / SR:.2f} s, {sum(len(b['words']) for b in beats)} words")
