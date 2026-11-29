---
name: blender
description: Use Blender for mesh modeling, cleanup, visualization, and print preparation, including background Python and checked STL exchange for an external slicer.
---

# Blender

- Use Blender when polygon editing, sculpting, mesh cleanup or visualization is the main job. Preserve the .blend master when edits need to remain editable. When a dimensioned STEP solid is the source of truth, use its tessellated copy for Blender mesh work.
- Find the installed Blender version before choosing API calls. On current releases, use bpy.ops.wm.stl_import and bpy.ops.wm.stl_export. For isolated scripts use blender --background --factory-startup --python-exit-code 1 --python script.py --, followed by script arguments.
- STL is unitless. For a millimeter-as-coordinate round trip, use scale 1 and disable scene-unit conversion on both import and export. For other scene conventions, apply a deliberate conversion and remeasure exported dimensions in the slicer. Export the intended objects only.
- Inspect manifold edges, winding, degeneracy and self intersections as relevant. Use the 3D Print Toolbox if installed, or bmesh for scriptable checks. Confirm the final modifier state, scale and on-bed orientation. Avoid topology changes during an export-only comparison.
- Use a dedicated FFF slicer for printer toolpaths. Record Blender as the mesh preparation tool and the slicer as the engine. Hold slicer version, profile and orientation fixed to evaluate the effect of a mesh round trip.

[Blender STL options](https://docs.blender.org/manual/en/5.2/files/import_export/stl.html) · [3D Print Toolbox](https://extensions.blender.org/add-ons/print3d-toolbox/)
