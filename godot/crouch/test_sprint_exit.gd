extends SceneTree
## Leaving a sprint for run / walk must not jolt the feet, whichever part of the stride the key comes up in.
## godot --headless --path godot -s crouch/test_sprint_exit.gd
## A jolt is the change of a foot's velocity in one frame, in the character's own space (cm).
const Crouch := preload("res://crouch/ethan_crouch.gd")
# ceilings just above what is measured; steady sprinting alone reaches 9.9 cm (30 fps), 6.2 cm (60 fps)
const LIMIT := {"crouch layer": {30: 11.5, 60: 6.8}, "base": {30: 14.5, 60: 8.5}}


func _initialize() -> void:
	_run.call_deferred()


func _worst(kind: String, fps: int, to: String, phase: int) -> float:
	var dt := 1.0 / fps
	var man: Node3D = Crouch.new() if kind == "crouch layer" else EthanLocomotion.new()
	root.add_child(man)
	var at := {}
	var speed := {}
	var worst := 0.0
	var lead := int(round(2.0 * fps)) + phase
	for i in lead + fps:
		man.gait = "sprint" if i < lead else to
		man.move_dir = Vector3.BACK
		man.step(dt)
		var s: Skeleton3D = man.skeleton
		for bone in ["foot_l", "foot_r"]:
			var p := s.global_transform * s.get_bone_global_pose(s.find_bone(bone)).origin - s.global_position
			if speed.has(bone) and i >= lead - 2:
				worst = maxf(worst, (p - at[bone] - speed[bone]).length() * 100.0)
			if at.has(bone):
				speed[bone] = p - at[bone]
			at[bone] = p
	man.free()
	return worst


func _run() -> void:
	var failed: Array[String] = []
	for kind: String in LIMIT:
		for fps: int in LIMIT[kind]:
			for to in ["walk", "run"]:
				var worst := 0.0
				for phase in int(0.6 * fps):  # one whole sprint cycle
					worst = maxf(worst, _worst(kind, fps, to, phase))
				var ok: bool = worst <= LIMIT[kind][fps]
				print("%-12s %d fps  sprint > %-4s worst foot jolt %5.1f cm (limit %4.1f) %s" % [kind, fps, to, worst, LIMIT[kind][fps], "ok" if ok else "FAIL"])
				if not ok:
					failed.append("%s %d %s" % [kind, fps, to])
	print("failed: ", failed)
	quit(1 if failed else 0)
