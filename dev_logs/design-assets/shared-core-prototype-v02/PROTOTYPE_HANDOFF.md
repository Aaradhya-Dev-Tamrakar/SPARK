# Shared-core PLA prototype v02 handoff

**Tracking:** [SPARK issue #43](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/43), milestone [Prototype Fit Validation](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/milestone/4). v01 and its print record ([#32](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/32)) stay in `../shared-core-prototype-v01/`.

**Evidence state:** CAD generated and checked in software, and sliced headlessly. Not printed or fitted.

## Why v02

The v01 slice put the core on three dock pegs that stood 2.4 mm proud of its floor, so the whole floor printed on tree supports. The waistband clip's top plate also overhung its jaw gap. Together they used 11.68 g of supports on a 4 h 14 min, 102.66 g plate. v02 aims for a plate that slices with supports turned off.

## Changes from v01

| Item | v01 | v02 |
|---|---|---|
| Dock pegs | 3 pegs on the core underside | 4 pegs on the top of the forearm carrier, belt carrier and waistband clip, in a 36 × 36 mm square, Ø4.8 × 2.2 mm with a 0.4 mm tip chamfer |
| Core underside | Pegs, so the part printed on supports | 4 blind sockets Ø5.5 × 2.5 mm; floor flat on the bed (6335 mm² contact) |
| Peg clearance | 0.35 mm per side | Unchanged until measured |
| Core floor | 2.5 mm | 3.5 mm, so the sockets stay blind. Inside height drops by 1 mm; outside height stays 19 mm |
| Waistband clip | Jaw and end wall 39 mm wide; printed flat on supports | Jaw and end wall 55 mm wide (same as the plate), printed on its side. Ø6 mm driver holes through the jaw reach the two dock screws |
| Curved forearm carrier | None | Optional `forearm_carrier_curved_R120`: a 3.5 mm band following a 120 mm radius with a flat 46 mm landing under the core. The strap tabs drop about 9.6 mm at the ends. Set `CURVE_R = None` to skip it |
| Wrist, wrist lid, core lid | — | Unchanged |

## Print orientation

STL files are exported in print orientation; STEP files keep assembly coordinates.

| Part | On the bed | Note |
|---|---|---|
| core, core_lid, wrist, wrist_lid, both flat carriers | Flat | Pegs on the carriers point up |
| waistband_clip | On its side, 55 mm tall | 386 mm² footprint. Add a brim. Its pegs, screw holes and driver holes print horizontally |
| forearm_carrier_curved_R120 | On its end, 49 mm tall | 371 mm² footprint. Add a brim. Optional part |

## Software checks (passed)

- Each part is one valid solid; STLs are watertight with no degenerate triangles and fit the A1 build volume (`tools/bambu_workflow.validate_stl`).
- The core sits flat: bed contact is above 90 % of its 76 × 85 mm footprint.
- With the core docked on each carrier and the clip, the parts do not overlap.

## Slice results

`shared-core-prototype-v02-A1-GenericPLA.3mf` holds all eight parts on one plate: Bambu Lab A1 0.4 nozzle, Generic PLA @BBL A1, 0.20mm Standard @BBL A1, Textured PEI Plate, supports off, 5 mm outer brim on every part. The parts were arranged by the slicer's command line.

| Slice | Supports | Plates | Time | Filament |
|---|---|---|---|---|
| v01 (Bambu Studio, recorded in #32) | Tree, on | 1 | 4 h 14 min | 102.66 g, of which 11.68 g support |
| v02 check pass | Tree (auto) | 2 (auto-split) | 55 min + 3 h 0 min | 26.92 + 81.34 = 108.26 g |
| **v02 print file** | **Off** | **1** | **3 h 50 min** | **109.25 g** |

With supports on, the slicer's only support (about 0.4 g) is on the core, between Z 0.2 and 12.8 mm. That height matches the core's two 12 × 7 mm lead-exit windows, whose 12 mm tops print as bridges when supports are off. No other part needed support. The v02 model uses more filament than v01 because of the thicker core floor, the wider clip and the optional curved carrier.

The default `auto_brim` gave no brim at all, so the print file sets an outer brim explicitly. Bambu Studio's estimate is not a measured print time.

## Not yet checked

- The toolpath preview and the 12 mm window bridges on the core. Open the `.3mf` in Bambu Studio Preview before printing.
- Peg fit in PLA, screw engagement and clip retention.
- Whether the 5 mm brim keeps the tall clip and curved carrier upright through the print.
- Rotation keying: four even pegs plus two screws prevent a 90° turn but not a 180° flip.

Regenerate from this directory with `uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_prototype.py`. The script prints part sizes and bed contact, and fails if any check does not pass.
