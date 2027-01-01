"""Skin quality per body region over the gameplay clips.

usage (repository root): python3 tools/loco/skin_report.py [glb]
crossings: body edges passing through non-adjacent body triangles (sum over sampled frames)
crush/stretch: 1st / 99th percentile of posed edge length over rest length (worst sampled frame)
"""
import sys

import numpy as np

from crossings import crossings, welded
from glb import Glb
from measure import skin

CLIPS = ("Idle", "Walk_F", "Walk_B", "Tac_F", "Tac_L", "Tac_R", "Run_F", "Run_L", "Sprint_F",
         "Crouch_Idle", "Crouch_F", "Crouch_R")
FRAMES = 6


def regions(pos):
    x, y = np.abs(pos[:, 0]), pos[:, 1]
    return {"shoulder": (y > 1.20) & (y < 1.56) & (x > .07) & (x < .32),
            "pelvis": (y > .78) & (y < 1.07) & (x < .30),
            "knee": (y > .39) & (y < .66) & (x < .30)}


def report(path, clips=CLIPS):
    g = Glb(path)
    body = g.primitives()[0]
    first, tris, edges = welded(body)
    rest = body["pos"][first]
    base = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
    masks = {}
    for name, m in regions(rest).items():
        e = edges[m[edges].all(1)]
        t = tris[m[tris].any(1)]
        masks[name] = (e, t, m[edges].all(1) & (base > .004))
    out = {n: dict(crossings=0, crush=1.0, stretch=1.0) for n in masks}
    for clip in clips:
        t, r, s = g.clip(clip)
        for f in np.linspace(0, len(t) - 1, FRAMES).astype(int):
            p = skin(g, body, g.world(t[f], r[f], s[f]))[first]
            ratio = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1) / np.maximum(base, 1e-9)
            for name, (e, tr, sel) in masks.items():
                o = out[name]
                o["crossings"] += crossings(p, tr, e)
                o["crush"] = min(o["crush"], float(np.percentile(ratio[sel], 1)))
                o["stretch"] = max(o["stretch"], float(np.percentile(ratio[sel], 99)))
    return out


if __name__ == "__main__":
    for name, r in report(sys.argv[1] if len(sys.argv) > 1 else "godot/ethan_loco/ethan_loco.glb").items():
        print(f"{name:9} crossings {r['crossings']:6d}   crush p1 {r['crush']:.2f}   stretch p99 {r['stretch']:.2f}")
