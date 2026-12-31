"""Ethan Cole HEAD quality test: MPFB base + face targets + scripted surface detail,
baked skin maps, asset eyes/brows/lashes, clump-modelled hair and beard (hair.py). Neck-up only.
The masculine sculpt (masculine.py) and the brows (hair.build) are our own, not presets.

Env: OUT (output folder), ASSETS (unzipped makehuman_system_assets or the fetch_assets.py output).
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy  # must precede addon_utils when run through the pip "bpy" module
import addon_utils
import bmesh
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
import hair  # noqa: E402
import masculine  # noqa: E402
from head_common import mesh_stats, shot, studio  # noqa: E402

OUT = Path(os.environ["OUT"])
ASSETS = Path(os.environ["ASSETS"])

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
lash_file = find("eyelashes01.mhclo")
eyes, lashes = add("eyes", eyes_file), add("eyelashes", lash_file)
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
eyes_s, lashes_s = freeze(eyes, "Ethan_Eyes"), freeze(lashes, "Ethan_Lashes")
for o in (eyes, lashes):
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


# ---------- masculine sculpt: moves skin, lids, lashes and brows together ----------
masculine.sculpt([head, lashes_s], {"ex": ex, "eye_y": eye_y, "eye_z": eye_z, "mouth_z": mouth_z, "chin_z": chin_z})
mouth_z -= .0004
chin_z = min(p.co.z for p in head.data.vertices if abs(p.co.x) < .012 and p.co.y < eye_y + .02 and p.co.z > chin_z - .012)


# ---------- regions: the hair system defines where skin is shaded under hair ----------
lm = {"eye_y": eye_y, "eye_z": eye_z}
regions = hair.Head(head, lm)


# ---------- skin: build, bake, rebuild as image-based PBR ----------
lip_index = head.vertex_groups["lips"].index
tone = head.data.color_attributes.new("tone", "FLOAT_COLOR", "POINT")
for i, v in enumerate(head.data.vertices):
    p = v.co
    c = Vector((1.0, 1.0, 1.0))
    c = c.lerp(Vector((.66, .62, .60)), regions.beard_weight(p) * .8)
    c = c.lerp(Vector((.45, .38, .34)), regions.scalp_weight(p) * .85)
    red = g(p, (0, nose.y, nose.z), .016, .02, .012) + sum(g(p, (s * .045, eye_y, nose.z), .02, .04, .018) for s in (-1, 1))
    c = c.lerp(Vector((c.x, c.y * .90, c.z * .90)), min(red, 1) * .6)
    bags = sum(g(p, (s * ex, eye_y - .008, eye_z - .017), .016, .02, .006) for s in (-1, 1))
    c = c.lerp(c * .86, min(bags, 1))
    lips = any(g_.group == lip_index and g_.weight > .5 for g_ in v.groups)
    if lips:
        c = Vector((c.x * .88, c.y * .93, c.z * .93))                      # no rosy lips
    elif p.z < eye_z + .05:
        shade = math.exp(-(((p.z - mouth_z + .012) / .040) ** 2)) * (p.y < eye_y + .07)
        c = c.lerp(Vector((c.x * .84, c.y * .84, c.z * .86)), shade * .6)    # beard shadow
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
hsv.inputs["Saturation"].default_value = .90
hsv.inputs["Value"].default_value = .86
attr = N.new("ShaderNodeAttribute")
attr.attribute_name = "tone"
mul = N.new("ShaderNodeMixRGB")
mul.blend_type = "MULTIPLY"
mul.inputs["Fac"].default_value = 1.0
L.new(color.outputs["Color"], hsv.inputs["Color"])
L.new(hsv.outputs["Color"], mul.inputs["Color1"])
L.new(attr.outputs["Color"], mul.inputs["Color2"])
coord = N.new("ShaderNodeTexCoord")


def noise(scale):
    n = N.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = scale
    L.new(coord.outputs["Object"], n.inputs["Vector"])
    return n




def mottle(colour, scale, low, high):
    """Multiply the colour by fine noise: pores, sun spots and uneven tone."""
    ramp = N.new("ShaderNodeMapRange")
    ramp.inputs["From Min"].default_value = .35
    ramp.inputs["From Max"].default_value = .65
    ramp.inputs["To Min"].default_value = low
    ramp.inputs["To Max"].default_value = high
    L.new(noise(scale).outputs["Fac"], ramp.inputs["Value"])
    mix = N.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.inputs["Fac"].default_value = 1.0
    L.new(colour, mix.inputs["Color1"])
    L.new(ramp.outputs["Result"], mix.inputs["Color2"])
    return mix.outputs["Color"]


L.new(mottle(mottle(mul.outputs["Color"], 70, .92, 1.04), 620, .88, 1.05), B.inputs["Base Color"])
rough = N.new("ShaderNodeMapRange")
rough.inputs["To Min"].default_value = .44
rough.inputs["To Max"].default_value = .68
L.new(noise(140).outputs["Fac"], rough.inputs["Value"])
L.new(rough.outputs["Result"], B.inputs["Roughness"])
bump = N.new("ShaderNodeBump")
bump.inputs["Strength"].default_value = .65
bump.inputs["Distance"].default_value = .0008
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




def deeper_brown(source):
    """The stock iris reads red; pull its saturated pixels toward a darker, neutral brown."""
    img = bpy.data.images.load(str(source))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(-1, 4)
    rgb = px[:, :3]
    sat = np.clip((rgb.max(1) - rgb.min(1)) * 4, 0, 1)[:, None]
    brown = rgb.mean(1, keepdims=True) * np.array((1.05, .95, .72), np.float32)
    px[:, :3] = rgb * (1 - sat) + brown * sat
    res = bpy.data.images.new("eyes_deep_brown", w, h, alpha=True)
    res.pixels.foreach_set(px.ravel())
    res.filepath_raw = str(OUT / "textures" / "eyes_deep_brown.png")
    res.file_format = "PNG"
    res.save()
    return res.filepath_raw


card_material(eyes_s, "Ethan_Eye", deeper_brown(diffuse_of(find("brown.mhmat"))), 0.07)
card_material(lashes_s, "Ethan_Lash", diffuse_of(first_mhmat(lash_file.parent)), 0.5)


# ---------- hair, beard, brows, lashes ----------
_, hair_parts = hair.build(head, lm, OUT, lashes_s)

# ---------- save, render, export ----------
cam = studio(scene)
scene.cycles.transparent_max_bounces = 48  # stacked alpha cards turn black otherwise
for d in ("renders", "source", "exports"):
    (OUT / d).mkdir(parents=True, exist_ok=True)
c = Vector((0, eye_y + .07, eye_z - .025))
face = Vector((0, eye_y, eye_z - .055))
temple = Vector((0, eye_y + .06, eye_z + .01))
VIEWS = (("front", 0, c, .38, 0), ("three_quarter", 40, c, .38, 0), ("three_quarter_right", -40, c, .38, 0),
         ("side", 90, c, .38, 0), ("back", 180, c, .38, 0), ("game_camera", 25, c, .38, 50), ("top", 0, c, .34, 85),
         ("beard_closeup", 14, face, .20, 0), ("temple_closeup", 72, temple, .21, 4))
for name, az, target, fh, el in VIEWS:
    shot(scene, cam, OUT / "renders" / f"head_{name}.png", az, target, fh, el)

parts = [head, eyes_s, lashes_s, *hair_parts]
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
