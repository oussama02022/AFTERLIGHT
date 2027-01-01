"""Skin-weight clean-up for the shoulders/armpits, pelvis and knees of the baked GLB.

Only JOINTS_0 / WEIGHTS_0 of the body change. Vertex positions, skeleton, bone names and the
4-influence limit stay as they are. Used by bake.py; the source GLB is never modified.
"""
import numpy as np

from crossings import welded


# joint to clean around, mask radius / fade (m), smoothing rounds. Picked with skin_report.py.
REGIONS = (("upperarm", .13, .05, 20),   # shoulder and armpit
           ("thigh", .17, .05, 90),      # hip, groin, buttock crease
           ("calf", .11, .04, 20))       # knee
STRENGTH = .6


def smooth01(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Weights:
    def __init__(self, g):
        self.g = g
        self.body = g.primitives()[0]
        first, _, edges = welded(self.body)
        _, self.inv = np.unique(np.round(self.body["pos"], 5), axis=0, return_inverse=True)
        self.inv = self.inv.reshape(-1)
        self.pos = self.body["pos"][first]
        self.names = [g.names[j] for j in g.joints]
        self.J = {n: i for i, n in enumerate(self.names)}
        n = len(first)
        self.W = np.zeros((n, len(self.names)))
        np.add.at(self.W, (np.arange(n)[:, None], self.body["joints"][first]), self.body["weights"][first])
        self.edges = edges
        rest = g.rest_world()
        self.joint = lambda name: rest[g.index[name], :3, 3]

    def smooth(self, mask, rounds, strength):
        """Average weights with mesh neighbours, faded by mask (0..1 per vertex)."""
        a, b = self.edges[:, 0], self.edges[:, 1]
        count = np.bincount(a, minlength=len(self.W)) + np.bincount(b, minlength=len(self.W))
        s = (strength * mask)[:, None]
        for _ in range(rounds):
            avg = np.zeros_like(self.W)
            np.add.at(avg, a, self.W[b])
            np.add.at(avg, b, self.W[a])
            avg /= np.maximum(count, 1)[:, None]
            self.W = self.W * (1 - s) + avg * s

    def ball(self, names, radius, fade):
        """Mask around the joints `names` (both sides)."""
        d = np.min([np.linalg.norm(self.pos - self.joint(f"{n}_{s}"), axis=1) for n in names for s in "lr"], axis=0)
        return smooth01((radius + fade - d) / fade)

    def write(self):
        """Store the best four influences of every vertex back into the GLB buffers."""
        order = np.argsort(-self.W, axis=1)[:, :4]
        w = np.take_along_axis(self.W, order, 1)
        w[w < 1e-4] = 0
        w /= w.sum(1)[:, None]
        order[w == 0] = 0
        at = self.g.j["meshes"][0]["primitives"][0]["attributes"]
        for key, values in (("JOINTS_0", order[self.inv]), ("WEIGHTS_0", w[self.inv])):
            acc = self.g.j["accessors"][at[key]]
            view = self.g.j["bufferViews"][acc["bufferView"]]
            kind = {5121: np.uint8, 5123: np.uint16, 5126: np.float32}[acc["componentType"]]
            if acc.get("normalized"):
                top = np.iinfo(kind).max
                fixed = np.rint(values * top).astype(np.int64)
                fixed[np.arange(len(fixed)), fixed.argmax(1)] += top - fixed.sum(1)
                values = fixed
            raw = np.ascontiguousarray(values, kind)
            assert view.get("byteStride", 0) in (0, raw.strides[0]), "interleaved buffer"
            off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            self.g.bin[off:off + raw.nbytes] = raw.tobytes()


def clean(g):
    """Apply REGIONS to a loaded Glb, in place."""
    w = Weights(g)
    for joint, radius, fade, rounds in REGIONS:
        w.smooth(w.ball([joint], radius, fade), rounds, STRENGTH)
    w.write()
