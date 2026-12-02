# SPARK wrist pocket slice v01

**Evidence:** CAD solid checked in CadQuery 2.6.1. Toolpath generated in PrusaSlicer 2.9.7. No physical measurement or print was made.

**Question:** Can a flat-bottom pocket coupon based on the nominal GY-521 dimensions slice without supports under the briefing's starting TPU 95A settings?

**Geometry:** 36 × 27 × 6 mm envelope, 21 × 16 × 4 mm pocket for a nominal 20 × 15 × 3 mm module, 2 mm floor, and a 6 mm wide open wire exit. The extra 1 mm in pocket length and width represents 0.5 mm nominal clearance per side on a centered board. This estimate excludes connectors, solder, cable bend radius, retention and the rest of the bracer.

**Setup:** Bottom flat on bed, generic FFF machine, 0.4 mm nozzle, 0.20 mm layers, three perimeters, 25% gyroid, 20–25 mm/s extrusion speeds, zero retraction and supports off. Assumed TPU density is 1.20 g/cm³. The profile is for estimates. Select the actual printer and filament presets and re-slice before printing.

**Result:** One valid CAD solid. Slicing completed with supports disabled and generated 30 layers. PrusaSlicer estimates 27 min 50 s, 1.326 m of filament and 3.83 g. These estimates apply only to this coupon.

## Reproduce

Run from this directory:

    uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_coupon.py
    prusa-slicer-console.exe --load tpu95a-estimate.ini --export-gcode --output wrist-pocket-v01-PREVIEW.gcode wrist-pocket-v01.stl

The STEP is for CAD inspection. The STL is the slicer input. Open PREVIEW.gcode in a G-code viewer to inspect the toolpath.

## Fusion reproduction

Open wrist-pocket-v01.step in a new Fusion document and make it active. With the local Fusion bridge running, invoke fusion_bridge.py from the repository root with the repository root on PYTHONPATH. Pass fusion_setup.py, fusion_slice.py, and fusion_stats.py in that order, one per invocation. The setup script uses the active document. The inventory, inspect and parameter scripts are optional diagnostics and can be invoked with an additional read argument.

Both PREVIEW.gcode files come from the generic PrusaSlicer estimate profile. Use them for viewer inspection. Re-slice the STL in Bambu Studio with the actual A1 nozzle, plate and filament settings before printing.
