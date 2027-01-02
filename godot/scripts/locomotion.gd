class_name EthanLocomotion
extends Node3D
## Ethan locomotion on the clips baked by tools/loco/bake.py: phase-synced 8-way blending,
## start / stop / turn clips and a foot lock. tools/loco/controller.py is the testable twin.

const GLB := "res://ethan_loco/ethan_loco.glb"
const META := "res://ethan_loco/loco_clips.json"
const GAIT := {"walk": "Walk", "tactical": "Tac", "run": "Run", "sprint": "Sprint", "crouch": "Crouch"}
const DIRS := ["F", "FL", "L", "BL", "B", "BR", "R", "FR"]
const TURN_RATE := 3.2   # rad/s while moving
const SPRINT_TURN_RATE := 2.4  # rad/s: at 5.5 m/s this is already 13 m/s^2 sideways
const ANGLE_RATE := 4.0  # rad/s, movement direction change
const STANCE_WIDTH := 0.175   # left ball stays at least this far to the left of the right one
const MIN_PLANTED := 0.125    # two planted feet closer than this (laterally): take a corrective step
const MAX_STRETCH := 0.32    # planted foot left this far behind its clip pose: take a corrective step
const TAC_MAX_STRETCH := 0.38 # tactical strafes keep a wide base; stepping early there made knees pop
const STEP_TIME := 0.3
const STEP_LIFT := 0.07
const MAX_PELVIS_DROP := 0.10
const LEG_CLEARANCE := 0.095
const WALK_PELVIS := 0.915   # m: the baked walk bobs 8 cm; flatten its peaks
const PEAK_KEPT := 0.2
const TOE_CLEARANCE := 0.022  # m: a travelling, unplanted foot passes this far above its rest height
# A gait change keeps both cycles running at the same phase and hands weight over; fading from a
# frozen snapshot stopped a 5 m/s foot dead for one frame.
const GAIT_BLEND := 0.16     # s, smoothing time of the hand-over
const BLEND_CONE := 0.8     # rad off straight ahead; sharper turns keep the pose fade, which cannot cross the legs
const REVERSE_ANGLE := 1.75  # rad: a strafe reversal sharper than this plants and restarts
# Corrections are continuous: each one has a speed limit, so it eases in and out instead of popping.
# A nearly straight leg makes the knee jump for tiny foot moves, so IK keeps it slightly bent.
const REACH_PLANNED := 0.975  # of leg length: the pelvis is lowered beyond this
const REACH_MAX := 0.985      # of leg length: hard limit of the solver
const DROP_ATTACK := 0.45    # m/s, pelvis lowering so a planted leg can still reach
const SPRINT_DROP_ATTACK := 0.35
const STEP_CARRY := 0.5        # at speed, how much a corrective step travels with the body (measured, 0..1)
const LOCK_HEIGHT := 0.05      # a ball this far above its rest height is in the air, whatever the blended contacts say
const HANDOVER_CONTACT := 0.75 # while speeding up into a run, how firm a contact must be to keep a foot
# Banking into a turn. A true balance lean at a sprint would be about 50 degrees and reads as a fall,
# so the body takes a fraction of it: hips a little, the trunk the rest, the head stays nearly level.
const LEAN_SHARE := 0.28               # of atan(lateral acceleration / g)
const LEAN_MAX := 0.23                 # rad
const LEAN_TIME := 0.24                # s, smoothing: weight shifts over a stride, it does not switch
const LEAN_SPEEDS := Vector2(1.4, 3.0)  # m/s: none walking, all of it from a run
const LEAN_HIPS := 0.3                 # share of the lean carried by the pelvis
const LEAN_SHIFT := 0.2                # m of hip travel toward the inside per rad of lean
const LEAN_BONES := {"spine_01": 0.3, "spine_02": 0.25, "spine_03": 0.15, "neck_01": -0.4, "head": -0.3}
const START_HANDOVER := 0.2    # the last part of a start is cross-faded into the cycle it leads to
const DROP_RELEASE := 0.35   # m/s, pelvis coming back up
const PUSH_RATE := 1.4       # m/s, moving a free foot out of the other leg's way
const PUSH_ACCEL := 60.0      # m/s2, walking and tactical: how sharply a free foot may be moved aside
const PUSH_SLACK := 0.02     # m, spacing shortfall that may be eased in; beyond it, push at once
const GUARD_SLACK := 0.004    # m, same for the last-resort shin guard
const RELEASE_TIME := 0.07   # s, smoothing time of a released foot returning to its clip
const UP_RATE := 0.5         # m/s, toe clearance
const SWIVEL_RATE := 5.0     # rad/s, opening a knee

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
var _weights := {}   # gait -> [weight, weight rate], while cycling
var _angle := 0.0
var _crouched := false
var _lead := "L"
var _stop_pending := false
var _swinging := false  # aim and movement are turning round together
var _side := {"l": 0.0, "r": 0.0}  # sideways room a stepping foot has been given
var _side_v := {"l": 0.0, "r": 0.0}
var lean := 0.0               # rad, positive toward the character's left
var _lean_rate := 0.0
var _lean_heading := 0.0
var _turn_from := 0.0
var _turn_scale := 1.0
var _fade := {}
var _last := {}
var _fade_t := 0.0
var _fade_len := 0.2
var _carry := []          # cycle clips still playing under a stop that is fading in
var _carry_phase := 0.0
var _lock := {"l": null, "r": null}
var _off := {"l": Vector3.ZERO, "r": Vector3.ZERO}
var _step := {"l": -1.0, "r": -1.0}   # progress of a corrective step, -1 = none
var _step_from := {"l": Vector3.ZERO, "r": Vector3.ZERO}
var _step_off := {"l": Vector3.ZERO, "r": Vector3.ZERO}
var _flatten := 0.0
var _off_v := {"l": Vector3.ZERO, "r": Vector3.ZERO}
var _drop := 0.0
var _up := {"l": 0.0, "r": 0.0}
var _swivel := {"l": 0.0, "r": 0.0}
var _ball_at := {}
var lod := 0
var _lod_meshes := [[], [], []]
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
	_add_lods(model)


## LOD1/2 meshes share the rig, so they hang on the same skeleton (bound by bone name).
func _add_lods(model: Node3D) -> void:
	_lod_meshes[0] = model.find_children("*", "MeshInstance3D", true, false)
	for level in [1, 2]:
		var other: Node3D = load("res://ethan/ethan_LOD%d.glb" % level).instantiate()
		for m: MeshInstance3D in other.find_children("*", "MeshInstance3D", true, false):
			m.get_parent().remove_child(m)
			m.owner = null
			m.visible = false
			skeleton.add_child(m)
			m.skeleton = NodePath("..")
			_lod_meshes[level].append(m)
		other.free()


func set_lod(level: int) -> void:
	if level == lod:
		return
	lod = level
	for i in 3:
		for m in _lod_meshes[i]:
			m.visible = i == level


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
	var items := []
	var total := 0.0
	for g: String in _weights:
		total += _weights[g][0]
	var k := int(floor(fposmod(_angle, TAU) / (PI / 4.0))) % 8
	var w := fposmod(_angle, PI / 4.0) / (PI / 4.0)
	for g: String in _weights:
		var share: float = _weights[g][0] / total
		if share <= 0.0:
			continue
		if g == "Sprint":
			items.append(["Sprint_F", share])
		else:
			items.append(["%s_%s" % [g, DIRS[k]], (1.0 - w) * share])
			if w > 0.0:  # straight along one direction needs one clip only
				items.append(["%s_%s" % [g, DIRS[(k + 1) % 8]], w * share])
	return items


## Critically damped hand-over of weight to `gait`; safe to interrupt at any point.
static func _blended(weights: Dictionary, gait: String, dt: float) -> Dictionary:
	if weights.size() == 1 and weights.has(gait):  # steady gait, the usual frame
		return weights
	var omega := 2.0 / GAIT_BLEND
	var x := omega * dt
	var decay := 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
	var out := {}
	if not weights.has(gait):
		weights = weights.merged({gait: [0.0, 0.0]})
	for g: String in weights:
		var goal := 1.0 if g == gait else 0.0
		var off: float = weights[g][0] - goal
		var temp: float = (weights[g][1] + omega * off) * dt
		var w := maxf(goal + (off + temp) * decay, 0.0)
		if g == gait or w >= 0.005:
			out[g] = [w, (weights[g][1] - omega * temp) * decay]
	return out


## Share of running gaits (1 = legs may straighten fully), following the blend.
func _fastness() -> float:
	if state == "idle":
		return 0.0
	if state != "cycle":
		return 1.0 if _gait == "Run" or _gait == "Sprint" else 0.0
	var fast := 0.0
	var total := 0.0
	for g: String in _weights:
		total += _weights[g][0]
		if g == "Run" or g == "Sprint":
			fast += _weights[g][0]
	return fast / total


## Forward speed the playing cycles were authored for, `ahead` seconds into the blend towards `gait`.
func cycle_speed(gait: String, ahead: float) -> float:
	var weights := _blended(_weights, gait, ahead)
	var speed := 0.0
	var total := 0.0
	for g: String in weights:
		speed += _meta[g + "_F"]["velocity"][1] * weights[g][0]
		total += weights[g][0]
	return speed / total


func _nearest() -> String:
	return "F" if _gait == "Sprint" else DIRS[posmod(roundi(_angle / (PI / 4.0)), 8)]


func _blend_pose(items: Array, phase: float) -> Dictionary:
	var first: String = items[0][0]
	var pose := _sample(first, phase * _meta[first]["seconds"])
	var mixed: float = items[0][1]
	for i in range(1, items.size()):
		var other: String = items[i][0]
		mixed += items[i][1]  # each clip's share of everything mixed so far, so the weights come out right
		pose = _mix(pose, _sample(other, phase * _meta[other]["seconds"]), items[i][1] / mixed)
	return pose


func _go(next: String, clip := "", fade := 0.2) -> void:
	_carry = []
	_fade = _last
	_fade_t = 0.0
	_fade_len = fade
	if next == "cycle":
		_weights = {_gait: [1.0, 0.0]}
	state = next
	_clip = clip
	_t = 0.0


func _idle_clip() -> String:
	return "Crouch_Idle" if _crouched else "Idle"


func _period() -> float:
	if state != "cycle":
		return _gaits[_gait]["cycle_s"]
	var period := 0.0
	var total := 0.0
	for g: String in _weights:
		period += _gaits[g]["cycle_s"] * _weights[g][0]
		total += _weights[g][0]
	return period / total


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
	# A sprint already under way stays a sprint through a sharp turn and runs an arc. Dropping to Run and
	# coming back a few frames later swung the legs out sideways and snapped them back: a jolt each way.
	var sprinting := state == "cycle" and _gait == "Sprint"
	if want == "Sprint" and (strafing or (absf(rel) > deg_to_rad(50) and not sprinting)):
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
			_go("cycle", "", 0.0)  # the end of the start already is the cycle, see START_HANDOVER
			_fade = {}
	elif state == "cycle":
		if crouch != _crouched or (moving and want != _gait):
			_crouched = crouch
			_gait = want
			var off := maxf(absf(_angle), absf(angle_difference(heading, move_yaw)))
			if off > BLEND_CONE:
				if want == "Sprint":
					_angle = 0.0
				_weights = {_gait: [1.0, 0.0]}
				_fade = _last
				_fade_t = 0.0
				_fade_len = 0.3
		_weights = _blended(_weights, _gait, dt)
		heading = _toward(heading, face_yaw, (SPRINT_TURN_RATE if _gait == "Sprint" else TURN_RATE) * dt)
		# An aim flung round takes the movement with it (walking where you look): that is a turn on an
		# arc, not a reversal, although until the body has come round it looks like one from the heading.
		var to_aim := angle_difference(face_yaw, move_yaw)
		var lag := absf(angle_difference(heading, face_yaw))
		if not (moving and strafing) or lag < 0.1 or absf(angle_difference(_angle, to_aim)) > REVERSE_ANGLE:
			_swinging = false
		elif lag > PI / 2.0:
			_swinging = true
		var reversing := moving and strafing and _gait != "Sprint" and not _swinging \
			and absf(angle_difference(_angle, angle_difference(heading, move_yaw))) > REVERSE_ANGLE
		if not reversing and (moving or _gait == "Sprint"):
			# with nothing to face, a turn is an arc walked or run forward: swinging through the side and
			# back-pedal clips while the body turned made the legs snap out and back
			var arc := _gait == "Sprint" or (_gait != "Crouch" and not strafing)
			var aim := 0.0 if arc else to_aim if _swinging else angle_difference(heading, move_yaw)
			_angle = wrapf(_toward(_angle, aim, ANGLE_RATE * dt), -PI, PI)
		var old_phase := _phase
		_phase = fposmod(_phase + dt / _period(), 1.0)
		var v := Vector2.ZERO
		for item in _cycle_blend():
			var natural: Array = _meta[item[0]]["velocity"]
			v += Vector2(natural[0], natural[1]) * item[1]
		position += Basis(Vector3.UP, heading) * Vector3(v.x, 0.0, v.y) * dt
		_stop_pending = not moving or reversing
		var crossed := _phase < old_phase or (old_phase < 0.5 and _phase >= 0.5)
		if _stop_pending and crossed:
			_lead = "L" if _phase < old_phase else "R"
			var over := fposmod(_phase, 0.5) * _period()
			var under := _cycle_blend() if _fade.is_empty() else []
			_go("stop", "Stop_%s_%s_%s" % [_gait, _nearest(), _lead], 0.12)
			_carry = under
			_carry_phase = _phase
			_t = over
	elif state == "stop":
		var old := _root_at(_clip, _t)
		_t += dt
		_move_root(old, _root_at(_clip, _t))
		var same_way := not strafing or _gait == "Sprint" \
			or absf(angle_difference(_angle, angle_difference(heading, move_yaw))) <= REVERSE_ANGLE
		if moving and same_way:
			_phase = fposmod((0.0 if _lead == "L" else 0.5) + _t / _period(), 1.0)
			_go("cycle", "", 0.4)
		elif _t >= _meta[_clip]["seconds"]:
			_go("idle", _idle_clip(), 0.25)
	if state == "idle":
		_t += dt
		_clip = _idle_clip()

	var pose: Dictionary
	if state == "cycle":
		pose = _blend_pose(_cycle_blend(), _phase)
	else:
		pose = _sample(_clip, _t)
		if state == "start":
			# hand over to the cycle while both are moving: a fade from a frozen pose stalls the swinging foot
			var seconds: float = _meta[_clip]["seconds"]
			var left := seconds - _t
			if left < START_HANDOVER:
				var ahead := "%s_%s" % [_gait, _clip.get_slice("_", 2)]
				var at := fposmod(_meta[_clip]["end_phase"] - left / _period(), 1.0)
				var u := clampf(1.0 - left / START_HANDOVER, 0.0, 1.0)
				pose = _mix(pose, _sample(ahead, at * _meta[ahead]["seconds"]), u * u * (3.0 - 2.0 * u))
	if not _fade.is_empty():
		_fade_t += dt
		var u := minf(_fade_t / _fade_len, 1.0)
		if u < 1.0:
			var source := _fade
			if not _carry.is_empty():
				source = _blend_pose(_carry, _carry_phase)
				_carry_phase = fposmod(_carry_phase + dt / _gaits[_gait]["cycle_s"], 1.0)
			var from := {"q": source["q"], "p": source["p"], "c": pose["c"]}
			pose = _mix(from, pose, u * u * (3.0 - 2.0 * u))
		else:
			_fade = {}
	_last = pose
	velocity = (position - start_position) / dt
	rotation.y = heading
	_apply(pose)
	var walking := state == "cycle" and _gait == "Walk"
	_flatten = move_toward(_flatten, 1.0 if walking else 0.0, dt / 0.25)
	_foot_lock(pose["c"], dt)
	_bank(dt)


## Bank trunk and hips into a turn. Runs after the foot lock and solves the legs back onto the
## same ankles, so the feet do not move.
func _bank(dt: float) -> void:
	var turning := angle_difference(_lean_heading, heading) / dt
	_lean_heading = heading
	var speed := velocity.length()
	var goal := 0.0
	if state == "cycle" or state == "stop":
		goal = clampf(atan(speed * turning / 9.81) * LEAN_SHARE, -LEAN_MAX, LEAN_MAX) \
			* smoothstep(LEAN_SPEEDS.x, LEAN_SPEEDS.y, speed)
	# critically damped spring, stable at any frame time
	var omega := 2.0 / LEAN_TIME
	var x := omega * dt
	var decay := 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
	var off := lean - goal
	var temp := (_lean_rate + omega * off) * dt
	_lean_rate = (_lean_rate - omega * temp) * decay
	lean = goal + (off + temp) * decay
	if absf(lean) < 0.001:
		return
	var ankles := {}
	var bases := {}
	for s in ["l", "r"]:
		ankles[s] = _point_of("foot_" + s)
		bases[s] = skeleton.get_bone_global_pose(_bone["foot_" + s]).basis
	var pelvis: int = _bone["pelvis"]
	var parent := skeleton.get_bone_global_pose(skeleton.get_bone_parent(pelvis)).basis
	var at := _point_of("pelvis") + Vector3(lean * LEAN_SHIFT, 0.0, 0.0)
	# lower the hips as far as both legs need to still reach their ankles
	var drop := 0.0
	for s in ["l", "r"]:
		var hip := _point_of("thigh_" + s)
		var reach := maxf(hip.distance_to(ankles[s]),
			(hip.distance_to(_point_of("calf_" + s)) + _point_of("calf_" + s).distance_to(ankles[s])) * REACH_MAX)
		var line: Vector3 = ankles[s] - (hip + at - _point_of("pelvis"))
		var flat := Vector2(line.x, line.z).length()
		if line.length() > reach and flat < reach:
			drop = maxf(drop, -line.y - sqrt(reach * reach - flat * flat))
	at.y -= minf(drop, MAX_PELVIS_DROP)
	skeleton.set_bone_pose_position(pelvis, skeleton.get_bone_pose_position(pelvis) + parent.inverse() * (at - _point_of("pelvis")))
	# +lean tips the up axis toward +x (left), which is a negative turn about the forward axis
	_set_global_basis(pelvis, Basis(Vector3.BACK, -lean * LEAN_HIPS) * skeleton.get_bone_global_pose(pelvis).basis)
	for s in ["l", "r"]:
		_leg_ik(s, ankles[s], bases[s])
		_set_global_basis(_bone["foot_" + s], bases[s])
	for n: String in LEAN_BONES:
		var bone: int = _bone[n]
		_set_global_basis(bone, Basis(Vector3.BACK, -lean * LEAN_BONES[n]) * skeleton.get_bone_global_pose(bone).basis)


func _apply(pose: Dictionary) -> void:
	for i in skeleton.get_bone_count():
		skeleton.set_bone_pose_rotation(i, pose["q"][i])
	skeleton.set_bone_pose_position(_bone["pelvis"], pose["p"])


func _set_global_basis(bone: int, basis: Basis) -> void:
	var parent := skeleton.get_bone_global_pose(skeleton.get_bone_parent(bone)).basis
	skeleton.set_bone_pose_rotation(bone, (parent.inverse() * basis).get_rotation_quaternion())


## Keep planted feet fixed in the world, never let the legs swap sides, and replace
## any large correction with a lifted step so a foot cannot slide or jump.
func _foot_lock(contact: Vector2, dt: float) -> void:
	var turn := Basis(Vector3.UP, heading)
	var side_axis := turn.x   # character's left
	var natural := {}
	var planted := {"l": contact.x >= 0.5, "r": contact.y >= 0.5}
	var lift := {"l": 0.0, "r": 0.0}
	var heel := {}   # ankle relative to ball, so turned-out or turned-in feet are spaced too
	for s in ["l", "r"]:
		natural[s] = position + turn * skeleton.get_bone_global_pose(_bone["ball_" + s]).origin
		heel[s] = turn * (skeleton.get_bone_global_pose(_bone["foot_" + s]).origin - skeleton.get_bone_global_pose(_bone["ball_" + s]).origin)
	for s in ["l", "r"]:
		var bone: int = _bone["ball_" + s]
		if _lock[s] == null and skeleton.get_bone_global_pose(bone).origin.y > skeleton.get_bone_global_rest(bone).origin.y + LOCK_HEIGHT:
			planted[s] = false
		elif _lock[s] != null and _weights.size() > 1 and (_gait == "Run" or _gait == "Sprint") \
				and contact[0 if s == "l" else 1] < HANDOVER_CONTACT:
			# speeding up: the slower cycle still half-claims this foot while the faster one has lifted it;
			# holding on stretches the leg straight and the knee whips when it is finally let go
			planted[s] = false
	for s in ["l", "r"]:
		if _lock[s] != null or _step[s] >= 0.0:
			_off_v[s] = Vector3.ZERO
		if _step[s] >= 0.0:
			_step[s] = minf(_step[s] + dt / STEP_TIME, 1.0)
			var u: float = _step[s]
			var at: Vector3 = (_step_from[s] as Vector3).lerp(natural[s], u * u * (3.0 - 2.0 * u))
			# walking steps leave from the planted spot; at speed the body has already run past that
			# spot, so the step instead carries its offset along and closes it
			var carried: Vector3 = (_step_off[s] as Vector3) * (1.0 - u * u * (3.0 - 2.0 * u))
			_off[s] = ((at - natural[s]) * Vector3(1, 0, 1)).lerp(carried, _fastness() * STEP_CARRY) \
				+ side_axis * (1.0 if s == "l" else -1.0) * _side[s]
			lift[s] = pow(sin(PI * u), 2.0) * STEP_LIFT
			_lock[s] = null
			planted[s] = false
			if u >= 1.0:
				_step[s] = -1.0
		elif planted[s]:
			if _lock[s] != null:
				_off[s] = (_lock[s] - natural[s]) * Vector3(1, 0, 1)
		else:
			_lock[s] = null
			var off: Vector3 = _off[s]
			var off_now: Vector3 = _off[s]
			# a long way to come back takes longer, or the knee whips as the foot is let go
			var w := 2.0 / (RELEASE_TIME + maxf(off_now.length() - 0.15, 0.0) * 0.25)
			var x := w * dt
			var decay := 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
			var v: Vector3 = _off_v[s]
			var temp := (v + off * w) * dt
			_off_v[s] = (v - temp * w) * decay
			_off[s] = (off + temp) * decay

	# lateral separation: feet in the air (or about to land) take the whole correction
	var gap := _lateral_gap(side_axis, natural, heel)
	var free: Array[String] = []
	if gap < STANCE_WIDTH:
		for s in ["l", "r"]:
			if not planted[s] or _lock[s] == null:
				free.append(s)
	for s in ["l", "r"]:
		var inc := 0.0
		if s in free:
			inc = _eased(STANCE_WIDTH - gap, PUSH_SLACK, dt) / free.size()
			if _gait == "Walk" or _gait == "Tac":
				# the room builds up over frames: given all at once, the foot jumps sideways and back
				inc = minf(inc, (_side_v[s] + PUSH_ACCEL * dt) * dt)
			_off[s] += side_axis * (1.0 if s == "l" else -1.0) * inc
		_side_v[s] = inc / dt
		_side[s] = _side[s] + inc if _step[s] >= 0.0 and (_gait == "Walk" or _gait == "Tac") else 0.0

	for s in ["l", "r"]:
		if planted[s] and _lock[s] == null:
			_lock[s] = natural[s] + _off[s]

	# corrective step, one foot at a time
	if _step["l"] < 0.0 and _step["r"] < 0.0:
		gap = _lateral_gap(side_axis, natural, heel)
		var worst := "l" if (_off["l"] as Vector3).length() >= (_off["r"] as Vector3).length() else "r"
		if planted[worst] and ((_off[worst] as Vector3).length() > (TAC_MAX_STRETCH if _gait == "Tac" else MAX_STRETCH) or gap < MIN_PLANTED):
			_step[worst] = 0.0
			_step_from[worst] = natural[worst] + _off[worst]
			_step_off[worst] = _off[worst]
			_lock[worst] = null

	var goals := {}
	var drop := 0.0
	for s in ["l", "r"]:
		var hip := skeleton.get_bone_global_pose(_bone["thigh_" + s]).origin
		var knee := skeleton.get_bone_global_pose(_bone["calf_" + s]).origin
		var ankle := skeleton.get_bone_global_pose(_bone["foot_" + s]).origin
		var ball_y := skeleton.get_bone_global_pose(_bone["ball_" + s]).origin.y
		var clear := 0.0
		var at: Vector3 = natural[s] + _off[s]
		if _lock[s] == null and _ball_at.has(s):
			# a foot that is travelling must not skim the floor, or it reads as skating
			var travel := Vector2(at.x - _ball_at[s].x, at.z - _ball_at[s].z).length() / dt
			var floor_y: float = skeleton.get_bone_global_rest(_bone["ball_" + s]).origin.y
			clear = maxf((floor_y + TOE_CLEARANCE - ball_y) * clampf((travel - 0.05) / 0.2, 0.0, 1.0), 0.0)
		_up[s] = move_toward(_up[s], clear, UP_RATE * dt)
		var up: float = maxf(maxf(0.008 - ball_y, 0.0) + lift[s], _up[s])
		_ball_at[s] = at
		goals[s] = ankle + turn.inverse() * (_off[s] as Vector3) + Vector3(0, up, 0)
		var reach := (hip.distance_to(knee) + knee.distance_to(ankle)) * lerpf(REACH_PLANNED, 0.997, _fastness())
		var line: Vector3 = goals[s] - hip
		var flat := Vector2(line.x, line.z).length()
		if line.length() > reach and flat < reach:
			drop = maxf(drop, -line.y - sqrt(reach * reach - flat * flat))
	var height := _point_of("pelvis").y
	drop = maxf(drop, maxf(height - WALK_PELVIS, 0.0) * (1.0 - PEAK_KEPT) * _flatten)
	drop = clampf(drop, 0.0, MAX_PELVIS_DROP)
	_drop = move_toward(_drop, drop, ((SPRINT_DROP_ATTACK if _gait == "Sprint" else DROP_ATTACK) if drop > _drop else DROP_RELEASE) * dt)
	drop = _drop
	var foot_basis := {}
	for s in ["l", "r"]:
		foot_basis[s] = skeleton.get_bone_global_pose(_bone["foot_" + s]).basis
	if drop > 0.0001:
		var pelvis: int = _bone["pelvis"]
		var parent := skeleton.get_bone_global_pose(skeleton.get_bone_parent(pelvis)).basis
		skeleton.set_bone_pose_position(pelvis, skeleton.get_bone_pose_position(pelvis) + parent.inverse() * Vector3(0, -drop, 0))
	for s in ["l", "r"]:
		_leg_ik(s, goals[s], foot_basis[s])
	_guard(goals, foot_basis, side_axis, turn, dt)


## Last guard against touching shins: open the knees (feet stay exactly where they are), then ease
## a free foot aside. Both ease in and out; the knee angle is remembered between frames.
func _guard(goals: Dictionary, foot_basis: Dictionary, side_axis: Vector3, turn: Basis, dt: float) -> void:
	var legs := {}
	for s in ["l", "r"]:
		legs[s] = [skeleton.get_bone_pose_rotation(_bone["thigh_" + s]), skeleton.get_bone_pose_rotation(_bone["foot_" + s])]
	var need := 0.0
	while _leg_gap() < LEG_CLEARANCE and need < deg_to_rad(36.0):
		need += deg_to_rad(3.0)
		for s in ["l", "r"]:
			_swivel_knee(s, deg_to_rad(3.0))
	for s in ["l", "r"]:
		skeleton.set_bone_pose_rotation(_bone["thigh_" + s], legs[s][0])
		skeleton.set_bone_pose_rotation(_bone["foot_" + s], legs[s][1])
		var goal_angle: float = need if need >= _swivel[s] else 0.0 if need == 0.0 else need
		_swivel[s] = move_toward(_swivel[s], goal_angle, SWIVEL_RATE * (1.0 if goal_angle > _swivel[s] else 0.35) * dt)
		if _swivel[s] > 0.0001:
			_swivel_knee(s, _swivel[s])
	var gap_now := _leg_gap()
	if gap_now < LEG_CLEARANCE:
		var free: Array[String] = []
		for s in ["l", "r"]:
			if _lock[s] == null:
				free.append(s)
		for s in free:
			var amount := _eased(LEG_CLEARANCE - gap_now, GUARD_SLACK, dt) / free.size()
			var push := side_axis * (1.0 if s == "l" else -1.0) * amount
			_off[s] += push
			goals[s] += turn.inverse() * push
			_leg_ik(s, goals[s], foot_basis[s])


static func _eased(need: float, slack: float, dt: float) -> float:
	return maxf(minf(need, PUSH_RATE * dt), need - slack)


func _point_of(n: String) -> Vector3:
	return skeleton.get_bone_global_pose(_bone[n]).origin


## Closest distance between the left and right shin / foot segments.
func _leg_gap() -> float:
	var best := 9.0
	for a in [["calf_l", "foot_l"], ["foot_l", "ball_l"]]:
		for b in [["calf_r", "foot_r"], ["foot_r", "ball_r"]]:
			var p := Geometry3D.get_closest_points_between_segments(_point_of(a[0]), _point_of(a[1]), _point_of(b[0]), _point_of(b[1]))
			best = minf(best, p[0].distance_to(p[1]))
	return best


## Turn one leg about its hip-ankle line so the knee moves away from the other leg.
func _swivel_knee(s: String, angle: float) -> void:
	var hip: int = _bone["thigh_" + s]
	var foot: int = _bone["foot_" + s]
	var pose := skeleton.get_bone_global_pose(hip)
	var axis := (_point_of("foot_" + s) - pose.origin).normalized()
	var knee := _point_of("calf_" + s) - pose.origin
	var out := 1.0 if s == "l" else -1.0
	var turned := Basis(axis, angle)
	if (turned * knee).x * out < knee.x * out:
		turned = Basis(axis, -angle)
	if (turned * knee).x * out <= knee.x * out:
		return
	var foot_basis := skeleton.get_bone_global_pose(foot).basis
	_set_global_basis(hip, turned * pose.basis)
	_set_global_basis(foot, foot_basis)


func _lateral_gap(axis: Vector3, natural: Dictionary, heel: Dictionary) -> float:
	var ball: float = axis.dot(natural["l"] + _off["l"] - natural["r"] - _off["r"])
	return minf(ball, ball + axis.dot(heel["l"] - heel["r"]) + 0.02)


func _leg_ik(s: String, goal: Vector3, foot_basis: Basis) -> void:
	var hip: int = _bone["thigh_" + s]
	var knee: int = _bone["calf_" + s]
	var foot: int = _bone["foot_" + s]
	var hip_pose := skeleton.get_bone_global_pose(hip)
	var knee_pose := skeleton.get_bone_global_pose(knee)
	var h := hip_pose.origin
	var k := knee_pose.origin
	var a := skeleton.get_bone_global_pose(foot).origin
	if a.distance_to(goal) < 0.0001:
		return
	var la := h.distance_to(k)
	var lb := k.distance_to(a)
	var line := goal - h
	var d := clampf(line.length(), absf(la - lb) + 0.02, (la + lb) * lerpf(REACH_MAX, 0.9995, _fastness()))
	var n := line.normalized()
	var along := (la * la - lb * lb + d * d) / (2.0 * d)
	# keep the bend the pose has against its own hip-ankle line, then turn it with the line: measured against
	# the new line directly, a nearly straight leg lets a small goal change flip the knee out sideways
	var was := (a - h).normalized()
	var side := Quaternion(was, n) * ((k - h) - was * (k - h).dot(was))
	side = (side - n * side.dot(n)).normalized()
	var k2 := h + n * along + side * sqrt(maxf(la * la - along * along, 0.0))
	var a2 := h + n * d
	var r1 := Basis(Quaternion((k - h).normalized(), (k2 - h).normalized()))
	var r2 := Basis(Quaternion((r1 * (a - k)).normalized(), (a2 - k2).normalized()))
	_set_global_basis(hip, r1 * hip_pose.basis)
	_set_global_basis(knee, r2 * r1 * knee_pose.basis)
	_set_global_basis(foot, foot_basis)
