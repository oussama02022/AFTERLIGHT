"""Python twin of godot/scripts/locomotion.gd (same states, blending and foot lock), so the logic
can be tested without the engine. Keep the two in step."""
import json

import numpy as np

from glb import Glb, matq, qmat

GAIT = {"walk": "Walk", "tactical": "Tac", "run": "Run", "sprint": "Sprint", "crouch": "Crouch"}
DIRS = ["F", "FL", "L", "BL", "B", "BR", "R", "FR"]
TURN_RATE = 3.2            # rad/s while moving
ANGLE_RATE = 4.0            # rad/s, movement direction change


def wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


def toward(a, b, step):
    return a + np.clip(wrap(b - a), -step, step)


def ry(a):
    c, s = np.cos(a), np.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_between(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), a @ b
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c) if c > -.999 else np.eye(3)


class Locomotion:
    def __init__(self, glb="godot/ethan_loco/ethan_loco.glb", meta="godot/ethan_loco/loco_clips.json"):
        self.g = Glb(glb)
        m = json.load(open(meta))
        self.meta, self.gaits = m["clips"], m["gaits"]
        self.cache = {}
        self.mode, self.clip, self.t, self.phase, self.gait = "idle", "Idle", 0.0, 0.0, "Walk"
        self.angle, self.heading, self.pos = 0.0, 0.0, np.zeros(3)
        self.crouched, self.stop_pending, self.lead = False, False, "L"
        self.turn_from, self.turn_scale = 0.0, 1.0
        self.fade, self.fade_t, self.fade_len, self.last = None, 0.0, 0.2, None
        self.lock = {"l": None, "r": None}
        self.off = {s: np.zeros(3) for s in "lr"}

    # ---------------------------------------------------------- clips
    def data(self, name):
        if name not in self.cache:
            t, r, _ = self.g.clip(name)
            self.cache[name] = (r, t[:, self.g.index["pelvis"]])
        return self.cache[name]

    def sample(self, name, time):
        r, p = self.data(name)
        m = self.meta[name]
        x = (time % m["seconds"] if m["loop"] else np.clip(time, 0, m["seconds"])) * 30
        i = int(min(x, len(r) - 2))
        a = min(max(x - i, 0), 1)
        b = r[i + 1] * np.where((r[i] * r[i + 1]).sum(1) < 0, -1, 1)[:, None]
        q = r[i] * (1 - a) + b * a
        con = m["contacts"][int(round(min(x, len(r) - 1)))]
        return q, p[i] * (1 - a) + p[i + 1] * a, np.array(con, float)

    @staticmethod
    def mix(a, b, w):
        q = b[0] * np.where((a[0] * b[0]).sum(1) < 0, -1, 1)[:, None]
        q = a[0] * (1 - w) + q * w
        return q / np.linalg.norm(q, axis=1)[:, None], a[1] * (1 - w) + b[1] * w, a[2] * (1 - w) + b[2] * w

    def root_at(self, name, time):
        path = self.meta[name]["root"]
        x = np.clip(time * 30, 0, len(path) - 1)
        i = int(min(x, len(path) - 2))
        a = x - i
        return np.array(path[i]) * (1 - a) + np.array(path[i + 1]) * a

    def cycle_blend(self):
        k = int(np.floor((self.angle % (2 * np.pi)) / (np.pi / 4))) % 8
        w = (self.angle % (np.pi / 2 / 2)) / (np.pi / 4)
        if self.gait == "Sprint":
            return [("Sprint_F", 1.0)]
        return [(f"{self.gait}_{DIRS[k]}", 1 - w), (f"{self.gait}_{DIRS[(k + 1) % 8]}", w)]

    def nearest(self):
        return "F" if self.gait == "Sprint" else DIRS[int(round(self.angle / (np.pi / 4))) % 8]

    # ---------------------------------------------------------- states
    def begin_fade(self, length):
        self.fade, self.fade_t, self.fade_len = self.last, 0.0, length

    def go(self, mode, clip=None, fade=.2):
        self.begin_fade(fade)
        self.mode, self.clip, self.t = mode, clip, 0.0

    def period(self):
        return self.gaits[self.gait]["cycle_s"]

    def update(self, dt, move=None, gait="walk", crouch=False, face=None):
        moving = move is not None
        move_yaw = np.arctan2(move[0], move[2]) if moving else self.heading
        face_yaw = np.arctan2(face[0], face[2]) if face is not None else (move_yaw if moving else self.heading)
        rel = wrap(move_yaw - self.heading)
        want = GAIT["crouch" if crouch else gait]
        if want == "Sprint" and (face is not None or abs(rel) > np.radians(50)):
            want = "Run"
        start_pos = self.pos.copy()

        if self.mode == "idle":
            if crouch != self.crouched:
                self.go("level", "Crouch_Enter" if crouch else "Crouch_Exit", .15)
                self.crouched = crouch
            elif moving and not (face is None and abs(rel) > np.radians(110)):
                self.gait, self.angle = want, rel
                self.angle = 0.0 if want == "Sprint" else rel
                self.go("start", f"Start_{self.gait}_{self.nearest()}", .15)
                self.stop_pending = False
            elif abs(wrap(face_yaw - self.heading)) > np.radians(50):
                diff = wrap(face_yaw - self.heading)
                deg = 180 if abs(diff) > np.radians(135) else 90
                name = ("Crouch_" if crouch else "") + f"Turn_{'L' if diff > 0 else 'R'}{deg}"
                self.go("turn", name, .12)
                self.turn_from, self.turn_scale = self.heading, abs(diff) / np.radians(deg)
            elif not moving:
                self.heading = toward(self.heading, face_yaw, 2.0 * dt)

        if self.mode == "level":
            self.t += dt
            if self.t >= self.meta[self.clip]["seconds"]:
                self.go("idle", "Crouch_Idle" if self.crouched else "Idle", .15)
        elif self.mode == "turn":
            self.t += dt * 1.25
            yaw = np.radians(self.root_at(self.clip, self.t)[2])
            self.heading = self.turn_from + yaw * self.turn_scale
            if self.t >= self.meta[self.clip]["seconds"] or (moving and self.t > .75 * self.meta[self.clip]["seconds"]):
                self.go("idle", "Crouch_Idle" if self.crouched else "Idle", .2)
        elif self.mode == "start":
            old = self.root_at(self.clip, self.t)
            self.t += dt
            new = self.root_at(self.clip, self.t)
            self.heading = toward(self.heading, face_yaw, TURN_RATE * dt)
            self.pos = self.pos + ry(self.heading) @ np.array([new[0] - old[0], 0, new[1] - old[1]])
            if not moving:
                self.stop_pending = True
            if self.stop_pending and self.t < .45 * self.meta[self.clip]["seconds"] and not moving:
                self.go("idle", "Crouch_Idle" if self.crouched else "Idle", .35)
            elif self.t >= self.meta[self.clip]["seconds"]:
                over = self.t - self.meta[self.clip]["seconds"]
                end = self.meta[self.clip]["end_phase"]
                self.phase = (end + over / self.period()) % 1.0
                self.angle = 0.0 if self.gait == "Sprint" else wrap(DIRS.index(self.clip.split("_")[-1]) * np.pi / 4)
                self.go("cycle", None, .1)
        elif self.mode == "cycle":
            if crouch != self.crouched or (moving and want != self.gait):
                self.crouched = crouch
                if want == "Sprint":
                    self.angle = 0.0
                self.gait = want
                self.begin_fade(.3)
            self.heading = toward(self.heading, face_yaw, TURN_RATE * dt)
            if moving and self.gait != "Sprint":
                self.angle = toward(self.angle, wrap(move_yaw - self.heading), ANGLE_RATE * dt)
            old_phase = self.phase
            self.phase = (self.phase + dt / self.period()) % 1.0
            v = np.zeros(2)
            for name, w in self.cycle_blend():
                v += w * np.array(self.meta[name]["velocity"])
            self.pos = self.pos + ry(self.heading) @ np.array([v[0], 0, v[1]]) * dt
            self.stop_pending = not moving
            crossed = self.phase < old_phase or (old_phase < .5 <= self.phase)
            if self.stop_pending and crossed:
                self.lead = "L" if self.phase < old_phase else "R"
                over = (self.phase % .5) * self.period()
                self.go("stop", f"Stop_{self.gait}_{self.nearest()}_{self.lead}", .12)
                self.t = over
        elif self.mode == "stop":
            old = self.root_at(self.clip, self.t)
            self.t += dt
            new = self.root_at(self.clip, self.t)
            self.pos = self.pos + ry(self.heading) @ np.array([new[0] - old[0], 0, new[1] - old[1]])
            if moving:
                self.phase = ((0.0 if self.lead == "L" else .5) + self.t / self.period()) % 1.0
                self.go("cycle", None, .4)
            elif self.t >= self.meta[self.clip]["seconds"]:
                self.go("idle", "Crouch_Idle" if self.crouched else "Idle", .25)
        if self.mode == "idle":
            self.t += dt
            self.clip = "Crouch_Idle" if self.crouched else "Idle"

        if self.mode == "cycle":
            (a, wa), *rest = self.cycle_blend()
            pose = self.sample(a, self.phase * self.meta[a]["seconds"])
            for b, wb in rest:
                pose = self.mix(pose, self.sample(b, self.phase * self.meta[b]["seconds"]), wb)
        else:
            pose = self.sample(self.clip, self.t)
        if self.fade is not None:
            self.fade_t += dt
            u = min(self.fade_t / self.fade_len, 1.0)
            if u < 1:
                pose = self.mix((self.fade[0], self.fade[1], pose[2]), pose, u * u * (3 - 2 * u))
            else:
                self.fade = None
        self.last = pose
        self.velocity = (self.pos - start_pos) / dt
        return self.foot_lock(pose, dt)

    # ---------------------------------------------------------- foot lock
    def world(self, q, pelvis):
        g = self.g
        t = g.rest_t.copy()
        t[g.index["pelvis"]] = pelvis
        return g.world(t, q, g.rest_s)

    def foot_lock(self, pose, dt):
        """Keep planted balls fixed in the world through blends and turns. Returns (locals, body matrices)."""
        g = self.g
        q, pelvis, contact = pose[0].copy(), pose[1], pose[2]
        W = self.world(q, pelvis)
        R = ry(self.heading)
        changed = False
        nat = {s: self.pos + R @ W[g.index[f"ball_{s}"], :3, 3] for s in "lr"}
        planted = {s: contact[k] >= .5 for k, s in enumerate("lr")}
        self.contact = planted
        for s in "lr":
            if planted[s]:
                if self.lock[s] is None:
                    self.lock[s] = nat[s] + self.off[s]
                off = (self.lock[s] - nat[s]) * np.array([1, 0, 1])
                if np.linalg.norm(off) > .6:
                    self.lock[s], off = None, self.off[s]
                self.off[s] = off
            else:
                self.lock[s] = None
                self.off[s] = self.off[s] * np.exp(-dt / .07)
        push = {s: np.zeros(3) for s in "lr"}
        for s, o, k in (("l", "r", 1), ("r", "l", -1)):
            if planted[s]:
                continue
            gap = (nat[s] + self.off[s] - nat[o] - self.off[o]) * np.array([1, 0, 1])
            dist = np.linalg.norm(gap)
            if dist < .23:
                out = gap + ry(self.heading) @ np.array([.10 * k, 0, 0])
                push[s] = out / np.linalg.norm(out) * (.23 - dist) * (.5 if not planted[o] else 1.0)
        for s in "lr":
            total = self.off[s] + push[s]
            ball = W[g.index[f"ball_{s}"], :3, 3]
            sink = max(0.0, .008 - ball[1])                          # blends must not dip through the floor
            if np.linalg.norm(total) < 1e-4 and sink < 1e-4:
                continue
            hi, ki, fi = (g.index[f"{n}_{s}"] for n in ("thigh", "calf", "foot"))
            H, K, A = (W[i, :3, 3] for i in (hi, ki, fi))
            goal = A + R.T @ total + np.array([0, sink, 0])
            a, b = np.linalg.norm(K - H), np.linalg.norm(A - K)
            line = goal - H
            d = min(max(np.linalg.norm(line), abs(a - b) + .02), (a + b) * .9995)
            n = line / np.linalg.norm(line)
            along = (a * a - b * b + d * d) / (2 * d)
            side = (K - H) - n * ((K - H) @ n)
            side /= max(np.linalg.norm(side), 1e-6)
            K2 = H + n * along + side * np.sqrt(max(a * a - along * along, 0))
            A2 = H + n * d
            r1 = rot_between(K - H, K2 - H)
            r2 = rot_between(r1 @ (A - K), A2 - K2)
            thigh = r1 @ W[hi, :3, :3]
            calf = r2 @ r1 @ W[ki, :3, :3]
            q[hi] = matq(W[g.parent[hi], :3, :3].T @ thigh)
            q[ki] = matq(thigh.T @ calf)
            q[fi] = matq(calf.T @ W[fi, :3, :3])
            changed = True
        return q, self.world(q, pelvis) if changed else W
