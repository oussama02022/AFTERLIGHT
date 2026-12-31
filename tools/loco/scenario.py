"""Drive the controller through a scripted session and measure it. Run from the repository root."""
import numpy as np

from check import leg_clearance, Penetration
from controller import Locomotion, ry

DT = 1 / 30


def d(deg):
    if deg is None:
        return None
    a = np.radians(deg)
    return np.array([np.sin(a), 0, np.cos(a)])


def script():
    s = [(2, "idle", None, "walk", False, None)]
    for g in ("walk", "tactical", "run", "sprint"):
        s += [(3, g + " go", 0, g, False, None), (2.5, g + " stop", None, g, False, None)]
    s += [(2, "turn 90", None, "walk", False, -90), (2.5, "turn 180", None, "walk", False, 90),
          (2, "face", None, "walk", False, 0)]
    for g in ("walk", "tactical", "run"):
        for a in (0, 45, 90, 135, 180, -135, -90, -45):
            s.append((1.6, f"{g} strafe {a}", a, g, False, 0))
        s += [(2.5, g + " strafe stop", None, g, False, 0)]
        for a in (90, 180, -90, 0):
            s += [(1.8, f"{g} from idle {a}", a, g, False, 0), (2.5, f"{g} stop {a}", None, g, False, 0)]
    s += [(1.5, "crouch", None, "walk", True, 0)]
    for a in (0, 45, 90, 135, 180, -135, -90, -45):
        s.append((2.0, f"crouch {a}", a, "walk", True, 0))
    s += [(2.5, "crouch stop", None, "walk", True, 0), (2, "crouch turn", None, "walk", True, 180),
          (1.5, "rise", None, "walk", False, 180), (2, "free walk", 0, "walk", False, None),
          (2, "free corner", 90, "walk", False, None), (2, "free run", 90, "run", False, None),
          (2, "run corner", 180, "run", False, None), (2, "run reverse", 0, "run", False, None),
          (2, "walk>crouch moving", 0, "walk", True, None), (2, "crouch>sprint", 0, "sprint", False, None),
          (.3, "tap off", None, "run", False, None), (1, "tap on", 0, "run", False, None),
          (.2, "short press", None, "walk", False, None), (3, "rest", None, "walk", False, None),
          (.3, "nudge", 0, "walk", False, None), (2, "rest2", None, "walk", False, None)]
    return s


def run(loco, pen=None, record=None):
    g = loco.g
    prev, prevq = {}, None
    stats = {}
    n = 0
    for dur, label, move, gait, crouch, face in script():
        for _ in range(int(round(dur / DT))):
            q, W = loco.update(DT, d(move), gait, crouch, d(face))
            st = stats.setdefault(label, dict(slide=[], deg=0, clear=9, pen=0, speed=0, low=0))
            R = ry(loco.heading)
            for s in "lr":
                p = loco.pos + R @ W[g.index[f"ball_{s}"], :3, 3]
                st["low"] = min(st["low"], p[1] - .008)
                on = loco.contact[s] and p[1] < .03
                if on and s in prev and prev[s][1]:
                    st["slide"].append(np.linalg.norm((p - prev[s][0])[[0, 2]]) / DT * 100)
                prev[s] = (p, on)
            if prevq is not None:
                dots = np.clip(np.abs((q[g.joints] * prevq[g.joints]).sum(1)), 0, 1)
                st["deg"] = max(st["deg"], float(2 * np.degrees(np.arccos(dots)).max()))
            prevq = q
            st["speed"] = max(st["speed"], float(np.linalg.norm(loco.velocity[[0, 2]])))
            if n % 3 == 0:
                st["clear"] = min(st["clear"], leg_clearance(g, [W]))
                if pen:
                    st["pen"] = max([st["pen"]] + [v[0] * 100 for v in pen.frame(W).values()])
            if record is not None:
                record.append((label, loco.pos.copy(), loco.heading, W))
            n += 1
    return stats


if __name__ == "__main__":
    loco = Locomotion()
    stats = run(loco, Penetration(loco.g))
    pct = lambda v, q: float(np.percentile(v, q)) if v else 0.0
    allslide = [x for s in stats.values() for x in s["slide"]]
    print("contact samples %d | slide cm/s median %.1f  p90 %.1f  p95 %.1f  p99 %.1f  max %.0f" %
          (len(allslide), pct(allslide, 50), pct(allslide, 90), pct(allslide, 95), pct(allslide, 99), max(allslide)))
    print("max speed %.2f m/s | max bone deg/frame %.0f | closest legs %.3f m | deepest %.1f cm | ball below floor %.3f m" %
          (max(s["speed"] for s in stats.values()), max(s["deg"] for s in stats.values()),
           min(s["clear"] for s in stats.values()), max(s["pen"] for s in stats.values()), min(s["low"] for s in stats.values())))
    for key, title, rev in (("p95", "worst slide p95 cm/s", True), ("deg", "worst deg/frame", True),
                            ("clear", "closest legs m", False), ("pen", "deepest cm", True), ("low", "below floor m", False)):
        val = {k: (pct(s["slide"], 95) if key == "p95" else s[key]) for k, s in stats.items()}
        print(title, [(k, round(float(val[k]), 3)) for k in sorted(val, key=val.get, reverse=rev)[:7]])
