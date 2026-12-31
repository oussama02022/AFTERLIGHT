"""Gait, speed, foot-slide and skin-stretch measurements on an animated GLB.

usage: python3 measure.py <glb> <clips.json> <out.json> [rates: walk=1.25,run=.75,sprint=.72]
"""
import json
import sys

import numpy as np

from glb import Glb

GAIT = ("Walk", "Tac", "Jog", "Sprint")


def rate_of(name, rates):
    return rates.get({"Walk": "walk", "Tac": "tactical", "Jog": "run", "Sprint": "sprint", "Crouch": "crouch"}.get(name.split("_")[0], ""), 1.0)


def positions(g, name):
    t, r, s = g.clip(name)
    return np.array([g.world(t[f], r[f], s[f]) for f in range(len(t))])


def contact(pos, floor, tol=.012):
    return pos[:, 1] < floor + tol


def foot_report(g, name, vel, rate):
    w = positions(g, name)
    rest = g.rest_world()
    dur = (len(w) - 1) / 30 / rate
    v = np.array([vel[0], 0, vel[1]]) * rate
    slides, travel, clear, knee = [], [], [], []
    for side in "lr":
        ball = w[:, g.index[f"ball_{side}"], :3, 3]
        floor = rest[g.index[f"ball_{side}"], 1, 3]
        on = contact(ball, floor)
        d = np.diff(ball, axis=0) * 30 * rate + v          # ground-frame velocity
        both = on[1:] & on[:-1]
        slides += list(np.linalg.norm(d[both][:, [0, 2]], axis=1) * 100)
        travel.append(on.mean())
        clear.append((ball[:, 1] - floor).max())
        hip, kn, an = (w[:, g.index[f"{b}_{side}"], :3, 3] for b in ("thigh", "calf", "foot"))
        a, b = hip - kn, an - kn
        cos = (a * b).sum(1) / np.linalg.norm(a, axis=1) / np.linalg.norm(b, axis=1)
        knee.append(180 - np.degrees(np.arccos(np.clip(cos, -1, 1))))
    speed = float(np.linalg.norm(v))
    out = dict(cycle_s=round(dur, 3), speed_mps=round(speed, 3),
               slide_median_cm_s=round(float(np.median(slides)), 1) if slides else None,
               slide_p90_cm_s=round(float(np.percentile(slides, 90)), 1) if slides else None,
               duty=round(float(np.mean(travel)), 2), foot_lift_cm=round(float(np.mean(clear)) * 100, 1),
               knee_flex_deg=[round(float(np.min(knee))), round(float(np.max(knee)))])
    if name.split("_")[0] in GAIT:
        out["step_length_m"] = round(speed * dur / 2, 3)
        out["cadence_spm"] = round(120 / dur)
    return out


def skin_stretch(g, name, prim, region, every=3):
    """Edge length ratio posed/rest inside a region of the body mesh."""
    tris = prim["tris"][region[prim["tris"]].all(axis=1)]
    e = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    rest = np.linalg.norm(prim["pos"][e[:, 0]] - prim["pos"][e[:, 1]], axis=1)
    e, rest = e[rest > .003], rest[rest > .003]
    w = positions(g, name)[::every]
    hi, lo = [], []
    for world in w:
        p = skin(g, prim, world)
        ratio = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1) / rest
        hi.append(np.percentile(ratio, 99))
        lo.append(np.percentile(ratio, 1))
    return dict(stretch_p99=round(float(max(hi)), 2), shrink_p1=round(float(min(lo)), 2))


def skin(g, prim, world):
    m = g.skin_matrices(world)[prim["joints"]]                       # (V,4,4,4)
    m = (m * prim["weights"][:, :, None, None]).sum(1)
    return np.einsum("vij,vj->vi", m[:, :3, :3], prim["pos"]) + m[:, :3, 3]


def shoulder_region(g, prim):
    names = [g.names[j] for j in g.joints]
    ids = [i for i, n in enumerate(names) if n.startswith(("clavicle", "upperarm"))]
    return (np.isin(prim["joints"], ids) * prim["weights"]).sum(1) > .25


if __name__ == "__main__":
    g = Glb(sys.argv[1])
    clips = json.load(open(sys.argv[2]))
    rates = {k: float(v) for k, v in (x.split("=") for x in sys.argv[4].split(","))} if len(sys.argv) > 4 else {}
    body = g.primitives()[0]
    region = shoulder_region(g, body)
    out = {}
    for a in g.j["animations"]:
        n = a["name"]
        if n.split("_")[0] in GAIT and not n.endswith(("Enter", "Exit")):
            out[n] = foot_report(g, n, clips[n]["velocity_mps"], rate_of(n, rates))
            out[n].update(shoulder=skin_stretch(g, n, body, region))
    json.dump(out, open(sys.argv[3], "w"), indent=1)
    print(f"{'clip':14}{'m/s':>6}{'step m':>8}{'spm':>5}{'slide med/p90 cm/s':>20}{'duty':>6}{'knee':>10}{'shoulder':>12}")
    for n, r in out.items():
        print(f"{n:14}{r['speed_mps']:6.2f}{r.get('step_length_m', 0):8.2f}{r.get('cadence_spm', 0):5}"
              f"{str(r['slide_median_cm_s']) + '/' + str(r['slide_p90_cm_s']):>20}{r['duty']:6.2f}{str(r['knee_flex_deg']):>10}"
              f"{str(r['shoulder']['shrink_p1']) + '-' + str(r['shoulder']['stretch_p99']):>12}")
