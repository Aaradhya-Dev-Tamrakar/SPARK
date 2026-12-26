"""Unit tests for training/sensor_contract.py and Nepal cohort 200->100 Hz preprocessing."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from training.data_prep.prepare_nepal_cohort import process_cohort_dataset
from training.sensor_contract import (
    ADXL345_G_PER_LSB,
    ADXL345_LSB_PER_G,
    ITG3200_DPS_PER_LSB,
    ITG3200_LSB_PER_DPS,
    MPU6050_ACCEL_G_PER_LSB,
    MPU6050_ACCEL_LSB_PER_G,
    MPU6050_GYRO_DPS_PER_LSB,
    MPU6050_GYRO_LSB_PER_DPS,
    WINDOW_DURATION_S,
    WINDOW_SAMPLES,
    accel_magnitude_g,
    decimate_200_to_100,
    mpu6050_counts_to_legacy_sisfall_counts,
    mpu6050_counts_to_physical,
    physical_to_sisfall_counts,
    sisfall_counts_to_physical,
)


def test_verified_sensor_constants():
    # SisFall Readme.txt exact equations
    assert ADXL345_G_PER_LSB == pytest.approx(32.0 / 8192.0, rel=1e-12)
    assert ADXL345_G_PER_LSB == pytest.approx(0.00390625, rel=1e-12)
    assert ADXL345_LSB_PER_G == pytest.approx(256.0, rel=1e-12)

    assert ITG3200_DPS_PER_LSB == pytest.approx(4000.0 / 65536.0, rel=1e-12)
    assert ITG3200_DPS_PER_LSB == pytest.approx(0.06103515625, rel=1e-12)
    assert ITG3200_LSB_PER_DPS == pytest.approx(16.384, rel=1e-12)

    # MPU6050 (+/-16g, +/-2000 dps)
    assert MPU6050_ACCEL_LSB_PER_G == pytest.approx(2048.0, rel=1e-12)
    assert MPU6050_ACCEL_G_PER_LSB == pytest.approx(1.0 / 2048.0, rel=1e-12)
    assert MPU6050_GYRO_LSB_PER_DPS == pytest.approx(16.4, rel=1e-12)
    assert MPU6050_GYRO_DPS_PER_LSB == pytest.approx(1.0 / 16.4, rel=1e-12)

    assert WINDOW_SAMPLES == 200
    assert WINDOW_DURATION_S == pytest.approx(2.0, rel=1e-12)


def test_sisfall_roundtrip_and_mpu6050_bridge():
    # 1g on az, -2.5g on ax, 100 dps on gx
    physical = np.array([[[-2.5, 0.0, 1.0, 100.0, -50.0, 25.0]]], dtype=np.float32)

    legacy_counts = physical_to_sisfall_counts(physical)
    assert legacy_counts[0, 0, 0] == pytest.approx(-2.5 * 256.0, rel=1e-5)
    assert legacy_counts[0, 0, 2] == pytest.approx(256.0, rel=1e-5)
    assert legacy_counts[0, 0, 3] == pytest.approx(100.0 * 16.384, rel=1e-5)

    recovered = sisfall_counts_to_physical(legacy_counts)
    np.testing.assert_allclose(recovered, physical, rtol=1e-5, atol=1e-5)

    # Raw MPU6050 equivalent of physical
    mpu_raw = np.array(
        [[[-2.5 * 2048.0, 0.0, 2048.0, 100.0 * 16.4, -50.0 * 16.4, 25.0 * 16.4]]],
        dtype=np.float32,
    )
    mpu_phys = mpu6050_counts_to_physical(mpu_raw)
    np.testing.assert_allclose(mpu_phys, physical, rtol=1e-5, atol=1e-5)

    # Direct bridge matches two-step conversion
    bridged = mpu6050_counts_to_legacy_sisfall_counts(mpu_raw)
    np.testing.assert_allclose(bridged, legacy_counts, rtol=1e-5, atol=1e-4)


def test_accel_magnitude_g():
    samples = np.array([[3.0, 4.0, 0.0, 10.0, 20.0, 30.0], [0.0, 0.0, 1.0, 0.0, 0.0, 0.0]])
    mags = accel_magnitude_g(samples)
    np.testing.assert_allclose(mags, [5.0, 1.0], rtol=1e-6)


def test_antialias_decimation_suppresses_high_frequency_alias():
    # 200 Hz signal with 5 Hz passband + 85 Hz out-of-band tone (would alias to 15 Hz at 100 Hz)
    t = np.arange(0, 4.0, 1.0 / 200.0)  # 800 samples
    low_tone = np.sin(2.0 * np.pi * 5.0 * t)
    high_tone = np.sin(2.0 * np.pi * 85.0 * t)
    sig = np.column_stack([low_tone + high_tone] * 6)

    dec_aa = decimate_200_to_100(sig, method="antialias")
    dec_naive = decimate_200_to_100(sig, method="legacy_interp")

    assert dec_aa.shape == (400, 6)
    assert dec_naive.shape == (400, 6)

    # Inspect FFT power at 5 Hz (passband) and 15 Hz (aliased 85 Hz tone)
    freqs = np.fft.rfftfreq(dec_aa.shape[0], d=1.0 / 100.0)
    idx_5hz = int(np.argmin(np.abs(freqs - 5.0)))
    idx_15hz = int(np.argmin(np.abs(freqs - 15.0)))

    spec_aa = np.abs(np.fft.rfft(dec_aa[:, 0]))
    spec_naive = np.abs(np.fft.rfft(dec_naive[:, 0]))

    # Passband preserved
    assert spec_aa[idx_5hz] > 0.9 * spec_naive[idx_5hz]
    # Aliased 85 Hz -> 15 Hz strongly attenuated by anti-aliasing filter
    assert spec_aa[idx_15hz] < 0.05 * spec_naive[idx_15hz]


def test_decimation_short_sequence_fallback_and_validation():
    short = np.ones((10, 6), dtype=np.float64)
    out = decimate_200_to_100(short, method="antialias")
    assert out.shape == (5, 6)
    np.testing.assert_allclose(out, 1.0, atol=1e-6)

    with pytest.raises(ValueError):
        decimate_200_to_100(short, method="invalid")

    with pytest.raises(ValueError):
        sisfall_counts_to_physical(np.zeros((10, 3)))


def test_prepare_nepal_cohort_decimates_and_writes_manifest(tmp_path: Path):
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "processed"
    raw_dir.mkdir()

    # 4.0 s @ 200 Hz = 800 samples -> 400 samples @ 100 Hz -> 2 non-overlapping 2.0 s windows (ADL)
    # and 3 overlapping (stride 100) 2.0 s windows (Fall)
    t = np.arange(800) / 200.0
    df = pd.DataFrame(
        {
            "Ax": np.sin(2 * np.pi * 2.0 * t),
            "Ay": np.zeros_like(t),
            "Az": np.ones_like(t),
            "Gx": np.zeros_like(t),
            "Gy": np.zeros_like(t),
            "Gz": np.zeros_like(t),
        }
    )
    df.to_csv(raw_dir / "F01_NP01_R01.csv", index=False)
    df.to_csv(raw_dir / "D01_NP01_R01.csv", index=False)

    summary = process_cohort_dataset(str(raw_dir), str(out_dir), window_size=200)
    assert summary["fall_windows"] == 3
    assert summary["adl_windows"] == 2
    assert summary["total_windows"] == 5
    assert summary["window_duration_s"] == pytest.approx(2.0)

    manifest_path = out_dir / "prep_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["source_hz"] == 200.0
    assert manifest["target_hz"] == 100.0
    assert manifest["window_samples"] == 200
    assert manifest["window_duration_s"] == 2.0
    assert manifest["decimation_method"] == "antialias"
    assert manifest["summary"]["total_windows"] == 5
