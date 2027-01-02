extends "res://tests/test_locomotion.gd"
## Knee / foot snaps over the same cases as test_locomotion.gd:
##   godot --headless --path godot -s tests/test_joint_snaps.gd [-- --verbose]
## Joint positions are taken in the character's own space, so walking itself is not counted.
## Passes while the worst frame of each gait stays under its ceiling; the comfort count is information.
## A "snap" is a change of joint velocity: |p(t) - 2 p(t-T) + p(t-2T)| in centimetres.
## The number depends on T, and no single factor converts it: for smooth motion it grows with T^2, for a
## velocity jump with T, for a teleport not at all. So two readings are taken:
##   * per rendered frame (T = dt), with its own ceilings for 60 and 30 fps;
##   * over a fixed T = 1/30 s at either rate, with ONE set of ceilings, so 30 and 60 are compared like for like
##     (at 30 fps this is the per-frame reading, so 30 fps must pass both sets).
## These are regression guards set just above what is measured, not biomechanical standards.
## The comfort counts are 60 fps figures and are only reported there.

const LIMIT_KNEE := {"walk": 4.0, "tactical": 4.0, "crouch": 4.0, "run": 6.0, "sprint": 8.0, "other": 6.0}
const LIMIT_FOOT := {"walk": 7.0, "tactical": 7.0, "crouch": 7.0, "run": 11.0, "sprint": 14.0, "other": 11.0}

# Regression ceilings for the single worst frame of each gait, just above what is measured today.
const CEIL_KNEE := {"walk": 10.0, "tactical": 8.0, "crouch": 6.0, "run": 10.0, "sprint": 8.0, "other": 11.0}
const CEIL_FOOT := {"walk": 9.5, "tactical": 8.0, "crouch": 7.0, "run": 8.5, "sprint": 5.5, "other": 9.0}
const CEIL_KNEE_30 := {"walk": 12.0, "tactical": 11.5, "run": 13.5, "crouch": 10.5, "sprint": 15.5, "other": 14.0}
const CEIL_FOOT_30 := {"walk": 13.5, "tactical": 12.5, "run": 15.5, "crouch": 13.0, "sprint": 11.5, "other": 13.5}
const CEIL_KNEE_WINDOW := {"walk": 15.5, "tactical": 12.0, "run": 15.0, "crouch": 11.5, "sprint": 15.5, "other": 15.0}
const CEIL_FOOT_WINDOW := {"walk": 15.5, "tactical": 12.0, "run": 18.0, "crouch": 13.5, "sprint": 11.5, "other": 15.5}

var snaps: Array = []


func _case(label: String, steps: Array) -> void:
	man = EthanLocomotion.new()
	root.add_child(man)
	var hist := {}
	var worst := {"knee": 0.0, "foot": 0.0, "knee_at": "", "foot_at": ""}
	var over := {"knee": 0, "foot": 0}
	var stride := maxi(1, int(round(1.0 / (dt * 30.0))))  # frames in 1/30 s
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
					if h.size() > 2 * stride + 1:
						h.pop_front()
					hist[key] = h
					if h.size() == 2 * stride + 1:
						var w: float = (h[-1] - 2.0 * h[-1 - stride] + h[0]).length() * 100.0
						worst[part[0] + "_w"] = maxf(worst.get(part[0] + "_w", 0.0), w)
					if h.size() >= 3:
						var a: float = (h[-1] - 2.0 * h[-2] + h[-3]).length() * 100.0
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
			b[p + "_w"] = maxf(b.get(p + "_w", 0.0), r.worst[p + "_w"])
	var bad := 0
	for k in by:
		var b: Dictionary = by[k]
		bad += b.over_knee + b.over_foot
		print("%-9s knee worst %5.1f cm (over limit %4d)  foot worst %5.1f cm (over %4d)  | over 1/30 s: knee %5.1f foot %5.1f" % [k, b.knee, b.over_knee, b.foot, b.over_foot, b.knee_w, b.foot_w])
		if verbose:
			print("    knee: ", b.knee_at, "\n    foot: ", b.foot_at)
	var slow := dt > 1.0 / 45.0
	var ceil_knee: Dictionary = CEIL_KNEE_30 if slow else CEIL_KNEE
	var ceil_foot: Dictionary = CEIL_FOOT_30 if slow else CEIL_FOOT
	var regressed: Array = []
	for k in by:
		if by[k].knee > ceil_knee[k] or by[k].foot > ceil_foot[k] \
				or by[k].knee_w > CEIL_KNEE_WINDOW[k] or by[k].foot_w > CEIL_FOOT_WINDOW[k]:
			regressed.append(k)
	if not slow:
		print("frames over comfort limit: %d" % bad)
	print("joint snaps: ", "PASS" if regressed.is_empty() else "FAIL " + str(regressed))
	quit(0 if regressed.is_empty() else 1)
