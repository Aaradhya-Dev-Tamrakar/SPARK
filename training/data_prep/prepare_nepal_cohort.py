"""prepare_nepal_cohort.py -- Window segmentation and preprocessing for Nepal cohort data.

Loads raw CSV files from data/nepal_cohort/, decimates 200 Hz recordings to 100 Hz with
anti-aliasing per docs/SENSOR_SCALING_CONTRACT.md, slices them into 200x6 (2.0 s @ 100 Hz)
windows, writes prep_manifest.json, and exports numpy arrays for transfer learning and validation.
"""

import argparse
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

from training.sensor_contract import (
    MPU6050_NATIVE_HZ,
    TARGET_HZ,
    WINDOW_SAMPLES,
    build_prep_manifest,
    decimate_200_to_100,
)


def load_and_slice_trial(
    csv_path: str,
    window_size: int = WINDOW_SAMPLES,
    fall_stride: int = 100,
    adl_stride: int = 200,
    source_hz: float = MPU6050_NATIVE_HZ,
    target_hz: float = TARGET_HZ,
    decimation_method: str = "antialias",
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Loads a single CSV trial file, decimates 200 Hz -> 100 Hz, and extracts 200x6 windows.

    Returns: (windows, labels, subjects, activities)
    """
    fname = os.path.basename(csv_path).replace(".csv", "")
    parts = fname.split("_")
    if len(parts) < 3:
        return (
            np.empty((0, window_size, 6)),
            np.empty((0,)),
            np.empty((0,), dtype=object),
            np.empty((0,), dtype=object),
        )

    act_code, subject_id, _ = parts[0], parts[1], parts[2]
    is_fall = 1 if act_code.startswith("F") else 0
    stride = fall_stride if is_fall else adl_stride

    try:
        df = pd.read_csv(csv_path)
        # Expected columns: Ax, Ay, Az, Gx, Gy, Gz
        req_cols = ["Ax", "Ay", "Az", "Gx", "Gy", "Gz"]
        if not all(col in df.columns for col in req_cols):
            # Fallback if unlabelled: take first 6 numeric columns
            data = df.iloc[:, :6].to_numpy(dtype=np.float32)
        else:
            data = df[req_cols].to_numpy(dtype=np.float32)
    except Exception as e:
        print(f"[WARN] Failed to read {csv_path}: {e}")
        return (
            np.empty((0, window_size, 6)),
            np.empty((0,)),
            np.empty((0,), dtype=object),
            np.empty((0,), dtype=object),
        )

    if source_hz == 200.0 and target_hz == 100.0:
        data = decimate_200_to_100(data, method=decimation_method, dtype=np.float32)
    elif source_hz != target_hz:
        raise ValueError(
            f"Unsupported resampling pair source_hz={source_hz} -> target_hz={target_hz}; "
            "supported pairs are (200 -> 100) or identical rates."
        )

    num_samples = len(data)
    if num_samples < window_size:
        # Pad with edge values if slightly short
        pad_len = window_size - num_samples
        data = np.pad(data, ((0, pad_len), (0, 0)), mode="edge")
        num_samples = window_size

    windows = []
    for start in range(0, num_samples - window_size + 1, stride):
        end = start + window_size
        windows.append(data[start:end, :])

    if not windows:
        return (
            np.empty((0, window_size, 6)),
            np.empty((0,)),
            np.empty((0,), dtype=object),
            np.empty((0,), dtype=object),
        )

    win_arr = np.array(windows, dtype=np.float32)
    n_win = len(windows)
    lbl_arr = np.full((n_win,), is_fall, dtype=np.int32)
    sbj_arr = np.full((n_win,), subject_id, dtype=object)
    act_arr = np.full((n_win,), act_code, dtype=object)

    return win_arr, lbl_arr, sbj_arr, act_arr


def process_cohort_dataset(
    raw_dir: str,
    out_dir: str,
    window_size: int = WINDOW_SAMPLES,
    source_hz: float = MPU6050_NATIVE_HZ,
    target_hz: float = TARGET_HZ,
    decimation_method: str = "antialias",
    units: str = "physical_g_dps",
) -> dict[str, object]:
    """Processes all raw trials in raw_dir and saves processed numpy arrays and prep_manifest.json."""
    os.makedirs(out_dir, exist_ok=True)
    pattern = os.path.join(raw_dir, "*.csv")
    csv_files = sorted(glob.glob(pattern))

    all_windows = []
    all_labels = []
    all_subjects = []
    all_activities = []
    files_processed = 0

    for fpath in csv_files:
        wins, lbls, sbjs, acts = load_and_slice_trial(
            fpath,
            window_size=window_size,
            source_hz=source_hz,
            target_hz=target_hz,
            decimation_method=decimation_method,
        )
        if len(wins) > 0:
            all_windows.append(wins)
            all_labels.append(lbls)
            all_subjects.append(sbjs)
            all_activities.append(acts)
            files_processed += 1

    if not all_windows:
        print(f"[INFO] No valid windows found in {raw_dir}.")
        return {"total_windows": 0, "fall_windows": 0, "adl_windows": 0}

    X = np.concatenate(all_windows, axis=0)
    y = np.concatenate(all_labels, axis=0)
    subjects = np.concatenate(all_subjects, axis=0)
    activities = np.concatenate(all_activities, axis=0)

    np.save(os.path.join(out_dir, "nepal_windows.npy"), X)
    np.save(os.path.join(out_dir, "nepal_labels.npy"), y)
    np.save(os.path.join(out_dir, "nepal_subjects.npy"), subjects)
    np.save(os.path.join(out_dir, "nepal_activities.npy"), activities)

    fall_count = int(np.sum(y == 1))
    adl_count = int(np.sum(y == 0))
    unique_subjects = int(len(np.unique(subjects)))

    manifest = build_prep_manifest(
        dataset_name="nepal_cohort",
        sensor_source="MPU6050",
        source_hz=source_hz,
        target_hz=target_hz,
        window_samples=window_size,
        decimation_method=decimation_method,
        units=units,
        total_windows=len(X),
        fall_windows=fall_count,
        adl_windows=adl_count,
        unique_subjects=unique_subjects,
        extra={
            "files_processed": files_processed,
            "fall_stride": 100,
            "adl_stride": 200,
        },
    )
    manifest_path = os.path.join(out_dir, "prep_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)

    print(
        f"[PREPARED COHORT] Total Windows: {len(X)} | Falls: {fall_count} | ADLs: {adl_count} "
        f"| Window: {window_size} @ {target_hz:.0f} Hz ({window_size / target_hz:.1f} s)"
    )
    print(f"[SAVED] Saved arrays and prep_manifest.json to: {out_dir}")

    return {
        "total_windows": len(X),
        "fall_windows": fall_count,
        "adl_windows": adl_count,
        "unique_subjects": unique_subjects,
        "window_duration_s": window_size / target_hz,
        "manifest_path": manifest_path,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SPARK Nepal Cohort Data Preprocessor")
    parser.add_argument(
        "--raw-dir", type=str, default="data/nepal_cohort", help="Directory with raw CSV files"
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default="data/processed_nepal",
        help="Output directory for npy arrays",
    )
    parser.add_argument(
        "--window-size",
        type=int,
        default=WINDOW_SAMPLES,
        help="Window length in target 100 Hz samples (default 200 = 2.0 s)",
    )
    parser.add_argument(
        "--source-hz",
        type=float,
        default=MPU6050_NATIVE_HZ,
        help="Source CSV sampling rate in Hz (default 200.0)",
    )
    parser.add_argument(
        "--target-hz",
        type=float,
        default=TARGET_HZ,
        help="Target classifier sampling rate in Hz (default 100.0)",
    )
    parser.add_argument(
        "--decimation-method",
        type=str,
        default="antialias",
        choices=["antialias", "legacy_interp"],
        help="Downsampling method for 200 Hz -> 100 Hz (default: antialias)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    print("=" * 70)
    print("SPARK Nepal Cohort Window Segmentation & Preprocessing")
    print(f"Input: {args.raw_dir} -> Output: {args.out_dir}")
    print("=" * 70)

    if not os.path.exists(args.raw_dir):
        print(f"[ERROR] Raw directory not found: {args.raw_dir}")
        return 1

    process_cohort_dataset(
        args.raw_dir,
        args.out_dir,
        window_size=args.window_size,
        source_hz=args.source_hz,
        target_hz=args.target_hz,
        decimation_method=args.decimation_method,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
