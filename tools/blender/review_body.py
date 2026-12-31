"""Review the base body: clay renders, wireframe, mesh checks and a temporary deformation test.

Env: OUT (folder written by body.py). The rig used for the test is not saved.
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy  # before bmesh/addon_utils with the pip module
import addon_utils
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
from head_common import shot, studio  # noqa: E402
from shape import MACRO, RACE  # noqa: E402

OUT = Path(os.environ["OUT"])
R = OUT / "renders"
report = json.loads((R / "body_report.json").read_text())
ONLY = os.environ.get("ONLY", "")


def open_blend():
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "source" / "ethan_body_base.blend"))
    scene = bpy.context.scene
    cam = studio(scene)
    scene.cycles.transparent_max_bounces = 32
    return scene, cam, bpy.data.objects["Ethan_Body"], bpy.data.objects["Ethan_Body_High"]


def clay(name, color):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = .7
    return m


scene, cam, cage, high = open_blend()

# ---------- mesh checks on the animation cage ----------
bm = bmesh.new()
bm.from_mesh(cage.data)
bm.verts.ensure_lookup_table()
bm.faces.ensure_lookup_table()
boundary = [e for e in bm.edges if e.is_boundary]
tree = BVHTree.FromBMesh(bm)
touching = 0
for a, b in tree.overlap(tree):
    if a < b and not set(bm.faces[a].verts) & set(bm.faces[b].verts):
        touching += 1
seen, islands = set(), 0
for v in bm.verts:
    if v.index not in seen:
        islands += 1
        stack = [v]
        seen.add(v.index)
        while stack:
            for e in stack.pop().link_edges:
                for w in e.verts:
                    if w.index not in seen:
                        seen.add(w.index)
                        stack.append(w)
report["cage"] = {
    "vertices": len(bm.verts),
    "faces": len(bm.faces),
    "quad_share": round(sum(len(f.verts) == 4 for f in bm.faces) / len(bm.faces), 4),
    "triangles": sum(len(f.verts) - 2 for f in bm.faces),
    "connected_pieces": islands,
    "open_edges": len(boundary),
    "edges_shared_by_3_faces": sum(len(e.link_faces) > 2 for e in bm.edges),
    "degenerate_faces": sum(f.calc_area() < 1e-10 for f in bm.faces),
    "self_intersecting_face_pairs": touching,
}
bm.free()
report["head_parts_triangles"] = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons)
                                  for o in bpy.data.objects if o.type == "MESH" and o not in (cage, high)}

# ---------- clay renders (the high surface, head hair kept for the silhouette) ----------
grey = clay("clay", (.36, .34, .32))
dark = clay("clay_hair", (.06, .055, .05))
cage.hide_render = True
high.hide_set(False)
high.hide_render = False
high.data.materials[0] = grey
for o in bpy.data.objects:
    if o.type == "MESH" and o not in (cage, high):
        hairy = any(k in o.name for k in ("Hair", "Beard", "Moustache", "Brows", "Lashes"))
        if not hairy:
            o.data.materials[0] = grey
H = report["height_m"]
mid = Vector((0, 0, H / 2))
scene.render.resolution_x, scene.render.resolution_y = 800, 1200
for name, az, el in (("front", 0, 0), ("three_quarter", 40, 0), ("side", 90, 0), ("back", 180, 0), ("game_camera", 25, 50)):
    if not ONLY or name in ONLY:
        shot(scene, cam, R / f"body_{name}.png", az, mid, H * 1.08, el)
pts = [v.co for v in cage.data.vertices]
hand = [p for p in pts if p.x > max(q.x for q in pts) - .14]
hand_c = sum(hand, Vector()) / len(hand)
left = [p for p in pts if p.x > 0 and p.z < .09]
foot_c = sum(left, Vector()) / len(left)
foot_c.x = 0
scene.render.resolution_x, scene.render.resolution_y = 900, 900
if not ONLY or "hand" in ONLY:
    shot(scene, cam, R / "body_hand.png", 0, hand_c, .27, 12)
    shot(scene, cam, R / "body_hand_side.png", 80, hand_c, .27, 5)
if not ONLY or "feet" in ONLY:
    shot(scene, cam, R / "body_feet.png", 30, foot_c, .42, 30)

# wireframe of the animation cage
if not ONLY or "wire" in ONLY:
    high.hide_render = True
    cage.hide_render = False
    cage.data.materials[0] = grey
    wire = cage.copy()
    wire.data = cage.data.copy()
    scene.collection.objects.link(wire)
    wire.data.materials[0] = clay("wire", (.01, .01, .01))
    mod = wire.modifiers.new("w", "WIREFRAME")
    mod.thickness = .0011
    mod.use_replace = True
    scene.render.resolution_x, scene.render.resolution_y = 800, 1200
    shot(scene, cam, R / "body_wire.png", 25, mid, H * 1.08, 0)

# head with its real materials, to compare with the approved head
if not ONLY or "head" in ONLY:
    scene, cam, cage, high = open_blend()
    cage.hide_render = True
    high.hide_set(False)
    high.hide_render = False
    lm = report["landmarks_world"]
    scene.render.resolution_x, scene.render.resolution_y = 900, 1100
    c = Vector((0, lm["eye_y"] + .07, lm["eye_z"] - .06))
    shot(scene, cam, R / "body_head_textured.png", 30, c, .46, 0)

# ---------- temporary rig: does the cage bend cleanly? ----------
if not ONLY or "pose" in ONLY:
    scene, cam, cage, high = open_blend()
    addon_utils.enable("bl_ext.user_default.mpfb", default_set=True)
    from bl_ext.user_default.mpfb.services.humanservice import HumanService
    from bl_ext.user_default.mpfb.services.targetservice import TargetService
    macro = TargetService.get_default_macro_info_dict()
    macro.update(MACRO)
    macro["race"] = dict(RACE)
    donor = HumanService.create_human(macro_detail_dict=macro, feet_on_ground=True)
    rig = HumanService.add_builtin_rig(donor, "game_engine")
    bpy.context.view_layer.update()
    names = {g.index: g.name for g in donor.vertex_groups}
    bones = {b.name for b in rig.data.bones}
    cage.vertex_groups.clear()
    groups = {n: cage.vertex_groups.new(name=n) for n in names.values() if n in bones}
    unweighted = 0
    for i in range(len(cage.data.vertices)):
        hit = False
        for g in donor.data.vertices[i].groups:
            if names[g.group] in groups and g.weight > 0:
                groups[names[g.group]].add([i], g.weight, "REPLACE")
                hit = True
        unweighted += not hit
    report["rig_test"] = {"rig": "MPFB game_engine (test only, not saved)", "bones": len(bones), "unweighted_vertices": unweighted}
    donor.hide_render = True
    cage.modifiers.new("arm", "ARMATURE").object = rig

    def turn(bone, axis, degrees):
        pb = rig.pose.bones[bone]
        head = pb.matrix.to_translation()
        rot = Matrix.Translation(head) @ Matrix.Rotation(math.radians(degrees), 4, axis) @ Matrix.Translation(-head)
        pb.matrix = rot @ pb.matrix
        bpy.context.view_layer.update()

    turn("upperarm_l", "Y", -50)
    turn("lowerarm_l", "X", 75)
    turn("upperarm_r", "X", 60)
    turn("lowerarm_r", "X", 60)
    turn("thigh_l", "X", 70)
    turn("calf_l", "X", -80)
    turn("spine_02", "Z", 15)
    for o in bpy.data.objects:
        if o.type == "MESH":
            o.hide_render = o != cage
    cage.data.materials[0] = clay("clay", (.36, .34, .32))
    scene.render.resolution_x, scene.render.resolution_y = 1000, 1200
    shot(scene, cam, R / "body_pose_test.png", 35, mid, H * 1.12, 8)

old = json.loads((R / "body_report.json").read_text())
old.update(report)
(R / "body_report.json").write_text(json.dumps(old, indent=2))
print("REVIEW DONE")
