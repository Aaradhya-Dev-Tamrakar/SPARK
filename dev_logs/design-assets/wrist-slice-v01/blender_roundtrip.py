import sys
from pathlib import Path

import bmesh
import bpy

folder = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.stl_import(
    filepath=str(folder / "wrist-pocket-v01.stl"), global_scale=1, use_scene_unit=False
)
obj = bpy.context.object
mesh = bmesh.new()
mesh.from_mesh(obj.data)
size = list(obj.dimensions)
assert all(abs(a - b) < 0.01 for a, b in zip(size, (36, 27, 6), strict=True))
assert all(e.is_manifold and e.is_contiguous for e in mesh.edges)
assert mesh.calc_volume(signed=True) > 0
print(
    f"Blender {bpy.app.version_string}; dimensions {size}; {len(mesh.faces)} triangles; volume {mesh.calc_volume():.3f} mm^3"
)
mesh.free()
bpy.ops.wm.stl_export(
    filepath=str(folder / "blender-roundtrip.stl"), global_scale=1, use_scene_unit=False
)
