extends SceneTree
## Walls, low ceiling, stairs, slopes and uneven floor, in the physics world.
## godot --headless --path godot -s crouch/test_environment.gd
var DT := 1.0 / 60.0
const Crouch := preload("res://crouch/ethan_crouch.gd")
const F := Vector3(0, 0, 1)
const BONES := ["head", "hand_l", "hand_r", "lowerarm_l", "lowerarm_r", "calf_l", "calf_r", "ball_l", "ball_r", "pelvis"]
const SKIN := {"head": 0.11}  # radius of flesh around a joint; default below

var failed: Array = []
var man: Crouch
var world: Node3D
var boxes: Array = []

func _initialize() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--fps="): DT = 1.0 / float(a.get_slice("=", 1))
	_run.call_deferred()

func _box(center: Vector3, size: Vector3, pitch := 0.0) -> void:
	var body := StaticBody3D.new()
	var shape := CollisionShape3D.new()
	shape.shape = BoxShape3D.new()
	shape.shape.size = size
	body.add_child(shape)
	body.position = center
	body.rotation.x = pitch
	world.add_child(body)
	boxes.append([body, size])

func _new_world(floor_length_back := 20.0) -> void:
	if world:
		world.free()
	boxes = []
	world = Node3D.new()
	root.add_child(world)
	_box(Vector3(0, -0.5, 0), Vector3(floor_length_back, 1, floor_length_back))

func _spawn(height := 0.0) -> void:
	man = Crouch.new()
	man.position.y = height
	world.add_child(man)
	await physics_frame
	await physics_frame

func _p(n: String) -> Vector3:
	var s := man.skeleton
	return s.global_transform * s.get_bone_global_pose(s.find_bone(n)).origin

## Depth of a sphere inside any box (positive = penetrating), ignoring the floor box.
func _inside(at: Vector3, radius: float) -> float:
	var worst := -9.0
	for i in range(1, boxes.size()):
		var local: Vector3 = (boxes[i][0] as Node3D).global_transform.affine_inverse() * at
		var half: Vector3 = boxes[i][1] * 0.5
		var out := (local.abs() - half).max(Vector3.ZERO).length()
		var deep: float = minf(minf(half.x - absf(local.x), half.y - absf(local.y)), half.z - absf(local.z))
		worst = maxf(worst, radius - out if out > 0.0 else radius + deep)
	return worst

func _walk(seconds: float, move: Vector3, gait: String, crouch: bool, stats: Dictionary = {}) -> void:
	for i in int(seconds / DT):
		man.move_dir = move
		man.gait = gait
		man.crouch = crouch
		man.step(DT)
		for n in BONES:
			var deep := _inside(_p(n), SKIN.get(n, 0.03 if n.begins_with("ball") else 0.05))
			if deep > stats.get("deep", -9.0):
				stats.deep = deep
				stats.deep_bone = n
		for s in ["l", "r"]:
			if man.feet[s].mode == "plant":
				var off := _p("foot_" + s).distance_to(man.feet[s].pos)
				stats.drift = maxf(stats.get("drift", 0.0), off)
			var thigh := _p("thigh_" + s)
			stats.flex = maxf(stats.get("flex", 0.0), rad_to_deg((_p("calf_" + s) - thigh).angle_to(_p("foot_" + s) - _p("calf_" + s))))
		var pelvis := _p("pelvis")
		if stats.has("last"):
			var v: Vector3 = pelvis - stats.last
			# cm per frame scales with the frame time, so compare at the 60 fps scale
			stats.pop = maxf(stats.get("pop", 0.0), (v - stats.get("v", v)).length() * pow(1.0 / 60.0 / DT, 2.0))
			stats.v = v
		stats.last = pelvis

func _report(label: String, ok: bool, text: String) -> void:
	if not ok:
		failed.append(label)
	print("%-28s %s | %s" % [label, "ok  " if ok else "FAIL", text])

func _wall_case(label: String, gait: String, crouch: bool, height: float, move: Vector3) -> void:
	_new_world()
	_box(Vector3(0, height * 0.5, 2.1), Vector3(8, height, 0.2))
	await _spawn()
	var st := {}
	_walk(1.0, Vector3.ZERO, gait, crouch)
	_walk(5.0, move.normalized(), gait, crouch, st)
	var z: float = man.skeleton.global_position.z
	_walk(1.0, Vector3.ZERO, gait, crouch, st)
	_report(label, st.deep <= 0.0 and z < 2.0 and z > 1.2, "stopped at z=%.2f (face 2.00) | deepest %.3f m %s" % [z, st.deep, st.deep_bone])

## floor_at: analytic floor height used to check the soles.
func _terrain_case(label: String, crouch: bool, floor_at: Callable, length: float) -> void:
	await _spawn(floor_at.call(0.0))
	var st := {}
	var sink := 0.0
	var float_gap := 0.0
	_walk(1.5, Vector3.ZERO, "walk", crouch)
	for i in int(length / DT):
		_walk(DT * 1.01, F, "walk", crouch, st)
		for s in ["l", "r"]:
			var ball := _p("ball_" + s)
			var above: float = ball.y - 0.008 - float(floor_at.call(ball.z))
			sink = minf(sink, above)
			if man.feet[s].mode == "plant":
				float_gap = maxf(float_gap, above)
	_walk(1.5, Vector3.ZERO, "walk", crouch, st)
	var at := man.skeleton.global_position
	var height_error: float = absf(at.y - float(floor_at.call(at.z)))
	var ok: bool = sink > -0.05 and height_error < 0.05 and st.flex < 150.0 and st.get("drift", 0.0) < 0.01 and st.pop < 0.05
	_report(label, ok, "reached z=%.1f y=%.2f | toe sink %.3f plant float %.3f | drift %.4f | flex %.0f | pelvis pop %.3f" % [
		at.z, at.y, sink, float_gap, st.get("drift", 0.0), st.flex, st.pop])

func _stairs(direction: float) -> Callable:
	_new_world()
	for i in 6:  # 16 cm rise, 32 cm tread
		var top := 0.16 * (i + 1)
		var z0 := 1.2 + 0.32 * i
		if direction > 0.0:
			_box(Vector3(0, top * 0.5, z0 + 0.16), Vector3(3, top, 0.32))
		else:
			var h := 0.16 * (6 - i)
			_box(Vector3(0, h * 0.5, z0 + 0.16), Vector3(3, h, 0.32))
	if direction > 0.0:
		_box(Vector3(0, 0.48, 5.12), Vector3(3, 0.96, 4.0))
		return func(z: float) -> float: return 0.16 * clampf(floorf((z - 1.2) / 0.32) + 1.0, 0.0, 6.0)
	_box(Vector3(0, 0.48, -0.4), Vector3(3, 0.96, 3.2))
	return func(z: float) -> float: return 0.96 if z < 1.2 else 0.16 * clampf(6.0 - floorf((z - 1.2) / 0.32), 0.0, 6.0)

func _slope(degrees: float) -> Callable:
	_new_world()
	var a := deg_to_rad(degrees)
	var run := 6.0
	var thick := 0.4
	var mid := Vector3(0, tan(a) * run * 0.5, 1.0 + run * 0.5)
	_box(mid + Vector3(0, -cos(a), sin(a)) * thick * 0.5, Vector3(3, thick, run / cos(a)), -a)
	return func(z: float) -> float: return tan(a) * clampf(z - 1.0, 0.0, run)

func _run() -> void:
	await _wall_case("wall standing walk", "walk", false, 2.5, F)
	await _wall_case("wall standing run", "run", false, 2.5, F)
	await _wall_case("wall crouched", "walk", true, 2.5, F)
	await _wall_case("barrier 0.9 m crouched", "walk", true, 0.9, F)

	_new_world()
	_box(Vector3(0, 1.25, 2.1), Vector3(10, 2.5, 0.2))
	await _spawn()
	var st := {}
	_walk(5.0, Vector3(1, 0, 1).normalized(), "walk", true, st)
	_report("slide along wall", st.deep <= 0.0 and man.skeleton.global_position.x > 1.0, "x=%.2f z=%.2f deepest %.3f %s" % [man.skeleton.global_position.x, man.skeleton.global_position.z, st.deep, st.deep_bone])

	_new_world()
	_box(Vector3(0, 1.75, 3.0), Vector3(3, 0.5, 3.0))  # underside at 1.50 m, z 1.5..4.5
	await _spawn()
	_walk(3.0, F, "walk", false)
	var blocked: float = man.skeleton.global_position.z
	st = {}
	_walk(1.0, Vector3.ZERO, "walk", true)
	_walk(2.5, F, "walk", true, st)
	_walk(1.0, F, "walk", false, st)
	var held := man.is_crouched()
	var under: float = man.skeleton.global_position.z
	_walk(6.0, F, "walk", false, st)
	_report("low ceiling 1.5 m", blocked < 1.5 and held and under > 1.8 and man.amount == 0.0 and st.deep <= 0.0,
		"standing stops z=%.2f, under z=%.2f stays crouched=%s, out z=%.2f amount=%.1f deepest %.3f %s" % [blocked, under, held, man.skeleton.global_position.z, man.amount, st.deep, st.deep_bone])

	await _gait_cases()

	for c in [false, true]:
		var tag := "crouched" if c else "standing"
		await _terrain_case("stairs up " + tag, c, _stairs(1.0), 6.0 if c else 3.5)
		await _terrain_case("stairs down " + tag, c, _stairs(-1.0), 6.0 if c else 3.5)
		await _terrain_case("slope 15 " + tag, c, _slope(15.0), 6.0 if c else 3.5)
		await _terrain_case("slope 25 " + tag, c, _slope(25.0), 6.0 if c else 3.5)
		_new_world()
		var heights := [0.04, 0.09, 0.02, 0.12, 0.06, 0.11, 0.03, 0.08]
		for i in heights.size():
			_box(Vector3(0, heights[i] * 0.5, 1.2 + 0.5 * i), Vector3(3, heights[i], 0.5))
		var bumps := func(z: float) -> float: return heights[int((z - 0.95) / 0.5)] if z >= 0.95 and z < 4.95 else 0.0
		await _terrain_case("uneven " + tag, c, bumps, 6.0 if c else 3.5)
	await _rough_moves()
	print("failed: ", failed)
	quit(1 if failed else 0)


## Faster gaits, backing down and stopping halfway: same sole and pose limits as the walks.
func _gait_cases() -> void:
	for item in [["stairs up run", "run", 1.0], ["stairs down run", "run", -1.0], ["stairs up sprint", "sprint", 1.0]]:
		var floor_at := _stairs(item[2])
		await _spawn(floor_at.call(0.0))
		var st := {}
		var sink := 0.0
		_walk(0.5, Vector3.ZERO, item[1], false)
		for i in int(2.0 / DT):
			if man.skeleton.global_position.z > 4.5:
				break
			_walk(DT * 1.01, F, item[1], false, st)
			for s in ["l", "r"]:
				sink = minf(sink, _p("ball_" + s).y - 0.008 - float(floor_at.call(_p("ball_" + s).z)))
		var at := man.skeleton.global_position
		_report(item[0], at.z > 3.0 and sink > -0.08, "reached z=%.1f y=%.2f | toe sink %.3f | pelvis pop %.3f" % [at.z, at.y, sink, st.pop])

	for c in [false, true]:
		# walk up a slope, stop, then back down facing uphill
		var floor_at := _slope(15.0)
		await _spawn(floor_at.call(0.0))
		var st := {}
		var sink := 0.0
		_walk(1.0, Vector3.ZERO, "walk", c)
		_walk(3.0, F, "walk", c, st)
		_walk(1.5, Vector3.ZERO, "walk", c, st)
		var top: float = man.skeleton.global_position.z
		man.face_dir = F
		for i in int(2.5 / DT):
			_walk(DT * 1.01, -F, "walk", c, st)
			for s in ["l", "r"]:
				sink = minf(sink, _p("ball_" + s).y - 0.008 - float(floor_at.call(_p("ball_" + s).z)))
		_walk(1.5, Vector3.ZERO, "walk", c, st)
		var at := man.skeleton.global_position
		_report("slope stop+backwards " + ("crouched" if c else "standing"),
			at.z < top - 0.5 and sink > -0.06 and absf(at.y - float(floor_at.call(at.z))) < 0.05 and st.flex < 150.0,
			"top z=%.1f back to z=%.1f | toe sink %.3f | flex %.0f | pelvis pop %.3f" % [top, at.z, sink, st.flex, st.pop])


## Stairs sideways, backwards and while changing stance, a side slope and uneven tiles.
func _course(label: String, start: Vector3, floor_at: Callable, steps: Array) -> void:
	await _spawn(start.y)
	man.position = start
	man._at = Vector3.INF
	var st := {}
	var sink := 0.0
	var float_gap := 0.0
	var knee_sink := 0.0
	var off := 0.0
	for step_: Array in steps:
		for i in int(step_[0] / DT):
			man.face_dir = step_[4]
			_walk(DT * 1.01, step_[1], step_[2], step_[3], st)
			var at := man.skeleton.global_position
			off = maxf(off, absf(at.y - float(floor_at.call(at.x, at.z))))
			for s in ["l", "r"]:
				var ball := _p("ball_" + s)
				var above: float = ball.y - 0.008 - float(floor_at.call(ball.x, ball.z))
				sink = minf(sink, above)
				var knee := _p("calf_" + s)
				knee_sink = minf(knee_sink, knee.y - 0.05 - float(floor_at.call(knee.x, knee.z)))
				if man.feet[s].mode == "plant":
					float_gap = maxf(float_gap, above)
	var ok: bool = sink > -0.05 and knee_sink > -0.02 and float_gap < 0.17 and off < 0.25 \
		and st.flex < 150.0 and st.get("drift", 0.0) < 0.01
	_report(label, ok, "toe sink %.3f knee sink %.3f plant float %.3f | body height error %.2f | drift %.4f | flex %.0f | pelvis pop %.3f" % [
		sink, knee_sink, float_gap, off, st.get("drift", 0.0), st.flex, st.pop])

func _rough_moves() -> void:
	var Z := Vector3.ZERO
	var B := Vector3(0, 0, -1)
	var X := Vector3(1, 0, 0)
	# stairs: up facing them, strafe across, back down backwards
	var up := _stairs(1.0)
	await _course("stairs strafe + backwards", Z, func(_x: float, z: float) -> float: return up.call(z),
		[[1.0, Z, "walk", true, F], [3.5, F, "walk", true, F], [1.0, X, "walk", true, F], [1.0, -X, "walk", true, F], [4.0, B, "walk", true, F], [1.0, Z, "walk", true, F]])
	up = _stairs(1.0)
	await _course("stairs stance toggles", Z, func(_x: float, z: float) -> float: return up.call(z),
		[[1.0, F, "walk", false, Z], [0.5, F, "walk", true, Z], [0.7, F, "walk", false, Z], [0.6, F, "walk", true, Z], [0.8, Z, "walk", true, Z], [0.8, Z, "walk", false, Z], [1.5, Z, "walk", true, Z]])
	up = _stairs(1.0)
	await _course("stairs run into crouch", Vector3(0, 0, -1.5), func(_x: float, z: float) -> float: return up.call(z),
		[[1.2, F, "run", false, Z], [1.0, F, "run", true, Z], [1.5, Z, "walk", true, Z]])
	# side slope: the floor tilts left to right
	_new_world()
	var a := deg_to_rad(18.0)
	var body := StaticBody3D.new()
	var shape := CollisionShape3D.new()
	shape.shape = BoxShape3D.new()
	shape.shape.size = Vector3(12, 0.4, 12)
	body.add_child(shape)
	body.rotation.z = a
	body.position = Vector3(sin(a), -cos(a), 0) * 0.2
	world.add_child(body)  # not listed in boxes: it is the floor
	var side := func(x: float, _z: float) -> float: return x * tan(a)
	await _course("side slope 18", Z, side,
		[[1.5, Z, "walk", true, Z], [2.0, F, "walk", true, Z], [1.5, X, "walk", true, Z], [1.5, -X, "walk", true, Z], [1.5, Z, "walk", true, X], [1.5, Z, "walk", true, B], [1.5, B, "walk", true, Z], [1.0, Z, "walk", false, Z]])
	# uneven ground in all directions
	_new_world()
	var h := [[0.02, 0.09, 0.05, 0.11], [0.08, 0.03, 0.10, 0.01], [0.04, 0.12, 0.02, 0.07], [0.09, 0.05, 0.11, 0.03]]
	for i in 4:
		for j in 4:
			_box(Vector3(-1.2 + 0.8 * i, h[i][j] * 0.5, -1.2 + 0.8 * j), Vector3(0.8, h[i][j], 0.8))
	var tiles := func(x: float, z: float) -> float:
		var i := int(floor((x + 1.6) / 0.8))
		var j := int(floor((z + 1.6) / 0.8))
		return h[i][j] if i >= 0 and i < 4 and j >= 0 and j < 4 else 0.0
	await _course("uneven tiles 4 directions", Vector3(0, 0.02, 0), tiles,
		[[1.5, Z, "walk", true, F], [1.2, F, "walk", true, F], [2.0, X, "walk", true, F], [2.4, B, "walk", true, F], [2.0, -X, "walk", true, F], [1.5, Z, "walk", true, X], [1.5, Z, "walk", false, Z]])
