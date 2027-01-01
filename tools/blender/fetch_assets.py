"""Build the MakeHuman CC0 face assets from the npm package ara3d-data@1.4.0 (CC0-1.0),
for environments where files.makehumancommunity.org is not reachable.

Usage: python3 fetch_assets.py <unpacked ara3d-data/assets dir> <out dir>
Writes the same .mhclo/.obj/.mhmat names build_head.py looks for.
"""
import gzip
import json
import shutil
import struct
import sys
from pathlib import Path

src, out = Path(sys.argv[1]), Path(sys.argv[2])
TYPES = {"Float32Array": "f", "Uint32Array": "I", "Uint16Array": "H", "Int16Array": "h", "Uint8Array": "B"}


def read_pack(path):
    d = gzip.open(path).read()
    assert d[:4] == b"MHP1", path
    n = struct.unpack("<I", d[4:8])[0]
    head, body = json.loads(d[8:8 + n]), d[8 + n:]
    arrays = {}
    for a in head["arrays"]:
        arrays[a["name"]] = struct.unpack_from(f"<{a['length']}{TYPES[a['type']]}", body, a["offset"])
    return head["meta"], arrays


def mhmat(folder, name, texture):
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "textures" / texture, folder / texture)
    (folder / f"{name}.mhmat").write_text(f"name {name}\ndiffuseTexture {texture}\n")


def proxy(pack, folder, name, texture):
    meta, a = read_pack(src / "proxies" / pack)
    mhmat(folder, name, texture)
    lines = [f"name {name}", f"obj_file {name}.obj", f"material {name}.mhmat", f"z_depth {meta['zDepth']}"]
    for axis, (v1, v2, dist) in zip("xyz", meta["scale"]):
        lines.append(f"{axis}_scale {v1} {v2} {dist}")
    lines.append("verts 0")
    for i in range(len(a["refs"]) // 3):
        r, w, o = a["refs"][3 * i:3 * i + 3], a["weights"][3 * i:3 * i + 3], a["offsets"][3 * i:3 * i + 3]
        lines.append(" ".join(map(str, r)) + " " + " ".join(f"{x:.6f}" for x in (*w, *o)))
    (folder / f"{name}.mhclo").write_text("\n".join(lines) + "\n")
    # positions are recomputed by MPFB fitting; the obj only needs topology and UVs
    obj = [f"v {i * 1e-5:.6f} 0 0" for i in range(len(a["refs"]) // 3)]
    uv = a["uvs"]
    obj += [f"vt {uv[i]:.6f} {uv[i + 1]:.6f}" for i in range(0, len(uv), 2)]
    k = 0
    for size in a["faceSizes"]:
        obj.append("f " + " ".join(f"{a['faceVerts'][k + j] + 1}/{a['faceUVs'][k + j] + 1}" for j in range(size)))
        k += size
    (folder / f"{name}.obj").write_text("\n".join(obj) + "\n")


proxy("eyes_high-poly.pack", out / "eyes/high-poly", "high-poly", "eyes_brown.png")
mhmat(out / "eyes/materials", "brown", "eyes_brown.png")
proxy("eyebrows_eyebrow001.pack", out / "eyebrows/eyebrow001", "eyebrow001", "eyebrows_eyebrow001.png")
proxy("eyelashes_eyelashes01.pack", out / "eyelashes/eyelashes01", "eyelashes01", "eyelashes_eyelashes01.png")
mhmat(out / "skins/young_caucasian_male", "young_caucasian_male", "skin_young_caucasian_male.jpg")
print("assets written to", out)
