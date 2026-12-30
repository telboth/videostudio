import json, os, subprocess, sys, pathlib
root = pathlib.Path(__file__).resolve().parent
out = pathlib.Path(sys.argv[1]); fps = sys.argv[2] if len(sys.argv) > 2 else "30"; name = sys.argv[3] if len(sys.argv) > 3 else "video.mp4"
fonts = os.path.relpath(root, out.resolve()).replace("\\", "/")
ext = next((out / "frames").iterdir()).suffix
timing = json.load(open(out / "timing.json")); end = timing["duration"]
stamp = lambda t: f"{int(t // 3600)}:{int(t // 60) % 60:02d}:{t % 60:05.2f}"
YELLOW, WHITE = r"{\c&H3FE0FF&}", r"{\c&HFFFFFF&}"                   # ASS colours are blue-green-red

groups = []
for beat in timing["beats"]:
    fresh = True
    for w in beat["words"]:
        if fresh or len(groups[-1]) == 3 or groups[-1][-1]["word"][-1] in ".,!?:": groups.append([])
        groups[-1].append(w); fresh = False

events = []
for n, g in enumerate(groups):
    stop = groups[n + 1][0]["start"] if n + 1 < len(groups) else end
    for i, w in enumerate(g):
        until = g[i + 1]["start"] if i + 1 < len(g) else stop
        line = " ".join((YELLOW if k == i else WHITE) + x["word"].strip(".,:").upper() for k, x in enumerate(g))
        events.append(f"Dialogue: 0,{stamp(w['start'])},{stamp(until)},Cap,,0,0,0,,{line}")

(out / "captions.ass").write_text(f"""[Script Info]
PlayResX: 1080
PlayResY: 1920
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV
Style: Cap,Poppins ExtraBold,106,&H00FFFFFF,&H00201410,0,1,8,3,2,40,40,400
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
""" + "\n".join(events), encoding="utf-8")

subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", fps, "-i", f"frames/%04d{ext}", "-i", "voice.wav",
    "-vf", f"crop=trunc(iw/2)*2:trunc(ih/2)*2,ass=captions.ass:fontsdir={fonts}", "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000",
    "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
    "-movflags", "+faststart", "-t", str(end), name], cwd=out, check=True)
print("wrote", out / name)
