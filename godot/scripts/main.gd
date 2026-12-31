extends Node3D
## Game test scene: angled top-down camera, Ethan locomotion, touch / keyboard controls, LOD switching, stats.

const PITCH := 50.0       # degrees below horizontal (assumed game camera; no game camera exists yet)
const YAW := 25.0
const FOV := 35.0
const DIST := 9.0
const LOD_FAR := [12.0, 20.0]   # camera distance where LOD1 / LOD2 start
const HYSTERESIS := 0.75
## clear distance (m) a gait needs ahead of it so that it can still stop in front of an obstacle
const BRAKING := {"sprint": 5.0, "run": 2.2, "walk": 1.1, "tactical": 0.85, "crouch": 0.65}
const BODY_RADIUS := 0.3
const HALF_ROOM := Vector2(5.4, 4.4)
const ROOM := preload("res://scripts/room.gd")

var camera := Camera3D.new()
var ethan := EthanLocomotion.new()
var extras: Array[EthanLocomotion] = []
var dist := DIST
var target_dist := DIST
var forced_lod := -1
var stick := Vector2.ZERO
var stick_origin := Vector2.ZERO
var stick_finger := -1
var crouching := false
var tactical := false
var sprinting := false
var strafe := Vector3.ZERO  # facing kept while strafing, zero = face the way you walk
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
	_button("Crouch", grid, _toggle_crouch)
	_button("Tactical", grid, func(): tactical = not tactical)
	_button("Strafe", grid, _toggle_strafe)
	_button("Sprint", grid, func(): sprinting = not sprinting)
	_button("Zoom", grid, func(): target_dist = {9.0: 16.0, 16.0: 26.0, 26.0: 5.0, 5.0: 9.0}[target_dist])
	_button("LOD auto/0/1/2", grid, func(): forced_lod = -1 if forced_lod == 2 else forced_lod + 1)
	_button("+5 Ethan", grid, _crowd)


func _toggle_crouch() -> void:
	crouching = not crouching


func _toggle_strafe() -> void:
	strafe = Vector3.ZERO if strafe != Vector3.ZERO else Vector3(sin(ethan.heading), 0, cos(ethan.heading))


func _crowd() -> void:
	if extras.size() >= 20:
		for e in extras:
			e.queue_free()
		extras.clear()
		return
	for i in 5:
		var e := EthanLocomotion.new()
		add_child(e)
		var n := extras.size()
		e.position = Vector3(-4.2 + (n % 5) * 1.25, 0, -3.3 + (n / 5) * 1.7)
		e.set_lod(ethan.lod)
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
	elif event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_C: _toggle_crouch()
			KEY_T: tactical = not tactical
			KEY_F: _toggle_strafe()
			KEY_SPACE: sprinting = not sprinting


static func blocked(p: Vector3) -> bool:
	if absf(p.x) > HALF_ROOM.x or absf(p.z) > HALF_ROOM.y:
		return true
	for r: Rect2 in ROOM.SOLIDS:
		if r.grow(BODY_RADIUS).has_point(Vector2(p.x, p.z)):
			return true
	return false


static func clear_distance(from: Vector3, dir: Vector3) -> float:
	for i in range(1, 61):
		if blocked(from + dir * (i * 0.1)):
			return (i - 1) * 0.1
	return 6.0


## Pick direction and gait that can stop in time: slide along walls, brake from sprint to walk.
func _drive(wanted: Vector3, gait: String) -> void:
	ethan.face_dir = strafe
	ethan.crouch = crouching
	ethan.gait = gait
	ethan.move_dir = Vector3.ZERO
	if wanted == Vector3.ZERO:
		return
	var order: Array[String] = ["sprint", "run", "walk", "tactical"]
	for dir: Vector3 in [wanted, Vector3(signf(wanted.x), 0, 0), Vector3(0, 0, signf(wanted.z))]:
		if dir == Vector3.ZERO or dir.dot(wanted) < 0.35:
			continue
		var clear := clear_distance(ethan.position, dir)
		if crouching:
			if clear >= BRAKING.crouch:
				ethan.move_dir = dir
				return
			continue
		for i in range(order.find(gait), order.size()):
			if clear >= BRAKING[order[i]]:
				ethan.gait = order[i]
				ethan.move_dir = dir
				return


func _keep_out() -> void:
	## safety net only: braking above should stop him first
	var p := Vector2(ethan.position.x, ethan.position.z).clamp(-HALF_ROOM, HALF_ROOM)
	for r: Rect2 in ROOM.SOLIDS:
		var g := r.grow(BODY_RADIUS)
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
	var keys := false
	if stick_finger < 0:
		move = Input.get_vector("ui_left", "ui_right", "ui_up", "ui_down")
		keys = true
	var wanted := Vector3.ZERO
	var gait := "tactical" if tactical else "walk"
	if move.length() > 0.15:
		var running := Input.is_key_pressed(KEY_SHIFT) if keys else move.length() > 0.8
		if sprinting:
			gait = "sprint"
		elif running:
			gait = "run"
		wanted = Vector3(move.x, 0, move.y).rotated(Vector3.UP, deg_to_rad(YAW)).normalized()
	var dt := minf(delta, 0.05)
	_drive(wanted, gait)
	ethan.step(dt)
	_keep_out()
	for e in extras:
		e.step(dt)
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
	label.text = "FPS %d  |  slow frame %.1f ms  |  LOD%d%s  |  %.0f m\ntriangles %d  |  draws %d  |  video mem %.0f MB  |  Ethans %d\nDrag left half to move (far = run).\nKeys: arrows, Shift run, Space sprint, C crouch, T tactical, F strafe. %s" % [
		Engine.get_frames_per_second(), sorted[int(sorted.size() * 0.95)], level, "" if forced_lod < 0 else " (forced)", dist,
		Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME), Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
		Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0, 1 + extras.size(), OS.get_model_name()]
