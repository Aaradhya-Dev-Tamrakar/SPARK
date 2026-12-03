# DI03 v02 TPU fit-coupon trial

- Date: 2026-12-03
- Question: Does the revised 15.50 mm rib gap retain the measured MPU6050 board while allowing the TPU coupon to flex around the wrist?
- Status: Physical prints are now shown in user-submitted photos; printer/profile and physical measurements remain unconfirmed. See `dev_logs/design-assets/di03-fit-coupon-v02/TPU_PRINT_HANDOFF.md`.
- Part: `dev_logs/design-assets/di03-fit-coupon-v02/di03-fit-coupon-v02.stl` (54 x 30 x 7.5 mm; existing v02 source and STL).
- Baseline: v01 printed rib gap 15.02 mm; measured board 20.15 x 15.57 mm. v02 keeps 20.50 mm pocket length and provides a nominal 15.50 mm rib-to-rib gap.
- Hardware: Bambu Lab A1, 0.4 mm nozzle, textured PEI plate, TPU on external spool (not AMS Lite).
- Filament: Anycubic TPU 95A Black, dry before print per manufacturer packaging.
- Planned profile: 225 C first layer / 220 C other layers; bed 45 C; max volumetric speed 3.2 mm^3/s; retraction 0.4 mm; 0.20 mm Standard process; supports off; A1 TPU-safe startup G-code capped to the initial-layer temperature.
- Procedure: inspect the sliced toolpath and exported startup temperatures; manually start only after confirming the A1, external spool, and textured plate; after printing, dry-fit the actual board, inspect header/solder clearance, then gently curve the coupon and check for rocking or release.
- Acceptance: board seats flat without forcing or contacting solder/header; when gently curved, it remains seated without rocking or releasing; record the measured fit and any extrusion/adhesion defects.
- Evidence: sliced job and `slice_report.json` will be saved beside this plan. Add physical measurements and photos after the print completes.

## Slice status

- Sliced successfully with Bambu Studio 02.09.02.63 using `Bambu Lab A1 0.4 nozzle - TPU Safe (225C)` and `Anycubic TPU 95A Black (SP-0005) @BBL A1`.
- Output: `scratch/prototype_runs/di03-v02-2026-12-03/tpu/slice/di03-fit-coupon-v02.3mf` and `slice_report.json`.
- Report: 37 layers; 38m 26s predicted; 6.61 g; 2.25 m; no supports; bed 45 C; recorded nozzle commands max at 225 C; thermal ceiling check passed.
- Earlier session state: physical print was not started during that session because the loaded Bambu window did not verify the manual handoff.
- Subsequent evidence: user later shared photos of printed coupons. The photos show stringing and uneven top surfaces; printer identity, settings, fit, and dimensions are not established. See the durable handoff record in `dev_logs/design-assets/di03-fit-coupon-v02/TPU_PRINT_HANDOFF.md`.
