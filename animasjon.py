"""Films and figures that are drawn and calculated, not guessed by an AI model, in the picture style of the video.

    from animasjon import film, canvas, text, arrow, line, shape, dot, ease, LIGHT, DARK, TEAL, ORANGE, PURPLE, GOLD, GREY
    def draw(t):                                   # t is the time in seconds
        im = canvas()                              # the paper
        line(im, [(100, 500), (900, 480)], TEAL, 6)
        arrow(im, (960, 500), (960, 500 - 250 * ease(t / 0.8)), ORANGE, 16)
        text(im, "Lift", (960, 200), 60, ORANGE)
        return im
    film("lift.mp4", draw, seconds=7)              # also saves lift-1.png, -2, -3: look at them before you finish

    save(im, "name.png")                           # a still figure drawn with the same tools
    plot_style(); fig = plt.figure(figsize=(19.2, 10)); ...; save_plot(fig, "name.png")      # a matplotlib figure

Style: stil.json in this folder decides paper, ink, colours, outlines, shaky lines, crayon, shadows and handwriting, and it is added to everything by itself.
LIGHT is the paper and DARK the ink, whatever colours they have in this style. DARK is for words and thin lines; fill large things with the colours. Use only the named colours (tint(colour, 0.5) is a paler one), so the
picture can be drawn again in another style. A shape gets its ink outline by itself when the style has one; shape(..., outline=False) leaves it out.
"""
import collections, json, os, pathlib, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1000, 30
HERE = pathlib.Path(__file__).resolve().parent
rgb = lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
STYLE = {"paper_colour": "#F6F3EA", "ink": "#14203A", "a": "#2BB3B1", "b": "#E4572E", "c": "#7651A0", "d": "#D9A019", "grey": "#9AA3B8", "fill": "solid", "outline": 0, "width": 1.0, "wobble": 0, "boil": False,
         "chalk": 0, "paper": 0, "shadow": 0, "sticker": 0, "dots": 0, "wash": 0, "relief": 0, "grid": 0, "pixel": 0, "hand": False}
try: STYLE.update(json.loads((HERE / "stil.json").read_text(encoding="utf-8")))
except (OSError, ValueError): pass
LIGHT, DARK, TEAL, ORANGE, PURPLE, GOLD, GREY = (rgb(STYLE[k]) for k in ("paper_colour", "ink", "a", "b", "c", "d", "grey"))
OWN = {LIGHT, DARK, TEAL, ORANGE, PURPLE, GOLD, GREY}
LINES = STYLE["fill"] == "line"                                      # shapes are only outlines
S = 16                                                               # parts of a pixel, for smooth movement

def size(w, h):
    """Another size, for example size(1000, 1200) for upright films."""
    global W, H; W, H = w, h
def bright(c): return (0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]) / 255
def tint(colour, share): return tuple(int(p + (c - p) * share) for p, c in zip(LIGHT, colour))
def _seen(c):
    """On dark paper a colour that is not one of the style's own, and is hard to see, is made lighter."""
    c = tuple(int(v) for v in c); return tuple(int(v + (255 - v) * 0.6) for v in c) if bright(LIGHT) < 0.35 and bright(c) < 0.52 and c != LIGHT and c not in OWN else c

def canvas(colour=None): return np.full((H, W, 3), LIGHT if colour is None else colour, np.uint8)
def ease(x): x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)
def _pts(p): return np.round(np.asarray(p, float) * S).astype(np.int32).reshape(-1, 1, 2)
def line(im, points, colour=DARK, width=6): cv2.polylines(im, [_pts(points)], False, _seen(colour), max(1, int(round(width * STYLE["width"]))), cv2.LINE_AA, 4)
def shape(im, points, colour=DARK, outline=True, solid=False):
    c, edge = _seen(colour), STYLE["outline"]; paper = tuple(c) == LIGHT
    if LINES and not solid and not paper:
        cv2.fillPoly(im, [_pts(points)], tint(c, 0.12), cv2.LINE_AA, 4); cv2.polylines(im, [_pts(points)], True, c, max(2, int(edge or 4)), cv2.LINE_AA, 4); return
    cv2.fillPoly(im, [_pts(points)], c, cv2.LINE_AA, 4)
    if edge and outline and not paper and not LINES: cv2.polylines(im, [_pts(points)], True, DARK, int(edge), cv2.LINE_AA, 4)
def dot(im, at, radius, colour=ORANGE):
    c, at = _seen(colour), tuple(int(round(x * S)) for x in at)
    if LINES and tuple(c) == LIGHT: cv2.circle(im, at, int(radius * S), DARK, 3, cv2.LINE_AA, 4); return
    cv2.circle(im, at, int(radius * S), c, -1, cv2.LINE_AA, 4)
    if STYLE["outline"] and radius > 14 and not LINES: cv2.circle(im, at, int(radius * S), DARK, int(STYLE["outline"]), cv2.LINE_AA, 4)
def arrow(im, start, end, colour=ORANGE, width=14):
    """From start to end, with the point exactly at the end. Nothing is drawn when it has no length."""
    a, b = np.asarray(start, float), np.asarray(end, float); n = np.hypot(*(b - a))
    if n < 2: return
    d = (b - a) / n; s = np.array([-d[1], d[0]]); head = min(3.2 * width, n); neck = b - d * head
    whole = [a + s * width / 2, neck + s * width / 2, neck + s * width * 1.5, b, neck - s * width * 1.5, neck - s * width / 2, a - s * width / 2] if n > head else [b, neck + s * width * 1.5, neck - s * width * 1.5]
    shape(im, whole, colour, solid=True)

def _font(px, hand=False):
    if hand:
        for p in ("segoeprb.ttf", "Inkfree.ttf", "comicbd.ttf"):     # come with Windows
            q = pathlib.Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / p
            if q.exists(): return ImageFont.truetype(str(q), int(px))
    for p in (HERE / "Poppins-ExtraBold.ttf", *(q / "Poppins-ExtraBold.ttf" for q in HERE.parents)):
        if p.exists(): return ImageFont.truetype(str(p), int(px))
    return ImageFont.load_default(int(px))
_made, _words = {}, []
def _taken():
    """Where words were written since last time, as a mask, so that finish can leave them alone."""
    w, _words[:] = list(_words), []
    if not w: return None
    m = np.zeros((H, W), np.uint8)
    for a, b, c, d in w: m[max(0, b - 8):d + 8, max(0, a - 8):c + 8] = 255
    return m
def text(im, words, at, px=48, colour=DARK, alpha=1.0, anchor="mm"):
    """Words centred at a point. anchor "lm" starts there, "rm" ends there."""
    if alpha <= 0 or not str(words): return
    key = (words, px, anchor)
    if key not in _made:
        f = _font(px); wide = f.getlength(words)
        if STYLE["hand"]: g = _font(px, True); f = _font(px * min(1.12, wide / max(1, g.getlength(words))), True)      # handwriting never takes more room
        box = f.getbbox(words, anchor=anchor); m = Image.new("L", (int(box[2] - box[0]) + 8, int(box[3] - box[1]) + 8)); ImageDraw.Draw(m).text((4 - box[0], 4 - box[1]), words, font=f, fill=255, anchor=anchor); _made[key] = (np.asarray(m, np.float32) / 255, box)
    m, box = _made[key]; x, y = int(round(at[0] + box[0] - 4)), int(round(at[1] + box[1] - 4)); a, b, c, d = max(0, x), max(0, y), min(im.shape[1], x + m.shape[1]), min(im.shape[0], y + m.shape[0])
    if c <= a or d <= b: return
    _words.append((a, b, c, d)); under = im[b:d:4, a:c:4].reshape(-1, 3).mean(0); colour = _seen(colour)
    if tuple(colour) == LIGHT and abs(bright(under) - bright(LIGHT)) < 0.25: colour = DARK      # paper-coloured words on something that became pale in this style
    elif abs(bright(under) - bright(colour)) < 0.12 and np.abs(under - np.array(colour)).max() < 60: colour = DARK if abs(bright(under) - bright(DARK)) > 0.3 else LIGHT
    k = (m[b - y:d - y, a - x:c - x] * alpha)[..., None]; im[b:d, a:c] = (im[b:d, a:c] * (1 - k) + np.array(colour, np.float32) * k).astype(np.uint8)

# ---------- the hand and the paper: added to every finished picture ----------
_kept = {}
def _noise(w, h, cell, seed, across=1.0):
    """Soft, repeatable noise from -1 to 1. 'across' stretches it into strokes."""
    small = np.random.default_rng(seed).uniform(-1, 1, (max(2, int(h / cell) + 2), max(2, int(w / (cell * across)) + 2))).astype(np.float32); return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
def _keep(key, make):
    if key not in _kept: _kept[key] = make()
    return _kept[key]
def _slanted(w, h):
    """Strokes of a crayon: thin, long, slanting, with specks of paper between."""
    n = max(w, h) * 2; s = _noise(n, n, 5, 11, 14) * 0.75 + np.random.default_rng(12).normal(0, 0.55, (n, n)).astype(np.float32); s = cv2.warpAffine(s, cv2.getRotationMatrix2D((n / 2, n / 2), 38, 1), (n, n), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    s = cv2.GaussianBlur(s[(n - h) // 2:(n - h) // 2 + h, (n - w) // 2:(n - w) // 2 + w], (0, 0), 0.9); return np.clip((s - np.percentile(s, 45)) * 1.6, 0, 1)

def finish(im, t=0.0, words=None):
    """Adds what the style needs: shaky lines, crayon, halftone, shadow, paper and so on. film, save and save_plot do this by themselves.
    words: a mask of where there is text. Lines and shapes may tremble, but text always stands still."""
    x = STYLE; h, w = im.shape[:2]
    if not any(x[k] for k in ("wobble", "chalk", "paper", "shadow", "sticker", "dots", "wash", "relief", "grid", "pixel")): return im
    if x["wobble"]:
        n = int(t * 5) % 3 if x["boil"] else 0                       # drawn again five times a second, as in a hand-drawn film
        mx, my = _keep(("wobble", w, h, n), lambda: tuple((g + x["wobble"] * (_noise(w, h, 60, s + n) + 0.2 * _noise(w, h, 17, s + 9 + n))).astype(np.float32) for g, s in zip(np.meshgrid(np.arange(w), np.arange(h)), (21, 51))))
        if words is not None and words.shape == (h, w):
            fx, fy = _keep(("still", w, h), lambda: tuple((g + 0.45 * x["wobble"] * _noise(w, h, 90, s)).astype(np.float32) for g, s in zip(np.meshgrid(np.arange(w), np.arange(h)), (21, 51))))      # the same small unevenness in every picture
            k = cv2.resize(cv2.GaussianBlur(cv2.resize(cv2.dilate(words, np.ones((25, 25), np.uint8)), (w // 4, h // 4)), (0, 0), 3), (w, h)).astype(np.float32) / 255; mx, my = mx + (fx - mx) * k, my + (fy - my) * k
        im = cv2.remap(im, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    diff = cv2.absdiff(im, np.full_like(im, LIGHT)); far = np.max(diff, 2); on = np.clip(far.astype(np.float32) / 40, 0, 1)      # where something is drawn
    out = im.astype(np.float32); base = np.full((h, w, 3), LIGHT, np.float32)
    if x["grid"]:
        g = int(x["grid"]); mark = tint(DARK, 0.16)
        def lines():
            b = np.full((h, w, 3), LIGHT, np.uint8)
            for i in range(0, max(w, h), g): c, k = (mark, 2) if i % (5 * g) == 0 else (tint(DARK, 0.08), 1); cv2.line(b, (i, 0), (i, h), c, k); cv2.line(b, (0, i), (w, i), c, k)
            return b.astype(np.float32)
        base = _keep(("grid", w, h), lines)
    if x["dots"]:
        def pattern(): yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); u, v = (xx + yy) / 9.9, (xx - yy) / 9.9; r = np.hypot(u - np.round(u), v - np.round(v)); return np.clip((0.36 - r) * 7, 0, 1)
        fade = np.clip(np.linspace(-0.2, 1.3, h, dtype=np.float32), 0, 1)[:, None]; out *= 1 - (x["dots"] * _keep(("dots", w, h), pattern) * on * (0.35 + 0.65 * fade) * (np.max(im, 2) > 70))[..., None]
    if x["chalk"]: hold = np.where(far > 0, 1, 0); out += (base - out) * (x["chalk"] * _keep(("chalk", w, h), lambda: _slanted(w, h)) * hold * (0.45 + 0.55 * np.clip(np.max(im, 2).astype(np.float32) / 150, 0, 1)))[..., None]      # dark ink covers better
    if x["wash"]:
        pool = _keep(("wash", w, h), lambda: np.clip(0.5 + 0.55 * _noise(w, h, 150, 31) + 0.3 * _noise(w, h, 38, 32), 0, 1)); inner = cv2.resize(cv2.GaussianBlur(cv2.resize(on, (w // 4, h // 4)), (0, 0), 4), (w, h)); rim = np.clip(on * (1.25 - inner) * 1.4, 0, 1)
        out += (base - out) * (x["wash"] * on * pool * (1 - 0.8 * rim) * np.clip(np.max(im, 2).astype(np.float32) / 130, 0.15, 1))[..., None]; out *= 1 - (0.16 * rim * on)[..., None]
    if x["relief"]:
        soft = cv2.GaussianBlur(cv2.resize(on, (w // 2, h // 2)), (0, 0), 5); up = np.roll(soft, (4, 4), (0, 1)) - np.roll(soft, (-4, -4), (0, 1)); up = cv2.resize(up, (w, h)); out += (-up * 95 * x["relief"] * on)[..., None]
    if x["sticker"]:
        r = int(x["sticker"]); wide = cv2.dilate((far > 26).astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))); wide = cv2.GaussianBlur(wide, (0, 0), 1).astype(np.float32) / 255
        out = out * on[..., None] + (base + (255 - base) * wide[..., None]) * (1 - on[..., None]); cast = wide
    else: out = out * on[..., None] + (base + out - np.array(LIGHT, np.float32)) * (1 - on[..., None]); cast = on
    if x["shadow"]:
        dark = cv2.GaussianBlur(cv2.resize(cast, (w // 4, h // 4)), (0, 0), 2.2); dark = cv2.resize(cv2.warpAffine(dark, np.float32([[1, 0, 2.2], [0, 1, 3]]), (w // 4, h // 4)), (w, h)); out *= 1 - (x["shadow"] * dark * (1 - cast))[..., None]
    if x["paper"]: out += _keep(("paper", w, h), lambda: (x["paper"] * (0.75 * np.random.default_rng(5).normal(0, 1, (h, w)).astype(np.float32) + 0.8 * _noise(w, h, 7, 6)))[..., None])
    im = np.clip(out, 0, 255).astype(np.uint8)
    if x["pixel"]: p = int(x["pixel"]); im = cv2.resize(cv2.resize(im, (w // p, h // p), interpolation=cv2.INTER_AREA) // 12 * 12 + 6, (w, h), interpolation=cv2.INTER_NEAREST)
    return im

def save(im, name): Image.fromarray(finish(im, words=_taken() if im.shape[:2] == (H, W) else None)).save(name); print(f"{name} saved. Now look at it")
def plot_style():
    """Makes matplotlib use the paper, ink, colours and lettering of the style. Call it before the figure is made."""
    import matplotlib as mpl; from matplotlib import font_manager
    n = lambda c: tuple(v / 255 for v in c); mpl.rcParams.update({"figure.facecolor": n(LIGHT), "axes.facecolor": n(LIGHT), "savefig.facecolor": n(LIGHT), "text.color": n(DARK), "axes.labelcolor": n(DARK), "axes.edgecolor": n(DARK), "xtick.color": n(DARK), "ytick.color": n(DARK),
        "axes.prop_cycle": mpl.cycler(color=[n(_seen(c)) for c in (TEAL, ORANGE, PURPLE, GOLD, GREY)]), "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 6 * STYLE["width"], "axes.linewidth": 3, "font.size": 30})
    f = _font(30, STYLE["hand"]); path = getattr(f, "path", None)
    if isinstance(path, str): font_manager.fontManager.addfont(path); mpl.rcParams["font.family"] = font_manager.FontProperties(fname=path).get_name()
def save_plot(fig, name, dpi=100):
    fig.canvas.draw(); fig.set_dpi(dpi); fig.canvas.draw(); save(np.asarray(fig.canvas.buffer_rgba())[..., :3].copy(), name)

def _ffmpeg():
    for p in (HERE, *HERE.parents):
        if (p / "media.py").exists(): sys.path.insert(0, str(p)); import media; media.find_ffmpeg(); break
    return shutil.which("ffmpeg") or sys.exit("ffmpeg was not found")

def film(name, draw, seconds, fps=FPS):
    """Calls draw(t) for every picture and saves an mp4 and three pictures from it."""
    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}; n = int(seconds * fps); w, h = W // 2 * 2, H // 2 * 2
    p = subprocess.Popen([_ffmpeg(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(name)], stdin=subprocess.PIPE, **extra)
    keep = {int(n * share): k for k, share in enumerate((0.15, 0.5, 0.95), 1)}; blank = canvas(); _words.clear()
    for t in (0, 0.2, 0.4): finish(blank, t)                         # the patterns are made once
    def out(i, job):
        im = job.result(); p.stdin.write(np.ascontiguousarray(im[:h, :w]).tobytes())
        if i in keep: Image.fromarray(im).save(f"{pathlib.Path(name).stem}-{keep[i]}.png")
    with ThreadPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 1))) as pool:
        waiting = collections.deque()                                # drawn one by one, finished several at a time
        for i in range(n):
            im = draw(i / fps); waiting.append((i, pool.submit(finish, im, i / fps, _taken())))
            if len(waiting) > 12: out(*waiting.popleft())
        while waiting: out(*waiting.popleft())
    p.stdin.close()
    if p.wait(): sys.exit(f"{name} could not be saved")
    print(f"{name}: {seconds} s. Now look at {pathlib.Path(name).stem}-1.png, -2.png and -3.png")
