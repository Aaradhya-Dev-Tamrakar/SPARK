# SPARK — Bambu Lab A1 + Anycubic TPU 95A Slicing Workflow

Repeatable CAD-to-slicer pipeline for **Bambu Lab A1 (`0.4 mm` nozzle)** printing **Anycubic TPU 95A Black** (`AHTPBK-101`, lab spool `SP-0005`, `1.75 ± 0.05 mm`, `1 kg / 340 m`, `NPR 3,600`).

---

## 1. Filament & Hardware Guardrails

- **Spool Mounting:** Load TPU 95A on the **External Spool** holder on the Bambu Lab A1. Do **not** route soft TPU through AMS Lite.
- **Moisture & Drying:** Keep spool sealed/dried (`avoid damp environment` per manufacturer box). Wet TPU causes stringing and inconsistent extrusion.
- **Defect follow-up:** DI-03 v02 photos show stringing and uneven top surfaces, but do not identify the printer, exact settings, or spool condition. Use the controlled checklist in [`TPU_PRINT_HANDOFF.md`](../dev_logs/design-assets/di03-fit-coupon-v02/TPU_PRINT_HANDOFF.md); dry TPU separately from PLA when the dryer cannot hold both materials' selected temperatures at once.
- **Stock Profile Hazard (`Generic TPU @BBL A1`):** Bambu Studio's built-in `Generic TPU @BBL A1` inherits `nozzle_temperature = 240 °C` from `fdm_filament_tpu`, which exceeds Anycubic TPU 95A's **`200–230 °C`** rating. Always use the custom overrides below (`220 °C` print / `225 °C` initial layer).
- **Manual Print Gate:** Headless CLI slicing prepares a `.3mf` and opens it in Bambu Studio. Never auto-start printing or heating unattended; always inspect the sliced toolpath and click **Print plate** manually.

| Parameter | Stock `Generic TPU @BBL A1` | Anycubic TPU 95A Black (`SP-0005`) |
| --- | --- | --- |
| Nozzle temperature (initial / print) | `240 °C` / `240 °C` | **`225 °C` / `220 °C`** |
| Rated nozzle range | `200–250 °C` | **`200–230 °C`** |
| Textured PEI bed temp | `45 °C` | **`45 °C`** (`curr_bed_type = Textured PEI Plate`) |
| Max volumetric speed | `3.2 mm³/s` | **`3.2 mm³/s`** |
| Retraction length | `0.4 mm` | **`0.4 mm`** |
| Density | `1.24 g/cm³` | **`1.22 g/cm³`** (`1000 g / 340 m`) |

---

## 2. End-to-End Commands (`tools/bambu_workflow.py`)

### Step A — Inspect Bambu Studio & Active Presets

```powershell
uv run python tools/bambu_workflow.py inspect
```

### Step B — Install User Filament Preset & Build Flattened CLI JSONs

```powershell
uv run python tools/bambu_workflow.py build-preset --install-user-preset --output-dir scratch/bambu_runs/presets
```

This installs `Anycubic TPU 95A Black (SP-0005) @BBL A1` into your local Bambu Studio `User` filament presets so it is selectable directly in the **Prepare** tab.

### Step C — Validate STL Geometry Before Slicing

```powershell
uv run python tools/bambu_workflow.py verify-stl path/to/part.stl
```

Checks binary/ASCII STL format, millimeter bounding box against the Bambu Lab A1 `256 × 256 × 256 mm` build volume, closed-manifold edge pairing, and zero-area degenerate triangles.

### Step D — Headless Slice & Open `.3mf` for Manual Print

```powershell
uv run python tools/bambu_workflow.py slice path/to/part.stl --output-dir scratch/bambu_runs/my_part --open
```

- Runs `bambu-studio.exe` inside `--output-dir` so Bambu's `result.json` does not clutter the repository root.
- Extracts `Metadata/slice_info.config` and `Metadata/plate_1.gcode` estimates into `slice_report.json` (layers, print time, grams, meters, nozzle/bed temps).
- Opens the exported `.3mf` in Bambu Studio for final inspection and manual **Print plate**.

---

## 3. CAD Notes (`bracer_design/` vs. CadQuery)

- **Fusion 360 API unit trap:** Autodesk Fusion's `adsk` API interprets raw floats in **centimeters**, whereas slicers expect **millimeters**. Scripts in `bracer_design/module_*.py` currently pass raw millimeter values (`L = 250.0`) directly into `Point3D.create(...)`; multiply coordinates by `0.1` (or pass `ValueInput.createByString("250 mm")`) before batch-exporting STLs from Fusion 360.
- **CadQuery / STEP baseline:** Dimensioned coupons (such as `dev_logs/design-assets/di03-fit-coupon-v01/make_di03_coupon.py`) export millimeters directly and pass `verify-stl` without scaling adjustments.

---

## 4. Post-Print Physical Verification Checklist (`AGENTS.md`)

After printing `di03-fit-coupon-v01` on the Bambu Lab A1, record physical measurements alongside slicer estimates:

1. **Dimensional accuracy (calipers):** Outer `54.0 × 30.0 × 7.5 mm`, `3.5 mm` pocket floor, `9.0 mm` boss OD.
2. **Zone 1 MPU6050 pocket fit:** Test insertion and lateral retention of the actual GY-521/MPU6050 PCB without adhesive; note whether `0.25 mm` ribs are too tight or loose.
3. **Zone 2 M2.5 screw boss:** Test self-tapping engagement in the `2.1 mm` pilot hole; if stripping occurs, test reaming to `3.2 mm` and installing an M2.5 brass heat-set insert at `210 °C`.
4. **LED diffusion window:** Shine an ESP32-S3 status LED behind the `0.8 mm` thinned window vs. the `3.5 mm` wall to verify visibility through Black TPU 95A.
