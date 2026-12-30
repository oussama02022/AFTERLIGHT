"""Fresh Blender process: reopen the .blend, re-import the GLB, check and render the re-import."""
import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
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
shot(bpy.context.scene, cam, OUT / "renders" / "glb_reimport_three_quarter.png", 40, Vector((0, lm["eye_y"] + .07, lm["eye_z"] - .03)), .42)
result["problems"] = problems
(OUT / "renders" / "verify.json").write_text(json.dumps(result, indent=2))
if problems:
    raise SystemExit("VERIFY FAILED: " + ", ".join(problems))
print("VERIFY OK")
