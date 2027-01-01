"""Minimal GLB reader/writer for a skinned, animated character (numpy only). Y up, faces +Z, +X = left."""
import json
import struct

import numpy as np

COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def qmat(q):
    """(...,4) xyzw quaternions -> (...,3,3)."""
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    x, y, z, w = np.moveaxis(q, -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w),
                     2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                     2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(q.shape[:-1] + (3, 3))


def matq(m):
    m00, m11, m22 = m[0, 0], m[1, 1], m[2, 2]
    q = np.array([np.sqrt(max(0, 1 + m00 - m11 - m22)), np.sqrt(max(0, 1 - m00 + m11 - m22)),
                  np.sqrt(max(0, 1 - m00 - m11 + m22)), np.sqrt(max(0, 1 + m00 + m11 + m22))]) / 2
    k = int(np.argmax(q))
    d = 4 * q[k]
    if k == 3:
        q = np.array([(m[2, 1] - m[1, 2]) / d, (m[0, 2] - m[2, 0]) / d, (m[1, 0] - m[0, 1]) / d, q[3]])
    elif k == 0:
        q = np.array([q[0], (m[0, 1] + m[1, 0]) / d, (m[0, 2] + m[2, 0]) / d, (m[2, 1] - m[1, 2]) / d])
    elif k == 1:
        q = np.array([(m[0, 1] + m[1, 0]) / d, q[1], (m[1, 2] + m[2, 1]) / d, (m[0, 2] - m[2, 0]) / d])
    else:
        q = np.array([(m[0, 2] + m[2, 0]) / d, (m[1, 2] + m[2, 1]) / d, q[2], (m[1, 0] - m[0, 1]) / d])
    return q / np.linalg.norm(q)


class Glb:
    def __init__(self, path):
        data = open(path, "rb").read()
        n = struct.unpack("<I", data[12:16])[0]
        self.j = json.loads(data[20:20 + n])
        self.bin = bytearray(data[28 + n:])
        nodes = self.j["nodes"]
        self.names = [x.get("name", str(i)) for i, x in enumerate(nodes)]
        self.index = {n: i for i, n in enumerate(self.names)}
        self.parent = [-1] * len(nodes)
        for i, x in enumerate(nodes):
            for c in x.get("children", []):
                self.parent[c] = i
        self.order = []
        stack = [i for i in range(len(nodes)) if self.parent[i] < 0]
        while stack:
            i = stack.pop()
            self.order.append(i)
            stack += nodes[i].get("children", [])
        self.rest_t = np.array([x.get("translation", [0, 0, 0]) for x in nodes], float)
        self.rest_r = np.array([x.get("rotation", [0, 0, 0, 1]) for x in nodes], float)
        self.rest_s = np.array([x.get("scale", [1, 1, 1]) for x in nodes], float)
        skin = self.j["skins"][0]
        self.joints = skin["joints"]
        self.inv_bind = self.acc(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)

    def acc(self, i):
        a = self.j["accessors"][i]
        v = self.j["bufferViews"][a["bufferView"]]
        dtype, w = COMP[a["componentType"]], WIDTH[a["type"]]
        off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = v.get("byteStride", 0) or w * dtype().itemsize
        raw = np.frombuffer(bytes(self.bin), np.uint8, offset=off, count=(a["count"] - 1) * stride + w * dtype().itemsize)
        rows = np.lib.stride_tricks.sliding_window_view(raw, w * dtype().itemsize)[::stride]
        out = np.frombuffer(rows.tobytes(), dtype).reshape(a["count"], w)
        if a.get("normalized"):
            out = out / np.iinfo(dtype).max
        return out.astype(float) if dtype == np.float32 or a.get("normalized") else out

    # -------------------------------------------------- animation
    def clip(self, name, fps=30):
        """Local TRS per frame: t (F,N,3), r (F,N,4), s (F,N,3)."""
        a = next(x for x in self.j["animations"] if x["name"] == name)
        times = [self.acc(s["input"])[:, 0] for s in a["samplers"]]
        end = max(t[-1] for t in times)
        start = min(t[0] for t in times)
        grid = start + np.arange(int(round((end - start) * fps)) + 1) / fps
        t = np.repeat(self.rest_t[None], len(grid), 0)
        r = np.repeat(self.rest_r[None], len(grid), 0)
        s = np.repeat(self.rest_s[None], len(grid), 0)
        for ch in a["channels"]:
            sm = a["samplers"][ch["sampler"]]
            x, y = times[ch["sampler"]], self.acc(sm["output"]).astype(float)
            if ch["target"]["path"] == "rotation":
                y = y.copy()
                for k in range(1, len(y)):
                    if y[k] @ y[k - 1] < 0:
                        y[k] = -y[k]
            if sm.get("interpolation") == "STEP":
                val = y[np.clip(np.searchsorted(x, grid + 1e-5) - 1, 0, len(x) - 1)]
            else:
                val = np.stack([np.interp(grid, x, y[:, c]) for c in range(y.shape[1])], 1)
            {"translation": t, "rotation": r, "scale": s}[ch["target"]["path"]][:, ch["target"]["node"]] = val
        return t, r, s

    def world(self, t, r, s):
        """(N,3) locals of one frame -> (N,4,4) world matrices."""
        m = np.zeros((len(t), 4, 4))
        m[:, :3, :3] = qmat(r) * s[:, None, :]
        m[:, :3, 3] = t
        m[:, 3, 3] = 1
        w = m.copy()
        for i in self.order:
            if self.parent[i] >= 0:
                w[i] = w[self.parent[i]] @ m[i]
        return w

    def rest_world(self):
        return self.world(self.rest_t, self.rest_r, self.rest_s)

    # -------------------------------------------------- mesh
    def primitives(self):
        out = []
        for mesh in self.j["meshes"]:
            for p in mesh["primitives"]:
                at = p["attributes"]
                mat = self.j["materials"][p["material"]]
                tex = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
                out.append(dict(name=mat["name"], pos=self.acc(at["POSITION"]), uv=self.acc(at["TEXCOORD_0"]),
                                joints=self.acc(at["JOINTS_0"]).astype(int), weights=self.acc(at["WEIGHTS_0"]).astype(float),
                                tris=self.acc(p["indices"]).astype(int).reshape(-1, 3),
                                image=None if tex is None else self.j["textures"][tex["index"]]["source"],
                                alpha=mat.get("alphaMode", "OPAQUE")))
        return out

    def image_bytes(self, i):
        v = self.j["bufferViews"][self.j["images"][i]["bufferView"]]
        o = v.get("byteOffset", 0)
        return bytes(self.bin[o:o + v["byteLength"]])

    def skin_matrices(self, world):
        return world[self.joints] @ self.inv_bind

    # -------------------------------------------------- writing
    def add_accessor(self, arr, kind):
        arr = np.ascontiguousarray(arr, np.float32)
        while len(self.bin) % 4:
            self.bin.append(0)
        self.j["bufferViews"].append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": arr.nbytes})
        self.bin += arr.tobytes()
        a = {"bufferView": len(self.j["bufferViews"]) - 1, "componentType": 5126, "count": len(arr), "type": kind}
        if kind == "SCALAR":
            a["min"], a["max"] = [float(arr.min())], [float(arr.max())]
        self.j["accessors"].append(a)
        return len(self.j["accessors"]) - 1

    def make_animation(self, name, t, r, s, fps=30):
        times = self.add_accessor(np.arange(len(t)) / fps, "SCALAR")
        channels, samplers = [], []
        for node in self.joints:
            for path, arr, kind in (("translation", t, "VEC3"), ("rotation", r, "VEC4"), ("scale", s, "VEC3")):
                samplers.append({"input": times, "output": self.add_accessor(arr[:, node], kind), "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
        return {"name": name, "channels": channels, "samplers": samplers}

    def save(self, path, animations):
        """Write with a new animation list; unused accessor data is dropped."""
        j = self.j
        j["animations"] = animations
        used = set()
        for m in j["meshes"]:
            for p in m["primitives"]:
                used |= set(p["attributes"].values()) | {p["indices"]}
        used |= {s["inverseBindMatrices"] for s in j["skins"]}
        for a in animations:
            for s in a["samplers"]:
                used |= {s["input"], s["output"]}
        views = sorted({j["accessors"][i]["bufferView"] for i in used}
                       | {im["bufferView"] for im in j.get("images", [])})
        new_bin, vmap = bytearray(), {}
        for v in views:
            bv = dict(j["bufferViews"][v])
            o = bv.get("byteOffset", 0)
            while len(new_bin) % 4:
                new_bin.append(0)
            bv["byteOffset"] = len(new_bin)
            new_bin += self.bin[o:o + bv["byteLength"]]
            vmap[v] = (len(vmap), bv)
        amap = {old: k for k, old in enumerate(sorted(used))}
        accessors = []
        for old in sorted(used):
            a = dict(j["accessors"][old])
            a["bufferView"] = vmap[a["bufferView"]][0]
            accessors.append(a)
        out = json.loads(json.dumps(j))
        out["accessors"] = accessors
        out["bufferViews"] = [vmap[v][1] for v in views]
        for m in out["meshes"]:
            for p in m["primitives"]:
                p["attributes"] = {k: amap[v] for k, v in p["attributes"].items()}
                p["indices"] = amap[p["indices"]]
        for s in out["skins"]:
            s["inverseBindMatrices"] = amap[s["inverseBindMatrices"]]
        for a in out["animations"]:
            for s in a["samplers"]:
                s["input"], s["output"] = amap[s["input"]], amap[s["output"]]
        for im in out.get("images", []):
            im["bufferView"] = vmap[im["bufferView"]][0]
        out["buffers"] = [{"byteLength": len(new_bin)}]
        js = json.dumps(out, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        new_bin += b"\0" * (-len(new_bin) % 4)
        with open(path, "wb") as fh:
            fh.write(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(new_bin)))
            fh.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
            fh.write(struct.pack("<II", len(new_bin), 0x004E4942) + bytes(new_bin))
