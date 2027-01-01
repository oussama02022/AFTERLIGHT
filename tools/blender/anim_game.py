"""Temporary gameplay test clips (not production animation). Character faces -Y in Blender."""
import math

import bpy
from mathutils import Vector

import anim
from anim import aim, arms, fingers, legs, point, reset, turn, update

RELAXED = 14


def rest_floor(rig):
    return min(min(rig.pose.bones[f"{b}_{s}"].tail.z, rig.pose.bones[f"{b}_{s}"].head.z) for b in ("foot", "ball") for s in "lr")


def ground(rig, floor, lift=0.0):
    """Move the pelvis so the lowest foot touches the floor again."""
    pb = rig.pose.bones["pelvis"]
    m = pb.matrix.copy()
    m.translation.z += floor - rest_floor(rig) + lift
    pb.matrix = m
    update()


def stand(rig, breathe=0.0):
    arms(rig, (3, 3), (12 + 2 * breathe, 12 + 2 * breathe), out=.24)
    turn(rig, "spine_02", "X", -1.2 * breathe)
    turn(rig, "neck_01", "X", .8 * breathe)
    fingers(rig, RELAXED)


def walk(rig, phase, k=1.0):
    c, s = math.cos(phase), math.sin(phase)
    legs(rig, (26 * c * k, -26 * c * k), ((8 + 42 * max(-s, 0)) * k, (8 + 42 * max(s, 0)) * k))
    arms(rig, (-20 * c * k, 20 * c * k), (14 + 10 * max(-c, 0) * k, 14 + 10 * max(c, 0) * k), out=.24)
    turn(rig, "spine_02", "Z", 5 * c * k)
    fingers(rig, RELAXED)


def run(rig, phase):
    c, s = math.cos(phase), math.sin(phase)
    legs(rig, (16 + 40 * c, 16 - 40 * c), (20 + 72 * max(-s, 0), 20 + 72 * max(s, 0)))
    turn(rig, "spine_01", "X", 12)
    arms(rig, (-44 * c, 44 * c), (78, 78), out=.30)
    fingers(rig, 38)


def turn_step(rig, phase, side):
    """Stepping on the spot while the game rotates the root."""
    s = math.sin(phase)
    lift = (max(s, 0), max(-s, 0))
    legs(rig, (24 * lift[0], 24 * lift[1]), (42 * lift[0], 42 * lift[1]), spread=.05)
    turn(rig, "spine_02", "Z", 9 * side)
    turn(rig, "neck_01", "Z", 12 * side)
    arms(rig, (6, 6), (20, 20), out=.26)
    fingers(rig, RELAXED)


def reach(rig, side, target, pole):
    """Two-bone IK: put hand_<side> at `target`, elbow bending toward `pole`."""
    bones = rig.pose.bones
    upper, lower, hand = (bones[f"{n}_{side}"] for n in ("upperarm", "lowerarm", "hand"))
    start = upper.head.copy()
    a, b = (lower.head - upper.head).length, (hand.head - lower.head).length
    line = target - start
    d = min(line.length, (a + b) * .999)
    line.normalize()
    along = (a * a - b * b + d * d) / (2 * d)
    bend = Vector(pole) - line * Vector(pole).dot(line)
    elbow = start + line * along + bend.normalized() * math.sqrt(max(a * a - along * along, 0))
    point(rig, upper.name, elbow - start)
    point(rig, lower.name, start + line * d - lower.head)


def grip(rig):
    """Supported pistol hold: left hand just under the right, not interlocked (avoids finger clipping)."""
    aim(rig, 1)
    target = rig.pose.bones["hand_r"].head + Vector((.12, .05, -.10))
    reach(rig, "l", target, (1, 0, 0))
    point(rig, "hand_l", (-.35, -.93, .1))


def shoot(rig, kick):
    grip(rig)
    for bone, deg in (("lowerarm_r", -9), ("hand_r", -13), ("lowerarm_l", -7), ("hand_l", -8), ("spine_03", -3), ("neck_01", -1)):
        turn(rig, bone, "X", deg * kick)


def crouch(rig, k, breathe=0.0):
    legs(rig, (68 * k, 46 * k), (108 * k, 104 * k), spread=.09)
    turn(rig, "spine_01", "X", 16 * k + breathe)
    turn(rig, "spine_02", "X", 10 * k)
    turn(rig, "neck_01", "X", -16 * k)
    arms(rig, (4 + 30 * k, 4 + 22 * k), (12 + 40 * k, 12 + 48 * k), out=.28)
    fingers(rig, RELAXED + 12 * k)


TAU = 2 * math.pi
CLIPS = {                                   # name: (loops, [(frame at 30 fps, pose)])
    "Idle": (True, [(1 + 15 * i, lambda r, i=i: stand(r, math.sin(i * TAU / 4))) for i in range(5)]),
    "Walk": (True, [(1 + 4 * i, lambda r, i=i: walk(r, i * TAU / 8)) for i in range(9)]),
    "Run": (True, [(1 + int(2.75 * i), lambda r, i=i: run(r, i * TAU / 8)) for i in range(9)]),
    "TurnLeft": (True, [(1 + 4 * i, lambda r, i=i: turn_step(r, i * TAU / 8, 1)) for i in range(9)]),
    "TurnRight": (True, [(1 + 4 * i, lambda r, i=i: turn_step(r, i * TAU / 8, -1)) for i in range(9)]),
    "Aim": (True, [(1, lambda r: grip(r)), (30, lambda r: grip(r))]),
    "Shoot": (False, [(f, lambda r, k=k: shoot(r, k)) for f, k in ((1, 0), (3, 1), (6, .55), (11, 0))]),
    "CrouchDown": (False, [(1 + 4 * i, lambda r, i=i: crouch(r, i / 3)) for i in range(4)]),
    "CrouchIdle": (True, [(1 + 15 * i, lambda r, i=i: crouch(r, 1, math.sin(i * TAU / 4))) for i in range(5)]),
    "Start": (False, [(1, lambda r: stand(r)), (6, lambda r: walk(r, 0, .5)), (11, lambda r: walk(r, 0))]),
    "Stop": (False, [(1, lambda r: walk(r, 0)), (7, lambda r: walk(r, 0, .45)), (12, lambda r: (stand(r), turn(r, "spine_01", "X", -4))), (20, lambda r: stand(r))]),
}


def create_all(rig):
    reset(rig)
    floor = rest_floor(rig)
    rig.animation_data_create()
    for name, (_, keys) in CLIPS.items():
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        rig.animation_data.action = action
        last = {}
        for frame, pose in keys:
            reset(rig)
            pose(rig)
            bob = 0.0
            if name == "Run":
                bob = .035 * abs(math.sin((frame - 1) / 22 * TAU))
            ground(rig, floor, bob)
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
