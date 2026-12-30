"""Ethan Cole HEAD quality test: MPFB base + face targets + scripted surface detail,
baked skin maps, asset eyes/brows/lashes, generated hair and stubble. Neck-up only.

Env: OUT (output folder), ASSETS (unzipped makehuman_system_assets).
Status: never run.
"""
import json
import math
import os
import random
import sys
from pathlib import Path

import addon_utils
import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from head_common import mesh_stats, shot, studio  # noqa: E402

OUT = Path(os.environ["OUT"])
ASSETS = Path(os.environ["ASSETS"])
random.seed(34)

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
if addon_utils.enable("bl_ext.user_default.mpfb", default_set=True) is None:
    raise RuntimeError("MPFB could not be enabled")
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

scene = bpy.context.scene
TARGETS = Path(sys.modules["bl_ext.user_default.mpfb"].__file__).parent / "data" / "targets"


def find(pattern):
    hits = sorted(ASSETS.rglob(pattern))
    if not hits:
        raise FileNotFoundError(f"asset not found: {pattern}")
    return hits[0]


def diffuse_of(mhmat):
    for line in mhmat.read_text(errors="ignore").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0] == "diffuseTexture":
            return (mhmat.parent / parts[1].strip()).resolve()
    raise ValueError(f"no diffuseTexture in {mhmat}")


# ---------- base and face shape ----------
macro = TargetService.get_default_macro_info_dict()
macro.update(gender=1.0, age=0.58, muscle=0.66, weight=0.42, height=0.55, proportions=0.7)
macro["race"] = {"caucasian": 0.82, "african": 0.08, "asian": 0.10}
body = HumanService.create_human(macro_detail_dict=macro, feet_on_ground=True)
body.name = "EthanCole_Source"

FACE = {
    "head": {"head-square": .25, "head-rectangular": .2, "head-fat-decr": .3, "head-age-incr": .12},
    "chin": {"chin-width-incr": .3, "chin-prominent-incr": .2, "chin-bones-incr": .4, "chin-height-incr": .12, "chin-cleft-incr": .15},
    "nose": {"nose-hump-incr": .3, "nose-width1-incr": .1, "nose-point-down": .12, "nose-scale-depth-incr": .1},
    "mouth": {"mouth-scale-horiz-incr": .1, "mouth-upperlip-volume-decr": .15, "mouth-lowerlip-volume-incr": .1, "mouth-cupidsbow-incr": .2, "mouth-angles-down": .08},
}
SIDED = {
    "cheek": {"cheek-bones-incr": .35, "cheek-volume-decr": .35, "cheek-inner-decr": .2},
    "eyes": {"eye-scale-decr": .1, "eye-height2-decr": .2, "eye-bag-incr": .2, "eye-eyefold-down": .15, "eye-push1-in": .2},
    "ears": {"ear-lobe-decr": .1, "ear-scale-decr": .08, "ear-rot-backward": .1},
}
for cat, items in SIDED.items():
    for name, w in items.items():
        FACE.setdefault(cat, {})
        FACE[cat]["l-" + name] = w
        FACE[cat]["r-" + name] = w * 0.93  # slight asymmetry
for cat, items in FACE.items():
    for name, w in items.items():
        path = TARGETS / cat / f"{name}.target.gz"
        if not path.exists():
            raise FileNotFoundError(path)
        TargetService.load_target(body, str(path), weight=w, name=name)


# ---------- licensed (CC0) face assets ----------
def add(kind, mhclo):
    return HumanService.add_mhclo_asset(str(mhclo), body, asset_type=kind, subdiv_levels=0, material_type="MAKESKIN", set_up_rigging=False)


eyes_file = find("high-poly.mhclo")
brow_file = find("eyebrow001.mhclo")
lash_file = find("eyelashes01.mhclo")
eyes, brows, lashes = add("eyes", eyes_file), add("eyebrows", brow_file), add("eyelashes", lash_file)
bpy.context.view_layer.update()


def freeze(obj, name):
    """Static world-space copy with modifiers and shape keys applied."""
    deps = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
    mesh.transform(obj.matrix_world)
    new = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(new)
    return new


head = freeze(body, "Ethan_Head")
eyes_s, brows_s, lashes_s = freeze(eyes, "Ethan_Eyes"), freeze(brows, "Ethan_Brows"), freeze(lashes, "Ethan_Lashes")
for o in (eyes, brows, lashes):
    bpy.data.objects.remove(o, do_unlink=True)
body.hide_render = True
body.hide_set(True)  # kept in the .blend as the editable source (shape keys)


def centroid(pts):
    return sum(pts, Vector()) / len(pts)


ev = [v.co.copy() for v in eyes_s.data.vertices]
le, re_ = centroid([p for p in ev if p.x > 0]), centroid([p for p in ev if p.x < 0])
eye_z, eye_y, ex = (le.z + re_.z) / 2, (le.y + re_.y) / 2, abs(le.x - re_.x) / 2
co = [v.co.copy() for v in head.data.vertices]
nose = min((p for p in co if abs(p.x) < .006 and eye_z - .07 < p.z < eye_z - .01), key=lambda p: p.y)
chin_z = min(p.z for p in co if abs(p.x) < .012 and p.y < nose.y + .045 and eye_z - .16 < p.z < nose.z - .04)

lips_group = head.vertex_groups.get("lips")
lips_found = False
mouth_z = nose.z - .034
if lips_group:
    pts = [v.co for v in head.data.vertices if any(g.group == lips_group.index and g.weight > .5 for g in v.groups)]
    if pts:
        mouth_z, lips_found = centroid(pts).z, True

# cut the bust just below the neck
bm = bmesh.new()
bm.from_mesh(head.data)
bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, chin_z - .11), plane_no=(0, 0, 1), clear_inner=True)
bm.to_mesh(head.data)
bm.free()

sub = head.modifiers.new("Sub", "SUBSURF")
sub.levels = sub.render_levels = 1
bpy.context.view_layer.update()
smooth = freeze(head, "Ethan_Head_sub")
bpy.data.objects.remove(head, do_unlink=True)
head = smooth
head.name = "Ethan_Head"
for p in head.data.polygons:
    p.use_smooth = True


# ---------- scripted surface detail (not hand sculpting) ----------
def g(p, c, rx, ry, rz):
    return math.exp(-(((p.x - c[0]) / rx) ** 2 + ((p.y - c[1]) / ry) ** 2 + ((p.z - c[2]) / rz) ** 2))


head.data.update()
normals = [v.normal.copy() for v in head.data.vertices]
for v, n in zip(head.data.vertices, normals):
    p = v.co
    if p.y > eye_y + .06:
        continue
    d = 0.0
    for s in (-1, 1):
        d += .0012 * g(p, (s * ex, eye_y - .012, eye_z + .022), .022, .02, .008)  # brow ridge
        d -= .0018 * g(p, (s * .048, eye_y + .012, mouth_z + .012), .016, .025, .02)  # cheek hollow
        t = min(max((nose.z - p.z) / max(nose.z - mouth_z, .001), 0), 1)
        d -= .0007 * math.exp(-(((p.x - s * (.017 + .012 * t)) / .0025) ** 2)) * (mouth_z - .004 < p.z < nose.z + .004)
    for h in (.043, .056):
        d -= .00025 * math.exp(-(((p.z - eye_z - h) / .0018) ** 2)) * math.exp(-((p.x / .04) ** 2)) * (p.y < eye_y)
    v.co = p + n * d
    v.co.x += .0009 * g(p, (0, nose.y + .012, eye_z - .015), .014, .02, .018)  # old nose break


# ---------- regions ----------
def ramp(x, a, b):
    return min(max((x - a) / (b - a), 0.0), 1.0)


def scalp(p):
    y = p.y - eye_y
    line = [(-1, .066), (.025, .064), (.06, .040), (.095, .034), (.13, -.050), (1, -.055)]
    for (y0, z0), (y1, z1) in zip(line, line[1:]):
        if y0 <= y <= y1:
            h = z0 + (z1 - z0) * (y - y0) / (y1 - y0)
            return ramp(p.z - eye_z - h, -.003, .006)
    return 0.0


def beard(p):
    if p.y > eye_y + .085 or p.z < chin_z - .03:
        return 0.0
    if (p.x / .029) ** 2 + ((p.z - mouth_z) / .010) ** 2 < 1:
        return 0.0  # lips
    if abs(p.x) < .019 and p.z > nose.z - .010:
        return 0.0  # nostrils
    top = nose.z - .008 + ramp(abs(p.x), .045, .065) * (eye_z - nose.z)
    if abs(p.x) > .045 and p.z > nose.z - .03 and p.y < eye_y + .045:
        return 0.0  # upper cheek stays clear
    return ramp(top - p.z, 0, .006) * ramp(p.z - chin_z + .03, 0, .02)


# ---------- skin: build, bake, rebuild as image-based PBR ----------
tone = head.data.color_attributes.new("tone", "FLOAT_COLOR", "POINT")
for i, v in enumerate(head.data.vertices):
    p = v.co
    c = Vector((1.0, 1.0, 1.0))
    c = c.lerp(Vector((.74, .73, .74)), beard(p) * .8)
    c = c.lerp(Vector((.45, .38, .34)), scalp(p) * .85)
    red = g(p, (0, nose.y, nose.z), .016, .02, .012) + sum(g(p, (s * .045, eye_y, nose.z), .02, .04, .018) for s in (-1, 1))
    c = c.lerp(Vector((c.x, c.y * .90, c.z * .90)), min(red, 1) * .6)
    bags = sum(g(p, (s * ex, eye_y - .008, eye_z - .017), .016, .02, .006) for s in (-1, 1))
    c = c.lerp(c * .86, min(bags, 1))
    tone.data[i].color = (c.x, c.y, c.z, 1.0)


def new_material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m, m.node_tree.nodes, m.node_tree.links, m.node_tree.nodes["Principled BSDF"]


def tex(nodes, path, data=False):
    n = nodes.new("ShaderNodeTexImage")
    n.image = bpy.data.images.load(str(path), check_existing=True)
    if data:
        n.image.colorspace_settings.name = "Non-Color"
    return n


def set_sss(bsdf):
    bsdf.inputs["Subsurface Weight"].default_value = 1.0
    bsdf.inputs["Subsurface Scale"].default_value = 0.004
    bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.22)


skin_src = diffuse_of(find("young_caucasian_male.mhmat"))
m, N, L, B = new_material("Skin_Source")
color = tex(N, skin_src)
hsv = N.new("ShaderNodeHueSaturation")
hsv.inputs["Saturation"].default_value = .94
hsv.inputs["Value"].default_value = .93
attr = N.new("ShaderNodeAttribute")
attr.attribute_name = "tone"
mul = N.new("ShaderNodeMixRGB")
mul.blend_type = "MULTIPLY"
mul.inputs["Fac"].default_value = 1.0
L.new(color.outputs["Color"], hsv.inputs["Color"])
L.new(hsv.outputs["Color"], mul.inputs["Color1"])
L.new(attr.outputs["Color"], mul.inputs["Color2"])
L.new(mul.outputs["Color"], B.inputs["Base Color"])
coord = N.new("ShaderNodeTexCoord")


def noise(scale):
    n = N.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    L.new(coord.outputs["Object"], n.inputs["Vector"])
    return n


rough = N.new("ShaderNodeMapRange")
rough.inputs["To Min"].default_value = .36
rough.inputs["To Max"].default_value = .60
L.new(noise(140).outputs["Fac"], rough.inputs["Value"])
L.new(rough.outputs["Result"], B.inputs["Roughness"])
bump = N.new("ShaderNodeBump")
bump.inputs["Strength"].default_value = .35
bump.inputs["Distance"].default_value = .0006
L.new(noise(850).outputs["Fac"], bump.inputs["Height"])
L.new(bump.outputs["Normal"], B.inputs["Normal"])
head.data.materials.clear()
head.data.materials.append(m)
for p in head.data.polygons:
    p.material_index = 0

(OUT / "textures").mkdir(parents=True, exist_ok=True)
scene.render.engine = "CYCLES"
scene.cycles.samples = 8
bpy.ops.object.select_all(action="DESELECT")
head.select_set(True)
bpy.context.view_layer.objects.active = head
baked = {}
for key, kind, extra, data in (("basecolor", "DIFFUSE", {"pass_filter": {"COLOR"}}, False), ("roughness", "ROUGHNESS", {}, True), ("normal", "NORMAL", {}, True)):
    img = bpy.data.images.new("skin_" + key, 2048, 2048, alpha=False)
    if data:
        img.colorspace_settings.name = "Non-Color"
    target = N.new("ShaderNodeTexImage")
    target.image = img
    N.active = target
    bpy.ops.object.bake(type=kind, margin=8, **extra)
    img.filepath_raw = str(OUT / "textures" / f"skin_{key}.png")
    img.file_format = "PNG"
    img.save()
    baked[key] = img
    N.remove(target)

m2, N2, L2, B2 = new_material("Ethan_Skin_PBR")
for key, socket in (("basecolor", "Base Color"), ("roughness", "Roughness")):
    n = N2.new("ShaderNodeTexImage")
    n.image = baked[key]
    L2.new(n.outputs["Color"], B2.inputs[socket])
n = N2.new("ShaderNodeTexImage")
n.image = baked["normal"]
nm = N2.new("ShaderNodeNormalMap")
L2.new(n.outputs["Color"], nm.inputs["Color"])
L2.new(nm.outputs["Normal"], B2.inputs["Normal"])
set_sss(B2)
head.data.materials[0] = m2


def card_material(obj, name, image, roughness):
    m, N, L, B = new_material(name)
    t = tex(N, image)
    L.new(t.outputs["Color"], B.inputs["Base Color"])
    L.new(t.outputs["Alpha"], B.inputs["Alpha"])
    B.inputs["Roughness"].default_value = roughness
    obj.data.materials.clear()
    obj.data.materials.append(m)
    for p in obj.data.polygons:
        p.material_index = 0
        p.use_smooth = True


def first_mhmat(folder):
    return sorted(folder.glob("*.mhmat"))[0]


card_material(eyes_s, "Ethan_Eye", diffuse_of(find("brown.mhmat")), 0.07)
card_material(brows_s, "Ethan_Brow", diffuse_of(first_mhmat(brow_file.parent)), 0.6)
card_material(lashes_s, "Ethan_Lash", diffuse_of(first_mhmat(lash_file.parent)), 0.5)


# ---------- generated hair and stubble (real ribbon geometry, exports to GLB) ----------
def strands(name, weight, count, segments, width, length_of, flow_of, lift, color):
    me = head.data
    me.calc_loop_triangles()
    tris, areas = [], []
    for t in me.loop_triangles:
        pts = [me.vertices[i].co for i in t.vertices]
        c = centroid(pts)
        w = weight(c)
        if w > 0:
            tris.append((pts, t.normal.copy()))
            areas.append(t.area * w)
    if not tris:
        raise RuntimeError(f"empty region for {name}")
    verts, faces = [], []
    for pts, n in random.choices(tris, weights=areas, k=count):
        a, b = random.random(), random.random()
        if a + b > 1:
            a, b = 1 - a, 1 - b
        p = pts[0] + (pts[1] - pts[0]) * a + (pts[2] - pts[0]) * b
        flow = flow_of(p)
        flow = (flow - n * flow.dot(n)).normalized()
        jitter = Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-1, 1))) * .25
        d = (flow + n * lift + jitter).normalized()
        step = length_of(p) * random.uniform(.7, 1.25) / segments
        side = d.cross(n).normalized() * width / 2
        base = len(verts)
        cur = p.copy()
        for s in range(segments + 1):
            taper = 1 - .85 * s / segments
            verts += [cur - side * taper, cur + side * taper]
            cur = cur + d * step
            d = (d * .75 + flow * .25 - n * .08).normalized()
        for s in range(segments):
            i = base + 2 * s
            faces.append((i, i + 1, i + 3, i + 2))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    m, _, _, B = new_material(name + "_Mat")
    B.inputs["Base Color"].default_value = (*color, 1)
    B.inputs["Roughness"].default_value = .42
    mesh.materials.append(m)
    return obj


top = lambda p: ramp(p.z - eye_z, .05, .095)
hair = strands("Ethan_Hair", scalp, 30000, 3, .00028,
               lambda p: .007 + .022 * top(p),
               lambda p: Vector((.25, -1, -.15)) if top(p) > .5 else Vector((0, .25, -1)),
               .35, (.028, .016, .009))
stubble = strands("Ethan_Beard", beard, 9000, 2, .00012,
                  lambda p: .0035, lambda p: Vector((p.x * 3, -.1, -1)), .7, (.035, .022, .014))

# ---------- save, render, export ----------
cam = studio(scene)
for d in ("renders", "source", "exports"):
    (OUT / d).mkdir(parents=True, exist_ok=True)
c = Vector((0, eye_y + .07, eye_z - .03))
face = Vector((0, eye_y, eye_z - .035))
for name, az, target, fh, el in (("front", 0, c, .42, 0), ("side", 90, c, .42, 0), ("three_quarter", 40, c, .42, 0),
                                 ("back", 180, c, .42, 0), ("face_closeup", 12, face, .23, 0),
                                 ("hair_beard_closeup", 58, c, .26, 8), ("game_camera", 25, c, .42, 50)):
    shot(scene, cam, OUT / "renders" / f"head_{name}.png", az, target, fh, el)

parts = [head, eyes_s, brows_s, lashes_s, hair, stubble]
bpy.data.orphans_purge(do_recursive=True)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "source" / "ethan_head.blend"), compress=True)
bpy.ops.object.select_all(action="DESELECT")
for o in parts:
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath=str(OUT / "exports" / "ethan_head.glb"), export_format="GLB", use_selection=True, export_apply=True)

report = {
    "blender": bpy.app.version_string,
    "stage": "head quality test (not game optimised)",
    "landmarks": {"eye_z": eye_z, "eye_y": eye_y, "mouth_z": mouth_z, "chin_z": chin_z, "lips_group_used": lips_found},
    "face_targets": FACE,
    "skin_source": skin_src.name,
    "parts": {o.name: mesh_stats(o) for o in parts},
}
(OUT / "renders" / "report.json").write_text(json.dumps(report, indent=2))
print("BUILD DONE")
