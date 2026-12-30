"""Pipeline test only: MPFB base body -> .blend, .glb and review renders.

This is NOT Ethan Cole: no skin textures, eyes, hair or clothing.
Status: never run. Needs MPFB installed in the user_default extension repository.
"""
import json
import math
from pathlib import Path

import addon_utils
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2] / "art" / "characters" / "ethan-cole"
HEIGHT = 1.82

for sub in ("source", "exports", "renders"):
    (ROOT / sub).mkdir(parents=True, exist_ok=True)

# no factory reset here: it would discard the preferences that register the extension
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
if addon_utils.enable("bl_ext.user_default.mpfb", default_set=True) is None:
    raise RuntimeError("MPFB extension could not be enabled")
from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.targetservice import TargetService

macro = TargetService.get_default_macro_info_dict()
# gender 1 = male; age 0.57 is roughly 34 years (to be checked visually)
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
    ev.to_mesh_clear()
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    return lo, hi


lo, hi = bounds()
body.scale *= HEIGHT / (hi.z - lo.z)
bpy.context.view_layer.update()
lo, hi = bounds()
body.location.z -= lo.z
bpy.context.view_layer.update()
lo, hi = bounds()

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

bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "source" / "ethan_cole_base.blend"), compress=True)

# GLB: export an evaluated copy (shape keys mixed, helper geometry masked away)
deps = bpy.context.evaluated_depsgraph_get()
mesh = bpy.data.meshes.new_from_object(body.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
copy = bpy.data.objects.new("EthanCole_Base_Export", mesh)
copy.matrix_world = body.matrix_world.copy()
scene.collection.objects.link(copy)
bpy.ops.object.select_all(action="DESELECT")
copy.select_set(True)
bpy.context.view_layer.objects.active = copy
glb = ROOT / "exports" / "ethan_cole_base.glb"
bpy.ops.export_scene.gltf(filepath=str(glb), export_format="GLB", use_selection=True)
stats = {
    "vertices": len(mesh.vertices),
    "triangles": sum(len(p.vertices) - 2 for p in mesh.polygons),
    "uv_layers": [u.name for u in mesh.uv_layers],
}
bpy.data.objects.remove(copy, do_unlink=True)

# re-import check
before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=str(glb))
imported = [o for o in bpy.data.objects if o not in before]
if not any(o.type == "MESH" for o in imported):
    raise RuntimeError("GLB re-import produced no mesh")
for obj in imported:
    bpy.data.objects.remove(obj, do_unlink=True)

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


center = Vector((0, 0, HEIGHT / 2))
for name, az in (("front", 0), ("side", 90), ("back", 180), ("three_quarter", 40)):
    shot(name, az, center, HEIGHT * 1.1)
shot("face", 20, Vector((0, 0, HEIGHT - 0.13)), 0.42)

report = {"blender": bpy.app.version_string, "height_m": round(hi.z - lo.z, 3), "stage": "pipeline test", **stats}
(ROOT / "renders" / "report.json").write_text(json.dumps(report, indent=2))
print("REPORT", report)
