extends Node3D
## Grey-box test room built from primitives, at real-world sizes (metres).

var _mats := {}
# footprints (x, z) of walls-adjacent furniture, used to keep the character out of it
const SOLIDS := [Rect2(1.65, -1.6, 1.3, 0.8), Rect2(2.07, -0.68, 0.46, 0.46), Rect2(1.12, -1.43, 0.46, 0.46),
	Rect2(-5.85, -0.2, 0.95, 2.0), Rect2(-1.1, -4.9, 1.4, 0.4), Rect2(3.9, -4.55, 1.4, 1.0),
	Rect2(4.4, 1.3, 1.1, 1.2), Rect2(-5.12, -4.12, 0.44, 0.44)]


func mat(color: Color, rough := 0.85, metal := 0.0) -> StandardMaterial3D:
	var key := "%s%.2f%.2f" % [color.to_html(), rough, metal]
	if not _mats.has(key):
		var m := StandardMaterial3D.new()
		m.albedo_color = color
		m.roughness = rough
		m.metallic = metal
		_mats[key] = m
	return _mats[key]


func box(size: Vector3, pos: Vector3, color: Color, rot_y := 0.0, parent: Node3D = self) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	mi.mesh = mesh
	mi.material_override = mat(color)
	mi.position = pos
	mi.rotation_degrees.y = rot_y
	parent.add_child(mi)
	return mi


func cyl(radius: float, height: float, pos: Vector3, color: Color) -> void:
	var mi := MeshInstance3D.new()
	var mesh := CylinderMesh.new()
	mesh.top_radius = radius
	mesh.bottom_radius = radius
	mesh.height = height
	mesh.radial_segments = 16
	mi.mesh = mesh
	mi.material_override = mat(color, 0.6, 0.3)
	mi.position = pos
	add_child(mi)


func door(pos: Vector3, open_deg: float) -> void:
	# 0.95 x 2.10 m leaf in a 1.05 m frame
	var frame := Color("4a3526")
	box(Vector3(0.08, 2.18, 0.26), pos + Vector3(-0.53, 1.09, 0), frame)
	box(Vector3(0.08, 2.18, 0.26), pos + Vector3(0.53, 1.09, 0), frame)
	box(Vector3(1.14, 0.09, 0.26), pos + Vector3(0, 2.18, 0), frame)
	var hinge := Node3D.new()
	hinge.position = pos + Vector3(-0.475, 0, 0.0)
	hinge.rotation_degrees.y = -open_deg
	add_child(hinge)
	box(Vector3(0.95, 2.10, 0.05), Vector3(0.475, 1.05, 0), Color("6e4b30"), 0.0, hinge)
	box(Vector3(0.04, 0.04, 0.16), Vector3(0.84, 1.02, 0), Color("c8b070"), 0.0, hinge)


func _ready() -> void:
	# floor planks
	for i in 24:
		var shade: float = [0.0, 0.05, -0.04, 0.02][i % 4]
		box(Vector3(0.497, 0.1, 10.0), Vector3(-5.75 + i * 0.5, -0.05, 0), Color("6b5844").lightened(shade) if shade >= 0 else Color("6b5844").darkened(-shade))
	var wall := Color("8d9088")
	# far wall with two door openings, left wall; near walls cut low so the camera sees in
	for seg in [[-6.0, -3.575], [-2.425, 1.925], [3.075, 6.0]]:
		box(Vector3(seg[1] - seg[0], 2.8, 0.2), Vector3((seg[0] + seg[1]) / 2.0, 1.4, -5.0), wall)
	for x in [-3.0, 2.5]:
		box(Vector3(1.15, 0.58, 0.2), Vector3(x, 2.51, -5.0), wall)
	box(Vector3(0.2, 2.8, 10.0), Vector3(-6.0, 1.4, 0), wall.darkened(0.08))
	box(Vector3(0.2, 0.6, 10.0), Vector3(6.0, 0.3, 0), wall)
	box(Vector3(12.0, 0.35, 0.2), Vector3(0, 0.175, 5.0), wall)
	door(Vector3(-3.0, 0, -5.0), 0.0)
	door(Vector3(2.5, 0, -5.0), 70.0)
	box(Vector3(2.4, 0.02, 1.8), Vector3(0.2, 0.011, 0.4), Color("6d3b34"))
	# table 0.75 m and two chairs
	var wood := Color("7b5a3a")
	box(Vector3(1.3, 0.06, 0.8), Vector3(2.3, 0.75, -1.2), wood)
	for dx in [-0.58, 0.58]:
		for dz in [-0.33, 0.33]:
			box(Vector3(0.07, 0.72, 0.07), Vector3(2.3 + dx, 0.36, -1.2 + dz), wood.darkened(0.2))
	for c in [[2.3, -0.45, 0.0], [1.35, -1.2, -90.0]]:
		var chair := Node3D.new()
		chair.position = Vector3(c[0], 0, c[1])
		chair.rotation_degrees.y = c[2]
		add_child(chair)
		box(Vector3(0.45, 0.05, 0.45), Vector3(0, 0.45, 0), wood, 0, chair)
		box(Vector3(0.45, 0.48, 0.05), Vector3(0, 0.72, 0.2), wood, 0, chair)
		for dx in [-0.19, 0.19]:
			for dz in [-0.19, 0.19]:
				box(Vector3(0.05, 0.43, 0.05), Vector3(dx, 0.215, dz), wood.darkened(0.2), 0, chair)
	# sofa
	var cloth := Color("46566a")
	box(Vector3(0.9, 0.42, 2.0), Vector3(-5.35, 0.21, 0.8), cloth)
	box(Vector3(0.25, 0.45, 2.0), Vector3(-5.72, 0.63, 0.8), cloth.darkened(0.1))
	for dz in [-0.9, 0.9]:
		box(Vector3(0.9, 0.22, 0.2), Vector3(-5.35, 0.52, 0.8 + dz), cloth.darkened(0.15))
	# shelf, crates, barrels, lamp
	for y in [0.05, 0.55, 1.05, 1.55, 1.95]:
		box(Vector3(1.4, 0.04, 0.35), Vector3(-0.4, y, -4.7), wood)
	for dx in [-0.7, 0.7]:
		box(Vector3(0.05, 2.0, 0.35), Vector3(-0.4 + dx, 1.0, -4.7), wood.darkened(0.2))
	for i in 9:
		box(Vector3(0.18, 0.28, 0.25), Vector3(-0.95 + i * 0.14 + (i % 3) * 0.03, 0.55 + 0.16 + (i % 2) * 0.5, -4.7), Color.from_hsv(i * 0.11, 0.35, 0.5))
	box(Vector3(0.7, 0.7, 0.7), Vector3(4.9, 0.35, -3.9), Color("8a6c43"), 12)
	box(Vector3(0.6, 0.6, 0.6), Vector3(4.2, 0.3, -4.2), Color("7d6039"), -8)
	box(Vector3(0.5, 0.5, 0.5), Vector3(4.85, 0.95, -3.92), Color("93754a"), 30)
	cyl(0.3, 0.9, Vector3(5.2, 0.45, 1.6), Color("5a4a3c"))
	cyl(0.3, 0.9, Vector3(4.7, 0.45, 2.2), Color("40564c"))
	cyl(0.03, 1.5, Vector3(-4.9, 0.75, -3.9), Color("333333"))
	cyl(0.22, 0.25, Vector3(-4.9, 1.55, -3.9), Color("d9c79a"))
