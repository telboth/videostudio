"""Reads the same text with several voices, so they can be compared. Started by app.py.

Usage:  voice-kokoro\\Scripts\\python.exe samples.py request.json
"""
import json, os, sys
import numpy as np, soundfile as sf
from speak import SR, Speaker

r, speaker = json.load(open(sys.argv[1], encoding="utf-8")), Speaker()
for n, job in enumerate(r["jobs"], 1):
    a, _ = speaker.say(r["text"], job["voice"], r["speed"])
    loud = np.abs(a) > 0.012; level = np.sqrt(np.mean(a[loud] ** 2)) if loud.any() else 1
    a = a * min(0.12 / level, 0.95 / max(np.abs(a).max(), 1e-6))     # same loudness, otherwise the loudest seems best
    part = job["file"] + ".part"; sf.write(part, a, SR, format="WAV"); os.replace(part, job["file"])
    print(f"DONE {n}/{len(r['jobs'])}: {job['voice']}", flush=True)
