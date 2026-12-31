"""Before/after renders, LOD renders, animation frames and deformation measurements.

Env: OUT (written by game.py), SOURCE (approved body-base .blend), ONLY=before,after,lod,anim
Full-body pictures use neutral clay; head close-ups use the real materials.
"""
import json
import os
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
from head_common import shot, studio  # noqa: E402

OUT, SOURCE = Path(os.environ["OUT"]), Path(os.environ["SOURCE"])
R = OUT / "renders"
ONLY = os.environ.get("ONLY", "before,after,lod,anim").split(",")
lm = json.loads((SOURCE.parent.parent / "renders" / "body_report.json").read_text())["landmarks_world"]
head_c = Vector((0, lm["eye_y"] + .07, lm["eye_z"] - .025))
mid = Vector((0, 0, .89))
HEAD_VIEWS = (("front", 0, 0), ("three_quarter", 40, 0), ("left", 90, 0), ("right", -90, 0), ("back", 180, 0), ("game", 25, 50))
BODY_VIEWS = (("front", 0, 0), ("left", 90, 0), ("back", 180, 0), ("right", -90, 0), ("game", 25, 50))


def clay():
    m = bpy.data.materials.new("clay")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (.36, .34, .32, 1)
    b.inputs["Roughness"].default_value = .7
    return m


def setup(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    cam = studio(scene)
    scene.cycles.transparent_max_bounces = 32
    return scene, cam


def show_only(objects):
    for o in bpy.data.objects:
        if o.type == "MESH":
            o.hide_render = o not in objects
            o.hide_set(False) if o.name in bpy.context.view_layer.objects else None
        if o.type == "ARMATURE":
            o.hide_render = True
    for lc in bpy.context.view_layer.layer_collection.children:
        lc.hide_viewport = False
        lc.exclude = False


def heads(scene, cam, prefix):
    scene.render.resolution_x, scene.render.resolution_y = 700, 850
    for name, az, el in HEAD_VIEWS:
        shot(scene, cam, R / f"{prefix}_head_{name}.png", az, head_c, .39, el)


def bodies(scene, cam, prefix, body, views=BODY_VIEWS):
    body.data.materials[0] = clay()
    scene.render.resolution_x, scene.render.resolution_y = 600, 900
    for name, az, el in views:
        shot(scene, cam, R / f"{prefix}_body_{name}.png", az, mid, 1.95, el)


if "before" in ONLY:
    scene, cam = setup(SOURCE)
    body = bpy.data.objects["Ethan_Body_High"]
    body.hide_set(False)
    visible = [o for o in bpy.data.objects if o.type == "MESH" and o.name != "Ethan_Body"]
    show_only(visible)
    heads(scene, cam, "before")
    bodies(scene, cam, "before", body)


def level_objects(n):
    return list(bpy.data.collections[f"LOD{n}"].objects)


for tag, level, wanted in (("after", 0, "after"), ("lod1", 1, "lod"), ("lod2", 2, "lod")):
    if wanted not in ONLY:
        continue
    scene, cam = setup(OUT / "source" / "ethan_game.blend")
    objs = level_objects(level)
    show_only(objs)
    if level == 0:
        heads(scene, cam, tag)
    else:
        scene.render.resolution_x, scene.render.resolution_y = 700, 850
        for name, az, el in (("front", 0, 0), ("three_quarter", 40, 0), ("back", 180, 0), ("game", 25, 50)):
            shot(scene, cam, R / f"{tag}_head_{name}.png", az, head_c, .39, el)
    body = next(o for o in objs if o.name.startswith("Ethan_Body"))
    bodies(scene, cam, tag, body, BODY_VIEWS if level == 0 else (("front", 0, 0), ("game", 25, 50)))

# ---------- animation: pictures and measurements on LOD0 ----------
if "anim" in ONLY:
    scene, cam = setup(OUT / "source" / "ethan_game.blend")
    objs = level_objects(0)
    show_only(objs)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = next(o for o in objs if o.name.startswith("Ethan_Body"))
    hair = next(o for o in objs if o.name.startswith("Ethan_Hair"))

    def evaluated(o):
        deps = bpy.context.evaluated_depsgraph_get()
        me = o.evaluated_get(deps).to_mesh()
        co = [o.matrix_world @ v.co for v in me.vertices]
        o.evaluated_get(deps).to_mesh_clear()
        return co

    faces = [list(p.vertices) for p in body.data.polygons]
    edges = [tuple(e.vertices) for e in body.data.edges]
    rigid = [d.value for d in hair.data.attributes["rigid"].data]

    def crossing(co):
        tree = BVHTree.FromPolygons(co, faces)
        return sum(1 for a, b in tree.overlap(tree) if a < b and not set(faces[a]) & set(faces[b]))

    def skin_offset(body_co, hair_co):
        tree = BVHTree.FromPolygons(body_co, faces)
        out = []
        for p in hair_co:
            q, n, _, d = tree.find_nearest(p)
            out.append((d, (p - q).dot(n)))
        return out

    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    rest_body, rest_hair = evaluated(body), evaluated(hair)
    rest_cross = crossing(rest_body)
    rest_off = skin_offset(rest_body, rest_hair)
    hugging = [i for i, ((d, _), r) in enumerate(zip(rest_off, rigid)) if not r and d < .006]
    head_bone = rig.pose.bones["head"]
    rest_head = (rig.matrix_world @ head_bone.bone.matrix_local).inverted()
    rigid_rest = [rest_head @ p for p, r in zip(rest_hair, rigid) if r]
    rig.data.pose_position = "POSE"

    body.data.materials[0] = clay()
    scene.render.resolution_x, scene.render.resolution_y = 600, 800
    shots = {"Test_Walk": (1, 7), "Test_Run": (1, 5), "Test_Bend": (31,), "Test_Aim": (20,), "Test_ArmsLegs": (25,)}
    results = {}
    rig.animation_data_create()
    for name, frames in shots.items():
        act = bpy.data.actions[name]
        rig.animation_data.action = act
        if act.slots:
            rig.animation_data.action_slot = act.slots[0]
        worst = {"edge_stretch_p99": 0, "edge_stretch_max": 0, "new_self_intersections": 0,
                 "skin_hair_shift_p99_mm": 0, "skin_hair_shift_max_mm": 0, "hair_under_skin_1mm": 0, "scalp_hair_drift_mm": 0}
        first, last = act.frame_range
        for frame in sorted(set(range(int(first), int(last) + 1, 4)) | set(frames)):
            scene.frame_set(frame)
            bco, hco = evaluated(body), evaluated(hair)
            ratio = sorted((bco[a] - bco[b]).length / max((rest_body[a] - rest_body[b]).length, 1e-6) for a, b in edges)
            off = skin_offset(bco, hco)
            shift = sorted(abs(off[i][0] - rest_off[i][0]) * 1000 for i in hugging)
            inv = (rig.matrix_world @ head_bone.matrix).inverted()
            drift = max((inv @ p - q).length for p, q in zip((p for p, r in zip(hco, rigid) if r), rigid_rest)) * 1000
            now = {"edge_stretch_p99": ratio[int(len(ratio) * .99)], "edge_stretch_max": ratio[-1],
                   "new_self_intersections": max(crossing(bco) - rest_cross, 0),
                   "skin_hair_shift_p99_mm": shift[int(len(shift) * .99)], "skin_hair_shift_max_mm": shift[-1],
                   "hair_under_skin_1mm": sum(1 for i in hugging if off[i][1] < -.001 and rest_off[i][1] >= -.001),
                   "scalp_hair_drift_mm": drift}
            worst = {k: round(max(worst[k], now[k]), 3) for k in worst}
            if frame in frames:
                az = 90 if name in ("Test_Walk", "Test_Run", "Test_Bend") else 35
                shot(scene, cam, R / f"anim_{name[5:]}_{frame}.png", az, mid, 2.05, 8)
                if name == "Test_Aim":
                    shot(scene, cam, R / f"anim_{name[5:]}_game.png", 25, mid, 2.05, 50)
        results[name] = worst
        print(name, worst, flush=True)
    # head turned and tilted: beard and hair close up
    scene.render.resolution_x, scene.render.resolution_y = 700, 850
    for name, frame in (("Test_ArmsLegs", 25), ("Test_Bend", 31)):
        act = bpy.data.actions[name]
        rig.animation_data.action = act
        if act.slots:
            rig.animation_data.action_slot = act.slots[0]
        scene.frame_set(frame)
        body.data.materials[0] = bpy.data.materials["Ethan_Skin_LOD0"]
        pb = rig.matrix_world @ head_bone.matrix
        target = pb @ (rest_head @ head_c)
        shot(scene, cam, R / f"anim_head_{name[5:]}.png", 45 if name == "Test_ArmsLegs" else 80, target, .36, 0)
    (R / "anim_report.json").write_text(json.dumps(results, indent=2))
print("REVIEW DONE", flush=True)
