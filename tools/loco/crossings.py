"""Count skin self-crossings (body edges passing through non-adjacent body triangles), folds included.

usage (repository root): python3 tools/loco/crossings.py <glb> clip [clip ...]
"""
import sys

import numpy as np
from scipy.spatial import cKDTree

from glb import Glb
from measure import skin


def welded(prim):
    _, first, inv = np.unique(np.round(prim["pos"], 5), axis=0, return_index=True, return_inverse=True)
    tris = inv.reshape(-1)[prim["tris"]]
    e = np.unique(np.sort(np.vstack([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
    return first, tris, e


def crossings(p, tris, edges):
    a, b = p[edges[:, 0]], p[edges[:, 1]]
    ta, tb, tc = p[tris[:, 0]], p[tris[:, 1]], p[tris[:, 2]]
    centre = (ta + tb + tc) / 3
    radius = np.linalg.norm(np.stack([ta, tb, tc], 1) - centre[:, None], axis=2).max(1)
    half = np.linalg.norm(b - a, axis=1) / 2
    tree = cKDTree(centre)
    mid, reach = (a + b) / 2, np.percentile(radius, 99.5)
    total = 0
    for start in range(0, len(edges), 3000):
        total += _count(np.arange(start, min(start + 3000, len(edges))), tree, mid, half + reach, a, b, ta, tb, tc, tris, edges)
    return total


def _count(chunk, tree, mid, search, a, b, ta, tb, tc, tris, edges):
    near = tree.query_ball_point(mid[chunk], search[chunk])
    ei = np.repeat(chunk, [len(n) for n in near])
    ti = np.concatenate([np.array(n, int) for n in near] + [np.zeros(0, int)])
    share = (edges[ei][:, :, None] == tris[ti][:, None, :]).any((1, 2))
    ei, ti = ei[~share], ti[~share]
    d = b[ei] - a[ei]
    e1, e2 = tb[ti] - ta[ti], tc[ti] - ta[ti]
    h = np.cross(d, e2)
    det = (e1 * h).sum(1)
    ok = np.abs(det) > 1e-12
    s = a[ei] - ta[ti]
    u = np.where(ok, (s * h).sum(1) / np.where(ok, det, 1), -1)
    q = np.cross(s, e1)
    v = np.where(ok, (d * q).sum(1) / np.where(ok, det, 1), -1)
    t = np.where(ok, (e2 * q).sum(1) / np.where(ok, det, 1), -1)
    return int(((u > 0) & (v > 0) & (u + v < 1) & (t > 0) & (t < 1)).sum())


def clip_crossings(g, name, frames=8):
    body = g.primitives()[0]
    first, tris, edges = welded(body)
    t, r, s = g.clip(name)
    out = []
    for f in np.linspace(0, len(t) - 1, frames).astype(int):
        p = skin(g, body, g.world(t[f], r[f], s[f]))[first]
        out.append(crossings(p, tris, edges))
    return max(out)


if __name__ == "__main__":
    g = Glb(sys.argv[1])
    rest = g.primitives()[0]
    first, tris, edges = welded(rest)
    print("rest pose:", crossings(rest["pos"][first], tris, edges))
    for n in sys.argv[2:]:
        print(n, clip_crossings(g, n))
