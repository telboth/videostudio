"""Runs the whole pipeline and makes a finished video.

Usage:  voice-kokoro\\Scripts\\python.exe run.py <folder> [draft]
The folder holds script.yaml. With a scene.py too, it becomes a 3D video made in Blender.
Without scene.py it becomes a slide video: AI pictures, screenshots, bullet lists and flow diagrams.
'draft' gives a small, quick version.
'images' stops when the AI pictures are made (slide videos only).
'clips' stops when the living scenes are made. A draft uses those that exist, and the still picture for the rest.
"""
import json, os, pathlib, shutil, subprocess, sys, threading, time
import norsktale
from media import find_ffmpeg

root = pathlib.Path(__file__).resolve().parent
os.chdir(root)
project = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
draft = "draft" in sys.argv[2:]
script, scene, out = project / "script.yaml", project / "scene.py", project / "out"
options, fps, name = (["3", "40", "8"], "10", "draft.mp4") if draft else ([], "30", "video.mp4")
blender = os.environ.get("BLENDER", r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

find_ffmpeg()

def step(name, cmd, required=True):
    print(f"\n=== {name} ===", flush=True)
    t = time.time()
    failed = subprocess.run([str(c) for c in cmd]).returncode != 0
    if failed and required: sys.exit(f"STOPPED: {name} failed, see the message above.")
    print(f"--- {name}: {'FAILED' if failed else 'ok'}, {time.time() - t:.0f} s", flush=True)
    return not failed

def python(env): return root / env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

def slides():
    missing = [n for n in (script, "voice.py", "norsktale.py", "timing.py", "slides.py", "media.py", "image.py", "clip.py", "kontroll.py", "writer.py", "Poppins-ExtraBold.ttf", python("studio"), python("voice-kokoro")) if not pathlib.Path(n).exists()]
    if missing: sys.exit(f"Missing files: {', '.join(map(str, missing))}")
    if not shutil.which("ffmpeg"): sys.exit("ffmpeg not found. Open a new terminal and try again.")
    step("1/5 Check the script", [python("studio"), "slides.py", project, "jobs"])
    if json.load(open(out / "jobs.json", encoding="utf-8")):
        step("2/5 AI pictures", [python("image-flux"), "image.py", "--batch", out / "jobs.json"])
    else: print("\n=== 2/5 AI pictures: nothing new to make ===")
    if json.load(open(out / "voice.json", encoding="utf-8")).get("check", True):
        for n in (1, 2, 3):                                          # Claude looks, wrong pictures are made again, at most twice
            if not step(f"2/5 Check of the pictures, round {n}", [python("studio"), "kontroll.py", project, n], required=False): print("WARNING: pictures not checked"); break
            if not json.load(open(out / "jobs.json", encoding="utf-8")): break
            step("2/5 New AI pictures", [python("image-flux"), "image.py", "--batch", out / "jobs.json"])
    if "images" in sys.argv[2:]: print("\nDONE: pictures are ready"); return
    clips = json.load(open(out / "clips.json", encoding="utf-8"))
    if draft: print(f"\n=== 3/5 Living scenes: {len(clips)} not made yet, the still picture is used in the draft ===")
    elif clips:
        if not step("3/5 Living scenes", [python("image-flux"), "clip.py", "--batch", out / "clips.json"], required="clips" in sys.argv[2:]):
            print("WARNING: living scenes could not be made, the still pictures are used instead")
    else: print("\n=== 3/5 Living scenes: nothing new to make ===")
    if "clips" in sys.argv[2:]: print("\nDONE: living scenes are ready"); return
    if norsktale.current(json.load(open(out / "voice.json", encoding="utf-8")))["name"] in norsktale.voices():
        step("4/5 Voice", [python("voice-voxcpm"), "norsktale.py", "film", out / "used.yaml", out])      # sound first, then the time of every word
        step("4/5 Word times", [python("voice-kokoro"), "voice.py", out / "used.yaml", out])
    else: step("4/5 Voice", [python("voice-kokoro"), "voice.py", out / "used.yaml", out])
    step("5/5 Video", [python("studio"), "slides.py", project, "frozen", *(["draft"] if draft else [])])
    print(f"\nDONE: {(out / name).resolve()}")

if script.exists() and not scene.exists():
    slides(); sys.exit()

# Check everything before starting
missing = [n for n in (script, scene, "voice.py", "kit.py", "finish.py", "Poppins-ExtraBold.ttf") if not pathlib.Path(n).exists()]
if missing: sys.exit(f"Missing files: {', '.join(map(str, missing))}")
if not pathlib.Path(blender).exists(): sys.exit(f"Blender not found: {blender}")
if not shutil.which("ffmpeg"): sys.exit("ffmpeg not found. Open a new terminal and try again.")

peak, done = [0, 0], threading.Event()
def watch_gpu():
    """Highest load and memory on the NVIDIA card while Blender renders."""
    while not done.wait(1):
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True).stdout.splitlines()[0].split(",")
            peak[0], peak[1] = max(peak[0], int(r[0])), max(peak[1], int(r[1]))
        except (OSError, ValueError, IndexError):
            return

step("1/3 Voice", [sys.executable, "voice.py", script, out])
watcher = threading.Thread(target=watch_gpu, daemon=True); watcher.start()
# OpenGL can crash on laptops with two graphics cards, so Vulkan goes first. Force one with BLENDER_BACKEND.
backends = [os.environ["BLENDER_BACKEND"]] if "BLENDER_BACKEND" in os.environ else ["vulkan", "opengl"]
for backend in backends:
    if (out / "frames").exists(): shutil.rmtree(out / "frames")      # old frames would end up in the new video
    if step(f"2/3 Render ({backend})", [blender, "--gpu-backend", backend, "-b", "--factory-startup", "--python-exit-code", "1",
            "-P", scene, "--", out / "timing.json", out, *options], required=False): break
else:
    sys.exit("STOPPED: Blender failed with every backend. Run diagnose.py.")
done.set(); watcher.join()
print(f"NVIDIA peak during render: {peak[0]} % load, {peak[1]} MiB")
for n, f in enumerate(sorted((out / "frames").iterdir()), 1): f.rename(f.with_name(f"{n:04d}{f.suffix}"))   # drafts skip frames
step("3/3 Captions and export", [sys.executable, "finish.py", out, fps, name])

subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out / name), "-vf", "fps=2,scale=216:-1,tile=10x9",
                "-frames:v", "1", "-update", "1", str(out / "contact.png")])
print(f"\nDONE: {(out / name).resolve()}")
