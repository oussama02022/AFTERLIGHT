"""Bake Ethan's locomotion set from footstep plans (IK legs and arms, authored trunk).

Source: godot/ethan_anim/ethan_anim.glb (mesh, rig, relaxed finger curl). Left untouched.
Output: godot/ethan_loco/ethan_loco.glb + loco_clips.json.
Y up, the character faces +Z, +X = his left. Run from the repository root.
"""
import json
from pathlib import Path

import numpy as np

from glb import Glb, matq, qmat
from skin import clean

FPS = 30
FINGER_CURL = 0.45
ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "godot/ethan_anim/ethan_anim.glb"
OUT = ROOT / "godot/ethan_loco"
DIRS = ["F", "FL", "L", "BL", "B", "BR", "R", "FR"]

# speed: forward / side / back (m/s). T: cycle seconds. d: stance fraction. lift: swing height.
# width: half stance. pelvis: height. lean: trunk pitch (deg). bob: + up at mid stance (walk), - (run)
GAITS = {
    "Walk":   dict(speed=(1.35, .90, 1.00), frames=32, d=.60, lift=.075, width=.115, pelvis=.935, lean=4, bob=.014, sway=.016, heel=28, arms="walk"),
    "Tac":    dict(speed=(.95, .75, .75), frames=34, d=.64, lift=.065, width=.145, pelvis=.900, lean=10, bob=.008, sway=.012, heel=20, arms="guard"),
    "Run":    dict(speed=(3.10, 1.90, 2.10), frames=22, d=.34, lift=.140, width=.105, pelvis=.905, lean=13, bob=-.028, sway=.008, heel=38, arms="run"),
    "Sprint": dict(speed=(5.50, 0, 0), frames=18, d=.25, lift=.260, width=.095, pelvis=.910, lean=21, bob=-.030, sway=.004, heel=45, arms="sprint"),
    "Crouch": dict(speed=(.80, .60, .60), frames=32, d=.66, lift=.065, width=.170, pelvis=.700, lean=30, bob=.006, sway=.016, heel=14, arms="crouch"),
}
STAND = dict(width=.135, pelvis=.956, lean=3, arms="idle", heel=20, lift=.07)
CROUCH = dict(width=.175, pelvis=.690, lean=29, arms="crouch", heel=14, lift=.07)


def rx(a):
    c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def ry(a):
    c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rz(a):
    c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def unit(v):
    return v / np.linalg.norm(v)


def basis(d, pole):
    d = unit(d)
    p = unit(pole - d * (pole @ d))
    return np.stack([d, p, np.cross(d, p)], 1)


def jerk(u):
    u = np.clip(u, 0, 1)
    return u * u * u * (10 - 15 * u + 6 * u * u)


def ik(a, b_len, c_len, target, pole):
    """Two-bone solve. Returns middle joint and reachable end."""
    line = target - a
    dist = np.linalg.norm(line)
    d = np.clip(dist, abs(b_len - c_len) + .02, (b_len + c_len) * .9995)
    n = line / dist
    along = (b_len ** 2 - c_len ** 2 + d * d) / (2 * d)
    side = unit(pole - n * (pole @ n))
    mid = a + n * along + side * np.sqrt(max(b_len ** 2 - along ** 2, 0))
    return mid, a + n * d


def side_of(a, mid, end, fallback):
    """Direction the middle joint sticks out from the a-end line."""
    n = unit(end - a)
    v = (mid - a) - n * ((mid - a) @ n)
    return unit(v) if np.linalg.norm(v) > 1e-3 else fallback


class Skeleton:
    def __init__(self, g):
        self.g = g
        w = g.rest_world()
        self.pos = w[:, :3, 3]
        self.rot = w[:, :3, :3]
        self.i = g.index
        t, r, s = g.clip("Idle")
        self.fingers = {n: r[0, k] for n, k in g.index.items()
                        if n.split("_")[0] in ("thumb", "index", "middle", "ring", "pinky")}
        p = lambda n: self.pos[g.index[n]]
        self.ball_off = {s: p(f"ball_{s}") - p(f"foot_{s}") for s in "lr"}
        self.ball_h = p("ball_l")[1]
        self.len = {}
        for s in "lr":
            self.len[s] = (np.linalg.norm(p(f"calf_{s}") - p(f"thigh_{s}")), np.linalg.norm(p(f"foot_{s}") - p(f"calf_{s}")),
                           np.linalg.norm(p(f"lowerarm_{s}") - p(f"upperarm_{s}")), np.linalg.norm(p(f"hand_{s}") - p(f"lowerarm_{s}")))

    def p(self, n):
        return self.pos[self.i[n]]

    def ankle(self, s, ball, yaw, pitch):
        """Ankle position for a ball position and foot attitude (ball is the pivot)."""
        return ball - ry(yaw) @ rx(pitch) @ self.ball_off[s]

    def pose(self, f):
        """f: frame description in body space -> local rotations (N,4), local translations (N,3)."""
        g, i = self.g, self.i
        D = {"Root": np.eye(3)}
        W = {"Root": self.p("Root").copy()}

        def place(name, delta):
            par = g.names[g.parent[i[name]]]
            W[name] = W[par] + D[par] @ (self.p(name) - self.p(par))
            D[name] = delta

        hips = ry(f["hip_yaw"]) @ rx(f["lean"] * .30) @ rz(f["hip_roll"])
        W["pelvis"] = f["pelvis"]
        D["pelvis"] = hips
        for k, name in enumerate(("spine_01", "spine_02", "spine_03"), 1):
            u = k / 3
            yaw = f["hip_yaw"] * (1 - u) + f["chest_yaw"] * u
            place(name, ry(yaw) @ rx(f["lean"] * (.30 + .70 * u)) @ rz(f["hip_roll"] * (1 - u)))
        chest = D["spine_03"]
        place("neck_01", ry(f["chest_yaw"] * .5 + f["head_yaw"] * .5) @ rx(f["lean"] * .45))
        place("head", ry(f["head_yaw"]) @ rx(f["lean"] * .12))

        for s, sign in (("l", 1), ("r", -1)):
            # leg
            a, b, c, d = self.len[s]
            yaw, pitch = f["foot_yaw"][s], f["foot_pitch"][s]
            hip = W["pelvis"] + D["pelvis"] @ (self.p(f"thigh_{s}") - self.p("pelvis"))
            pole = ry((yaw + f["hip_yaw"]) / 2) @ np.array([sign * .10, 0, 1.0])
            knee, ankle = ik(hip, a, b, self.ankle(s, f["ball"][s], yaw, pitch), pole)
            rest_pole = np.array([0, 0, 1.0])
            bend = side_of(hip, knee, ankle, pole)
            place(f"thigh_{s}", basis(knee - hip, bend) @ basis(self.p(f"calf_{s}") - self.p(f"thigh_{s}"), rest_pole).T)
            place(f"calf_{s}", basis(ankle - knee, bend) @ basis(self.p(f"foot_{s}") - self.p(f"calf_{s}"), rest_pole).T)
            place(f"foot_{s}", ry(yaw) @ rx(pitch))
            place(f"ball_{s}", ry(yaw) @ rx(min(pitch, 0) + max(pitch, 0) * .12))
            # arm: wrist target and elbow pole given in chest space, relative to the shoulder
            place(f"clavicle_{s}", chest @ ry(-sign * f["clav"][s]))
            place_name = f"upperarm_{s}"
            W[place_name] = W[f"clavicle_{s}"] + D[f"clavicle_{s}"] @ (self.p(place_name) - self.p(f"clavicle_{s}"))
            sh = W[place_name]
            wrist, epole = f["wrist"][s], f["elbow"][s]
            frame = ry(f["chest_yaw"]) @ rx(f["lean"] * f["arm_follow"])
            mirror = np.array([sign, 1, 1.0])
            elbow, hand = ik(sh, c, d, sh + frame @ (wrist * mirror), frame @ (epole * mirror))
            u0 = self.p(f"lowerarm_{s}") - self.p(f"upperarm_{s}")
            l0 = self.p(f"hand_{s}") - self.p(f"lowerarm_{s}")
            rest_pole = side_of(self.p(f"upperarm_{s}"), self.p(f"lowerarm_{s}"), self.p(f"hand_{s}"), None)
            bend = side_of(sh, elbow, hand, frame @ (epole * mirror))
            D[place_name] = basis(elbow - sh, bend) @ basis(u0, rest_pole).T
            W[f"lowerarm_{s}"] = elbow
            D[f"lowerarm_{s}"] = basis(hand - elbow, bend) @ basis(l0, rest_pole).T
            place(f"hand_{s}", D[f"lowerarm_{s}"])

        r = g.rest_r.copy()
        t = g.rest_t.copy()
        G = {n: D[n] @ self.rot[i[n]] for n in D}
        for n, k in i.items():
            if n in G and n != "Root":
                par = g.names[g.parent[k]]
                r[k] = matq(G[par].T @ G[n])
        for n, q in self.fingers.items():                          # half the library curl: less knuckle overlap
            rest = g.rest_r[i[n]]
            q = q if q @ rest >= 0 else -q
            r[i[n]] = unit(rest + (q - rest) * FINGER_CURL)
        k = i["pelvis"]
        root = i["Root"]
        t[k] = self.rot[root].T @ (W["pelvis"] - self.p("Root"))
        return r, t


# ------------------------------------------------------------------ arm styles
def arms(style, s, swing, breathe):
    """swing: -1..1, positive = this arm forward. Wrist relative to shoulder (x = outward)."""
    v = lambda *a: np.array(a, float)
    if style == "idle":
        return v(.100, -.488 + .002 * breathe, .060), v(.45, -.2, -1)
    if style == "walk":
        return v(.090 - .01 * max(swing, 0), -.485 + .035 * max(swing, 0), .055 + .150 * swing), v(.45, -.2, -1)
    if style == "guard":
        base = v(.030, -.340, .240) if s == "r" else v(.000, -.310, .275)
        return base + v(0, 0, .030 * swing), v(.55, -.55, -.75)
    if style == "crouch":
        base = v(.020, -.300, .270) if s == "r" else v(-.010, -.270, .310)
        return base + v(0, 0, .030 * swing), v(.60, -.5, -.70)
    if style == "run":
        return v(.075 - .02 * max(swing, 0), -.300 + .09 * swing, .130 + .210 * swing), v(.45, -.35, -1)
    return v(.085 - .05 * max(swing, 0), -.250 + .18 * swing, .100 + .300 * swing), v(.40, -.30, -1)


# ------------------------------------------------------------------ footstep plans
def swing_point(a, b, u, centre=None):
    s = jerk(u)
    pos = a["pos"] + (b["pos"] - a["pos"]) * s
    if centre is not None:                                    # turning: travel around the body
        va, vb = a["pos"] - centre, b["pos"] - centre
        ang = lambda v: np.arctan2(v[0], v[2])
        d = (ang(vb) - ang(va) + np.pi) % (2 * np.pi) - np.pi
        rad = np.linalg.norm(va) * (1 - s) + np.linalg.norm(vb) * s
        th = ang(va) + d * s
        pos = centre + np.array([np.sin(th) * rad, 0, np.cos(th) * rad])
    return pos, a["yaw"] + (b["yaw"] - a["yaw"]) * s


def foot_at(plants, t, style, lat, sign, centre):
    """plants: sorted [{on, off, pos, yaw}]. Returns ball pos, yaw, pitch, contact, swing u."""
    for k, p in enumerate(plants):
        if p["on"] - 1e-9 <= t <= p["off"] + 1e-9:
            dur = p["off"] - p["on"]
            v = (t - p["on"]) / dur if np.isfinite(dur) else 0
            ends = k + 1 < len(plants)
            pitch = style["heel"] * jerk((v - .55) / .45) if ends and np.isfinite(dur) else 0.0
            if ends and not np.isfinite(dur):
                pitch = style["heel"] * jerk((t - p["off"] + .18) / .18)
            return p["pos"].copy(), p["yaw"], pitch, 1, None
        if t < p["on"]:
            a = plants[k - 1]
            u = (t - a["off"]) / (p["on"] - a["off"])
            pos, yaw = swing_point(a, p, u, centre)
            h = style["lift"] * np.sin(np.pi * np.clip(u, 0, 1)) ** 1.3
            pos[1] += h
            if lat is not None:                              # sidestep: the swing foot arcs clear of the other
                pos += lat * sign * np.sin(np.pi * u) ** 2
            heel = style["heel"]
            # heel-up at lift-off, unrolls to a slight toe-up, flat again at touch-down: no step and no corner,
            # either of which reads as the ankle jumping
            pitch = heel + (-8 - heel) * jerk(u / .7) if u < .7 else -8 * (1 - jerk((u - .7) / .3))
            return pos, yaw, pitch, 0, u
    p = plants[-1]
    return p["pos"].copy(), p["yaw"], 0.0, 1, None


def hips_yaw(angle):
    a = (angle + 180) % 360 - 180
    if a > 90.1:
        a -= 180
    elif a < -90.1:
        a += 180
    return float(np.clip(a * .6, -55, 55))


def velocity(gait, angle):
    f, s, b = GAITS[gait]["speed"]
    a = np.radians(angle)
    fwd = f if np.cos(a) >= 0 else b
    x, z = np.sin(a), np.cos(a)
    speed = 1 / np.sqrt((z / fwd) ** 2 + (x / max(s, 1e-6)) ** 2) if s else fwd
    return np.array([x, 0, z]) * speed


def home(sk, s, width, hip_yaw):
    sign = 1 if s == "l" else -1
    return ry(hip_yaw) @ np.array([sign * width, 0, .065]) + np.array([0, sk.ball_h, 0])


def bake(sk, frames, root, plants, styles, dt, loop=False, contact_out=True, centre_fn=None, lat=None, bob=None):
    """root(t) -> (pos, yaw). styles(t) -> dict. Produces per-frame poses in body space."""
    ts = np.arange(frames + 1) * dt
    descs, contacts, ball_world = [], [], []
    for t in ts:
        rpos, ryaw = root(t)
        st = styles(t)
        R = ry(-ryaw)
        d = dict(ball={}, foot_yaw={}, foot_pitch={}, wrist={}, elbow={}, clav={})
        con = {}
        u_of = {}
        for s, sign in (("l", 1), ("r", -1)):
            pos, yaw, pitch, c, u = foot_at(plants[s], t, st, lat, sign, rpos if centre_fn else None)
            body = R @ (pos - rpos * np.array([1, 0, 1]))
            d["ball"][s], d["foot_yaw"][s], d["foot_pitch"][s] = body, yaw - ryaw, pitch
            if c == 0 and u is not None:
                d["ball"][s][1] += max(0.0, pitch - 0) * .0006
            con[s] = c
            u_of[s] = u
        # a swinging foot steps around the other one instead of through it
        mid = {s: d["ball"][s] - ry(d["foot_yaw"][s]) @ np.array([0, 0, .065]) for s in "lr"}
        for s, o in (("l", "r"), ("r", "l")):
            if u_of[s] is None:
                continue
            gap = (mid[s] - mid[o]) * np.array([1, 0, 1])
            dist = np.linalg.norm(gap)
            if dist < .19:
                out_dir = unit(gap + np.array([.04 if s == "l" else -.04, 0, 0]))
                d["ball"][s] = d["ball"][s] + out_dir * (.19 - dist) * min(1.0, 6 * u_of[s] * (1 - u_of[s]))
        descs.append(d)
        contacts.append([con["l"], con["r"]])
    # arm swing follows the opposite foot (fore-aft position relative to the body)
    z = {s: np.array([d["ball"][s][2] for d in descs]) for s in "lr"}
    diff = z["l"] - z["r"]
    scale = max(np.abs(diff).max(), .25)
    for k, (t, d) in enumerate(zip(ts, descs)):
        st = styles(t)
        sw = diff[k] / scale
        ph = st.get("phase", lambda t: None)(t)
        d.update(hip_yaw=st.get("hip_yaw", 0.0) + 4 * sw * st.get("twist", 0),
                 chest_yaw=st.get("chest_yaw", 0.0) - 5 * sw * st.get("twist", 0),
                 head_yaw=st.get("head_yaw", 0.0), hip_roll=st.get("roll", 0.0), lean=st["lean"],
                 arm_follow=st.get("arm_follow", .55))
        br = np.sin(2 * np.pi * t / 3.2)
        for s, opp in (("l", -1), ("r", 1)):
            sig = sw * opp * st.get("swing", 1.0)
            w0, e0 = arms(st["arms"], s, sig, br)
            if "arms_to" in st:
                w1, e1 = arms(st["arms_to"], s, sig, br)
                w0, e0 = w0 + (w1 - w0) * st["mix"], e0 + (e1 - e0) * st["mix"]
            wide = max(0.0, abs(d["ball"][s][0]) - .22) * .45          # hands stay clear of a wide leg
            d["wrist"][s], d["elbow"][s] = w0 + np.array([st.get("arm_out", 0.0) + wide, 0, 0]), e0
            d["clav"][s] = 2.5 * max(sig, 0)
        d["pelvis_h"] = st["pelvis"] + (bob(t) if bob else 0.0)
        d["pelvis_x"] = st.get("sway", lambda t: 0.0)(t)
        d["lean"] += st.get("breathe", 0.0) * br
    # pelvis height: never so high that a leg over-stretches
    h = np.array([d["pelvis_h"] for d in descs])
    limit = np.full(len(h), 9.0)
    for k, d in enumerate(descs):
        for s in "lr":
            a, b = sk.len[s][:2]
            ank = sk.ankle(s, d["ball"][s], d["foot_yaw"][s], d["foot_pitch"][s])
            hip = ry(d["hip_yaw"]) @ (sk.p(f"thigh_{s}") - sk.p("pelvis"))
            hip = hip + np.array([d["pelvis_x"], 0, sk.p("pelvis")[2]])
            flat = np.hypot(*(ank - hip)[[0, 2]])
            reach = (a + b) * .992
            drop = -(ry(d["hip_yaw"]) @ (sk.p(f"thigh_{s}") - sk.p("pelvis")))[1]
            limit[k] = min(limit[k], ank[1] + np.sqrt(max(reach ** 2 - flat ** 2, .04)) + drop)
    low = np.minimum(h, limit)
    kernel = np.array([1, 2, 3, 2, 1]) / 9
    if loop:
        ring = np.concatenate([low[-5:-1], low[:-1], low[:5]])
        smooth = np.convolve(ring, kernel, "same")[4:4 + len(low)]
    else:
        smooth = np.convolve(np.pad(low, 2, mode="edge"), kernel, "valid")
    h = np.minimum(smooth, limit)
    R_, T_ = [], []
    for k, d in enumerate(descs):
        d["pelvis"] = np.array([d["pelvis_x"], h[k], sk.p("pelvis")[2] - .02 * np.sin(np.radians(d["lean"]))*2])
        r, t = sk.pose(d)
        R_.append(r)
        T_.append(t)
    R_, T_ = np.array(R_), np.array(T_)
    for k in range(1, len(R_)):
        R_[k] *= np.where((R_[k] * R_[k - 1]).sum(1) < 0, -1, 1)[:, None]
    if loop:
        R_[-1], T_[-1], contacts[-1] = R_[0], T_[0], contacts[0]
    path = [root(t) for t in ts]
    return dict(r=R_, t=T_, contacts=contacts, frames=frames + 1, seconds=frames * dt, loop=loop,
                root=[[round(float(p[0]), 5), round(float(p[2]), 5), round(float(y), 3)] for p, y in path])


# ------------------------------------------------------------------ clip builders
def cycle_style(gait, angle, T, t0=0.0, k=lambda t: 1.0):
    c = GAITS[gait]
    hy = hips_yaw(angle)
    d = c["d"]

    def style(t):
        ph = ((t - t0) / T) % 1.0
        a = k(t)
        base = CROUCH if gait == "Crouch" else STAND
        mix = lambda x, y: x + (y - x) * a
        out = dict(lean=mix(base["lean"], c["lean"] * (1 if np.cos(np.radians(angle)) > -.1 else .55)),
                   pelvis=mix(base["pelvis"], c["pelvis"]), lift=c["lift"], heel=c["heel"] * (1 if np.cos(np.radians(angle)) > .3 else .55),
                   hip_yaw=hy * a, chest_yaw=0.0, arm_out=a * .075 * abs(np.sin(np.radians(angle))), twist=a * (1 if np.cos(np.radians(angle)) > .3 else .4),
                   roll=a * 2.0 * np.cos(2 * np.pi * (ph - d / 2)), swing=a,
                   arms=base["arms"], arms_to=c["arms"], mix=a, arm_follow=.55,
                   sway=lambda t_, v=a * c["sway"] * np.cos(2 * np.pi * (ph - d / 2)): v)
        return out
    return style


def lateral(angle):
    a = np.radians(angle)
    w = abs(np.sin(a))
    if w < .2:
        return None
    perp = np.array([np.cos(a), 0, -np.sin(a)])
    return perp * .075 * w


def width_of(gait, angle):
    return GAITS[gait]["width"] + (.095 if gait == "Run" else .055) * abs(np.sin(np.radians(angle)))


def cycle_plants(sk, gait, angle, T, base_pos, t_ref, kmin, kmax):
    """Regular stepping: root(t) = base_pos + v (t - t_ref)."""
    c = GAITS[gait]
    v = velocity(gait, angle)
    hy = hips_yaw(angle)
    plants = {}
    for s, ph in (("l", 0.0), ("r", .5)):
        plants[s] = []
        for k in range(kmin, kmax + 1):
            on = (k + ph) * T
            off = on + c["d"] * T
            pos = base_pos + v * ((on + off) / 2 - t_ref) + home(sk, s, width_of(gait, angle), hy)
            plants[s].append(dict(on=on, off=off, pos=pos, yaw=hy + (6 if s == "l" else -6), k=k))
    return plants


def make_cycle(sk, gait, angle):
    c = GAITS[gait]
    n = c["frames"]
    T = n / FPS
    v = velocity(gait, angle)
    plants = cycle_plants(sk, gait, angle, T, np.zeros(3), 0.0, -3, 3)
    bob = lambda t: c["bob"] * np.cos(4 * np.pi * (t / T - c["d"] / 2))
    out = bake(sk, n, lambda t: (v * t, 0.0), plants, cycle_style(gait, angle, T), 1 / FPS, loop=True, lat=lateral(angle), bob=bob)
    out["velocity"] = [float(v[0]), float(v[2])]
    return out


def stand_plant(sk, s, style, yaw=0.0, pos=np.zeros(3), on=-np.inf, off=np.inf):
    toe = 10 if s == "l" else -10
    return dict(on=on, off=off, pos=pos + ry(yaw) @ home(sk, s, style["width"], 0), yaw=yaw + toe)


RAMP = {"Walk": 1, "Tac": 1, "Crouch": 1, "Run": 1, "Sprint": 2}      # cycles spent accelerating / braking
BEHIND = .50                                                            # longest a planted foot may trail (m)


def limit_off(p, root, direction, homepos):
    """Lift a planted foot before the body has run too far past it."""
    for t in np.arange(p["on"], p["off"], 1 / 120):
        if (root(t)[0] + homepos - p["pos"]) @ direction > BEHIND:
            return dict(p, off=max(t, p["on"] + .08))
    return p


def make_start(sk, gait, angle):
    c = GAITS[gait]
    T = c["frames"] / FPS
    cycles = RAMP[gait]
    Ts = T * cycles
    V = velocity(gait, angle)
    way = unit(V)
    base = CROUCH if gait == "Crouch" else STAND
    hy, width = hips_yaw(angle), width_of(gait, angle)
    end = V * Ts / 2
    root = lambda t: (V * Ts * ((t / Ts) ** 3 - (t / Ts) ** 4 / 2) if t < Ts else end + V * (t - Ts), 0.0)
    lead = "l" if np.sin(np.radians(angle)) > .1 else "r"          # first foot to leave the ground
    follow = "r" if lead == "l" else "l"
    off = {lead: .08 * T, follow: (.5 + max(c["d"] - .5, 0) * .7) * T}
    plants = {}
    for s, ph, first in ((lead, .5, 0), (follow, 0.0, 1)):
        plants[s] = [stand_plant(sk, s, base, off=off[s])]
        for k in range(first, cycles + 2):
            on = (k + ph) * T
            p = dict(on=on, off=on + c["d"] * T, yaw=hy + (6 if s == "l" else -6))
            h = home(sk, s, width, hy)
            p["pos"] = root((p["on"] + p["off"]) / 2)[0] + h
            plants[s].append(limit_off(p, root, way, h) if on < Ts - 1e-6 else p)
    t0 = T / 2 if lead == "l" else 0.0                              # cycle phase reached at the end: .5 or 0
    style = cycle_style(gait, angle, T, t0=t0, k=lambda t: jerk(t / Ts))
    bob = lambda t: jerk(t / Ts) * c["bob"] * np.cos(4 * np.pi * ((t - t0) / T - c["d"] / 2))
    out = bake(sk, c["frames"] * cycles, root, plants, style, 1 / FPS, lat=lateral(angle), bob=bob)
    out["end_phase"] = .5 if lead == "l" else 0.0
    return out


def make_stop(sk, gait, angle, lead):
    """Begins exactly where the cycle is when `lead` touches down (phase 0 for l, .5 for r)."""
    c = GAITS[gait]
    T = c["frames"] / FPS
    Td = T * RAMP[gait]
    V = velocity(gait, angle)
    way = unit(V)
    base = CROUCH if gait == "Crouch" else STAND
    hy, width = hips_yaw(angle), width_of(gait, angle)
    end = V * Td / 2

    def root(t):
        x = min(max(t / Td, 0), 1)
        return (V * t if t < 0 else V * Td * (x - x ** 3 + x ** 4 / 2)), 0.0
    other = "r" if lead == "l" else "l"
    homes = {s: home(sk, s, width, hy) for s in "lr"}
    yaws = {s: hy + (6 if s == "l" else -6) for s in "lr"}
    d = c["d"]
    plants = {lead: [], other: []}
    # the cycle before t = 0
    for s, on in ((lead, -T), (other, -T / 2), (lead, 0.0)):
        p = dict(on=on, off=on + d * T, yaw=yaws[s])
        p["pos"] = V * (on + d * T / 2) + homes[s]
        plants[s].append(p)
    # braking steps every half cycle
    count = 2 * RAMP[gait] - 1
    for k in range(1, count):
        s = other if k % 2 else lead
        on = k * T / 2
        dk = d + (max(d, .55) - d) * k / count
        p = dict(on=on, off=on + dk * T, yaw=yaws[s])
        p["pos"] = root(on + dk * T * .5)[0] + homes[s]
        plants[s].append(limit_off(p, root, way, homes[s]))
    last = count % 2                                                 # which foot closes first
    closing = (other, lead) if last else (lead, other)
    for n, s in enumerate(closing):
        on = count * T / 2 + .05 * T + n * .50 * T
        prev = plants[s][-1]
        if n == 0:
            off = max(prev["off"], on - .45 * T) if d > .5 else prev["off"]
        else:
            off = max(prev["off"], on - .45 * T)
        off = min(off, on - .2 * T)
        trimmed = limit_off(dict(prev, off=max(off, prev["on"] + .08)), root, way, homes[s])
        plants[s][-1] = trimmed
        plants[s].append(stand_plant(sk, s, base, pos=end, on=on))
    frames = int(round((count * T / 2 + .6 * T) * FPS)) + 2
    t0 = 0 if lead == "l" else -T / 2
    style = cycle_style(gait, angle, T, t0=t0, k=lambda t: 1 - jerk(t / Td))
    bob = lambda t: (1 - jerk(t / Td)) * c["bob"] * np.cos(4 * np.pi * ((t - t0) / T - c["d"] / 2))
    return bake(sk, frames, root, plants, style, 1 / FPS, lat=lateral(angle), bob=bob)


def still_style(base, breathe=0.0, sway=0.0, period=6.4):
    def style(t):
        return dict(lean=base["lean"], pelvis=base["pelvis"], lift=base["lift"], heel=base["heel"], arms=base["arms"],
                    breathe=breathe, swing=0.0, head_yaw=0.0, arm_follow=.55,
                    sway=lambda t_, v=sway * np.sin(2 * np.pi * t / period): v)
    return style


def make_idle(sk, base):
    n = 192
    plants = {s: [stand_plant(sk, s, base)] for s in "lr"}
    return bake(sk, n, lambda t: (np.zeros(3), 0.0), plants, still_style(base, .6, .012), 1 / FPS, loop=True,
                bob=lambda t: .0025 * np.sin(2 * np.pi * t / 3.2))


def make_turn(sk, base, degrees):
    big = abs(degrees) > 135
    n = 54 if big else 30
    D = n / FPS
    root = lambda t: (np.zeros(3), degrees * jerk(t / (D * .92)))
    lead, other = ("l", "r") if degrees > 0 else ("r", "l")
    steps = [(lead, .03, .20, 1 / 3), (other, .19, .36, 1 / 3), (lead, .35, .52, 2 / 3), (other, .51, .68, 2 / 3),
             (lead, .67, .84, 1.0), (other, .82, .98, 1.0)] if big else \
            [(lead, .04, .30, .5), (other, .30, .56, .5), (lead, .56, .78, 1.0), (other, .76, .97, 1.0)]
    plants = {s: [stand_plant(sk, s, base)] for s in "lr"}
    for s, a, b, frac in steps:
        plants[s][-1] = dict(plants[s][-1], off=a * D)
        plants[s].append(stand_plant(sk, s, base, yaw=degrees * frac, on=b * D))
    st = still_style(base)

    def style(t):
        out = st(t)
        lead_in = degrees * (jerk(t / (D * .7)) - jerk(t / (D * .92)))
        out.update(head_yaw=float(np.clip(lead_in * .8, -45, 45)), chest_yaw=float(np.clip(lead_in * .4, -20, 20)),
                   sway=lambda t_: 0.0, heel=10)
        return out
    return bake(sk, n, root, plants, style, 1 / FPS, centre_fn=True)


def make_level(sk, a, b):
    """Crouch enter/exit: the pelvis moves while the feet step to the new width, one at a time."""
    n = 20
    D = n / FPS
    plants = {}
    for s, t0, t1 in (("r", .08, .46), ("l", .50, .90)):
        plants[s] = [stand_plant(sk, s, a, off=t0 * D), stand_plant(sk, s, b, on=t1 * D)]

    def style(t):
        k = jerk(t / D)
        return dict(lean=a["lean"] + (b["lean"] - a["lean"]) * k, pelvis=a["pelvis"] + (b["pelvis"] - a["pelvis"]) * k,
                    lift=.035, heel=8, arms=a["arms"], arms_to=b["arms"], mix=k, swing=0.0, arm_follow=.55, sway=lambda t_: 0.0)
    return bake(sk, n, lambda t: (np.zeros(3), 0.0), plants, style, 1 / FPS)


def build_all(sk):
    clips = {"Idle": make_idle(sk, STAND), "Crouch_Idle": make_idle(sk, CROUCH),
             "Crouch_Enter": make_level(sk, STAND, CROUCH), "Crouch_Exit": make_level(sk, CROUCH, STAND)}
    for prefix, base in (("", STAND), ("Crouch_", CROUCH)):
        for side, sign in (("L", 1), ("R", -1)):
            for deg in (90, 180):
                clips[f"{prefix}Turn_{side}{deg}"] = make_turn(sk, base, sign * deg)
    for gait in GAITS:
        for i, d in enumerate(DIRS):
            if gait == "Sprint" and d != "F":
                continue
            clips[f"{gait}_{d}"] = make_cycle(sk, gait, i * 45)
            clips[f"Start_{gait}_{d}"] = make_start(sk, gait, i * 45)
            for lead in "LR":
                clips[f"Stop_{gait}_{d}_{lead}"] = make_stop(sk, gait, i * 45, lead.lower())
    return clips


def main():
    g = Glb(SRC)
    sk = Skeleton(g)
    clips = build_all(sk)
    OUT.mkdir(exist_ok=True)
    clean(g)                                                      # skin weights only; see skin.py
    anims = []
    for name, c in clips.items():
        times = g.add_accessor(np.arange(c["frames"]) / FPS, "SCALAR")
        channels, samplers = [], []

        def add(node, path, arr, kind):
            samplers.append({"input": times, "output": g.add_accessor(arr, kind), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
        for node in g.joints:
            add(node, "rotation", c["r"][:, node], "VEC4")
        add(g.index["pelvis"], "translation", c["t"][:, g.index["pelvis"]], "VEC3")
        anims.append({"name": name, "channels": channels, "samplers": samplers})
    g.save(OUT / "ethan_loco.glb", anims)
    meta = {"gaits": {k: {"cycle_s": v["frames"] / FPS, "speed_fsb_mps": v["speed"]} for k, v in GAITS.items()},
            "clips": {n: {k: c[k] for k in ("seconds", "loop", "contacts", "root", "end_phase") if k in c and (k != "root" or not c["loop"])}
                      | ({"velocity": [round(x, 4) for x in c["velocity"]]} if "velocity" in c else {}) for n, c in clips.items()}}
    (OUT / "loco_clips.json").write_text(json.dumps(meta, separators=(",", ":")))
    print("clips", len(clips), "glb bytes", (OUT / "ethan_loco.glb").stat().st_size)


if __name__ == "__main__":
    main()
