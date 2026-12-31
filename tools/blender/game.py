"""Game version of Ethan: LOD0/1/2, one hair atlas, game skeleton, test animations, GLB export.

Env: OUT, SOURCE (approved body-base .blend; only read). Nothing in SOURCE is modified.
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy  # before addon_utils/bmesh
import addon_utils
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
import anim  # noqa: E402
import game_hair  # noqa: E402
import hair  # noqa: E402
from shape import MACRO, RACE  # noqa: E402

OUT, SOURCE = Path(os.environ["OUT"]), Path(os.environ["SOURCE"])
for d in ("source", "exports", "textures", "renders"):
    (OUT / d).mkdir(parents=True, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
if addon_utils.enable("bl_ext.user_default.mpfb", default_set=True) is None:
    raise RuntimeError("MPFB could not be enabled")
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

scene = bpy.context.scene
report = json.loads((SOURCE.parent.parent / "renders" / "body_report.json").read_text())
lm = {"eye_y": report["landmarks_world"]["eye_y"], "eye_z": report["landmarks_world"]["eye_z"]}
cage, high = bpy.data.objects["Ethan_Body"], bpy.data.objects["Ethan_Body_High"]
eyes, lashes = bpy.data.objects["Ethan_Eyes"], bpy.data.objects["Ethan_Lashes"]
head = hair.Head(high, lm)


def tris(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def link(obj, coll):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)


# ---------- textures: per-level sizes, compact formats ----------
def texture(source, name, size, data=False, fmt="JPEG"):
    """A fresh resized image (a copy of a packed image would keep exporting the old bytes)."""
    small = bpy.data.images[source].copy()
    small.scale(size, size)
    px = np.empty(size * size * 4, np.float32)
    small.pixels.foreach_get(px)
    bpy.data.images.remove(small)
    if not px[0::4].any():
        raise RuntimeError(f"empty pixels while resizing {source}")
    img = bpy.data.images.new(name, size, size, alpha=True, is_data=data)
    img.pixels.foreach_set(px)
    img.update()
    img.filepath_raw = str(OUT / "textures" / f"{name}.{'jpg' if fmt == 'JPEG' else 'png'}")
    img.file_format = fmt
    img.save(quality=90)
    img.pack()
    return img


atlas0 = game_hair.build_atlas(OUT / "textures" / "hair_atlas_2048.png")


def body_material(level, size):
    m = bpy.data.materials.new(f"Ethan_Skin_LOD{level}")
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    B = N["Principled BSDF"]

    def node(img):
        t = N.new("ShaderNodeTexImage")
        t.image = img
        return t
    L.new(node(texture("body_basecolor", f"skin_color_{size}", size)).outputs["Color"], B.inputs["Base Color"])
    B.inputs["Roughness"].default_value = .57
    if level < 2:
        nm = N.new("ShaderNodeNormalMap")
        L.new(node(texture("body_normal", f"skin_normal_{size // 2}", size // 2, True)).outputs["Color"], nm.inputs["Color"])
        L.new(nm.outputs["Normal"], B.inputs["Normal"])
    return m


def eye_material(level, size):
    m = bpy.data.materials.new(f"Ethan_Eyes_LOD{level}")
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    t = N.new("ShaderNodeTexImage")
    source = eyes.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Base Color"].links[0].from_node.image.name
    t.image = texture(source, f"eyes_{size}", size)
    L.new(t.outputs["Color"], N["Principled BSDF"].inputs["Base Color"])
    N["Principled BSDF"].inputs["Roughness"].default_value = .08
    return m


def hair_materials(level, size):
    atlas = atlas0 if size == 2048 else texture(atlas0.name, f"hair_atlas_{size}", size, fmt="PNG")
    return (game_hair.material(f"Ethan_HairSolid_LOD{level}", atlas, .38),
            game_hair.material(f"Ethan_HairSoft_LOD{level}", atlas))


# ---------- skeleton fitted to the sculpted body ----------
macro = TargetService.get_default_macro_info_dict()
macro.update(MACRO)
macro["race"] = dict(RACE)
donor = HumanService.create_human(macro_detail_dict=macro, feet_on_ground=True)
rig = HumanService.add_builtin_rig(donor, "game_engine")
bpy.context.view_layer.update()
names = {g.index: g.name for g in donor.vertex_groups}
count = len(cage.data.vertices)
deform = {b.name for b in rig.data.bones}
weights = []
for i in range(count):
    w = sorted(((g.weight, names[g.group]) for g in donor.data.vertices[i].groups if names[g.group] in deform and g.weight > 0), reverse=True)[:4]
    total = sum(x for x, _ in w)
    if not total:
        raise RuntimeError(f"unweighted vertex {i}")
    weights.append({n: x / total for x, n in w})                       # at most 4 bones: Android skinning

# move every joint by however much the surrounding skin moved during sculpting
def evaluated_surface(obj):
    shown = [(m, m.show_viewport) for m in obj.modifiers]
    for m, _ in shown:
        m.show_viewport = False
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    co = [obj.matrix_world @ v.co for v in ev.to_mesh().vertices]
    ev.to_mesh_clear()
    for m, state in shown:
        m.show_viewport = state
    return co


donor_co = evaluated_surface(donor)[:count]
kd = KDTree(count)
for i, p in enumerate(donor_co):
    kd.insert(p, i)
kd.balance()


def joint_shift(p):
    near = kd.find_n(p, 60)
    total, d = 0.0, Vector()
    for _, i, dist in near:
        w = 1 / (dist + .005)
        d += (cage.data.vertices[i].co - donor_co[i]) * w
        total += w
    return d / total


matrix = rig.matrix_world.copy()
rig.data.transform(matrix)
rig.matrix_world.identity()
rig.parent = None


# MPFB's auto fit ignores the body shape (hands ended 10 cm off): place every joint from the mesh itself
shaped = evaluated_surface(donor)
if len(shaped) != len(donor.data.vertices):
    raise RuntimeError("helper vertices are missing")
spec = json.loads((Path(sys.modules["bl_ext.user_default.mpfb"].__file__).parent / "data/rigs/standard/rig.game_engine.json").read_text())
spec = spec.get("bones", spec)


def joint(end):
    if end["strategy"] == "CUBE":
        index = donor.vertex_groups[end["cube_name"]].index
        ids = [v.index for v in donor.data.vertices if any(g.group == index for g in v.groups)]
    elif end["strategy"] == "MEAN":
        ids = end["vertex_indices"]
    elif end["strategy"] == "VERTEX":
        ids = [end["vertex_index"]]
    else:
        return None
    return sum((shaped[i] for i in ids), Vector()) / len(ids)


bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for b in rig.data.edit_bones:
    b.use_connect = False
for b in rig.data.edit_bones:
    if b.name.lower() == "root":
        continue
    h, t = joint(spec[b.name]["head"]), joint(spec[b.name]["tail"])
    if h is not None:
        b.head = h + joint_shift(h)
    if t is not None:
        b.tail = t + joint_shift(t)
bpy.ops.object.mode_set(mode="OBJECT")
rig.name = rig.data.name = "Ethan_Rig"
bpy.data.objects.remove(donor, do_unlink=True)


def bind(obj, table):
    obj.vertex_groups.clear()
    groups = {}
    for i, w in enumerate(table):
        for n, x in w.items():
            if n not in groups:
                groups[n] = obj.vertex_groups.new(name=n)
            groups[n].add([i], x, "REPLACE")
    obj.parent = rig
    obj.modifiers.new("Armature", "ARMATURE").object = rig


# ---------- body levels ----------
def decimated(source, name, ratio):
    obj = source.copy()
    obj.data = source.data.copy()
    obj.name = name
    scene.collection.objects.link(obj)
    keep = obj.vertex_groups.new(name="keep")                           # spend triangles on face and hands
    for v in obj.data.vertices:
        x = abs(v.co.x)
        important = 1.0 if v.co.z > lm["eye_z"] - .13 or x > .50 else 0.0
        keep.add([v.index], 1.0 - .75 * important, "REPLACE")
    mod = obj.modifiers.new("d", "DECIMATE")
    mod.ratio = ratio
    mod.vertex_group = keep.name
    mod.use_collapse_triangulate = True
    deps = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
    obj.modifiers.clear()
    obj.data = mesh
    return obj


bpy.context.view_layer.update()


def transfer(body_co_tree, body_weights, p):
    near = body_co_tree.find_n(p, 3)
    out, total = {}, 0.0
    for _, i, dist in near:
        k = 1 / (dist + .001)
        total += k
        for n, x in body_weights[i].items():
            out[n] = out.get(n, 0) + x * k
    top = sorted(out.items(), key=lambda t: -t[1])[:4]
    s = sum(x for _, x in top)
    return {n: x / s for n, x in top}


def weights_of(obj):
    idx = {g.index: g.name for g in obj.vertex_groups}
    table = []
    for v in obj.data.vertices:
        w = sorted(((g.weight, idx[g.group]) for g in v.groups if idx[g.group] in deform and g.weight > 0), reverse=True)[:4]
        s = sum(x for x, _ in w)
        table.append({n: x / s for x, n in w})
    return table


def clear_of_skin(verts, faces, body, floor=.0007):
    """Coarse hair must never dip under the coarser skin: push vertices and face centres out."""
    tree = BVHTree.FromPolygons([v.co for v in body.data.vertices], [list(p.vertices) for p in body.data.polygons])

    def lack(p):
        q, n, _, d = tree.find_nearest(p)
        signed = (p - q).dot(n)
        return (floor - signed, n) if signed < floor and d < .012 else (0, n)
    for _ in range(4):
        push = [Vector() for _ in verts]
        for i, p in enumerate(verts):
            d, n = lack(p)
            if d > 0:
                push[i] = n * d
        for f in faces:
            pts = [verts[i] for i in f]
            samples = [sum(pts, Vector()) / len(pts)] + [(pts[k] + pts[(k + 1) % len(pts)]) / 2 for k in range(len(pts))]
            for s in samples:
                d, n = lack(s)
                if d > 0:
                    for i in f:
                        if d > push[i].length:
                            push[i] = n * d
        for i in range(len(verts)):
            verts[i] = verts[i] + push[i]


summary = {}
# copies taken before the cage gets groups/modifiers
bodies = {0: decimated(cage, "Ethan_Body_LOD0", 1.0), 1: decimated(cage, "Ethan_Body_LOD1", .42), 2: decimated(cage, "Ethan_Body_LOD2", .15)}
bodies[0].data = cage.data.copy()                                       # LOD0 = the approved 26,756 triangles, untouched
base_tree = KDTree(count)
for i, v in enumerate(cage.data.vertices):
    base_tree.insert(v.co, i)
base_tree.balance()

# the source eye has a transparent cornea shell: drop it, the game eye is one opaque surface
eye_img = eyes.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Base Color"].links[0].from_node.image
ew, eh = eye_img.size
alpha = np.empty(ew * eh * 4, np.float32)
eye_img.pixels.foreach_get(alpha)
alpha = alpha.reshape(eh, ew, 4)[..., 3]
bm = bmesh.new()
bm.from_mesh(eyes.data)
uv = bm.loops.layers.uv.active


def see_through(face):
    pts = [loop[uv].uv for loop in face.loops]
    c = sum(pts, Vector((0, 0))) / len(pts)
    return alpha[int(min(max(c.y, 0), 1) * (eh - 1)), int(min(max(c.x, 0), 1) * (ew - 1))] < .5


cornea = [f for f in bm.faces if see_through(f)]
print("cornea faces removed", len(cornea), "of", len(bm.faces), flush=True)
bmesh.ops.delete(bm, geom=cornea, context="FACES")
bm.to_mesh(eyes.data)
bm.free()
eye_tris = {0: .80, 1: .32, 2: .12}
for level, (skin_size, hair_size, eye_size) in enumerate(((2048, 2048, 256), (1024, 1024, 128), (512, 512, 64))):
    coll = bpy.data.collections.new(f"LOD{level}")
    scene.collection.children.link(coll)
    body = bodies[level]
    body.name = f"Ethan_Body_LOD{level}"
    link(body, coll)
    body_weights = [weights[base_tree.find(v.co)[1]] for v in body.data.vertices]
    body.data.materials.clear()
    body.data.materials.append(body_material(level, skin_size))
    for p in body.data.polygons:
        p.material_index = 0
        p.use_smooth = True
    body_tree = KDTree(len(body.data.vertices))
    for i, v in enumerate(body.data.vertices):
        body_tree.insert(v.co, i)
    body_tree.balance()

    parts = game_hair.build(head, lashes, level)
    clear_of_skin(parts.verts, [f for f, s in zip(parts.faces, parts.soft)], body)
    me = bpy.data.meshes.new(f"Ethan_Hair_LOD{level}")
    me.from_pydata(parts.verts, [], parts.faces)
    layer = me.uv_layers.new(name="UVMap")
    loop = 0
    for f in parts.faces:
        for i in f:
            layer.data[loop].uv = parts.uvs[i]
            loop += 1
    solid, soft = hair_materials(level, hair_size)
    me.materials.append(solid)
    me.materials.append(soft)
    for p, s in zip(me.polygons, parts.soft):
        p.material_index = int(s)
        p.use_smooth = True
    # weld the crown pole and drop zero-area faces
    bm = bmesh.new()
    bm.from_mesh(me)
    rigid_layer = bm.verts.layers.int.new("rigid")
    bm.verts.ensure_lookup_table()
    for v, r in zip(bm.verts, parts.rigid):
        v[rigid_layer] = int(r)
    bmesh.ops.dissolve_degenerate(bm, dist=.00004, edges=bm.edges)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me)
    bm.free()
    hair_obj = bpy.data.objects.new(me.name, me)
    coll.objects.link(hair_obj)
    rigid = [d.value for d in me.attributes["rigid"].data]
    hair_weights = [{"head": 1.0} if r else transfer(body_tree, body_weights, v.co) for r, v in zip(rigid, me.vertices)]

    eye = decimated(eyes, f"Ethan_Eyes_LOD{level}", eye_tris[level])
    link(eye, coll)
    eye.data.materials.clear()
    eye.data.materials.append(eye_material(level, eye_size))
    for p in eye.data.polygons:
        p.material_index = 0

    bind(body, body_weights)
    bind(hair_obj, hair_weights)
    bind(eye, [{"head": 1.0}] * len(eye.data.vertices))
    summary[f"LOD{level}"] = {"body": tris(body), "hair_beard_brows": tris(hair_obj), "eyes": tris(eye),
                              "total": tris(body) + tris(hair_obj) + tris(eye), "materials": 4, "texture_skin": skin_size, "texture_hair": hair_size}
    print("LEVEL", level, summary[f"LOD{level}"], flush=True)

# drop the source objects from the game file (they stay in the untouched source .blend)
keep = {rig, *(o for c in scene.collection.children if c.name.startswith("LOD") for o in c.objects)}
for o in list(bpy.data.objects):
    if o not in keep:
        bpy.data.objects.remove(o, do_unlink=True)
for c in list(bpy.data.collections):
    if not c.name.startswith("LOD"):
        bpy.data.collections.remove(c)

link(rig, scene.collection)                                              # MPFB may park it in its own collection
anim.create_all(rig)
bpy.data.orphans_purge(do_recursive=True)
for c in scene.collection.children:
    lc = bpy.context.view_layer.layer_collection.children[c.name]
    lc.hide_viewport = c.name != "LOD0"
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "source" / "ethan_game.blend"), compress=True)
for c in scene.collection.children:
    bpy.context.view_layer.layer_collection.children[c.name].hide_viewport = False
for level in range(3):
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    for o in bpy.data.collections[f"LOD{level}"].objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.gltf(filepath=str(OUT / "exports" / f"ethan_LOD{level}.glb"), export_format="GLB", use_selection=True,
                              export_animations=level == 0, export_animation_mode="ACTIONS", export_skins=True)
    summary[f"LOD{level}"]["glb_bytes"] = (OUT / "exports" / f"ethan_LOD{level}.glb").stat().st_size
(OUT / "renders" / "game_report.json").write_text(json.dumps(
    {"levels": summary, "bones": len(rig.data.bones), "clips": [a.name for a in bpy.data.actions],
     "blend_bytes": (OUT / "source" / "ethan_game.blend").stat().st_size}, indent=2))
print("GAME DONE", flush=True)
