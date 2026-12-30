"""The picture styles, and how figures and animations are drawn in each of them. Used by app.py, slides.py and writer.py.

A look has: paper and ink, four colours (a, b, c, d) and grey, and how things are drawn (see animasjon.py):
fill: solid or line (only outlines), outline: width of an ink line round shapes, width: how thick lines are, wobble and boil: a shaky hand, chalk: gaps in the colour,
paper: grain, shadow, sticker (white border), dots (halftone), wash (watercolour), relief (soft light), grid, pixel, hand (handwriting)
"""
import hashlib, json, pathlib

END = "no text, no letters"
SIMPLE = {"Enkel tegneserie": "A very simple 2D cartoon drawing of {}. Flat solid colours, thick even black outlines, few details, no shading, seen straight from the front, plain light background",
          "Morsom tegnefilm": "A funny 2D cartoon of {}. The objects have googly eyes and silly smiles, wobbly exaggerated shapes, bold outlines, flat bright colours, simple background",
          "Strekfigurer": "A simple stick figure doodle showing {}. Black pen lines on white paper, naive hand-drawn look, very few details, no shading",
          "Barnetegning": "A child's crayon drawing of {}. Wobbly lines, bright wax crayon colours, flat and naive, white paper",
          "Whiteboard": "A quick hand-drawn whiteboard sketch of {}. Blue, red and green marker lines on a plain white background, flat, no shading",
          "Klistremerker": "Cute 2D stickers of {}. Bold simple shapes, flat colours, thick white border around each object, plain pastel background",
          "Geometrisk": "A minimalist 2D illustration of {}, built from a few circles, rectangles and triangles. Only four flat colours, no outlines, no shading, seen straight from the front"}
OTHER = {"Flat illustrasjon": "flat vector illustration, soft colours, clean shapes",
          "Tegneserie med raster": "bold comic illustration, thick ink outlines, halftone dots, bright colours",
          "Strektegning": "simple black marker line drawing on a white background, one yellow accent colour",
          "Akvarell": "loose watercolour painting, soft washes, white paper showing through",
          "Papirkunst": "A layered paper cut-out artwork of {}. Every object is made of cut coloured paper with visible edges, soft shadows between the paper layers",
          "Retro trykk": "A mid-century screen print illustration of {}. The whole picture uses only flat teal, orange and cream with slight grain",
          "Blåkopi": "A technical blueprint drawing of {}. The whole picture is drawn with thin white lines on a deep blue background with a faint grid",
          "Pikselgrafikk": "detailed pixel art, 16-bit video game look, limited palette",
          "Isometrisk": "isometric 3D illustration, tidy miniature scene, clean edges, plain light background",
          "Myk 3D": "soft 3D render, rounded shapes, matte pastel materials, gentle studio light",
          "Leirfigurer": "claymation style, handmade modelling clay, visible fingerprints, warm light",
          "Fotorealistisk": "realistic photograph, natural window light, shallow depth of field, calm colours"}
STYLES = {name: f"{words}, {END}" for name, words in {**SIMPLE, **OTHER}.items()}
MOTIF = "a laptop, a coffee mug and a small green plant on a desk by a window"
PLAIN = {"paper_colour": "#F6F3EA", "ink": "#14203A", "a": "#2BB3B1", "b": "#E4572E", "c": "#7651A0", "d": "#D9A019", "grey": "#9AA3B8"}
def _look(sheet, ink, a, b, c, d, grey, **how): return {"paper_colour": sheet, "ink": ink, "a": a, "b": b, "c": c, "d": d, "grey": grey, **how}
LOOKS = {"Enkel tegneserie": _look("#E8F1EF", "#1B1B1F", "#3E8FB0", "#E2662F", "#8357A8", "#EDB32B", "#97A2AB", outline=6, width=1.1),
         "Morsom tegnefilm": _look("#FFEDB8", "#1B1B1F", "#1E90F0", "#FF7A2F", "#B04CC8", "#5DBB1E", "#A9ADB4", outline=8, width=1.3, wobble=3, boil=True),
         "Strekfigurer": _look("#FFFFFF", "#141414", "#141414", "#D23B2E", "#4A4A4A", "#2F8F3E", "#8A8A8A", fill="line", outline=5, width=0.9, wobble=4, hand=True),
         "Barnetegning": _look("#FDFCF8", "#3A3A3C", "#2F8FE0", "#F0641E", "#8E44AD", "#E8A800", "#8F989E", outline=5, width=1.6, wobble=5, boil=True, chalk=0.55, paper=5, hand=True),
         "Whiteboard": _look("#FBFCFD", "#1F49C4", "#1F49C4", "#DE3226", "#1B9A3C", "#1C1C1C", "#7E8BB0", fill="line", outline=6, width=1.1, wobble=4, chalk=0.12, hand=True),
         "Klistremerker": _look("#F4CFD0", "#2D2D35", "#3FA9DC", "#F0813A", "#9A6AC8", "#46AE4E", "#8E95A0", width=1.3, sticker=9, shadow=0.18),
         "Geometrisk": _look("#EFF3EF", "#3F4E57", "#4FA08C", "#EE7B51", "#A98A6B", "#E3CF9C", "#A3AFB0", width=1.2),
         "Flat illustrasjon": dict(PLAIN),
         "Tegneserie med raster": _look("#FFE27A", "#101014", "#1795C8", "#EE4B2B", "#7A3FA0", "#FFFFFF", "#7F8C99", outline=8, width=1.3, dots=0.3),
         "Strektegning": _look("#FFFFFF", "#111111", "#111111", "#E0A500", "#4F4F4F", "#8C8C8C", "#8C8C8C", fill="line", outline=6, width=1.0, wobble=2),
         "Akvarell": _look("#FBF8F1", "#3D4658", "#5E93AD", "#C9744F", "#8A6FA0", "#7FA05A", "#A6AAB3", wash=0.5, wobble=5, paper=5),
         "Papirkunst": _look("#F1E8DA", "#2F3E4E", "#3F8791", "#C96A40", "#8B6A9B", "#D8A94A", "#A9A79F", shadow=0.42, paper=6, width=1.3, wobble=2),
         "Retro trykk": _look("#F4E6C2", "#14504E", "#1C9384", "#EE7420", "#14504E", "#D9531E", "#8DB3A2", paper=9, chalk=0.12, width=1.2),
         "Blåkopi": _look("#0B2F86", "#F2F6FF", "#BBD4FF", "#FFD166", "#9BE8D8", "#FFB3A0", "#8FA9DE", fill="line", outline=4, width=0.8, grid=60),
         "Pikselgrafikk": _look("#BFE3EA", "#26222E", "#2F6FB0", "#D9552F", "#7B4A9E", "#4C9A3A", "#8C8794", outline=8, width=1.4, pixel=6),
         "Isometrisk": _look("#E3DFDA", "#33414F", "#3E8CB4", "#DB6E3E", "#8564A8", "#E0BC5E", "#A2A8AE", relief=0.35, shadow=0.22),
         "Myk 3D": _look("#F0DEDF", "#575F6E", "#77A8C9", "#E58A7B", "#A98AC4", "#8DB77F", "#B0B3BC", relief=0.6, shadow=0.25, width=1.4),
         "Leirfigurer": _look("#E9C08A", "#4A3423", "#4F8A8B", "#C4512D", "#7D4E7E", "#5E8C3A", "#94806B", relief=0.75, shadow=0.35, paper=5, wobble=5, width=1.6),
         "Fotorealistisk": _look("#EDEFEE", "#26323B", "#3C7F92", "#C8623A", "#75629A", "#B8923F", "#99A3A8", shadow=0.2, relief=0.2)}
BASE = {"fill": "solid", "outline": 0, "width": 1.0, "wobble": 0, "boil": False, "chalk": 0, "paper": 0, "shadow": 0, "sticker": 0, "dots": 0, "wash": 0, "relief": 0, "grid": 0, "pixel": 0, "hand": False}

def name_of(style): return next((n for n, x in STYLES.items() if x == style), None)
def look(style, folder=None):
    """How to draw in this style. A style the user has described gets its look from Claude, in stil.json in the video folder."""
    name = name_of(style); own = {}
    if not name and folder:
        try: own = json.loads((pathlib.Path(folder) / "stil.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): pass
        if not isinstance(own, dict) or own.get("style") != style: own = {}
    return {**BASE, **PLAIN, **LOOKS.get(name, {}), **{k: x for k, x in own.items() if k in BASE or k in PLAIN}, "name": name or "", "style": style}

def _rgb(h): h = str(h).lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
def bright(h): r, g, b = _rgb(h); return (0.3 * r + 0.59 * g + 0.11 * b) / 255
def theme(style, folder=None):
    """Colours for the scenes the program draws itself: points, boxes and frames."""
    x = look(style, folder)
    if x["name"] == "Flat illustrasjon" or not x["name"] and x["paper_colour"] == PLAIN["paper_colour"]: return {}
    try:
        base = x["paper_colour"] if bright(x["paper_colour"]) < 0.4 else x["ink"]; share = 0.5
        if max(_rgb(base)) - min(_rgb(base)) < 25: base, share = x["a"] if max(_rgb(x["a"])) - min(_rgb(x["a"])) > 40 else "#3A5A86", 0.24      # black and grey ink would give a dull backdrop
        r, g, b = (int(v * share + 10) for v in _rgb(base))
        good = [c for c in (x["b"], x["d"], x["a"]) if bright(c) > 0.5]; accent = next((c for c in (x["a"], x["c"], x["b"]) if bright(c) < 0.62 and c != x["ink"]), x["b"])
        return {"background": f"#{r:02X}{g:02X}{b:02X}", "panel": x["paper_colour"], "ink": x["ink"], "accent": accent if bright(x["paper_colour"]) > 0.4 else "#4A74D0", "highlight": good[0] if good else "#FFC83D", "title": x["paper_colour"] if bright(x["paper_colour"]) > 0.4 else x["ink"]}
    except (ValueError, IndexError): return {}

def example(root, style): return pathlib.Path(root) / "styles" / f"{hashlib.sha1((MOTIF + style).encode()).hexdigest()[:10]}.png"
