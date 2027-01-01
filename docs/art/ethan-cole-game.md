# Ethan Cole: game version

Branch `art/ethan-cole-game`. Not merged; waiting for review. The originals under `body-base/` are unchanged.

## Triangles
| Version | Body | Hair, beard, brows, lashes | Eyes | Total | Skin / hair texture |
|---|---|---|---|---|---|
| Before | 26,756 | 160,120 | 2,040 | 188,916 | 11 materials, 15 images |
| LOD0 | 26,756 | 29,366 | 848 | 56,970 | 2048 / 2048 |
| LOD1 | 11,236 | 5,612 | 338 | 17,186 | 1024 / 1024 |
| LOD2 | 4,012 | 2,048 | 126 | 6,186 | 512 / 512 |

Each LOD: 4 materials, 3 meshes, 4 draw primitives, 1 skin (53 bones).

## File sizes (bytes)
| File | Size |
|---|---|
| Before: ethan_body_base.glb | 29,723,060 |
| Before: ethan_body_base.blend | 31,174,213 |
| ethan_LOD0.glb (with 5 test clips) | 5,477,324 |
| ethan_LOD1.glb | 2,013,424 |
| ethan_LOD2.glb | 657,628 |
| ethan_game.blend (all LODs; LOD1/2 hidden) | 7,160,702 |

## Animation test (LOD0, numbers in renders/anim_report.json)
- Clips: walk, run, bend, aim, arms and legs.
- Hair drift on the scalp: 0 mm. Beard movement against skin: at most 2.4 mm.
- Body edge stretch p99: 1.17 to 1.43; worst edge 7x (arms-and-legs clip).
- Some new skin self-intersections appear in folds and closed fingers (6 to 261 per clip).
- The earlier body-base rig test used a skeleton that did not fit the shaped body (hands about 10 cm off). Joints are now placed from the mesh.

## Limits
- Not tested in a game engine or on an Android device.
- The clips are tests, not production animations. Only LOD0 carries them; LOD1/2 use the same skeleton.
- LOD2 hair looks faceted up close; it is meant for distance. LOD switch distances are not set.
- One hair layer uses alpha blending; check sorting in the engine.
- Import textures as ASTC: the GLB compression reduces download size, not GPU memory.

## Rebuild
`OUT=<dir> SOURCE=art/characters/ethan-cole/body-base/source/ethan_body_base.blend python tools/blender/game.py`, then `tools/blender/game_review.py` with the same variables. Needs the setup from the body-base build.
