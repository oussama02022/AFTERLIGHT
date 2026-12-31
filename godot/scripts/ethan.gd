class_name Ethan
extends Node3D
## One skeleton and AnimationPlayer (from LOD0) driving the three LOD mesh sets.

const LOOPS := ["Idle", "Walk", "Run", "TurnLeft", "TurnRight", "Aim", "CrouchIdle"]

var anim: AnimationPlayer
var skeleton: Skeleton3D
var meshes := [[], [], []]
var lod := -1
var gun: Node3D
var flash: OmniLight3D


func _ready() -> void:
	var base: Node3D = load("res://ethan/ethan_LOD0.glb").instantiate()
	add_child(base)
	skeleton = base.find_children("*", "Skeleton3D", true, false)[0]
	anim = base.find_children("*", "AnimationPlayer", true, false)[0]
	for m in base.find_children("*", "MeshInstance3D", true, false):
		meshes[0].append(m)
	for level in [1, 2]:
		var other: Node3D = load("res://ethan/ethan_LOD%d.glb" % level).instantiate()
		for m: MeshInstance3D in other.find_children("*", "MeshInstance3D", true, false):
			m.get_parent().remove_child(m)
			m.owner = null
			skeleton.add_child(m)
			m.skeleton = NodePath("..")
			meshes[level].append(m)
		other.free()
	for name in LOOPS:
		anim.get_animation(name).loop_mode = Animation.LOOP_LINEAR
	# placeholder pistol so aim/shoot read from above (not a game asset)
	var hand := BoneAttachment3D.new()
	hand.bone_name = "hand_r"
	skeleton.add_child(hand)
	gun = Node3D.new()
	hand.add_child(gun)
	var dark := StandardMaterial3D.new()
	dark.albedo_color = Color("1d1f22")
	for part in [[Vector3(0.035, 0.20, 0.05), Vector3(0, 0.14, 0.035)], [Vector3(0.03, 0.04, 0.11), Vector3(0, 0.07, 0.0)]]:
		var mi := MeshInstance3D.new()
		var b := BoxMesh.new()
		b.size = part[0]
		mi.mesh = b
		mi.position = part[1]
		mi.material_override = dark
		gun.add_child(mi)
	flash = OmniLight3D.new()
	flash.light_color = Color("ffc070")
	flash.light_energy = 3.0
	flash.omni_range = 3.5
	flash.position = Vector3(0, 0.3, 0.04)
	flash.visible = false
	gun.add_child(flash)
	gun.visible = false
	set_lod(0)
	anim.play("Idle")


func set_lod(level: int) -> void:
	if level == lod:
		return
	lod = level
	for i in 3:
		for m in meshes[i]:
			m.visible = i == level


func play(name: String, blend := 0.18) -> void:
	gun.visible = name in ["Aim", "Shoot"]
	if anim.current_animation != name:
		anim.play(name, blend)


func pose(name: String, at: float) -> void:
	gun.visible = name in ["Aim", "Shoot"]
	anim.play(name, 0.0)
	anim.seek(at, true)
	anim.pause()
