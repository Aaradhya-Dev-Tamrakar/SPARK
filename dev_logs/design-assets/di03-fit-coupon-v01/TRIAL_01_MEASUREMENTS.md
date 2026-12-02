# DI-03 Fit Coupon v01 — Physical Print & Caliper Record (Trial 01)

- **Date:** 2026-12-02
- **Related Issue:** [#26](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/26) (follow-up to [#4](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/4), [#24](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/24))
- **CAD / Mesh Source:** [make_di03_coupon.py](make_di03_coupon.py), [di03-fit-coupon-v01.stl](di03-fit-coupon-v01.stl)
- **Archived Transcript:** [2026-12-02_CONTINUE-CHAT-ARCHIVING-STEP_CONVERSATION.md](../../../docs/chat_history/2026-12-02_CONTINUE-CHAT-ARCHIVING-STEP_CONVERSATION.md)

## 1. Print Configuration (Physically Executed)

- **Printer / Nozzle:** Bambu Lab A1 (`0.4 mm` stock nozzle), External Spool feed path
- **Filament:** Anycubic TPU 95A Black (`AHTPBK-101 / SP-0005`, rated `200–230 °C`)
- **Slice Used on Printer:** Studio-exported `di03-fit-coupon-v01.gcode.3mf` (`38m 19s`, `6.72 g`)
  - Sliced under `Generic TPU @BBL A1` at **240 °C** nozzle (above the `230 °C` spool ceiling), `45 °C` Textured PEI bed, `3.2 mm³/s` volumetric cap, `0.4 mm` retraction, **2 wall loops**, **15% grid infill**, supports off.
  - Note: Startup G-code also contained `M109 S250` / `M104 S250` commands in the A1 `machine_start_gcode` template.

## 2. Physically Measured Caliper Dimensions

| Feature | Measured (mm) | v01 CAD (mm) | Delta (mm) | Photo Evidence |
|---|---:|---:|---:|---|
| Overall length | 53.82 | 54.00 | -0.18 | [IMG_20261202_151459.jpg](trial-photos/IMG_20261202_151459.jpg) |
| Overall width | 29.81 | 30.00 | -0.19 | [IMG_20261202_151525.jpg](trial-photos/IMG_20261202_151525.jpg) |
| Overall thickness | 7.49 | 7.50 | -0.01 | [IMG_20261202_151547.jpg](trial-photos/IMG_20261202_151547.jpg) |
| MPU6050 pocket length | 20.50 | 20.50 | 0.00 | [IMG_20261202_151429.jpg](trial-photos/IMG_20261202_151429.jpg) |
| MPU6050 pocket width (across ribs) | 15.02 | 15.00 | +0.02 | [IMG_20261202_151341.jpg](trial-photos/IMG_20261202_151341.jpg) |
| I2C cable exit width | 6.07 | 6.00 | +0.07 | [IMG_20261202_151621.jpg](trial-photos/IMG_20261202_151621.jpg) |

### Target Sensor Board (`MPU6050 HW-123E`)

| Feature | Measured (mm) | Comparison vs Printed v01 Pocket | Photo Evidence |
|---|---:|---|---|
| PCB length | 20.15 | +0.35 mm clearance inside `20.50 mm` pocket | [IMG_20261202_151843.jpg](trial-photos/IMG_20261202_151843.jpg) |
| PCB width | 15.57 | **-0.55 mm interference** vs `15.02 mm` rib-to-rib gap | [IMG_20261202_151901.jpg](trial-photos/IMG_20261202_151901.jpg) |
| Mounting hole edge check | 3.50 | Separate from coupon's Ø2.10 mm M2.5 lid boss | [IMG_20261202_151831.jpg](trial-photos/IMG_20261202_151831.jpg) |

## 3. Observed Print & Fit Behavior

- **Surface & extrusion:** Heavy fine stringing across the boss cavity, LED window, and PCB pocket, plus rough/bubbly outer walls — consistent with `240 °C` (`Generic TPU` slice) and undried TPU 95A ([IMG_1862.JPG](trial-photos/IMG_1862.JPG), [IMG_1865.JPG](trial-photos/IMG_1865.JPG)).
- **Stiffness:** Coupon bends noticeably under finger pressure with `2` walls and `15%` grid infill ([IMG_20261202_150634.jpg](trial-photos/IMG_20261202_150634.jpg)).
- **Photo set:** Additional views archived in [trial-photos/](trial-photos/) (`IMG_1863.JPG`, `IMG_1864.JPG`, `IMG_1866.JPG`, `IMG_1867.JPG`).
- **Open physical check:** The Ø2.10 mm blind pilot hole in the Zone 2 boss has not yet been tested with the M2.5 lid screw.

## 4. Actions Carried into `di03-fit-coupon-v02`

1. Widen the nominal MPU6050 pocket from `15.50 mm` to `16.00 mm` while keeping `0.25 mm` retention ribs on each wall (`15.50 mm` nominal rib-to-rib gap vs `15.57 mm` board width for a light press fit), keeping `20.50 mm` pocket length and Ø2.10 mm M2.5 pilot unchanged.
2. Increase perimeter walls from `2` to `4` (using `0.20mm Strength @BBL A1` or `wall_loops = 4`) to evaluate stiffness when curved.
3. Cap A1 `machine_start_gcode` flush/purge commands to `<= {nozzle_temperature_initial_layer[initial_extruder]}` (`225 °C` for Anycubic TPU 95A Black) so `250 °C` commands are eliminated.
