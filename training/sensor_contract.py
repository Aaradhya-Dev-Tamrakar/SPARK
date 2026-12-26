"""sensor_contract.py -- Canonical IMU unit-scaling and sampling contract for SPARK.

Defines verified conversion constants for:
  - SisFall dataset sensors (from data/SisFall_dataset/Readme.txt):
      * ADXL345 accelerometer: 13-bit, +/-16 g -> 32 / 8192 = 0.00390625 g/LSB (256 LSB/g)
      * ITG3200 gyroscope:     16-bit, +/-2000 dps -> 4000 / 65536 = 0.06103515625 dps/LSB
        (16.384 LSB/dps)
      * MMA8451Q accelerometer (unused in 6-ch pipeline): 14-bit, +/-8 g -> 16 / 16384 g/LSB
  - SPARK target wearable sensor (MPU6050, AFS_SEL=3, FS_SEL=3):
      * Accelerometer: +/-16 g -> 2048 LSB/g (0.00048828125 g/LSB)
      * Gyroscope:     +/-2000 dps -> 16.4 LSB/dps (0.060975609756... dps/LSB)

Provides:
  - Physical unit conversions for SisFall and MPU6050 6-axis arrays [ax, ay, az, gx, gy, gz]
  - Legacy count-bridge helpers to map physical units or MPU6050 counts into the raw SisFall
    ADXL345/ITG3200 count domain expected by the October 2026 INT8 model
  - Anti-aliased 200 Hz -> 100 Hz decimation (4th-order zero-phase Butterworth LPF @ 40 Hz + 2x)
  - Standardized preprocessing manifest builder
"""

from __future__ import annotations

from typing import Any

import numpy as np

# ---------------------------------------------------------------------------
# Sampling & Window Contract
# ---------------------------------------------------------------------------
SISFALL_NATIVE_HZ: float = 200.0
MPU6050_NATIVE_HZ: float = 200.0
TARGET_HZ: float = 100.0
WINDOW_SAMPLES: int = 200
WINDOW_DURATION_S: float = WINDOW_SAMPLES / TARGET_HZ  # 2.0 s at 100 Hz

CHANNEL_NAMES: tuple[str, ...] = ("a_x", "a_y", "a_z", "w_x", "w_y", "w_z")
ACCEL_SLICE = slice(0, 3)
GYRO_SLICE = slice(3, 6)

# ---------------------------------------------------------------------------
# SisFall Sensor Constants (verified from data/SisFall_dataset/Readme.txt)
# Formula: [(2 * Range) / (2^Resolution)] * raw_bits
# ---------------------------------------------------------------------------
ADXL345_RANGE_G: float = 16.0
ADXL345_BITS: int = 13
ADXL345_G_PER_LSB: float = (2.0 * ADXL345_RANGE_G) / float(1 << ADXL345_BITS)  # 0.00390625
ADXL345_LSB_PER_G: float = 1.0 / ADXL345_G_PER_LSB  # 256.0

ITG3200_RANGE_DPS: float = 2000.0
ITG3200_BITS: int = 16
ITG3200_DPS_PER_LSB: float = (2.0 * ITG3200_RANGE_DPS) / float(1 << ITG3200_BITS)  # 0.06103515625
ITG3200_LSB_PER_DPS: float = 1.0 / ITG3200_DPS_PER_LSB  # 16.384

MMA8451Q_RANGE_G: float = 8.0
MMA8451Q_BITS: int = 14
MMA8451Q_G_PER_LSB: float = (2.0 * MMA8451Q_RANGE_G) / float(1 << MMA8451Q_BITS)  # 0.0009765625
MMA8451Q_LSB_PER_G: float = 1.0 / MMA8451Q_G_PER_LSB  # 1024.0

# ---------------------------------------------------------------------------
# MPU6050 Sensor Constants (Datasheet: AFS_SEL=3 +/-16g, FS_SEL=3 +/-2000 dps)
# ---------------------------------------------------------------------------
MPU6050_ACCEL_RANGE_G: float = 16.0
MPU6050_ACCEL_LSB_PER_G: float = 2048.0
MPU6050_ACCEL_G_PER_LSB: float = 1.0 / MPU6050_ACCEL_LSB_PER_G  # 0.00048828125

MPU6050_GYRO_RANGE_DPS: float = 2000.0
MPU6050_GYRO_LSB_PER_DPS: float = 16.4
MPU6050_GYRO_DPS_PER_LSB: float = 1.0 / MPU6050_GYRO_LSB_PER_DPS

# Direct count-bridge ratios: MPU6050 LSB -> SisFall ADXL345/ITG3200 LSB
MPU6050_TO_SISFALL_ACCEL_RATIO: float = ADXL345_LSB_PER_G / MPU6050_ACCEL_LSB_PER_G  # 0.125 (1/8)
MPU6050_TO_SISFALL_GYRO_RATIO: float = ITG3200_LSB_PER_DPS / MPU6050_GYRO_LSB_PER_DPS  # 16.384/16.4

# Default anti-aliasing low-pass cutoff for 200 Hz -> 100 Hz decimation (Nyquist = 50 Hz)
ANTIALIAS_CUTOFF_HZ: float = 40.0
ANTIALIAS_FILTER_ORDER: int = 4


def _validate_six_channel(arr: np.ndarray) -> np.ndarray:
    """Validate that input is a 2D (T, 6) or 3D (N, T, 6) array."""
    out = np.asarray(arr, dtype=np.float64)
    if out.ndim not in (2, 3) or out.shape[-1] != 6:
        raise ValueError(
            f"Expected 6-channel IMU array with shape (T, 6) or (N, T, 6), got {out.shape}"
        )
    return out


def sisfall_counts_to_physical(
    counts: np.ndarray,
    *,
    dtype: np.dtype[Any] | type = np.float32,
) -> np.ndarray:
    """Convert raw SisFall ADXL345/ITG3200 counts to physical (g, dps).

    Args:
        counts: Array of shape (T, 6) or (N, T, 6) with channels [ax, ay, az, gx, gy, gz].
        dtype: Output numpy dtype (default float32).

    Returns:
        Array of same shape in physical units (g for accel, deg/s for gyro).
    """
    arr = _validate_six_channel(counts).copy()
    arr[..., ACCEL_SLICE] *= ADXL345_G_PER_LSB
    arr[..., GYRO_SLICE] *= ITG3200_DPS_PER_LSB
    return arr.astype(dtype, copy=False)


def physical_to_sisfall_counts(
    physical: np.ndarray,
    *,
    dtype: np.dtype[Any] | type = np.float32,
) -> np.ndarray:
    """Legacy count-bridge: convert physical (g, dps) to SisFall ADXL345/ITG3200 counts.

    Required when feeding physical-unit samples (e.g. from MPU6050 or gateway replay)
    into the October 2026 SPARK CNN / INT8 TFLite model, which was trained directly on
    unscaled SisFall ADC counts.

    Args:
        physical: Array of shape (T, 6) or (N, T, 6) in (g, g, g, dps, dps, dps).
        dtype: Output numpy dtype (default float32).

    Returns:
        Array of same shape in legacy SisFall ADC count units.
    """
    arr = _validate_six_channel(physical).copy()
    arr[..., ACCEL_SLICE] *= ADXL345_LSB_PER_G
    arr[..., GYRO_SLICE] *= ITG3200_LSB_PER_DPS
    return arr.astype(dtype, copy=False)


def mpu6050_counts_to_physical(
    counts: np.ndarray,
    *,
    dtype: np.dtype[Any] | type = np.float32,
) -> np.ndarray:
    """Convert raw MPU6050 counts (+/-16g, +/-2000 dps) to physical (g, dps).

    Args:
        counts: Array of shape (T, 6) or (N, T, 6) with raw signed 16-bit counts.
        dtype: Output numpy dtype (default float32).

    Returns:
        Array of same shape in physical units (g, deg/s).
    """
    arr = _validate_six_channel(counts).copy()
    arr[..., ACCEL_SLICE] *= MPU6050_ACCEL_G_PER_LSB
    arr[..., GYRO_SLICE] *= MPU6050_GYRO_DPS_PER_LSB
    return arr.astype(dtype, copy=False)


def mpu6050_counts_to_legacy_sisfall_counts(
    counts: np.ndarray,
    *,
    dtype: np.dtype[Any] | type = np.float32,
) -> np.ndarray:
    """Direct bridge from raw MPU6050 counts to legacy SisFall ADXL345/ITG3200 counts.

    Equivalent to physical_to_sisfall_counts(mpu6050_counts_to_physical(counts)):
      - Accel: raw_mpu6050 * (256.0 / 2048.0) = raw_mpu6050 * 0.125
      - Gyro:  raw_mpu6050 * (16.384 / 16.4)  ~= raw_mpu6050 * 0.99902439

    Args:
        counts: Array of shape (T, 6) or (N, T, 6) with raw MPU6050 counts.
        dtype: Output numpy dtype (default float32).

    Returns:
        Array of same shape in legacy SisFall ADC count units.
    """
    arr = _validate_six_channel(counts).copy()
    arr[..., ACCEL_SLICE] *= MPU6050_TO_SISFALL_ACCEL_RATIO
    arr[..., GYRO_SLICE] *= MPU6050_TO_SISFALL_GYRO_RATIO
    return arr.astype(dtype, copy=False)


def accel_magnitude_g(accel_or_imu_g: np.ndarray) -> np.ndarray:
    """Compute Euclidean acceleration magnitude sqrt(ax^2 + ay^2 + az^2) in g.

    Accepts either 3-channel accelerometer arrays (..., 3) or 6-channel IMU arrays (..., 6).
    """
    arr = np.asarray(accel_or_imu_g, dtype=np.float64)
    if arr.shape[-1] not in (3, 6):
        raise ValueError(f"Expected last dimension 3 or 6, got {arr.shape}")
    acc = arr[..., :3]
    return np.sqrt(np.sum(acc * acc, axis=-1))


def decimate_200_to_100(
    arr: np.ndarray,
    *,
    method: str = "antialias",
    cutoff_hz: float = ANTIALIAS_CUTOFF_HZ,
    order: int = ANTIALIAS_FILTER_ORDER,
    dtype: np.dtype[Any] | type = np.float64,
) -> np.ndarray:
    """Downsample a 200 Hz IMU sequence (T, C) to 100 Hz.

    Args:
        arr: 2D array of shape (T, C) sampled at 200 Hz.
        method:
            - "antialias" (default): zero-phase Butterworth low-pass filter at cutoff_hz
              (default 40 Hz, below the 50 Hz target Nyquist) followed by 2x decimation.
              For very short sequences (T < 16) where sosfiltfilt padding cannot run,
              applies a 3-tap [0.25, 0.5, 0.25] zero-phase FIR smoothing pass before ::2.
            - "legacy_interp": linear interpolation matching prepare_sisfall.py (no LPF).
        cutoff_hz: Anti-aliasing cutoff frequency in Hz (must be in (0, 50)).
        order: Butterworth filter order (default 4).
        dtype: Output dtype (default float64).

    Returns:
        Downsampled 2D array at 100 Hz.
    """
    data = np.asarray(arr, dtype=np.float64)
    if data.ndim != 2:
        raise ValueError(f"Expected 2D array (T, C), got shape {data.shape}")
    if data.shape[0] == 0:
        return np.empty((0, data.shape[1]), dtype=dtype)

    if method == "legacy_interp":
        n_samples_200 = data.shape[0]
        duration_s = n_samples_200 / SISFALL_NATIVE_HZ
        n_samples_100 = int(round(duration_s * TARGET_HZ))
        t_200 = np.linspace(0.0, duration_s, n_samples_200, endpoint=False)
        t_100 = np.linspace(0.0, duration_s, n_samples_100, endpoint=False)
        out = np.empty((n_samples_100, data.shape[1]), dtype=np.float64)
        for c in range(data.shape[1]):
            out[:, c] = np.interp(t_100, t_200, data[:, c])
        return out.astype(dtype, copy=False)

    if method != "antialias":
        raise ValueError(
            f"Unknown decimation method {method!r}; use 'antialias' or 'legacy_interp'"
        )

    if not (0.0 < cutoff_hz < TARGET_HZ / 2.0):
        raise ValueError(f"cutoff_hz must be in (0, 50) for 100 Hz target, got {cutoff_hz}")

    n_samples = data.shape[0]
    if n_samples < 2:
        return data.astype(dtype, copy=False)

    # Zero-phase Butterworth SOS low-pass filter when sequence is long enough
    min_sos_len = 3 * (2 * order + 1)
    if n_samples > min_sos_len:
        from scipy.signal import butter, sosfiltfilt

        sos = butter(order, cutoff_hz, btype="low", fs=SISFALL_NATIVE_HZ, output="sos")
        filtered = sosfiltfilt(sos, data, axis=0)
    else:
        # Short-sequence fallback: 3-tap symmetric [0.25, 0.5, 0.25] LPF (edge-padded)
        padded = np.pad(data, ((1, 1), (0, 0)), mode="edge")
        filtered = 0.25 * padded[:-2] + 0.5 * padded[1:-1] + 0.25 * padded[2:]

    return filtered[::2].astype(dtype, copy=False)


def build_prep_manifest(
    *,
    dataset_name: str,
    sensor_source: str,
    source_hz: float,
    target_hz: float,
    window_samples: int,
    decimation_method: str,
    units: str,
    total_windows: int,
    fall_windows: int,
    adl_windows: int,
    unique_subjects: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a standardized preprocessing manifest dictionary for auditability."""
    manifest: dict[str, Any] = {
        "contract_version": "1.0",
        "dataset": dataset_name,
        "sensor_source": sensor_source,
        "channels": list(CHANNEL_NAMES),
        "source_hz": float(source_hz),
        "target_hz": float(target_hz),
        "window_samples": int(window_samples),
        "window_duration_s": round(float(window_samples) / float(target_hz), 6),
        "decimation_method": decimation_method,
        "units": units,
        "scale_constants": {
            "adxl345_g_per_lsb": ADXL345_G_PER_LSB,
            "itg3200_dps_per_lsb": ITG3200_DPS_PER_LSB,
            "mpu6050_accel_lsb_per_g": MPU6050_ACCEL_LSB_PER_G,
            "mpu6050_gyro_lsb_per_dps": MPU6050_GYRO_LSB_PER_DPS,
        },
        "summary": {
            "total_windows": int(total_windows),
            "fall_windows": int(fall_windows),
            "adl_windows": int(adl_windows),
            "unique_subjects": int(unique_subjects),
        },
    }
    if extra:
        manifest["extra"] = extra
    return manifest
