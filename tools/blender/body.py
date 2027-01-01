"""Ethan Cole BASE BODY: one continuous naked mannequin mesh, head included. No clothing or gear.

The head is rebuilt with exactly the approved steps; hair, brows, lashes and eyes are appended
from the approved head .blend. The pelvis stays smooth (helper geometry is not used).

Env: OUT, ASSETS, HEAD_BLEND (approved head .blend from build_head.py).
Objects: Ethan_Body (animation/game cage), Ethan_Body_High (one subdivision, same surface).
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy  # before addon_utils
import addon_utils
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).parent))
import masculine  # noqa: E402
from shape import FACE, MACRO, RACE  # noqa: E402

OUT = Path(os.environ["OUT"])
HEAD_BLEND = os.environ["HEAD_BLEND"]
for d in ("source", "exports", "textures", "renders"):
    (OUT / d).mkdir(parents=True, exist_ok=True)

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
if addon_utils.enable("bl_ext.user_default.mpfb", default_set=True) is None:
    raise RuntimeError("MPFB could not be enabled")
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

scene = bpy.context.scene
TARGETS = Path(sys.modules["bl_ext.user_default.mpfb"].__file__).parent / "data" / "targets"
step = masculine.step


def freeze(obj, name):
    deps = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
    mesh.transform(obj.matrix_world)
    new = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(new)
    return new


def human(name, **change):
    macro = TargetService.get_default_macro_info_dict()
    macro.update(MACRO, **change)
    macro["race"] = dict(RACE)
    source = HumanService.create_human(macro_detail_dict=macro, feet_on_ground=True)
    for cat, items in FACE.items():
        for key, w in items.items():
            TargetService.load_target(source, str(TARGETS / cat / f"{key}.target.gz"), weight=w, name=key)
    bpy.context.view_layer.update()
    groups = [g.name for g in source.vertex_groups]
    mesh_obj = freeze(source, name)
    if not mesh_obj.vertex_groups:
        for g in groups:
            mesh_obj.vertex_groups.new(name=g)
    bpy.data.objects.remove(source, do_unlink=True)
    return mesh_obj


cage = human("Ethan_Body")
strong = human("Ethan_Strong", muscle=.92, weight=.53)
if len(cage.data.vertices) != len(strong.data.vertices):
    raise RuntimeError("topology mismatch")


def centre(pts):
    return sum(pts, Vector()) / len(pts)


# approved landmarks (measured by build_head from the same base)
head_report = json.loads((Path(HEAD_BLEND).parent.parent / "renders" / "report.json").read_text())["landmarks"]
ey, ez, mz = head_report["eye_y"], head_report["eye_z"], head_report["mouth_z"] + .0004
co = [v.co.copy() for v in cage.data.vertices]
nose = min((p for p in co if abs(p.x) < .006 and ez - .07 < p.z < ez - .01), key=lambda p: p.y)
cz = min(p.z for p in co if abs(p.x) < .012 and p.y < nose.y + .045 and ez - .16 < p.z < nose.z - .04)

# athletic build below the neck only: the head and face are not touched
ring = [i for i, p in enumerate(co) if cz - .09 < p.z < cz - .05 and abs(p.x) < .09]
offset = centre([co[i] for i in ring]) - centre([strong.data.vertices[i].co for i in ring])
for v, s in zip(cage.data.vertices, strong.data.vertices):
    m = 1 - step(cz - .17, cz - .06, v.co.z)
    v.co = v.co.lerp(s.co + offset, m)
bpy.data.objects.remove(strong, do_unlink=True)

# ---------- own muscle pass: swell each muscle belly along the surface normal ----------
# skin weights of a temporary rig say which limb a vertex belongs to; metres of gain per muscle
macro = TargetService.get_default_macro_info_dict()
macro.update(MACRO)
macro["race"] = dict(RACE)
donor = HumanService.create_human(macro_detail_dict=macro, feet_on_ground=True)
rig = HumanService.add_builtin_rig(donor, "game_engine")
bpy.context.view_layer.update()
group_name = {g.index: g.name for g in donor.vertex_groups}
joints = {b.name: (rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local) for b in rig.data.bones}


def bell(x, centre_at, width):
    return math.exp(-((x - centre_at) / width) ** 2)


# limb: [(position along bone 0..1, spread, gain, preferred side as a direction or None)]
BELLIES = {
    "upperarm": [(.10, .22, .0095, None), (.55, .22, .0085, None)],          # deltoid, biceps and triceps
    "lowerarm": [(.22, .24, .0065, None)],
    "thigh": [(.42, .30, .0120, None)],
    "calf": [(.28, .18, .0130, Vector((0, 1, 0))), (.30, .24, .0040, None)],
}
cage.data.update()
normals = [v.normal.copy() for v in cage.data.vertices]
chest_z = joints["spine_03"][0].z * .35 + joints["spine_03"][1].z * .65
swell = []
for i, v in enumerate(cage.data.vertices):
    p, n = v.co, normals[i]
    gain = 0.0
    for g in donor.data.vertices[i].groups:
        bone = group_name[g.group]
        limb = bone[:-2].split("_twist")[0]
        if limb not in BELLIES or bone not in joints:
            continue
        a, b = joints[limb + bone[-2:]]
        t = (p - a).dot(b - a) / (b - a).length_squared
        for at, spread, size, side in BELLIES[limb]:
            facing = 1.0 if side is None else max(n.dot(side), 0.0)
            gain += g.weight * size * bell(t, at, spread) * facing
    front, x = max(-n.y, 0.0), abs(p.x)
    gain += .0085 * bell(x, .085, .060) * bell(p.z, chest_z, .055) * front                 # chest
    gain += .0100 * bell(x, .135, .050) * bell(p.z, chest_z - .075, .100) * abs(n.x)       # lats, V shape
    gain += .0050 * bell(x, .090, .070) * bell(p.z, chest_z + .010, .090) * max(n.y, 0.0)  # upper back
    swell.append(gain * (1 - step(cz - .12, cz - .05, p.z)))                               # never the head
neighbours = [[] for _ in swell]
for e in cage.data.edges:
    a, b = e.vertices
    neighbours[a].append(b)
    neighbours[b].append(a)
for _ in range(3):                                                                         # no creases
    swell = [.5 * d + .5 * sum(swell[j] for j in neighbours[i]) / len(neighbours[i]) for i, d in enumerate(swell)]
for i, v in enumerate(cage.data.vertices):
    v.co = v.co + normals[i] * swell[i]
bpy.data.objects.remove(donor, do_unlink=True)
bpy.data.objects.remove(rig, do_unlink=True)

# one Catmull-Clark level: the first len(cage) vertices of the result are the cage vertices
count = len(cage.data.vertices)
high = cage.copy()
high.data = cage.data.copy()
scene.collection.objects.link(high)
sub = high.modifiers.new("Sub", "SUBSURF")
sub.levels = sub.render_levels = 1
bpy.context.view_layer.update()
tmp = freeze(high, "Ethan_Body_High")
bpy.data.objects.remove(high, do_unlink=True)
high = tmp
high.name = "Ethan_Body_High"

with bpy.data.libraries.load(HEAD_BLEND) as (src, dst):
    dst.objects = [n for n in src.objects if n.startswith("Ethan_")]
loaded = {o.name.split(".")[0]: o for o in dst.objects}
approved = loaded.pop("Ethan_Head")
features = list(loaded.values())
eyes = loaded["Ethan_Eyes"]
ex = sum(abs(v.co.x) for v in eyes.data.vertices) / len(eyes.data.vertices)
lm = {"ex": ex, "eye_y": ey, "eye_z": ez, "mouth_z": mz, "nose_y": nose.y, "nose_z": nose.z, "chin_z": cz}
masculine.detail(high, lm)
lm["mouth_z"] = head_report["mouth_z"] + .0004
masculine.sculpt([high], lm)

# broader shoulders: move the upper torso and arms outward, legs and waist unchanged
waist, chest = cz - .50, cz - .20
for v in high.data.vertices:
    p = v.co
    weight = max(step(waist, chest, p.z), step(.22, .28, abs(p.x))) * (1 - step(cz - .10, cz - .03, p.z))
    v.co.x += math.copysign(.016 * step(.04, .19, abs(p.x)) * weight, p.x)
for i in range(count):
    cage.data.vertices[i].co = high.data.vertices[i].co
for o in (cage, high):
    o.data.update()
    for p in o.data.polygons:
        p.use_smooth = True


# ---------- one skin set: approved head texture, matching neutral tone below the neck ----------
def pixels(img):
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(h, w, 4)


head_mat = approved.data.materials[0]
tree = head_mat.node_tree
bsdf = tree.nodes["Principled BSDF"]
base_img = bsdf.inputs["Base Color"].links[0].from_node.image
rough_img = bsdf.inputs["Roughness"].links[0].from_node.image
normal_img = bsdf.inputs["Normal"].links[0].from_node.inputs["Color"].links[0].from_node.image

base_px = pixels(base_img)
uv = approved.data.uv_layers[0].data
samples = []
for loop, d in zip(approved.data.loops, uv):
    p = approved.data.vertices[loop.vertex_index].co
    if cz - .095 < p.z < cz - .06:
        h, w = base_px.shape[:2]
        samples.append(base_px[int(d.uv.y * (h - 1)), int(d.uv.x * (w - 1)), :3])
tone = np.median(np.array(samples), 0)


def srgb_to_linear(c):
    return [float(((x + .055) / 1.055) ** 2.4) if x > .04045 else float(x / 12.92) for x in c]


attr = high.data.color_attributes.new("headmask", "FLOAT_COLOR", "POINT")
for i, v in enumerate(high.data.vertices):
    w = step(cz - .105, cz - .065, v.co.z) if v.co.y < ey + .2 and abs(v.co.x) < .2 else 0.0
    attr.data[i].color = (w, w, w, 1)


def bake(name, image, flat, data):
    m = bpy.data.materials.new("bake_" + name)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    N.remove(N["Principled BSDF"])
    t = N.new("ShaderNodeTexImage")
    t.image = image
    a = N.new("ShaderNodeAttribute")
    a.attribute_name = "headmask"
    flat_rgb = N.new("ShaderNodeRGB")
    flat_rgb.outputs[0].default_value = (*flat, 1)
    body_colour = flat_rgb.outputs[0]
    if name == "basecolor":
        for scale, low, high_v in ((18, .93, 1.05), (600, .92, 1.04)):
            noise = N.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = scale
            coord = N.new("ShaderNodeTexCoord")
            L.new(coord.outputs["Object"], noise.inputs["Vector"])
            ramp = N.new("ShaderNodeMapRange")
            ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = .35, .65
            ramp.inputs["To Min"].default_value, ramp.inputs["To Max"].default_value = low, high_v
            L.new(noise.outputs["Fac"], ramp.inputs["Value"])
            mul = N.new("ShaderNodeMixRGB")
            mul.blend_type = "MULTIPLY"
            mul.inputs["Fac"].default_value = 1
            L.new(body_colour, mul.inputs["Color1"])
            L.new(ramp.outputs["Result"], mul.inputs["Color2"])
            body_colour = mul.outputs["Color"]
    mix = N.new("ShaderNodeMixRGB")
    L.new(a.outputs["Color"], mix.inputs["Fac"])
    L.new(body_colour, mix.inputs["Color1"])
    L.new(t.outputs["Color"], mix.inputs["Color2"])
    emit = N.new("ShaderNodeEmission")
    L.new(mix.outputs["Color"], emit.inputs["Color"])
    L.new(emit.outputs["Emission"], N["Material Output"].inputs["Surface"])
    res = bpy.data.images.new("body_" + name, 2048, 2048, alpha=False)
    if data:
        res.colorspace_settings.name = "Non-Color"
    target = N.new("ShaderNodeTexImage")
    target.image = res
    N.active = target
    high.data.materials.clear()
    high.data.materials.append(m)
    bpy.ops.object.select_all(action="DESELECT")
    high.select_set(True)
    bpy.context.view_layer.objects.active = high
    bpy.ops.object.bake(type="EMIT", margin=8)
    kind, ext = ("PNG", "png") if name == "normal" else ("JPEG", "jpg")   # keeps the GLB small
    res.filepath_raw = str(OUT / "textures" / f"body_{name}.{ext}")
    res.file_format = kind
    res.save()
    res.pack()
    return res


scene.render.engine = "CYCLES"
scene.cycles.samples = 4
baked = {"basecolor": bake("basecolor", base_img, srgb_to_linear(tone), False),
         "roughness": bake("roughness", rough_img, (.57, .57, .57), True),
         "normal": bake("normal", normal_img, (.5, .5, 1.0), True)}

skin = bpy.data.materials.new("Ethan_Body_Skin")
skin.use_nodes = True
N, L = skin.node_tree.nodes, skin.node_tree.links
B = N["Principled BSDF"]
for key, socket in (("basecolor", "Base Color"), ("roughness", "Roughness")):
    n = N.new("ShaderNodeTexImage")
    n.image = baked[key]
    L.new(n.outputs["Color"], B.inputs[socket])
n = N.new("ShaderNodeTexImage")
n.image = baked["normal"]
nm = N.new("ShaderNodeNormalMap")
L.new(n.outputs["Color"], nm.inputs["Color"])
L.new(nm.outputs["Normal"], B.inputs["Normal"])
B.inputs["Subsurface Weight"].default_value = 1.0
B.inputs["Subsurface Scale"].default_value = .004
B.inputs["Subsurface Radius"].default_value = (1.0, .45, .22)
for o in (cage, high):
    o.data.materials.clear()
    o.data.materials.append(skin)
    for p in o.data.polygons:
        p.material_index = 0


# ---------- proof that the approved head is unchanged ----------
tree_kd = KDTree(len(high.data.vertices))
for i, v in enumerate(high.data.vertices):
    tree_kd.insert(v.co, i)
tree_kd.balance()
dev = [tree_kd.find(v.co)[2] for v in approved.data.vertices if v.co.z > cz - .03]
head_dev = {"vertices": len(dev), "max_mm": round(max(dev) * 1000, 3), "mean_mm": round(sum(dev) / len(dev) * 1000, 4)}
bpy.data.objects.remove(approved, do_unlink=True)

# stand on the ground: move everything together
lift = -min(v.co.z for v in cage.data.vertices)
everything = [cage, high, *features]
for o in features:
    if o.name not in scene.collection.objects:
        scene.collection.objects.link(o)
for o in everything:
    for v in o.data.vertices:
        v.co.z += lift
hair_coll = bpy.data.collections.new("Head_Hair")
scene.collection.children.link(hair_coll)
for o in features:
    if any(k in o.name for k in ("Hair", "Beard", "Moustache")):
        hair_coll.objects.link(o)
        scene.collection.objects.unlink(o)
high.hide_set(True)
high.hide_render = True

zs = [v.co.z for v in cage.data.vertices]
report = {"height_m": round(max(zs) - min(zs), 3), "head_vs_approved": head_dev,
          "landmarks_world": {"eye_y": ey, "eye_z": ez + lift, "chin_z": cz + lift}}
(OUT / "renders" / "body_report.json").write_text(json.dumps(report, indent=2))
bpy.data.orphans_purge(do_recursive=True)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "source" / "ethan_body_base.blend"), compress=True)
bpy.ops.object.select_all(action="DESELECT")
for o in [cage, *features]:
    o.select_set(True)
bpy.ops.export_scene.gltf(filepath=str(OUT / "exports" / "ethan_body_base.glb"), export_format="GLB", use_selection=True)
print("BODY DONE", json.dumps(report), flush=True)
