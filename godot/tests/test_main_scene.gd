extends SceneTree
## Plays the real main scene:  godot --headless --path godot -s tests/test_main_scene.gd
## Checks that Ethan there uses the new locomotion, stays out of walls and furniture and does not skate.

func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var main: Node3D = load("res://main.tscn").instantiate()
	root.add_child(main)
	main.set_process(false)
	var man: EthanLocomotion = main.ethan
	var fails: Array[String] = []
	var rng := RandomNumberGenerator.new()
	rng.seed = 7
	var slide: Array[float] = []
	var prev := {}
	var inside := 0
	var travelled := 0.0
	var states := {}
	var max_gap := 0.0
	var by := {}
	for seg in 90:
		# random play: direction, stick force, crouch / tactical / sprint / strafe toggles
		main.stick_finger = 0
		main.stick = Vector2.ZERO if rng.randf() < 0.2 else Vector2.from_angle(rng.randf() * TAU) * [0.5, 1.0][rng.randi() % 2]
		if rng.randf() < 0.15:
			main._toggle_crouch()
		if rng.randf() < 0.15:
			main.tactical = not main.tactical
		if rng.randf() < 0.1:
			main.sprinting = not main.sprinting
		if rng.randf() < 0.15:
			main._toggle_strafe()
		for i in int(rng.randf_range(0.2, 2.5) * 60):
			var before := man.position
			main._process(1.0 / 60.0)
			travelled += man.position.distance_to(before)
			states[man.state] = true
			var at := Vector2(man.position.x, man.position.z)
			for r: Rect2 in main.ROOM.SOLIDS:
				if r.grow(main.BODY_RADIUS - 0.02).has_point(at):
					inside += 1
			var clamped: bool = absf(man.position.x) > 5.399 or absf(man.position.z) > 4.399
			for r: Rect2 in main.ROOM.SOLIDS:
				if r.grow(main.BODY_RADIUS + 0.01).has_point(at):
					clamped = true
			for b in ["ball_l", "ball_r"]:
				var s := man.skeleton
				var p: Vector3 = s.global_transform * s.get_bone_global_pose(s.find_bone(b)).origin
				var floor_y: float = s.get_bone_global_rest(s.find_bone(b)).origin.y + 0.012
				if prev.has(b) and p.y < floor_y and prev[b].y < floor_y:
					var v := Vector2(p.x - prev[b].x, p.z - prev[b].z).length() * 60.0
					slide.append(v)
					var key := "%s%s%s" % [man.state, " crouch" if man.crouch else "", " AT-WALL" if clamped else ""]
					if not by.has(key):
						by[key] = [0, 0]
					by[key][0] += 1
					if v > 0.1:
						by[key][1] += 1
				prev[b] = p
			max_gap = maxf(max_gap, 0.094 - man._leg_gap())
	slide.sort()
	var p95: float = slide[int(slide.size() * 0.95)]
	if inside > 0:
		fails.append("inside a solid for %d frames" % inside)
	if p95 > 0.10:
		fails.append("foot slide")
	if max_gap > 0.01:
		fails.append("legs closer than 8.4 cm")
	if travelled < 30.0 or states.size() < 5:
		fails.append("scene did not exercise the controller")
	# every LOD must show exactly its own meshes
	for level in 3:
		man.set_lod(level)
		for i in 3:
			for m: MeshInstance3D in man._lod_meshes[i]:
				if m.visible != (i == level) or (i == level and m.get_node(m.skeleton) != man.skeleton):
					fails.append("LOD %d meshes wrong" % level)
	if OS.get_cmdline_user_args().has("--verbose"):
		for k in by:
			print("  %-24s contact frames %5d  sliding %4d" % [k, by[k][0], by[k][1]])
	main._crowd()
	for i in 120:
		main._process(1.0 / 60.0)
	if main.extras.size() != 5 or main.extras[0].state != "idle":
		fails.append("crowd button")
	print("travelled %.0f m  states %s  slide p95 %.2f m/s  worst leg shortfall %.3f m  frames in solids %d" % [travelled, states.keys(), p95, max_gap, inside])
	print("main scene: ", "PASS" if fails.is_empty() else "FAIL " + str(fails))
	quit(0 if fails.is_empty() else 1)
