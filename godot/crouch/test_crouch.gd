extends SceneTree
## godot --headless --path godot -s crouch/test_crouch.gd [-- --fps=30]
## Pop limits are regression guards (cm change of joint velocity in one frame, checked at 60 fps only),
## not a visual approval.
var DT := 1.0 / 60.0
var failed: Array = []
var man: Node3D
var script_path := "res://crouch/ethan_crouch.gd"

func _initialize() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--fps="): DT = 1.0 / float(a.get_slice("=", 1))
	_run.call_deferred()

static func dir(deg: float) -> Vector3:
	return Vector3(sin(deg_to_rad(deg)), 0, cos(deg_to_rad(deg)))

func _p(n: String) -> Vector3:
	var s: Skeleton3D = man.skeleton
	return s.global_transform * s.get_bone_global_pose(s.find_bone(n)).origin

func _gap() -> float:
	var best := 9.0
	for a in [["calf_l", "foot_l"], ["foot_l", "ball_l"]]:
		for b in [["calf_r", "foot_r"], ["foot_r", "ball_r"]]:
			var p := Geometry3D.get_closest_points_between_segments(_p(a[0]), _p(a[1]), _p(b[0]), _p(b[1]))
			best = minf(best, p[0].distance_to(p[1]))
	return best

# step: [seconds, move angle|null, gait, crouch, face angle|null]
func _case(label: String, steps: Array) -> void:
	man = load(script_path).new()
	root.add_child(man)
	var prev := {}
	var slide: Array = []
	var gap := 9.0
	var low := 9.0
	var pop := {"calf_l": 0.0, "calf_r": 0.0, "foot_l": 0.0, "foot_r": 0.0, "pelvis": 0.0, "head": 0.0}
	var head_top := 0.0
	var drift := 0.0
	var held := {}
	var flex := 0.0
	for s: Array in steps:
		for i in int(s[0] / DT):
			man.move_dir = Vector3.ZERO if s[1] == null else dir(s[1])
			man.gait = s[2]
			man.crouch = s[3]
			man.face_dir = Vector3.ZERO if s[4] == null else dir(s[4])
			man.step(DT)
			gap = minf(gap, _gap())
			for k in ["l", "r"]:
				flex = maxf(flex, rad_to_deg((_p("calf_" + k) - _p("thigh_" + k)).angle_to(_p("foot_" + k) - _p("calf_" + k))))
			if "feet" in man:
				for k in ["l", "r"]:
					var f: Dictionary = man.feet[k]
					if f.mode == "plant":
						var off := _p("foot_" + k).distance_to(f.pos)
						if held.has(k): drift = maxf(drift, _p("foot_" + k).distance_to(held[k]) / DT)
						held[k] = _p("foot_" + k)
						drift = maxf(drift, off)
					else:
						held.erase(k)
			for b in ["ball_l", "ball_r"]:
				var p := _p(b)
				low = minf(low, p.y)
				if prev.has(b) and p.y < 0.022 and prev[b].y < 0.022:
					slide.append(Vector2(p.x - prev[b].x, p.z - prev[b].z).length() / DT)
				prev[b] = p
			# sudden change of velocity, relative to the body, in cm per frame
			for n in pop:
				var rel := _p(n) - (man.skeleton.global_position as Vector3)  # the limb relative to the body
				if prev.has(n + "v"):
					var vel: Vector3 = rel - prev[n]
					pop[n] = maxf(pop[n], (vel - prev[n + "v"]).length() * 100.0)
					prev[n + "v"] = vel
				else:
					prev[n + "v"] = rel - prev.get(n, rel)
				prev[n] = rel
			if s[3] and i * DT > 1.0: head_top = maxf(head_top, _p("head").y + 0.15)
	slide.sort()
	var worst := 0.0
	for n in pop: worst = maxf(worst, pop[n])
	var p95: float = slide[int(slide.size() * 0.95)] if slide else 0.0
	var knee_pop := maxf(pop.calf_l, pop.calf_r)
	var sprint := label.begins_with("sprint")
	var bad: Array = []
	if p95 > 0.05: bad.append("slide")
	if drift > 0.005: bad.append("plant drift")
	if gap < 0.09: bad.append("legs")
	if low < -0.001: bad.append("floor")
	if DT < 0.02 and knee_pop > (18.0 if sprint else 9.0): bad.append("knee pop")
	if flex > 150.0: bad.append("knee over-flex")
	if head_top > 1.36: bad.append("too tall")
	if bad: failed.append(label)
	print("%-24s %s | slide p95 %.3f max %.2f | drift %.4f | gap %.3f | knee flex %3.0f | pop knee %4.1f foot %4.1f | top %.2f %s" % [
		label, "FAIL" if bad else "ok  ", p95, slide[-1] if slide else 0.0, drift, gap, flex, knee_pop, maxf(pop.foot_l, pop.foot_r), head_top, bad])
	man.free()

func _run() -> void:
	_case("stand<->crouch idle", [[1.0, null, "walk", false, null], [2.0, null, "walk", true, null], [2.0, null, "walk", false, null], [0.2, null, "walk", true, null], [0.3, null, "walk", false, null], [1.5, null, "walk", true, null]])
	_case("crouch start/stop x3", [[1.5, null, "walk", true, null], [1.6, 0, "walk", true, null], [1.2, null, "walk", true, null], [0.4, 0, "walk", true, null], [1.2, null, "walk", true, null], [2.0, 0, "walk", true, null], [1.5, null, "walk", true, null]])
	var strafe := [[1.5, null, "walk", true, 0]]
	for a in [0, 45, 90, 135, 180, 225, 270, 315]: strafe.append([1.6, a, "walk", true, 0])
	_case("crouch 8 directions", strafe)
	_case("crouch reversals", [[1.5, null, "walk", true, 0], [1.5, 0, "walk", true, 0], [1.5, 180, "walk", true, 0], [1.5, 90, "walk", true, 0], [1.5, 270, "walk", true, 0], [1.5, null, "walk", true, 0]])
	_case("crouch turns in place", [[1.5, null, "walk", true, null], [2.0, null, "walk", true, 90], [2.0, null, "walk", true, -90], [2.5, null, "walk", true, 90], [2.0, null, "walk", true, 135]])
	_case("crouch turning walk", [[1.0, null, "walk", true, null], [1.5, 0, "walk", true, null], [1.5, 90, "walk", true, null], [1.5, 200, "walk", true, null], [1.5, 20, "walk", true, null]])
	_case("walk<->crouch moving", [[2.0, 0, "walk", false, null], [2.0, 0, "walk", true, null], [2.0, 0, "walk", false, null], [0.4, 0, "walk", true, null], [1.5, 0, "walk", false, null]])
	_case("run<->crouch moving", [[2.0, 0, "run", false, null], [2.0, 0, "run", true, null], [2.0, 0, "run", false, null]])
	_case("sprint->crouch->stop", [[2.5, 0, "sprint", false, null], [1.5, 0, "sprint", true, null], [1.5, null, "walk", true, null], [1.5, null, "walk", false, null]])
	await _ceiling_and_arms()
	print("failed: ", failed)
	quit(1 if failed else 0)


func _ceiling_and_arms() -> void:
	man = load(script_path).new()
	root.add_child(man)
	var twin: Node3D = load("res://scripts/locomotion.gd").new()  # same commands, no crouch layer
	root.add_child(twin)
	var roof := StaticBody3D.new()
	var shape := CollisionShape3D.new()
	shape.shape = BoxShape3D.new()
	shape.shape.size = Vector3(4, 0.2, 4)
	roof.add_child(shape)
	roof.position = Vector3(0, 1.6, 0)
	man.ready_arms = 0.0
	man.collide = false
	man.follow_ground = false
	man.crouch = true
	twin.crouch = true
	var arms := 0.0
	for i in 120:
		man.step(DT)
		twin.step(DT)
		for b in ["upperarm_l", "lowerarm_l", "hand_l", "upperarm_r", "lowerarm_r", "hand_r"]:
			var k: int = man.skeleton.find_bone(b)
			var qa: Quaternion = man.skeleton.get_bone_pose_rotation(k)
			var qb: Quaternion = twin.skeleton.get_bone_pose_rotation(k)
			if qa.dot(qb) < 0.0: qb = -qb
			arms = maxf(arms, Vector4(qa.x - qb.x, qa.y - qb.y, qa.z - qb.z, qa.w - qb.w).length())
	root.add_child(roof)
	await physics_frame
	await physics_frame
	man.crouch = false
	for i in 90: man.step(DT)
	var held: bool = man.is_crouched()
	roof.free()
	await physics_frame
	await physics_frame
	for i in 120: man.step(DT)
	var rose: bool = man.amount == 0.0
	print("ceiling: stays crouched under 1.5 m clearance=%s, stands when removed=%s" % [held, rose])
	print("arms: max local rotation quaternion difference vs base = %.6f" % arms)
	if not held: failed.append("ceiling hold")
	if not rose: failed.append("ceiling release")
	if arms > 0.0001: failed.append("arms touched")
