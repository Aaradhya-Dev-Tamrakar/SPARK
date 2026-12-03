# Shared-core PLA prototype handoff

**Tracking:** [Prototype Fit Validation](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/milestone/4) uses the teal label (#0F766E). [PR #33](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/pull/33) merged the CAD and A1 project into main. Record print inspection, measured dimensions, screw engagement, and attachment retention in [SPARK issue #32](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/32). The separate TPU CAD/profile task remains tracked by issue #4.

**Evidence state:** generated CAD and a Bambu Studio slice are available; the print was started in the prior session. The last observed printer status was layer 2/107, so completion and physical inspection are not established here.

## Included files

- `make_prototype.py` — CadQuery source for the packaging mock-up.
- `*.step` — editable neutral CAD exports, including the wrist/core assembly.
- `*.stl` — mesh exports for the individual print parts.
- `preview.png` — assembled concept preview.
- `shared-core-prototype-A1-GenericPLA.3mf` — one-plate Bambu Studio project prepared for the A1.

## Modeled screw interfaces

Nominal geometry in the source models uses Ø2.9 mm clearance holes in the enclosure lids and removable attachment carriers, with Ø2.3 mm pilot holes in the corresponding enclosure and core mounting bosses. These are design dimensions from the CAD script, not measured print results. Screw type, thread engagement, boss strength, and printed hole sizes remain unverified; confirm them on the printed parts before selecting hardware or revising the model.

## Print and validation status

The prior Bambu Studio session used Generic PLA on a Bambu Lab A1, with supports enabled after arranging the parts on one plate. The recorded slicer estimate was about 4 h 8 min and 102.66 g. The print job was accepted and started; the last observed status was 2/107 layers with about 4 h remaining. These are historical session observations and should not be read as the current printer status or a completed print.

This is a fit mock-up only. No dimensions, screw fit, assembly, retention, comfort, garment compatibility, TPU behavior, or wearable performance have been physically validated. Do not treat this PLA prototype as wearable-ready or as completing the TPU CAD/profile work in issue #4.
