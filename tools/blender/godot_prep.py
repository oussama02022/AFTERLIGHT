"""Weight clean-up + gameplay test clips + GLB export for the Godot test project.

Reads ethan_game.blend (never saves over it). Env: OUT (blend + report), GLB (export dir).
"""
import json
import os
import sys
from pathlib import Path

import bpy
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
import anim
import anim_game

ROOT = Path(__file__).resolve().parents[2]
CHAR = ROOT / "art" / "characters" / "ethan-cole"
OUT, GLB = Path(os.environ.get("OUT", CHAR / "game" / "source")), Path(os.environ.get("GLB", ROOT / "godot" / "ethan"))
OUT.mkdir(parents=True, exist_ok=True)
GLB.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath=str(CHAR / "game" / "source" / "ethan_game.blend"))
bpy.context.scene.render.fps = 30
rig = bpy.data.objects["Ethan_Rig"]
for a in list(bpy.data.actions):
    bpy.data.actions.remove(a)

SOFTEN = ("index", "middle", "ring", "pinky", "thumb", "hand", "upperarm", "clavicle", "thigh", "calf", "lowerarm", "spine_03", "pelvis")


def soften(obj, rounds, factor=.5):
    """Average skin weights with mesh neighbours around the bending joints; keeps 4 influences."""
    names = {g.index: g.name for g in obj.vertex_groups}
    weights = [{names[g.group]: g.weight for g in v.groups if g.weight > 0 and names[g.group] in rig.data.bones} for v in obj.data.vertices]
    near = [[] for _ in weights]
    for e in obj.data.edges:
        a, b = e.vertices
        near[a].append(b)
        near[b].append(a)
    target = [i for i, w in enumerate(weights) if w and max(w, key=w.get).startswith(SOFTEN)]
    for _ in range(rounds):
        new = {}
        for i in target:
            if not near[i]:
                continue
            avg = {}
            for j in near[i]:
                for k, v in weights[j].items():
                    avg[k] = avg.get(k, 0) + v / len(near[i])
            mix = {k: (1 - factor) * weights[i].get(k, 0) + factor * avg.get(k, 0) for k in set(avg) | set(weights[i])}
            top = sorted(mix.items(), key=lambda kv: -kv[1])[:4]
            total = sum(v for _, v in top)
            new[i] = {k: v / total for k, v in top}
        for i, w in new.items():
            weights[i] = w
    for i in target:
        for g in obj.vertex_groups:
            if g.name in rig.data.bones:
                g.remove([i])
        for k, v in weights[i].items():
            obj.vertex_groups[k].add([i], v, "REPLACE")


def measure(body):
    """Stretch and new skin self-intersections per clip (every second frame)."""
    faces = [list(p.vertices) for p in body.data.polygons]
    edges = [tuple(e.vertices) for e in body.data.edges]
    rest = [v.co.copy() for v in body.data.vertices]
    group = {g.index: g.name for g in body.vertex_groups}
    hand = [group[max(v.groups, key=lambda g: g.weight).group].startswith(("index", "middle", "ring", "pinky", "thumb", "hand")) for v in body.data.vertices]

    def pairs(co):
        tree = BVHTree.FromPolygons(co, faces)
        return {(a, b) for a, b in tree.overlap(tree) if a < b and not set(faces[a]) & set(faces[b])}

    base, out = pairs(rest), {}
    for name in anim_game.CLIPS:
        act = bpy.data.actions[name]
        rig.animation_data.action = act
        rig.animation_data.action_slot = act.slots[0]
        worst = dict(hand_crossings=0, other_crossings=0, stretch_p99=0.0, stretch_max=0.0)
        first, last = (int(x) for x in act.frame_range)
        for frame in range(first, last + 1, 2):
            bpy.context.scene.frame_set(frame)
            ev = body.evaluated_get(bpy.context.evaluated_depsgraph_get())
            co = [v.co.copy() for v in ev.to_mesh().vertices]
            ev.to_mesh_clear()
            ratio = sorted((co[a] - co[b]).length / max((rest[a] - rest[b]).length, 1e-6) for a, b in edges)
            new = pairs(co) - base
            h = sum(1 for a, b in new if hand[faces[a][0]] and hand[faces[b][0]])
            worst = dict(hand_crossings=max(worst["hand_crossings"], h), other_crossings=max(worst["other_crossings"], len(new) - h),
                         stretch_p99=round(max(worst["stretch_p99"], ratio[int(len(ratio) * .99)]), 2),
                         stretch_max=round(max(worst["stretch_max"], ratio[-1]), 2))
        out[name] = worst
        print("MEASURE", name, worst, flush=True)
    rig.animation_data.action = None
    anim.reset(rig)
    return out


for level in range(3):
    lc = bpy.context.view_layer.layer_collection.children[f"LOD{level}"]
    lc.hide_viewport = False
body0 = bpy.data.objects["Ethan_Body_LOD0"]
anim_game.create_all(rig)
report = {"before_weight_fix": measure(body0)} if os.environ.get("BEFORE") else {}
for level in range(3):
    soften(bpy.data.objects[f"Ethan_Body_LOD{level}"], 3 if level == 0 else 1)
for a in list(bpy.data.actions):
    bpy.data.actions.remove(a)
anim_game.create_all(rig)
report["after_weight_fix"] = measure(body0)



def rebalance(level, ratio):
    """The first LOD1/2 spent almost all its triangles on head and hands, flattening the torso. Cut it again evenly."""
    old = bpy.data.objects[f"Ethan_Body_LOD{level}"]
    coll, material, name = old.users_collection[0], old.data.materials[0], old.name
    mesh_name = old.data.name
    bpy.data.objects.remove(old, do_unlink=True)
    obj = body0.copy()
    obj.data = body0.data.copy()
    obj.name, obj.data.name = name, mesh_name
    coll.objects.link(obj)
    obj.data.materials[0] = material
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.ratio = ratio
    mod.use_symmetry = True
    mod.symmetry_axis = "X"
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    while obj.modifiers[0] != mod:
        bpy.ops.object.modifier_move_up(modifier=mod.name)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    print("tris", level, sum(len(p.vertices) - 2 for p in obj.data.polygons), flush=True)


rig.data.pose_position = "REST"
bpy.context.view_layer.update()
rebalance(1, .42)
rebalance(2, .15)
rig.data.pose_position = "POSE"

# LOD1/2 borrow LOD0's surface normals, so muscle shading survives the triangle cut
rig.data.pose_position = "REST"
bpy.context.view_layer.update()
for level in (1, 2):
    obj = bpy.data.objects[f"Ethan_Body_LOD{level}"]
    mod = obj.modifiers.new("normals", "DATA_TRANSFER")
    mod.object = body0
    mod.use_loop_data = True
    mod.data_types_loops = {"CUSTOM_NORMAL"}
    mod.loop_mapping = "POLYINTERP_NEAREST"
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    while obj.modifiers[0] != mod:
        bpy.ops.object.modifier_move_up(modifier=mod.name)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    print("NORMALS", level, obj.data.has_custom_normals, flush=True)
rig.data.pose_position = "POSE"

if not os.environ.get("MEASURE_ONLY"):
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "ethan_godot.blend"), compress=True, copy=True)
    for level in range(3):
        bpy.ops.object.select_all(action="DESELECT")
        rig.select_set(True)
        for o in bpy.data.collections[f"LOD{level}"].objects:
            o.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.export_scene.gltf(filepath=str(GLB / f"ethan_LOD{level}.glb"), export_format="GLB", use_selection=True,
                                  export_animations=level == 0, export_animation_mode="ACTIONS", export_skins=True)
    (OUT / "deform_report.json").write_text(json.dumps(report, indent=2))
print("PREP DONE", flush=True)
os._exit(0)
