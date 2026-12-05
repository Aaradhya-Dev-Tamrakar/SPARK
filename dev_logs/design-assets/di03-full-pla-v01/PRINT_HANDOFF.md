# DI-03 full-size rigid PLA packaging trial

Issue #4. Can the full-size arm assembly seat the measured IMU, accommodate the nominal electronics envelopes, route the harness, and close around the removable port insert?

Open the [sliced White PLA plate](../../../scratch/prototype_runs/di03-full-pla-v01/DI03-full-White-PLA.3mf) in Bambu Studio Preview. The shell stands on its proximal end. Check the brim, support access and spool mapping before starting. The slicer estimates 5 h 9 min and 130.39 g including supports. Allow extra filament for loading and purging.

The shell uses a constant 25.46 mm reference inner radius, 3.5 mm nominal cuff wall, a rigid bridge and a flat dorsal lid. The 16.3 mm IMU pocket allows clearance around the measured 15.57 mm board. This first packaging trial omits TPU compression ribs, flexible dust flaps and board-specific standoffs. The insert uses two nominal USB-C openings. Check the fitted connector centers before revising the panel. The lid uses four clearance holes with matching blind shell pilots.

After cooling and support removal, test on a 160 mm circumference reference form. Seat the actual boards and a dimensionally representative battery dummy, route the wires, slide the insert into the proximal groove, and lower the lid. Record any rocking, cable pinch, port offset or interference. Measure with calipers. The battery dummy must clear the lid without compression. Physical fit, wearable flex, optical diffusion and powered operation remain unverified.

STEP files retain assembled coordinates. STL files use print orientations. Regenerate with CadQuery 2.6.1 using `uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_bracer.py` from this directory.
