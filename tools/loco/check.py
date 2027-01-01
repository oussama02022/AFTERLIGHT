"""Technical checks on ethan_loco.glb. Run from the repository root: python3 tools/loco/check.py"""
import json
import sys

import numpy as np
from scipy.spatial import cKDTree

from glb import Glb, qmat
from measure import skin

FPS = 30


def worlds(g, name):
    t, r, s = g.clip(name)
    return np.array([g.world(t[f], r[f], s[f]) for f in range(len(t))])


def ry(a):
    c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def slide(g, w, meta):
    """Horizontal speed (cm/s) of the ball joint in the world while the clip says it is planted."""
    out = []
    n = len(w)
    for k, side in enumerate("lr"):
        ball = w[:, g.index[f"ball_{side}"], :3, 3]
        if "velocity" in meta:
            v = np.array([meta["velocity"][0], 0, meta["velocity"][1]])
            world = ball + v * (np.arange(n) / FPS)[:, None]
        else:
            world = np.array([ry(y) @ p + [x, 0, z] for p, (x, z, y) in zip(ball, meta.get("root", [[0, 0, 0]] * n))])
        on = np.array([c[k] for c in meta["contacts"]], bool)
        both = on[1:] & on[:-1]
        out += list(np.linalg.norm(np.diff(world, axis=0)[:, [0, 2]], axis=1)[both] * FPS * 100)
    return np.array(out) if out else np.zeros(1)


def height_slide(g, w, meta):
    """Same measure without trusting the baked contact flags: planted = ball within 8 mm of its rest height."""
    rest = g.rest_world()
    flags = [[bool(w[f, g.index[f"ball_{s}"], 1, 3] < rest[g.index[f"ball_{s}"], 1, 3] + .008) for s in "lr"] for f in range(len(w))]
    return slide(g, w, dict(meta, contacts=flags))


def seg_dist(p1, q1, p2, q2):
    t = np.linspace(0, 1, 24)[:, None]
    a, b = p1 + (q1 - p1) * t, p2 + (q2 - p2) * t
    return np.linalg.norm(a[:, None] - b[None], axis=2).min()


def leg_clearance(g, w):
    best = 9
    for m in w:
        p = lambda n: m[g.index[n], :3, 3]
        for a, b in (("calf", "foot"), ("foot", "ball")):
            for c, d in (("calf", "foot"), ("foot", "ball")):
                best = min(best, seg_dist(p(a + "_l"), p(b + "_l"), p(c + "_r"), p(d + "_r")))
    return best


class Penetration:
    """Depth of skin inside other, non-neighbouring skin."""

    def __init__(self, g):
        self.g = g
        self.body = g.primitives()[0]
        names = [g.names[j] for j in g.joints]
        dom = self.body["joints"][np.arange(len(self.body["pos"])), self.body["weights"].argmax(1)]
        part = {}
        for i, n in enumerate(names):
            side = n[-2:] if n.endswith(("_l", "_r")) else ""
            if n.startswith(("hand", "lowerarm", "index", "middle", "ring", "pinky", "thumb")):
                part[i] = "forearm" + side
            elif n.startswith("upperarm"):
                part[i] = "upperarm" + side
            elif n.startswith(("calf", "foot", "ball")):
                part[i] = "shin" + side
            elif n.startswith("thigh"):
                part[i] = "thigh" + side
            elif n.startswith(("head", "neck")):
                part[i] = "head"
            else:
                part[i] = "torso"
        self.part = np.array([part[i] for i in dom])
        allowed = []
        for s in ("_l", "_r"):
            allowed += [("forearm" + s, x) for x in ("torso", "thigh_l", "thigh_r", "head", "forearm_l", "forearm_r")]
            allowed += [("shin" + s, "thigh" + s), ("thigh" + s, "torso")]
        allowed += [("shin_l", "shin_r"), ("thigh_l", "thigh_r"), ("shin_l", "thigh_r"), ("shin_r", "thigh_l")]
        self.pairs = [(a, b) for a, b in allowed if a != b]
        self.rest = self.body["pos"]

    def normals(self, p):
        t = self.body["tris"]
        fn = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
        n = np.zeros_like(p)
        for k in range(3):
            np.add.at(n, t[:, k], fn)
        return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]

    def frame(self, world):
        p = skin(self.g, self.body, world)
        nor = self.normals(p)
        out = {}
        for a, b in self.pairs:
            ia, ib = np.where(self.part == a)[0], np.where(self.part == b)[0]
            d, j = cKDTree(p[ib]).query(p[ia], distance_upper_bound=.05)
            ok = np.isfinite(d)
            ia, q = ia[ok], ib[j[ok]]
            far = np.linalg.norm(self.rest[ia] - self.rest[q], axis=1) > .12      # not the same skin fold
            ia, q = ia[far], q[far]
            if not len(ia):
                continue
            depth = -((p[ia] - p[q]) * nor[q]).sum(1)
            inside = (depth > .004) & (np.linalg.norm(p[ia] - p[q] + nor[q] * depth[:, None], axis=1) < .02)
            if inside.any():
                out[(a, b)] = (float(depth[inside].max()), int(inside.sum()))
        return out


def main(path="godot/ethan_loco/ethan_loco.glb", meta_path="godot/ethan_loco/loco_clips.json"):
    g = Glb(path)
    meta = json.load(open(meta_path))["clips"]
    pen = Penetration(g)
    rows = {}
    for name, m in meta.items():
        w = worlds(g, name)
        sl = slide(g, w, m)
        t, r, s = g.clip(name)
        q = r[:, g.joints]
        step = 2 * np.degrees(np.arccos(np.clip(np.abs((q[1:] * q[:-1]).sum(2) / (np.linalg.norm(q[1:], axis=2) * np.linalg.norm(q[:-1], axis=2))), 0, 1)))
        names = [g.names[j] for j in g.joints]
        j = int(step.max(0).argmax())
        worst = {}
        for f in range(0, len(w), 3):
            for k, v in pen.frame(w[f]).items():
                if v[0] > worst.get(k, (0, 0))[0]:
                    worst[k] = v
        deep = max(worst.items(), key=lambda kv: kv[1][0], default=(None, (0, 0)))
        hs = height_slide(g, w, m)
        rows[name] = dict(hmed=float(np.median(hs)), hp95=float(np.percentile(hs, 95)), med=float(np.median(sl)), p95=float(np.percentile(sl, 95)), mx=float(sl.max()),
                          clear=leg_clearance(g, w), rot=float(step.max()), rotbone=names[j], pen=deep[1][0] * 100, pair=deep[0])
    print(f"{'clip':22}{'slide med':>10}{'p95':>7}{'max':>7}{'legs m':>8}{'deg/frame':>10}{'  bone':12}{'pen cm':>7}  pair")
    show = [n for n in rows if not n.startswith(("Start", "Stop"))]
    show += sorted((n for n in rows if n.startswith(("Start", "Stop"))), key=lambda n: -rows[n]["p95"])[:6]
    for n in show:
        r = rows[n]
        print(f"{n:22}{r['med']:10.1f}{r['p95']:7.1f}{r['mx']:7.1f}{r['clear']:8.3f}{r['rot']:10.0f}  {r['rotbone']:10}{r['pen']:7.1f}  {r['pair'] or ''}")
    for key, label in (("clear", "closest legs"), ("hp95", "height-based slide p95"), ("pen", "deepest")):
        order = sorted(rows, key=lambda n: rows[n][key], reverse=key != "clear")[:5]
        print(label, [(n, round(rows[n][key], 3)) for n in order])
    print("height-based slide median, worst clip: %.1f cm/s" % max(r["hmed"] for r in rows.values()))
    agg = lambda key, f=max: f(r[key] for r in rows.values())
    print("ALL: slide max p95 %.1f max %.1f | min leg axis distance %.3f | max pen %.1f cm" %
          (agg("p95"), agg("mx"), agg("clear", min), agg("pen")))


if __name__ == "__main__":
    main(*sys.argv[1:])
