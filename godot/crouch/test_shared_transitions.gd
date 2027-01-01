extends SceneTree
## Transitions the locomotion system and the crouch layer share, swept over every frame phase of the stride:
##   godot --headless --path godot -s crouch/test_shared_transitions.gd [-- --fps=30]
## Measures the worst change of knee / foot velocity (cm per frame, character space).

const Crouch := preload("res://crouch/ethan_crouch.gd")
## [gait, moving, crouch]
const IDLE := ["walk", false, false]
const SPRINT := ["sprint", true, false]
## name: [from, to, seconds of lead, seconds of phases to sweep, seconds watched]
const CASES := {
	"idle > sprint": [IDLE, SPRINT, 1.0, 0.2, 1.6],
	"crouched walk > sprint": [["walk", false, true], SPRINT, 1.2, 0.2, 1.6],
	"sprint > stop": [SPRINT, IDLE, 2.0, 0.6, 1.6],
	"sprint > crouched stop": [SPRINT, ["sprint", false, true], 2.0, 0.6, 1.8],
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
		man.move_dir = Vector3.BACK if order[1] else Vector3.ZERO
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
		var ok: bool = worst.x <= LIMIT_FOOT[fps] and worst.y <= LIMIT_KNEE[fps]
		if not ok:
			failed.append(name)
		print("%-24s %d fps  foot %5.1f (limit %4.1f)  knee %5.1f (limit %4.1f)  %s"
			% [name, fps, worst.x, LIMIT_FOOT[fps], worst.y, LIMIT_KNEE[fps], "ok" if ok else "FAIL"])
	print("failed: ", failed)
	quit(0 if failed.is_empty() else 1)
