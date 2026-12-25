# Shared-core prototype v03 draft handoff

**Tracking:** [issue #63](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/63), milestone [Prototype Fit Validation](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/milestone/4). Follows v02 ([issue #43](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/43)).

**Evidence state:** draft CAD, collision-checked in software and sliced headlessly. Not printed or fitted. Most module sizes come from retail listings. The MPU6050 has been measured, and v03 does not match it yet (see [Known error](#known-error-mpu6050-pocket)).

![Internal layout](internal_layout.png)

## Why v03

v02 was sized from the DI-01 and DI-03 notes. Typical listings for the ordered modules are larger:

| Part | Notes (mm) | Used in v03 (mm) | Problem in v02 |
|---|---|---|---|
| TP4056 with protection, USB-C | 15 × 17 | 17 × 28 × 5.6 | No position puts its USB port at an end wall |
| ESP32-S3 N16R8, 44-pin | 25 × 50 | 27.94 × 57.15 board, 63.3 long with antenna | A corner post keeps its USB ports away from the wall |
| 1100 mAh LiPo (603450) | 32 × 52 × 7 | 34.5 × 52.5 × 6.2 | No spare width in the 34.5 mm bay |

## Known error: MPU6050 pocket

v03 uses a 16 × 21 mm listing size for the MPU6050. The real HW-123E board was already measured at **15.57 × 20.15 mm** in [Trial 01](../di03-fit-coupon-v01/TRIAL_01_MEASUREMENTS.md). It fits the v02 wrist pocket (16.3 × 20.5 mm). The v03 pocket (16.6 × 21.6 mm) leaves about 1.0 mm of play across and 1.5 mm along the board, so the sensor could shift. The waist-node seat in the core has the same play. Return both to 16.3 × 20.5 mm before printing.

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
- The v02 wrist pocket fails the same check, but only for the 16 × 21 mm listing size. The measured board fits it.

## Fitting the boards

The charger and ESP32 cannot drop straight in, because their USB sockets sit inside closed openings. Put the USB end in first with the other end raised, then lower it: about 12° for the charger and 4° for the ESP32. Both paths are clear in CAD, assuming the ESP32 sockets overhang the board by 1 mm.

## Combined assembly

`arm_assembly.step` holds the arm node in its worn position: the forearm carrier, core, both lids and the wrist pod. It also holds the module envelopes, named `placeholder_*`. Do not print those. No two bodies overlap, and the file re-imports as 11 solids.

## Slice results

`shared-core-prototype-v03-A1-GenericPLA.3mf` holds the arm node on one plate: the four v03 parts and the v02 forearm carrier. Settings match v02: Bambu Lab A1 0.4 nozzle, Generic PLA @BBL A1, 0.20mm Standard @BBL A1, Textured PEI Plate, 5 mm outer brim.

| Slice | Supports | Time | Filament |
|---|---|---|---|
| Check pass | Tree (auto) | 2 h 29 min | 72.54 g |
| **Print file** | **Off** | **2 h 24 min** | **71.54 g** |

With supports on, the slicer supports only the core: mainly its two USB openings, up to Z 12.8 mm, plus small patches in the dock sockets and screw holes underneath. With supports off, the USB opening tops print as bridges: 22 mm over the programming ports and 10 mm over the charging port. The longest bridge in v02 was 12 mm. These are slicer estimates, not measured print times.

## Before printing

- Fix the MPU6050 pockets, then re-export and re-slice.
- Measure every other module. The ESP32 USB port positions and the boost converter height (3 mm) are assumptions.
- Open the `.3mf` in Bambu Studio Preview and check the 22 mm bridge over the programming ports. If it sags, paint support there only.
- Test wireless range. The antenna is about 14 mm from the battery and, on the waist node, about 2 mm from the IMU board.
- Hold the boards down with foam tape. The switch has no positive lock and probably needs glue.
- Check that USB-C plugs reach all the ports. The sockets sit about 1.5 to 2 mm inside the wall face, and the openings are too small for most plug housings.

STL files are in print orientation; STEP files keep assembly coordinates. Regenerate from this directory with `uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_prototype_v03.py`. The script imports shared helpers from `../shared-core-prototype-v02/` and fails if a check does not pass.
