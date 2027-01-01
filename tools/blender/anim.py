"""Short test clips, posed by the direction each bone should point. Character faces -Y."""
import math

import bpy
from mathutils import Matrix, Vector

SIDES = (("l", 1), ("r", -1))


def update():
    bpy.context.view_layer.update()


def apply(rig, bone, rotation):
    pb = rig.pose.bones[bone]
    head = pb.matrix.to_translation()
    pb.matrix = Matrix.Translation(head) @ rotation.to_matrix().to_4x4() @ Matrix.Translation(-head) @ pb.matrix
    update()


def point(rig, bone, direction):
    pb = rig.pose.bones[bone]
    apply(rig, bone, (pb.tail - pb.head).normalized().rotation_difference(Vector(direction).normalized()))


def turn(rig, bone, axis, degrees):
    apply(rig, bone, Matrix.Rotation(math.radians(degrees), 4, axis).to_quaternion())


def down(angle, side=0.0):
    """Unit vector pointing down, swung forward by `angle` degrees (negative = back)."""
    a = math.radians(angle)
    return (side, -math.sin(a), -math.cos(a))


def drop(rig, pelvis_down, forward=0.0):
    pb = rig.pose.bones["pelvis"]
    pb.matrix = Matrix.Translation((0, -forward, -pelvis_down)) @ pb.matrix
    update()


def legs(rig, thigh, knee, drop_by=0.0, spread=.02):
    """thigh/knee: per side (l, r) in degrees; feet stay level."""
    feet = {s: (rig.pose.bones[f"foot_{s}"].tail - rig.pose.bones[f"foot_{s}"].head).copy() for s, _ in SIDES}
    drop(rig, drop_by)
    for (s, x), t, k in zip(SIDES, thigh, knee):
        point(rig, f"thigh_{s}", down(t, spread * x))
        point(rig, f"calf_{s}", down(t - k, spread * x))
        point(rig, f"foot_{s}", feet[s])


def arms(rig, swing, elbow, out=.22):
    for (s, x), a, e in zip(SIDES, swing, elbow):
        point(rig, f"upperarm_{s}", down(a, out * x))
        point(rig, f"lowerarm_{s}", down(a + e, out * .6 * x))
        point(rig, f"hand_{s}", down(a + e, out * .4 * x))


def fingers(rig, curl):
    """Fold every finger toward the palm; the palm side is read from the skeleton itself."""
    for s, _ in SIDES:
        bones = rig.pose.bones
        wrist = bones[f"hand_{s}"].head.copy()
        normal = (bones[f"index_01_{s}"].head - wrist).cross(bones[f"pinky_01_{s}"].head - wrist).normalized()
        if normal.dot(bones[f"thumb_03_{s}"].tail - wrist) < 0:
            normal = -normal
        for name in ("index", "middle", "ring", "pinky", "thumb"):
            share = (.25, .45, .45) if name == "thumb" else (.85, 1.0, .65)      # knuckle, middle, tip
            toward = normal if name != "thumb" else (bones[f"index_01_{s}"].head - bones[f"thumb_01_{s}"].head).normalized()
            for joint in (1, 2, 3):
                pb = bones[f"{name}_0{joint}_{s}"]
                along = (pb.tail - pb.head).normalized()
                axis = along.cross(toward).normalized()
                apply(rig, pb.name, Matrix.Rotation(math.radians(curl * share[joint - 1]), 4, axis).to_quaternion())


def walk(rig, phase):
    c, s = math.cos(phase), math.sin(phase)
    legs(rig, (26 * c, -26 * c), (8 + 42 * max(-s, 0), 8 + 42 * max(s, 0)), drop_by=.018 * abs(c))
    arms(rig, (-20 * c, 20 * c), (14 + 10 * max(-c, 0), 14 + 10 * max(c, 0)))
    turn(rig, "spine_02", "Z", 5 * c)


def run(rig, phase):
    c, s = math.cos(phase), math.sin(phase)
    legs(rig, (16 + 42 * c, 16 - 42 * c), (20 + 85 * max(-s, 0), 20 + 85 * max(s, 0)), drop_by=.05 * abs(c))
    turn(rig, "spine_01", "X", 12)
    arms(rig, (-48 * c, 48 * c), (88, 88), out=.20)


def bend(rig, k):
    legs(rig, (35 * k, 35 * k), (50 * k, 50 * k), drop_by=.09 * k)
    for bone in ("spine_01", "spine_02", "spine_03"):
        turn(rig, bone, "X", 24 * k)
    turn(rig, "neck_01", "X", -14 * k)
    arms(rig, (20 * k, 20 * k), (10, 10))


def aim(rig, k):
    legs(rig, (14 * k, -12 * k), (16 * k, 10 * k), drop_by=.03 * k, spread=.07)
    turn(rig, "spine_02", "Z", -10 * k)
    if k > 0:
        point(rig, "upperarm_r", Vector((-.25, -.85, -.45)).lerp(Vector((-.6, 0, -.8)), 1 - k))
        point(rig, "lowerarm_r", (.30, -.95, .08))
        point(rig, "hand_r", (.20, -.98, .03))
        point(rig, "upperarm_l", Vector((.05, -.93, -.35)).lerp(Vector((.6, 0, -.8)), 1 - k))
        point(rig, "lowerarm_l", (-.36, -.93, .02))
        point(rig, "hand_l", (-.34, -.94, -.02))
        fingers(rig, 45 * k)
    turn(rig, "neck_01", "Z", 8 * k)


def limbs(rig, k):
    legs(rig, (80 * k, 0), (90 * k, 0))
    point(rig, "upperarm_l", Vector((.6, 0, -.8)).lerp(Vector((.95, -.05, .30)), k))
    point(rig, "lowerarm_l", Vector((.6, 0, -.8)).lerp(Vector((.10, -.20, .97)), k))
    point(rig, "upperarm_r", Vector((-.6, 0, -.8)).lerp(Vector((-.20, -.97, .10)), k))
    point(rig, "lowerarm_r", Vector((-.6, 0, -.8)).lerp(Vector((-.05, -.50, .86)), k))
    fingers(rig, 60 * k)
    turn(rig, "head", "Z", 35 * k)


CLIPS = {
    "Test_Walk": [(1 + 3 * i, lambda r, i=i: walk(r, i * math.pi / 4)) for i in range(9)],
    "Test_Run": [(1 + 2 * i, lambda r, i=i: run(r, i * math.pi / 4)) for i in range(9)],
    "Test_Bend": [(f, lambda r, k=k: bend(r, k)) for f, k in ((1, 0), (16, .5), (31, 1), (46, .5), (61, 0))],
    "Test_Aim": [(f, lambda r, k=k: aim(r, k)) for f, k in ((1, 0), (10, .5), (20, 1), (50, 1))],
    "Test_ArmsLegs": [(f, lambda r, k=k: limbs(r, k)) for f, k in ((1, 0), (13, .5), (25, 1), (37, .5), (49, 0))],
}


def reset(rig):
    for pb in rig.pose.bones:
        pb.matrix_basis.identity()
        pb.rotation_mode = "QUATERNION"
    update()


def create_all(rig):
    rig.animation_data_create()
    for name, keys in CLIPS.items():
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        rig.animation_data.action = action
        last = {}
        for frame, pose in keys:
            reset(rig)
            pose(rig)
            for pb in rig.pose.bones:
                q = pb.rotation_quaternion.copy()
                if pb.name in last:
                    q.make_compatible(last[pb.name])
                    pb.rotation_quaternion = q
                last[pb.name] = q
                pb.keyframe_insert("rotation_quaternion", frame=frame, group=pb.name)
            rig.pose.bones["pelvis"].keyframe_insert("location", frame=frame, group="pelvis")
    rig.animation_data.action = None
    reset(rig)
