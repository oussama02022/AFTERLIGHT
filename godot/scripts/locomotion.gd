class_name EthanLocomotion
extends Node3D
## Ethan locomotion on the clips baked by tools/loco/bake.py: phase-synced 8-way blending,
## start / stop / turn clips and a foot lock. tools/loco/controller.py is the testable twin.

const GLB := "res://ethan_loco/ethan_loco.glb"
const META := "res://ethan_loco/loco_clips.json"
const GAIT := {"walk": "Walk", "tactical": "Tac", "run": "Run", "sprint": "Sprint", "crouch": "Crouch"}
const DIRS := ["F", "FL", "L", "BL", "B", "BR", "R", "FR"]
const TURN_RATE := 3.2   # rad/s while moving
const ANGLE_RATE := 4.0  # rad/s, movement direction change

# commands
var move_dir := Vector3.ZERO  # world space, zero = stand
var gait := "walk"            # walk | tactical | run | sprint
var crouch := false
var face_dir := Vector3.ZERO  # non-zero = keep facing this way (strafe)

var state := "idle"           # idle start cycle stop turn level
var heading := 0.0
var velocity := Vector3.ZERO
var skeleton: Skeleton3D

var _meta: Dictionary
var _gaits: Dictionary
var _clips := {}
var _clip := "Idle"
var _t := 0.0
var _phase := 0.0
var _gait := "Walk"
var _angle := 0.0
var _crouched := false
var _lead := "L"
var _stop_pending := false
var _turn_from := 0.0
var _turn_scale := 1.0
var _fade := {}
var _last := {}
var _fade_t := 0.0
var _fade_len := 0.2
var _lock := {"l": null, "r": null}
var _off := {"l": Vector3.ZERO, "r": Vector3.ZERO}
var _bone := {}


func _ready() -> void:
	var data: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(META))
	_meta = data["clips"]
	_gaits = data["gaits"]
	var model: Node3D = load(GLB).instantiate()
	add_child(model)
	skeleton = model.find_children("*", "Skeleton3D", true, false)[0]
	var player: AnimationPlayer = model.find_children("*", "AnimationPlayer", true, false)[0]
	for i in skeleton.get_bone_count():
		_bone[skeleton.get_bone_name(i)] = i
	for clip_name in player.get_animation_list():
		var animation := player.get_animation(clip_name)
		var rot := {}
		var pelvis := -1
		for track in animation.get_track_count():
			var bone: int = skeleton.find_bone(animation.track_get_path(track).get_concatenated_subnames())
			if bone < 0:
				continue
			if animation.track_get_type(track) == Animation.TYPE_ROTATION_3D:
				rot[bone] = track
			elif animation.track_get_type(track) == Animation.TYPE_POSITION_3D and bone == _bone["pelvis"]:
				pelvis = track
		_clips[String(clip_name)] = {"animation": animation, "rot": rot, "pelvis": pelvis}
	player.active = false


func _sample(clip_name: String, time: float) -> Dictionary:
	var clip: Dictionary = _clips[clip_name]
	var info: Dictionary = _meta[clip_name]
	var animation: Animation = clip["animation"]
	var seconds: float = info["seconds"]
	var at := fposmod(time, seconds) if info["loop"] else clampf(time, 0.0, seconds)
	var q: Array[Quaternion] = []
	for i in skeleton.get_bone_count():
		q.append(skeleton.get_bone_rest(i).basis.get_rotation_quaternion())
	for bone in clip["rot"]:
		q[bone] = animation.rotation_track_interpolate(clip["rot"][bone], at)
	var pelvis: Vector3 = skeleton.get_bone_rest(_bone["pelvis"]).origin
	if clip["pelvis"] >= 0:
		pelvis = animation.position_track_interpolate(clip["pelvis"], at)
	var contacts: Array = info["contacts"]
	var c: Array = contacts[mini(roundi(at * 30.0), contacts.size() - 1)]
	return {"q": q, "p": pelvis, "c": Vector2(c[0], c[1])}


func _mix(a: Dictionary, b: Dictionary, w: float) -> Dictionary:
	var q: Array[Quaternion] = []
	for i in a["q"].size():
		q.append(a["q"][i].slerp(b["q"][i], w))
	return {"q": q, "p": a["p"].lerp(b["p"], w), "c": a["c"].lerp(b["c"], w)}


func _root_at(clip_name: String, time: float) -> Vector3:  # x, z, yaw in degrees
	var path: Array = _meta[clip_name]["root"]
	var x := clampf(time * 30.0, 0.0, path.size() - 1)
	var i := mini(int(x), path.size() - 2)
	var a := Vector3(path[i][0], path[i][1], path[i][2])
	return a.lerp(Vector3(path[i + 1][0], path[i + 1][1], path[i + 1][2]), x - i)


func _cycle_blend() -> Array:
	if _gait == "Sprint":
		return [["Sprint_F", 1.0]]
	var k := int(floor(fposmod(_angle, TAU) / (PI / 4.0))) % 8
	var w := fposmod(_angle, PI / 4.0) / (PI / 4.0)
	return [["%s_%s" % [_gait, DIRS[k]], 1.0 - w], ["%s_%s" % [_gait, DIRS[(k + 1) % 8]], w]]


func _nearest() -> String:
	return "F" if _gait == "Sprint" else DIRS[posmod(roundi(_angle / (PI / 4.0)), 8)]


func _go(next: String, clip := "", fade := 0.2) -> void:
	_fade = _last
	_fade_t = 0.0
	_fade_len = fade
	state = next
	_clip = clip
	_t = 0.0


func _idle_clip() -> String:
	return "Crouch_Idle" if _crouched else "Idle"


func _period() -> float:
	return _gaits[_gait]["cycle_s"]


static func _toward(a: float, b: float, amount: float) -> float:
	return a + clampf(angle_difference(a, b), -amount, amount)


func _move_root(old: Vector3, new: Vector3) -> void:
	position += Basis(Vector3.UP, heading) * Vector3(new.x - old.x, 0.0, new.y - old.y)


func step(dt: float) -> void:
	var moving := move_dir.length() > 0.1
	var strafing := face_dir.length() > 0.1
	var move_yaw := atan2(move_dir.x, move_dir.z) if moving else heading
	var face_yaw := atan2(face_dir.x, face_dir.z) if strafing else move_yaw
	var rel := angle_difference(heading, move_yaw)
	var want: String = GAIT["crouch" if crouch else gait]
	if want == "Sprint" and (strafing or absf(rel) > deg_to_rad(50)):
		want = "Run"
	var start_position := position

	if state == "idle":
		if crouch != _crouched:
			_go("level", "Crouch_Enter" if crouch else "Crouch_Exit", 0.15)
			_crouched = crouch
		elif moving and (strafing or absf(rel) <= deg_to_rad(110)):
			_gait = want
			_angle = 0.0 if want == "Sprint" else rel
			_go("start", "Start_%s_%s" % [_gait, _nearest()], 0.15)
			_stop_pending = false
		elif absf(angle_difference(heading, face_yaw)) > deg_to_rad(50):
			var diff := angle_difference(heading, face_yaw)
			var degrees := 180 if absf(diff) > deg_to_rad(135) else 90
			var clip := "%sTurn_%s%d" % ["Crouch_" if crouch else "", "L" if diff > 0 else "R", degrees]
			_go("turn", clip, 0.12)
			_turn_from = heading
			_turn_scale = absf(diff) / deg_to_rad(degrees)
		elif not moving:
			heading = _toward(heading, face_yaw, 2.0 * dt)

	if state == "level":
		_t += dt
		if _t >= _meta[_clip]["seconds"]:
			_go("idle", _idle_clip(), 0.15)
	elif state == "turn":
		_t += dt * 1.25
		heading = _turn_from + deg_to_rad(_root_at(_clip, _t).z) * _turn_scale
		var seconds: float = _meta[_clip]["seconds"]
		if _t >= seconds or (moving and _t > 0.75 * seconds):
			_go("idle", _idle_clip(), 0.2)
	elif state == "start":
		var old := _root_at(_clip, _t)
		_t += dt
		heading = _toward(heading, face_yaw, TURN_RATE * dt)
		_move_root(old, _root_at(_clip, _t))
		var seconds: float = _meta[_clip]["seconds"]
		if not moving:
			_stop_pending = true
		if _stop_pending and not moving and _t < 0.45 * seconds:
			_go("idle", _idle_clip(), 0.35)
		elif _t >= seconds:
			var end: float = _meta[_clip]["end_phase"]
			_phase = fposmod(end + (_t - seconds) / _period(), 1.0)
			var direction: String = _clip.get_slice("_", 2)
			_angle = 0.0 if _gait == "Sprint" else wrapf(DIRS.find(direction) * PI / 4.0, -PI, PI)
			_go("cycle", "", 0.1)
	elif state == "cycle":
		if crouch != _crouched or (moving and want != _gait):
			_crouched = crouch
			if want == "Sprint":
				_angle = 0.0
			_gait = want
			_fade = _last
			_fade_t = 0.0
			_fade_len = 0.3
		heading = _toward(heading, face_yaw, TURN_RATE * dt)
		if moving and _gait != "Sprint":
			_angle = wrapf(_toward(_angle, angle_difference(heading, move_yaw), ANGLE_RATE * dt), -PI, PI)
		var old_phase := _phase
		_phase = fposmod(_phase + dt / _period(), 1.0)
		var v := Vector2.ZERO
		for item in _cycle_blend():
			var natural: Array = _meta[item[0]]["velocity"]
			v += Vector2(natural[0], natural[1]) * item[1]
		position += Basis(Vector3.UP, heading) * Vector3(v.x, 0.0, v.y) * dt
		_stop_pending = not moving
		var crossed := _phase < old_phase or (old_phase < 0.5 and _phase >= 0.5)
		if _stop_pending and crossed:
			_lead = "L" if _phase < old_phase else "R"
			var over := fposmod(_phase, 0.5) * _period()
			_go("stop", "Stop_%s_%s_%s" % [_gait, _nearest(), _lead], 0.12)
			_t = over
	elif state == "stop":
		var old := _root_at(_clip, _t)
		_t += dt
		_move_root(old, _root_at(_clip, _t))
		if moving:
			_phase = fposmod((0.0 if _lead == "L" else 0.5) + _t / _period(), 1.0)
			_go("cycle", "", 0.4)
		elif _t >= _meta[_clip]["seconds"]:
			_go("idle", _idle_clip(), 0.25)
	if state == "idle":
		_t += dt
		_clip = _idle_clip()

	var pose: Dictionary
	if state == "cycle":
		var items := _cycle_blend()
		var first: String = items[0][0]
		pose = _sample(first, _phase * _meta[first]["seconds"])
		for i in range(1, items.size()):
			var other: String = items[i][0]
			pose = _mix(pose, _sample(other, _phase * _meta[other]["seconds"]), items[i][1])
	else:
		pose = _sample(_clip, _t)
	if not _fade.is_empty():
		_fade_t += dt
		var u := minf(_fade_t / _fade_len, 1.0)
		if u < 1.0:
			var from := {"q": _fade["q"], "p": _fade["p"], "c": pose["c"]}
			pose = _mix(from, pose, u * u * (3.0 - 2.0 * u))
		else:
			_fade = {}
	_last = pose
	velocity = (position - start_position) / dt
	rotation.y = heading
	_apply(pose)
	_foot_lock(pose["c"], dt)


func _apply(pose: Dictionary) -> void:
	for i in skeleton.get_bone_count():
		skeleton.set_bone_pose_rotation(i, pose["q"][i])
	skeleton.set_bone_pose_position(_bone["pelvis"], pose["p"])


func _set_global_basis(bone: int, basis: Basis) -> void:
	var parent := skeleton.get_bone_global_pose(skeleton.get_bone_parent(bone)).basis
	skeleton.set_bone_pose_rotation(bone, (parent.inverse() * basis).get_rotation_quaternion())


## Keep planted feet fixed in the world through blends and turns, and stop the legs crossing.
func _foot_lock(contact: Vector2, dt: float) -> void:
	var turn := Basis(Vector3.UP, heading)
	var natural := {}
	var planted := {"l": contact.x >= 0.5, "r": contact.y >= 0.5}
	for s in ["l", "r"]:
		natural[s] = position + turn * skeleton.get_bone_global_pose(_bone["ball_" + s]).origin
	for s in ["l", "r"]:
		if planted[s]:
			if _lock[s] == null:
				_lock[s] = natural[s] + _off[s]
			var off: Vector3 = (_lock[s] - natural[s]) * Vector3(1, 0, 1)
			if off.length() > 0.6:
				_lock[s] = null
				off = _off[s]
			_off[s] = off
		else:
			_lock[s] = null
			_off[s] *= exp(-dt / 0.07)
	var push := {"l": Vector3.ZERO, "r": Vector3.ZERO}
	for s in ["l", "r"]:
		var o: String = "r" if s == "l" else "l"
		if planted[s]:
			continue
		var gap: Vector3 = (natural[s] + _off[s] - natural[o] - _off[o]) * Vector3(1, 0, 1)
		var distance := gap.length()
		if distance < 0.23:
			var away := gap + turn * Vector3(0.10 if s == "l" else -0.10, 0, 0)
			push[s] = away.normalized() * (0.23 - distance) * (1.0 if planted[o] else 0.5)
	for s in ["l", "r"]:
		var total: Vector3 = _off[s] + push[s]
		var sink := maxf(0.0, 0.008 - skeleton.get_bone_global_pose(_bone["ball_" + s]).origin.y)
		if total.length() < 0.0001 and sink < 0.0001:
			continue
		var hip: int = _bone["thigh_" + s]
		var knee: int = _bone["calf_" + s]
		var foot: int = _bone["foot_" + s]
		var hip_pose := skeleton.get_bone_global_pose(hip)
		var knee_pose := skeleton.get_bone_global_pose(knee)
		var foot_pose := skeleton.get_bone_global_pose(foot)
		var h := hip_pose.origin
		var k := knee_pose.origin
		var a := foot_pose.origin
		var goal := a + turn.inverse() * total + Vector3(0, sink, 0)
		var la := h.distance_to(k)
		var lb := k.distance_to(a)
		var line := goal - h
		var d := clampf(line.length(), absf(la - lb) + 0.02, (la + lb) * 0.9995)
		var n := line.normalized()
		var along := (la * la - lb * lb + d * d) / (2.0 * d)
		var side := ((k - h) - n * (k - h).dot(n)).normalized()
		var k2 := h + n * along + side * sqrt(maxf(la * la - along * along, 0.0))
		var a2 := h + n * d
		var r1 := Basis(Quaternion((k - h).normalized(), (k2 - h).normalized()))
		var r2 := Basis(Quaternion((r1 * (a - k)).normalized(), (a2 - k2).normalized()))
		_set_global_basis(hip, r1 * hip_pose.basis)
		_set_global_basis(knee, r2 * r1 * knee_pose.basis)
		_set_global_basis(foot, foot_pose.basis)
