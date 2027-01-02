extends SceneTree
## Transitions the locomotion system and the crouch layer share, swept over every frame phase of the stride:
##   godot --headless --path godot -s crouch/test_shared_transitions.gd [-- --fps=30]
## Measures the worst change of knee / foot velocity (cm per frame, character space).

const Crouch := preload("res://crouch/ethan_crouch.gd")
## [gait, moving, crouch]
const IDLE := ["walk", false, false]
const SPRINT := ["sprint", true, false]
const WALK := ["walk", true, false]
const RUN := ["run", true, false]
## A fourth entry in an order is the movement direction in degrees (default: straight ahead).
## name: [from, to, seconds of lead, seconds of phases to sweep, seconds watched, own limits or nothing]
const CASES := {
	"idle > sprint": [IDLE, SPRINT, 1.0, 0.2, 1.6],
	"crouched walk > sprint": [["walk", false, true], SPRINT, 1.2, 0.2, 1.6],
	"sprint > stop": [SPRINT, IDLE, 2.0, 0.6, 1.6],
	"sprint > crouched stop": [SPRINT, ["sprint", false, true], 2.0, 0.6, 1.8],
	# own limits: [foot 30, knee 30, foot 60, knee 60]
	"walk > run": [WALK, RUN, 2.0, 1.1, 1.6, [14.5, 16.0, 5.8, 9.5]],
	"walk > sprint": [WALK, SPRINT, 2.0, 1.1, 1.6, [14.5, 17.0, 5.8, 9.5]],
	"sprint, turn 90": [SPRINT, ["sprint", true, false, 90], 2.0, 0.6, 1.8, [12.5, 16.5, 6.5, 8.5]],
	"sprint, turn 180": [SPRINT, ["sprint", true, false, 180], 2.0, 0.6, 1.8, [12.5, 16.5, 6.5, 8.5]],
}
const LIMIT_FOOT := {30: 13.0, 60: 6.5}
const LIMIT_KNEE := {30: 19.0, 60: 11.0}

var fps := 60


func _initialize() -> void:
	_run.call_deferred()


func _one(c: Array, lead: int) -> Vector2:
	var man: Node3D = Crouch.new()
	root.add_child(man)
	var at := {}
	var vel := {}
	var worst := Vector2.ZERO  # foot, knee
	for i in lead + int(c[4] * fps):
		var order: Array = c[0] if i < lead else c[1]
		man.gait = order[0]
		var aim := Vector3.BACK.rotated(Vector3.UP, deg_to_rad(order[3] if order.size() > 3 else 0))
		man.move_dir = aim if order[1] else Vector3.ZERO
		man.crouch = order[2]
		man.step(1.0 / fps)
		var s: Skeleton3D = man.skeleton
		for b in ["foot_l", "foot_r", "calf_l", "calf_r"]:
			var p: Vector3 = s.global_transform * s.get_bone_global_pose(s.find_bone(b)).origin - s.global_position
			if vel.has(b) and i >= lead - 2:
				var j: float = (p - at[b] - vel[b]).length() * 100.0
				var k := 0 if b.begins_with("foot") else 1
				worst[k] = maxf(worst[k], j)
			if at.has(b):
				vel[b] = p - at[b]
			at[b] = p
	man.free()
	return worst


func _run() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--fps="):
			fps = int(a.get_slice("=", 1))
	var failed: Array = []
	for name: String in CASES:
		var c: Array = CASES[name]
		var worst := Vector2.ZERO
		for ph in int(c[3] * fps):
			worst = worst.max(_one(c, int(round(c[2] * fps)) + ph))
		var limit := Vector2(LIMIT_FOOT[fps], LIMIT_KNEE[fps])
		if c.size() > 5:
			limit = Vector2(c[5][0], c[5][1]) if fps == 30 else Vector2(c[5][2], c[5][3])
		var ok: bool = worst.x <= limit.x and worst.y <= limit.y
		if not ok:
			failed.append(name)
		print("%-24s %d fps  foot %5.1f (limit %4.1f)  knee %5.1f (limit %4.1f)  %s"
			% [name, fps, worst.x, limit.x, worst.y, limit.y, "ok" if ok else "FAIL"])
	print("failed: ", failed)
	quit(0 if failed.is_empty() else 1)
