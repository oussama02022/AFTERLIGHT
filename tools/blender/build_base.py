"""Ethan Cole, step 1: anatomy base (MPFB, CC0 base mesh) + .blend + review renders.

Run (needs the MPFB extension installed):
  blender --background --python-exit-code 1 --python tools/blender/build_base.py
Status: NOT YET RUN OR TESTED. This is not the finished character:
no skin textures, eyes, hair or clothing.
"""
import json
import math
from pathlib import Path

import bpy
import addon_utils
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2] / "art" / "characters" / "ethan-cole"
HEIGHT = 1.82

bpy.ops.wm.read_factory_settings(use_empty=True)
addon_utils.enable("bl_ext.blender_org.mpfb", default_set=True, handle_error=None)
from bl_ext.blender_org.mpfb.services.humanservice import HumanService
from bl_ext.blender_org.mpfb.services.targetservice import TargetService

macro = TargetService.get_default_macro_info_dict()
# gender 1 = male; age 0.5 = 25y and 1.0 = 90y, so 34y is about 0.57
macro.update(gender=1.0, age=0.57, muscle=0.68, weight=0.48, height=0.55, proportions=0.75)
macro["race"] = {"caucasian": 0.8, "african": 0.1, "asian": 0.1}
body = HumanService.create_human(macro_detail_dict=macro, feet_on_ground=True)
body.name = "EthanCole_Body"

scene = bpy.context.scene


def bounds():
    deps = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(deps)
    mesh = ev.to_mesh()
    pts = [ev.matrix_world @ v.co for v in mesh.vertices]
    counts = (len(mesh.vertices), sum(len(p.vertices) - 2 for p in mesh.polygons))
    ev.to_mesh_clear()
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi, counts


lo, hi, _ = bounds()
body.scale *= HEIGHT / (hi.z - lo.z)
bpy.context.view_layer.update()
lo, hi, _ = bounds()
body.location.z -= lo.z
bpy.context.view_layer.update()
lo, hi, (nverts, ntris) = bounds()

# neutral review material (not the final skin)
mat = bpy.data.materials.new("Review_Clay")
mat.use_nodes = True
bsdf = mat.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (0.42, 0.30, 0.23, 1)
bsdf.inputs["Roughness"].default_value = 0.6
body.data.materials.clear()
body.data.materials.append(mat)
for poly in body.data.polygons:
    poly.material_index = 0
    poly.use_smooth = True

world = bpy.data.worlds.new("W")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.18, 0.19, 0.2, 1)
bg.inputs["Strength"].default_value = 0.8
for name, rot, power in (("Key", (55, 0, -35), 3.0), ("Fill", (65, 0, 60), 1.0), ("Rim", (60, 0, 170), 2.5)):
    light = bpy.data.lights.new(name, "SUN")
    light.energy = power
    light.angle = math.radians(15)
    obj = bpy.data.objects.new(name, light)
    obj.rotation_euler = [math.radians(a) for a in rot]
    scene.collection.objects.link(obj)

cam_data = bpy.data.cameras.new("Cam")
cam_data.type = "ORTHO"
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
scene.render.engine = "CYCLES"
scene.cycles.samples = 32
scene.render.resolution_x = 700
scene.render.resolution_y = 1000


def shot(name, azimuth, target, size):
    a = math.radians(azimuth)
    direction = Vector((math.sin(a), -math.cos(a), 0))  # 0 deg = front (-Y)
    cam.location = target + direction * 5
    cam.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    cam_data.ortho_scale = size
    scene.render.filepath = str(ROOT / "renders" / f"base_{name}.png")
    bpy.ops.render.render(write_still=True)


(ROOT / "source").mkdir(parents=True, exist_ok=True)
(ROOT / "renders").mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "source" / "ethan_cole_base.blend"), compress=True)

center = Vector((0, 0, HEIGHT / 2))
for name, az in (("front", 0), ("side", 90), ("back", 180), ("three_quarter", 40)):
    shot(name, az, center, HEIGHT * 1.1)
shot("face", 20, Vector((0, 0, HEIGHT - 0.13)), 0.42)

report = {
    "blender": bpy.app.version_string,
    "height_m": round(hi.z - lo.z, 3),
    "evaluated_vertices": nverts,
    "evaluated_triangles": ntris,
    "uv_layers": [u.name for u in body.data.uv_layers],
    "shape_keys": len(body.data.shape_keys.key_blocks) if body.data.shape_keys else 0,
    "modifiers": [m.type for m in body.modifiers],
    "stage": "anatomy base only",
}
(ROOT / "renders" / "report.json").write_text(json.dumps(report, indent=2))
print("REPORT", report)
