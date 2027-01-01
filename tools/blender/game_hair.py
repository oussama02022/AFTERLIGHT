"""Game-ready hair for three detail levels, regenerated from the approved design (hair.py).

Same hairline, lock table and beard outline; only the tessellation changes. All hair textures
are packed into one atlas. Two materials: "solid" (alpha test) for locks and cards, "soft"
(alpha blend) for the layers that hug the skin.
"""
import math

import bpy
import numpy as np
from mathutils import Vector

import hair

SIZE = 2048
RECTS = {  # x, y, w, h in atlas pixels (V up)
    "hair_scalp": (0, 1024, 1024, 1024), "beard_base": (1024, 1280, 1024, 768), "beard_outer": (1024, 512, 1024, 768),
    "hair_cards": (0, 512, 1024, 512), "beard_cards": (0, 0, 512, 512), "hair_lock": (512, 0, 256, 512),
    "moustache_body": (768, 0, 256, 512), "brow_hair": (1024, 256, 512, 128), "lash_hair": (1024, 0, 256, 256),
}

LEVELS = {
    0: dict(wide=1.0, tip=.14, cap=(30, 72), locks=10, sides=6, side_sides=4, companions=True, cards=4, card_cols=3, card_steps=10,
            beard=(48, 60), layers=2, tuft_every=1, tuft_steps=2, stache=(6, 10), stache_tufts=26, brow=(12, 3)),
    1: dict(wide=1.15, tip=.30, cap=(18, 40), locks=6, sides=4, side_sides=4, companions=False, cards=2, card_cols=2, card_steps=6,
            beard=(28, 36), layers=1, tuft_every=2, tuft_steps=1, stache=(4, 6), stache_tufts=0, brow=(6, 1)),
    2: dict(wide=1.40, tip=.48, cap=(11, 28), locks=4, sides=3, side_sides=3, companions=False, cards=0, card_cols=2, card_steps=4,
            beard=(17, 24), layers=1, tuft_every=0, tuft_steps=1, stache=(3, 4), stache_tufts=0, brow=(4, 1)),
}


def pixels(img):
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(h, w, 4)


def build_atlas(path):
    atlas = np.zeros((SIZE, SIZE, 4), np.float32)
    atlas[..., :3] = hair.DARK / 255
    for name, (x, y, w, h) in RECTS.items():
        img = bpy.data.images[name].copy()
        img.scale(w, h)
        px = pixels(img)
        if name == "hair_cards":
            # fewer cards per lock at game detail: each column borrows strands from its neighbour
            other = np.roll(px, w // 4 + 9, axis=1)
            keep = px[..., 3:4]
            edge = np.clip(1 - np.abs((np.arange(w) % (w // 4)) / (w // 4) - .5) * 2.1, 0, 1)[None, :]
            px[..., :3] = px[..., :3] * keep + other[..., :3] * (1 - keep)
            px[..., 3] = np.maximum(px[..., 3], other[..., 3] * np.clip(edge * 2, 0, 1))
        atlas[y:y + h, x:x + w] = px
        bpy.data.images.remove(img)
    # 5-bit colour and 4-bit alpha: invisible on hair, roughly halves the PNG
    atlas[..., :3] = np.round(atlas[..., :3] * 31) / 31
    atlas[..., 3] = np.round(atlas[..., 3] * 15) / 15
    res = bpy.data.images.new("hair_atlas", SIZE, SIZE, alpha=True)
    res.pixels.foreach_set(atlas.ravel())
    res.filepath_raw = str(path)
    res.file_format = "PNG"
    res.save()
    res.pack()
    return res


def material(name, atlas, cutoff=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    B = N["Principled BSDF"]
    t = N.new("ShaderNodeTexImage")
    t.image = atlas
    L.new(t.outputs["Color"], B.inputs["Base Color"])
    if cutoff is None:
        L.new(t.outputs["Alpha"], B.inputs["Alpha"])
        m.surface_render_method = "BLENDED"
    else:
        cut = N.new("ShaderNodeMath")
        cut.operation = "GREATER_THAN"
        cut.inputs[1].default_value = cutoff
        L.new(t.outputs["Alpha"], cut.inputs[0])
        L.new(cut.outputs[0], B.inputs["Alpha"])
        m.surface_render_method = "DITHERED"
    B.inputs["Roughness"].default_value = .58
    B.inputs["Specular IOR Level"].default_value = .28
    m.use_backface_culling = False
    return m


class Parts:
    """Collects triangles of every hair piece with atlas UVs and a binding rule."""

    def __init__(self):
        self.verts, self.uvs, self.faces, self.soft, self.rigid = [], [], [], [], []

    def add(self, builder, texture, soft=False, rigid=False, shift=0.0):
        x, y, w, h = RECTS[texture]
        base = len(self.verts)
        for p, (u, v) in zip(builder.verts, builder.uvs):
            u, v = min(max(u, 0), 1), min(max(v, 0), 1)
            self.verts.append(p)
            self.uvs.append(((x + 2 + u * (w - 4)) / SIZE, (y + 2 + v * (h - 4)) / SIZE))
            self.rigid.append(rigid)
        for f in builder.faces:
            self.faces.append([base + i for i in f])
            self.soft.append(soft)


def thin(n, keep):
    """keep+1 indices spread over 0..n."""
    return [round(i * n / keep) for i in range(keep + 1)]


def scalp_cap(scalp, parts, rows, cols):
    b = hair.Builder()
    grid = []
    for i in range(rows + 1):
        t = (i / rows) ** 1.15
        row = []
        for j in range(cols + 1):
            az = -180 + 360 * j / cols
            p, n = scalp.surf(az, t)
            row.append((p + n * (scalp.thickness(p) + .0002), (j / cols, t)))
        grid.append(row)
    b.grid(grid)
    parts.add(b, "hair_scalp", soft=True)


def locks(scalp, parts, cfg):
    core, cards = hair.Builder(), hair.Builder()
    steps = cfg["locks"]
    for index, (width, ctrl) in enumerate(hair.lock_table()):
        phase = index * 2.4
        amount = 0.0 if width < .013 else 1.0
        frames = hair.lock_frames(scalp, ctrl, phase, steps, amount)
        width *= 1 + .14 * math.sin(index * 1.9)
        u0 = (index * .29) % 1 * .5
        pieces = [(0.0, .60 if cfg["companions"] else 1.0, 0.0, 1.0, cfg["sides"])]
        if cfg["companions"]:
            pieces += [(-.52, .36, -.0006, .88, cfg["side_sides"]), (.50, .32, .0008, .80, cfg["side_sides"])]
        for part, (shift, scale, rise, reach, sides) in enumerate(pieces):
            last = max(int(round(steps * reach)), 2)
            rows = []
            for i, (p, side, up) in enumerate(frames[:last + 1]):
                f = i / last
                w = width / 2 * scale * hair.interp([(0, .50), (.28, 1.0), (.62, .80), (1, cfg["tip"])], f) * cfg["wide"]
                c = p + side * (shift * width / 2 * (.35 + .85 * f)) + up * rise
                ring = []
                for j in range(sides + 1):
                    q = 2 * math.pi * j / sides + math.pi / 2
                    ring.append((c + side * (math.cos(q) * w * 1.04) + up * (math.sin(q) * w * .42 / cfg["wide"]),
                                 (u0 + part * .17 + .42 * j / sides, i / steps * .97)))
                rows.append(ring)
            core.grid(rows)
        layout = {4: ((-.80, .45, 1.04), (-.25, 1.15, 1.10), (.30, 1.00, .98), (.82, .40, 1.05)),
                  2: ((-.55, .8, 1.05), (.55, .8, 1.02)), 0: ()}[cfg["cards"]]
        for k, (off, raise_, long) in enumerate(layout):
            col = (index + k) % 4
            strip = []
            for i, (p, side, up) in enumerate(frames):
                t = i / steps
                w = width * (.34 if cfg["cards"] == 4 else .46) * hair.interp([(0, .55), (.35, 1.0), (1, .60)], t)
                c = p + side * (off * width / 2 * (.55 + .55 * t)) + up * (width * .14 * raise_ * min(1.0, .15 + 3.5 * t))
                if long > 1 and t > .7:
                    c += (frames[-1][0] - frames[-3][0]).normalized() * (long - 1) * .16 * (t - .7)
                n = cfg["card_cols"]
                row = []
                for j in range(n):
                    a = j / (n - 1) * 2 - 1
                    row.append((c + side * (a * w) - up * ((a * a - .5) * w * .30 if n > 2 else 0), ((col + j / (n - 1)) / 4, t)))
                strip.append(row)
            cards.grid(strip)
    parts.add(core, "hair_lock", rigid=True)
    if cards.faces:
        parts.add(cards, "hair_cards", rigid=True)


class GameBeard(hair.Beard):
    def coarse_shell(self, parts, texture, scale, lift, rows, cols):
        b = hair.Builder()
        grid, margin = [], []
        for i in range(rows + 1):
            pitch = -80 + 120 * i / rows
            row, mr = [], []
            for j in range(cols + 1):
                yaw = -110 + 220 * j / cols
                p, n = self.h.cast(self.h.J, self.dirn(yaw, pitch))
                row.append((p + n * (self.thickness(p) * scale + lift), self.uv(yaw, pitch)))
                mr.append(self.h.beard_margin(p))
            grid.append(row)
            margin.append(mr)

        def keep(i, j):
            m = (margin[i][j], margin[i][j + 1], margin[i + 1][j], margin[i + 1][j + 1])
            return max(m) > -.002 and min(m) > -.03
        b.grid(grid, keep=keep)
        parts.add(b, texture, soft=True)

    def coarse_tufts(self, parts, every, steps):
        b = hair.Builder()
        index = 0
        for row, pitch in enumerate(np.arange(-74, 22, 5.2)):
            step = 6.4
            for yaw in np.arange(-96 + (row % 2) * step / 2, 97, step):
                p, n = self.h.cast(self.h.J, self.dirn(yaw + 1.8 * math.sin(index * 2.9), float(pitch) + 1.7 * math.sin(index * 4.3)))
                if self.h.beard_margin(p) < .0045:
                    continue
                index += 1
                if index % every:
                    continue
                length = hair.interp([(-.12, .0135), (-.09, .012), (-.06, .0085), (0, .007)], p.z - self.h.ez)
                length *= (.9 + .2 * math.sin(index * 2.1)) * (1.0 if every == 1 else 1.25)
                self.strip(b, p, n, length, .0085 * (1.0 if every == 1 else 1.45), index, self.flow, steps)
        parts.add(b, "beard_cards")

    def strip(self, b, p, n, length, width, index, flow, steps):
        rows, q = [], p
        col = index % 4
        for s in range(steps + 1):
            t = s / steps
            f = flow(q, n)
            side = f.cross(n).normalized()
            f = (f + side * math.sin(index * 1.7) * .34).normalized()
            off = self.thickness(q) * (.62 + .50 * math.sin(t * math.pi * .75))
            w = width / 2 * hair.interp([(0, .7), (.4, 1.0), (1, .6)], t)
            cols = 3 if steps > 1 else 2
            rows.append([(q + n * (off + .0005) + side * ((j / (cols - 1) * 2 - 1) * w), ((col + j / (cols - 1)) / 4, t))
                         for j in range(cols)])
            q, n = self.h.nearest(q + f * length / steps)
        b.grid(rows)

    def coarse_moustache(self, parts, sides, steps, tufts):
        core, cards = hair.Builder(), hair.Builder()
        for s in (-1, 1):
            anchor = [(-.0022, -.0619), (.012, -.0615), (.022, -.0660), (.029, -.0740), (.032, -.0840)]
            path = []
            for i in range(steps + 1):
                x, Z = hair.catmull(anchor, i / steps)
                hit = self.h.cast(Vector((s * x * .5, self.h.J.y, self.h.ez + Z)),
                                  Vector((s * x * .5, self.h.ey - self.h.J.y, 0)).normalized())
                path.append(self.h.cast(self.h.J, (hit[0] - self.h.J).normalized()))
            rows = []
            for i, (p, n) in enumerate(path):
                t = i / steps
                d = (path[min(i + 1, steps)][0] - path[max(i - 1, 0)][0]).normalized()
                side = hair.tangent(d.cross(n), n)
                w = .0050 * hair.interp([(0, .75), (.3, 1.0), (.7, .80), (1, .35)], t)
                c = p + n * (self.thickness(p) * .7 + .0007)
                rows.append([(c + side * (math.cos(a) * w) + n * (math.sin(a) * w * .26), (j / sides, t * .9))
                             for j in range(sides + 1) for a in [2 * math.pi * j / sides]])
            core.grid(rows)
            for k in range(tufts):
                i = int(k * (steps * .85) / tufts)
                p, n = path[i]
                q, n = self.h.nearest(p + Vector((0, 0, (.0034, .0018, .0004, -.0012, -.0024)[k % 5])))
                target = path[min(i + max(steps // 4, 1), steps)][0] - p

                def comb(point, normal, target=target, k=k):
                    return hair.tangent(target.normalized() + Vector((0, 0, -.35 - .25 * math.sin(k * 3.7))), normal)
                self.strip(cards, q, n, .0095 + .002 * math.sin(k * 2.1), .0046, k, comb, 2)
        parts.add(core, "moustache_body")
        if cards.faces:
            parts.add(cards, "beard_cards")


def brows(head, parts, cols, across):
    b = hair.Builder()
    for s in (-1, 1):
        rows = []
        for i in range(cols + 1):
            u = i / cols
            x, z, half = hair.catmull(hair.BROW, u)
            row = []
            for j in range(across + 1):
                v = j / across
                origin = Vector((s * x, head.ey - .10, head.ez + z + (v - .5) * 2 * half * 1.25))
                hit, _, face, _ = head.bvh.ray_cast(origin, Vector((0, 1, 0)), .2)
                if hit is None:
                    hit, _, face, _ = head.bvh.find_nearest(origin)
                row.append((hit + head.normal_at(hit, face) * .0008, (u, v)))
            rows.append(row)
        b.grid(rows)
    parts.add(b, "brow_hair", soft=True)


def build(head, lashes, level):
    cfg, parts = LEVELS[level], Parts()
    scalp, beard = hair.Scalp(head), GameBeard(head)
    scalp_cap(scalp, parts, *cfg["cap"])
    locks(scalp, parts, cfg)
    rows, cols = cfg["beard"]
    beard.coarse_shell(parts, "beard_base", .55 if cfg["layers"] == 2 else .85, .0006, rows, cols)
    if cfg["layers"] == 2:
        beard.coarse_shell(parts, "beard_outer", 1.0, .0010, rows, cols)
    if cfg["tuft_every"]:
        beard.coarse_tufts(parts, cfg["tuft_every"], cfg["tuft_steps"])
    beard.coarse_moustache(parts, *cfg["stache"], cfg["stache_tufts"])
    brows(head, parts, *cfg["brow"])
    if level == 0:  # lashes are invisible beyond close range
        b = hair.Builder()
        me = lashes.data
        uv = me.uv_layers[0].data
        for poly in me.polygons:
            base = len(b.verts)
            for li in poly.loop_indices:
                b.verts.append(me.vertices[me.loops[li].vertex_index].co.copy())
                b.uvs.append(tuple(uv[li].uv))
            b.faces.append(list(range(base, len(b.verts))))
        parts.add(b, "lash_hair", soft=True)
    return parts
