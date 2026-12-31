"""Retarget CC0 Universal Animation Library clips (Quaternius) onto Ethan's 53-bone rig.

Env: UAL (folder that holds universal-animation-library[-2]), ROOTMOTION (rootmotion.json), OUT.
Reads ethan_godot.blend and never saves over it. Writes ethan_anim.blend (editable) and ethan_anim.glb.
"""
import json, math, os
from statistics import median
from pathlib import Path
import bpy
from mathutils import Matrix, Vector, Quaternion

ROOT = Path(__file__).resolve().parents[2]
CHAR = ROOT / "art/characters/ethan-cole"
UAL = Path(os.environ["UAL"]); OUT = Path(os.environ.get("OUT", CHAR / "anim")); OUT.mkdir(parents=True, exist_ok=True)
RM = json.load(open(os.environ["ROOTMOTION"]))
FPS = 30
DIRS = ["Fwd", "Fwd_L", "Fwd_R", "Bwd", "Bwd_L", "Bwd_R"]
LIB1 = ["Idle_Loop", "Idle_LookAround_Loop", "Sprint_Enter", "Sprint_Loop", "Sprint_Exit", "Turn90_L", "Turn90_R",
        "Crouch_Idle_Loop", "Crouch_Enter", "Crouch_Exit", "Crouch_Left_Loop", "Crouch_Right_Loop", "Jog_Left_Loop", "Jog_Right_Loop"]
LIB1 += [f"Crouch_{d}_Loop" for d in DIRS] + [f"Jog_{d}_Loop" for d in DIRS]
LIB2 = [f"Walk_{d}_Loop" for d in DIRS] + ["Walk_L_Loop", "Walk_R_Loop", "Turn180_L", "Turn180_R"]

bpy.ops.wm.open_mainfile(filepath=str(CHAR / "game/source/ethan_godot.blend"))
scene = bpy.context.scene; scene.render.fps = FPS
rig = bpy.data.objects["Ethan_Rig"]
for a in list(bpy.data.actions): bpy.data.actions.remove(a)
rig.animation_data_create()
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"; pb.matrix_basis = Matrix()

LIMB = {}  # bone -> child that defines its direction (rest-pose alignment)
for s in "lr":
    LIMB.update({f"clavicle_{s}": f"upperarm_{s}", f"upperarm_{s}": f"lowerarm_{s}", f"lowerarm_{s}": f"hand_{s}",
                 f"hand_{s}": f"middle_01_{s}", f"thigh_{s}": f"calf_{s}", f"calf_{s}": f"foot_{s}"})
    for f in ("index", "middle", "ring", "pinky", "thumb"):
        LIMB.update({f"{f}_01_{s}": f"{f}_02_{s}", f"{f}_02_{s}": f"{f}_03_{s}", f"{f}_03_{s}": None})


def direction(arm, name, leaf_of):
    b = arm.data.bones[name]
    child = LIMB[name]
    if child is None:  # last finger joint
        kid = arm.data.bones.get(name.replace("_03_", "_04_leaf_")) if leaf_of else None
        end = kid.head_local if kid else b.tail_local
    else:
        end = arm.data.bones[child].head_local
    d = arm.matrix_world.to_3x3() @ (end - b.head_local)
    return d.normalized()


def tmap():
    return {"head": "Head"}  # only name that differs


FINGER_CURL = 0.5
CROUCH_LIFT = {"spine_01": 10.0, "spine_02": 7.0, "neck_01": 9.0, "head": 9.0}  # degrees
ORDER = [b.name for b in rig.data.bones]  # parents come first
NAMES = tmap()
report = {}


def lowest(arm, names):
    return min((arm.matrix_world @ arm.pose.bones[n].head).z for n in names)


def import_lib(path, clips):
    before = set(bpy.data.objects); acts = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    src = next(o for o in new if o.type == "ARMATURE")
    actions = {a.name: a for a in bpy.data.actions if a not in acts}
    for k, a in actions.items(): a.name = "src_" + k  # keep the clean names free
    W = src.matrix_world
    src_rest = {b.name: (W @ b.matrix_local).to_quaternion() for b in src.data.bones}
    tgt_rest = {b.name: (rig.matrix_world @ b.matrix_local).to_quaternion() for b in rig.data.bones}
    align = {n: direction(rig, n, False).rotation_difference(direction(src, n, True)) for n in ORDER if n in LIMB}
    s_pel = W @ src.data.bones["pelvis"].head_local
    t_pel = rig.data.bones["pelvis"].head_local.copy()
    scale = t_pel.z / s_pel.z
    FEET = ["ball_l", "ball_r", "foot_l", "foot_r"]
    s_floor = {n: (W @ src.data.bones[n].head_local).z for n in FEET}
    t_floor = {n: rig.data.bones[n].head_local.z for n in FEET}
    for clip in clips:
        key = next((k for k in actions if k == clip or k.startswith(clip + "_Armature") or k.split("|")[-1] == clip), None)
        if key is None: raise KeyError(clip + " not in " + str(sorted(actions)[:8]))
        a = actions[key]
        if not src.animation_data: src.animation_data_create()
        src.animation_data.action = a; src.animation_data.action_slot = a.slots[0]
        f0, f1 = (int(round(x)) for x in a.frame_range)
        out = bpy.data.actions.new(clip.replace("_Loop", "")); out.use_fake_user = True
        rig.animation_data.action = out
        yaw_curve = RM.get(clip, {}).get("yaw_curve") if clip.startswith("Turn") else None
        last = {}
        balls = []
        # the source Crouch_Bwd_R is longer than its siblings; resample so the 8 directions stay in phase
        count = 61 if clip == "Crouch_Bwd_R_Loop" else f1 - f0 + 1
        for i in range(count):
            frame = f0 + (f1 - f0) * i / (count - 1)
            scene.frame_set(int(frame), subframe=frame - int(frame))
            # turn clips: take the root yaw out so the game can apply it
            unturn = Quaternion()
            if yaw_curve:
                k = i / (count - 1) * (len(yaw_curve) - 1); lo = int(k); hi = min(lo + 1, len(yaw_curve) - 1)
                yaw = yaw_curve[lo] + (yaw_curve[hi] - yaw_curve[lo]) * (k - lo)
                root_now = (W @ src.pose.bones["root"].matrix).to_quaternion() @ src_rest["root"].inverted()
                if abs(root_now.angle) > 0.02: unturn = root_now.inverted()
            desired = {}
            offset = {}
            # the library's crouch is a low sneak (torso near flat, eyes on the floor). Lift it towards a
            # tactical crouch: eyes forward. Weighted by how deep the pose is, so Enter/Exit stay smooth.
            depth = 0.0
            if clip.startswith("Crouch"):
                depth = min(max((s_pel.z - (W @ src.pose.bones["pelvis"].head).z) / (s_pel.z * 0.3), 0.0), 1.0)
            for n in ORDER:
                sn = NAMES.get(n, n)
                bone = rig.data.bones[n]
                if n == "Root" or sn not in src.pose.bones:
                    q = tgt_rest[n]
                else:
                    delta = (W @ src.pose.bones[sn].matrix).to_quaternion() @ src_rest[sn].inverted()
                    q = unturn @ delta @ align.get(n, Quaternion()) @ tgt_rest[n]
                    if n.startswith(("index", "middle", "ring", "pinky", "thumb")):
                        # the library closes a hard fist that folds Ethan's thicker fingers into the palm:
                        # keep a relaxed curl (weapon grips get their own poses later)
                        hand = rig.data.bones[n].parent
                        while not hand.name.startswith("hand_"): hand = hand.parent
                        rel = (hand.matrix_local.inverted() @ rig.data.bones[n].matrix_local).to_quaternion()
                        open_q = desired[hand.name] @ rel
                        if q.dot(open_q) < 0: q.negate()
                        q = open_q.slerp(q, FINGER_CURL)
                parent = bone.parent.name if bone.parent else None
                lift = Quaternion((1, 0, 0), math.radians(-CROUCH_LIFT.get(n, 0.0) * depth))
                offset[n] = (offset[parent] if parent else Quaternion()) @ lift
                q = offset[n] @ q
                desired[n] = q
                pb = rig.pose.bones[n]
                if bone.parent:
                    rest_rel = (bone.parent.matrix_local.inverted() @ bone.matrix_local).to_quaternion()
                    basis = rest_rel.inverted() @ desired[bone.parent.name].inverted() @ q
                else:
                    basis = tgt_rest[n].inverted() @ q
                basis.normalize()
                if n in last: basis.make_compatible(last[n])
                last[n] = basis; pb.rotation_quaternion = basis
            pel = rig.pose.bones["pelvis"]; pel.location = (0, 0, 0)
            bpy.context.view_layer.update()
            move = unturn @ ((W @ src.pose.bones["pelvis"].head) - s_pel) * scale
            m = pel.matrix.copy(); m.translation = t_pel + move; pel.matrix = m
            bpy.context.view_layer.update()
            # ground: the lowest foot joint keeps the source clearance (scaled)
            want = min((W @ src.pose.bones[n].head).z - s_floor[n] for n in FEET) * scale
            have = min(rig.pose.bones[n].head.z - t_floor[n] for n in FEET)
            m = pel.matrix.copy(); m.translation.z += want - have; pel.matrix = m
            bpy.context.view_layer.update()
            balls.append([rig.pose.bones[b].head.copy() for b in ("ball_l", "ball_r")])
            for pb in rig.pose.bones:
                pb.keyframe_insert("rotation_quaternion", frame=i + 1, group=pb.name)
            pel.keyframe_insert("location", frame=i + 1, group="pelvis")
        rm = RM.get(clip, {})
        dur = (count - 1) / FPS
        if clip == "Crouch_Bwd_R_Loop":  # broken root motion in the source: mirror of Bwd_L
            rm = {"dur": RM["Crouch_Bwd_L_Loop"]["dur"], "move": [-RM["Crouch_Bwd_L_Loop"]["move"][0], RM["Crouch_Bwd_L_Loop"]["move"][1]]}
        report[out.name] = {"frames": count, "seconds": round(dur, 3), "scale": round(scale, 3),
                            "velocity_mps": [round(v * scale / rm["dur"], 3) for v in rm.get("move", [0, 0])] if rm else [0, 0],
                            "yaw_curve": yaw_curve}
        # ground speed = how fast a planted foot travels under the body (not the source root motion:
        # Ethan's proportions differ, which made his feet slide)
        if clip.startswith(("Walk", "Jog", "Sprint_Loop", "Crouch_F", "Crouch_B", "Crouch_L", "Crouch_R")):
            floor = [rig.data.bones[b].head_local.z + 0.02 for b in ("ball_l", "ball_r")]
            vx, vy = [], []
            for a0, a1 in zip(balls, balls[1:]):
                for k in (0, 1):
                    if a0[k].z < floor[k] and a1[k].z < floor[k]:
                        vx.append(-(a1[k].x - a0[k].x) * FPS); vy.append((a1[k].y - a0[k].y) * FPS)
            report[out.name]["source_velocity_mps"] = report[out.name]["velocity_mps"]
            report[out.name]["velocity_mps"] = [round(median(vx), 3), round(median(vy), 3)]
        print("RETARGET", out.name, report[out.name]["frames"], report[out.name]["velocity_mps"], flush=True)
        rig.animation_data.action = None
    for o in new: bpy.data.objects.remove(o, do_unlink=True)
    for a in actions.values(): bpy.data.actions.remove(a)


import_lib(UAL / "universal-animation-library/Unreal-Godot/UAL1.glb", LIB1)
import_lib(UAL / "universal-animation-library-2/Unreal-Godot/UAL2.glb", LIB2)
for pb in rig.pose.bones: pb.matrix_basis = Matrix()
(OUT / "clips.json").write_text(json.dumps(report))

for level in range(3):
    lc = bpy.context.view_layer.layer_collection.children[f"LOD{level}"]; lc.hide_viewport = False
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "ethan_anim.blend"), compress=True, copy=True)
bpy.ops.object.select_all(action="DESELECT"); rig.select_set(True)
for o in bpy.data.collections["LOD0"].objects: o.select_set(True)
bpy.context.view_layer.objects.active = rig
(ROOT / "godot/ethan_anim").mkdir(exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(ROOT / "godot/ethan_anim/ethan_anim.glb"), export_format="GLB", use_selection=True,
                          export_animation_mode="ACTIONS", export_skins=True)
(ROOT / "godot/ethan_anim/clips.json").write_text(json.dumps(report))
print("DONE", len(report), flush=True)
os._exit(0)
