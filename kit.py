"""Shared building blocks for the explainer scenes. Import from a scene.py."""
import bpy, json, math, os, sys

FPS, ROOT = 30, os.path.dirname(os.path.abspath(__file__))
TINY = 0.0001                                                        # "hidden" size

class Timing:
    def __init__(self, path):
        d = json.load(open(path)); self.duration = d["duration"]
        self.beats = {b["id"]: b for b in d["beats"]}
    def start(self, beat): return self.beats[beat]["start"]
    def end(self, beat): return self.beats[beat]["end"]
    def word(self, beat, text, n=0, at="start"):
        """Time when the n-th occurrence of a word is spoken. Ignores case and punctuation."""
        clean = lambda x: "".join(c for c in x.lower() if c.isalnum())
        hits = [w for w in self.beats[beat]["words"] if clean(w["word"]) == clean(text)]
        if len(hits) <= n: sys.exit(f"'{text}' not found in beat '{beat}': {[w['word'] for w in self.beats[beat]['words']]}")
        return hits[n][at]

# ---------- setup ----------
def setup(duration, colour):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "BLENDER_EEVEE_NEXT"; s.eevee.taa_render_samples = 32
    s.render.resolution_x, s.render.resolution_y, s.render.fps = 1080, 1920, FPS
    s.frame_end = round(duration * FPS)
    s.view_settings.view_transform = "Standard"
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); s.collection.objects.link(sun)
    sun.data.energy, sun.data.angle, sun.rotation_euler = 2.6, 0.05, (math.radians(48), 0, math.radians(-28))
    w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
    # The camera sees the coloured background, but objects are lit by neutral light, so white stays white
    n, link = w.node_tree.nodes, w.node_tree.links
    light = n["Background"]; light.inputs[0].default_value = (0.62, 0.66, 0.78, 1)
    seen = n.new("ShaderNodeBackground"); seen.inputs[0].default_value = (*colour, 1)
    mix, ray = n.new("ShaderNodeMixShader"), n.new("ShaderNodeLightPath")
    link.new(ray.outputs["Is Camera Ray"], mix.inputs[0]); link.new(light.outputs[0], mix.inputs[1]); link.new(seen.outputs[0], mix.inputs[2])
    link.new(mix.outputs[0], n["World Output"].inputs[0])
    return s, seen.inputs[0]

def camera(s, height=16.6, distance=34):
    """Camera that always looks at a target. 'height' is the visible height at the target, in metres."""
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); aim = bpy.data.objects.new("aim", None)
    s.collection.objects.link(cam); s.collection.objects.link(aim); s.camera = cam
    cam.data.angle = 2 * math.atan(height / 2 / distance); cam.location = (0, -distance, 2.5)
    c = cam.constraints.new("TRACK_TO"); c.target, c.track_axis, c.up_axis = aim, "TRACK_NEGATIVE_Z", "UP_Y"
    return cam, aim

def render(s, out, args):
    if args: s.frame_step, s.render.resolution_percentage = int(args[0]), int(args[1])
    if len(args) > 2: s.eevee.taa_render_samples = int(args[2])
    s.render.image_settings.file_format, s.render.image_settings.quality = "JPEG", 96   # saves faster than PNG
    s.render.filepath = os.path.abspath(out) + "/frames/"
    if len(args) > 3:                                                # single frames, for checks
        for f in args[3].split(","):
            s.frame_set(int(f)); s.render.filepath = f"{os.path.abspath(out)}/frames/{int(f):04d}.jpg"
            bpy.ops.render.render(write_still=True)
    else: bpy.ops.render.render(animation=True)

# ---------- animation ----------
def key(target, path, t, value, ease="BEZIER", index=-1):
    """Keyframe at time t in seconds. 'ease' shapes the movement after this key: BEZIER, BACK, LINEAR, CONSTANT ..."""
    if index < 0: setattr(target, path, value)
    else: getattr(target, path)[index] = value
    frame = t * FPS + 1
    target.keyframe_insert(path, index=index, frame=frame)
    owner = target.id_data
    if ease != "BEZIER":
        full = path if owner is target else target.path_from_id(path)
        for fc in owner.animation_data.action.fcurves:
            if fc.data_path == full:
                for k in fc.keyframe_points:
                    if abs(k.co.x - frame) < 0.01: k.interpolation, k.easing = ease, "EASE_OUT"

def pop(o, t, size=1, d=0.3):
    """Appear with a small overshoot."""
    key(o, "scale", t, (TINY,) * 3, "BACK"); key(o, "scale", t + d, (size,) * 3)

def vanish(o, t, size=1, d=0.18):
    key(o, "scale", t, (size,) * 3); key(o, "scale", t + d, (TINY,) * 3)

def hidden(o): key(o, "scale", 0, (TINY,) * 3, "CONSTANT")

def pulse(o, t, size=1, by=1.12):
    key(o, "scale", t, (size,) * 3); key(o, "scale", t + 0.1, (size * by,) * 3); key(o, "scale", t + 0.28, (size,) * 3)

def shake(o, t, axis=2, amount=0.2, times=3, d=0.09):
    base = o.rotation_euler[axis]
    key(o, "rotation_euler", t, base, index=axis)
    for i in range(times * 2): key(o, "rotation_euler", t + d * (i + 1), base + amount * (-1) ** i, index=axis)
    key(o, "rotation_euler", t + d * (times * 2 + 1), base, index=axis)

# ---------- looks ----------
_mats = {}
def material(colour, glow=0, own=False):
    k = (tuple(colour), glow)
    if k in _mats and not own: return _mats[k]
    m = bpy.data.materials.new("m"); m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"].inputs
    p["Base Color"].default_value = (*colour, 1); p["Roughness"].default_value = 0.55; p["Specular IOR Level"].default_value = 0.25
    if glow: p["Emission Color"].default_value = (*colour, 1); p["Emission Strength"].default_value = glow
    if not own: _mats[k] = m
    return m

def colour_input(m): return m.node_tree.nodes["Principled BSDF"].inputs["Base Color"]

def ink():
    if "ink" not in _mats:
        m = material((0.012, 0.014, 0.03), own=True); m.use_backface_culling = m.use_backface_culling_shadow = True
        _mats["ink"] = m
    return _mats["ink"]

def finish_mesh(o, mat, parent=None, outline=0.05, bevel=0, smooth=False):
    o.data.materials.append(mat)
    if bevel: b = o.modifiers.new("bevel", "BEVEL"); b.width, b.segments = bevel, 4
    if smooth:
        for p in o.data.polygons: p.use_smooth = True
    if outline:
        o.data.materials.append(ink()); m = o.modifiers.new("outline", "SOLIDIFY")
        m.thickness, m.offset, m.use_flip_normals, m.material_offset = outline, 1, True, 1
    if parent: o.parent = parent
    return o

# ---------- shapes ----------
def group(name="group", at=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None); bpy.context.scene.collection.objects.link(o)
    o.location, o.parent = at, parent
    return o

def box(size, at=(0, 0, 0), mat=None, parent=None, bevel=0.15, outline=0.05):
    bpy.ops.mesh.primitive_cube_add(size=1, location=at); o = bpy.context.object
    o.data.transform(__import__("mathutils").Matrix.Diagonal((*size, 1)))   # real size, so the bevel stays even
    return finish_mesh(o, mat, parent, outline, bevel)

def ball(size, at=(0, 0, 0), mat=None, parent=None, outline=0.05):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=32, ring_count=16, location=at); o = bpy.context.object
    o.data.transform(__import__("mathutils").Matrix.Diagonal((*size, 1)))
    return finish_mesh(o, mat, parent, outline, smooth=True)

def cylinder(radius, depth, at=(0, 0, 0), mat=None, parent=None, rot=(0, 0, 0), outline=0.05, top=None, sides=40):
    bpy.ops.mesh.primitive_cone_add(radius1=radius, radius2=radius if top is None else top, depth=depth, vertices=sides, location=at, rotation=rot)
    return finish_mesh(bpy.context.object, mat, parent, outline)

def lathe(profile, at=(0, 0, 0), mat=None, parent=None, outline=0.05, sides=48):
    """Round shape from (radius, height) points."""
    v = [(r * math.cos(2 * math.pi * i / sides), r * math.sin(2 * math.pi * i / sides), z) for r, z in profile for i in range(sides)]
    f = [(j * sides + i, j * sides + (i + 1) % sides, (j + 1) * sides + (i + 1) % sides, (j + 1) * sides + i)
         for j in range(len(profile) - 1) for i in range(sides)]
    me = bpy.data.meshes.new("lathe"); me.from_pydata(v, [], f); me.update()
    o = bpy.data.objects.new("lathe", me); bpy.context.scene.collection.objects.link(o); o.location = at
    return finish_mesh(o, mat, parent, outline, smooth=True)

_font = None
def text(string, size, at=(0, 0, 0), mat=None, parent=None, depth=0.03):
    """Centred text that faces the camera (towards -y)."""
    global _font
    _font = _font or bpy.data.fonts.load(os.path.join(ROOT, "Poppins-ExtraBold.ttf"))
    c = bpy.data.curves.new("text", "FONT"); c.body, c.font, c.size, c.extrude = string, _font, size, depth
    c.align_x, c.align_y = "CENTER", "CENTER"
    o = bpy.data.objects.new("text", c); bpy.context.scene.collection.objects.link(o)
    o.location, o.rotation_euler, o.parent = at, (math.pi / 2, 0, 0), parent
    o.data.materials.append(mat or material((0.012, 0.014, 0.03)))
    return o

def text_width(string, size):
    o = text(string, size); bpy.context.view_layer.update(); w = o.dimensions.x
    bpy.data.objects.remove(o); return w

def block(word, colour, at=(0, 0, 0), size=0.95, height=1.35, width=None, parent=None, ink_colour=(0.012, 0.014, 0.03), own=False):
    """Word block. Returns the group to animate, its material is in ['mat'] when own=True."""
    g = group(word, at, parent); w = width or text_width(word, size) + 0.7
    m = material(colour, own=own)
    box((w, 0.9, height), mat=m, parent=g, bevel=0.16); text(word, size, (0, -0.47, 0), material(ink_colour), g)
    return (g, m) if own else g

def sentence(rows, y, top, width=7.9, step=1.6, size=1.2, pad=0.7, gap=0.22):
    """Positions for word blocks on fixed rows. Returns [(word, x, z, size, width), ...]"""
    out = []
    for r, words in enumerate(rows):
        room = width - gap * (len(words) - 1) - pad * len(words)
        natural = [text_width(w, 1) for w in words]; s = min(size, room / sum(natural))
        widths = [n * s + pad for n in natural]; x = -(sum(widths) + gap * (len(words) - 1)) / 2
        for w, wd in zip(words, widths): out.append((w, (x + wd / 2, y, top - r * step), s, wd)); x += wd + gap
    return out
