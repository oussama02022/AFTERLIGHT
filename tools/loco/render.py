"""Offline preview renderer for the skinned character (numpy rasteriser). NOT Godot's renderer."""
import io

import numpy as np
from PIL import Image, ImageDraw

from glb import Glb
from measure import skin


def raster(px, depth, tris, attrs, w, h):
    zbuf = np.full(w * h, np.inf)
    abuf = np.zeros((w * h, attrs.shape[1]))
    p = px[tris]
    lo = np.floor(p.min(axis=1)).astype(int)
    size = (np.ceil(p.max(axis=1)).astype(int) - lo).max(axis=1) + 1
    prev = 0
    for k in (2, 4, 8, 16, 32, 64, 128, 256, 512):
        sel = np.where((size > prev) & (size <= k))[0]
        prev = k
        if not len(sel):
            continue
        gy, gx = np.mgrid[0:k, 0:k]
        off = np.stack([gx.ravel(), gy.ravel()], axis=1)
        step = max(1, 1_000_000 // (k * k))
        for s in range(0, len(sel), step):
            idx = sel[s:s + step]
            a, b, c = p[idx, 0], p[idx, 1], p[idx, 2]
            den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
            ok = np.abs(den) > 1e-9
            idx, a, b, c, den = idx[ok], a[ok], b[ok], c[ok], den[ok]
            q = lo[idx][:, None, :] + off[None]
            qx, qy = q[..., 0] + .5 - c[:, None, 0], q[..., 1] + .5 - c[:, None, 1]
            l0 = ((b[:, 1] - c[:, 1])[:, None] * qx + (c[:, 0] - b[:, 0])[:, None] * qy) / den[:, None]
            l1 = ((c[:, 1] - a[:, 1])[:, None] * qx + (a[:, 0] - c[:, 0])[:, None] * qy) / den[:, None]
            l2 = 1 - l0 - l1
            t, j = np.nonzero((l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
                              & (q[..., 0] >= 0) & (q[..., 0] < w) & (q[..., 1] >= 0) & (q[..., 1] < h))
            if not len(t):
                continue
            bary = np.stack([l0[t, j], l1[t, j], l2[t, j]], axis=1)
            ids = tris[idx[t]]
            z = (depth[ids] * bary).sum(axis=1)
            pix = q[t, j, 1] * w + q[t, j, 0]
            order = np.lexsort((z, pix))
            first = order[np.r_[True, np.diff(pix[order]) != 0]]
            win = first[z[first] < zbuf[pix[first]]]
            zbuf[pix[win]] = z[win]
            abuf[pix[win]] = (attrs[ids[win]] * bary[win][:, :, None]).sum(axis=1)
    return zbuf.reshape(h, w), abuf.reshape(h, w, -1)


class Renderer:
    def __init__(self, glb: Glb):
        self.g = glb
        self.prims = glb.primitives()
        textures = {}
        for p in self.prims:
            if p["image"] is not None and p["image"] not in textures:
                textures[p["image"]] = np.asarray(Image.open(io.BytesIO(glb.image_bytes(p["image"]))).convert("RGBA").resize((1024, 1024)), float) / 255
        # per-vertex colour sampled once from the base colour map (enough at preview size)
        for p in self.prims:
            if p["image"] is None:
                p["rgba"] = np.tile([.5, .45, .4, 1.0], (len(p["pos"]), 1))
            else:
                uv = (p["uv"] % 1.0 * 1023).astype(int)
                p["rgba"] = textures[p["image"]][uv[:, 1], uv[:, 0]]
            if p["alpha"] != "OPAQUE":
                keep = p["rgba"][p["tris"], 3].mean(1) > .35
                p["tris"] = p["tris"][keep]

    def frame(self, world, offset, eye, target, fov, size, grid_shift=(0, 0)):
        """world: node matrices; offset: character position in the world."""
        W, H = size
        verts, cols, tris, n = [], [], [], 0
        for p in self.prims:
            v = skin(self.g, p, world) + offset
            verts.append(v)
            cols.append(p["rgba"][:, :3])
            tris.append(p["tris"] + n)
            n += len(v)
        verts, cols, tris = np.vstack(verts), np.vstack(cols), np.vstack(tris)
        fn = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
        normals = np.zeros_like(verts)
        for k in range(3):
            np.add.at(normals, tris[:, k], fn)
        normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-12)[:, None]

        fwd = target - eye
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, [0, 1, 0])
        right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        f = H / 2 / np.tan(np.radians(fov) / 2)

        def project(v):
            rel = v - eye
            z = rel @ fwd
            z = np.maximum(z, .1)
            return np.stack([W / 2 + f * (rel @ right) / z, H / 2 - f * (rel @ up) / z], 1), z

        px, z = project(verts)
        zbuf, buf = raster(px, z, tris, np.hstack([normals, cols]), W, H)
        hit = np.isfinite(zbuf)
        # floor: ray cast, 0.5 m checker, so sliding is visible
        xs, ys = np.meshgrid(np.arange(W) + .5 - W / 2, H / 2 - np.arange(H) - .5)
        ray = fwd[None, None] * f + right * xs[..., None] + up * ys[..., None]
        t = np.where(ray[..., 1] < -1e-6, -eye[1] / np.minimum(ray[..., 1], -1e-6), np.inf)
        ground = eye + ray * np.where(np.isfinite(t), t, 0)[..., None]
        cell = (np.floor((ground[..., 0] + grid_shift[0]) / .5) + np.floor((ground[..., 2] + grid_shift[1]) / .5)) % 2
        img = np.where(np.isfinite(t)[..., None], np.where(cell[..., None] > 0, [.36, .38, .41], [.27, .29, .32]), [.17, .18, .21])
        # contact shadow
        sh = verts + np.array([.35, -1, .25]) * (verts[:, 1:2])
        sh[:, 1] = 0
        spx, sz = project(sh)
        szbuf, _ = raster(spx, sz, tris, np.zeros((len(sh), 1)), W, H)
        img = np.where((np.isfinite(szbuf) & np.isfinite(t))[..., None], img * .62, img)
        nor = buf[..., :3]
        nor /= np.maximum(np.linalg.norm(nor, axis=2), 1e-9)[..., None]
        key = np.array([.35, .8, .5]) / np.linalg.norm([.35, .8, .5])
        fill = np.array([-.7, .2, -.4]) / np.linalg.norm([-.7, .2, -.4])
        light = .42 + .72 * np.clip(nor @ key, 0, 1) + .28 * np.clip(nor @ fill, 0, 1)
        col = np.clip(buf[..., 3:6] * light[..., None], 0, 1)
        img = np.where(hit[..., None], col, img)
        return Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))


def camera(view, focus, dist=None):
    if view == "game":                                   # same framing as godot/scripts/loco_demo.gd
        p, y = np.radians(50), np.radians(25)
        return focus + np.array([np.sin(y) * np.cos(p), np.sin(p), np.cos(y) * np.cos(p)]) * (dist or 7.0), 35.0
    a = {"front": 0.0, "back": np.pi, "left": np.pi / 2, "right": -np.pi / 2}[view]
    return focus + np.array([np.sin(a), .12, np.cos(a)]) * (dist or 5.0), 30.0


def label(img, text):
    ImageDraw.Draw(img).text((10, 8), text, fill=(240, 240, 240), font_size=18)
    return img
