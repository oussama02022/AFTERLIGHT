class_name Locomotion
extends Node3D
## Ethan locomotion: AnimationTree state machine + 8-way blend spaces.
## Movement speed comes from each clip's measured root motion, so feet and ground stay matched.

const GLB := "res://ethan_anim/ethan_anim.glb"
const DIRS := ["Fwd", "Fwd_L", "L", "Bwd_L", "Bwd", "Bwd_R", "R", "Fwd_R"]
## playback rate per gait (also scales the ground speed)
const RATE := {"walk": 1.25, "run": 0.75, "sprint": 0.72, "crouch": 1.3}
const PREFIX := {"walk": "Walk_", "run": "Jog_", "crouch": "Crouch_"}
const ACCEL_TIME := 0.25

var clips: Dictionary
var anim: AnimationPlayer
var skeleton: Skeleton3D
var tree := AnimationTree.new()
var playback: AnimationNodeStateMachinePlayback

# commands, set by whoever drives the character
var move_dir := Vector3.ZERO  # world space, zero = stand
var gait := "walk"            # walk | run | sprint
var crouch := false
var face_dir := Vector3.ZERO  # non-zero = keep facing this way (strafe / aim)

var heading := 0.0
var state := "idle"
var factor := 0.0             # 0..1 start/stop ramp
var local_angle := 0.0        # movement direction relative to the body
var move_world := Vector3.ZERO
var was_crouched := false
var one_shot := 0.0
var turn_time := 0.0
var turn_from := 0.0
var turn_by := 0.0
var turn_clip := ""


static func clip_name(prefix: String, d: String) -> String:
	if d == "L":
		return prefix + ("Left" if prefix != "Walk_" else "L")
	if d == "R":
		return prefix + ("Right" if prefix != "Walk_" else "R")
	return prefix + d


func _ready() -> void:
	clips = JSON.parse_string(FileAccess.get_file_as_string("res://ethan_anim/clips.json"))
	var model: Node3D = load(GLB).instantiate()
	add_child(model)
	skeleton = model.find_children("*", "Skeleton3D", true, false)[0]
	anim = model.find_children("*", "AnimationPlayer", true, false)[0]
	for n in anim.get_animation_list():
		var once: bool = n.begins_with("Turn") or n.ends_with("Enter") or n.ends_with("Exit")
		anim.get_animation(n).loop_mode = Animation.LOOP_NONE if once else Animation.LOOP_LINEAR
	_build_tree(model)


func _anim_node(n: String) -> AnimationNodeAnimation:
	var a := AnimationNodeAnimation.new()
	a.animation = n
	return a


func _scaled(source: AnimationNode) -> AnimationNodeBlendTree:
	var bt := AnimationNodeBlendTree.new()
	bt.add_node("move", source)
	bt.add_node("rate", AnimationNodeTimeScale.new())
	bt.connect_node("rate", 0, "move")
	bt.connect_node("output", 0, "rate")
	return bt


func _point(i: int) -> Vector2:  # x = left, y = forward
	var a := TAU * i / 8.0
	return Vector2(sin(a), cos(a))


func _build_tree(model: Node) -> void:
	var sm := AnimationNodeStateMachine.new()
	sm.add_node("idle", _anim_node("Idle"))
	sm.add_node("crouch_idle", _anim_node("Crouch_Idle"))
	for g in PREFIX:
		var bs := AnimationNodeBlendSpace2D.new()
		bs.min_space = Vector2(-1.1, -1.1)
		bs.max_space = Vector2(1.1, 1.1)
		bs.sync = true
		for i in 8:
			bs.add_blend_point(_anim_node(clip_name(PREFIX[g], DIRS[i])), _point(i))
		sm.add_node(g, _scaled(bs))
	sm.add_node("sprint", _scaled(_anim_node("Sprint")))
	for n in ["Crouch_Enter", "Crouch_Exit", "Turn90_L", "Turn90_R", "Turn180_L", "Turn180_R"]:
		sm.add_node(n, _scaled(_anim_node(n)))
	var names := ["idle", "crouch_idle", "walk", "run", "crouch", "sprint", "Crouch_Enter", "Crouch_Exit",
		"Turn90_L", "Turn90_R", "Turn180_L", "Turn180_R"]
	var start := AnimationNodeStateMachineTransition.new()
	sm.add_transition("Start", "idle", start)
	for a in names:
		for b in names:
			if a != b:
				var t := AnimationNodeStateMachineTransition.new()
				t.xfade_time = 0.15 if b.begins_with("Turn") else ACCEL_TIME
				sm.add_transition(a, b, t)
	tree.tree_root = sm
	model.add_child(tree)
	tree.anim_player = tree.get_path_to(anim)
	tree.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	tree.active = true
	playback = tree.get("parameters/playback")
	playback.start("idle")  # without this the tree stays on the rest pose until the first travel()
	tree.advance(0.0)


func _go(next: String) -> void:
	if next != state:
		state = next
		playback.travel(next)


func _velocity_of(prefix: String, d: String) -> Vector2:
	var v: Array = clips[clip_name(prefix, d)].velocity_mps
	return Vector2(v[0], v[1])


## Blend position and natural ground velocity for a direction (radians, 0 = forward, + = left).
func blend_for(g: String, angle: float) -> Array:
	var k := int(floor(fposmod(angle, TAU) / (TAU / 8.0))) % 8
	var j := (k + 1) % 8
	var d := Vector2(sin(angle), cos(angle))
	var a := _velocity_of(PREFIX[g], DIRS[k])
	var b := _velocity_of(PREFIX[g], DIRS[j])
	var den := d.cross(a - b)
	var t := clampf(d.cross(a) / den, 0.0, 1.0) if absf(den) > 0.0001 else 0.0
	return [_point(k).lerp(_point(j), t), a.lerp(b, t)]


func _start_turn(diff: float) -> void:
	var half := absf(diff) > deg_to_rad(135)
	turn_clip = ("Turn180_" if half else "Turn90_") + ("L" if diff > 0 else "R")
	turn_from = heading
	turn_by = diff
	turn_time = 0.0
	tree.set("parameters/%s/rate/scale" % turn_clip, 1.7)
	_go(turn_clip)


func step(delta: float) -> void:
	var moving := move_dir.length() > 0.1
	var facing := face_dir if face_dir.length() > 0.1 else move_dir
	var target := atan2(facing.x, facing.z) if facing.length() > 0.1 else heading
	var diff := angle_difference(heading, target)
	one_shot = maxf(one_shot - delta, 0.0)

	if turn_clip != "":
		if moving:
			turn_clip = ""
		else:
			turn_time += delta * 1.7
			var curve: Array = clips[turn_clip].yaw_curve
			var length: float = clips[turn_clip].seconds
			var i := clampf(turn_time / length, 0.0, 1.0) * (curve.size() - 1)
			var y: float = lerpf(curve[int(i)], curve[mini(int(i) + 1, curve.size() - 1)], i - int(i))
			heading = turn_from + turn_by * (y / curve[-1])
			if turn_time >= length:
				turn_clip = ""

	if moving:
		var g := "crouch" if crouch else gait
		if face_dir.length() > 0.1 and g == "sprint":
			g = "run"
		heading += clampf(diff, -9.0 * delta, 9.0 * delta)
		var rel := angle_difference(heading, atan2(move_dir.x, move_dir.z))
		if factor == 0.0:
			local_angle = rel
		local_angle = rotate_toward(local_angle, rel, 7.0 * delta)
		factor = minf(factor + delta / ACCEL_TIME, 1.0)
		var vel := Vector2.ZERO
		if g == "sprint":
			vel = Vector2(0, clips.Sprint.velocity_mps[1])
			local_angle = 0.0
		else:
			var r := blend_for(g, local_angle)
			tree.set("parameters/%s/move/blend_position" % g, r[0])
			vel = r[1]
		tree.set("parameters/%s/rate/scale" % g, RATE[g])
		_go(g)
		move_world = Basis(Vector3.UP, heading) * Vector3(vel.x, 0, vel.y) * RATE[g]
		one_shot = 0.0
	else:
		factor = maxf(factor - delta / ACCEL_TIME, 0.0)
		if turn_clip == "":
			if crouch != was_crouched and factor == 0.0:
				var n := "Crouch_Enter" if crouch else "Crouch_Exit"
				tree.set("parameters/%s/rate/scale" % n, 1.2)
				one_shot = clips[n].seconds / 1.2 - 0.1
				_go(n)
			elif one_shot == 0.0:
				if absf(diff) > deg_to_rad(50) and not crouch:
					_start_turn(diff)
				else:
					heading += clampf(diff, -5.0 * delta, 5.0 * delta)
					_go("crouch_idle" if crouch else "idle")
	was_crouched = crouch
	position += move_world * factor * delta
	rotation.y = heading
	tree.advance(delta)
