"""Ethan Cole hair system: clump modeling + alpha hair cards.

Nothing is scattered at random. Every part is placed by design:
  * scalp base    : smooth shell that follows the skull, with a fixed hairline curve
  * top clumps    : hand-laid lanes of curved locks (LOCKS table) + one signature forelock
  * beard         : two shells that follow the jaw + shingled rows of short cards
  * moustache     : two curved clumps joined to the beard at the mouth corners
Strand detail lives in textures (strokes that follow one flow field), not in geometry.

Coordinates: X = character's left, -Y = front, Z = up. Z/Y below are relative to the eyes.
"""
import math

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

# one palette for every hair part (sRGB 0..255)
DARK = np.array((32, 22, 15), np.float32)
MID = np.array((66, 46, 31), np.float32)
LIGHT = np.array((128, 96, 66), np.float32)


def smooth(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def interp(table, x):
    xs, ys = zip(*table)
    return float(np.interp(x, xs, ys))


def catmull(points, t):
    """Catmull-Rom through a list of tuples, t in 0..1."""
    n = len(points) - 1
    i = min(int(t * n), n - 1)
    u = t * n - i
    p = [np.array(points[min(max(k, 0), n)], float) for k in (i - 1, i, i + 1, i + 2)]
    return 0.5 * (2 * p[1] + (p[2] - p[0]) * u + (2 * p[0] - 5 * p[1] + 4 * p[2] - p[3]) * u * u
                  + (3 * p[1] - p[0] - 3 * p[2] + p[3]) * u ** 3)


# hairline height (relative to eyes) by azimuth around the skull, 0 = front
HAIRLINE = [(0, .072), (15, .073), (28, .075), (40, .067), (52, .044), (62, .012), (72, -.008), (80, .006),
            (90, .026), (102, .022), (112, .006), (125, -.022), (145, -.046), (165, -.057), (180, -.058)]


class Head:
    """Surface queries on the finished face mesh (which is never modified here)."""

    def __init__(self, obj, lm):
        self.obj, self.ey, self.ez = obj, lm["eye_y"], lm["eye_z"]
        me = obj.data
        self.co = [v.co.copy() for v in me.vertices]
        self.no = [v.normal.copy() for v in me.vertices]
        self.polys = [list(p.vertices) for p in me.polygons]
        self.bvh = BVHTree.FromPolygons(self.co, self.polys)
        self.C = Vector((0, self.ey + .085, self.ez + .010))    # skull centre
        self.J = Vector((0, self.ey + .075, self.ez - .050))    # jaw centre
        group = obj.vertex_groups.get("lips")
        lips = [v.co for v in me.vertices if group and any(g.group == group.index and g.weight > .5 for g in v.groups)]
        if not lips:
            raise RuntimeError("lips vertex group is required to keep the mouth clean")
        self.lips = KDTree(len(lips))
        for i, p in enumerate(lips):
            self.lips.insert(p, i)
        self.lips.balance()

    def normal_at(self, p, face):
        total, n = 0.0, Vector()
        for i in self.polys[face]:
            w = 1.0 / (1e-5 + (self.co[i] - p).length) ** 2
            n += self.no[i] * w
            total += w
        return (n / total).normalized()

    def cast(self, centre, d):
        """Outermost surface point seen from outside along direction d."""
        reach = .25 if centre == self.C else .14
        hit, _, face, _ = self.bvh.ray_cast(centre + d * reach, -d, reach + .02)
        if hit is None:
            hit, _, face, _ = self.bvh.find_nearest(centre + d * .1)
        return hit, self.normal_at(hit, face)

    def nearest(self, p):
        hit, _, face, _ = self.bvh.find_nearest(p)
        return hit, self.normal_at(hit, face)

    # ---------- scalp ----------
    def azimuth(self, p):
        return math.degrees(math.atan2(p.x, -(p.y - self.C.y)))

    def scalp_margin(self, p):
        """Metres above the hairline (negative = bare skin)."""
        return (p.z - self.ez) - interp(HAIRLINE, abs(self.azimuth(p)))

    def scalp_weight(self, p):
        if p.z - self.ez < -.07:
            return 0.0
        return smooth(-.003, .006, self.scalp_margin(p))

    # ---------- beard ----------
    def beard_margin(self, p):
        """Metres inside the beard outline (negative = bare skin). Smooth cheek and neck lines."""
        x, Y, Z = abs(p.x), p.y - self.ey, p.z - self.ez
        front = interp([(0, -.0555), (.016, -.0565), (.026, -.063), (.040, -.0675)], x)     # moustache line
        cheek = interp([(-.012, -.0690), (.008, -.0640), (.028, -.0540), (.043, -.0390),     # one smooth cheek line
                        (.050, -.0180), (.054, .032), (.09, .032)], Y)                      # up into the sideburn
        k = smooth(.026, .046, x)
        top = front * (1 - k) + cheek * k
        bottom = interp([(-.03, -.140), (.020, -.137), (.040, -.132), (.060, -.116), (.075, -.092), (.09, -.070)], Y)
        m = min(top - Z, Z - bottom, self.lips.find(p)[2] - .0012)
        if x > .045:
            m = min(m, .080 - Y)                                  # stop before the ear
        if x > .050 and Z > -.022:
            m = min(m, (.032 - Z) * .16)                          # long soft fade into the scalp hair
        return m

    def beard_weight(self, p):
        if p.y - self.ey > .09 or p.z - self.ez > .034 or p.z - self.ez < -.145:
            return 0.0
        return smooth(-.003, .007, self.beard_margin(p))


# ---------------------------------------------------------------- textures
class Canvas:
    def __init__(self, w, h, base):
        self.w, self.h = w, h
        self.rgb = np.zeros((h, w, 3), np.float32) + base
        self.a = np.zeros((h, w), np.float32)

    def stroke(self, pts, color, alpha, width, tip=.5, wrap=False):
        pts = np.asarray(pts, np.float32)
        seg = np.hypot(*np.diff(pts, axis=0).T)
        if seg.sum() < 1:
            return
        s = np.concatenate(([0], np.cumsum(seg)))
        u = np.linspace(0, s[-1], int(s[-1] * 1.6) + 2)
        x, y, f = np.interp(u, s, pts[:, 0]), np.interp(u, s, pts[:, 1]), u / s[-1]
        fade = alpha * np.clip((1 - f) / tip, 0, 1) * np.clip(f / .08 + .4, 0, 1)
        r = width / 2
        k = int(r + 1)
        for dx in range(-k, k + 1):
            for dy in range(-k, k + 1):
                px, py = np.round(x + dx).astype(int), np.round(y + dy).astype(int)
                cover = np.clip(r + .5 - np.hypot(px - x, py - y), 0, 1) * fade
                if wrap:
                    px %= self.w
                ok = (cover > .01) & (px >= 0) & (px < self.w) & (py >= 0) & (py < self.h)
                px, py, c = px[ok], py[ok], cover[ok][:, None]
                self.rgb[py, px] = self.rgb[py, px] * (1 - c) + color * c
                self.a[py, px] = np.maximum(self.a[py, px], c[:, 0])

    def image(self, name, out, alpha=None):
        rgba = np.ones((self.h, self.w, 4), np.float32)
        rgba[..., :3] = self.rgb / 255
        rgba[..., 3] = self.a if alpha is None else alpha
        img = bpy.data.images.new(name, self.w, self.h, alpha=True)
        img.pixels.foreach_set(rgba.ravel())        # row 0 = V 0
        img.filepath_raw = str(out / "textures" / f"{name}.png")
        img.file_format = "PNG"
        img.save()
        img.pack()
        return img


def shade(rng, lift=0.0):
    t = min(max(rng.beta(2, 3) + lift, 0), 1)
    return DARK + (MID - DARK) * min(t * 2, 1) + (LIGHT - MID) * max(t * 2 - 1, 0)


def card_texture(out, rng, name, columns, count, spread):
    """Atlas of locks: strands run along V, gather slightly and end at staggered, soft tips."""
    cv = Canvas(256 * columns, 1024, DARK)
    for c in range(columns):
        x0 = 256 * c + 128
        for _ in range(count):
            off = rng.normal(0, .42) * spread
            off = min(max(off, -112), 112)
            wave, phase = rng.uniform(3, 9), c * 1.7 + rng.uniform(-.5, .5)
            end = rng.uniform(.62, .99) - .22 * (abs(off) / 112) ** 2      # rounded outline
            v = np.linspace(rng.uniform(0, .08), end, 24)
            x = x0 + off * (1 - .35 * v) + wave * np.sin(v * 5 + phase)
            cv.stroke(np.stack([x, v * 1023], 1), shade(rng), rng.uniform(.75, 1), rng.uniform(2.2, 4.2), tip=.3)
    return cv.image(name, out)


def core_texture(out, rng):
    """Opaque strand texture for the solid lock bodies; only the last part breaks up."""
    cv = Canvas(512, 1024, DARK + 6)
    for _ in range(1500):
        x, wave = rng.uniform(0, 512), rng.uniform(2, 7)
        v0 = rng.uniform(-.2, .7)
        v = np.linspace(v0, v0 + rng.uniform(.3, .8), 20)
        cv.stroke(np.stack([x + wave * np.sin(v * 6 + x * .02), v * 1023], 1), shade(rng), rng.uniform(.5, .95),
                  rng.uniform(1.5, 3.5), tip=.4, wrap=True)
    v = np.linspace(0, 1, 1024)[:, None]
    u = np.arange(512)[None, :]
    ragged = .84 + .07 * np.sin(u * .11) + .05 * np.sin(u * .047 + 2)
    alpha = np.clip((ragged - v) / .06 + .5, 0, 1).astype(np.float32)
    return cv.image("hair_lock", out, alpha)


def normal_from(out, img, name, strength):
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    height = px[..., :3].mean(2) * px[..., 3]
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.stack([-dx, -dy, np.ones_like(dx)], 2)
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = n * .5 + .5
    res = bpy.data.images.new(name, w, h, alpha=False)
    res.colorspace_settings.name = "Non-Color"
    res.pixels.foreach_set(rgba.ravel())
    res.filepath_raw = str(out / "textures" / f"{name}.png")
    res.file_format = "PNG"
    res.save()
    res.pack()
    return res


def material(name, color, normal=None, roughness=.52):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    B = N["Principled BSDF"]
    t = N.new("ShaderNodeTexImage")
    t.image = color
    t.extension = "EXTEND"
    L.new(t.outputs["Color"], B.inputs["Base Color"])
    L.new(t.outputs["Alpha"], B.inputs["Alpha"])
    B.inputs["Roughness"].default_value = roughness
    B.inputs["Specular IOR Level"].default_value = .28
    if normal:
        n = N.new("ShaderNodeTexImage")
        n.image = normal
        nm = N.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = .6
        L.new(n.outputs["Color"], nm.inputs["Color"])
        L.new(nm.outputs["Normal"], B.inputs["Normal"])
    return m


# ---------------------------------------------------------------- geometry
class Builder:
    def __init__(self):
        self.verts, self.faces, self.uvs = [], [], []

    def grid(self, rows, closed=False, keep=None):
        """rows: list of equally long lists of (point, (u, v))."""
        base, n, w = len(self.verts), len(rows), len(rows[0])
        for row in rows:
            for p, uv in row:
                self.verts.append(p)
                self.uvs.append(uv)
        for i in range(n - 1):
            for j in range(w if closed else w - 1):
                a, b = i * w + j, i * w + (j + 1) % w
                f = [base + a, base + b, base + b + w, base + a + w]
                if keep is None or keep(i, j):
                    self.faces.append(f)

    def object(self, name, mat):
        used = sorted({i for f in self.faces for i in f})
        remap = {o: n for n, o in enumerate(used)}
        me = bpy.data.meshes.new(name)
        me.from_pydata([self.verts[i] for i in used], [], [[remap[i] for i in f] for f in self.faces])
        layer = me.uv_layers.new(name="UVMap")
        loop = 0
        for f in self.faces:
            for i in f:
                layer.data[loop].uv = self.uvs[i]
                loop += 1
        for p in me.polygons:
            p.use_smooth = True
        me.materials.append(mat)
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        return obj


def tangent(f, n):
    return (f - n * f.dot(n)).normalized()


# ---------------------------------------------------------------- scalp base
class Scalp:
    """(azimuth, t) chart: t=0 slightly below the hairline, t=1 crown."""
    ROWS, COLS = 56, 192

    def __init__(self, head):
        self.h = head
        self.low = []
        for j in range(361):
            az = j - 180
            z = head.ez + interp(HAIRLINE, abs(az)) - .004
            lo, hi = -75.0, 85.0
            for _ in range(22):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if head.cast(head.C, self.dirn(az, mid))[0].z < z else (lo, mid)
            self.low.append(lo)

    @staticmethod
    def dirn(az, el):
        a, e = math.radians(az), math.radians(el)
        return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))

    def surf(self, az, t):
        e0 = np.interp(az, range(-180, 181), self.low)
        return self.h.cast(self.h.C, self.dirn(az, e0 + (89.9 - e0) * t))

    def chart(self, p):
        d = p - self.h.C
        az = math.degrees(math.atan2(d.x, -d.y))
        el = math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
        e0 = float(np.interp(az, range(-180, 181), self.low))
        return az, (el - e0) / (89.9 - e0)

    def theta(self, p):
        """Sagittal angle: 0 = top, positive = toward the forehead."""
        d = p - self.h.C
        return math.degrees(math.atan2(-d.y, d.z))

    def thickness(self, p):
        h = self.h
        Z, m = p.z - h.ez, h.scalp_margin(p)
        top = smooth(.048, .088, Z) * (1 - smooth(48, 75, abs(math.degrees(math.atan2(p.x, max(p.z - h.C.z, 1e-4))))))
        side = .0007 + .0032 * smooth(0, .055, m)                  # fade on sides and nape
        high = .0080 + .0065 * math.exp(-((self.theta(p) - 36) / 30) ** 2)
        return .0005 + ((side + (high - side) * top) - .0005) * smooth(-.002, .012, m)

    def flow(self, p, n):
        """One haircut: top swept back and across from a left-side parting; sides fall down and back."""
        h = self.h
        swept = Vector((-.38 if p.x < .034 else .12, 1.0, -.10))
        fall = Vector((0, .38, -1.0))
        k = smooth(.035, .070, p.z - h.ez)
        if p.y > h.C.y + .035:
            k *= 1 - smooth(h.C.y + .035, h.C.y + .075, p.y)
        return tangent(swept * k + fall * (1 - k), n)

    def build(self, out, rng):
        cv = Canvas(2048, 2048, DARK + 8)
        H, W = cv.h, cv.w
        # background coverage: soft hairline, faded sides
        for y in range(0, H, 8):
            for x in range(0, W, 8):
                p, _ = self.surf(x / W * 360 - 180, (y + 4) / H)
                m, Z = self.h.scalp_margin(p), p.z - self.h.ez
                sideburn = 55 < abs(self.h.azimuth(p)) < 84 and Z < .045
                dense = smooth(.0, .040, m) * .5 + .5 if Z < .04 and not sideburn else 1.0
                cv.a[y:y + 8, x:x + 8] = smooth(.000, .010, m) * dense * .97
        for _ in range(3):                                          # remove 8px blocks
            cv.a = (cv.a + np.roll(cv.a, 5, 0) + np.roll(cv.a, -5, 0) + np.roll(cv.a, 5, 1) + np.roll(cv.a, -5, 1)) / 5
        cv.a[:24] = 0                                               # np.roll wraps: clear the outer edge
        # strands: evenly spaced roots (by area), each walking along the flow field
        for ti in np.linspace(.004, .985, 190):
            count = max(int(420 * math.cos(ti * math.pi / 2 * .93)), 30)
            for k in range(count):
                az = -180 + 360 * (k + rng.uniform(-.4, .4)) / count
                p, n = self.surf(az, float(min(max(ti + rng.uniform(-.004, .004), 0), 1)))
                m = self.h.scalp_margin(p)
                if m < .0008:
                    continue
                short = 1 - smooth(.035, .065, p.z - self.h.ez)
                length = (.020 - .014 * short) * rng.uniform(.8, 1.2)
                pts, q = [], p
                for _ in range(7):
                    a, t = self.chart(q)
                    if pts and abs(a / 360 * W + W / 2 - pts[-1][0]) > W / 2:
                        a += 360 if a < 0 else -360
                    pts.append((a / 360 * W + W / 2, t * H))
                    q, n = self.h.nearest(q + self.flow(q, n) * length / 6)
                cv.stroke(pts, shade(rng, .06 * math.sin(az * .09 + ti * 17)), min(.35 + m * 45, .95),
                          rng.uniform(1.6, 2.8), tip=.45, wrap=True)
        tex = cv.image("hair_scalp", out)
        mat = material("Ethan_ScalpHair", tex, normal_from(out, tex, "hair_scalp_normal", 3.0), .6)
        b = Builder()
        rows, margins = [], []
        for i in range(self.ROWS + 1):
            t = (i / self.ROWS) ** 1.25
            row, mr = [], []
            for j in range(self.COLS + 1):
                az = -180 + 360 * j / self.COLS
                p, n = self.surf(az, t)
                row.append((p + n * self.thickness(p), (j / self.COLS, t)))
            rows.append(row)
        b.grid(rows)
        return b.object("Ethan_Hair_Base", mat)


# ---------------------------------------------------------------- locks
# Each lock: (width m, [(theta, phi, lift m), ...]) on the top of the skull.
# theta = front(+)/back(-) angle, phi = toward character's left(+). Lift is measured from the skin.
def lock_table():
    locks = []
    # main sweep: lanes from the parting toward his right, three overlapping courses
    lanes = [(-44, .60), (-31, .80), (-18, .93), (-5, 1.0), (8, 1.0), (20, .90)]
    for i, (phi, k) in enumerate(lanes):
        front = 52 if abs(phi) < 25 else 46
        shift = (i % 2) * 4
        locks.append((.020, [(front, phi + 5, .009), (front - 9, phi + 1, .013 + .012 * k), (26 - shift, phi - 6, .012 + .010 * k),
                             (8 - shift, phi - 11, .011 + .002 * k)]))
        locks.append((.022, [(31 - shift, phi + 9, .010), (14 - shift, phi + 2, .013 + .007 * k), (-8, phi - 4, .014),
                             (-27 - shift, phi - 9, .007)]))
        locks.append((.022, [(5 - shift, phi + 4, .008), (-18, phi, .013), (-38 - shift, phi - 4, .010),
                             (-58 - shift, phi - 6, .004)]))
    # short side of the parting
    for phi, k in ((38, 1.0), (50, .6)):
        locks.append((.014, [(44, phi - 4, .006), (26, phi - 1, .006 + .006 * k), (4, phi + 3, .007), (-14, phi + 6, .004)]))
        locks.append((.015, [(12, phi - 4, .006), (-10, phi - 1, .009), (-34, phi + 1, .006), (-52, phi + 2, .003)]))
    # short flat course where the top meets the sides
    for sgn in (-1, 1):
        for th0, l in ((40, .004), (18, .0045), (-6, .0045), (-28, .004)):
            locks.append((.0115, [(th0, sgn * 54, l * .8), (th0 - 14, sgn * 56, l * .8), (th0 - 30, sgn * 57, .0015)]))
    # back of the crown, lying flat
    for phi in (-36, -18, 0, 18, 34):
        locks.append((.019, [(-34, phi, .006), (-52, phi - 2, .009), (-70, phi - 3, .005), (-84, phi - 3, .002)]))
    # signature forelock: lifts from the parting, sweeps across and drops onto the forehead
    locks.append((.017, [(50, 17, .009), (58, 9, .027), (62, -4, .029), (66, -15, .019), (72, -22, .008)]))
    locks.append((.010, [(50, 13, .009), (57, 3, .022), (59, -12, .022), (61, -25, .012)]))
    return locks


def lock_point(scalp, ctrl, t, phase, amount=1.0):
    th, ph, lift = catmull(ctrl, t)
    wave = math.sin(t * math.pi * 2.3 + phase) * math.sin(t * math.pi) * amount
    ph += 2.4 * wave
    lift += .0016 * wave
    a, b = math.radians(th), math.radians(ph)
    d = Vector((math.sin(b), -math.cos(b) * math.sin(a), math.cos(b) * math.cos(a)))
    p, n = scalp.h.cast(scalp.h.C, d)
    root = scalp.thickness(p) - .0004                     # every lock grows out of the base, never above it
    k = smooth(0, .24, t)
    return p + n * float(root * (1 - k) + lift * k), n


def lock_frames(scalp, ctrl, phase, steps, amount):
    pts = [lock_point(scalp, ctrl, i / steps, phase, amount) for i in range(steps + 1)]
    frames = []
    for i, (p, n) in enumerate(pts):
        d = (pts[min(i + 1, steps)][0] - pts[max(i - 1, 0)][0]).normalized()
        side = d.cross(n).normalized()
        frames.append((p, side, side.cross(d).normalized()))
    return frames


def build_locks(scalp, out, rng, core_mat, card_mat):
    core, cards = Builder(), Builder()
    for index, (width, ctrl) in enumerate(lock_table()):
        phase = index * 2.4
        amount = 0.0 if width < .013 else 1.0
        frames = lock_frames(scalp, ctrl, phase, 22, amount)
        width *= 1 + .14 * math.sin(index * 1.9)
        u0 = (index * .29) % 1 * .5
        for part, (shift, scale, rise, reach) in enumerate(((0.0, .60, 0.0, 1.0), (-.52, .36, -.0006, .88 + .08 * math.sin(index)),
                                                           (.50, .32, .0008, .80 + .10 * math.cos(index)))):
            rows = []
            for i, (p, side, up) in enumerate(frames[:int(round(22 * reach)) + 1]):
                t = i / 22
                f = t / reach
                w = width / 2 * scale * interp([(0, .50), (.28, 1.0), (.62, .80), (1, .14)], f)
                th = w * .40
                c = p + side * (shift * width / 2 * (.35 + .85 * f)) + up * (rise + .0012 * math.sin(f * 6 + index + part) * f)
                ring = []
                for j in range(11):
                    q = 2 * math.pi * j / 10
                    ridge = 1 + .18 * math.sin(q * 5 + index + part) * abs(math.cos(q * .5 + index))
                    ring.append((c + side * (math.cos(q) * w * ridge) + up * (math.sin(q) * th * ridge),
                                 (u0 + part * .17 + .42 * j / 10, f * .97)))
                rows.append(ring)
            core.grid(rows)
        # soft cards riding on the lock: fine detail and a broken silhouette
        for k, (off, raise_, long) in enumerate(((-.95, .20, .98), (-.55, .80, 1.05), (-.15, 1.15, 1.10), (.20, .95, .96),
                                                (.55, .90, 1.08), (.92, .25, 1.02), (-.30, 1.70, 1.14), (.38, 1.50, .92))):
            col = (index + k) % 4
            strip = []
            for i, (p, side, up) in enumerate(frames):
                t = i / 22
                w = width * (.23 if k < 6 else .13) * interp([(0, .55), (.35, 1.0), (1, .60)], t)
                c = p + side * (off * width / 2 * (.55 + .55 * t)) + up * (width * .14 * raise_ * min(1.0, .15 + 3.5 * t))
                c += side * (.0013 * math.sin(t * 7 + k * 2.3 + index) * t)
                if long > 1 and t > .7:
                    d = (frames[-1][0] - frames[-3][0]).normalized()
                    c += d * (long - 1) * .16 * (t - .7)
                row = []
                for j in range(5):
                    a_ = j / 4 * 2 - 1
                    row.append((c + side * (a_ * w) - up * (a_ * a_ * w * .35), ((col + j / 4) / 4, t * min(1.0, 1 / long ** .0))))
                strip.append(row)
            cards.grid(strip)
    return [core.object("Ethan_Hair_Locks", core_mat), cards.object("Ethan_Hair_Cards", card_mat)]


# ---------------------------------------------------------------- beard and moustache
class Beard:
    def __init__(self, head):
        self.h = head

    def dirn(self, yaw, pitch):
        a, e = math.radians(yaw), math.radians(pitch)
        return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))

    def chart(self, p):
        d = p - self.h.J
        return (math.degrees(math.atan2(d.x, -d.y)), math.degrees(math.atan2(d.z, math.hypot(d.x, d.y))))

    def uv(self, yaw, pitch):
        return ((yaw + 110) / 220, (pitch + 80) / 120)

    def thickness(self, p):
        h = self.h
        x, Y, Z = abs(p.x), p.y - h.ey, p.z - h.ez
        t = interp([(-.125, .0052), (-.105, .0062), (-.085, .0045), (-.065, .0028), (-.040, .0018), (.01, .0012)], Z)
        t += .0032 * math.exp(-(x / .028) ** 2 - ((Z + .108) / .020) ** 2) * smooth(.05, .01, Y)   # fuller chin
        if Z > -.070 and x < .030 and Y < .03:
            t = .0030                                                                       # under the moustache
        return t * (.18 + .82 * smooth(0, .011, h.beard_margin(p)))

    def flow(self, p, n):
        x, Z = p.x, p.z - self.h.ez
        down = Vector((x * 5.5, -.15, -1.0))
        if Z > -.082 and abs(x) < .036 and p.y - self.h.ey < .035:
            k = smooth(-.082, -.066, Z)
            down = down.lerp(Vector((math.copysign(1, x), .15, -.55)), k)
        return tangent(down, n)

    def shell(self, name, mat, scale, lift):
        b = Builder()
        COLS, ROWS = 150, 110
        rows, margin = [], []
        for i in range(ROWS + 1):
            pitch = -80 + 120 * i / ROWS
            row, mr = [], []
            for j in range(COLS + 1):
                yaw = -110 + 220 * j / COLS
                p, n = self.h.cast(self.h.J, self.dirn(yaw, pitch))
                row.append((p + n * (self.thickness(p) * scale + lift), self.uv(yaw, pitch)))
                mr.append(self.h.beard_margin(p))
            rows.append(row)
            margin.append(mr)
        b.grid(rows, keep=lambda i, j: max(margin[i][j], margin[i][j + 1], margin[i + 1][j], margin[i + 1][j + 1]) > -.002 and min(margin[i][j], margin[i][j + 1], margin[i + 1][j], margin[i + 1][j + 1]) > -.02)
        return b.object(name, mat)

    def texture(self, out, rng, name, strands, length, base_alpha, width):
        cv = Canvas(2048, 1536, DARK + 10)
        W, H = cv.w, cv.h
        coarse = np.zeros((H // 8, W // 8), np.float32)
        for y in range(H // 8):
            for x in range(W // 8):
                p, _ = self.h.cast(self.h.J, self.dirn((x + .5) / (W // 8) * 220 - 110, (y + .5) / (H // 8) * 120 - 80))
                coarse[y, x] = self.h.beard_margin(p)
        yy, xx = (np.arange(H) + .5) / 8 - .5, (np.arange(W) + .5) / 8 - .5
        m = np.stack([np.interp(xx, np.arange(W // 8), r) for r in coarse])
        m = np.stack([np.interp(yy, np.arange(H // 8), c) for c in m.T], 1)
        t = np.clip((m - .0005) / .0075, 0, 1)
        cv.a[:] = base_alpha * t * t * (3 - 2 * t)
        # roots on an even jittered grid over the surface
        step = math.sqrt(200.0 * 110.0 / strands)
        for pitch0 in np.arange(-79, 38, step):
            for yaw0 in np.arange(-100, 100, step):
                yaw, pitch = yaw0 + rng.uniform(-.4, .4) * step, pitch0 + rng.uniform(-.4, .4) * step
                p, n = self.h.cast(self.h.J, self.dirn(yaw, pitch))
                mm = self.h.beard_margin(p)
                if mm < .0004:
                    continue
                ln = length * rng.uniform(.75, 1.25) * (.5 + .5 * smooth(0, .012, mm))
                pts, q = [], p
                for k in range(5):
                    a, e = self.chart(q)
                    u, v = self.uv(a, e)
                    pts.append((u * W, v * H))
                    curl = n.cross(self.flow(q, n)) * .35 * math.sin(k * 1.3 + yaw)
                    q, n = self.h.nearest(q + (self.flow(q, n) + curl).normalized() * ln / 4)
                cv.stroke(pts, shade(rng, .04), min(.45 + mm * 80, 1.0), rng.uniform(*width), tip=.5)
        return cv.image(name, out)

    def cards(self, mat):
        """Short locks in shingled rows: every course covers the roots of the one below."""
        b = Builder()
        index = 0
        for row, pitch in enumerate(np.arange(-74, 22, 5.2)):
            step = 6.4
            for yaw in np.arange(-96 + (row % 2) * step / 2, 97, step):
                p, n = self.h.cast(self.h.J, self.dirn(yaw + 1.8 * math.sin(index * 2.9), float(pitch) + 1.7 * math.sin(index * 4.3)))
                m = self.h.beard_margin(p)
                if m < .0045:
                    continue
                index += 1
                length = interp([(-.12, .0135), (-.09, .012), (-.06, .0085), (0, .007)], p.z - self.h.ez)
                length *= .9 + .2 * math.sin(index * 2.1)
                self.tuft(b, p, n, length, .0085, index, self.flow)
        return b.object("Ethan_Beard_Cards", mat)

    def tuft(self, b, p, n, length, width, index, flow):
        strip, q = [], p
        col = index % 4
        for s in range(5):
            t = s / 4
            f = flow(q, n)
            side = f.cross(n).normalized()
            turn = math.sin(index * 1.7) * .34
            f = (f + side * turn).normalized()
            off = self.thickness(q) * (.62 + .50 * math.sin(t * math.pi * .75))
            w = width / 2 * interp([(0, .7), (.4, 1.0), (1, .6)], t)
            strip.append([(q + n * (off + .0004 - (j - 1) ** 2 * .0006) + side * ((j - 1) * w),
                           ((col + j / 2) / 4, t)) for j in range(3)])
            q, n = self.h.nearest(q + f * length / 4)
        b.grid(strip)

    def moustache(self, core_mat, card_mat):
        core, cards = Builder(), Builder()
        for s in (-1, 1):
            anchor = [(-.0022, -.0619), (.012, -.0615), (.022, -.0660), (.029, -.0740), (.032, -.0840)]
            path = []
            for i in range(21):
                x, Z = catmull(anchor, i / 20)
                hit = self.h.cast(Vector((s * x * .5, self.h.J.y, self.h.ez + Z)),
                                  Vector((s * x * .5, self.h.ey - self.h.J.y, 0)).normalized())
                p, n = self.h.cast(self.h.J, (hit[0] - self.h.J).normalized())
                path.append((p, n))
            rows = []
            for i, (p, n) in enumerate(path):
                t = i / 20
                d = (path[min(i + 1, 20)][0] - path[max(i - 1, 0)][0]).normalized()
                side = tangent(d.cross(n), n)
                w = .0046 * interp([(0, .75), (.3, 1.0), (.7, .80), (1, .35)], t)
                c = p + n * (self.thickness(p) * .7 + .0004)
                rows.append([(c + side * (math.cos(a) * w) + n * (math.sin(a) * w * .22), (j / 10, t * .9))
                             for j in range(11) for a in [2 * math.pi * j / 10]])
            core.grid(rows)
            for k in range(52):                                 # combed outward and down over the clump
                i = int(k * .33)
                p, n = path[i]
                q = p + Vector((0, 0, (.0034, .0018, .0004, -.0012, -.0024)[k % 5]))
                q, n = self.h.nearest(q)
                nxt = path[min(i + 4, 20)][0]

                def comb(point, normal, target=(nxt - p)):
                    return tangent(target.normalized() + Vector((0, 0, -.35 - .25 * math.sin(k * 3.7))), normal)
                self.tuft(cards, q, n, .0095 + .002 * math.sin(k * 2.1), .0042, k, comb)
        return [core.object("Ethan_Moustache", core_mat), cards.object("Ethan_Moustache_Cards", card_mat)]


# ---------------------------------------------------------------- brows (our own, no preset)
# (|x|, height above the eyes, half width): straight, low and thick, thinning at the tail
BROW = [(.0095, .0150, .0036), (.017, .0165, .0046), (.028, .0180, .0045), (.040, .0192, .0037),
        (.048, .0180, .0025), (.056, .0148, .0007)]


def build_brows(head, out, rng):
    W, H = 1024, 256
    cv = Canvas(W, H, DARK * .8)
    uu, vv = np.linspace(0, 1, W)[None, :], np.linspace(0, 1, H)[:, None]
    core = np.clip(1 - np.abs(vv - .5) / .36, 0, 1) * np.clip(uu / .10, 0, 1) * np.clip((1 - uu) / .25, 0, 1)
    cv.a = (.54 * np.clip(core * 1.8, 0, 1)).astype(np.float32)     # solid body under the single hairs
    for k in range(2400):
        u = rng.uniform(.0, .96)
        v = .5 + max(min(rng.normal(0, .19), .46), -.46)
        angle = interp([(0, 1.15), (.18, .55), (.45, .16), (1, -.18)], u) - (v - .5) * .55   # up, then along, then down
        ln = rng.uniform(50, 105)
        x, y = u * W, v * H
        pts = [(x, y), (x + math.cos(angle) * ln * .5, y + math.sin(angle) * ln * .42),
               (x + math.cos(angle * .7) * ln, y + math.sin(angle * .7) * ln * .70)]
        edge = smooth(0, .22, v) * smooth(0, .22, 1 - v) * smooth(-.04, .12, u) * smooth(0, .12, 1 - u)
        cv.stroke(pts, shade(rng, -.22), min(.45 + edge, 1) * rng.uniform(.8, 1), rng.uniform(2.2, 3.8), tip=.45)
    mat = material("Ethan_brow_hair", cv.image("brow_hair", out), None, .6)
    b = Builder()
    for s in (-1, 1):
        rows = []
        for i in range(33):
            u = i / 32
            x, z, half = catmull(BROW, u)
            row = []
            for j in range(9):
                v = j / 8
                origin = Vector((s * x, head.ey - .10, head.ez + z + (v - .5) * 2 * half * 1.25))
                hit, _, face, _ = head.bvh.ray_cast(origin, Vector((0, 1, 0)), .2)
                if hit is None:
                    hit, _, face, _ = head.bvh.find_nearest(origin)
                row.append((hit + head.normal_at(hit, face) * .0006, (u, v)))
            rows.append(row)
        b.grid(rows)
    return b.object("Ethan_Brows", mat)


# ---------------------------------------------------------------- entry point
def tint_asset(obj, out, name, gain):
    """Lashes keep their licensed shape; colour and density join the hair palette."""
    bsdf = obj.data.materials[0].node_tree.nodes["Principled BSDF"]
    src = bsdf.inputs["Base Color"].links[0].from_node.image
    w, h = src.size
    px = np.empty(w * h * 4, np.float32)
    src.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    lum = px[..., :3].mean(2, keepdims=True)
    cv = Canvas(w, h, 0)
    cv.rgb = DARK * .85 + (MID - DARK) * np.clip(lum * 1.6, 0, 1)
    cv.a = np.clip(px[..., 3] * gain, 0, 1)
    obj.data.materials.clear()
    obj.data.materials.append(material("Ethan_" + name, cv.image(name, out), None, .6))


def build(head_obj, lm, out, lashes=None):
    (out / "textures").mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(34)          # texture grain only; geometry is fully designed
    head = Head(head_obj, lm)

    scalp = Scalp(head)
    parts = [scalp.build(out, rng)]
    lock_tex = core_texture(out, rng)
    card_tex = card_texture(out, rng, "hair_cards", 4, 62, 104)
    core_mat = material("Ethan_HairLock", lock_tex, normal_from(out, lock_tex, "hair_lock_normal", 7.0), .62)
    card_mat = material("Ethan_HairCard", card_tex, None, .60)
    parts += build_locks(scalp, out, rng, core_mat, card_mat)

    beard = Beard(head)
    under = material("Ethan_BeardBase", beard.texture(out, rng, "beard_base", 9000, .0060, .93, (2.0, 3.2)), None, .65)
    over = material("Ethan_BeardOuter", beard.texture(out, rng, "beard_outer", 2600, .0085, 0.0, (2.0, 3.0)), None, .58)
    tuft_tex = card_texture(out, rng, "beard_cards", 4, 48, 96)
    tuft_mat = material("Ethan_BeardCard", tuft_tex, None, .58)
    parts.append(beard.shell("Ethan_Beard_Base", under, .55, .0003))
    parts.append(beard.shell("Ethan_Beard_Outer", over, 1.0, .0006))
    parts.append(beard.cards(tuft_mat))
    stache_tex = card_texture(out, rng, "moustache_body", 1, 420, 112)
    parts += beard.moustache(material("Ethan_Moustache", stache_tex, None, .62), tuft_mat)
    if lashes:
        tint_asset(lashes, out, "lash_hair", .80)                  # short, discreet lashes
    parts.append(build_brows(head, out, rng))
    return head, parts
