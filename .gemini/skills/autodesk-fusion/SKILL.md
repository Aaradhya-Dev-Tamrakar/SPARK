---
name: autodesk-fusion
description: Use Autodesk Fusion (Fusion 360) for parametric mechanical CAD, STEP or mesh exchange, and native Manufacture workspace FFF slicing and simulation.
---

# Autodesk Fusion

- Work in the installed desktop app and confirm the active document before changing it. If a connected Fusion add-in exposes the Python API, inspect its capabilities. Otherwise use the app UI. Run adsk scripts inside Fusion. The Design API stores lengths internally in centimeters, so convert explicitly or use units-aware expressions.
- Keep native design history for edits. Use a STEP import for solid exchange and verify the resulting body count and millimeter dimensions. Use Save As Mesh to export STL or 3MF for an external slicer. Verify the exported extent and mesh refinement.
- For native FFF, use Manufacture > Additive. Create a setup with the intended body, printer definition and print setting, and place its intended bed face down. Generate and simulate the toolpath. Read time, layers and material from Print Statistics. Post-process to local preview G-code only when the selected post matches the intended machine.
- For comparisons, separately record a native Fusion toolpath and any Fusion mesh sliced in an external engine. Match nozzle, orientation, layers, walls, infill, support, speeds, density and machine limits where possible. Record mismatches and any preset or licensing blocker before interpreting deltas.
- Autodesk documents FFF in Personal Use. Verify the current entitlement and available printer presets in the running app. An unlisted printer may need a custom machine definition and post.

[FFF tutorial](https://help.autodesk.com/cloudhelp/ENU/Fusion-CAM/files/MFG-TUT-ADDITIVE-FFF.htm) · [Print statistics](https://help.autodesk.com/cloudhelp/ENU/Fusion-CAM/files/MFG-AM-PRINT-STATISTICS.htm) · [API units](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Units_UM.htm)
