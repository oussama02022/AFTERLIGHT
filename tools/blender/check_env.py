#!/usr/bin/env python3
"""Report whether Blender is usable here (bpy module or blender executable)."""
import importlib.util
import platform
import shutil
import subprocess
import sys


def main() -> int:
    print(f"Python: {platform.python_version()} ({platform.system()} {platform.machine()})")
    exe = shutil.which("blender")
    if exe:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True)
        if out.returncode == 0:
            print(f"Blender executable: {exe} -> {out.stdout.splitlines()[0]}")
            return 0
        print(f"Blender executable found but failed to run: {exe}")
    if importlib.util.find_spec("bpy"):
        import bpy
        print(f"bpy module: Blender {bpy.app.version_string}")
        return 0
    print("Blender: NOT AVAILABLE (no executable, no bpy module)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
