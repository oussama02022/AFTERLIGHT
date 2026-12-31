"""Fresh Blender process: reopen the .blend, re-import the GLB, check and render the re-import."""
import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))
import hair  # noqa: E402
from head_common import mesh_stats, shot, studio  # noqa: E402

OUT = Path(os.environ["OUT"])
report = json.loads((OUT / "renders" / "report.json").read_text())
names = list(report["parts"])
problems = []
result = {}

bpy.ops.wm.open_mainfile(filepath=str(OUT / "source" / "ethan_head.blend"))
result["blend_missing_objects"] = [n for n in names if n not in bpy.data.objects]
result["blend_unpacked_images"] = [i.name for i in bpy.data.images if i.type == "IMAGE" and i.users and not i.packed_file]
if result["blend_missing_objects"] or result["blend_unpacked_images"]:
    problems.append("blend")



def check_hair():
    """Attachment to the scalp, gaps and clipping, measured on the saved .blend."""
    objs = bpy.data.objects
    head = hair.Head(objs["Ethan_Head"], report["landmarks"])
    tree = lambda o: BVHTree.FromPolygons([v.co for v in o.data.vertices], [list(p.vertices) for p in o.data.polygons])
    base = tree(objs["Ethan_Hair_Base"])

    uncovered = tested = 0
    for p, n in zip(head.co, head.no):
        if p.z > head.ez - .06 and head.scalp_margin(p) > .008:
            tested += 1
            uncovered += base.ray_cast(p + n * .00005, n, .04)[0] is None

    depth = {}
    for o in objs:
        if o.type == "MESH" and o.name.startswith(("Ethan_Hair", "Ethan_Beard", "Ethan_Moustache")):
            signed = []
            for v in o.data.vertices:
                q, n = head.nearest(v.co)
                signed.append((v.co - q).dot(n))
            depth[o.name] = {"deepest_mm": round(-min(min(signed), 0) * 1000, 2),
                             "share_below_1mm": round(sum(d < -.001 for d in signed) / len(signed), 4)}

    # every lock piece (mesh island) must start on the scalp or inside the hair base
    loose = []
    for name in ("Ethan_Hair_Locks", "Ethan_Hair_Cards"):
        me = objs[name].data
        parent = list(range(len(me.vertices)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for e in me.edges:
            parent[root(e.vertices[0])] = root(e.vertices[1])
        attached = {}
        for v in me.vertices:
            out_dir = (v.co - head.C).normalized()
            touches = (base.find_nearest(v.co)[3] <= .004 or head.bvh.find_nearest(v.co)[3] <= .004
                       or base.ray_cast(v.co, out_dir, .06)[0] is not None)      # buried under the base surface
            attached[root(v.index)] = touches or attached.get(root(v.index), False)
        loose.append({"object": name, "pieces": len(attached), "floating": sum(not a for a in attached.values())})

    res = {"scalp_points_tested": tested, "scalp_points_uncovered": int(uncovered), "clipping": depth, "locks": loose}
    if not tested or uncovered / tested > .005:
        problems.append("scalp coverage")
    if any(c["share_below_1mm"] > .02 or c["deepest_mm"] > 8 for c in depth.values()):
        problems.append("hair clipping into head")
    if any(entry["floating"] for entry in loose):
        problems.append("floating lock")
    return res


result["hair"] = check_hair()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(OUT / "exports" / "ethan_head.glb"))
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
result["glb_meshes"] = {o.name: mesh_stats(o) for o in meshes}
result["glb_images"] = {i.name: list(i.size) for i in bpy.data.images if i.type == "IMAGE"}
if len(meshes) != len(names):
    problems.append("glb mesh count")
if len(result["glb_images"]) < 4:
    problems.append("glb textures")
for key in ("blend_bytes", "glb_bytes"):
    p = OUT / ("source/ethan_head.blend" if key == "blend_bytes" else "exports/ethan_head.glb")
    result[key] = p.stat().st_size

lm = report["landmarks"]
cam = studio(bpy.context.scene)
bpy.context.scene.cycles.transparent_max_bounces = 48
shot(bpy.context.scene, cam, OUT / "renders" / "glb_reimport_three_quarter.png", 40, Vector((0, lm["eye_y"] + .07, lm["eye_z"] - .03)), .42)
result["problems"] = problems
(OUT / "renders" / "verify.json").write_text(json.dumps(result, indent=2))
if problems:
    raise SystemExit("VERIFY FAILED: " + ", ".join(problems))
print("VERIFY OK")
