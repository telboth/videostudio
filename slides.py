"""Turns script.yaml, timing.json and pictures into a finished video. No 3D and no graphics card needed.

Usage:  studio\\Scripts\\python.exe slides.py <folder> [draft]        normally started by run.py
        studio\\Scripts\\python.exe slides.py <folder> jobs           checks the script and lists missing AI pictures
"""
import hashlib, os, pathlib, subprocess, sys, shutil, time
import cv2, json, numpy as np, yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import stiler
from media import find_ffmpeg, is_video, probe

ROOT = pathlib.Path(__file__).resolve().parent
SIZES = {"landscape": (1920, 1080), "portrait": (1080, 1920)}
THEME = {"background": "#101B33", "panel": "#F6F3EA", "ink": "#14203A", "accent": "#2BB3B1", "highlight": "#FFC83D", "title": "#F6F3EA"}
GHOST = 0.16                                                         # how visible an item is before it is mentioned
LEAD, FADE, TAIL = 0.15, 0.3, 0.7                                    # seconds: picture before voice (more when the pause is long), cross-fade, end

# ---------- the script ----------
def load(folder):
    spec = yaml.safe_load(open(folder / "script.yaml", encoding="utf-8"))
    ids = [b["id"] for b in spec["beats"]]
    if len(set(ids)) != len(ids): sys.exit("Two scenes have the same id in script.yaml.")
    for b in spec["beats"]:
        if sum(k in b for k in ("image", "file", "points", "flow")) != 1:
            sys.exit(f"Scene '{b['id']}' needs exactly one of: image, file, points, flow.")
    if spec.get("format", "landscape") not in SIZES: sys.exit("format must be landscape or portrait.")
    return spec

def full_prompt(picture, style):
    """Combines motif and style. A style with {} has the motif put there, so the style can come first. That steers the model much harder."""
    return style.replace("{}", picture) if "{}" in (style or "") else ", ".join(x for x in (picture, style) if x)

def checks(folder):
    """What Claude said about the pictures: {name of the first picture: {ok, reason, image, motion, seed}}. See kontroll.py."""
    try: return json.loads((folder / "images" / "kontroll.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def save_checks(folder, known):
    (folder / "images").mkdir(exist_ok=True); part = folder / "images" / "kontroll.part"; part.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8"); part.replace(folder / "images" / "kontroll.json")

def image_jobs(folder, spec):
    """The AI pictures this script needs. The name depends on the wording, so only changed pictures are made again. A description Claude has improved goes before the one in the script."""
    w, h = {"landscape": (1920, 1088), "portrait": (1088, 1920)}[spec.get("format", "landscape")]
    jobs, known = [], checks(folder)
    for b in spec["beats"]:
        if "image" in b:
            def name(motif, seed): return f"{b['id']}-" + hashlib.sha1(f"{full_prompt(motif, spec.get('style'))}|{seed}|{w}x{h}".encode()).hexdigest()[:8] + ".png"
            motif, seed, motion = b["image"], b.get("seed", 1), str(b.get("motion") or "").strip(); origin = name(motif, seed); c = known.get(origin, {})
            if c.get("image"): motif, seed, motion = c["image"], c.get("seed", seed), (c.get("motion") or motion) if motion else ""
            jobs.append({"id": b["id"], "prompt": full_prompt(motif, spec.get("style")), "seed": seed, "width": w, "height": h, "file": str((folder / "images" / name(motif, seed)).resolve()), "origin": origin, "motif": motif, "motion": motion})
    return jobs

def clip_jobs(folder, spec):
    """Image scenes with 'motion' become short films that start from the AI picture. A new picture or a new motion gives a new name."""
    pictures = {j["id"]: j for j in image_jobs(folder, spec)}; jobs, known = [], checks(folder)
    for b in spec["beats"]:
        if "image" in b and pictures[b["id"]]["motion"]:
            j = pictures[b["id"]]
            if known.get(j["origin"], {}).get("ok") is False: continue      # a picture that is wrong is not worth a film
            prompt = f"{j['prompt'].rstrip('. ')}. {j['motion'].rstrip('.')}. Calm scene, everything else stays completely still."
            take = int(b.get("take", 1)); tag = hashlib.sha1((f"{pathlib.Path(j['file']).name}|{prompt}" + (f"|{take}" if take > 1 else "")).encode()).hexdigest()[:8]
            prompt += " An empty, quiet place without people. Nobody comes in, no hands, nothing new appears."
            jobs.append({"id": b["id"], "picture": j["file"], "prompt": prompt, "seed": j["seed"] + take - 1, "file": str((folder / "clips" / f"{b['id']}-{tag}.mp4").resolve())})
    return jobs

# ---------- drawing ----------
def font(size): return ImageFont.truetype(str(ROOT / "Poppins-ExtraBold.ttf"), int(size))

def wrap(string, f, width):
    lines = [""]
    for w in string.split():
        trial = (lines[-1] + " " + w).strip()
        if f.getlength(trial) <= width or not lines[-1]: lines[-1] = trial
        else: lines.append(w)
    return lines

def fitted(string, size, width, max_lines):
    """Largest font, up to 'size', where the text fits."""
    while True:
        f = font(size); lines = wrap(string, f, width)
        if (len(lines) <= max_lines and max(map(f.getlength, lines)) <= width) or size < 18: return f, lines
        size *= 0.94

def label(string, size, width, colour, max_lines=2, centre=False):
    """Text as a transparent picture."""
    f, lines = fitted(string, size, width, max_lines); step = int(f.size * 1.22)
    im = Image.new("RGBA", (int(width), step * len(lines) + int(f.size * 0.25)), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    for i, l in enumerate(lines): d.text((width / 2 if centre else 0, i * step), l, font=f, fill=colour, anchor="ma" if centre else "la")
    return im

def panel(w, h, colour, radius, shadow=22):
    """Rounded box with a soft shadow. The picture is 'shadow * 2' larger on every side."""
    m = shadow * 2; im = Image.new("RGBA", (int(w) + 2 * m, int(h) + 2 * m), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((m, m + shadow // 2, m + w, m + h + shadow // 2), radius, fill=(0, 0, 0, 120))
    im = im.filter(ImageFilter.GaussianBlur(shadow * 0.7)); ImageDraw.Draw(im).rounded_rectangle((m, m, m + w, m + h), radius, fill=colour)
    return im, m

def arr(im):
    a = np.asarray(im.convert("RGBA")); return a[..., 2::-1].copy(), a[..., 3].copy()

def paste(frame, layer, x, y, alpha=1.0):
    """Blend a layer onto the frame, cut off at the edges."""
    rgb, a = layer; H, W = frame.shape[:2]; h, w = a.shape; x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if alpha <= 0 or x0 >= x1 or y0 >= y1: return
    part = frame[y0:y1, x0:x1]; s = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
    m = cv2.merge([cv2.convertScaleAbs(a[s], alpha=alpha)] * 3)
    cv2.add(cv2.multiply(part, 255 - m, scale=1 / 255), cv2.multiply(rgb[s], m, scale=1 / 255), dst=part)

def ease(x): x = min(max(x, 0), 1); return 1 - (1 - x) ** 3
def smooth(x): x = min(max(x, 0), 1); return x * x * (3 - 2 * x)

# ---------- scene types: each returns a function that draws the scene at time t (seconds into the scene) ----------
def backdrop(W, H, theme):
    base = np.array(Image.new("RGB", (1, 1), theme["background"]))[0, 0, ::-1].astype(np.float32)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32); glow = np.clip(1.25 - np.hypot((x / W - .5) * 1.1, y / H - .3), .55, 1.25)
    noise = np.random.default_rng(1).uniform(-.8, .8, (H, W, 1))     # avoids visible bands in the gradient
    return np.clip(base * glow[..., None] * 1.15 + noise, 0, 255).astype(np.uint8)

def picture(beat, path, W, H, length, index, theme, **_):
    """Full-screen picture with a slow zoom."""
    im = cv2.imread(str(path)); h, w = im.shape[:2]; cover = max(W / w, H / h)
    def draw(t):
        p = t / length; z = cover * (1.02 + 0.09 * (p if index % 2 == 0 else 1 - p)); drift = (p - .5) * 0.02 * W * (-1) ** index
        return cv2.warpAffine(im, np.float32([[z, 0, W / 2 - z * w / 2 + drift], [0, z, H / 2 - z * h / 2]]), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return draw

def colours(film, picture):
    """The video model makes colours hard and dark. This gives the film the light and colours of the picture it was made from."""
    a, b = (cv2.meanStdDev(cv2.cvtColor(cv2.resize(x, (320, 180), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB)) for x in (film, picture))
    steps = np.arange(256, dtype=np.float32); lut = np.zeros((1, 256, 3), np.uint8)
    for c in range(3):
        gain = float(np.clip(b[1][c, 0] / max(a[1][c, 0], 1), 0.5, 1.5)); lut[0, :, c] = np.clip((steps - a[0][c, 0]) * gain + b[0][c, 0], 0, 255).round()
    return lambda im: cv2.cvtColor(cv2.LUT(cv2.cvtColor(im, cv2.COLOR_BGR2LAB), lut), cv2.COLOR_LAB2BGR)

def living(beat, path, W, H, length, index, clip, **_):
    """Full-screen film made from the AI picture. Slowed down a little if the voice takes longer, then it glides to a stop."""
    w, h, seconds = probe(clip); rate = 24; count = max(2, round(seconds * rate)); speed = min(1.0, max(0.6, seconds / length)); cover = max(W / w, H / h)
    still = cv2.imread(str(path)); state = {"ff": None, "n": -1, "two": [None, None], "fix": None}; end = (count - 1) / rate; soft = 0.8                 # seconds of film used for stopping
    def frame(n):
        if state["ff"] is None:
            state["ff"] = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(clip), "-an", "-vf", f"fps={rate}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL); READERS.append(state["ff"])
        while state["n"] < n:
            data = state["ff"].stdout.read(w * h * 3)
            if len(data) < w * h * 3:
                if state["two"][1] is None: sys.exit(f"Scene '{beat['id']}': the film {clip} cannot be read.")
                state["two"][0] = state["two"][1]; state["n"] = n; break
            state["two"] = [state["two"][1], fix(np.frombuffer(data, np.uint8).reshape(h, w, 3))]; state["n"] += 1
        return state["two"]
    def fix(im):
        if state["fix"] is None: state["fix"] = colours(im, still)       # one setting for the whole film, so nothing flickers
        return state["fix"](im)
    def draw(t):
        s = t * speed; late = s - (end - soft)
        if late > 0: late = min(late, 2 * soft); s = end - soft + late - late * late / (4 * soft)
        n = min(int(s * rate), count - 2); before, after = frame(n + 1); k = min(1.0, s * rate - n)
        im = after if before is None or k > 0.98 else before if k < 0.02 else cv2.addWeighted(before, 1 - k, after, k, 0)
        z = cover * (1.01 + 0.04 * (t / length if index % 2 == 0 else 1 - t / length))
        return cv2.warpAffine(im, np.float32([[z, 0, W / 2 - z * w / 2], [0, z, H / 2 - z * h / 2]]), (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    return draw

def screenshot(beat, path, W, H, length, theme, floor, **_):
    """Own picture, shown whole. With 'focus' the view moves in and marks the area."""
    bg = backdrop(W, H, theme); src = Image.open(path).convert("RGB"); pad = 0.05 * min(W, H)
    title = arr(label(beat["title"], 0.055 * min(W, H) * 1.1, W - 4 * pad, theme["title"], 2, True)) if beat.get("title") else None
    top = pad + (title[1].shape[0] + pad * .4 if title else 0)
    fit = min((W - 2 * pad) / src.width, (floor - top - pad * .5) / src.height); sw, sh = src.width * fit, src.height * fit
    left, up = (W - sw) / 2, top + (floor - pad * .5 - top - sh) / 2
    K = 2                                                            # drawn at double size, so it stays sharp when zoomed
    card, m = panel(sw * K, sh * K, "white", 14 * K, 20 * K); mask = Image.new("L", (int(sw * K), int(sh * K)), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw * K - 1, sh * K - 1), 14 * K, fill=255); card.paste(src.resize(mask.size, Image.LANCZOS), (m, m), mask)
    fx = beat.get("focus")
    if fx:
        ring = Image.new("RGBA", card.size, (0, 0, 0, 0)); x, y, w, h = fx[0] * sw * K + m, fx[1] * sh * K + m, fx[2] * sw * K, fx[3] * sh * K
        ImageDraw.Draw(ring).rounded_rectangle((x, y, x + w, y + h), 12 * K, outline=theme["highlight"], width=6 * K); ring = arr(ring)
        zoom = min(1.6, max(1.0, 0.9 * min(W / (fx[2] * sw), (floor - pad) / (fx[3] * sh))))
        def place(centre, size, low, high):                          # centre the marked area, but never show empty space beside the picture
            want = (low + high) / 2 - centre * size * zoom
            return min(low, max(high - size * zoom, want)) if size * zoom > high - low else (low + high - size * zoom) / 2
        left2, up2 = place(fx[0] + fx[2] / 2, sw, pad, W - pad), place(fx[1] + fx[3] / 2, sh, pad, floor - pad * .5)
    veil = np.zeros((H, W), np.uint8); veil[:] = (np.clip((np.arange(H) - floor) / (0.02 * H), 0, 1) * 235).astype(np.uint8)[:, None]; veil = (bg, veil)     # keeps captions readable
    card = arr(card)
    def draw(t):
        f = bg.copy(); enter = ease(t / 0.45); p = smooth((t - length * 0.3) / 0.9) if fx else 0
        z, x, y = (1 + (zoom - 1) * p, left + (left2 - left) * p, up + (up2 - up) * p) if fx else (1, left, up)
        s = z / K; tx, ty = x - m * s, y - m * s + (1 - enter) * 60
        M = np.float32([[s, 0, tx], [0, s, ty]])
        def put(layer, alpha):
            if alpha <= 0: return
            paste(f, (cv2.warpAffine(layer[0], M, (W, H), flags=cv2.INTER_AREA if s < .75 else cv2.INTER_LINEAR), cv2.warpAffine(layer[1], M, (W, H), flags=cv2.INTER_LINEAR)), 0, 0, alpha)
        put(card, enter)
        if fx: put(ring, smooth((t - length * 0.3 - 0.5) / 0.3))
        if p > 0: paste(f, veil, 0, 0, p)
        if title: paste(f, title, 2 * pad, pad, enter * (1 - (smooth((t - length * 0.3) / 0.5) if fx and zoom > 1.05 else 0)))
        return f
    return draw

def pointer(size):
    """A mouse pointer as a layer, with the tip in the upper left corner."""
    K = 4; im = Image.new("RGBA", (int(size * .75) * K, int(size * 1.1) * K), (0, 0, 0, 0)); d = ImageDraw.Draw(im); u = size * K / 20
    shape = [(1, 1), (1, 17), (5, 13.4), (7.6, 19.2), (10.4, 18), (7.9, 12.4), (13, 12.2)]; shape = [(x * u, y * u) for x, y in shape]
    d.polygon(shape, fill="black"); d.line([*shape, *shape[:2]], fill="white", width=int(1.3 * u), joint="curve"); return arr(im.resize((im.width // K, im.height // K), Image.LANCZOS))

def said_at(name, words, length, last):
    """When the narrator says the name of the button: its last word for a click, its first for the rest. Otherwise a little before the middle."""
    clean = lambda s: "".join(c for c in s.lower() if c.isalnum()); keys = [k for k in map(clean, str(name).split()) if len(k) > 1 and k not in ("og", "or", "and", "til", "the", "to", "for", "en", "et", "på", "som", "av")]
    said = [(clean(w), t) for w, t in words]; best = []
    for i, (w, _) in enumerate(said):
        if any(w.startswith(k) for k in keys):
            found = [j for j in range(i, min(i + len(keys) + 2, len(said))) if any(said[j][0].startswith(k) for k in keys)]
            if len(found) > len(best): best = found
    return said[best[-1 if last else 0]][1] if best else length * 0.4

def demo(beat, path, W, H, length, words, theme, floor, start, **_):
    """A step in a program: moves in, the pointer glides to the button, clicks, and the window changes to what it looked like afterwards."""
    step = beat["step"]; bg = backdrop(W, H, theme); read = lambda p: cv2.cvtColor(np.asarray(Image.open(p).convert("RGB")), cv2.COLOR_RGB2BGR); before = read(path); h, w = before.shape[:2]
    then = path.parent / (pathlib.PurePath(str(step.get("after") or "")).name or "-"); after = read(then) if step.get("after") and then.exists() else before
    if after.shape != before.shape: after = cv2.resize(after, (w, h), interpolation=cv2.INTER_AREA)
    wide = W > H; pad = (0.03 if wide else 0.04) * min(W, H); room = (W - 2 * pad, floor - 1.6 * pad)
    fit = min(room[0] / w, room[1] / h); cw, ch = (int(w * fit), int(h * fit)) if wide else (int(room[0]), int(min(room[1], room[0] * 1.15)))      # upright films show a part of the window, moved to where it happens
    left, top = int((W - cw) / 2), int(pad + (room[1] - ch) / 2); card, m = panel(cw, ch, "white", 12, 20); card = arr(card); mask = Image.new("L", (cw, ch), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw - 1, ch - 1), 12, fill=255); mask = np.asarray(mask).copy()
    action, box, spot = step.get("action", "click"), step.get("place"), step.get("point"); target = spot or ([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2] if box else None); end = step.get("end") or ([box[2], box[3]] if box else target)
    pull = 0.9 if action == "drag" else 0; act = min(max(said_at(step.get("say", ""), words, length, action == "click") + 0.25, 1.5), max(1.5, length - 1.6 - pull)); done = act + pull      # when it happens, and when it is finished
    base = max(cw / w, ch / h); area = [(b * n) for b, n in zip((box[2] - box[0], box[3] - box[1]), (w, h))] if box else (w, h)
    near = base if not target else max(base, min(base * (2.1 if wide else 2.6), 0.42 * cw / max(area[0], 1), 0.5 * ch / max(area[1], 1))); centre = [(target[0] + (end[0] if pull else target[0])) / 2 * w, (target[1] + (end[1] if pull else target[1])) / 2 * h] if target else [w / 2, h / 2]
    show = pointer(0.05 * H if wide else 0.032 * H); begin = start or (0.55, 0.6)
    def camera(t):
        k = smooth((t - (act - 1.3)) / 0.9) * (1 - 0.999 * smooth((t - done - 0.7) / 0.9) * (length - done > 1.7)); z = np.exp(np.log(base) + (np.log(near) - np.log(base)) * k)
        home = (w / 2, h / 2) if wide else (centre[0], centre[1]); keep = lambda c, n, size: min(max(c, size / z / 2), n - size / z / 2) if size / z < n else n / 2
        return z, keep(home[0] + (centre[0] - home[0]) * k, w, cw), keep(home[1] + (centre[1] - home[1]) * k, h, ch)
    def draw(t):
        f = bg.copy(); z, x, y = camera(t); M = np.float32([[z, 0, cw / 2 - z * x], [0, z, ch / 2 - z * y]]); k = smooth((t - done - 0.12) / 0.25); how = cv2.INTER_AREA if z < 0.8 else cv2.INTER_CUBIC
        view = cv2.warpAffine(before if k < 1 else after, M, (cw, ch), flags=how, borderMode=cv2.BORDER_REPLICATE)
        if 0 < k < 1: view = cv2.addWeighted(view, 1 - k, cv2.warpAffine(after, M, (cw, ch), flags=how, borderMode=cv2.BORDER_REPLICATE), k, 0)
        at = lambda p: (p[0] * w * z + M[0, 2], p[1] * h * z + M[1, 2]); line = max(3, int(0.0045 * min(W, H)))
        glow = smooth((t - act + 0.7) / 0.3) * (1 - smooth((t - done - 0.35) / 0.3))
        if box and glow > 0:
            a, b = at(box[:2]), at(box[2:]); g = line + 3; over = view.copy(); colour = tuple(int(theme["highlight"].lstrip("#")[i:i + 2], 16) for i in (4, 2, 0)); cv2.rectangle(over, (int(a[0] - g), int(a[1] - g)), (int(b[0] + g), int(b[1] + g)), colour, line * 2, cv2.LINE_AA); view = cv2.addWeighted(over, glow, view, 1 - glow, 0)
        if target and (action in ("click", "drag") or spot):
            go = smooth((t - (act - 1.1)) / 0.95); here = [begin[i] + (target[i] - begin[i]) * go for i in (0, 1)]
            if pull and t > act: q = smooth((t - act) / pull); here = [target[i] + (end[i] - target[i]) * q for i in (0, 1)]
            p = at(here); since = t - act
            for late in (0, 0.22) if step.get("double") else (0,):
                q = (since - late) / 0.45
                if 0 < q < 1: over = view.copy(); cv2.circle(over, (int(p[0]), int(p[1])), int((0.012 + 0.035 * ease(q)) * H), (46, 114, 228), line, cv2.LINE_AA); view = cv2.addWeighted(over, 1 - q, view, q, 0)
            paste(view, show, p[0], p[1])
        paste(f, card, left - m, top - m); paste(f, (view, mask), left, top); return f
    return draw

READERS = []                                                         # ffmpeg programs that read recordings
def pace(clip, scene):
    """How much faster a recording is played, so it is finished when the voice is. Never slower than normal and never more than twice as fast."""
    return min(2.0, max(1.0, clip / max(scene - 0.6, 0.5)))

def recording(beat, path, W, H, length, theme, floor, fps, **_):
    """Own screen recording in a frame. 'trim: [from, to]' in seconds picks a part. The last frame stays if the voice takes longer."""
    size = probe(path.resolve())
    if not size: sys.exit(f"Scene '{beat['id']}': {path.name} is not a video that can be read.")
    vw, vh, total = size; a, b = beat.get("trim") or (0, total); a, b = max(0.0, float(a)), min(total, float(b))
    if b - a < 0.2: a, b = 0.0, total
    bg = backdrop(W, H, theme); pad = 0.05 * min(W, H); title = arr(label(beat["title"], 0.06 * min(W, H), W - 4 * pad, theme["title"], 2, True)) if beat.get("title") else None
    top = pad + (title[1].shape[0] + pad * .4 if title else 0); fit = min((W - 2 * pad) / vw, (floor - top - pad * .5) / vh); w, h = int(vw * fit) // 2 * 2, int(vh * fit) // 2 * 2
    left, up = int((W - w) / 2), int(top + (floor - pad * .5 - top - h) / 2); card, m = panel(w, h, "white", 14, 20); card = arr(card)
    mask = Image.new("L", (w, h), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), 14, fill=255); mask = np.asarray(mask).copy()
    state = {"n": -1, "frame": None, "ff": None}; DELAY = 0.3
    def frame(n):
        if state["ff"] is None:
            state["ff"] = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(path.resolve()), "-an", "-vf",
                f"setpts=(PTS-STARTPTS)/{pace(b - a, length):.4f},fps={fps},scale={w}:{h}:flags=lanczos", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL); READERS.append(state["ff"])
        while state["n"] < n:
            data = state["ff"].stdout.read(w * h * 3)
            if len(data) < w * h * 3:
                if state["frame"] is None: sys.exit(f"Scene '{beat['id']}': no pictures could be read from {path.name}.")
                break                                                # the recording is over, keep the last frame
            state["frame"] = np.frombuffer(data, np.uint8).reshape(h, w, 3); state["n"] += 1
        return state["frame"]
    def draw(t):
        f = bg.copy(); enter = ease(t / 0.45); y = up + (1 - enter) * 60; paste(f, card, left - m, y - m, enter)
        paste(f, (frame(max(0, int((t - DELAY) * fps))), mask), left, y, enter)
        if title: paste(f, title, 2 * pad, pad, enter)
        return f
    return draw

def cue_times(items, words, length):
    """An item appears when one of its words is spoken. Otherwise the items are spread evenly."""
    clean = lambda s: "".join(c for c in s.lower() if c.isalnum()); times, last = [], -1.0
    for i, item in enumerate(items):
        keys = {clean(w) for w in item.split() if len(clean(w)) >= 4}
        same = lambda w: any(w == k or (min(len(w), len(k)) >= 5 and (w.startswith(k) or k.startswith(w))) for k in keys)      # also "server" and "serveren"
        hit = next((t for w, t in words if t > last and same(clean(w))), None)
        if hit is None: hit = max(last + 0.3, length * (i + 0.5) / (len(items) + 0.5))
        times.append(hit); last = hit
    return times

def points(beat, W, H, length, words, theme, floor, **_):
    bg = backdrop(W, H, theme); u = min(W, H); side = 0.09 * W if W > H else 0.07 * W; items = [str(p) for p in beat["points"]]
    title = arr(label(beat.get("title", ""), u * 0.085, W - 2 * side, theme["title"], 2)) if beat.get("title") else None
    top = u * 0.09 + (title[1].shape[0] + u * 0.03 if title else 0); gap = u * 0.028; room = floor - top - u * 0.03
    height = min((room - gap * (len(items) - 1)) / len(items), u * (0.17 if W > H else 0.2)); rows = []
    y = top + (room - height * len(items) - gap * (len(items) - 1)) / (2 if W < H else 3)
    for i, item in enumerate(items):
        im, m = panel(W - 2 * side, height, theme["panel"], height * 0.24); d = ImageDraw.Draw(im); r = height * 0.3; cx, cy = m + height * 0.52, m + height / 2
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=theme["accent"]); d.text((cx, cy), str(i + 1), font=font(r * 1.15), fill="white", anchor="mm")
        txt = label(item, height * 0.33, W - 2 * side - height * 1.3, theme["ink"], 2); im.alpha_composite(txt, (int(m + height * 1.02), int(cy - txt.height / 2 + height * 0.02)))
        rows.append((arr(im), side - m, y - m)); y += height + gap
    cues = cue_times(items, words, length)
    def draw(t):
        f = bg.copy()
        if title: paste(f, title, side, u * 0.09, ease(t / 0.4))
        for (layer, x, yy), c in zip(rows, cues): p = ease((t - c + 0.1) / 0.35); paste(f, layer, x + (1 - p) * 24, yy, max(p, GHOST * ease(t / 0.6)))
        return f
    return draw

def flow(beat, W, H, length, words, theme, floor, **_):
    """Boxes with arrows, side by side in landscape and stacked in portrait. Dots travel along the arrows."""
    bg = backdrop(W, H, theme); u = min(W, H); items = [str(p) for p in beat["flow"]]; n = len(items); side = 0.06 * W; wide = W > H
    title = arr(label(beat.get("title", ""), u * 0.085, W - 2 * side, theme["title"], 2, True)) if beat.get("title") else None
    top = u * 0.09 + (title[1].shape[0] + u * 0.03 if title else 0); room = floor - top - u * 0.03
    if wide: link = W * 0.075; bw = min((W - 2 * side - link * (n - 1)) / n, W * 0.3); bh = min(room * 0.6, bw * 0.72)
    else: link = H * 0.055; bh = min((room - link * (n - 1)) / n, H * 0.14); bw = W * 0.72
    total = (bw if wide else bh) * n + link * (n - 1); boxes = []
    for i, item in enumerate(items):
        a = ((W if wide else room) - total) / 2 + i * ((bw if wide else bh) + link); x, y = (a, top + (room - bh) / 2) if wide else ((W - bw) / 2, top + a)
        im, m = panel(bw, bh, theme["panel"], u * 0.03); d = ImageDraw.Draw(im); d.rounded_rectangle((m, m, m + bw, m + bh), u * 0.03, outline=theme["accent"], width=int(u * 0.008))
        txt = label(item, u * 0.058, bw * 0.84, theme["ink"], 3, True); im.alpha_composite(txt, (int(m + bw * 0.08), int(m + bh / 2 - txt.height / 2))); boxes.append((arr(im), m, x, y))
    cues = cue_times(items, words, length); colour = tuple(int(c) for c in np.array(Image.new("RGB", (1, 1), theme["accent"]))[0, 0, ::-1]); hot = tuple(int(c) for c in np.array(Image.new("RGB", (1, 1), theme["highlight"]))[0, 0, ::-1])
    pt = lambda x, y: (int(x * 16), int(y * 16)); thick = max(2, int(u * 0.009))
    def draw(t):
        f = bg.copy()
        if title: paste(f, title, side, u * 0.09, ease(t / 0.4))
        for i in range(n - 1):
            p = ease((t - cues[i + 1] + 0.25) / 0.35); _, _, x, y = boxes[i]
            if p <= 0: continue
            a, b, ln = (x + bw + link * .14, y + bh / 2, link * .72) if wide else (x + bw / 2, y + bh + link * .14, link * .72); e = ln * p; h = thick * 2.6
            tip = (a + e, b) if wide else (a, b + e); back = (tip[0] - h * 1.3, b) if wide else (a, tip[1] - h * 1.3)
            cv2.line(f, pt(a, b), pt(*back), colour, thick, cv2.LINE_AA, 4)
            head = [tip, (back[0], b - h), (back[0], b + h)] if wide else [tip, (a - h, back[1]), (a + h, back[1])]
            cv2.fillPoly(f, [np.array([pt(*q) for q in head], np.int32)], colour, cv2.LINE_AA, 4)
            if t > cues[-1] + 0.5:
                q = ((t - cues[-1] - 0.5) * 0.9 - i * 0.25) % 1.0; c = (a + ln * q, b) if wide else (a, b + ln * q); cv2.circle(f, pt(*c), int(thick * 1.25 * 16), hot, -1, cv2.LINE_AA, 4)
        for (layer, m, x, y), c in zip(boxes, cues): p = ease((t - c + 0.1) / 0.35); paste(f, layer, x - m, y - m + (1 - p) * 14, max(p, GHOST * ease(t / 0.6)))
        return f
    return draw

# ---------- captions ----------
def captions(timing, W, H):
    stamp = lambda t: f"{int(t // 3600)}:{int(t // 60) % 60:02d}:{t % 60:05.2f}"
    wide = W > H; most, letters = (6, 38) if wide else (3, 22); size, margin = (60, 58) if wide else (92, 330); groups = []
    for beat in timing["beats"]:
        fresh = True
        for w in beat["words"]:
            if fresh or len(groups[-1]) == most or groups[-1][-1]["word"][-1] in ".,!?:" or sum(len(x["word"]) + 1 for x in groups[-1]) + len(w["word"]) > letters: groups.append([])
            groups[-1].append(w); fresh = False
    ev = []
    for n, g in enumerate(groups):
        stop = min(groups[n + 1][0]["start"] if n + 1 < len(groups) else 1e9, g[-1]["end"] + 0.4)
        for i, w in enumerate(g):
            line = " ".join((r"{\c&H3DC8FF&}" if k == i else r"{\c&HFFFFFF&}") + x["word"].strip(".,:") for k, x in enumerate(g))
            ev.append(f"Dialogue: 0,{stamp(w['start'])},{stamp(g[i + 1]['start'] if i + 1 < len(g) else stop)},Cap,,0,0,0,,{line}")
    return f"""[Script Info]
PlayResX: {W}
PlayResY: {H}
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV
Style: Cap,Poppins ExtraBold,{size},&H00FFFFFF,&H00201410,0,1,{5 if wide else 7},2,2,40,40,{margin}
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
""" + "\n".join(ev)

# ---------- putting it together ----------
def deliver(out, name, keep):
    """Puts a finished film in place. An earlier film in full quality is moved to out/tidligere, so nothing is lost."""
    new, film = out / name.replace(".mp4", ".part.mp4"), out / name; script = film.with_suffix(".yaml")
    try:
        if keep and film.exists():
            old = out / "tidligere"; old.mkdir(exist_ok=True); stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(film.stat().st_mtime))
            if not (old / f"{stamp}.mp4").exists():
                if script.exists(): shutil.copy2(script, old / f"{stamp}.yaml")
                shutil.move(film, old / f"{stamp}.mp4")
        os.replace(new, film)
    except PermissionError:                                          # Windows: the old film is being played
        film = out / f"video-{time.strftime('%Y%m%d-%H%M%S')}.mp4" if keep else out / f"draft-{time.strftime('%Y%m%d-%H%M%S')}.mp4"; os.replace(new, film)
        print(f"WARNING: film in use. The new one is saved as {film}"); return film, False
    return film, True

def render(folder, draft=False, frozen=False):
    find_ffmpeg()
    spec = yaml.safe_load((folder / "out" / "used.yaml").read_text(encoding="utf-8")) if frozen else load(folder); out = folder / "out"; timing = json.load(open(out / "timing.json")); theme = {**THEME, **stiler.theme(spec.get("style"), folder), **spec.get("theme", {})}
    W, H = SIZES[spec.get("format", "landscape")]; fps = 15 if draft else 30; show = spec.get("captions", True)
    floor = H * (0.84 if W > H else 0.74) if show else H * 0.95      # captions live below this line
    pictures = {j["id"]: j["file"] for j in image_jobs(folder, spec)}; clips = {j["id"]: j["file"] for j in clip_jobs(folder, spec) if pathlib.Path(j["file"]).exists()}; marks = [0.0] + [b["start"] - min(0.8, max(LEAD, 0.35 * (b["start"] - a["end"]))) for a, b in zip(timing["beats"], timing["beats"][1:])] + [timing["beats"][-1]["end"] + TAIL]
    paths = [pictures.get(b["id"]) or (folder / b["file"] if "file" in b else None) for b in spec["beats"]]
    for b, path in zip(spec["beats"], paths):                        # better to stop now than in the middle of a long film
        if path and not pathlib.Path(path).exists(): sys.exit(f"Scene '{b['id']}': picture not found: {path}")
        if path and is_video(path) and not probe(pathlib.Path(path).resolve()): sys.exit(f"Scene '{b['id']}': {pathlib.Path(path).name} is not a video that can be read.")
    def prepare(i):
        b, tb, path = spec["beats"][i], timing["beats"][i], paths[i]
        kind = living if b["id"] in clips else picture if "image" in b else recording if "file" in b and is_video(path) else demo if "file" in b and b.get("step") else screenshot if "file" in b else points if "points" in b else flow
        earlier = next((x["step"] for x in reversed(spec["beats"][:i]) if x.get("step") and (x["step"].get("point") or x["step"].get("end"))), None); start = earlier and (earlier.get("end") or earlier.get("point"))      # the pointer goes on from where it was
        return kind(b, start=start, path=pathlib.Path(path) if path else path, W=W, H=H, length=marks[i + 1] - marks[i], index=i, theme=theme, floor=floor, fps=fps, clip=clips.get(b["id"]), words=[(w["word"], w["start"] - marks[i]) for w in tb["words"]])
    name = "draft.mp4" if draft else "video.mp4"; (out / "captions.ass").write_text(captions(timing, W, H), encoding="utf-8")
    fonts = os.path.relpath(ROOT, out.resolve()).replace("\\", "/"); vf = ([f"ass=captions.ass:fontsdir={fonts}"] if show else []) + (["scale=iw/2:-2"] if draft else [])
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-i", "voice.wav",
           *(["-vf", ",".join(vf)] if vf else []), "-af", "loudnorm=I=-14:TP=-1.5,apad", "-ar", "48000", "-c:v", "libx264", "-preset", "veryfast" if draft else "medium",
           "-crf", "26" if draft else "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{marks[-1]:.3f}", name.replace(".mp4", ".part.mp4")]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=out); total = round(marks[-1] * fps); i = 0; count = len(spec["beats"]); before, now = None, prepare(0)      # only two scenes in memory, so the length does not matter
    try:
        for n in range(total):
            t = n / fps
            while t >= marks[i + 1] and i + 1 < count: i += 1; before, now = now, prepare(i)
            frame = now(t - marks[i])
            if i and t - marks[i] < FADE: k = smooth((t - marks[i]) / FADE); frame = cv2.addWeighted(before(t - marks[i - 1]), 1 - k, frame, k, 0)
            ff.stdin.write(frame.tobytes())
            if n % (fps * 2) == 0: print(f"PROGRESS {100 * n // total} %", flush=True)
    except BrokenPipeError: pass
    for r in READERS: r.kill()
    ff.stdin.close()
    if ff.wait(): sys.exit("ffmpeg failed, see the message above.")
    film, placed = deliver(out, name, not draft)
    if frozen and placed: shutil.copy2(out / "used.yaml", film.with_suffix(".yaml"))      # tells which script this film was made from
    print("wrote", film)

def missing_pictures(folder):
    spec = load(folder)
    for b in spec["beats"]:
        if "file" in b and not (folder / b["file"]).exists(): sys.exit(f"Scene '{b['id']}': {b['file']} is not in the folder {folder}.")
    jobs = [j for j in image_jobs(folder, spec) if not pathlib.Path(j["file"]).exists()]
    (folder / "out").mkdir(exist_ok=True); (folder / "out" / "used.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")     # changes made while the film is being made wait for the next one
    json.dump({**spec["voice"], "check": spec.get("check_pictures", True)}, open(folder / "out" / "voice.json", "w", encoding="utf-8"))
    json.dump(jobs, open(folder / "out" / "jobs.json", "w", encoding="utf-8"), indent=1)
    clips = [j for j in clip_jobs(folder, spec) if not pathlib.Path(j["file"]).exists()]; json.dump(clips, open(folder / "out" / "clips.json", "w", encoding="utf-8"), indent=1)
    print(f"{len(spec['beats'])} scenes, {len(jobs)} AI pictures to make, {len(clips)} living scenes to make")

if __name__ == "__main__":
    if "jobs" in sys.argv[2:]: missing_pictures(pathlib.Path(sys.argv[1]))
    else: render(pathlib.Path(sys.argv[1]), "draft" in sys.argv[2:], "frozen" in sys.argv[2:])
