class_name EthanCrouch
extends Node3D
## Tactical crouch layer over EthanLocomotion (which is used unchanged, through its commands,
## step() and skeleton). The base keeps root motion and upper body; this layer owns pelvis height,
## extra torso lean and both legs while crouched, with feet planted in world space.
## Usage: set move_dir / face_dir / gait / crouch, then call step(delta).

const Loco := preload("res://scripts/locomotion.gd")

const PELVIS_HEIGHT := 0.60   # m above the floor (standing 0.965)
const PELVIS_BACK := 0.07     # hips behind the feet to balance the forward torso
const HALF_WIDTH := 0.165
const STAGGER := 0.13         # left foot forward, right foot back (ready to shoulder a rifle)
const MIN_SPACING := 0.21     # lateral gap between feet: legs never cross
const STEP_TIME := 0.32
const QUICK_STEP := 0.24      # sideways travel and turning
const STEP_LIFT := 0.075
const ENTER_TIME := 0.5
const EXIT_TIME := 0.45
const ANKLE_Y := 0.073
const ENGAGE_SPEED := 1.6  # m/s: feet are taken over only below this
const MAX_TRAIL := 0.58    # m: a planted foot this far from the body must move now
const MAX_EXTRA_DROP := 0.10
const RUN_BRAKE := 0.25       # s of walking before crouching out of a run or sprint

var move_dir := Vector3.ZERO
var face_dir := Vector3.ZERO
var gait := "walk"
var crouch := false
var extra_lean := 12.0        # degrees; an aiming layer may lower it
var headroom_check := true    # needs a physics world; stays crouched under obstacles
var stand_height := 1.80

var loco: Loco
var skeleton: Skeleton3D
var amount := 0.0             # 0 standing, 1 fully crouched
var feet := {}                # side -> {mode: "base"|"plant"|"swing"|"release", pos, basis, ...}

var _bone := {}
var _prev := Vector3.INF
var _velocity := Vector3.ZERO
var _brake := 0.0
var _drop := 0.0
var _rest := 0.0
var _sway := 0.0
var _want := false


func _ready() -> void:
	loco = Loco.new()
	add_child(loco)
	skeleton = loco.skeleton
	for i in skeleton.get_bone_count():
		_bone[skeleton.get_bone_name(i)] = i
	for s in ["l", "r"]:
		feet[s] = {"mode": "base"}


## True when the standing capsule fits at the current position.
func can_stand() -> bool:
	if not headroom_check or not is_inside_tree():
		return true
	var shape := CapsuleShape3D.new()
	shape.radius = 0.25
	shape.height = stand_height - 0.1
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape
	q.transform = Transform3D(Basis(), skeleton.global_position + Vector3.UP * (0.1 + shape.height * 0.5))
	return get_world_3d().direct_space_state.intersect_shape(q, 1).is_empty()


func is_crouched() -> bool:
	return amount > 0.999


func step(dt: float) -> void:
	_want = crouch or (_want and not can_stand())
	var fast := gait == "run" or gait == "sprint"
	# out of a run: slow to a walk first, while the hips already start to drop
	if _want and fast and not loco.crouch and loco.velocity.length() > 1.6:
		_brake += dt
	else:
		_brake = 0.0
	loco.move_dir = move_dir
	loco.face_dir = face_dir
	loco.gait = "walk" if _want and fast else gait
	loco.crouch = _want and (_brake == 0.0 or _brake >= RUN_BRAKE)
	loco.step(dt)

	var here := skeleton.global_position
	if _prev != Vector3.INF:
		var v := (here - _prev) / dt
		v.y = 0.0
		_velocity = _velocity.lerp(v, 1.0 - exp(-12.0 * dt))
	_prev = here
	amount = move_toward(amount, 1.0 if _want else 0.0, dt / (ENTER_TIME if _want else EXIT_TIME))
	if amount <= 0.0 and feet.l.mode == "base" and feet.r.mode == "base":
		return
	_solve(dt)


func _yaw() -> float:
	var f := skeleton.global_basis.z
	return atan2(f.x, f.z)


func _global(bone: String) -> Transform3D:
	return skeleton.global_transform * skeleton.get_bone_global_pose(_bone[bone])


func _rest_basis(bone: String) -> Basis:
	return skeleton.get_bone_global_rest(_bone[bone]).basis


func _set_world_basis(bone: String, world: Basis) -> void:
	var index: int = _bone[bone]
	var parent := skeleton.global_basis * skeleton.get_bone_global_pose(skeleton.get_bone_parent(index)).basis
	skeleton.set_bone_pose_rotation(index, (parent.inverse() * world).orthonormalized().get_rotation_quaternion())


## Ankle position and foot basis for a sole anchored at `ground`; negative pitch raises the heel.
func _foot_pose(s: String, ground: Vector3, yaw: float, pitch: float) -> Array:
	var turn := Basis(Vector3.UP, yaw)
	var tilt := Basis(Vector3.RIGHT, -deg_to_rad(pitch))
	var pivot := Vector3(0, 0.008, 0.13)
	var offset := pivot + tilt * (Vector3(0, ANKLE_Y, 0) - pivot)
	return [ground + turn * offset, (turn * tilt * _rest_basis("foot_" + s)).orthonormalized()]


func _home(s: String, origin: Vector3, yaw: float) -> Vector3:
	var sign_ := 1.0 if s == "l" else -1.0
	var moving := clampf(_velocity.length() / 0.6, 0.0, 1.0)
	var ahead := sign_ * STAGGER * (1.0 - 0.6 * moving) + 0.03
	return origin + Basis(Vector3.UP, yaw) * Vector3(sign_ * HALF_WIDTH, 0, ahead)


func _foot_yaw(s: String) -> float:
	return _yaw() + (0.10 if s == "l" else -0.28)


## Where the swinging foot should land: under the body where it will be, never across the other foot.
func _landing(s: String, remaining: float, duration: float) -> Array:
	var yaw := _yaw()
	var future := skeleton.global_position + _velocity * remaining
	var ground := _home(s, future, yaw) + _velocity * duration * 0.5
	var other := "r" if s == "l" else "l"
	var sign_ := 1.0 if s == "l" else -1.0
	var axis := Basis(Vector3.UP, yaw).x
	var x := axis.dot(ground - future) * sign_
	var limit := 0.05
	if feet[other].mode != "base":
		limit = maxf(limit, axis.dot((feet[other].pos as Vector3) - future) * sign_ + MIN_SPACING)
	ground += axis * sign_ * maxf(limit - x, 0.0)
	ground.y = skeleton.global_position.y
	var heel := -18.0 if s == "r" and _velocity.length() < 0.15 else 0.0
	return _foot_pose(s, ground, _foot_yaw(s), heel)


func _start_step(s: String, mode: String, duration: float) -> void:
	var f: Dictionary = feet[s]
	f.mode = mode
	f.from = f.pos
	f.from_basis = f.basis
	f.u = 0.0
	f.time = duration


func _update_feet(dt: float, natural: Dictionary) -> void:
	for s in ["l", "r"]:
		var f: Dictionary = feet[s]
		var trail := Vector2(f.pos.x - skeleton.global_position.x, f.pos.z - skeleton.global_position.z).length() if f.mode != "base" else 0.0
		if f.mode == "plant" and (trail > MAX_TRAIL or (not _want and _velocity.length() > 1.0)):
			_start_step(s, "swing" if _want and _velocity.length() < ENGAGE_SPEED else "release", 0.18)
		if _want and f.mode == "base" and _velocity.length() < ENGAGE_SPEED:  # take over exactly where the animation has the foot
			f.mode = "plant"
			f.pos = natural[s][0]
			f.basis = natural[s][1]
			if f.pos.y - skeleton.global_position.y > ANKLE_Y + 0.03:
				_start_step(s, "swing", QUICK_STEP)
		elif _want and f.mode == "release" and _velocity.length() < ENGAGE_SPEED:
			_start_step(s, "swing", QUICK_STEP)
		if f.mode == "swing" or f.mode == "release":
			f.u = minf(f.u + dt / f.time, 1.0)
			var goal: Array = natural[s] if f.mode == "release" else _landing(s, (1.0 - f.u) * f.time, f.time)
			var w: float = smoothstep(0.12, 0.88, f.u)  # travel only while the sole is clear
			var pos: Vector3 = (f.from as Vector3).lerp(goal[0], w)
			pos.y += STEP_LIFT * sin(PI * f.u)
			var other: String = "r" if s == "l" else "l"
			if feet[other].mode != "base":  # pass around the standing leg
				var away: Vector3 = (pos - feet[other].pos) * Vector3(1, 0, 1)
				if away.length() < 0.19:
					var side := Basis(Vector3.UP, _yaw()).x * (1.0 if s == "l" else -1.0)
					pos += side * (0.19 - away.length()) * sin(PI * f.u)
			f.pos = pos
			f.basis = Basis((f.from_basis as Basis).get_rotation_quaternion().slerp((goal[1] as Basis).get_rotation_quaternion(), w))
			if f.u >= 1.0:
				f.mode = "base" if f.mode == "release" else "plant"
				_rest = 0.035

	_rest = maxf(_rest - dt, 0.0)
	var busy: bool = feet.l.mode in ["swing", "release"] or feet.r.mode in ["swing", "release"]
	if busy or _rest > 0.0:
		return
	var worst := ""
	var error := 0.0
	var speed := _velocity.length()
	var sideways := absf(Basis(Vector3.UP, _yaw()).x.dot(_velocity)) > 0.45
	var turning := false
	for s in ["l", "r"]:
		var f: Dictionary = feet[s]
		if f.mode != "plant":
			continue
		var goal: Array = natural[s] if not _want else _landing(s, STEP_TIME, STEP_TIME)
		var twist := (f.basis as Basis).get_rotation_quaternion().angle_to((goal[1] as Basis).get_rotation_quaternion())
		var e := Vector2(goal[0].x - f.pos.x, goal[0].z - f.pos.z).length() + maxf(twist - 0.35, 0.0) * 0.5
		if not _want:
			e += 1.0  # leaving the crouch: every planted foot goes back to the animation
		if e > error:
			error = e
			worst = s
			turning = twist > 0.6
	if worst != "" and error > (0.07 if speed > 0.1 else 0.11):
		var quick := sideways or turning
		_start_step(worst, "swing" if _want else "release", QUICK_STEP if quick or not _want else STEP_TIME)


func _solve(dt: float) -> void:
	var w := smoothstep(0.0, 1.0, amount)
	var natural := {}
	var pole := {}
	for s in ["l", "r"]:
		var foot := _global("foot_" + s)
		natural[s] = [foot.origin, foot.basis.orthonormalized()]
		var hip := _global("thigh_" + s).origin
		var line := (foot.origin - hip).normalized()
		var knee := _global("calf_" + s).origin - hip
		pole[s] = (knee - line * knee.dot(line)).normalized()
	_update_feet(dt, natural)

	var turn := Basis(Vector3.UP, _yaw())
	# weight shifts over the standing foot
	var shift := 0.0
	if feet.l.mode == "swing": shift = -0.025 * sin(PI * feet.l.u)
	if feet.r.mode == "swing": shift = 0.025 * sin(PI * feet.r.u)
	_sway = lerpf(_sway, shift, 1.0 - exp(-10.0 * dt))

	var pelvis := _global("pelvis").origin
	var target := skeleton.global_position + turn * Vector3(_sway, PELVIS_HEIGHT, 0.013 - PELVIS_BACK)
	pelvis = pelvis.lerp(target, w)
	var drop := 0.0
	for s in ["l", "r"]:
		if feet[s].mode != "plant":
			continue
		var hip_offset := _global("thigh_" + s).origin - _global("pelvis").origin
		var line: Vector3 = feet[s].pos - (pelvis + hip_offset)
		var reach := 0.985 * (_length("thigh_" + s, "calf_" + s) + _length("calf_" + s, "foot_" + s))
		var flat := Vector2(line.x, line.z).length()
		if line.length() > reach:
			drop = maxf(drop, -line.y - sqrt(maxf(reach * reach - flat * flat, 0.01)))
	_drop = move_toward(_drop, minf(drop, MAX_EXTRA_DROP), 0.6 * dt)
	pelvis.y -= _drop
	var parent := skeleton.global_transform * skeleton.get_bone_global_pose(skeleton.get_bone_parent(_bone.pelvis))
	skeleton.set_bone_pose_position(_bone.pelvis, parent.affine_inverse() * pelvis)

	var right := turn.x
	var lean := deg_to_rad(extra_lean) * w
	_set_world_basis("spine_01", Basis(right, lean) * _global("spine_01").basis)
	_set_world_basis("neck_01", Basis(right, -lean * 0.8) * _global("neck_01").basis)

	for s in ["l", "r"]:
		var f: Dictionary = feet[s]
		var goal: Vector3 = f.pos if f.mode != "base" else natural[s][0]
		var basis: Basis = f.basis if f.mode != "base" else natural[s][1]
		var forward := turn * Vector3(0.28 if s == "l" else -0.28, 0.0, 1.0).normalized()
		_leg_ik(s, goal, basis, (pole[s] as Vector3).lerp(forward, w).normalized())
		if f.mode != "base" and goal.y - skeleton.global_position.y < 0.16:
			var toe := (basis * _rest_basis("foot_" + s).inverse()).z
			var flat := Basis(Vector3.UP, atan2(toe.x, toe.z)) * _rest_basis("ball_" + s)
			_set_world_basis("ball_" + s, Basis(_global("ball_" + s).basis.get_rotation_quaternion().slerp(flat.get_rotation_quaternion(), w)))


func _length(a: String, b: String) -> float:
	return skeleton.get_bone_global_rest(_bone[a]).origin.distance_to(skeleton.get_bone_global_rest(_bone[b]).origin)


func _leg_ik(s: String, goal: Vector3, foot_basis: Basis, pole: Vector3) -> void:
	var hip := _global("thigh_" + s)
	var knee := _global("calf_" + s).origin
	var ankle := _global("foot_" + s).origin
	var la := hip.origin.distance_to(knee)
	var lb := knee.distance_to(ankle)
	var line := goal - hip.origin
	var d := clampf(line.length(), absf(la - lb) + 0.03, (la + lb) * 0.999)
	var n := line.normalized()
	var along := (la * la - lb * lb + d * d) / (2.0 * d)
	var side := (pole - n * pole.dot(n)).normalized()
	var k2 := hip.origin + n * along + side * sqrt(maxf(la * la - along * along, 0.0))
	var a2 := hip.origin + n * d
	# rotate from the rest pose with the knee hinge aligned, so the leg does not twist
	var h_rest := skeleton.get_bone_global_rest(_bone["thigh_" + s]).origin
	var k_rest := skeleton.get_bone_global_rest(_bone["calf_" + s]).origin
	var a_rest := skeleton.get_bone_global_rest(_bone["foot_" + s]).origin
	var hinge := side.cross(n).normalized()
	var hinge_rest := Vector3.BACK.cross(Vector3.DOWN)
	var upper := _frame(k2 - hip.origin, hinge) * _frame(k_rest - h_rest, hinge_rest).transposed()
	var lower := _frame(a2 - k2, hinge) * _frame(a_rest - k_rest, hinge_rest).transposed()
	_set_world_basis("thigh_" + s, upper * _rest_basis("thigh_" + s))
	_set_world_basis("calf_" + s, lower * _rest_basis("calf_" + s))
	_set_world_basis("foot_" + s, foot_basis)


static func _frame(dir: Vector3, side: Vector3) -> Basis:
	var x := dir.normalized()
	var y := (side - x * side.dot(x)).normalized()
	return Basis(x, y, x.cross(y))
