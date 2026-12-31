extends Node
## Automated screenshots and measurements from inside the engine.

var out := ""
var main: Node3D
var report := {}


func frames(n := 4) -> void:
	for i in n:
		await RenderingServer.frame_post_draw


func grab() -> Image:
	await frames()
	return get_viewport().get_texture().get_image()


func save(name: String) -> void:
	var img: Image = await grab()
	img.save_png("%s/%s.png" % [out, name])


func setup(anim: String, at: float, pos := Vector3.ZERO, heading := 0.6, d := 9.0, level := 0) -> void:
	var e: Ethan = main.ethan
	e.position = pos
	e.rotation.y = heading
	e.set_lod(level)
	e.pose(anim, at)
	main.dist = d
	main._place_camera(pos)


func _ready() -> void:
	main = get_parent()
	var e: Ethan = main.ethan
	await frames(8)
	report.renderer = RenderingServer.get_current_rendering_method()
	report.adapter = RenderingServer.get_video_adapter_name()
	report.bones = e.skeleton.get_bone_count()
	report.clips = e.anim.get_animation_list()
	setup("Idle", 0.0)
	await save("play_view")
	setup("Idle", 0.0, Vector3.ZERO, 0.4, 4.2)
	await save("play_close")
	setup("Walk", 0.0, Vector3(-0.5, 0, 0.6), 1.3, 6.0)
	await save("walk")
	setup("Run", 0.1, Vector3(0.2, 0, 1.0), -1.2, 6.0)
	await save("run")
	setup("Aim", 0.0, Vector3(-0.3, 0, 0.5), 2.4, 6.0)
	await save("aim")
	e.flash.visible = true
	setup("Shoot", 0.07, Vector3(-0.3, 0, 0.5), 0.9, 6.0)
	await save("shoot")
	e.flash.visible = false
	setup("CrouchIdle", 0.0, Vector3(3.5, 0, -1.1), -1.3, 6.0)
	await save("crouch")
	setup("TurnLeft", 0.14, Vector3(0, 0, 0.4), 0.0, 5.0)
	await save("turn")
	setup("Start", 0.17, Vector3(0, 0, 0.4), 1.4, 5.0)
	await save("start")
	setup("Stop", 0.37, Vector3(0, 0, 0.4), 1.4, 5.0)
	await save("stop")
	setup("Idle", 0.0, Vector3(1.55, 0, -4.35), 0.2, 6.5)
	await save("scale_door")
	setup("Idle", 0.0, Vector3(0.95, 0, -0.45), 0.9, 6.0)
	await save("scale_table")
	setup("Idle", 0.0, Vector3(-4.3, 0, 0.6), 1.2, 6.5)
	await save("scale_sofa")
	await lod_tests()
	await stats()
	var f := FileAccess.open(out + "/engine_report.json", FileAccess.WRITE)
	f.store_string(JSON.stringify(report, "  "))
	f.close()
	print("CAPTURE DONE")
	get_tree().quit()


func difference(a: Image, b: Image, height_px: int) -> Dictionary:
	## pixel change inside the box around the character when the LOD swaps
	var w := a.get_width()
	var h := a.get_height()
	var half := int(height_px * 0.75)
	var changed := 0
	var total := 0
	var summed := 0.0
	for y in range(maxi(h / 2 - half, 0), mini(h / 2 + half, h)):
		for x in range(w / 2 - half, w / 2 + half):
			var p := a.get_pixel(x, y)
			var q := b.get_pixel(x, y)
			var d := (absf(p.r - q.r) + absf(p.g - q.g) + absf(p.b - q.b)) / 3.0
			summed += d
			total += 1
			if d > 0.08:
				changed += 1
	return {"changed_pct_of_box": snappedf(100.0 * changed / total, 0.01), "mean_diff_255": snappedf(255.0 * summed / total, 0.01)}


func lod_tests() -> void:
	var e: Ethan = main.ethan
	var swaps := {}
	for d in [6.0, 9.0, 12.0, 16.0, 20.0, 26.0]:
		var shots := []
		for level in 3:
			setup("Walk", 0.27, Vector3.ZERO, 0.6, d, level)
			shots.append(await grab())
			shots[level].save_png("%s/lod%d_%dm.png" % [out, level, int(d)])
		var head: Vector2 = main.camera.unproject_position(e.position + Vector3(0, 1.78, 0))
		var feet: Vector2 = main.camera.unproject_position(e.position)
		var tall := int(head.distance_to(feet))
		swaps["%d" % int(d)] = {"character_px_tall": tall, "LOD0_to_1": difference(shots[0], shots[1], tall),
			"LOD1_to_2": difference(shots[1], shots[2], tall)}
	report.lod_swap = swaps
	# camera sweep out and back with the walk cycle running: record every automatic switch
	var events := []
	var level := 0
	e.anim.play("Walk")
	for i in 240:
		var d := 6.0 + 20.0 * (1.0 - absf(i - 120) / 120.0)
		main.dist = d
		main._place_camera(e.position)
		var next: int = main.lod_for(d, level)
		if next != level:
			events.append({"distance_m": snappedf(d, 0.1), "from": level, "to": next})
			level = next
		e.set_lod(level)
		e.anim.advance(1.0 / 30.0)
		if i % 20 == 0:
			await save("sweep_%03d" % i)
		else:
			await frames(1)
	report.lod_sweep_switches = events


func info() -> Dictionary:
	await frames(6)
	var get := RenderingServer.get_rendering_info
	return {"triangles_in_frame": get.call(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME),
		"draw_calls": get.call(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
		"video_mem_mb": snappedf(get.call(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1048576.0, 0.1),
		"texture_mem_mb": snappedf(get.call(RenderingServer.RENDERING_INFO_TEXTURE_MEM_USED) / 1048576.0, 0.1),
		"buffer_mem_mb": snappedf(get.call(RenderingServer.RENDERING_INFO_BUFFER_MEM_USED) / 1048576.0, 0.1)}


func stats() -> void:
	var e: Ethan = main.ethan
	var s := {}
	setup("Idle", 0.0)
	e.visible = false
	s.room_only = await info()
	e.visible = true
	for level in 3:
		e.set_lod(level)
		s["room_plus_LOD%d" % level] = await info()
	report.stats = s
	var textures := []
	for level in 3:
		for m: MeshInstance3D in e.meshes[level]:
			for i in m.mesh.get_surface_count():
				var mt := m.get_active_material(i) as BaseMaterial3D
				for t in [mt.albedo_texture, mt.normal_texture if mt.normal_enabled else null]:
					if t:
						var img: Image = t.get_image()
						var row := {"lod": level, "file": t.resource_path.get_file(), "size": "%dx%d" % [img.get_width(), img.get_height()],
							"format": img.get_format(), "compressed": img.is_compressed(), "bytes": img.get_data().size()}
						if not textures.has(row):
							textures.append(row)
	report.textures = textures
