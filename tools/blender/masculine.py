"""Ethan's masculine sculpt: hand-placed smooth displacement fields (metres), no preset targets.

One field moves the skin, lids, lashes together, so nothing separates. Eyeballs are not moved.
X = character's left, -Y = front, Z = up.
"""
import math

from mathutils import Vector


def g(p, c, r):
    return math.exp(-sum(((p[i] - c[i]) / r[i]) ** 2 for i in range(3)))


def step(a, b, x):
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3 - 2 * t)


def field(p, lm):
    ex, ey, ez, mz, cz = (lm[k] for k in ("ex", "eye_y", "eye_z", "mouth_z", "chin_z"))
    d = Vector((0, 0, 0))
    front = ey - .012
    d.y -= .0022 * g(p, (0, front - .004, ez + .019), (.013, .025, .010))              # glabella
    for s in (-1, 1):
        d.y -= .0036 * g(p, (s * ex, front, ez + .018), (.024, .028, .0085))            # heavier brow ridge
        d.z -= .0022 * g(p, (s * (ex + .014), front, ez + .016), (.018, .030, .010))    # flat, low outer brow
        d.z -= .0011 * g(p, (s * ex, front, ez + .0065), (.014, .016, .0040))           # hooded upper lid
        d.z += .0004 * g(p, (s * ex, front, ez - .0065), (.013, .016, .0035))           # firmer lower lid
        d.x += s * .0026 * g(p, (s * .056, ey + .016, ez - .024), (.018, .030, .014))   # cheekbone
        d.x -= s * .0022 * g(p, (s * .050, ey + .012, mz + .010), (.015, .028, .017))   # lean cheek
        d.y += .0016 * g(p, (s * .040, ey + .004, mz + .012), (.016, .022, .018))
        gonion = g(p, (s * .056, ey + .058, mz - .022), (.024, .038, .026))             # square jaw corner
        d.x += s * .0042 * gonion
        d.z -= .0022 * gonion
        d.x += s * .0028 * g(p, (s * .044, ey + .024, cz + .016), (.022, .032, .020))   # straight jaw line
        d.x += s * .0034 * g(p, (s * .019, ey - .004, cz + .012), (.014, .026, .016))   # wide, square chin
        d.y -= .0022 * g(p, (s * .016, ey - .012, cz + .012), (.011, .022, .012))
        under = g(p, (s * .036, ey + .030, cz - .004), (.022, .032, .011))              # crisp edge under the jaw
        d.x -= s * .0022 * under
        d.z += .0018 * under
        d.x += s * .0009 * g(p, (s * .008, front - .014, ez - .018), (.006, .014, .020))  # nose bridge
    d.y -= .0024 * g(p, (0, ey - .014, cz + .012), (.018, .024, .014))                  # chin projection
    d.z -= .0034 * g(p, (0, ey + .000, cz + .004), (.030, .034, .016))                  # longer lower face
    d.y += .0014 * g(p, (0, ey - .016, cz + .012), (.0028, .016, .009))                # chin cleft
    d.y += .0009 * g(p, (0, ey - .022, mz), (.022, .016, .009))                         # flatter lips

    # thicker neck and a rising trapezius (never touching the face)
    axis_y = ey + .078
    w = step(cz + .012, cz - .030, p.z) * step(ey + .012, ey + .050, p.y + .9 * max(cz - p.z, 0))
    w *= 1 - step(.070, .120, abs(p.x))
    w *= step(cz - .20, cz - .11, p.z)                                  # end above the chest
    d.x += p.x * .17 * w
    d.y += (p.y - axis_y) * .11 * w
    trap = g((abs(p.x), p.y, p.z), (.085, axis_y + .020, cz - .085), (.050, .060, .035))
    d.z += .012 * trap
    d.y += .004 * trap
    return d


def detail(head, lm):
    """Brow ridge, cheek hollow, nasolabial fold, forehead creases and the old nose break."""
    ex, eye_y, eye_z, mouth_z, nose_y, nose_z = (lm[k] for k in ("ex", "eye_y", "eye_z", "mouth_z", "nose_y", "nose_z"))

    def at(p, c, r):
        return g(p, c, r)

    head.data.update()
    normals = [v.normal.copy() for v in head.data.vertices]
    for v, n in zip(head.data.vertices, normals):
        p = v.co
        if p.y > eye_y + .06:
            continue
        d = 0.0
        for s in (-1, 1):
            d += .0012 * at(p, (s * ex, eye_y - .012, eye_z + .022), (.022, .02, .008))
            d -= .0018 * at(p, (s * .048, eye_y + .012, mouth_z + .012), (.016, .025, .02))
            t = min(max((nose_z - p.z) / max(nose_z - mouth_z, .001), 0), 1)
            d -= .0007 * math.exp(-(((p.x - s * (.017 + .012 * t)) / .0025) ** 2)) * (mouth_z - .004 < p.z < nose_z + .004)
        for h in (.043, .056):
            d -= .00025 * math.exp(-(((p.z - eye_z - h) / .0018) ** 2)) * math.exp(-((p.x / .04) ** 2)) * (p.y < eye_y)
        v.co = p + n * d
        v.co.x += .0009 * at(p, (0, nose_y + .012, eye_z - .015), (.014, .02, .018))


def sculpt(objects, lm):
    for obj in objects:
        for v in obj.data.vertices:
            v.co = v.co + field(v.co, lm)
        obj.data.update()
