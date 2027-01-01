"""Ethan Cole head, built from the CC0 MakeHuman base mesh and targets. numpy only.

The same module feeds the clay renderer and the Blender build script.
Coordinates: metres, Z up, the character faces -Y, +X is his LEFT.
Data: <mpfb2>/src/mpfb/data (CC0 assets), commit 4096b0621eef0b73587d95feb759cf69cc7de756.
"""
import gzip
import json
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- parameters
MACRO_V2 = dict(gender=1.0, age=0.54, muscle=0.66, weight=0.55,
                race=dict(caucasian=0.80, african=0.08, asian=0.12))

# name: (left weight, right weight) for l-/r- targets, or a single float
FACE_V2 = {
    "head/head-square": .06, "head/head-rectangular": .10, "head/head-oval": .15,
    "head/head-fat-decr": .08, "head/head-age-incr": .04,
    "chin/chin-width-incr": .12, "chin/chin-prominent-incr": .12, "chin/chin-bones-incr": .14,
    "chin/chin-height-incr": .08,
    "nose/nose-hump-incr": .28, "nose/nose-width1-incr": .10, "nose/nose-width2-incr": .10,
    "nose/nose-point-down": .10, "nose/nose-scale-depth-incr": .08,
    "mouth/mouth-scale-horiz-incr": .08, "mouth/mouth-upperlip-volume-decr": .10,
    "mouth/mouth-lowerlip-volume-incr": .08, "mouth/mouth-cupidsbow-incr": .18,
    "cheek/{s}-cheek-bones-incr": (.30, .26), "cheek/{s}-cheek-volume-decr": (.03, .05),
    "eyes/{s}-eye-push1-in": (.45, .42), "eyes/{s}-eye-push2-in": (.20, .20),
    "eyes/{s}-eye-height2-decr": (.12, .18), "eyes/{s}-eye-bag-incr": (.10, .14),
    "eyes/{s}-eye-eyefold-down": (.20, .14), "eyes/{s}-eye-corner2-up": (.08, .03),
    "ears/{s}-ear-lobe-decr": (.10, .10), "ears/{s}-ear-scale-decr": (.08, .05),
    # natural left/right differences shipped with MakeHuman
    "asym/asym-eye-1-l": .18, "asym/asym-jaw-1-r": .15, "asym/asym-mouth-1-l": .15,
}

# Previous agent's parameters (tools/blender/build_head.py), kept for comparison.
MACRO_V1 = dict(gender=1.0, age=0.58, muscle=0.66, weight=0.42,
                race=dict(caucasian=0.82, african=0.08, asian=0.10))
FACE_V1 = {
    "head/head-square": .25, "head/head-rectangular": .2, "head/head-fat-decr": .3, "head/head-age-incr": .12,
    "chin/chin-width-incr": .3, "chin/chin-prominent-incr": .2, "chin/chin-bones-incr": .4,
    "chin/chin-height-incr": .12, "chin/chin-cleft-incr": .15,
    "nose/nose-hump-incr": .3, "nose/nose-width1-incr": .1, "nose/nose-point-down": .12,
    "nose/nose-scale-depth-incr": .1,
    "mouth/mouth-scale-horiz-incr": .1, "mouth/mouth-upperlip-volume-decr": .15,
    "mouth/mouth-lowerlip-volume-incr": .1, "mouth/mouth-cupidsbow-incr": .2, "mouth/mouth-angles-down": .08,
    "cheek/{s}-cheek-bones-incr": (.35, .326), "cheek/{s}-cheek-volume-decr": (.35, .326),
    "cheek/{s}-cheek-inner-decr": (.2, .186), "eyes/{s}-eye-scale-decr": (.1, .093),
    "eyes/{s}-eye-height2-decr": (.2, .186), "eyes/{s}-eye-bag-incr": (.2, .186),
    "eyes/{s}-eye-eyefold-down": (.15, .14), "eyes/{s}-eye-push1-in": (.2, .186),
    "ears/{s}-ear-lobe-decr": (.1, .093), "ears/{s}-ear-scale-decr": (.08, .074),
}


# ---------------------------------------------------------------- base mesh
def load_obj(path):
    verts, faces, groups, group = [], [], [], ""
    for line in open(path):
        p = line.split()
        if not p:
            continue
        if p[0] == "v":
            verts.append([float(x) for x in p[1:4]])
        elif p[0] == "g":
            group = p[1]
        elif p[0] == "f":
            faces.append([int(x.split("/")[0]) - 1 for x in p[1:]])
            groups.append(group)
    return np.array(verts), faces, groups


def to_z_up(a):
    return np.stack([a[:, 0], -a[:, 2], a[:, 1]], axis=1) * 0.1


def apply_target(verts, data_dir, name, weight):
    path = Path(data_dir) / "targets" / (name + ".target.gz")
    with gzip.open(path, "rt") as fh:
        for line in fh:
            p = line.split()
            if len(p) == 4 and not line.startswith("#"):
                verts[int(p[0])] += weight * np.array([float(p[1]), float(p[2]), float(p[3])])


def interp(value, parts):
    out = []
    for lo, hi, low, high in parts:
        if lo < value < hi:
            t = (value - lo) / (hi - lo)
            out += [(n, w) for n, w in ((low, 1 - t), (high, t)) if n]
    return out


def macro_targets(m):
    """Same combination rule as MPFB's TargetService (the subset a male head needs)."""
    age = interp(m["age"], [(.4999, 1.01, "young", "old")])
    muscle = interp(m["muscle"], [(-.01, .49998, "minmuscle", "averagemuscle"), (.49999, 1.01, "averagemuscle", "maxmuscle")])
    weight = interp(m["weight"], [(-.01, .49998, "minweight", "averageweight"), (.49999, 1.01, "averageweight", "maxweight")])
    out = [(f"macrodetails/{race}-male-{a}", rw * aw) for race, rw in m["race"].items() for a, aw in age]
    out += [(f"macrodetails/universal-male-{a}-{mu}-{we}", aw * mw * ww)
            for a, aw in age for mu, mw in muscle for we, ww in weight]
    return [(n, w) for n, w in out if w > .01]


def face_targets(face):
    for name, w in face.items():
        if isinstance(w, tuple):
            yield name.replace("{s}", "l"), w[0]
            yield name.replace("{s}", "r"), w[1]
        else:
            yield name, w


# ---------------------------------------------------------------- subdivision
def catmull_clark(v, quads):
    nv, nf = len(v), len(quads)
    face_pt = v[quads].mean(axis=1)
    e = np.stack([quads, np.roll(quads, -1, axis=1)], axis=2).reshape(-1, 2)
    edges, inv = np.unique(np.sort(e, axis=1), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    ne = len(edges)
    count = np.bincount(inv, minlength=ne)
    fsum = np.zeros((ne, 3))
    np.add.at(fsum, inv, np.repeat(face_pt, 4, axis=0))
    mid = v[edges].mean(axis=1)
    boundary = count == 1
    edge_pt = np.where(boundary[:, None], mid, (mid * 2 + fsum) / 4)

    F, R, n_f, n_e = np.zeros((nv, 3)), np.zeros((nv, 3)), np.zeros(nv), np.zeros(nv)
    np.add.at(F, quads.ravel(), np.repeat(face_pt, 4, axis=0))
    np.add.at(n_f, quads.ravel(), 1)
    for k in (0, 1):
        np.add.at(R, edges[:, k], mid)
        np.add.at(n_e, edges[:, k], 1)
    n = np.maximum(n_e, 1)[:, None]
    new_v = (F / np.maximum(n_f, 1)[:, None] + 2 * R / n + (n - 3) * v) / n
    bsum, bn = np.zeros((nv, 3)), np.zeros(nv)
    for k in (0, 1):
        np.add.at(bsum, edges[boundary, k], mid[boundary])
        np.add.at(bn, edges[boundary, k], 1)
    on_b = bn > 0
    new_v[on_b] = (4 * v[on_b] + 2 * bsum[on_b]) / 8   # = (6v + a + b) / 8

    ei = inv.reshape(nf, 4) + nv
    fi = np.arange(nf) + nv + ne
    new_q = np.stack([np.stack([quads[:, i], ei[:, i], fi, ei[:, i - 1]], axis=1) for i in range(4)], axis=1)
    return np.vstack([new_v, edge_pt, face_pt]), new_q.reshape(-1, 4)


def vertex_normals(v, quads):
    d1 = v[quads[:, 2]] - v[quads[:, 0]]
    d2 = v[quads[:, 3]] - v[quads[:, 1]]
    fn = np.cross(d1, d2)
    n = np.zeros_like(v)
    for k in range(4):
        np.add.at(n, quads[:, k], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]


# ---------------------------------------------------------------- sculpt layer
def gauss(v, c, r):
    return np.exp(-(((v - c) / r) ** 2).sum(axis=1))


def polyline_distance(v, pts):
    """Distance to a polyline and the 0..1 position along it."""
    best, along = np.full(len(v), 1e9), np.zeros(len(v))
    n = len(pts) - 1
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        ab = b - a
        t = np.clip((v - a) @ ab / (ab @ ab), 0, 1)
        d = np.linalg.norm(v - a - t[:, None] * ab, axis=1)
        m = d < best
        best[m], along[m] = d[m], (i + t[m]) / n
    return best, along


def snap_front(v, x, z):
    """Frontmost surface point near (x, z)."""
    near = (np.abs(v[:, 0] - x) < .004) & (np.abs(v[:, 2] - z) < .004)
    cand = v[near] if near.any() else v[[np.argmin((v[:, 0] - x) ** 2 + (v[:, 2] - z) ** 2)]]
    return cand[np.argmin(cand[:, 1])]


def sculpt(v, normals, lm):
    """Scripted displacements (not hand sculpting). Returns new positions."""
    ex, ey, ez = lm["eye_x"], lm["eye_y"], lm["eye_z"]
    nose_y, nose_z, mouth_z, chin_z = lm["nose_y"], lm["nose_z"], lm["mouth_z"], lm["chin_z"]
    front = v[:, 1] < ey + .085
    d = np.zeros(len(v))
    for s, k in ((1, 1.0), (-1, 1.15)):                       # brow: right side a touch heavier
        d += .0016 * k * gauss(v, (s * ex * .95, ey - .014, ez + .019), (.019, .022, .0075))
        d -= .0005 * gauss(v, (s * .046, ey + .010, mouth_z + .014), (.015, .030, .020))
        t = np.clip((nose_z - v[:, 2]) / max(nose_z - mouth_z, .001), 0, 1)
        fold = np.exp(-((v[:, 0] - s * (.018 + .012 * t)) / .0028) ** 2)
        d -= .00035 * fold * ((v[:, 2] > mouth_z - .006) & (v[:, 2] < nose_z + .004) & (v[:, 1] < nose_y + .04))
    d -= .0004 * gauss(v, (0.003, ey - .012, ez + .014), (.0022, .03, .010))        # frown line, off-centre
    for h, a, c in ((.040, .00015, .004), (.052, .00010, -.006)):                   # forehead lines
        d -= a * np.exp(-(((v[:, 2] - ez - h - .0015 * np.sin(v[:, 0] * 130)) / .0016) ** 2)) \
             * np.exp(-(((v[:, 0] - c) / .034) ** 2)) * (v[:, 1] < ey)
    out = v + normals * (d * front)[:, None]

    # old broken nose: the bridge bends toward his right, the tip only partly returns
    z = out[:, 2]
    bend = np.exp(-((z - (ez - .012)) / .012) ** 2) + .35 * np.exp(-((z - (nose_z + .004)) / .012) ** 2)
    nose_mask = np.exp(-(out[:, 0] / .016) ** 4) * (out[:, 1] < ey + .006)
    out[:, 0] -= .0046 * bend * nose_mask
    out += normals * (.0007 * gauss(out, (-.004, nose_y + .022, ez - .012), (.006, .012, .007)))[:, None]

    # old rope burn, right jaw: shallow, broken, narrow
    pts = [snap_front(out, x, zz) for x, zz in ((-.064, mouth_z - .004), (-.052, mouth_z - .018),
                                                (-.039, chin_z + .022), (-.024, chin_z + .014))]
    dist, t = polyline_distance(out, pts)
    broken = .65 + .35 * np.sin(t * 17 + 1.3)
    fade = np.clip(np.minimum(t, 1 - t) / .15, 0, 1)
    groove = -.00032 * np.exp(-(dist / .0022) ** 2) + .00010 * np.exp(-((dist - .0035) / .0018) ** 2)
    out += normals * (groove * broken * fade)[:, None]
    return out


def sculpt_eyes(v, centres):
    """Shallow iris disc and pupil so the gaze reads in clay."""
    out = v.copy()
    for c in centres:
        m = np.linalg.norm(v - c, axis=1) < .022
        rel = v[m] - c
        r = np.linalg.norm(rel, axis=1)
        ang = np.arccos(np.clip(-rel[:, 1] / r, -1, 1))        # 0 = straight ahead
        depth = .0009 * np.clip((.46 - ang) / .06, 0, 1) + .0014 * np.clip((.19 - ang) / .05, 0, 1)
        out[m] = c + rel * ((r - depth) / r)[:, None]
    return out


# ---------------------------------------------------------------- assembly
def trim_neck(v, q, z):
    """Cut the open neck border on one plane."""
    q = q[(v[q, 2] > z).sum(axis=1) == 4]
    used, inv = np.unique(q, return_inverse=True)
    v, q = v[used].copy(), inv.reshape(-1, 4)
    e = np.sort(np.stack([q, np.roll(q, -1, axis=1)], axis=2).reshape(-1, 2), axis=1)
    edges, count = np.unique(e, axis=0, return_counts=True)
    rim = np.unique(edges[count == 1])
    rim = rim[v[rim, 2] < z + .012]
    v[rim, 2] = z
    return v, q


def build(data_dir, macro=MACRO_V2, face=FACE_V2, detail=True, levels=2):
    data_dir = Path(data_dir)
    verts, faces, groups = load_obj(data_dir / "3dobjs" / "base.obj")
    for name, w in macro_targets(macro):
        apply_target(verts, data_dir, name, w)
    for name, w in face_targets(face):
        apply_target(verts, data_dir, name, w)
    v = to_z_up(verts)

    eye_ids = {g: sorted({i for f, gg in zip(faces, groups) if gg == g for i in f})
               for g in ("helper-l-eye", "helper-r-eye")}
    le, re_ = v[eye_ids["helper-l-eye"]].mean(axis=0), v[eye_ids["helper-r-eye"]].mean(axis=0)
    cut = min(le[2], re_[2]) - .215

    def part(keep):
        q = np.array([f for f, g in zip(faces, groups) if keep(f, g)])
        used, inv = np.unique(q, return_inverse=True)
        return v[used].copy(), inv.reshape(-1, 4)

    hv0, hq0 = part(lambda f, g: g == "body" and v[f, 2].mean() > cut and np.abs(v[f, 0]).max() < .12)
    head_cage = (hv0, hq0)
    eye_cage = part(lambda f, g: g in eye_ids)

    def smooth(mesh, n):
        for _ in range(n):
            mesh = catmull_clark(*mesh)
        return mesh

    hv, hq = smooth(head_cage, levels)
    ev, eq = smooth(eye_cage, levels)
    hv, hq = trim_neck(hv, hq, min(le[2], re_[2]) - .178)

    ex, ey, ez = abs(le[0] - re_[0]) / 2, (le[1] + re_[1]) / 2, (le[2] + re_[2]) / 2
    mid = hv[np.abs(hv[:, 0]) < .004]
    band = mid[(mid[:, 2] < ez - .01) & (mid[:, 2] > ez - .07)]
    nose = band[np.argmin(band[:, 1])]
    low = mid[(mid[:, 1] < nose[1] + .045) & (mid[:, 2] > ez - .16) & (mid[:, 2] < nose[2] - .04)]
    lm = dict(eye_x=ex, eye_y=ey, eye_z=ez, nose_y=nose[1], nose_z=nose[2],
              mouth_z=nose[2] - .033, chin_z=low[:, 2].min())
    if detail:
        hv = sculpt(hv, vertex_normals(hv, hq), lm)
        ev = sculpt_eyes(ev, (le, re_))
    return dict(head=(hv, hq), eyes=(ev, eq), head_cage=head_cage, landmarks=lm,
                eye_centres=(le, re_))


def write_obj(path, parts):
    offset = 1
    with open(path, "w") as fh:
        fh.write("# Ethan Cole head (clay stage). Base mesh and targets: MakeHuman, CC0. Metres, Z up.\n")
        for name, (v, q) in parts:
            fh.write(f"o {name}\n")
            fh.writelines(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n" for p in v)
            fh.write("s 1\n")
            fh.writelines("f " + " ".join(str(i + offset) for i in f) + "\n" for f in q)
            offset += len(v)


def summary(model):
    return json.dumps({k: (len(model[k][0]), len(model[k][1])) for k in ("head", "eyes", "head_cage")})
