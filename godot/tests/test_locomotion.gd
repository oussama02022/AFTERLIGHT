extends SceneTree
## In-engine locomotion test:  godot --headless --path godot -s tests/test_locomotion.gd [-- --fps=60 --verbose]
## Foot slide: horizontal speed of a ball joint while it rests on the floor on two consecutive frames.
## Leg clearance: closest distance between the left and right shin/foot bone segments.

const LIMIT_SLIDE_P95 := 0.10   # m/s
const LIMIT_LEG := 0.085        # m between bone segments; closer than this the meshes touch

var dt := 1.0 / 60.0
var verbose := false
var results: Array = []
var man: EthanLocomotion


func _initialize() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--fps="):
			dt = 1.0 / float(a.trim_prefix("--fps="))
		if a == "--verbose":
			verbose = true
	_run.call_deferred()


static func dir(deg: float) -> Vector3:
	return Vector3(sin(deg_to_rad(deg)), 0, cos(deg_to_rad(deg)))


func _joint(n: String) -> Vector3:
	var s := man.skeleton
	return s.global_transform * s.get_bone_global_pose(s.find_bone(n)).origin


func _legs() -> float:
	var best := 9.0
	for a in [["calf_l", "foot_l"], ["foot_l", "ball_l"]]:
		for b in [["calf_r", "foot_r"], ["foot_r", "ball_r"]]:
			var p := Geometry3D.get_closest_points_between_segments(_joint(a[0]), _joint(a[1]), _joint(b[0]), _joint(b[1]))
			best = minf(best, p[0].distance_to(p[1]))
	return best


## steps: [seconds, move angle or null, gait, crouch, face angle or null]
func _case(label: String, steps: Array) -> void:
	man = EthanLocomotion.new()
	root.add_child(man)
	var prev := {}
	var slide: Array[float] = []
	var closest := 9.0
	var t := 0.0
	for s: Array in steps:
		for i in int(round(s[0] / dt)):
			man.move_dir = Vector3.ZERO if s[1] == null else dir(s[1])
			man.gait = s[2]
			man.crouch = s[3]
			man.face_dir = Vector3.ZERO if s[4] == null else dir(s[4])
			man.step(dt)
			t += dt
			for b in ["ball_l", "ball_r"]:
				var p := _joint(b)
				var floor_y: float = man.skeleton.get_bone_global_rest(man.skeleton.find_bone(b)).origin.y + 0.012
				if prev.has(b) and p.y < floor_y and prev[b].y < floor_y:
					var v := Vector2(p.x - prev[b].x, p.z - prev[b].z).length() / dt
					slide.append(v)
					if verbose and v > 0.4:
						print("  slide %.2f m/s %s t=%.2f %s %s" % [v, b, t, man.state, label])
				prev[b] = p
			var gap := _legs()
			if verbose and gap < LIMIT_LEG and gap < closest:
				print("  legs %.3f t=%.2f %s %s" % [gap, t, man.state, label])
			closest = minf(closest, gap)
	slide.sort()
	var n := slide.size()
	results.append({"label": label, "p95": slide[int(n * 0.95)] if n else 0.0, "max": slide[-1] if n else 0.0,
		"legs": closest, "state": man.state, "speed": man.velocity.length()})
	man.free()


func _run() -> void:
	_cases()
	_report()


func _cases() -> void:
	for g in ["walk", "tactical", "run", "crouch"]:
		var gait: String = "walk" if g == "crouch" else g
		var c: bool = g == "crouch"
		for d in [0, 45, 90, 135, 180, -135, -90, -45]:
			_case("%s %d start-cycle-stop" % [g, d], [[1.0, null, gait, c, 0], [2.5, d, gait, c, 0], [2.0, null, gait, c, 0]])
		for pair in [[0, 90], [90, -90], [0, 180], [90, 135], [-45, 135], [180, -90]]:
			_case("%s change %d>%d" % [g, pair[0], pair[1]],
				[[1.0, null, gait, c, 0], [2.0, pair[0], gait, c, 0], [2.0, pair[1], gait, c, 0], [2.8, null, gait, c, 0]])
	for g in ["walk", "tactical", "run", "sprint"]:
		for a in [90, -90, 180, 135]:
			_case("%s free turn %d" % [g, a], [[0.5, null, g, false, null], [2.0, 0, g, false, null], [2.5, a, g, false, null], [2.0, null, g, false, null]])
	for a in [90, -90, 180, -135]:
		_case("turn in place %d" % a, [[0.5, null, "walk", false, 0], [2.5, null, "walk", false, a], [0.5, null, "walk", false, a]])
	_case("gait changes", [[0.5, null, "walk", false, null], [2.0, 0, "walk", false, null], [2.0, 0, "run", false, null],
		[2.0, 0, "sprint", false, null], [1.5, 0, "tactical", false, null], [2.0, null, "walk", false, null]])
	_case("taps", [[0.5, null, "walk", false, null], [0.15, 0, "walk", false, null], [0.6, null, "walk", false, null],
		[0.6, 0, "run", false, null], [0.2, null, "run", false, null], [0.3, 180, "run", false, null], [2.5, null, "walk", false, null]])


func _report() -> void:
	var failed := 0
	var worst_p95 := 0.0
	var worst_legs := 9.0
	for r in results:
		var bad: bool = r.p95 > LIMIT_SLIDE_P95 or r.legs < LIMIT_LEG or r.state != "idle" and not str(r.label).begins_with("turn")
		worst_p95 = maxf(worst_p95, r.p95)
		worst_legs = minf(worst_legs, r.legs)
		if bad:
			failed += 1
			print("FAIL %-28s slide p95 %.2f max %.2f m/s  legs %.3f m  end=%s" % [r.label, r.p95, r.max, r.legs, r.state])
	print("cases %d  failed %d  worst p95 slide %.2f m/s  closest legs %.3f m" % [results.size(), failed, worst_p95, worst_legs])
	quit(1 if failed else 0)
