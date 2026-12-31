"""Clay renderer (numpy rasteriser: smooth normals, key shadow, screen-space occlusion).

usage: python3 render_clay.py <mpfb2 data dir> <output dir>
This is a review preview, not a Blender render.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

import face_model as fm

SS = 2                       # supersampling
W, H = 900, 1100


def raster(px, depth, tris, attrs, w, h):
    """px: (n,2) pixel coords, depth: (n,) distance. Returns depth and attribute buffers."""
    zbuf = np.full(w * h, np.inf)
    abuf = np.zeros((w * h, attrs.shape[1]))
    p = px[tris]
    lo = np.floor(p.min(axis=1)).astype(int)
    size = (np.ceil(p.max(axis=1)).astype(int) - lo).max(axis=1) + 1
    prev = 0
    for k in (2, 4, 8, 16, 32, 64, 128, 256):
        sel = np.where((size > prev) & (size <= k))[0]
        prev = k
        gy, gx = np.mgrid[0:k, 0:k]
        off = np.stack([gx.ravel(), gy.ravel()], axis=1)
        step = max(1, 2_000_000 // (k * k))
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
            inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) \
                & (q[..., 0] >= 0) & (q[..., 0] < w) & (q[..., 1] >= 0) & (q[..., 1] < h)
            t, j = np.nonzero(inside)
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


def render(meshes, azimuth, elevation, target, frame_h, eye_centres):
    v = np.vstack([m[0] for m in meshes])
    n = np.vstack([fm.vertex_normals(*m) for m in meshes])
    tris, off = [], 0
    for mv, q in meshes:
        tris.append(np.vstack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]) + off)
        off += len(mv)
    tris = np.vstack(tris)

    a, e = np.radians(azimuth), np.radians(elevation)
    toward = np.array([np.sin(a) * np.cos(e), -np.cos(a) * np.cos(e), np.sin(e)])   # target -> camera
    right = np.array([np.cos(a), np.sin(a), 0.0])
    up = np.cross(toward, right)
    dist = 85 * frame_h / 36
    rel = v - (target + toward * dist)
    z = -(rel @ toward)
    w, h = W * SS, H * SS
    f = h * 85 / 36
    px = np.stack([w / 2 + f * (rel @ right) / z, h / 2 - f * (rel @ up) / z], axis=1)
    tone = np.ones(len(v))
    start = len(meshes[0][0])                                # eyes follow the head
    for c in eye_centres:                                    # slightly darker iris/pupil so the gaze reads
        rel = v[start:] - c
        r = np.linalg.norm(rel, axis=1)
        ang = np.arccos(np.clip(-rel[:, 1] / np.maximum(r, 1e-9), -1, 1))
        t = tone[start:]
        t[(r < .022) & (ang < .44)] = .72
        t[(r < .022) & (ang < .17)] = .45
    zbuf, buf = raster(px, z, tris, np.hstack([n, v, tone[:, None]]), w, h)
    hit = np.isfinite(zbuf)
    nor = buf[..., :3]
    nor = nor / np.maximum(np.linalg.norm(nor, axis=2), 1e-9)[..., None]
    pos = buf[..., 3:6]

    def cam_dir(x, y, t):                                   # light direction in camera space
        d = right * x + np.array([0, 0, 1.0]) * y + toward * t
        return d / np.linalg.norm(d)

    key, fill, rim = cam_dir(-.55, .65, .60), cam_dir(.85, .05, .45), cam_dir(.6, .45, -.65)
    # shadow map for the key light
    lr = np.cross([0, 0, 1.0], key)
    lr /= np.linalg.norm(lr)
    lu = np.cross(key, lr)
    centre, S, half = v.mean(axis=0), 1400, .24

    def light_px(p):
        r = p - centre
        return np.stack([(r @ lr / half + 1) * S / 2, (1 - r @ lu / half) * S / 2], axis=-1), 1 - r @ key

    lpx, ld = light_px(v)
    smap, _ = raster(lpx, ld, tris, n[:, :1], S, S)
    spx, sd = light_px(pos + nor * .0025)          # normal offset: no self-shadow speckle
    vis = np.zeros((h, w))
    rng = np.random.default_rng(1)
    for dx, dy in rng.uniform(-14, 14, (32, 2)):
        ix = np.clip((spx[..., 0] + dx).astype(int), 0, S - 1)
        iy = np.clip((spx[..., 1] + dy).astype(int), 0, S - 1)
        vis += sd <= smap[iy, ix] + .003
    vis /= 32
    # screen-space ambient occlusion
    zf = np.where(hit, zbuf, zbuf[hit].max() + .05)
    occ = np.zeros((h, w))
    ppm = f / dist
    for i in range(32):
        r = (.0025 + .014 * ((i % 8) + 1) / 8) * ppm
        t = i * 2.39996
        s = np.roll(zf, (int(round(r * np.sin(t))), int(round(r * np.cos(t)))), axis=(0, 1))
        d = zf - s
        occ += np.clip(d / .006, 0, 1) * (d < .035)
    ao = 1 - .9 * ndimage.gaussian_filter(occ / 32, SS * 1.5)

    ndl = lambda l: np.clip(nor @ l, 0, 1)
    light = (.25 + .13 * nor[..., 2]) * ao + .72 * ndl(key) * vis + .20 * ndl(fill) * ao + .22 * ndl(rim) ** 2
    hv = key + toward
    spec = np.clip(nor @ (hv / np.linalg.norm(hv)), 0, 1) ** 24 * .07 * vis
    albedo = buf[..., 6]
    col = np.array([.60, .50, .43]) * (light * albedo)[..., None] + spec[..., None]
    bg = np.linspace(.23, .13, h)[:, None, None] * np.ones((h, w, 3))
    img = np.where(hit[..., None], col, bg)
    img = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(img).resize((W, H), Image.LANCZOS)


VIEWS = (("front", 0, 0), ("three_quarter_right", -40, 0), ("three_quarter_left", 40, 0),
         ("side_right", -90, 0), ("side_left", 90, 0), ("game_camera", -25, 52))


def main():
    data, out = Path(sys.argv[1]), Path(sys.argv[2])
    (out / "renders").mkdir(parents=True, exist_ok=True)
    (out / "exports").mkdir(parents=True, exist_ok=True)
    v2 = fm.build(data)
    v1 = fm.build(data, fm.MACRO_V1, fm.FACE_V1, detail=False)
    print("v2", fm.summary(v2), v2["landmarks"])
    fm.write_obj(out / "exports" / "ethan_face_v2_clay.obj", [("Ethan_Head", v2["head"]), ("Ethan_Eyes", v2["eyes"])])
    fm.write_obj(out / "exports" / "ethan_face_v2_cage.obj", [("Ethan_Head_Cage", v2["head_cage"])])
    lm = v2["landmarks"]
    target = np.array([0, lm["eye_y"] + .065, lm["eye_z"] - .028])
    meshes = [v2["head"], v2["eyes"]]
    shots = {}
    for name, az, el in VIEWS:
        shots[name] = render(meshes, az, el, target, .36, v2["eye_centres"])
        shots[name].save(out / "renders" / f"face_v2_{name}.png")
    closeup = render(meshes, -30, 4, np.array([-.012, lm["eye_y"], lm["eye_z"] - .045]), .2, v2["eye_centres"])
    closeup.save(out / "renders" / "face_v2_detail_right.png")

    def sheet(items, cols, path):
        tw, th = 600, 733
        s = Image.new("RGB", (tw * cols, th * ((len(items) + cols - 1) // cols)), (30, 30, 30))
        for i, (label, im) in enumerate(items):
            tile = im.resize((tw, th), Image.LANCZOS)
            ImageDraw.Draw(tile).text((14, 12), label, fill=(235, 235, 235), font_size=24)
            s.paste(tile, ((i % cols) * tw, (i // cols) * th))
        s.save(path)

    sheet([("Front", shots["front"]), ("Side (right)", shots["side_right"]),
           ("3/4 (right)", shots["three_quarter_right"])], 3, out / "renders" / "sheet_v2.png")
    old = [v1["head"], v1["eyes"]]
    sheet([("Previous - front", render(old, 0, 0, target, .36, v1["eye_centres"])),
           ("Previous - 3/4", render(old, -40, 0, target, .36, v1["eye_centres"])),
           ("New - front", shots["front"]), ("New - 3/4", shots["three_quarter_right"])], 2,
          out / "renders" / "compare_v1_v2.png")


if __name__ == "__main__":
    main()
