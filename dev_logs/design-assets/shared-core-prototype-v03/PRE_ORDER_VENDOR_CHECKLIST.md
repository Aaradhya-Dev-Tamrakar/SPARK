# SPARK v03 Pre-Order Vendor Verification Checklist & PR #60 Audit

**Tracking:** Issue #72 (reconciles Draft PR #60 / Issue #59 with shared-core prototype v03 / Issue #63).  
**Evidence status:** `locally_checked` (software envelope sweep only). Does **not** claim physical print fit, TPU fabrication (#4), or caliper-measured hardware dimensions except the previously measured HW-123E MPU6050 ([`TRIAL_01_MEASUREMENTS.md`](../di03-fit-coupon-v01/TRIAL_01_MEASUREMENTS.md)).

## 1. Vendor Measurement Sheet (fill with calipers before ordering bulk / final printing)

Core outer: **76.0 × 88.0 × 17.0 mm** | Interior XY: **71.0 × 83.0 mm** | Lid underside: **Z = 17.0 mm**

| Module | Nominal CAD Envelope (mm) | Source Status | Measured L × W × H (mm) | Critical Check Before Print |
|---|---|---|---|---|
| **ESP32-S3 N16R8 (44-pin)** | PCB `27.94 × 57.15 × 1.6`; RF `18.0 × 25.5 × 3.1`; lower USB zone `24.0 × 30.0 × 3.1` | Retail listing | `____ × ____ × ____` | Dual USB-C spacing, shell overhang past PCB edge (assumed `1.0 mm`), antenna length |
| **TP4056 + protection (USB-C)** | PCB `17.0 × 28.0 × 1.6`; USB-C `9.0 × 8.0 × 3.2`; IC body `13.0 × 20.0 × 4.0` | Retail listing | `____ × ____ × ____` | USB-C overhang past PCB edge, tallest component above `PAD_Z = 6.5 mm` |
| **603450 LiPo (1100 mAh)** | `34.5 × 52.5 × 6.2` (+20% swell = `7.44 mm`, lid gap `3.06 mm`) | Retail listing | `____ × ____ × ____` | Protection tape/wire-exit length at `+Y` edge, pouch thickness variance |
| **Boost converter** | `11.0 × 10.5 × 3.0` | Retail listing (`3.0 mm` H assumed) | `____ × ____ × ____` | Inductor/capacitor max height above `FLOOR = 3.5 mm` |
| **HW-123E MPU6050** | `15.57 × 20.15 × 3.3` (pocket `16.3 × 20.5`: `0.73` W / `0.35` L clearance) | **Measured** (`TRIAL_01_MEASUREMENTS.md`) | `15.57 × 20.15 × ____` | Confirm header-less height under `wrist_lid` rib (`0.1 mm` nominal gap) |
| **Slide switch** | `3.9 × 8.7 × 3.7` (seated against `+IX = 35.5 mm`) | Retail listing | `____ × ____ × ____` | Actuator travel vs slot height (`2.2 mm`); retention needs adhesive |

## 2. 22 mm USB Bridge & USB-C Plug Recess Check

| Port | Bridge Span (mm) | Opening H (mm) | Socket Recess from Outer Wall | Check vs v02 (`12 mm` max verified) | Required Action |
|---|---:|---:|---:|---|---|
| **CHG** (TP4056) | `10.0` | `5.0` | `~1.6 mm` | Within v02 bridge limit | Confirm test USB-C plug housing fits `10 × 5 mm` recess |
| **PROG** (ESP32-S3) | **`22.0`** | `4.6` | `~2.83 mm` (PCB edge; `~1.83 mm` w/ 1 mm overhang) | **Exceeds v02 (`+10 mm`)** | Inspect Bambu Studio Preview for bridge sag; paint local tree support if sagging. Test plug boot depth on both USB-C jacks |

## 3. Tolerance Sweep Summary (`check_vendor_tolerances.py`, `±1–2 mm`)

Pure-Python AABB sweep (`uv run python dev_logs/design-assets/shared-core-prototype-v03/check_vendor_tolerances.py`):

| Total Variance (`Δ`) | Status | Wall Hits | Pair Hits | Rib/Post Hits | Min Key Gaps (`bat-chg` / `bat-mcu` / `chg-bst`) | Primary Bottlenecks |
|---:|:---:|---:|---:|---:|---|---|
| `-2.0` to `0.0 mm` | PASS | `0` | `0` | `0` | `1.95` / `8.08` / `2.80 mm` (at `0.0`) | Nominal v03 clears all walls, ribs, posts, and modules |
| `+0.5 mm` | FLAG | `2` | `0` | `4` | `1.45` / `7.58` / `2.30 mm` | `mcu` `+X` (`+0.02`), `switch` `+X` (`+0.25`), `battery_charger_divider`, `mcu_side_rib`, `mcu_stop_w/e` |
| `+1.0 mm` | FLAG | `5` | `0` | `9` | `0.95` / `7.08` / `1.80 mm` | `battery` `-X/-Y` (`+0.25`), `mcu` `+X/-Y` (`+0.27/+0.18`), `charger` hits `lid_post_nw` (`3.6 mm³`) & guides |
| `+2.0 mm` | FLAG | `6` | `2` | `11` | `0.00` / `6.08` / `0.80 mm` | Pair collisions: `battery`↔`charger` (`3.4 mm³`), `mcu`↔`switch` (`0.46 mm³`); `lid_post_s` hit by `battery` & `mcu` |

> **Key pre-order rule:** v03 internal bays tolerate **< 0.5 mm** total board growth before touching ribs or walls. Verify vendor drawings or order single samples first for ESP32-S3, TP4056, and 603450 LiPo before committing to batch quantities.

## 4. Draft PR #60 (`feat/closed-loop-cad-v02-#59`, Issue #59) Audit Summary

- **Carrier geometry (`forearm_carrier_build123d.py`):** **Compatible with v03.** Matches `94.0 × 49.0 × 5.7 mm`, 1 solid, 40 faces, `15,359.357 mm³`, and enforces `SLOT_SCREW_COLLISION`, `CURVED_CHORD_SHRINK`, and `CURVED_SLOT_GOUGE`. v03 imports `v2.carrier(94, 49, 32)` unchanged (only the v03 `core` underside screw holes deepened from `4 mm` to `5 mm`).
- **Stale v02 proxy (`forearm_carrier_mujoco_check.py`):** Uses v02 `core_proxy` dimensions `76 × 85 × 19 mm` (`size="0.038 0.0425 0.0095"`) and hardcoded `mass="0.065"` kg. v03 core is **`76 × 88 × 17 mm`** (`size="0.038 0.044 0.0085"`), and v03's slicer estimate is `71.53 g` filament for all 5 printed parts combined (excluding unmeasured electronics/LiPo/harness).
- **Recommendation:** **Update before merge (do NOT merge Draft PR #60 as-is).** Parameterize `core_proxy` in `forearm_carrier_mujoco_check.py` (add a v03 profile `76 × 88 × 17 mm` with explicit unmeasured-mass note) and record in PR #60 that curved-carrier radius reconciliation (`25.46 mm` DI-03 vs `120 mm` v02) and physical print fit remain open.

## 5. Evidence Limits

All checks above are `locally_checked` software/envelope analyses. Re-run with caliper values after receiving hardware samples and before releasing print batches.
