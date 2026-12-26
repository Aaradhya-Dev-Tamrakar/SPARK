# SPARK Sensor Scaling & Sampling Contract (v1.0)

> **Status:** Specified & locally checked (host unit tests in `tests/test_sensor_contract.py`). Hardware I2C register programming and on-body wrist-to-waist validation remain pending.

This document locks the physical unit scaling, sampling rate, decimation, and window-duration contract across SPARK's training pipeline (`training/`), Nepal cohort preprocessing (`training/data_prep/prepare_nepal_cohort.py`), and ESP32-S3 firmware (`firmware/main/`).

---

## 1. Audit Finding: What the October 2026 Model Actually Consumes

Inspection of `training/data_prep/prepare_sisfall.py`, `training/train_cnn.py`, and `data/processed_sisfall/windows.npy` (locally checked) confirms:

1. `prepare_sisfall.py` parses raw integer ADC counts from SisFall `.txt` files (ADXL345 cols 0–2, ITG3200 cols 3–5), downsamples 200 Hz → 100 Hz via `np.interp` (without an anti-aliasing filter), and saves unscaled raw counts as `float32`.
2. `train_cnn.py` loads `windows.npy` directly with **no unit conversion and no z-score/min-max normalization**.
3. Observed value ranges in `data/processed_sisfall/windows.npy` (`shape = (38426, 200, 6)`, `dtype = float32`):
   - Accelerometer channels (`a_x, a_y, a_z`): `[-4096.0, +4094.0]` (13-bit signed ADXL345 counts)
   - Gyroscope channels (`w_x, w_y, w_z`): `[-30023.4, +32767.0]` (16-bit signed ITG3200 counts)
4. Therefore, the archived October 2026 models (`spark_cnn_upgraded.keras` and `spark_cnn_int8_upgraded.tflite`) operate in **legacy SisFall ADXL345/ITG3200 raw ADC count space**, **not** physical `g` / `deg/s` and **not** raw MPU6050 counts.

---

## 2. Verified Sensor Conversion Constants

### 2.1 SisFall Source Sensors (`data/SisFall_dataset/Readme.txt`)

Conversion equation from SisFall documentation:
$$\text{Physical Value} = \frac{2 \times \text{Range}}{2^{\text{Resolution}}} \times \text{Raw Counts}$$

| Sensor | Channels | Resolution | Full-Scale Range | Physical / LSB | LSB / Physical |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **ADXL345** | `a_x, a_y, a_z` (cols 0–2) | 13-bit | $\pm 16\,g$ | $32 / 8192 = 0.00390625\ g/\text{LSB}$ | $256.0\ \text{LSB}/g$ |
| **ITG3200** | `w_x, w_y, w_z` (cols 3–5) | 16-bit | $\pm 2000\ ^\circ/\text{s}$ | $4000 / 65536 = 0.06103515625\ ^\circ/\text{s}/\text{LSB}$ | $16.384\ \text{LSB}/(^\circ/\text{s})$ |
| *MMA8451Q (unused)* | cols 6–8 | 14-bit | $\pm 8\,g$ | $16 / 16384 = 0.0009765625\ g/\text{LSB}$ | $1024.0\ \text{LSB}/g$ |

### 2.2 SPARK Target Wearable Sensor (MPU6050)

Target configuration: `AFS_SEL = 3` ($\pm 16\,g$), `FS_SEL = 3` ($\pm 2000\ ^\circ/\text{s}$).

| Sensor | Channels | Full-Scale Range | Physical / LSB | LSB / Physical |
| :--- | :--- | :---: | :--- | :--- |
| **MPU6050 Accel** | `a_x, a_y, a_z` | $\pm 16\,g$ | $1 / 2048 = 0.00048828125\ g/\text{LSB}$ | $2048.0\ \text{LSB}/g$ |
| **MPU6050 Gyro** | `w_x, w_y, w_z` | $\pm 2000\ ^\circ/\text{s}$ | $1 / 16.4 \approx 0.06097561\ ^\circ/\text{s}/\text{LSB}$ | $16.4\ \text{LSB}/(^\circ/\text{s})$ |

### 2.3 Failure Mode Without Scaling Bridge

| What Firmware Feeds to October INT8 Model | Accelerometer Error | Gyroscope Error |
| :--- | :--- | :--- |
| Raw MPU6050 `int16_t` counts directly | **8.0× too large** ($2048 / 256$) | $1.00098\times$ ($16.4 / 16.384$) |
| Physical $(g,\ ^\circ/\text{s})$ directly | **256× too small** | **16.384× too small** |
| Bridged via `physical_to_sisfall_counts` / `mpu6050_counts_to_legacy_sisfall_counts` | **1.000× (exact)** | **1.000× (exact)** |

---

## 3. Sampling Rate, Anti-Aliasing, and Window Duration

- **Native acquisition rate:** $200\ \text{Hz}$ (both SisFall and planned MPU6050 data logger).
- **Target classifier rate:** $100\ \text{Hz}$.
- **Anti-aliased decimation (`training/sensor_contract.py::decimate_200_to_100`):**
  - 4th-order zero-phase Butterworth low-pass filter at $f_c = 40\ \text{Hz}$ (below the $50\ \text{Hz}$ target Nyquist) followed by $2\times$ decimation (`[::2]`).
  - On ESP32-S3 firmware, equivalent pre-decimation filtering is achieved either via the MPU6050 hardware DLPF (`DLPF_CFG = 3`, $44\ \text{Hz}$ accel / $42\ \text{Hz}$ gyro bandwidth) before $2\times$ decimation, or by sampling directly at $100\ \text{Hz}$ with DLPF enabled.
- **Window length:** `200` samples at `100 Hz` = **2.0 seconds** (`shape = (200, 6)`, channel order `[a_x, a_y, a_z, w_x, w_y, w_z]`).
  - *Bug fixed:* `training/data_prep/prepare_nepal_cohort.py` previously sliced raw 200 Hz CSVs into 200-sample windows (1.0 s) while labeling them `200 = 1.0s`. It now decimates 200 Hz → 100 Hz before slicing 200-sample (2.0 s) windows and writes `prep_manifest.json`.

---

## 4. Two-Path Deployment & Migration Contract

### Path A — Immediate Bridge (For Archived October 2026 INT8 Model)

Used whenever running `spark_cnn_int8_upgraded.tflite` / `firmware/main/models/spark_cnn_int8.h`:

1. **Layer 1 Gate (`firmware/main/layer1/gate.cpp`):** Convert raw MPU6050 accel to physical $g$ (`raw / 2048.0f`) and evaluate $\|\mathbf{a}\|_2 \ge 2.5\,g$.
2. **Layer 2 Input Bridge (`firmware/main/tflite/inference.cpp`):** Before INT8 quantization (`q = round(x / scale) + zero_point`), map each 100 Hz sample into legacy SisFall counts:
   - From physical $(g,\ ^\circ/\text{s})$: `a_legacy = a_g * 256.0f`, `w_legacy = w_dps * 16.384f`.
   - Or directly from raw MPU6050 `int16_t`: `a_legacy = a_raw * 0.125f`, `w_legacy = w_raw * (16.384f / 16.4f)`.
3. **Wire Format v1 (`docs/WIRE_FORMAT_v1.md`):** `peak_features` are always transmitted in physical units ($g$ and $^\circ/\text{s}$), never raw counts.

### Path B — Canonical Physical-Unit Contract (For Next Retrained Model)

All future training runs (SisFall retraining and Nepal wrist-cohort transfer learning) should standardize on:
- Physical units `(g, g, g, dps, dps, dps)` at `100 Hz` (`200` samples = `2.0 s`),
- Anti-aliased 200 Hz → 100 Hz decimation (`decimate_200_to_100`),
- Recorded `prep_manifest.json` alongside every processed dataset.

---

## 5. Evidence Scope & Domain Caveats

- All conversion ratios and decimation behaviors are **locally checked** via `tests/test_sensor_contract.py`.
- Unit alignment resolves sensor scale mismatch only; it does **not** resolve the anatomical domain gap between waist-mounted SisFall recordings and dorsal wrist-mounted MPU6050 deployments.
