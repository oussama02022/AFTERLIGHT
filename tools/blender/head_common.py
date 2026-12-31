"""Shared lighting, camera and mesh helpers for the Ethan head test."""
import math
import os

import bpy
from mathutils import Vector


def studio(scene):
    world = bpy.data.worlds.new("Studio")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.22, 0.23, 0.25, 1)
    bg.inputs["Strength"].default_value = 0.9
    for name, rot, power in (("Key", (55, 0, -35), 2.6), ("Fill", (75, 0, 55), 1.2), ("Rim", (55, 0, 160), 2.0)):
        light = bpy.data.lights.new(name, "SUN")
        light.energy = power
        light.angle = math.radians(25)
        obj = bpy.data.objects.new(name, light)
        obj.rotation_euler = [math.radians(a) for a in rot]
        scene.collection.objects.link(obj)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.lens = 85
    cam.data.sensor_fit = "VERTICAL"
    cam.data.sensor_height = 36
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(os.environ.get("SAMPLES", "96"))  # lower for previews
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 900
    scene.render.resolution_y = 1100
    scene.render.resolution_percentage = int(os.environ.get("RES", "100"))
    return cam


def shot(scene, cam, path, azimuth, target, frame_height, elevation=0.0):
    a, e = math.radians(azimuth), math.radians(elevation)
    d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))  # azimuth 0 = front (-Y)
    cam.location = target + d * (85 * frame_height / 36)
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def mesh_stats(obj):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    stats = {
        "vertices": len(bm.verts),
        "triangles": sum(len(f.verts) - 2 for f in bm.faces),
        "degenerate_faces": sum(1 for f in bm.faces if f.calc_area() < 1e-12),
        "non_manifold_edges": sum(1 for e in bm.edges if not e.is_manifold),
        "uv_layers": len(obj.data.uv_layers),
        "materials": [m.name for m in obj.data.materials if m],
    }
    bm.free()
    return stats
