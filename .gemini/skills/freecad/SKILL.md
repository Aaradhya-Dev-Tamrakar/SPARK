---
name: freecad
description: Build and inspect FreeCAD parametric solids, use its Python or MCP tools, and export STEP or validated STL for an external FFF slicer.
---

# FreeCAD

- Use Sketcher constraints and Part Design features for dimensioned, editable mechanical parts. Preserve the FCStd master. An imported STEP can retain solid geometry without the original feature history.
- Discover the FreeCAD MCP tools and check the intended document before editing. The GUI bridge requires the addon and an active connection. Headless execution runs in a separate process and requires a configured freecadcmd. Explicitly open and save files in that process. If neither runtime is available, name the fallback CAD engine and report its output separately.
- Before export, confirm millimeters, overall size, intended body count, and valid closed solids. Use Part Check Geometry or inspect the shape with FreeCAD Python. Export STEP for solid exchange. Export only the intended bodies to STL, with recorded linear and angular tessellation settings. Check that the exported mesh is closed and its slicer dimensions match the solid.
- For an FFF preview, run a separate slicer with a named printer and filament profile. Compare layer count, time, filament and support under the same slicer version, profile and orientation. Keep estimator output separate from physical fit and print results.

[FreeCAD features and exchange formats](https://www.freecad.org/features.php)
