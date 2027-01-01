extends SceneTree
## Every ordered pair of stances and speeds, and the weapon-layer hooks.
## godot --headless --path godot -s crouch/test_transitions.gd [-- --fps=30]
const Crouch := preload("res://crouch/ethan_crouch.gd")
const STATES := {"stand": [false, "walk", false], "crouch": [true, "walk", false], "crouch walk": [true, "walk", true],
	"walk": [false, "walk", true], "run": [false, "run", true], "sprint": [false, "sprint", true]}
var dt := 1.0 / 60.0
var failed: Array = []
var man: Crouch


func _initialize() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--fps="):
			dt = 1.0 / float(a.get_slice("=", 1))
	_run.call_deferred()


func _p(n: String) -> Vector3:
	var s := man.skeleton
	return s.global_transform * s.get_bone_global_pose(s.find_bone(n)).origin


func _run() -> void:
	var worst := {"slide": 0.0, "limb": 0.0, "accel": 0.0}
	for a: String in STATES:
		for b: String in STATES:
			if a == b:
				continue
			man = Crouch.new()
			root.add_child(man)
			var prev := {}
			var slide: Array[float] = []
			var limb := 0.0
			var accel := 0.0
			var gap := 9.0
			var t := 0.0
			for stage in [[a, 2.5], [b, 2.5]]:
				var cmd: Array = STATES[stage[0]]
				for i in int(stage[1] / dt):
					man.crouch = cmd[0]
					man.gait = cmd[1]
					man.move_dir = Vector3.BACK if cmd[2] else Vector3.ZERO  # Vector3.BACK is +Z
					man.step(dt)
					t += dt
					var here: Vector3 = man.skeleton.global_position
					# gait-to-gait only: starts and stops take their speed from the base clips
					if prev.has("v") and t > 2.4 and STATES[a][2] and STATES[b][2] and man.loco.state == "cycle" and prev.state == "cycle":
						accel = maxf(accel, ((here - prev.here) / dt - prev.v).length() / dt)
					if prev.has("here"):
						prev.v = (here - prev.here) / dt
					prev.here = here
					prev.state = man.loco.state
					for n in ["foot_l", "foot_r", "calf_l", "calf_r"]:
						var rel := _p(n) - here
						if prev.has(n + "v") and t > 2.4:
							# cm per frame^2, scaled to 60 fps so both frame rates compare
							limb = maxf(limb, ((rel - prev[n]) - prev[n + "v"]).length() * 100.0 * pow(1.0 / 60.0 / dt, 2.0))
						if prev.has(n):
							prev[n + "v"] = rel - prev[n]
						prev[n] = rel
					for n in ["ball_l", "ball_r"]:
						var p := _p(n)
						if prev.has(n) and p.y < 0.022 and prev[n].y < 0.022:
							slide.append(Vector2(p.x - prev[n].x, p.z - prev[n].z).length() / dt)
						prev[n] = p
					gap = minf(gap, man.loco._leg_gap())
			slide.sort()
			var p95: float = slide[int(slide.size() * 0.95)] if slide else 0.0
			worst.slide = maxf(worst.slide, p95)
			worst.limb = maxf(worst.limb, limb)
			worst.accel = maxf(worst.accel, accel)
			var moving_end: bool = STATES[b][2]
			var bad := p95 > 0.08 or gap < 0.088 or limb > 16.0 or accel > 14.0 \
				or (man.crouch != man.is_crouched()) or (moving_end and man.loco.state != "cycle")
			if bad:
				failed.append("%s>%s" % [a, b])
				print("FAIL %-24s slide %.3f  limb %.1f  accel %.1f  gap %.3f  state %s" % [a + " > " + b, p95, limb, accel, gap, man.loco.state])
			man.free()
	print("30 transitions: worst slide p95 %.3f m/s | worst limb change %.1f cm/frame (60 fps scale) | worst body accel %.1f m/s^2" % [worst.slide, worst.limb, worst.accel])
	await _hooks()
	print("failed: ", failed)
	quit(1 if failed else 0)


func _hooks() -> void:
	man = Crouch.new()
	root.add_child(man)
	var calls := [0]
	var hand := man.skeleton.find_bone("hand_r")
	var aim := Quaternion(Vector3.RIGHT, 0.4)
	man.posed.connect(func(_d: float) -> void:
		calls[0] += 1
		man.skeleton.set_bone_pose_rotation(hand, aim))
	man.ready_arms = 0.0
	man.crouch = true
	for i in 90:
		man.step(dt)
	var kept: bool = man.skeleton.get_bone_pose_rotation(hand).is_equal_approx(aim)
	man.extra_reach = 0.9
	man.step(dt)
	var reach: bool = man._ahead >= 0.9
	print("weapon hooks: posed() every step=%s, pose survives=%s, extra_reach honoured=%s" % [calls[0] == 91, kept, reach])
	if calls[0] != 91 or not kept or not reach:
		failed.append("weapon hooks")
	man.free()
