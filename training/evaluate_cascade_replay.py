#!/usr/bin/env python3
"""evaluate_cascade_replay.py -- Raw SisFall two-layer cascade replay evaluator.

Replays raw held-out SisFall trials (from data/SisFall_dataset/) through:
  1. Layer 1 Gate: |a| >= 2.5 g in physical g (ADXL345 scale = 32/8192 = 0.00390625 g/LSB)
  2. Layer 2 Classifier: October INT8 .tflite model (`spark_cnn_int8_upgraded.tflite`) on
     200-sample (2.0 s @ 100 Hz) sliding windows in legacy SisFall count space
  3. 2.0 s duplicate-alarm merge rule: consecutive alarms within <= 2.0 s are merged
     into a single fall event

Emits `docs/SPARK_Final_Defense/evidence/cascade_replay_report.json` with:
  - Event-level sensitivity (explicitly including Layer 1 gate misses)
  - False Alarm Rate per non-fall hour (FAR / non-fall hour)
  - Per-ADL (D01-D19) false alarm counts and per-Fall (F01-F15) detection counts
  - Peak-relative alarm timing (alarm timestamp minus peak physical acceleration timestamp)
  - Duty-cycle savings (fraction of windows skipped by Layer 1)

Explicitly labeled as a waist-mounted SisFall offline replay benchmark (locally checked;
not wrist wearable or clinical evidence).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from training.audit_model_provenance import (
    OCT_ARCHIVED_THRESH_CONFIG,
    load_sisfall_processed,
    probe_october_split_reproducibility,
)
from training.data_prep.prepare_sisfall import (
    ACCEL_COLS,
    GYRO_COLS,
    downsample_200_to_100,
    find_trial_files,
    parse_trial_file,
)

# Verified SisFall Readme.txt ADXL345 constant: +/-16 g, 13-bit -> 32 / 8192 g/LSB
ADXL345_G_PER_LSB: float = 32.0 / 8192.0
LAYER1_THRESHOLD_G: float = 2.5
TARGET_HZ: float = 100.0
WINDOW_SAMPLES: int = 200  # 2.0 s @ 100 Hz
MERGE_WINDOW_S: float = 2.0


def merge_duplicate_alarms(
    alarm_times_s: list[float], merge_window_s: float = MERGE_WINDOW_S
) -> list[float]:
    """Merge consecutive alarms occurring within <= merge_window_s of the active event start."""
    if not alarm_times_s:
        return []
    sorted_times = sorted(alarm_times_s)
    merged = [sorted_times[0]]
    for t in sorted_times[1:]:
        if t - merged[-1] > merge_window_s:
            merged.append(t)
    return merged


def evaluate_trial_cascade(
    arr_100hz_counts: np.ndarray,
    predict_fn: Any,
    *,
    window_samples: int = WINDOW_SAMPLES,
    stride_samples: int = 50,
    gate_threshold_g: float = LAYER1_THRESHOLD_G,
) -> dict[str, Any]:
    """Replay a single 100 Hz (T, 6) raw SisFall count trial through Layer 1 -> Layer 2.

    Args:
        arr_100hz_counts: (T, 6) array at 100 Hz in legacy SisFall count units.
        predict_fn: Callable mapping (M, 200, 6) float32 windows -> (M,) fall probabilities.
        window_samples: Layer 2 window length in 100 Hz samples (200 = 2.0 s).
        stride_samples: Sliding step in 100 Hz samples (50 = 0.5 s).
        gate_threshold_g: Layer 1 physical acceleration magnitude threshold in g.

    Returns:
        Per-trial replay record containing duration, peak accel/time, gate pass flag,
        total vs triggered windows, and per-triggered-window (end_time_s, prob_fall).
    """
    n_samples = arr_100hz_counts.shape[0]
    duration_s = n_samples / TARGET_HZ
    accel_g = arr_100hz_counts[:, :3] * ADXL345_G_PER_LSB
    mag_g = np.sqrt(np.sum(accel_g * accel_g, axis=1))
    peak_idx = int(np.argmax(mag_g))
    peak_mag_g = float(mag_g[peak_idx])
    peak_time_s = peak_idx / TARGET_HZ
    trial_gate_passed = peak_mag_g >= gate_threshold_g

    if n_samples < window_samples:
        return {
            "duration_s": duration_s,
            "peak_mag_g": peak_mag_g,
            "peak_time_s": peak_time_s,
            "trial_gate_passed": trial_gate_passed,
            "total_windows": 0,
            "triggered_windows": 0,
            "triggered_end_times_s": [],
            "triggered_probs": [],
        }

    starts = list(range(0, n_samples - window_samples + 1, stride_samples))
    triggered_windows = []
    triggered_end_times_s: list[float] = []

    for s in starts:
        e = s + window_samples
        if float(np.max(mag_g[s:e])) >= gate_threshold_g:
            triggered_windows.append(arr_100hz_counts[s:e, :])
            # Causal alarm emission time = end of the evaluated 2.0 s window
            triggered_end_times_s.append(e / TARGET_HZ)

    if triggered_windows:
        batch = np.stack(triggered_windows).astype(np.float32)
        probs = [float(p) for p in predict_fn(batch)]
    else:
        probs = []

    return {
        "duration_s": duration_s,
        "peak_mag_g": peak_mag_g,
        "peak_time_s": peak_time_s,
        "trial_gate_passed": trial_gate_passed,
        "total_windows": len(starts),
        "triggered_windows": len(triggered_windows),
        "triggered_end_times_s": triggered_end_times_s,
        "triggered_probs": probs,
    }


def summarize_cascade_at_threshold(
    trial_records: list[dict[str, Any]],
    threshold: float,
    merge_window_s: float = MERGE_WINDOW_S,
) -> dict[str, Any]:
    """Aggregate event sensitivity, FAR/non-fall hour, per-ADL/Fall stats, and timing."""
    fall_trials = [r for r in trial_records if r["is_fall"]]
    adl_trials = [r for r in trial_records if not r["is_fall"]]

    detected_falls = 0
    gate_misses = 0
    layer2_misses = 0
    peak_rel_timings: list[float] = []
    per_fall: dict[str, dict[str, int]] = {}

    for r in fall_trials:
        code = r["activity_code"]
        entry = per_fall.setdefault(
            code, {"total": 0, "detected": 0, "gate_miss": 0, "layer2_miss": 0}
        )
        entry["total"] += 1

        raw_alarms = [
            t
            for t, p in zip(r["triggered_end_times_s"], r["triggered_probs"], strict=True)
            if p >= threshold
        ]
        merged = merge_duplicate_alarms(raw_alarms, merge_window_s=merge_window_s)

        if not r["trial_gate_passed"] or r["triggered_windows"] == 0:
            gate_misses += 1
            entry["gate_miss"] += 1
        elif merged:
            detected_falls += 1
            entry["detected"] += 1
            # Earliest alarm closest to or after peak acceleration
            first_alarm = merged[0]
            peak_rel_timings.append(first_alarm - r["peak_time_s"])
        else:
            layer2_misses += 1
            entry["layer2_miss"] += 1

    adl_false_alarms_merged = 0
    adl_trials_with_fa = 0
    total_adl_duration_s = 0.0
    per_adl_fa: dict[str, dict[str, Any]] = {}

    for r in adl_trials:
        code = r["activity_code"]
        total_adl_duration_s += r["duration_s"]
        entry = per_adl_fa.setdefault(
            code, {"trials": 0, "trials_with_fa": 0, "merged_false_alarms": 0, "duration_s": 0.0}
        )
        entry["trials"] += 1
        entry["duration_s"] = round(entry["duration_s"] + r["duration_s"], 2)

        raw_alarms = [
            t
            for t, p in zip(r["triggered_end_times_s"], r["triggered_probs"], strict=True)
            if p >= threshold
        ]
        merged = merge_duplicate_alarms(raw_alarms, merge_window_s=merge_window_s)
        if merged:
            adl_trials_with_fa += 1
            adl_false_alarms_merged += len(merged)
            entry["trials_with_fa"] += 1
            entry["merged_false_alarms"] += len(merged)

    non_fall_hours = total_adl_duration_s / 3600.0
    far_per_hour = adl_false_alarms_merged / non_fall_hours if non_fall_hours > 0 else float("nan")
    event_sens = detected_falls / len(fall_trials) if fall_trials else float("nan")

    if peak_rel_timings:
        arr_t = np.asarray(peak_rel_timings, dtype=np.float64)
        timing_stats = {
            "n_detected_falls": len(peak_rel_timings),
            "median_s": round(float(np.median(arr_t)), 3),
            "mean_s": round(float(np.mean(arr_t)), 3),
            "q25_s": round(float(np.percentile(arr_t, 25)), 3),
            "q75_s": round(float(np.percentile(arr_t, 75)), 3),
            "min_s": round(float(np.min(arr_t)), 3),
            "max_s": round(float(np.max(arr_t)), 3),
        }
    else:
        timing_stats = {"n_detected_falls": 0}

    return {
        "threshold": round(float(threshold), 4),
        "event_sensitivity_incl_gate_misses": round(float(event_sens), 4),
        "detected_fall_trials": detected_falls,
        "total_fall_trials": len(fall_trials),
        "gate_misses": gate_misses,
        "layer2_misses": layer2_misses,
        "adl_false_alarm_events_merged": adl_false_alarms_merged,
        "adl_trials_with_false_alarm": adl_trials_with_fa,
        "total_adl_trials": len(adl_trials),
        "non_fall_hours": round(non_fall_hours, 4),
        "far_per_non_fall_hour": round(float(far_per_hour), 2),
        "peak_relative_timing_s": timing_stats,
        "per_fall_detection": dict(sorted(per_fall.items())),
        "per_adl_false_alarms": dict(sorted(per_adl_fa.items())),
    }


class TfliteBatchPredictor:
    """Reusable INT8 TFLite interpreter wrapper for fast batch inference."""

    def __init__(self, tflite_path: Path) -> None:
        import tensorflow as tf

        self.interpreter = tf.lite.Interpreter(model_path=str(tflite_path))
        self.interpreter.allocate_tensors()
        self.in_det = self.interpreter.get_input_details()[0]
        self.out_det = self.interpreter.get_output_details()[0]
        self.in_scale, self.in_zp = self.in_det["quantization"]
        self.out_scale, self.out_zp = self.out_det["quantization"]
        self.in_dtype = self.in_det["dtype"]

    def __call__(self, batch: np.ndarray) -> np.ndarray:
        probs = np.empty(len(batch), dtype=np.float32)
        for i in range(len(batch)):
            x = batch[i : i + 1]
            if self.in_dtype == np.int8:
                x_q = np.clip(np.round(x / self.in_scale + self.in_zp), -128, 127).astype(np.int8)
            else:
                x_q = x.astype(np.float32)
            self.interpreter.set_tensor(self.in_det["index"], x_q)
            self.interpreter.invoke()
            out_raw = self.interpreter.get_tensor(self.out_det["index"])[0]
            if self.out_det["dtype"] in (np.int8, np.uint8):
                out_f = (out_raw.astype(np.float32) - self.out_zp) * self.out_scale
            else:
                out_f = out_raw.astype(np.float32)
            probs[i] = float(out_f[1])
        return probs


def run_cascade_replay(
    raw_sisfall_dir: Path,
    processed_dir: Path,
    tflite_path: Path,
    out_path: Path,
    *,
    provenance_manifest_path: Path | None = None,
    seed: int = 42,
    stride_samples: int = 50,
) -> dict[str, Any]:
    """Replay all held-out test-subject raw SisFall trials through Layer 1 -> Layer 2 -> 2s merge."""
    # Determine held-out test subjects & validation-tuned thresholds
    thresholds_to_eval: dict[str, float] = {
        "default_0.50": 0.50,
        "archived_config_0.4065": OCT_ARCHIVED_THRESH_CONFIG,
    }
    if provenance_manifest_path and provenance_manifest_path.exists():
        prov = json.loads(provenance_manifest_path.read_text(encoding="utf-8"))
        held_out_subjects = set(prov["splits"]["test"]["subjects"])
        val_t = prov["validation_thresholds"]["int8"]
        thresholds_to_eval["youden_val_int8"] = float(val_t["youden_val"])
        thresholds_to_eval["safety_val_sens90_int8"] = float(val_t["safety_val_sens90"])
    else:
        _, labels_bin, subjects, _ = load_sisfall_processed(processed_dir)
        split_probe = probe_october_split_reproducibility(subjects, labels_bin, seed=seed)
        _, _, test_idx = split_probe["selected_split_indices"]
        held_out_subjects = {str(s) for s in subjects[test_idx]}

    predictor = TfliteBatchPredictor(tflite_path)
    trial_records: list[dict[str, Any]] = []

    for fpath, subject_id, activity_code, trial_tag in find_trial_files(raw_sisfall_dir):
        if subject_id not in held_out_subjects:
            continue
        raw = parse_trial_file(fpath)
        selected = raw[:, ACCEL_COLS + GYRO_COLS]
        arr_100hz = downsample_200_to_100(selected)
        rec = evaluate_trial_cascade(
            arr_100hz,
            predictor,
            window_samples=WINDOW_SAMPLES,
            stride_samples=stride_samples,
            gate_threshold_g=LAYER1_THRESHOLD_G,
        )
        rec.update(
            {
                "subject": subject_id,
                "activity_code": activity_code,
                "trial": trial_tag,
                "is_fall": activity_code.startswith("F"),
            }
        )
        trial_records.append(rec)

    fall_recs = [r for r in trial_records if r["is_fall"]]
    adl_recs = [r for r in trial_records if not r["is_fall"]]

    total_win_all = sum(r["total_windows"] for r in trial_records)
    trig_win_all = sum(r["triggered_windows"] for r in trial_records)
    total_win_adl = sum(r["total_windows"] for r in adl_recs)
    trig_win_adl = sum(r["triggered_windows"] for r in adl_recs)

    layer1_summary = {
        "threshold_g": LAYER1_THRESHOLD_G,
        "fall_trials_passed": sum(1 for r in fall_recs if r["trial_gate_passed"]),
        "fall_trials_total": len(fall_recs),
        "fall_trial_pass_rate": round(
            sum(1 for r in fall_recs if r["trial_gate_passed"]) / len(fall_recs), 4
        )
        if fall_recs
        else 0.0,
        "adl_trials_rejected": sum(1 for r in adl_recs if not r["trial_gate_passed"]),
        "adl_trials_total": len(adl_recs),
        "adl_trial_rejection_rate": round(
            sum(1 for r in adl_recs if not r["trial_gate_passed"]) / len(adl_recs), 4
        )
        if adl_recs
        else 0.0,
    }

    duty_cycle = {
        "stride_samples_100hz": stride_samples,
        "stride_s": stride_samples / TARGET_HZ,
        "total_windows_all": total_win_all,
        "triggered_windows_all": trig_win_all,
        "layer2_skip_rate_all": round(1.0 - (trig_win_all / total_win_all), 4)
        if total_win_all > 0
        else 0.0,
        "total_windows_adl": total_win_adl,
        "triggered_windows_adl": trig_win_adl,
        "layer2_skip_rate_adl": round(1.0 - (trig_win_adl / total_win_adl), 4)
        if total_win_adl > 0
        else 0.0,
    }

    operating_points = {
        name: summarize_cascade_at_threshold(trial_records, thresh, merge_window_s=MERGE_WINDOW_S)
        for name, thresh in thresholds_to_eval.items()
    }

    report: dict[str, Any] = {
        "evidence_tier": "locally checked (offline waist SisFall cascade replay; not wrist wearable or clinical)",
        "domain_caveat": (
            "Waist-mounted SisFall benchmark replay. Wrist placement kinetics, on-device I2C noise, "
            "and real-world elderly ADL distributions are not measured here."
        ),
        "tflite_model": str(tflite_path),
        "merge_window_s": MERGE_WINDOW_S,
        "held_out_subjects": sorted(held_out_subjects),
        "trial_counts": {
            "total": len(trial_records),
            "fall": len(fall_recs),
            "adl": len(adl_recs),
        },
        "layer1_gate": layer1_summary,
        "duty_cycle_savings": duty_cycle,
        "operating_points": operating_points,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raw-sisfall", type=Path, default=Path("data/SisFall_dataset"))
    ap.add_argument("--processed", type=Path, default=Path("data/processed_sisfall"))
    ap.add_argument(
        "--tflite-model",
        type=Path,
        default=Path("data/processed_sisfall/model/spark_cnn_int8_upgraded.tflite"),
    )
    ap.add_argument(
        "--provenance-manifest",
        type=Path,
        default=Path("docs/SPARK_Final_Defense/evidence/october_provenance_manifest.json"),
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=Path("docs/SPARK_Final_Defense/evidence/cascade_replay_report.json"),
    )
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--stride", type=int, default=50)
    args = ap.parse_args()

    report = run_cascade_replay(
        raw_sisfall_dir=args.raw_sisfall,
        processed_dir=args.processed,
        tflite_path=args.tflite_model,
        out_path=args.out,
        provenance_manifest_path=args.provenance_manifest,
        seed=args.seed,
        stride_samples=args.stride,
    )
    print(f"[OK] Wrote {args.out}")
    print(
        f"  Held-out trials: {report['trial_counts']['total']} "
        f"({report['trial_counts']['fall']} fall, {report['trial_counts']['adl']} ADL)"
    )
    print(
        f"  Layer 1 gate: fall pass={report['layer1_gate']['fall_trial_pass_rate']}, "
        f"ADL reject={report['layer1_gate']['adl_trial_rejection_rate']}, "
        f"ADL window skip={report['duty_cycle_savings']['layer2_skip_rate_adl']}"
    )
    for name, op in report["operating_points"].items():
        print(
            f"  [{name} @ {op['threshold']}] event_sens={op['event_sensitivity_incl_gate_misses']} "
            f"(gate_miss={op['gate_misses']}, l2_miss={op['layer2_misses']}), "
            f"FAR/hr={op['far_per_non_fall_hour']}"
        )


if __name__ == "__main__":
    main()
