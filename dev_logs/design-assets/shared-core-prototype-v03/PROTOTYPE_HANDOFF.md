# Shared-core prototype v03 draft handoff

**Tracking:** [issue #63](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/63), milestone [Prototype Fit Validation](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/milestone/4). Follows v02 ([issue #43](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/43)).

**Evidence state:** draft CAD, collision-checked in software. Not sliced, printed or fitted. Module sizes come from retail listings, not from measured parts.

![Internal layout](internal_layout.png)

## Why v03

v02 was sized from the DI-01 and DI-03 notes. Typical listings for the ordered modules are larger:

| Part | Notes (mm) | Used in v03 (mm) | Problem in v02 |
|---|---|---|---|
| TP4056 with protection, USB-C | 15 × 17 | 17 × 28 × 5.6 | No position puts its USB port at an end wall |
| ESP32-S3 N16R8, 44-pin | 25 × 50 | 27.94 × 57.15 board, 63.3 long with antenna | A corner post keeps its USB ports away from the wall |
| 1100 mAh LiPo (603450) | 32 × 52 × 7 | 34.5 × 52.5 × 6.2 | No spare width in the 34.5 mm bay |
| MPU6050 (GY-521) | 15 × 20 | 16 × 21 × 3.3 | Longer than the 20.5 mm wrist pocket |

## Changes from v02

| Item | v02 | v03 draft |
|---|---|---|
| Core | 76 × 85 × 19 mm | 76 × 88 × 17 mm |
| Core lid | Four corner screws | Two corner screws and one near the programming ports, plus a locating lip |
| Core interior | One divider | Battery rails, wire channel, charger rib, ESP32 end stops, boost, switch and waist-node IMU seats |
| Ports | Two lead windows | Charging at the harness end, programming at the other end |
| Dock screw holes | 4 mm deep; an M2.5 × 8 screw bottoms out by 0.5 mm | 5 mm deep, with 1.5 mm of material under the battery |
| Wrist pocket | 16.3 × 20.5 mm | 16.6 × 21.6 mm |
| Wrist lid | Flat | Two ribs hold the sensor board down, with a 0.1 mm nominal gap |
| Wrist wire exit | Faces the hand | Faces the core |

The carriers and waistband clip are unchanged. Use the v02 files.

## Software checks (passed)

- Each part is one valid solid. The STLs are watertight and sit flat on the bed.
- No module overlaps the core, the lid or another module. The battery can swell 20 % in thickness without touching the lid.
- A straight path is open from each USB socket through its wall.
- The v02 forearm carrier docks without overlap.
- The v02 wrist pocket fails the same sensor-board check.

## Before printing

- Measure every module. The ESP32 USB port positions and the boost converter height (3 mm) are assumptions.
- Slice the core with supports off and check the 22 mm bridge over the programming ports.
- Test wireless range. The antenna is about 14 mm from the battery and, on the waist node, about 2 mm from the IMU board.
- Hold the boards down with foam tape. The switch has no positive lock and probably needs glue.
- Check that a USB-C plug reaches the charging port, which sits about 1.5 mm inside the wall face.

STL files are in print orientation; STEP files keep assembly coordinates. Regenerate from this directory with `uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_prototype_v03.py`. The script imports shared helpers from `../shared-core-prototype-v02/` and fails if a check does not pass.
