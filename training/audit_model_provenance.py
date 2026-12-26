#!/usr/bin/env python3
"""audit_model_provenance.py -- Local FP32 vs INT8 provenance audit for SPARK.

Evaluates archived October 2026 SPARK models (`spark_cnn_upgraded.keras` vs
`spark_cnn_int8_upgraded.tflite`) locally on CPU (0 Colab CUs), verifies exact
SHA256 parity with the C array in `firmware/main/models/spark_cnn_int8.h`,
checks reproducibility of the archived 3,707-window test split from seed 42,
selects operating thresholds on the validation split only, computes
subject-clustered bootstrap 95% confidence intervals, and emits
`docs/SPARK_Final_Defense/evidence/october_provenance_manifest.json`.

All outputs are explicitly labeled as locally checked offline waist-mounted
SisFall benchmarks (not wrist wearable or clinical evidence).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import f1_score, roc_auc_score, roc_curve
from sklearn.model_selection import GroupShuffleSplit

OCT_ARCHIVED_TRAIN_COUNT = 31714
OCT_ARCHIVED_VAL_COUNT = 3005
OCT_ARCHIVED_TEST_COUNT = 3707
OCT_ARCHIVED_THRESH_COLAB = 0.4236
OCT_ARCHIVED_THRESH_CONFIG = 0.4065


def sha256_file(path: Path) -> str:
    """Compute SHA256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_c_byte_array(header_path: Path) -> bytes:
    """Extract raw bytes from a C hex array header (e.g. spark_cnn_int8.h)."""
    text = header_path.read_text(encoding="utf-8")
    # Locate initializer braces { ... }
    brace_match = re.search(r"\{([^}]*)\}", text, flags=re.DOTALL)
    if not brace_match:
        raise ValueError(f"No C array initializer braces found in {header_path}")
    hex_tokens = re.findall(r"0x[0-9a-fA-F]{1,2}", brace_match.group(1))
    if not hex_tokens:
        raise ValueError(f"No hex byte literals found in {header_path}")
    return bytes(int(tok, 16) for tok in hex_tokens)


def verify_tflite_header_parity(tflite_path: Path, header_path: Path) -> dict[str, Any]:
    """Verify byte-for-byte SHA256 parity between .tflite binary and C header array."""
    tflite_bytes = tflite_path.read_bytes()
    header_bytes = parse_c_byte_array(header_path)
    tflite_sha = hashlib.sha256(tflite_bytes).hexdigest()
    header_payload_sha = hashlib.sha256(header_bytes).hexdigest()
    header_file_sha = sha256_file(header_path)
    return {
        "tflite_path": str(tflite_path),
        "header_path": str(header_path),
        "tflite_bytes": len(tflite_bytes),
        "header_payload_bytes": len(header_bytes),
        "tflite_sha256": tflite_sha,
        "header_payload_sha256": header_payload_sha,
        "header_file_sha256": header_file_sha,
        "exact_byte_parity": tflite_bytes == header_bytes,
    }


def load_sisfall_processed(
    data_dir: Path,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Load windows.npy, binary labels, subject IDs, and raw activity codes."""
    windows = np.load(data_dir / "windows.npy")
    labels_raw = np.load(data_dir / "labels.npy")
    with open(data_dir / "meta.csv", encoding="utf-8") as fh:
        meta_rows = list(csv.DictReader(fh))
    subjects = np.array([r["subject"] for r in meta_rows])
    if len(subjects) != windows.shape[0]:
        raise ValueError(f"meta.csv rows ({len(subjects)}) != windows ({windows.shape[0]})")
    labels_bin = np.where(np.char.startswith(labels_raw, "F"), 1, 0).astype(np.int32)
    return windows, labels_bin, subjects, labels_raw


def subject_disjoint_split(
    subjects: np.ndarray,
    labels: np.ndarray,
    seed: int = 42,
    train_frac: float = 0.8,
    val_frac: float = 0.1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Reproduce training/train_cnn.py's 80/10/10 GroupShuffleSplit."""
    gss1 = GroupShuffleSplit(n_splits=1, train_size=train_frac, random_state=seed)
    trainval_idx, test_idx = next(gss1.split(subjects, labels, groups=subjects))

    rem_subjects = subjects[trainval_idx]
    rem_labels = labels[trainval_idx]
    val_frac_of_rem = val_frac / (train_frac + val_frac)
    gss2 = GroupShuffleSplit(n_splits=1, train_size=1.0 - val_frac_of_rem, random_state=seed)
    train_sub_idx, val_sub_idx = next(gss2.split(rem_subjects, rem_labels, groups=rem_subjects))

    train_idx = trainval_idx[train_sub_idx]
    val_idx = trainval_idx[val_sub_idx]

    assert not (set(subjects[train_idx]) & set(subjects[val_idx]))
    assert not (set(subjects[train_idx]) & set(subjects[test_idx]))
    assert not (set(subjects[val_idx]) & set(subjects[test_idx]))
    return train_idx, val_idx, test_idx


def probe_october_split_reproducibility(
    subjects: np.ndarray,
    labels: np.ndarray,
    seed: int = 42,
) -> dict[str, Any]:
    """Check whether October Colab's (31714 / 3005 / 3707) split reproduces from seed 42."""
    candidates: list[dict[str, Any]] = []

    # Candidate 1: train_cnn.py exact split (train_size=0.8 -> test_size=0.2; wait: 80/10/10 bug!)
    tr1, va1, te1 = subject_disjoint_split(
        subjects, labels, seed=seed, train_frac=0.8, val_frac=0.1
    )
    candidates.append(
        {
            "name": "train_cnn_py_default_seed42",
            "train": int(len(tr1)),
            "val": int(len(va1)),
            "test": int(len(te1)),
            "matches_october_31714_3005_3707": (
                len(tr1) == OCT_ARCHIVED_TRAIN_COUNT
                and len(va1) == OCT_ARCHIVED_VAL_COUNT
                and len(te1) == OCT_ARCHIVED_TEST_COUNT
            ),
        }
    )

    # Candidate 2: Two-stage 90/10 then 80/10 (test_size=0.10, then val_size=0.10/0.90)
    gss_a = GroupShuffleSplit(n_splits=1, test_size=0.10, random_state=seed)
    tv2, te2 = next(gss_a.split(subjects, labels, groups=subjects))
    gss_b = GroupShuffleSplit(n_splits=1, test_size=0.10 / 0.90, random_state=seed)
    tr2_sub, va2_sub = next(gss_b.split(subjects[tv2], labels[tv2], groups=subjects[tv2]))
    tr2, va2 = tv2[tr2_sub], tv2[va2_sub]
    candidates.append(
        {
            "name": "two_stage_test10_val10_seed42",
            "train": int(len(tr2)),
            "val": int(len(va2)),
            "test": int(len(te2)),
            "matches_october_31714_3005_3707": (
                len(tr2) == OCT_ARCHIVED_TRAIN_COUNT
                and len(va2) == OCT_ARCHIVED_VAL_COUNT
                and len(te2) == OCT_ARCHIVED_TEST_COUNT
            ),
        }
    )

    # Candidate 3: Two-stage test_size=0.10 then test_size=0.10 of remainder
    gss_c = GroupShuffleSplit(n_splits=1, test_size=0.10, random_state=seed)
    tr3_sub, va3_sub = next(gss_c.split(subjects[tv2], labels[tv2], groups=subjects[tv2]))
    tr3, va3 = tv2[tr3_sub], tv2[va3_sub]
    candidates.append(
        {
            "name": "two_stage_test10_rem10_seed42",
            "train": int(len(tr3)),
            "val": int(len(va3)),
            "test": int(len(te2)),
            "matches_october_31714_3005_3707": (
                len(tr3) == OCT_ARCHIVED_TRAIN_COUNT
                and len(va3) == OCT_ARCHIVED_VAL_COUNT
                and len(te2) == OCT_ARCHIVED_TEST_COUNT
            ),
        }
    )

    matched = next((c for c in candidates if c["matches_october_31714_3005_3707"]), None)
    return {
        "archived_counts": {
            "train": OCT_ARCHIVED_TRAIN_COUNT,
            "val": OCT_ARCHIVED_VAL_COUNT,
            "test": OCT_ARCHIVED_TEST_COUNT,
        },
        "reproduced_exact_october_split": matched is not None,
        "matched_candidate": matched["name"] if matched else None,
        "probed_candidates": candidates,
        "selected_split_indices": (
            (tr2, va2, te2)
            if matched and matched["name"] == "two_stage_test10_val10_seed42"
            else (tr3, va3, te2)
            if matched and matched["name"] == "two_stage_test10_rem10_seed42"
            else (tr1, va1, te1)
        ),
    }


def select_validation_thresholds(
    y_val: np.ndarray,
    val_probs: np.ndarray,
    target_sensitivity: float = 0.90,
) -> dict[str, float]:
    """Select Youden's J and safety-constrained thresholds on validation split only."""
    fpr, tpr, thresholds = roc_curve(y_val, val_probs)
    j_idx = int(np.argmax(tpr - fpr))
    youden_t = float(np.clip(thresholds[j_idx], 0.10, 0.90))

    valid_idx = np.where(tpr >= target_sensitivity)[0]
    if len(valid_idx) > 0:
        best_sub = int(np.argmin(fpr[valid_idx]))
        safety_t = float(np.clip(thresholds[valid_idx[best_sub]], 0.10, 0.90))
    else:
        safety_t = youden_t

    return {
        "default": 0.50,
        "youden_val": round(youden_t, 4),
        "safety_val_sens90": round(safety_t, 4),
    }


def compute_binary_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
) -> dict[str, float | int]:
    """Compute binary classification metrics at a given threshold."""
    y_pred = (y_prob >= threshold).astype(np.int32)
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))

    sens = tp / (tp + fn) if (tp + fn) > 0 else float("nan")
    spec = tn / (tn + fp) if (tn + fp) > 0 else float("nan")
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    f1 = float(f1_score(y_true, y_pred, zero_division=0))
    auc = float(roc_auc_score(y_true, y_prob)) if len(np.unique(y_true)) == 2 else float("nan")

    return {
        "threshold": round(float(threshold), 4),
        "sensitivity": round(float(sens), 4),
        "specificity": round(float(spec), 4),
        "precision": round(float(prec), 4),
        "f1": round(float(f1), 4),
        "auc_roc": round(float(auc), 4),
        "tp": tp,
        "fn": fn,
        "tn": tn,
        "fp": fp,
    }


def subject_clustered_bootstrap_ci(
    y_true: np.ndarray,
    prob_fp32: np.ndarray,
    prob_int8: np.ndarray,
    subjects: np.ndarray,
    threshold_fp32: float,
    threshold_int8: float,
    *,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, dict[str, float]]:
    """Compute subject-clustered bootstrap 95% CIs for FP32, INT8, and paired deltas."""
    rng = np.random.default_rng(seed)
    unique_subjects = np.unique(subjects)
    subj_to_idx = {s: np.where(subjects == s)[0] for s in unique_subjects}

    records: dict[str, list[float]] = {
        "fp32_sensitivity": [],
        "fp32_specificity": [],
        "fp32_f1": [],
        "fp32_auc_roc": [],
        "int8_sensitivity": [],
        "int8_specificity": [],
        "int8_f1": [],
        "int8_auc_roc": [],
        "delta_sensitivity": [],
        "delta_specificity": [],
        "delta_f1": [],
        "delta_auc_roc": [],
    }

    for _ in range(n_boot):
        sampled_subjects = rng.choice(unique_subjects, size=len(unique_subjects), replace=True)
        idx = np.concatenate([subj_to_idx[s] for s in sampled_subjects])
        yt = y_true[idx]
        if len(np.unique(yt)) < 2:
            continue
        p32 = prob_fp32[idx]
        p8 = prob_int8[idx]

        m32 = compute_binary_metrics(yt, p32, threshold_fp32)
        m8 = compute_binary_metrics(yt, p8, threshold_int8)

        for key in ("sensitivity", "specificity", "f1", "auc_roc"):
            v32 = float(m32[key])
            v8 = float(m8[key])
            records[f"fp32_{key}"].append(v32)
            records[f"int8_{key}"].append(v8)
            records[f"delta_{key}"].append(v8 - v32)

    out: dict[str, dict[str, float]] = {}
    for k, vals in records.items():
        if not vals:
            out[k] = {"ci_low": float("nan"), "ci_high": float("nan"), "n_valid_boot": 0}
        else:
            arr = np.asarray(vals, dtype=np.float64)
            out[k] = {
                "ci_low": round(float(np.percentile(arr, 2.5)), 4),
                "ci_high": round(float(np.percentile(arr, 97.5)), 4),
                "n_valid_boot": len(vals),
            }
    return out


def compute_per_activity_confusion(
    labels_raw: np.ndarray,
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
) -> dict[str, dict[str, Any]]:
    """Compute per-activity (F01..F15, D01..D19) confusion counts and recall/specificity."""
    y_pred = (y_prob >= threshold).astype(np.int32)
    out: dict[str, dict[str, Any]] = {}
    for code in sorted({str(c) for c in labels_raw}):
        mask = labels_raw == code
        yt = y_true[mask]
        yp = y_pred[mask]
        n = int(mask.sum())
        if code.startswith("F"):
            tp = int(np.sum((yt == 1) & (yp == 1)))
            fn = int(np.sum((yt == 1) & (yp == 0)))
            out[code] = {
                "type": "FALL",
                "n": n,
                "tp": tp,
                "fn": fn,
                "sensitivity": round(tp / n, 4) if n > 0 else 0.0,
            }
        else:
            tn = int(np.sum((yt == 0) & (yp == 0)))
            fp = int(np.sum((yt == 0) & (yp == 1)))
            out[code] = {
                "type": "ADL",
                "n": n,
                "tn": tn,
                "fp": fp,
                "specificity": round(tn / n, 4) if n > 0 else 0.0,
            }
    return out


def predict_tflite_int8(
    tflite_path: Path, windows: np.ndarray
) -> tuple[np.ndarray, dict[str, Any]]:
    """Run full-integer INT8 TFLite inference on a batch of float32 windows."""
    import tensorflow as tf

    interpreter = tf.lite.Interpreter(model_path=str(tflite_path))
    interpreter.allocate_tensors()
    in_det = interpreter.get_input_details()[0]
    out_det = interpreter.get_output_details()[0]

    in_scale, in_zp = in_det["quantization"]
    out_scale, out_zp = out_det["quantization"]
    in_dtype = in_det["dtype"]

    probs = np.empty(len(windows), dtype=np.float32)
    for i in range(len(windows)):
        x = windows[i : i + 1]
        if in_dtype == np.int8:
            x_q = np.clip(np.round(x / in_scale + in_zp), -128, 127).astype(np.int8)
        elif in_dtype == np.uint8:
            x_q = np.clip(np.round(x / in_scale + in_zp), 0, 255).astype(np.uint8)
        else:
            x_q = x.astype(np.float32)
        interpreter.set_tensor(in_det["index"], x_q)
        interpreter.invoke()
        out_raw = interpreter.get_tensor(out_det["index"])[0]
        if out_det["dtype"] in (np.int8, np.uint8):
            out_f = (out_raw.astype(np.float32) - out_zp) * out_scale
        else:
            out_f = out_raw.astype(np.float32)
        probs[i] = float(out_f[1])

    tensor_info = {
        "input_shape": [int(d) for d in in_det["shape"]],
        "input_dtype": str(in_det["dtype"]),
        "input_scale": float(in_scale),
        "input_zero_point": int(in_zp),
        "output_shape": [int(d) for d in out_det["shape"]],
        "output_dtype": str(out_det["dtype"]),
        "output_scale": float(out_scale),
        "output_zero_point": int(out_zp),
    }
    return probs, tensor_info


def run_provenance_audit(
    data_dir: Path,
    keras_path: Path,
    tflite_path: Path,
    header_path: Path,
    out_path: Path,
    *,
    seed: int = 42,
    n_boot: int = 1000,
) -> dict[str, Any]:
    """Execute full FP32 vs INT8 provenance audit and write JSON manifest."""
    import tensorflow as tf

    from training.train_cnn import AsymmetricFocalLoss

    parity = verify_tflite_header_parity(tflite_path, header_path)
    keras_sha = sha256_file(keras_path)

    windows, labels_bin, subjects, labels_raw = load_sisfall_processed(data_dir)
    split_probe = probe_october_split_reproducibility(subjects, labels_bin, seed=seed)
    train_idx, val_idx, test_idx = split_probe.pop("selected_split_indices")

    X_val, y_val = windows[val_idx], labels_bin[val_idx]
    X_test, y_test = windows[test_idx], labels_bin[test_idx]
    test_subjects = subjects[test_idx]
    test_labels_raw = labels_raw[test_idx]

    model = tf.keras.models.load_model(
        keras_path,
        custom_objects={"AsymmetricFocalLoss": AsymmetricFocalLoss},
    )
    val_prob_fp32 = model.predict(X_val, batch_size=256, verbose=0)[:, 1].astype(np.float32)
    test_prob_fp32 = model.predict(X_test, batch_size=256, verbose=0)[:, 1].astype(np.float32)

    val_prob_int8, tensor_info = predict_tflite_int8(tflite_path, X_val)
    test_prob_int8, _ = predict_tflite_int8(tflite_path, X_test)

    val_thresh_fp32 = select_validation_thresholds(y_val, val_prob_fp32, target_sensitivity=0.90)
    val_thresh_int8 = select_validation_thresholds(y_val, val_prob_int8, target_sensitivity=0.90)

    # Evaluate paired operating points
    operating_points = {
        "default_0.50": (0.50, 0.50),
        "youden_val": (val_thresh_fp32["youden_val"], val_thresh_int8["youden_val"]),
        "safety_val_sens90": (
            val_thresh_fp32["safety_val_sens90"],
            val_thresh_int8["safety_val_sens90"],
        ),
        "archived_config_0.4065": (OCT_ARCHIVED_THRESH_CONFIG, OCT_ARCHIVED_THRESH_CONFIG),
        "archived_colab_0.4236": (OCT_ARCHIVED_THRESH_COLAB, OCT_ARCHIVED_THRESH_COLAB),
    }

    paired_metrics: dict[str, Any] = {}
    for op_name, (t32, t8) in operating_points.items():
        m32 = compute_binary_metrics(y_test, test_prob_fp32, t32)
        m8 = compute_binary_metrics(y_test, test_prob_int8, t8)
        paired_metrics[op_name] = {
            "fp32": m32,
            "int8": m8,
            "delta_int8_minus_fp32": {
                k: round(float(m8[k]) - float(m32[k]), 4)
                for k in ("sensitivity", "specificity", "precision", "f1", "auc_roc")
            },
        }

    # Subject-clustered bootstrap 95% CIs at default and validation-tuned safety thresholds
    bootstrap_ci = {
        "default_0.50": subject_clustered_bootstrap_ci(
            y_test,
            test_prob_fp32,
            test_prob_int8,
            test_subjects,
            0.50,
            0.50,
            n_boot=n_boot,
            seed=seed,
        ),
        "safety_val_sens90": subject_clustered_bootstrap_ci(
            y_test,
            test_prob_fp32,
            test_prob_int8,
            test_subjects,
            val_thresh_fp32["safety_val_sens90"],
            val_thresh_int8["safety_val_sens90"],
            n_boot=n_boot,
            seed=seed,
        ),
    }

    # Per-activity confusion at validation-tuned safety threshold
    per_activity = {
        "operating_point": "safety_val_sens90",
        "fp32_threshold": val_thresh_fp32["safety_val_sens90"],
        "int8_threshold": val_thresh_int8["safety_val_sens90"],
        "fp32": compute_per_activity_confusion(
            test_labels_raw, y_test, test_prob_fp32, val_thresh_fp32["safety_val_sens90"]
        ),
        "int8": compute_per_activity_confusion(
            test_labels_raw, y_test, test_prob_int8, val_thresh_int8["safety_val_sens90"]
        ),
    }

    # Note on 0.4236 vs 0.4065 provenance
    if split_probe["reproduced_exact_october_split"]:
        threshold_note = (
            "The 31714/3005/3707 split reproduced from seed 42; validation thresholds from this "
            "run can be compared directly against archived 0.4236 (colab excerpt) and 0.4065 (model_config.json)."
        )
    else:
        threshold_note = (
            "The archived October 31714/3005/3707 split did NOT reproduce from seed 42 under "
            "probed GroupShuffleSplit configurations. This manifest therefore reports a clean, "
            "leakage-free subject-disjoint evaluation without claiming to settle the historical "
            "0.4236 vs 0.4065 discrepancy."
        )

    manifest: dict[str, Any] = {
        "evidence_tier": "locally checked (offline waist SisFall benchmark; not wrist wearable or clinical)",
        "domain_caveat": "Evaluated on waist-mounted SisFall ADXL345/ITG3200 raw counts; wrist-to-waist transfer is unverified.",
        "compute_cost": "0 Colab CUs (local CPU execution)",
        "seed": seed,
        "artifacts": {
            "keras_model": {
                "path": str(keras_path),
                "bytes": keras_path.stat().st_size,
                "sha256": keras_sha,
            },
            "tflite_int8_model": parity,
            "tflite_tensor_quantization": tensor_info,
        },
        "split_reproducibility": split_probe,
        "threshold_provenance_note": threshold_note,
        "splits": {
            "train": {
                "windows": int(len(train_idx)),
                "subjects": sorted({str(s) for s in subjects[train_idx]}),
            },
            "val": {
                "windows": int(len(val_idx)),
                "fall_windows": int(y_val.sum()),
                "adl_windows": int((1 - y_val).sum()),
                "subjects": sorted({str(s) for s in subjects[val_idx]}),
            },
            "test": {
                "windows": int(len(test_idx)),
                "fall_windows": int(y_test.sum()),
                "adl_windows": int((1 - y_test).sum()),
                "subjects": sorted({str(s) for s in test_subjects}),
            },
        },
        "validation_thresholds": {
            "fp32": val_thresh_fp32,
            "int8": val_thresh_int8,
        },
        "paired_metrics": paired_metrics,
        "subject_clustered_bootstrap_95ci": bootstrap_ci,
        "per_activity_confusion": per_activity,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", type=Path, default=Path("data/processed_sisfall"))
    ap.add_argument(
        "--keras-model",
        type=Path,
        default=Path("data/processed_sisfall/model/spark_cnn_upgraded.keras"),
    )
    ap.add_argument(
        "--tflite-model",
        type=Path,
        default=Path("data/processed_sisfall/model/spark_cnn_int8_upgraded.tflite"),
    )
    ap.add_argument(
        "--header",
        type=Path,
        default=Path("firmware/main/models/spark_cnn_int8.h"),
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=Path("docs/SPARK_Final_Defense/evidence/october_provenance_manifest.json"),
    )
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n-boot", type=int, default=1000)
    args = ap.parse_args()

    manifest = run_provenance_audit(
        data_dir=args.data,
        keras_path=args.keras_model,
        tflite_path=args.tflite_model,
        header_path=args.header,
        out_path=args.out,
        seed=args.seed,
        n_boot=args.n_boot,
    )
    print(f"[OK] Wrote {args.out}")
    print(
        f"  Header parity: {manifest['artifacts']['tflite_int8_model']['exact_byte_parity']} "
        f"({manifest['artifacts']['tflite_int8_model']['tflite_bytes']} B)"
    )
    print(
        f"  Reproduced October 31714/3005/3707 split: "
        f"{manifest['split_reproducibility']['reproduced_exact_october_split']}"
    )
    op = manifest["paired_metrics"]["safety_val_sens90"]
    print(
        f"  Safety-tuned (val): FP32 sens={op['fp32']['sensitivity']} spec={op['fp32']['specificity']} "
        f"| INT8 sens={op['int8']['sensitivity']} spec={op['int8']['specificity']}"
    )


if __name__ == "__main__":
    main()
