# Ethan Cole: in-engine test (Godot 4.5.1, Mobile renderer)

The repository had no game, engine or camera. Godot 4 was chosen for this test; the project is in `godot/`.
The camera is an **assumption** (perspective, 50° down, 25° yaw, FOV 35°, 9 m), not an existing AFTERLIGHT camera.
The originals and `game/source/ethan_game.blend` are unchanged.

## Import
- GLB (glTF 2.0) imports directly: 53-bone `Skeleton3D`, one `AnimationPlayer`, 11 clips.
- Godot's automatic mesh LOD is off (`meshes/generate_lods=false`), so only our three levels are tested.
- LOD1/2 meshes are attached to the LOD0 skeleton at load time (`scripts/ethan.gd`).
- Textures are VRAM compressed (ETC2/ASTC enabled for Android). Loop modes are set in code.

The updated GLBs are in `godot/ethan/`; `game/exports/` keeps the previous delivery.

## Clips (temporary, not production animation)
Idle, Walk, Run, TurnLeft, TurnRight, Aim, Shoot, CrouchDown, CrouchIdle, Start, Stop.
The pistol is a placeholder box.

## Deformation (LOD0, measured in Blender, `game/source/deform_report.json`)
| Clip | Skin crossings before → after | Worst edge stretch before → after |
|---|---|---|
| Walk | 38 → 28 | 2.7 → 2.3 |
| Run | 61 → 40 | 5.1 → 3.8 |
| Crouch | 105 → 65 | 5.9 → 3.8 |
| Aim (new grip pose) | 30 after | 2.3 after |

- Hand-against-hand crossings are 0 in all 11 clips. The earlier 220+ were in the closed-fist test pose.
- The left hand sits just under the right one in Aim; it does not wrap the grip. The 30 remaining crossings are on the body, not the hands.
- Remaining crossings are skin folds (knee, groin, armpit). Removing them needs hand-painted weights or corrective shapes.

## LOD
| Level | Triangles (Ethan) | Starts at camera distance |
|---|---|---|
| LOD0 | 56,970 | 0 m |
| LOD1 | 17,184 | 12 m (±0.75) |
| LOD2 | 6,184 | 20 m (±0.75) |

LOD1/LOD2 bodies were re-decimated evenly and borrow LOD0's surface normals.
Pixels changed by a swap, in a box around the character: about 0.25% (0↔1) and 0.4% (1↔2).
A camera sweep switched once at each threshold, with no flicker.

## Measurements (desktop software renderer, 1600x900; NOT Android performance)
- Frame triangles, shadows included: room 2,484; with LOD0 116,424; LOD1 36,852; LOD2 14,852.
- Draw calls: room 162, plus 6 per Ethan.
- Ethan textures: about 9.1 MB for LOD0, 11.9 MB with all three loaded.
- Whole scene video memory: 94 MB (depends on resolution and device).

## Android
Not tested on a device or emulator: this environment has no GPU and no KVM. No frame rate is claimed.
A test APK (arm64, Android 7+, Vulkan, test signing key) builds from the `Android` preset.
It was built and its signature verified, but it has never been launched.
It was recompressed, re-aligned and re-signed to make it smaller.
On screen it shows FPS, slow-frame time, LOD, triangles and memory. Buttons: Aim, Shoot, Crouch, Zoom, LOD, +5 Ethan.

## Limits
- Box furniture and simple collision; no door interaction.
- Walk and Run are pose tests; feet slide.

## Rebuild
`python tools/blender/godot_prep.py`, then `godot --headless --path godot --import`.
Screenshots: `godot --path godot -- --shots=<dir>`.
