extends Node3D
## Test scene: angled top-down camera, touch controls, LOD switching, stats. Pass `-- --shots=DIR` to capture.

const PITCH := 50.0       # degrees below horizontal (assumed game camera; no game camera exists yet)
const YAW := 25.0
const FOV := 35.0
const DIST := 9.0
const LOD_FAR := [12.0, 20.0]   # camera distance where LOD1 / LOD2 start
const HYSTERESIS := 0.75
const WALK_SPEED := 1.35
const RUN_SPEED := 3.6
const ROOM := preload("res://scripts/room.gd")

var camera := Camera3D.new()
var ethan := Ethan.new()
var extras: Array[Ethan] = []
var dist := DIST
var target_dist := DIST
var forced_lod := -1
var stick := Vector2.ZERO
var stick_origin := Vector2.ZERO
var stick_finger := -1
var aiming := false
var crouching := false
var moving := false
var lock := 0.0
var label := Label.new()
var frame_ms: Array[float] = []


func _ready() -> void:
	add_child(ROOM.new())
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("15181d")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("9aa6bd")
	env.ambient_light_energy = 0.55
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-52, -35, 0)
	sun.light_energy = 0.95
	sun.light_color = Color("fff1dc")
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
	sun.directional_shadow_max_distance = 30.0
	add_child(sun)
	for lamp in [[Vector3(-4.6, 1.7, -3.6), Color("ffb866"), 1.6], [Vector3(2.5, 2.2, -4.2), Color("9fc2ff"), 1.0]]:
		var o := OmniLight3D.new()
		o.position = lamp[0]
		o.light_color = lamp[1]
		o.light_energy = lamp[2]
		o.omni_range = 5.0
		add_child(o)
	add_child(ethan)
	camera.fov = FOV
	add_child(camera)
	camera.make_current()
	_place_camera(Vector3.ZERO)
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shots="):
			var runner: Node = load("res://scripts/capture.gd").new()
			runner.out = arg.trim_prefix("--shots=")
			set_process(false)
			set_process_input(false)
			add_child(runner)
			return
	_ui()


func _place_camera(focus: Vector3) -> void:
	var p := deg_to_rad(PITCH)
	var y := deg_to_rad(YAW)
	var aim_at := focus + Vector3(0, 0.95, 0)
	camera.position = aim_at + Vector3(sin(y) * cos(p), sin(p), cos(y) * cos(p)) * dist
	camera.look_at(aim_at)


static func lod_for(d: float, current: int) -> int:
	var level := current
	if level < 2 and d > LOD_FAR[level] + HYSTERESIS:
		level += 1
	elif level > 0 and d < LOD_FAR[level - 1] - HYSTERESIS:
		level -= 1
	return level


func _button(text: String, parent: Control, action: Callable) -> Button:
	var b := Button.new()
	b.text = text
	b.custom_minimum_size = Vector2(170, 78)
	b.add_theme_font_size_override("font_size", 26)
	b.focus_mode = Control.FOCUS_NONE
	b.pressed.connect(action)
	parent.add_child(b)
	return b


func _ui() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	label.position = Vector2(24, 18)
	label.add_theme_font_size_override("font_size", 24)
	layer.add_child(label)
	var grid := GridContainer.new()
	grid.columns = 2
	grid.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_RIGHT)
	grid.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	grid.grow_vertical = Control.GROW_DIRECTION_BEGIN
	grid.offset_right = -24
	grid.offset_bottom = -24
	layer.add_child(grid)
	_button("Aim", grid, func(): aiming = not aiming)
	_button("Shoot", grid, _shoot)
	_button("Crouch", grid, _toggle_crouch)
	_button("Zoom", grid, func(): target_dist = {9.0: 16.0, 16.0: 26.0, 26.0: 5.0, 5.0: 9.0}[target_dist])
	_button("LOD auto/0/1/2", grid, func(): forced_lod = -1 if forced_lod == 2 else forced_lod + 1)
	_button("+5 Ethan", grid, _crowd)


func _toggle_crouch() -> void:
	crouching = not crouching
	if crouching:
		ethan.play("CrouchDown")
		lock = 0.4
	else:
		ethan.play("Idle", 0.35)


func _shoot() -> void:
	aiming = true
	crouching = false
	ethan.play("Shoot", 0.05)
	ethan.anim.seek(0.0)
	ethan.flash.visible = true
	lock = 0.33
	await get_tree().create_timer(0.07).timeout
	ethan.flash.visible = false


func _crowd() -> void:
	if extras.size() >= 20:
		for e in extras:
			e.queue_free()
		extras.clear()
		return
	for i in 5:
		var e := Ethan.new()
		add_child(e)
		var n := extras.size()
		e.position = Vector3(-4.2 + (n % 5) * 1.25, 0, -3.3 + (n / 5) * 1.7)
		e.play("Walk" if n % 2 == 0 else "Idle")
		extras.append(e)


func _input(event: InputEvent) -> void:
	if event is InputEventScreenTouch:
		if event.pressed and stick_finger < 0 and event.position.x < get_viewport().get_visible_rect().size.x * 0.5:
			stick_finger = event.index
			stick_origin = event.position
		elif not event.pressed and event.index == stick_finger:
			stick_finger = -1
			stick = Vector2.ZERO
	elif event is InputEventScreenDrag and event.index == stick_finger:
		stick = ((event.position - stick_origin) / 150.0).limit_length(1.0)


func _push_out() -> void:
	## simple circle-against-box collision with the furniture
	var p := Vector2(ethan.position.x, ethan.position.z)
	for r: Rect2 in ROOM.SOLIDS:
		var g := r.grow(0.3)
		if g.has_point(p):
			var sides := [p.x - g.position.x, g.end.x - p.x, p.y - g.position.y, g.end.y - p.y]
			match sides.find(sides.min()):
				0: p.x = g.position.x
				1: p.x = g.end.x
				2: p.y = g.position.y
				3: p.y = g.end.y
	ethan.position.x = p.x
	ethan.position.z = p.y


func _process(delta: float) -> void:
	var move := stick
	if stick_finger < 0:
		move = Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")
		if Input.is_key_pressed(KEY_SHIFT) == false:
			move *= 0.6
	lock = maxf(lock - delta, 0.0)
	var wants := move.length() > 0.15
	if wants:
		var running := move.length() > 0.8 and not crouching and not aiming
		var dir := Vector3(move.x, 0, move.y).rotated(Vector3.UP, deg_to_rad(YAW)).normalized()
		var heading := atan2(dir.x, dir.z)
		var diff := angle_difference(ethan.rotation.y, heading)
		ethan.rotation.y += clampf(diff, -7.0 * delta, 7.0 * delta)
		if not moving and absf(diff) > 0.6:
			ethan.play("TurnLeft" if diff > 0 else "TurnRight", 0.1)
		else:
			crouching = false
			aiming = false
			var speed := RUN_SPEED if running else WALK_SPEED
			ethan.position += dir * speed * delta
			ethan.position.x = clampf(ethan.position.x, -5.4, 5.4)
			ethan.position.z = clampf(ethan.position.z, -4.4, 4.4)
			_push_out()
			if not moving:
				moving = true
				ethan.play("Start", 0.1)
				lock = 0.3
			elif lock == 0.0:
				ethan.play("Run" if running else "Walk")
	elif moving:
		moving = false
		ethan.play("Stop", 0.12)
		lock = 0.6
	elif lock == 0.0:
		ethan.play("Aim" if aiming else ("CrouchIdle" if crouching else "Idle"))
	dist = lerpf(dist, target_dist, minf(delta * 2.0, 1.0))
	_place_camera(ethan.position)
	var level := forced_lod if forced_lod >= 0 else lod_for(camera.position.distance_to(ethan.position + Vector3(0, 0.95, 0)), ethan.lod)
	ethan.set_lod(level)
	for e in extras:
		e.set_lod(level)
	frame_ms.append(delta * 1000.0)
	if frame_ms.size() > 120:
		frame_ms.pop_front()
	var sorted := frame_ms.duplicate()
	sorted.sort()
	label.text = "FPS %d  |  slow frame %.1f ms  |  LOD%d%s  |  %.0f m\ntriangles %d  |  draws %d  |  video mem %.0f MB  |  Ethans %d\nDrag left half to move (far = run). %s" % [
		Engine.get_frames_per_second(), sorted[int(sorted.size() * 0.95)], level, "" if forced_lod < 0 else " (forced)", dist,
		Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME), Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
		Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0, 1 + extras.size(), OS.get_model_name()]
