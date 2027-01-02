class_name EthanCrouch
extends Node3D
## Tactical crouch layer over EthanLocomotion (which is used unchanged, through its commands,
## step() and skeleton). The base keeps root motion and upper body; this layer owns pelvis height,
## extra torso lean and both legs while crouched, with feet planted in world space.
## Usage: set move_dir / face_dir / gait / crouch, then call step(delta).

const Loco := preload("res://scripts/locomotion.gd")

## Emitted at the end of step(): a weapon / aim layer poses spine and arms here.
signal posed(dt: float)

const PELVIS_HEIGHT := 0.60   # m above the floor (standing 0.965)
const PELVIS_BACK := 0.035     # hips behind the feet to balance the forward torso
const HALF_WIDTH := 0.165
const STAGGER := 0.19         # left foot forward, right foot back (ready to shoulder a rifle)
const MIN_SPACING := 0.22     # lateral gap between feet: legs never cross
const STEP_TIME := 0.32
const QUICK_STEP := 0.24      # sideways travel and turning
const STEP_LIFT := 0.075
const RELEASE_MOVING := 0.3  # s: a foot handed back to the animation while travelling
const FAST_DEPTH := 0.4  # how far he may sink while still moving fast
const FAST_BAND := 0.6  # m/s above ENGAGE_SPEED where that limit is fully in force
const KNEE_FLOOR := 0.25  # m: the knee joint is kept about this far off the floor
const KNEE_LIFT_MAX := 0.04  # m the hips may ride up for it
# Braking out of a sprint leaves a foot far behind: the hips stay higher until it has been gathered in,
# instead of dropping into a lunge with the rear knee on the floor.
const BRAKE_KNEE_FLOOR := 0.36
const BRAKE_LIFT_MAX := 0.17
const KNEE_OUT := 0.55  # sideways share of a trailing knee's direction
const MAX_KNEE_BEND := 147.0  # degrees
const HAND_CLEAR := 0.12  # m between a hand and the middle of a thigh
const ENTER_TIME := 0.5
const EXIT_TIME := 0.45
const ANKLE_Y := 0.073
const ENGAGE_SPEED := 1.6  # m/s: feet are taken over only below this
const MAX_TRAIL := 0.58    # m: a planted foot this far from the body must move now
const MAX_EXTRA_DROP := 0.10
const SPEEDS := {"Walk": 1.35, "Tac": 0.95, "Run": 3.1, "Sprint": 5.5, "Crouch": 0.8}  # clip speeds of the base
const NAMES := {"walk": "Walk", "tactical": "Tac", "run": "Run", "sprint": "Sprint"}
const SPEED_RATE := 9.0       # m/s^2: how fast the body changes speed between gaits
const ENTER_SPEED := 1.4      # m/s: crouch only once braked below this
const GROUND_TTL := 0.6       # s a floor probe is reused (static level geometry)
const GROUND_CELL := 0.02     # m
const TUCK_NEAR := 0.9        # m from a wall: arms and torso fully drawn in
const TUCK_FAR := 1.3
const TUCKED := {"r": [Vector3(-0.16, -0.98, -0.10), Vector3(0.62, 0.62, 0.40)],
	"l": [Vector3(0.12, -0.98, 0.02), Vector3(-0.66, 0.58, 0.40)]}
const GUARD_TIME := 0.7       # s after a stance or speed change during which the feet are guarded
const MAX_FOOT_ACCEL := 140.0  # m/s^2 while guarded, at 60 fps (4 cm per frame squared)
const MAX_FOOT_ACCEL_30 := 120.0  # a 30 fps frame is coarser: 13 cm per frame squared
const ENVELOPE := {"head": 0.14, "hand_l": 0.096, "hand_r": 0.096, "lowerarm_l": 0.07, "lowerarm_r": 0.07,
	"calf_l": 0.08, "calf_r": 0.08, "ball_l": 0.09, "ball_r": 0.09, "pelvis": 0.14}
const MIN_LEG := 0.39        # hip to ankle; shorter folds the knee past about 140 degrees
const BODY_RADIUS := 0.27
const KNEE_CLEAR := 0.14  # knee joint to wall face
const FACING_RADIUS := 0.33  # head-on at a wall nothing is beside him, so the arm swing need not widen the body
const CROUCH_HEIGHT := 1.34
const STEP_HEIGHT := 0.32     # anything lower is walked over (stairs), anything higher blocks

var move_dir := Vector3.ZERO
var face_dir := Vector3.ZERO
var gait := "walk"
var crouch := false
var extra_lean := 8.0         # degrees; an aiming layer may lower it
var headroom_check := true    # needs a physics world; stays crouched under obstacles
var stand_height := 1.80
var ready_arms := 1.0         # low-ready arms while crouched; a weapon layer sets 0 and owns them
var collide := true           # capsule collision against the physics world
var follow_ground := true     # ray-cast stairs, slopes and uneven floor
var mask := 1                 # physics layers that are floor, walls and ceilings
var body: CharacterBody3D
var extra_reach := 0.0        # m ahead of the body that must stay clear (set by a weapon layer: muzzle)
var rays := 0                 # floor / wall probes cast so far (for profiling)
var _braking := 0.0           # 1 while stopping from a sprint, then eases out
var tuck := 0.0               # 0..1, arms and torso drawn in because a wall is close

var loco: Loco
var skeleton: Skeleton3D
var amount := 0.0             # 0 standing, 1 fully crouched
var feet := {}                # side -> {mode: "base"|"plant"|"swing"|"release", pos, basis, ...}

var _bone := {}
var _prev := Vector3.INF
var _velocity := Vector3.ZERO
var _speed := 0.0
var _cycling := false
var _clock := 0.0
var _probes := {}
var _query: PhysicsRayQueryParameters3D
var _wall_at := 10.0
var _wall := Plane()     # the faced wall, valid while _wall_at < TUCK_FAR
var _wall_age := 1.0
var _drop := 0.0
var _stand_drop := 0.0
var _lift := 0.0
var _knee_lift := 0.0
var _hand_out := {"l": 0.0, "r": 0.0}
var _splay := {"l": 0.0, "r": 0.0}
var _rest := 0.0
var _sway := 0.0
var _low := 0.0
var _want := false
var _guard_left := 0.0
var _was_want := false
var _state_before := ""
var _guard := {}
var _ground_off := {"l": 0.0, "r": 0.0}
var _ahead := 0.25
var _aside := 0.27
var _trunk: CollisionShape3D
var _front: CollisionShape3D
var _at := Vector3.INF


func _ready() -> void:
	loco = Loco.new()
	add_child(loco)
	skeleton = loco.skeleton
	for i in skeleton.get_bone_count():
		_bone[skeleton.get_bone_name(i)] = i
	for s in ["l", "r"]:
		feet[s] = {"mode": "base"}
	body = CharacterBody3D.new()
	body.top_level = true
	body.collision_layer = 0
	_trunk = CollisionShape3D.new()
	_trunk.shape = CapsuleShape3D.new()
	_trunk.shape.radius = BODY_RADIUS
	_front = CollisionShape3D.new()  # covers hands, head and stride ahead of the hips
	_front.shape = CapsuleShape3D.new()
	_front.shape.radius = 0.16
	body.add_child(_trunk)
	body.add_child(_front)
	add_child(body)


## True when the standing capsule fits at the current position.
func can_stand() -> bool:
	if not headroom_check or not is_inside_tree():
		return true
	var shape := CapsuleShape3D.new()
	shape.radius = 0.25
	shape.height = stand_height - STEP_HEIGHT
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape
	q.transform = Transform3D(Basis(), skeleton.global_position + Vector3.UP * (STEP_HEIGHT + shape.height * 0.5))
	q.collision_mask = mask
	q.exclude = [body.get_rid()]
	return get_world_3d().direct_space_state.intersect_shape(q, 1).is_empty()


func is_crouched() -> bool:
	return amount > 0.999


func step(dt: float) -> void:
	_want = crouch or (_want and not can_stand())
	var fast := gait == "run" or gait == "sprint"
	var moving := move_dir.length() > 0.1
	_clock += dt
	if _want != _was_want:
		_guard_left = GUARD_TIME
		_was_want = _want
	var held_move := Vector3.ZERO if moving and _blocked() else move_dir
	var asked := "walk" if fast and _want else gait
	var sprinting: bool = loco.state == "cycle" and loco._gait == "Sprint"  # keeps sprinting through a turn
	if asked == "sprint" and (face_dir.length() > 0.1 or (moving and not sprinting and absf(angle_difference(loco.heading, atan2(move_dir.x, move_dir.z))) > deg_to_rad(50))):
		asked = "run"
	var low := _want
	var rate := 1.0  # time scale of the base: its clip speed * rate = body speed, feet in step
	if loco.state == "cycle":
		if not _cycling:
			_speed = SPEEDS[loco._gait]
		var target: float = SPEEDS["Crouch" if _want else NAMES[asked]]
		_speed = move_toward(_speed, target, SPEED_RATE * dt)
		low = _want and _speed <= ENTER_SPEED
		var handed := asked
		if _want and not low:
			handed = "run" if _speed > 2.1 else "walk"
		elif not _want and absf(_speed - target) > 0.01:
			handed = "sprint" if _speed > 4.2 and asked == "sprint" else ("run" if _speed > 2.1 else "walk")
		asked = handed
		var playing: String = loco._gait if held_move == Vector3.ZERO else ("Crouch" if low else NAMES[handed])
		# while the base hands one gait over to another, its natural speed lies between the two
		var natural: float = SPEEDS[playing]
		rate = clampf(_speed / natural, 0.6, 1.8)
		if held_move != Vector3.ZERO:  # the base is between two gaits for a moment: follow its blend
			for i in 3:  # the blend advances by dt * rate, so solve for both together
				natural = loco.cycle_speed(playing, dt * rate)
				rate = clampf(_speed / natural, 0.6, 1.8)
		if absf(_speed - target) > 0.01:
			_guard_left = GUARD_TIME
	else:
		_speed = _velocity.length()
	_cycling = loco.state == "cycle"
	loco.move_dir = held_move
	loco.face_dir = face_dir
	loco.gait = asked
	loco.crouch = low
	if _at == Vector3.INF:
		_at = loco.global_position
	# leaving a sprint (to a stop too) is guarded like any other speed change
	if loco._gait == "Sprint" and (asked != "sprint" or not moving):
		_guard_left = GUARD_TIME
	loco.step(dt * rate)
	# the first stride of a sprint hands the start clip to the cycle at full speed: guard that too
	if loco._gait == "Sprint" and loco.state == "cycle" and _state_before == "start":
		_guard_left = GUARD_TIME
	_state_before = loco.state
	_guard_left = maxf(_guard_left - dt, 0.0)
	_move_body(dt)

	var here := skeleton.global_position
	if _prev != Vector3.INF:
		var v := (here - _prev) / dt
		v.y = 0.0
		_velocity = _velocity.lerp(v, 1.0 - exp(-12.0 * dt))
	_prev = here
	var deepest := 1.0 if _want else 0.0
	if _want:  # brake first, then sink: a full-length stride cannot fit under crouched hips
		deepest = lerpf(1.0, FAST_DEPTH, clampf((_velocity.length() - ENGAGE_SPEED) / FAST_BAND, 0.0, 1.0))
		deepest = maxf(deepest, amount)
	amount = move_toward(amount, deepest, dt / (ENTER_TIME if _want else EXIT_TIME))
	if amount > 0.0 or feet.l.mode != "base" or feet.r.mode != "base":
		_solve(dt)
	elif follow_ground:
		_adapt_standing(dt)
	_guard_feet(dt)
	_watch_wall(dt)
	_keep_toes_out()
	_measure_envelope(dt)
	posed.emit(dt)


## One forward probe at chest height, 20 times a second: narrows the capsule and draws the arms in.
func _watch_wall(dt: float) -> void:
	_wall_age += dt
	if not collide or not is_inside_tree():
		_wall_at = 10.0
		tuck = move_toward(tuck, 0.0, 3.0 * dt)
		return
	if _wall_age >= 0.05:
		_wall_age = 0.0
		var from := skeleton.global_position + Vector3.UP * 0.9
		var ahead := Vector3(sin(_yaw()), 0, cos(_yaw()))
		var hit := _cast(from, from + ahead * TUCK_FAR)
		# only walls faced head-on: sliding along one must keep the full-size capsules
		var facing: bool = not hit.is_empty() and absf(hit.normal.y) < 0.6 and hit.normal.dot(ahead) < -0.85
		_wall_at = from.distance_to(hit.position) if facing else 10.0
		if facing:
			_wall = Plane(hit.normal, hit.position)
	var want := clampf((TUCK_FAR - _wall_at) / (TUCK_FAR - TUCK_NEAR), 0.0, 1.0)
	if amount < 0.3 or ready_arms <= 0.0:
		want = 0.0
	tuck = move_toward(tuck, want, 3.0 * dt)


## A running stride reaches past the capsule: hold a foot at the faced wall instead of through it.
func _keep_toes_out() -> void:
	if _wall_at >= TUCK_FAR:
		return
	for s in ["l", "r"]:
		var depth := minf(_wall.distance_to(_global("ball_" + s).origin), _wall.distance_to(_global("foot_" + s).origin))
		var knee := _wall.distance_to(_global("calf_" + s).origin)
		# moving the foot moves the knee about half as far, hence the factor
		var push := maxf(0.14 - depth, (KNEE_CLEAR - knee) * 2.0)
		if push > 0.0:
			var foot := _global("foot_" + s)
			_leg_ik(s, foot.origin + _wall.normal * push, foot.basis.orthonormalized(), _pole(s))


func _cast(from: Vector3, to: Vector3) -> Dictionary:
	if _query == null:
		_query = PhysicsRayQueryParameters3D.new()
		_query.exclude = [body.get_rid()]
	_query.from = from
	_query.to = to
	_query.collision_mask = mask
	rays += 1
	return _space().intersect_ray(_query)


func _space() -> PhysicsDirectSpaceState3D:
	return get_world_3d().direct_space_state if is_inside_tree() else null


## Floor height and normal under a world point; the node's own height when nothing is there.
func _ground(at: Vector3) -> Array:
	var base: float = loco.global_position.y
	if not follow_ground or not is_inside_tree():
		return [base, Vector3.UP]
	var cell := Vector2i(roundi(at.x / GROUND_CELL), roundi(at.z / GROUND_CELL))
	var seen: Array = _probes.get(cell, [])
	if seen.is_empty() or _clock - seen[0] > GROUND_TTL or absf(seen[1] - base) > 0.03:
		var hit := _cast(Vector3(at.x, base + STEP_HEIGHT + 0.2, at.z), Vector3(at.x, base - 0.6, at.z))
		var found: bool = not hit.is_empty() and hit.normal.y > 0.6
		seen = [_clock, base, found, hit.position.y if found else 0.0, hit.normal if found else Vector3.UP]
		if _probes.size() > 400:
			_probes.clear()
		_probes[cell] = seen
	return [seen[3], seen[4]] if seen[2] else [base, Vector3.UP]


func _shape_body() -> void:
	var h := lerpf(stand_height, CROUCH_HEIGHT, amount)
	var turn := Basis(Vector3.UP, loco.heading)
	_trunk.shape.radius = minf(_aside, FACING_RADIUS if _wall_at < TUCK_FAR else 0.42)
	_trunk.shape.height = h - STEP_HEIGHT
	_trunk.position = Vector3(0, STEP_HEIGHT + (h - STEP_HEIGHT) * 0.5, 0)
	# stairs and slopes ahead must not catch it: a long fast stride reaches several treads up
	var low := STEP_HEIGHT + 0.14 + clampf(0.15 * (_velocity.length() - 1.5), 0.0, 0.55)
	if _wall_at < TUCK_FAR:
		low = 0.36  # a wall, not stairs: the knees count too
	_front.shape.height = h - low
	_front.position = turn * Vector3(0, 0, maxf(_ahead - 0.16, 0.0)) + Vector3.UP * (low + (h - low) * 0.5)


## Reach of the final pose, used by the capsules on the next step.
func _measure_envelope(dt: float) -> void:
	var turn := Basis(Vector3.UP, loco.heading)
	var here := loco.global_position
	var ahead := maxf(0.25, extra_reach)
	var aside := BODY_RADIUS
	for n in ENVELOPE:
		var local: Vector3 = turn.inverse() * (_global(n).origin - here)
		var flesh: float = ENVELOPE[n]
		ahead = maxf(ahead, local.z + flesh)
		aside = maxf(aside, absf(local.x) + flesh)
	# grows at once, shrinks slowly, so arm swing does not make the character jitter at a wall
	_ahead = maxf(ahead, _ahead - lerpf(0.25, 0.8, tuck) * dt)
	_aside = maxf(aside, _aside - 0.25 * dt)


func _blocked() -> bool:
	if not collide or not is_inside_tree():
		return false
	var hit := KinematicCollision3D.new()
	var ahead := move_dir.normalized()
	if not body.test_move(body.global_transform, ahead * 0.06, hit):
		return false
	return hit.get_normal().dot(ahead) < -0.85  # head-on: stand; glancing: slide


## The base moves freely; the capsule follows it, slides along walls and drags the character back.
func _move_body(dt: float) -> void:
	_shape_body()
	var wanted: Vector3 = loco.global_position
	if collide and is_inside_tree():
		body.global_position = Vector3(_at.x, wanted.y, _at.z)
		var motion := Vector3(wanted.x - _at.x, 0, wanted.z - _at.z)
		for i in 3:
			var hit := body.move_and_collide(motion)
			if not hit:
				break
			motion = hit.get_remainder().slide(hit.get_normal()) * Vector3(1, 0, 1)
		wanted.x = body.global_position.x
		wanted.z = body.global_position.z
	loco.global_position = wanted
	if follow_ground and is_inside_tree():
		# highest floor under the body decides the height, eased so stairs do not pop
		var floor_y: float = _ground(wanted)[0]
		# faster travel climbs faster, or the next riser reads as a wall
		var follow := maxf(10.0, 6.0 * _velocity.length())
		wanted.y = lerpf(wanted.y, floor_y, 1.0 - exp(-follow * dt))
		loco.global_position = wanted
	_at = wanted


## Highest floor under the ankle and under the toe of a foot facing `yaw`: a toe never enters a riser.
func _support(at: Vector3, yaw: float) -> Array:
	var under := _ground(at)
	var toe := _ground(at + Basis(Vector3.UP, yaw) * Vector3(0, 0, 0.17))
	var flat: bool = under[1].y > 0.999 and toe[1].y > 0.999
	return toe if flat and toe[0] > under[0] + 0.03 else under


## Where the animation has each foot, moved onto the real floor under it. Also eases `_stand_drop`,
## how far the pelvis must come down so the lower foot reaches. "changed": the clip needs correcting.
func _grounded_feet(dt: float) -> Dictionary:
	var out := {"changed": false}
	var drop := 0.0
	for s in ["l", "r"]:
		var foot := _global("foot_" + s)
		var basis := foot.basis.orthonormalized()
		if not follow_ground:
			out[s] = [foot.origin, basis]
			continue
		var ball := _global("ball_" + s).origin
		var under := _ground(foot.origin)
		var off: float = under[0] - loco.global_position.y
		var normal: Vector3 = under[1]
		var tip := ball - foot.origin
		if normal.y < 0.999 and foot.origin.y - loco.global_position.y < 0.2:
			var tilt := Basis(Quaternion(Vector3.UP, normal))
			basis = tilt * basis
			tip = tilt * tip
		var end := foot.origin + Vector3.UP * off + tip
		var toe_floor := float(_ground(end)[0])
		if foot.origin.y - loco.global_position.y > 0.14:  # a swinging foot: its toes reach past the ball joint
			toe_floor = maxf(toe_floor, float(_ground(end + Vector3(tip.x, 0.0, tip.z).normalized() * 0.04)[0]))
		var need := maxf(toe_floor + 0.008 - end.y, 0.0)
		off += need
		# rise at once, settle gently
		_ground_off[s] = off if off > _ground_off[s] else lerpf(_ground_off[s], off, 1.0 - exp(-14.0 * dt))
		out[s] = [foot.origin + Vector3.UP * _ground_off[s], basis]
		drop = minf(drop, _ground_off[s])
		out.changed = out.changed or absf(_ground_off[s]) > 0.001 or normal.y < 0.999
	_stand_drop = lerpf(_stand_drop, drop, 1.0 - exp(-18.0 * dt))
	return out


func _adapt_standing(dt: float) -> void:
	var poles := {}
	for s in ["l", "r"]:
		poles[s] = _pole(s)
	var goals := _grounded_feet(dt)
	if not goals.changed:
		return
	_set_pelvis(_global("pelvis").origin + Vector3.UP * _stand_drop)
	for s in ["l", "r"]:
		_leg_ik(s, goals[s][0], goals[s][1], poles[s])


func _pole(s: String) -> Vector3:
	var hip := _global("thigh_" + s).origin
	var line := (_global("foot_" + s).origin - hip).normalized()
	var knee := _global("calf_" + s).origin - hip
	return (knee - line * knee.dot(line)).normalized()


func _set_pelvis(world: Vector3) -> void:
	var parent := skeleton.global_transform * skeleton.get_bone_global_pose(skeleton.get_bone_parent(_bone.pelvis))
	skeleton.set_bone_pose_position(_bone.pelvis, parent.affine_inverse() * world)


## Around stance and speed changes: cap the foot's acceleration so a base clip switch cannot
## jerk it, and keep a travelling foot off the floor. Planted feet are never touched.
func _guard_feet(dt: float) -> void:
	for s in ["l", "r"]:
		var foot := _global("foot_" + s)
		var origin: Vector3 = loco.global_position
		var want: Vector3 = foot.origin - origin
		if not _guard.has(s):
			_guard[s] = {"origin": origin, "out": want, "vel": Vector3.ZERO, "raw": want, "lift": 0.0, "on": false}
			continue
		var g: Dictionary = _guard[s]
		var raw_v: Vector3 = want - g.raw
		g.raw = want
		if _guard_left > 0.0:
			g.on = true
		var out := want
		if feet[s].mode == "plant":  # on the floor
			g.on = false
			g.lift = 0.0
		elif g.on:
			var limit := lerpf(MAX_FOOT_ACCEL, MAX_FOOT_ACCEL_30, clampf(dt * 60.0 - 1.0, 0.0, 1.0)) * dt * dt
			var chase: Vector3 = raw_v + (want - g.out - raw_v) * 0.35  # position error, fed back gently
			var vel: Vector3 = (g.vel as Vector3).move_toward(chase, limit)
			out = want + ((g.out as Vector3) + vel - want).limit_length(0.3)
			if _guard_left <= 0.0 and out.distance_to(want) < 0.006:
				g.on = false
		g.vel = out - g.out
		g.out = out
		if OS.has_environment("DBG"): print("G %.3f %s %s want %s out %s on %s gait %s u %s amt %.2f" % [_clock, s, feet[s].mode, str((want*100).round()), str((out*100).round()), g.on, loco._gait, str(feet[s].get("u","")).left(4), amount])
		var shown := out
		if g.on:
			var step_v: Vector3 = g.vel + (origin - g.origin)
			var ball: Vector3 = _global("ball_" + s).origin + (out - want)
			var floor_y: float = _ground(ball)[0]
			if ball.y - floor_y > 0.07:  # a swinging foot: its toes reach past the ball joint, over a step edge
				var toe := (ball - foot.origin) * Vector3(1, 0, 1)
				floor_y = maxf(floor_y, float(_ground(ball + toe.normalized() * 0.04)[0]))
			# ramped, and none for a foot the base holds down: an on/off threshold made a planted foot
			# bob 2 cm every other frame, which an almost straight leg turns into a knee jitter
			var travel := 0.0 if loco._lock[s] != null else Vector2(step_v.x, step_v.z).length() / dt
			var clearance := lerpf(0.008, 0.035, smoothstep(0.1, 0.8, travel))
			g.lift = move_toward(g.lift, maxf(floor_y + clearance - ball.y, 0.0), 1.2 * dt)
			shown.y += maxf(g.lift, floor_y + 0.008 - ball.y)
		else:
			g.lift = 0.0
		g.origin = origin
		if shown.distance_to(want) > 0.002:
			_leg_ik(s, origin + shown, foot.basis.orthonormalized(), _pole(s))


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
	var ahead := Basis(Vector3.UP, _foot_yaw(s)) * Vector3(0, 0, 0.17)
	var here_floor := _ground(ground)
	var toe_floor := _ground(ground + ahead)
	if here_floor[1].y > 0.999 and toe_floor[1].y > 0.999 and toe_floor[0] < here_floor[0] - 0.05:
		ground -= ahead * 0.75  # keep the whole sole on the upper tread
	var floor_hit := _support(ground, _foot_yaw(s))
	ground.y = floor_hit[0]
	var heel := -30.0 if s == "r" and _velocity.length() < 0.15 else 0.0
	var pose := _foot_pose(s, ground, _foot_yaw(s), heel)
	var normal: Vector3 = floor_hit[1]
	if normal.y < 0.999:
		var tilt := Basis(Quaternion(Vector3.UP, normal))
		pose = [ground + tilt * (pose[0] - ground), tilt * (pose[1] as Basis)]
	return pose


func _start_step(s: String, mode: String, duration: float) -> void:
	var f: Dictionary = feet[s]
	f.mode = mode
	f.from = f.pos
	f.from_basis = f.basis
	f.u = 0.0
	f.time = duration
	f.erase("goal")
	f.erase("gap")


func _update_feet(dt: float, natural: Dictionary) -> void:
	for s in ["l", "r"]:
		var f: Dictionary = feet[s]
		var trail := Vector2(f.pos.x - skeleton.global_position.x, f.pos.z - skeleton.global_position.z).length() if f.mode != "base" else 0.0
		if f.mode == "plant" and (trail > MAX_TRAIL or (not _want and _velocity.length() > 1.0)):
			var moving_out: bool = not _want and _velocity.length() > 1.0
			_start_step(s, "swing" if _want and _velocity.length() < ENGAGE_SPEED else "release", RELEASE_MOVING if moving_out else 0.18)
		if _want and f.mode == "base" and _velocity.length() < ENGAGE_SPEED:  # take over exactly where the animation has the foot
			f.mode = "plant"
			f.pos = natural[s][0]
			f.basis = natural[s][1]
			if f.pos.y - _ground(f.pos)[0] > ANKLE_Y + 0.03:
				_start_step(s, "swing", QUICK_STEP)
		elif _want and f.mode == "release" and _velocity.length() < ENGAGE_SPEED:
			_start_step(s, "swing", QUICK_STEP)
		if f.mode == "swing" or f.mode == "release":
			f.u = minf(f.u + dt / f.time, 1.0)
			var goal: Array
			if f.mode == "release":
				goal = natural[s]
			else:
				if f.u < 0.72 or not f.has("goal"):  # the landing spot is fixed before touchdown
					f.goal = _landing(s, (1.0 - f.u) * f.time, f.time)
				goal = f.goal
			var w: float = smoothstep(0.12, 0.88, f.u)  # travel only while the sole is clear
			var pos: Vector3 = (f.from as Vector3).lerp(goal[0], w)
			if f.mode == "release" and _velocity.length() > 1.0:
				# on the move the animation is not a fixed target: ride on it and fade the gap out
				if not f.has("gap"):
					f.gap = (f.from as Vector3) - (goal[0] as Vector3)
				var u: float = f.u
				pos = (goal[0] as Vector3) + (f.gap as Vector3) * (1.0 - u * u * u * (u * (u * 6.0 - 15.0) + 10.0))
			pos.y += (STEP_LIFT + 0.35 * absf(goal[0].y - f.from.y)) * sin(PI * f.u)
			if f.mode == "swing":  # clear stair edges under the travelling foot
				pos.y = maxf(pos.y, _support(pos, _foot_yaw(s))[0] + ANKLE_Y * w)
			var other: String = "r" if s == "l" else "l"
			if feet[other].mode != "base":  # pass around the standing leg
				var away: Vector3 = (pos - feet[other].pos) * Vector3(1, 0, 1)
				if away.length() < 0.20:
					var side := Basis(Vector3.UP, _yaw()).x * (1.0 if s == "l" else -1.0)
					pos += side * (0.20 - away.length()) * sin(PI * clampf((f.u - 0.12) / 0.76, 0.0, 1.0))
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
	# feet are taken over from, and handed back to, the ground-adapted clip, never the flat one
	var natural := _grounded_feet(dt)
	var pole := {}
	for s in ["l", "r"]:
		var foot := _global("foot_" + s)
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

	var pelvis := _global("pelvis").origin + Vector3.UP * _stand_drop
	var middle := 0.0
	for s in ["l", "r"]:
		if feet[s].mode != "base":
			middle += 0.5 * (_ground(feet[s].pos)[0] - skeleton.global_position.y)
	_low = lerpf(_low, clampf(middle, -0.2, 0.22), 1.0 - exp(-8.0 * dt))
	var target := skeleton.global_position + turn * Vector3(_sway, PELVIS_HEIGHT + _low, 0.013 - PELVIS_BACK)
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
	var lift := 0.0
	for s in ["l", "r"]:
		var ankle: Vector3 = feet[s].pos if feet[s].mode != "base" else natural[s][0]
		var line := pelvis + _global("thigh_" + s).origin - _global("pelvis").origin - ankle
		var flat := Vector2(line.x, line.z).length()
		if line.length() < MIN_LEG:
			lift = maxf(lift, sqrt(maxf(MIN_LEG * MIN_LEG - flat * flat, 0.0)) - line.y)
	_lift = move_toward(_lift, minf(lift, 0.22), 1.0 * dt)
	pelvis.y += _lift + _knee_lift * w
	_set_pelvis(pelvis)

	var right := turn.x
	var lean := deg_to_rad(lerpf(extra_lean, -7.0, tuck)) * w
	_set_world_basis("spine_01", Basis(right, lean) * _global("spine_01").basis)
	_set_world_basis("neck_01", Basis(right, -lean * 0.8) * _global("neck_01").basis)

	for s in ["l", "r"]:
		var f: Dictionary = feet[s]
		var goal: Vector3 = f.pos if f.mode != "base" else natural[s][0]
		var basis: Basis = f.basis if f.mode != "base" else natural[s][1]
		var forward := turn * Vector3(0.28 if s == "l" else -0.28, 0.0, 1.0).normalized()
		var behind := -turn.z.dot(goal - _global("thigh_" + s).origin)
		# a trailing leg turns out a little, so the bent knee goes beside the shin instead of down
		_splay[s] = move_toward(_splay[s], smoothstep(0.0, 0.35, behind), 2.5 * dt)
		var out := right * (KNEE_OUT if s == "l" else -KNEE_OUT) * float(_splay[s])
		_leg_ik(s, goal, basis, (pole[s] as Vector3).lerp((forward + out).normalized(), w).normalized())
		if f.mode != "base" and goal.y - _ground(goal)[0] < 0.16:
			var toe := (basis * _rest_basis("foot_" + s).inverse()).z
			var flat := Basis(Vector3.UP, atan2(toe.x, toe.z)) * _rest_basis("ball_" + s)
			flat = Basis(Quaternion(Vector3.UP, _ground(goal)[1])) * flat
			_set_world_basis("ball_" + s, Basis(_global("ball_" + s).basis.get_rotation_quaternion().slerp(flat.get_rotation_quaternion(), w)))
	_braking = 1.0 if loco.state == "stop" and loco._gait == "Sprint" else move_toward(_braking, 0.0, 1.2 * dt)
	# a deep trailing leg would put its knee on the floor: the hips ride a little higher over it
	var short := -1.0
	for s in ["l", "r"]:
		var knee := _global("calf_" + s).origin
		short = maxf(short, lerpf(KNEE_FLOOR, BRAKE_KNEE_FLOOR, _braking) - (knee.y - float(_ground(knee)[0])))
	var raise := clampf(_knee_lift + short * 1.5, 0.0, lerpf(KNEE_LIFT_MAX, BRAKE_LIFT_MAX, _braking)) \
		if w > lerpf(0.99, 0.35, _braking) else 0.0
	_knee_lift = move_toward(_knee_lift, raise, lerpf(0.4, 0.85, _braking) * dt)
	_low_ready(w * ready_arms)
	if ready_arms > 0.0:
		_clear_hands(dt)


## Hands held together in front of the lower chest, muzzle-down grip without a weapon.
func _low_ready(w: float) -> void:
	if w <= 0.001:
		return
	var turn := Basis(Vector3.UP, _yaw())
	var aims := {"r": [Vector3(-0.30, -0.93, 0.10), Vector3(0.50, -0.12, 0.86)],
		"l": [Vector3(0.12, -0.72, 0.68), Vector3(-0.78, 0.02, 0.62)]}
	for s in aims:
		var u0 := _rest_at("lowerarm_" + s) - _rest_at("upperarm_" + s)
		var f0 := _rest_at("hand_" + s) - _rest_at("lowerarm_" + s)
		var u: Vector3 = (aims[s][0] as Vector3).normalized().slerp((TUCKED[s][0] as Vector3).normalized(), tuck)
		var f: Vector3 = (aims[s][1] as Vector3).normalized().slerp((TUCKED[s][1] as Vector3).normalized(), tuck)
		var n0 := u0.cross(f0).normalized()
		var n := u.cross(f).normalized()
		var upper := turn * _frame(u, n) * _frame(u0, n0).transposed()
		var lower := turn * _frame(f, n) * _frame(f0, n0).transposed()
		var goals := [["upperarm_", upper], ["lowerarm_", lower], ["hand_", lower]]
		for item in goals:
			var bone: String = item[0] + s
			var now := _global(bone).basis.get_rotation_quaternion()
			var want: Quaternion = ((item[1] as Basis) * _rest_basis(bone)).orthonormalized().get_rotation_quaternion()
			_set_world_basis(bone, Basis(now.slerp(want, w)))


## Halfway between the arm swing and the low ready a hand can cross a raised thigh:
## swing that arm out just far enough to pass beside it.
func _clear_hands(dt: float) -> void:
	var right := Basis(Vector3.UP, _yaw()).x
	for s in ["l", "r"]:
		var wrist := _global("hand_" + s).origin
		var tip := _global("middle_02_" + s).origin
		var need := 0.0
		for leg in ["l", "r"]:
			var near := Geometry3D.get_closest_points_between_segments(wrist, tip, _global("thigh_" + leg).origin, _global("calf_" + leg).origin)
			need = maxf(need, HAND_CLEAR - near[0].distance_to(near[1]))
		var shoulder := _global("upperarm_" + s).origin
		var angle := need / maxf(shoulder.distance_to(wrist), 0.2) * 1.4
		_hand_out[s] = move_toward(_hand_out[s], angle, (3.0 if angle > _hand_out[s] else 1.0) * dt)
		if _hand_out[s] > 0.001:
			var away := right * (1.0 if s == "l" else -1.0)
			var axis := (wrist - shoulder).cross(away).normalized()
			_set_world_basis("upperarm_" + s, Basis(axis, _hand_out[s]) * _global("upperarm_" + s).basis)


func _rest_at(bone: String) -> Vector3:
	return skeleton.get_bone_global_rest(_bone[bone]).origin


func _length(a: String, b: String) -> float:
	return skeleton.get_bone_global_rest(_bone[a]).origin.distance_to(skeleton.get_bone_global_rest(_bone[b]).origin)


func _leg_ik(s: String, goal: Vector3, foot_basis: Basis, pole: Vector3) -> void:
	var hip := _global("thigh_" + s)
	var knee := _global("calf_" + s).origin
	var ankle := _global("foot_" + s).origin
	var la := hip.origin.distance_to(knee)
	var lb := knee.distance_to(ankle)
	var line := goal - hip.origin
	# a knee does not fold tighter than this: a foot brought closer to the hip stays this far out
	var folded := sqrt(la * la + lb * lb + 2.0 * la * lb * cos(deg_to_rad(MAX_KNEE_BEND)))
	var d := clampf(line.length(), maxf(absf(la - lb) + 0.03, folded), (la + lb) * 0.999)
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
