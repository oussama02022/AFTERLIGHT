extends SceneTree
## Sharp turns at a walk and at a tactical walk, over every phase of the stride:
##   godot --headless --path godot -s crouch/test_walk_turns.gd [-- --fps=30]
## Worst change of foot / knee velocity (cm per frame, character space), closest approach of the two
## shins, and the ground speed kept through the turn.

const Crouch := preload("res://crouch/ethan_crouch.gd")
## name: [gait, degrees, facing ("" = none, "move" = faces where it goes)]
const CASES := {
	"walk, turn 45": ["walk", 45.0, ""],
	"walk, turn 90": ["walk", 90.0, ""],
	"walk, turn 180": ["walk", 180.0, ""],
	"walk, turn -90": ["walk", -90.0, ""],
	"tactical, turn 90": ["tactical", 90.0, ""],
	"tactical, turn 180": ["tactical", 180.0, ""],
	"tactical, turn 180 facing": ["tactical", 180.0, "move"],
}
## [foot, knee] per frame rate. The same cases measured foot 16-26 at 30 fps and 10-16 at 60 before the fix.
const LIMIT := {30: [12.0, 11.5], 60: [6.5, 8.5]}
const MIN_SHINS := 0.075  # m between the two knee-ankle lines

var fps := 60


func _initialize() -> void:
	_run.call_deferred()


func _one(c: Array, lead: int) -> Array:
	var man: Node3D = Crouch.new()
	root.add_child(man)
	var at := {}
	var vel := {}
	var worst := Vector2.ZERO  # foot, knee
	var shins := 9.0
	var before := 0.0
	var last := Vector3.ZERO
	for i in lead + 2 * fps:
		var aim := Vector3.BACK.rotated(Vector3.UP, deg_to_rad(c[1] if i >= lead else 0.0))
		man.gait = c[0]
		man.move_dir = aim
		man.face_dir = aim if c[2] == "move" else Vector3.ZERO
		man.step(1.0 / fps)
		var s: Skeleton3D = man.skeleton
		var p := {}
		for b in ["foot_l", "foot_r", "calf_l", "calf_r"]:
			p[b] = s.get_bone_global_pose(s.find_bone(b)).origin
			if vel.has(b) and i >= lead:
				var j: float = (p[b] - at[b] - vel[b]).length() * 100.0
				var k := 0 if b.begins_with("foot") else 1
				worst[k] = maxf(worst[k], j)
			if at.has(b):
				vel[b] = p[b] - at[b]
			at[b] = p[b]
		var here: Vector3 = s.global_position
		var speed := (here - last).length() * fps
		last = here
		# one second is a whole stride, so these are averages over it, not a single footfall
		if i >= lead - fps and i < lead:
			before += speed / fps
		if i >= lead:
			var near := Geometry3D.get_closest_points_between_segments(p.calf_l, p.foot_l, p.calf_r, p.foot_r)
			shins = minf(shins, near[0].distance_to(near[1]))
	var after := 0.0
	for i in fps:
		man.step(1.0 / fps)
		after += (man.skeleton.global_position - last).length()
		last = man.skeleton.global_position
	man.free()
	return [worst, shins, after / maxf(before, 0.01)]


func _run() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--fps="):
			fps = int(a.get_slice("=", 1))
	var failed: Array = []
	for name: String in CASES:
		var c: Array = CASES[name]
		var worst := Vector2.ZERO
		var shins := 9.0
		var kept := 9.0
		for ph in int(1.1 * fps):
			var r := _one(c, 2 * fps + ph)
			worst = worst.max(r[0])
			shins = minf(shins, r[1])
			kept = minf(kept, r[2])
		var ok: bool = worst.x <= LIMIT[fps][0] and worst.y <= LIMIT[fps][1] and shins >= MIN_SHINS and kept >= 0.9
		if not ok:
			failed.append(name)
		print("%-26s %d fps  foot %5.1f (limit %4.1f)  knee %5.1f (limit %4.1f)  shins %.3f m  speed kept %3d%%  %s"
			% [name, fps, worst.x, LIMIT[fps][0], worst.y, LIMIT[fps][1], shins, int(round(kept * 100.0)), "ok" if ok else "FAIL"])
	print("failed: ", failed)
	quit(0 if failed.is_empty() else 1)
