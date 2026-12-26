"""Fast synthetic-data unit tests for provenance audit, cascade replay, and saliency upgrades."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from training.audit_model_provenance import (
    compute_binary_metrics,
    compute_per_activity_confusion,
    parse_c_byte_array,
    select_validation_thresholds,
    subject_clustered_bootstrap_ci,
    verify_tflite_header_parity,
)
from training.evaluate_cascade_replay import (
    ADXL345_G_PER_LSB,
    evaluate_trial_cascade,
    merge_duplicate_alarms,
    summarize_cascade_at_threshold,
)
from training.evaluate_shap import (
    compute_occlusion_faithfulness,
    compute_peak_aligned_temporal_saliency,
)


def test_parse_c_byte_array_and_header_parity(tmp_path: Path):
    payload = bytes([0x1C, 0x00, 0x00, 0x00, 0x54, 0x46, 0x4C, 0x33])
    tflite_file = tmp_path / "model.tflite"
    tflite_file.write_bytes(payload)

    header_file = tmp_path / "model.h"
    header_file.write_text(
        "alignas(16) const unsigned char g_model[] = {\n"
        "  0x1c, 0x00, 0x00, 0x00, 0x54, 0x46, 0x4c, 0x33\n"
        "};\n"
        "const int g_model_len = 8;\n",
        encoding="utf-8",
    )

    assert parse_c_byte_array(header_file) == payload
    parity = verify_tflite_header_parity(tflite_file, header_file)
    assert parity["exact_byte_parity"] is True
    assert parity["tflite_bytes"] == 8
    assert parity["tflite_sha256"] == parity["header_payload_sha256"]


def test_validation_threshold_selection_and_bootstrap_ci():
    rng = np.random.default_rng(7)
    # 6 synthetic subjects, 40 windows each
    subjects = np.repeat([f"S{i:02d}" for i in range(6)], 40)
    y_true = np.tile(np.array([1] * 20 + [0] * 20, dtype=np.int32), 6)
    prob_fp32 = np.where(
        y_true == 1, rng.uniform(0.55, 0.98, len(y_true)), rng.uniform(0.02, 0.45, len(y_true))
    )
    prob_int8 = np.clip(prob_fp32 + rng.normal(0.0, 0.02, len(y_true)), 0.0, 1.0)

    val_t = select_validation_thresholds(y_true, prob_fp32, target_sensitivity=0.90)
    assert 0.10 <= val_t["youden_val"] <= 0.90
    assert 0.10 <= val_t["safety_val_sens90"] <= 0.90

    m = compute_binary_metrics(y_true, prob_fp32, val_t["safety_val_sens90"])
    assert m["sensitivity"] >= 0.90
    assert m["auc_roc"] > 0.95

    ci = subject_clustered_bootstrap_ci(
        y_true,
        prob_fp32,
        prob_int8,
        subjects,
        threshold_fp32=0.50,
        threshold_int8=0.50,
        n_boot=50,
        seed=42,
    )
    assert ci["fp32_sensitivity"]["ci_low"] <= ci["fp32_sensitivity"]["ci_high"]
    assert ci["delta_auc_roc"]["n_valid_boot"] > 0


def test_per_activity_confusion_counts():
    labels_raw = np.array(["F01", "F01", "F02", "D01", "D01", "D08"])
    y_true = np.array([1, 1, 1, 0, 0, 0], dtype=np.int32)
    y_prob = np.array([0.9, 0.2, 0.8, 0.1, 0.7, 0.2], dtype=np.float32)

    conf = compute_per_activity_confusion(labels_raw, y_true, y_prob, threshold=0.5)
    assert conf["F01"]["tp"] == 1 and conf["F01"]["fn"] == 1
    assert conf["F02"]["tp"] == 1 and conf["F02"]["fn"] == 0
    assert conf["D01"]["tn"] == 1 and conf["D01"]["fp"] == 1
    assert conf["D08"]["tn"] == 1 and conf["D08"]["fp"] == 0


def test_merge_duplicate_alarms_2s_rule():
    # Alarms at 3.0, 3.5, 4.5 merge into one event (at 3.0); 5.5 is > 2.0s after 3.0 -> new event
    merged = merge_duplicate_alarms([4.5, 3.0, 3.5, 5.5, 6.0], merge_window_s=2.0)
    assert merged == [3.0, 5.5]
    assert merge_duplicate_alarms([]) == []


def test_cascade_replay_gate_miss_detection_and_far():
    # Create 3 synthetic 100 Hz trials (6.0 s = 600 samples each) in SisFall raw counts:
    # 1) Fall with 4.0g spike at t=3.0s -> gate passes, mock predictor fires
    # 2) Fall with 1.5g max -> Layer 1 gate misses (never reaches Layer 2)
    # 3) ADL with 3.0g spike at t=2.0s -> gate passes, mock predictor false-alarms
    one_g_lsb = 1.0 / ADXL345_G_PER_LSB  # 256.0

    fall_strong = np.zeros((600, 6), dtype=np.float64)
    fall_strong[:, 2] = one_g_lsb
    fall_strong[300, 2] = 4.0 * one_g_lsb

    fall_weak = np.zeros((600, 6), dtype=np.float64)
    fall_weak[:, 2] = 1.5 * one_g_lsb

    adl_spike = np.zeros((600, 6), dtype=np.float64)
    adl_spike[:, 2] = one_g_lsb
    adl_spike[200, 2] = 3.0 * one_g_lsb

    def mock_predict(batch: np.ndarray) -> np.ndarray:
        return np.full(len(batch), 0.85, dtype=np.float32)

    rec1 = evaluate_trial_cascade(fall_strong, mock_predict, stride_samples=50)
    rec1.update({"activity_code": "F01", "is_fall": True})

    rec2 = evaluate_trial_cascade(fall_weak, mock_predict, stride_samples=50)
    rec2.update({"activity_code": "F06", "is_fall": True})

    rec3 = evaluate_trial_cascade(adl_spike, mock_predict, stride_samples=50)
    rec3.update({"activity_code": "D19", "is_fall": False})

    assert rec1["trial_gate_passed"] is True
    assert rec2["trial_gate_passed"] is False and rec2["triggered_windows"] == 0
    assert rec3["trial_gate_passed"] is True

    summary = summarize_cascade_at_threshold([rec1, rec2, rec3], threshold=0.50, merge_window_s=2.0)
    assert summary["detected_fall_trials"] == 1
    assert summary["gate_misses"] == 1
    assert summary["layer2_misses"] == 0
    assert summary["event_sensitivity_incl_gate_misses"] == pytest.approx(0.5)
    assert summary["adl_false_alarm_events_merged"] >= 1
    assert summary["per_adl_false_alarms"]["D19"]["trials_with_fa"] == 1
    assert summary["peak_relative_timing_s"]["n_detected_falls"] == 1


def test_peak_aligned_saliency_and_occlusion_faithfulness():
    # 5 synthetic windows with a sharp impact peak at varying indices (60, 80, 100, 120, 140)
    # and saliency concentrated right at the peak on channel 2 (a_z)
    windows = np.zeros((5, 200, 6), dtype=np.float32)
    saliency = np.zeros((5, 200, 6), dtype=np.float32)
    peaks = [60, 80, 100, 120, 140]
    for i, p in enumerate(peaks):
        windows[i, p - 5 : p + 6, 2] = 10.0
        saliency[i, p - 5 : p + 6, 2] = 5.0
        saliency[i, :, 0] = 0.01  # tiny background

    aligned = compute_peak_aligned_temporal_saliency(windows, saliency)
    assert aligned["n_windows"] == 5
    # Nearly all saliency is within [-0.2, +0.4s] of t_peak
    assert aligned["impact_core_pct"] > 90.0

    # Synthetic model whose P(fall) depends linearly on mean(a_z)
    def synthetic_prob(batch: np.ndarray) -> np.ndarray:
        return np.clip(np.mean(batch[:, :, 2], axis=1) * 1.5, 0.0, 1.0)

    faith = compute_occlusion_faithfulness(synthetic_prob, windows, saliency, top_frac=0.20)
    assert faith["channel_faithfulness_gap"] > 0.2
    assert faith["temporal_faithfulness_gap"] > 0.2
    assert (
        faith["per_channel_occlusion_delta_p"]["a_z"]
        > faith["per_channel_occlusion_delta_p"]["a_x"]
    )
