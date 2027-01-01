extends Node3D
## Scripted locomotion test on a 0.5 m checker floor. Args after `--`:
##   --view=game|front|back|left|right   --report=FILE

var ethan := EthanLocomotion.new()
var camera := Camera3D.new()
var view := "game"
var report_path := ""
var time := 0.0
var segment := 0
var seg_time := 0.0
var label := Label.new()
var prev_feet := {}
var slide := {}
var script_steps: Array = []


func _ready() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--view="):
			view = a.trim_prefix("--view=")
		if a.begins_with("--report="):
			report_path = a.trim_prefix("--report=")
	_world()
	add_child(ethan)
	add_child(camera)
	camera.make_current()
	var layer := CanvasLayer.new()
	add_child(layer)
	label.position = Vector2(20, 14)
	label.add_theme_font_size_override("font_size", 26)
	layer.add_child(label)
	_script()
	_camera()


func _world() -> void:
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("2a2f37")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("aab4c6")
	env.ambient_light_energy = 0.35
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-50, -35, 0)
	sun.light_energy = 0.7
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.directional_shadow_max_distance = 20.0
	add_child(sun)
	var img := Image.create(2, 2, false, Image.FORMAT_RGB8)
	for x in 2:
		for y in 2:
			img.set_pixel(x, y, Color("5b6069") if (x + y) % 2 else Color("474c55"))
	var mat := StandardMaterial3D.new()
	mat.albedo_texture = ImageTexture.create_from_image(img)
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	mat.uv1_scale = Vector3(120, 120, 1)
	var floor_mesh := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(120, 120)
	floor_mesh.mesh = plane
	floor_mesh.material_override = mat
	add_child(floor_mesh)


func _camera() -> void:
	var focus := ethan.position + Vector3(0, 0.9, 0)
	if view == "game":
		var p := deg_to_rad(50.0)
		var y := deg_to_rad(25.0)
		camera.fov = 35.0
		camera.position = focus + Vector3(sin(y) * cos(p), sin(p), cos(y) * cos(p)) * 7.0
	else:
		# body-relative audit camera
		var a: float = ethan.heading + {"front": 0.0, "back": PI, "left": PI / 2, "right": -PI / 2}[view]
		camera.fov = 30.0
		camera.position = focus + Vector3(sin(a), 0.12, cos(a)) * 5.0
	camera.look_at(focus)


## [seconds, label, move angle deg or null, gait, crouch, face angle deg or null]
func _script() -> void:
	var s := script_steps
	s.append([2.5, "Idle", null, "walk", false, null])
	s.append([3.0, "Walk - start", 0, "walk", false, null])
	s.append([1.6, "Walk - stop", null, "walk", false, null])
	s.append([3.0, "Tactical walk", 90, "tactical", false, null])
	s.append([1.8, "Tactical walk - stop", null, "tactical", false, null])
	s.append([1.6, "Turn 90 in place", null, "walk", false, -90])
	s.append([1.6, "Turn 180 in place", null, "walk", false, 90])
	s.append([2.0, "Run", 90, "run", false, null])
	s.append([1.2, "Run - change direction", 0, "run", false, null])
	s.append([1.8, "Sprint", 0, "sprint", false, null])
	s.append([2.4, "Stop", null, "run", false, null])
	s.append([1.4, "Stand to crouch", null, "walk", true, 0])
	s.append([1.2, "Crouch idle", null, "walk", true, 0])
	for d in [0, 45, 90, 135, 180, -135, -90, -45]:
		s.append([1.3, "Crouch walk %d deg" % d, d, "walk", true, 0])
	s.append([1.0, "Crouch stop", null, "walk", true, 0])
	s.append([1.4, "Crouch to stand", null, "walk", false, 0])
	for d in [0, 45, 90, 135, 180, -135, -90, -45]:
		s.append([1.2, "Strafe walk %d deg" % d, d, "walk", false, 0])
	for d in [90, -90, 180]:
		s.append([1.4, "Strafe run %d deg" % d, d, "run", false, 0])
	s.append([1.5, "Stop", null, "walk", false, 0])


static func dir_of(deg: Variant) -> Vector3:
	if deg == null:
		return Vector3.ZERO
	var a := deg_to_rad(float(deg))
	return Vector3(sin(a), 0, cos(a))


func _measure(delta: float) -> void:
	# the first 0.6 s of a step is the cross-fade: reported apart from steady movement
	var key: String = script_steps[segment][1] + (" [transition]" if seg_time < 0.6 else "")
	for bone in ["ball_l", "ball_r"]:
		var i := ethan.skeleton.find_bone(bone)
		var p: Vector3 = ethan.skeleton.global_transform * ethan.skeleton.get_bone_global_pose(i).origin
		var rest: float = ethan.skeleton.get_bone_global_rest(i).origin.y
		if prev_feet.has(bone):
			var q: Vector3 = prev_feet[bone]
			if p.y < rest + 0.025 and q.y < rest + 0.025:
				if not slide.has(key):
					slide[key] = []
				slide[key].append(Vector2(p.x - q.x, p.z - q.z).length() / delta)
		prev_feet[bone] = p


func _process(_delta: float) -> void:
	var delta := 1.0 / 30.0  # deterministic, matches --fixed-fps 30
	var s: Array = script_steps[segment]
	ethan.move_dir = dir_of(s[2])
	ethan.gait = s[3]
	ethan.crouch = s[4]
	ethan.face_dir = dir_of(s[5])
	ethan.step(delta)
	_camera()
	_measure(delta)
	label.text = "%s   |   state: %s" % [s[1], ethan.state]
	seg_time += delta
	time += delta
	if seg_time >= s[0]:
		seg_time = 0.0
		segment += 1
		if segment >= script_steps.size():
			_finish()


func _finish() -> void:
	segment = script_steps.size() - 1
	set_process(false)
	if report_path != "":
		var out := {}
		for k in slide:
			var v: Array = slide[k]
			v.sort()
			var sum := 0.0
			for x in v:
				sum += x
			out[k] = {"contact_samples": v.size(), "median_cm_s": snappedf(v[v.size() / 2] * 100.0, 0.1), "mean_cm_s": snappedf(sum / v.size() * 100.0, 0.1)}
		FileAccess.open(report_path, FileAccess.WRITE).store_string(JSON.stringify({"seconds": time, "planted_foot_slide": out}, "  "))
	get_tree().quit()
