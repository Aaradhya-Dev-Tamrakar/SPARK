# SPARK DI-03 TPU 95A Fit-Test Coupon (v01)

**Evidence:** CAD solid checked in CadQuery 2.6.1 and STL mesh verified closed-manifold (`tools/bambu_workflow.py verify-stl`). Toolpath sliced via Bambu Studio CLI `02.09.02.62` for Bambu Lab A1 (`0.4 mm` nozzle, Textured PEI Plate). No physical print or caliper measurement has been performed yet.

## Question

Does a single compact TPU 95A test coupon combining DI-03's three critical mechanical tolerances (MPU6050 friction pocket, 0.8 mm LED diffusion window, and Zone 2 M2.5 screw boss) slice support-free on the Bambu Lab A1 within the spool's `200–230 °C` thermal window?

## Geometry (`make_di03_coupon.py`)

- **Outer Envelope:** `54.00 × 30.00 × 7.50 mm`, `R = 3.0 mm` vertical fillets, flat bottom (`Z = 0`), `9,546.8 mm³`, `2,676` triangles (closed watertight manifold).
- **Feature 1 — Zone 1 MPU6050 Friction-Fit Pocket (`DI-03 §4`):** `20.5 × 15.5 mm` pocket recessed `4.0 mm` (`3.5 mm` skin-facing floor), two `0.25 mm` inward retention ribs (`Z = 3.5–7.2 mm`, support-free), and a `6.0 mm` open distal cable exit (`Z = 4.5–7.5 mm`).
- **Feature 2 — LED Diffuser Thin-Wall Window (`DI-03 §3`):** `8.0 × 8.0 mm` top pocket recessed to `Z = 0.8 mm` (`0.8 mm` bottom membrane) to check status LED visibility through Black TPU 95A.
- **Feature 3 — Zone 2 M2.5 Screw Boss (`DI-03 §7`):** `9.0 mm` OD cylindrical boss inside a `13.0 × 16.0 mm` inspection bay (`2.0 mm` bay floor) with a `2.1 mm` diameter blind pilot hole `6.5 mm` deep (`1.0 mm` solid bottom floor).

## Slicer Setup & Estimate (`Bambu Studio 02.09.02.62`)

- **Printer / Plate:** `Bambu Lab A1 0.4 nozzle` (`Textured PEI Plate`, External Spool)
- **Process:** `0.20mm Standard @BBL A1` (supports disabled)
- **Filament:** `Anycubic TPU 95A Black (SP-0005) @BBL A1` (Anycubic `AHTPBK-101`, `1.75 ± 0.05 mm`, `1 kg / 340 m`, rated `200–230 °C`)
  - Initial layer nozzle: `225 °C` | Print layers nozzle: `220 °C`
  - Textured PEI bed: `45 °C`
  - Max volumetric speed: `3.2 mm³/s` | Retraction: `0.4 mm` | Density: `1.22 g/cm³`
- **Estimator Output:** `37` layers, `38m 27s` (`2,307 s`), `2.25 m` filament, `6.61 g`, `support_used = false`.

## Reproduce

```powershell
uv run --no-project --with cadquery==2.6.1 --python 3.12 python dev_logs/design-assets/di03-fit-coupon-v01/make_di03_coupon.py
uv run python tools/bambu_workflow.py verify-stl dev_logs/design-assets/di03-fit-coupon-v01/di03-fit-coupon-v01.stl
uv run python tools/bambu_workflow.py slice dev_logs/design-assets/di03-fit-coupon-v01/di03-fit-coupon-v01.stl --output-dir scratch/bambu_runs/di03-fit-coupon-v01 --open
```

Review the sliced toolpath in Bambu Studio and confirm **Print plate** manually. Never start a physical print unattended.
