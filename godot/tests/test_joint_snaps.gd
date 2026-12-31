extends "res://tests/test_locomotion.gd"
## Knee / foot snaps over the same cases as test_locomotion.gd:
##   godot --headless --path godot -s tests/test_joint_snaps.gd [-- --verbose]
## Joint positions are taken in the character's own space, so walking itself is not counted.
## A "snap" is a sudden change of joint velocity: |p(t) - 2 p(t-1) + p(t-2)| in centimetres at 60 fps.

const LIMIT_KNEE := {"walk": 4.0, "tactical": 4.0, "crouch": 4.0, "run": 6.0, "sprint": 8.0, "other": 6.0}
const LIMIT_FOOT := {"walk": 7.0, "tactical": 7.0, "crouch": 7.0, "run": 11.0, "sprint": 14.0, "other": 11.0}

var snaps: Array = []


func _case(label: String, steps: Array) -> void:
	man = EthanLocomotion.new()
	root.add_child(man)
	var hist := {}
	var worst := {"knee": 0.0, "foot": 0.0, "knee_at": "", "foot_at": ""}
	var over := {"knee": 0, "foot": 0}
	var frames := 0
	var t := 0.0
	var kind := label.get_slice(" ", 0)
	if not LIMIT_KNEE.has(kind):
		kind = "other"
	for s: Array in steps:
		for i in int(round(s[0] / dt)):
			man.move_dir = Vector3.ZERO if s[1] == null else dir(s[1])
			man.gait = s[2]
			man.crouch = s[3]
			man.face_dir = Vector3.ZERO if s[4] == null else dir(s[4])
			man.step(dt)
			t += dt
			frames += 1
			for part in [["knee", "calf"], ["foot", "foot"]]:
				for side in ["l", "r"]:
					var key: String = part[0] + side
					var p: Vector3 = man.skeleton.get_bone_global_pose(man.skeleton.find_bone(part[1] + "_" + side)).origin
					var h: Array = hist.get(key, [])
					h.append(p)
					if h.size() > 3:
						h.pop_front()
					hist[key] = h
					if h.size() == 3:
						var a: float = (h[2] - 2.0 * h[1] + h[0]).length() * 100.0
						if a > (LIMIT_KNEE if part[0] == "knee" else LIMIT_FOOT)[kind]:
							over[part[0]] += 1
						if a > worst[part[0]]:
							worst[part[0]] = a
							worst[part[0] + "_at"] = "%s %s t=%.2f %s" % [side, man.state, t, man._clip]
	snaps.append({"label": label, "kind": kind, "worst": worst, "over": over, "frames": frames})
	man.free()


func _run() -> void:
	results = []
	_cases()
	var by := {}
	for r in snaps:
		if not by.has(r.kind):
			by[r.kind] = {"knee": 0.0, "foot": 0.0, "over_knee": 0, "over_foot": 0, "knee_at": "", "foot_at": ""}
		var b: Dictionary = by[r.kind]
		for p in ["knee", "foot"]:
			b["over_" + p] += r.over[p]
			if r.worst[p] > b[p]:
				b[p] = r.worst[p]
				b[p + "_at"] = "%s | %s" % [r.label, r.worst[p + "_at"]]
	var bad := 0
	for k in by:
		var b: Dictionary = by[k]
		bad += b.over_knee + b.over_foot
		print("%-9s knee worst %5.1f cm (over limit %4d)  foot worst %5.1f cm (over %4d)" % [k, b.knee, b.over_knee, b.foot, b.over_foot])
		if verbose:
			print("    knee: ", b.knee_at, "\n    foot: ", b.foot_at)
	print("frames over limit: %d" % bad)
	quit(1 if bad else 0)
