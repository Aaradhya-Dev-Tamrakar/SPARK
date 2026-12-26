#!/usr/bin/env python3
"""
evaluate_shap.py

Quantitative Gradient-x-Input Saliency & Faithfulness Evaluation Engine for SPARK.
Associated with GitHub Issues #12 and #10.

Note on terminology (per AGENTS.md evidence discipline):
    This script computes Input x Gradient saliency (linearized attribution),
    NOT exact Shapley values, and evaluates offline waist-mounted SisFall windows.

Capabilities:
    1. Channel-level feature attributions across Accelerometer (a_x, a_y, a_z)
       vs. Gyroscope (w_x, w_y, w_z).
    2. Fixed-index temporal phase attributions ([0,80), [80,140), [140,200)) AND
       peak-impact-aligned temporal saliency centered on t_peak = argmax(|a(t)|)
       in [-1.0 s, +1.0 s] (pre-impact [-1.0, -0.2), impact [-0.2, +0.4],
       post-impact (+0.4, +1.0]).
    3. Confusion-stratum attribution breakdown across TP, FP, FN, and TN test windows.
    4. Channel and temporal-segment occlusion faithfulness ablation (measuring mean
       delta P(fall) when occluding top-salient vs. bottom-salient channels or time bins).
    5. Publication-grade defense figures (PDF & PNG) and structured JSON metrics.

Usage:
    python -m training.evaluate_shap --data data/processed_sisfall \
        --model data/processed_sisfall/model/spark_cnn_upgraded.keras \
        --out-dir docs/SPARK_Final_Defense/Figures
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from sklearn.model_selection import GroupShuffleSplit

# Use non-interactive backend for headless execution
matplotlib.use("Agg")

logger = logging.getLogger("spark.shap_eval")

IMU_CHANNELS = ["a_x", "a_y", "a_z", "w_x", "w_y", "w_z"]
ACCEL_CHANNELS = ["a_x", "a_y", "a_z"]
GYRO_CHANNELS = ["w_x", "w_y", "w_z"]
SAMPLE_HZ = 100.0

# Calibrated 60-30-10 palette
COLOR_NAVY = "#1b365d"
COLOR_TEAL = "#0f766e"
COLOR_CRIMSON = "#991b1b"
COLOR_AMBER = "#b45309"
COLOR_SLATE = "#64748b"
COLOR_LIGHT_BG = "#f8fafc"
COLOR_BORDER = "#cbd5e1"


def configure_plot_style() -> None:
    """Set publication-grade font and layout parameters matching LaTeX Computer Modern."""
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.size": 10,
            "axes.labelsize": 11,
            "axes.titlesize": 12,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "legend.fontsize": 9,
            "figure.titlesize": 13,
            "figure.dpi": 300,
            "savefig.dpi": 300,
            "axes.grid": True,
            "grid.alpha": 0.4,
            "grid.linestyle": ":",
            "axes.edgecolor": COLOR_BORDER,
            "axes.linewidth": 0.8,
        }
    )


def load_dataset_and_split(
    data_dir: Path,
    seed: int = 42,
    train_frac: float = 0.8,
    val_frac: float = 0.1,
) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    list[dict[str, str]],
    tuple[np.ndarray, np.ndarray, np.ndarray],
]:
    """
    Load windows.npy, labels.npy, meta.csv and compute leakage-free GroupShuffleSplit.
    Returns:
        windows, labels_bin, subjects, meta_rows, (train_idx, val_idx, test_idx)
    """
    windows_path = data_dir / "windows.npy"
    labels_path = data_dir / "labels.npy"
    meta_path = data_dir / "meta.csv"

    if not windows_path.exists() or not labels_path.exists() or not meta_path.exists():
        raise FileNotFoundError(f"Missing required dataset files in {data_dir}")

    windows = np.load(windows_path)
    labels_raw = np.load(labels_path)

    with open(meta_path, encoding="utf-8") as f:
        meta_rows = list(csv.DictReader(f))

    subjects = np.array([r["subject"] for r in meta_rows])
    labels_bin = np.where(np.char.startswith(labels_raw, "F"), 1, 0).astype(np.int32)

    # 80 / 10 / 10 split grouped by subject
    gss1 = GroupShuffleSplit(n_splits=1, train_size=train_frac, random_state=seed)
    trainval_idx, test_idx = next(gss1.split(subjects, labels_bin, groups=subjects))

    rem_subjects = subjects[trainval_idx]
    rem_labels = labels_bin[trainval_idx]
    val_frac_rel = val_frac / (train_frac + val_frac) if (train_frac + val_frac) else 0
    gss2 = GroupShuffleSplit(n_splits=1, train_size=1.0 - val_frac_rel, random_state=seed)
    train_sub_idx, val_sub_idx = next(gss2.split(rem_subjects, rem_labels, groups=rem_subjects))

    train_idx = trainval_idx[train_sub_idx]
    val_idx = trainval_idx[val_sub_idx]

    # Verify zero subject leakage
    assert not (set(subjects[train_idx]) & set(subjects[test_idx])), "Subject leakage in test set"

    return windows, labels_bin, subjects, meta_rows, (train_idx, val_idx, test_idx)


def compute_gradient_saliency_batch(
    model: Any,
    windows_batch: np.ndarray,
) -> np.ndarray:
    """
    Compute Input x Gradient saliency on a batch of windows.
    Input: windows_batch of shape (N, 200, 6)
    Output: saliency of shape (N, 200, 6)
    """
    import tensorflow as tf

    tensor = tf.convert_to_tensor(windows_batch, dtype=tf.float32)
    with tf.GradientTape() as tape:
        tape.watch(tensor)
        preds = model(tensor, training=False)
        fall_scores = preds[:, 1]

    grads = tape.gradient(fall_scores, tensor)
    if grads is None:
        grads = tf.zeros_like(tensor)

    saliency = (grads * tensor).numpy()
    return saliency


def compute_peak_aligned_temporal_saliency(
    windows: np.ndarray,
    saliency: np.ndarray,
    *,
    sample_hz: float = SAMPLE_HZ,
    half_span_samples: int = 100,
) -> dict[str, Any]:
    """Align per-window |saliency| profiles to peak acceleration magnitude index t_peak.

    Relative time grid spans [-half_span_samples, +half_span_samples] (default [-1.0 s, +1.0 s]).
    Phases relative to t_peak:
      - pre_impact:   [-1.0 s, -0.2 s)
      - impact_core:  [-0.2 s, +0.4 s]
      - post_impact:  (+0.4 s, +1.0 s]
    """
    if len(windows) == 0:
        return {
            "n_windows": 0,
            "pre_impact_pct": 0.0,
            "impact_core_pct": 0.0,
            "post_impact_pct": 0.0,
            "mean_aligned_profile": [],
            "rel_time_s": [],
        }

    n_grid = 2 * half_span_samples + 1
    aligned_sum = np.zeros(n_grid, dtype=np.float64)
    aligned_cnt = np.zeros(n_grid, dtype=np.float64)

    pre_shares = []
    imp_shares = []
    post_shares = []

    pre_lo, pre_hi = -int(1.0 * sample_hz), -int(0.2 * sample_hz)
    imp_hi = int(0.4 * sample_hz)
    post_hi = int(1.0 * sample_hz)

    for i in range(len(windows)):
        acc = windows[i, :, :3].astype(np.float64)
        mag = np.sqrt(np.sum(acc * acc, axis=1))
        t_peak = int(np.argmax(mag))

        sal_t = np.sum(np.abs(saliency[i]), axis=1).astype(np.float64)
        total_sal = float(np.sum(sal_t)) + 1e-12
        sal_norm = sal_t / total_sal

        t_len = len(sal_norm)
        rel_offsets = np.arange(t_len) - t_peak

        # Accumulate into aligned grid [-half_span, +half_span]
        valid = (rel_offsets >= -half_span_samples) & (rel_offsets <= half_span_samples)
        grid_idx = rel_offsets[valid] + half_span_samples
        aligned_sum[grid_idx] += sal_norm[valid]
        aligned_cnt[grid_idx] += 1.0

        pre_m = (rel_offsets >= pre_lo) & (rel_offsets < pre_hi)
        imp_m = (rel_offsets >= pre_hi) & (rel_offsets <= imp_hi)
        post_m = (rel_offsets > imp_hi) & (rel_offsets <= post_hi)

        p_val = float(np.sum(sal_norm[pre_m]))
        i_val = float(np.sum(sal_norm[imp_m]))
        po_val = float(np.sum(sal_norm[post_m]))
        denom = p_val + i_val + po_val + 1e-12
        pre_shares.append(p_val / denom)
        imp_shares.append(i_val / denom)
        post_shares.append(po_val / denom)

    mean_profile = np.divide(
        aligned_sum, np.maximum(aligned_cnt, 1.0), out=np.zeros_like(aligned_sum)
    )
    rel_time_s = (np.arange(n_grid) - half_span_samples) / sample_hz

    return {
        "n_windows": int(len(windows)),
        "pre_impact_pct": round(float(np.mean(pre_shares) * 100.0), 2),
        "impact_core_pct": round(float(np.mean(imp_shares) * 100.0), 2),
        "post_impact_pct": round(float(np.mean(post_shares) * 100.0), 2),
        "phase_bounds_s": {
            "pre_impact": [-1.0, -0.2],
            "impact_core": [-0.2, 0.4],
            "post_impact": [0.4, 1.0],
        },
        "rel_time_s": [round(float(x), 3) for x in rel_time_s],
        "mean_aligned_profile": [round(float(x), 6) for x in mean_profile],
    }


def compute_channel_summary(saliency: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return mean and std normalized channel attribution across (N, T, 6) saliency."""
    if len(saliency) == 0:
        return np.zeros(6, dtype=np.float64), np.zeros(6, dtype=np.float64)
    ch_abs = np.sum(np.abs(saliency), axis=1)
    ch_norm = ch_abs / (np.sum(ch_abs, axis=1, keepdims=True) + 1e-8)
    return np.mean(ch_norm, axis=0), np.std(ch_norm, axis=0)


def compute_occlusion_faithfulness(
    predict_prob_fn: Any,
    windows: np.ndarray,
    saliency: np.ndarray,
    *,
    top_frac: float = 0.20,
) -> dict[str, Any]:
    """Measure faithfulness via channel occlusion and temporal-segment occlusion ablation.

    Args:
        predict_prob_fn: Callable mapping (N, T, 6) -> (N,) fall probability P(fall).
        windows: Input windows (N, T, 6) (typically True Positive falls).
        saliency: Corresponding Input x Gradient saliency (N, T, 6).
        top_frac: Fraction of time steps occluded in top-k vs bottom-k temporal ablation.

    Returns:
        Dictionary of baseline mean P(fall), per-channel occlusion drops, top-2 vs bottom-2
        channel occlusion drops, and top-20% vs bottom-20% temporal-segment occlusion drops.
    """
    if len(windows) == 0:
        return {"n_windows": 0}

    base_probs = np.asarray(predict_prob_fn(windows), dtype=np.float64)
    mean_base = float(np.mean(base_probs))

    # 1. Single-channel zero occlusion
    per_channel_drop: dict[str, float] = {}
    for ch_idx, ch_name in enumerate(IMU_CHANNELS):
        occ = windows.copy()
        occ[:, :, ch_idx] = 0.0
        occ_probs = np.asarray(predict_prob_fn(occ), dtype=np.float64)
        per_channel_drop[ch_name] = round(float(np.mean(base_probs - occ_probs)), 4)

    # 2. Per-window Top-2 vs Bottom-2 salient channel occlusion
    ch_abs = np.sum(np.abs(saliency), axis=1)  # (N, 6)
    occ_top2 = windows.copy()
    occ_bot2 = windows.copy()
    for i in range(len(windows)):
        order = np.argsort(ch_abs[i])  # ascending
        occ_bot2[i, :, order[:2]] = 0.0
        occ_top2[i, :, order[-2:]] = 0.0

    drop_top2_ch = float(
        np.mean(base_probs - np.asarray(predict_prob_fn(occ_top2), dtype=np.float64))
    )
    drop_bot2_ch = float(
        np.mean(base_probs - np.asarray(predict_prob_fn(occ_bot2), dtype=np.float64))
    )

    # 3. Per-window Top-k% vs Bottom-k% temporal-segment occlusion
    t_len = windows.shape[1]
    k_steps = max(1, int(round(t_len * top_frac)))
    sal_t = np.sum(np.abs(saliency), axis=2)  # (N, T)
    occ_top_t = windows.copy()
    occ_bot_t = windows.copy()
    for i in range(len(windows)):
        t_order = np.argsort(sal_t[i])
        occ_bot_t[i, t_order[:k_steps], :] = 0.0
        occ_top_t[i, t_order[-k_steps:], :] = 0.0

    drop_top_t = float(
        np.mean(base_probs - np.asarray(predict_prob_fn(occ_top_t), dtype=np.float64))
    )
    drop_bot_t = float(
        np.mean(base_probs - np.asarray(predict_prob_fn(occ_bot_t), dtype=np.float64))
    )

    return {
        "n_windows": int(len(windows)),
        "baseline_mean_p_fall": round(mean_base, 4),
        "per_channel_occlusion_delta_p": per_channel_drop,
        "top2_salient_channels_delta_p": round(drop_top2_ch, 4),
        "bottom2_salient_channels_delta_p": round(drop_bot2_ch, 4),
        "channel_faithfulness_gap": round(drop_top2_ch - drop_bot2_ch, 4),
        "temporal_occluded_fraction": top_frac,
        "top_salient_temporal_delta_p": round(drop_top_t, 4),
        "bottom_salient_temporal_delta_p": round(drop_bot_t, 4),
        "temporal_faithfulness_gap": round(drop_top_t - drop_bot_t, 4),
    }


def _load_keras_model(model_path: Path) -> Any:
    """Load a SPARK Keras model, supporting custom AsymmetricFocalLoss."""
    import tensorflow as tf

    from training.train_cnn import AsymmetricFocalLoss

    return tf.keras.models.load_model(
        model_path,
        custom_objects={"AsymmetricFocalLoss": AsymmetricFocalLoss},
    )


def evaluate_held_out_shap(
    data_dir: str | Path,
    model_path: str | Path,
    out_dir: str | Path,
    n_samples: int = 300,
    seed: int = 42,
    threshold: float = 0.50,
) -> dict[str, Any]:
    """
    Execute full saliency, TP/FP/FN stratification, peak-aligned temporal analysis,
    and occlusion faithfulness ablation on held-out test windows.
    """
    data_dir = Path(data_dir)
    model_path = Path(model_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    configure_plot_style()

    print(f"[*] Loading dataset from {data_dir}...")
    windows, labels_bin, subjects, meta_rows, (train_idx, val_idx, test_idx) = (
        load_dataset_and_split(data_dir, seed=seed)
    )

    test_windows = windows[test_idx]
    test_labels = labels_bin[test_idx]
    test_meta = [meta_rows[i] for i in test_idx]

    print(f"[*] Loading model from {model_path}...")
    model = _load_keras_model(model_path)

    def predict_prob(batch: np.ndarray) -> np.ndarray:
        return model.predict(batch, batch_size=256, verbose=0)[:, 1].astype(np.float32)

    test_probs = predict_prob(test_windows)
    test_preds = (test_probs >= threshold).astype(np.int32)

    # Stratify test windows into TP, FP, FN, TN
    strata_indices = {
        "TP": np.where((test_labels == 1) & (test_preds == 1))[0],
        "FP": np.where((test_labels == 0) & (test_preds == 1))[0],
        "FN": np.where((test_labels == 1) & (test_preds == 0))[0],
        "TN": np.where((test_labels == 0) & (test_preds == 0))[0],
    }

    rng = np.random.default_rng(seed)
    fall_indices = np.where(test_labels == 1)[0]
    adl_indices = np.where(test_labels == 0)[0]

    # Primary fall batch (use TP falls if available, else all test falls)
    primary_pool = strata_indices["TP"] if len(strata_indices["TP"]) > 0 else fall_indices
    sampled_fall_idx = rng.choice(
        primary_pool, size=min(n_samples, len(primary_pool)), replace=False
    )
    fall_batch = test_windows[sampled_fall_idx]
    fall_saliency = compute_gradient_saliency_batch(model, fall_batch)

    mean_ch_attr, std_ch_attr = compute_channel_summary(fall_saliency)
    channel_metrics = {
        ch: {"mean": float(mean_ch_attr[i]), "std": float(std_ch_attr[i])}
        for i, ch in enumerate(IMU_CHANNELS)
    }
    accel_share = float(np.sum(mean_ch_attr[0:3]))
    gyro_share = float(np.sum(mean_ch_attr[3:6]))

    # Fixed-index temporal phases (kept for backward compatibility)
    temp_pre = np.sum(np.abs(fall_saliency[:, 0:80, :]), axis=(1, 2))
    temp_impact = np.sum(np.abs(fall_saliency[:, 80:140, :]), axis=(1, 2))
    temp_post = np.sum(np.abs(fall_saliency[:, 140:200, :]), axis=(1, 2))
    temp_total = temp_pre + temp_impact + temp_post + 1e-8
    mean_temp_shares = np.mean(
        np.column_stack([temp_pre / temp_total, temp_impact / temp_total, temp_post / temp_total]),
        axis=0,
    )
    temporal_metrics = {
        "pre_impact_pct": float(mean_temp_shares[0] * 100),
        "impact_shock_pct": float(mean_temp_shares[1] * 100),
        "post_impact_pct": float(mean_temp_shares[2] * 100),
    }

    # Peak-impact-aligned temporal saliency
    peak_aligned = compute_peak_aligned_temporal_saliency(fall_batch, fall_saliency)

    # TP / FP / FN / TN stratified saliency summary
    stratified_summary: dict[str, Any] = {}
    for stratum_name, s_idx in strata_indices.items():
        if len(s_idx) == 0:
            stratified_summary[stratum_name] = {"count_total": 0, "count_evaluated": 0}
            continue
        sel = rng.choice(s_idx, size=min(n_samples, len(s_idx)), replace=False)
        s_win = test_windows[sel]
        s_sal = compute_gradient_saliency_batch(model, s_win)
        s_mean, _ = compute_channel_summary(s_sal)
        s_peak = compute_peak_aligned_temporal_saliency(s_win, s_sal)
        stratified_summary[stratum_name] = {
            "count_total": int(len(s_idx)),
            "count_evaluated": int(len(sel)),
            "mean_p_fall": round(float(np.mean(test_probs[sel])), 4),
            "accelerometer_share_pct": round(float(np.sum(s_mean[:3]) * 100.0), 2),
            "gyroscope_share_pct": round(float(np.sum(s_mean[3:]) * 100.0), 2),
            "channel_mean": {ch: round(float(s_mean[i]), 4) for i, ch in enumerate(IMU_CHANNELS)},
            "peak_aligned_impact_core_pct": s_peak["impact_core_pct"],
            "peak_aligned_pre_impact_pct": s_peak["pre_impact_pct"],
            "peak_aligned_post_impact_pct": s_peak["post_impact_pct"],
        }

    # Occlusion faithfulness ablation on sampled TP fall windows
    faithfulness = compute_occlusion_faithfulness(predict_prob, fall_batch, fall_saliency)

    # Comparative ADL analysis using verified SisFall Readme.txt codes
    target_adls = {
        "D08": "D08 (Quick Sit)",
        "D11": "D11 (Chair Collapse)",
        "D18": "D18 (Stumble)",
        "D19": "D19 (Gentle Jump)",
    }
    adl_comparisons: dict[str, dict[str, float]] = {}
    for adl_code in target_adls:
        matching = [idx for idx in adl_indices if test_meta[idx].get("activity_code") == adl_code]
        if matching:
            sel_idx = np.array(matching[: min(50, len(matching))])
            adl_batch = test_windows[sel_idx]
            adl_sal = compute_gradient_saliency_batch(model, adl_batch)
            adl_mean, _ = compute_channel_summary(adl_sal)
            adl_comparisons[adl_code] = {
                ch: float(adl_mean[i]) for i, ch in enumerate(IMU_CHANNELS)
            }

    # --- Figure 1: Channel Attribution Summary ---
    fig1, ax1 = plt.subplots(figsize=(7.5, 4.0))
    y_pos = np.arange(len(IMU_CHANNELS))
    colors = [COLOR_CRIMSON if ch in ["a_z", "a_y"] else COLOR_TEAL for ch in IMU_CHANNELS]
    bars = ax1.barh(
        y_pos,
        mean_ch_attr,
        xerr=std_ch_attr,
        align="center",
        color=colors,
        alpha=0.9,
        edgecolor=COLOR_NAVY,
        linewidth=0.8,
        capsize=4,
        error_kw={"elinewidth": 1.0, "ecolor": COLOR_SLATE},
    )
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(
        [
            r"$a_x$ (Longitudinal Accel)",
            r"$a_y$ (Lateral Accel)",
            r"$a_z$ (Vertical Accel)",
            r"$\omega_x$ (Roll Angular Vel)",
            r"$\omega_y$ (Pitch Angular Vel)",
            r"$\omega_z$ (Yaw Angular Vel)",
        ]
    )
    ax1.invert_yaxis()
    ax1.set_xlabel("Mean Normalized Input x Gradient Attribution Share")
    ax1.set_title(
        "SPARK 1D CNN - 6-Axis Channel Attributions on TP SisFall Falls (Waist)\n"
        f"(Accel: {accel_share * 100:.1f}%, Gyro: {gyro_share * 100:.1f}%)"
    )
    for bar, val in zip(bars, mean_ch_attr, strict=False):
        ax1.text(
            bar.get_width() + 0.012,
            bar.get_y() + bar.get_height() / 2,
            f"{val * 100:.1f}%",
            va="center",
            ha="left",
            fontsize=8.5,
            fontweight="bold",
            color=COLOR_NAVY,
        )
    ax1.set_xlim(0, max(mean_ch_attr) + 0.14)
    fig1.tight_layout()
    fig1_pdf = out_dir / "fig_shap_channel_attribution.pdf"
    fig1_png = out_dir / "fig_shap_channel_attribution.png"
    fig1.savefig(fig1_pdf)
    fig1.savefig(fig1_png)
    plt.close(fig1)

    # --- Figure 2: Peak-Impact-Aligned Temporal Saliency ---
    fig2, (ax2_top, ax2_bot) = plt.subplots(2, 1, figsize=(8.0, 5.5))
    rel_t = np.asarray(peak_aligned["rel_time_s"])
    aligned_prof = np.asarray(peak_aligned["mean_aligned_profile"])
    ax2_top.plot(rel_t, aligned_prof, color=COLOR_CRIMSON, lw=1.8, label="Mean |Input x Grad|")
    ax2_top.axvline(
        0.0, color=COLOR_NAVY, ls="--", lw=1.2, label=r"$t_{\mathrm{peak}}$ (Peak $|\mathbf{a}|$)"
    )
    ax2_top.axvspan(
        -0.2,
        0.4,
        color=COLOR_AMBER,
        alpha=0.18,
        label=f"Impact Core [-0.2, +0.4s]: {peak_aligned['impact_core_pct']:.1f}%",
    )
    ax2_top.set_ylabel("Mean Normalized Saliency")
    ax2_top.set_xlabel(r"Time Relative to Peak Acceleration Magnitude $t - t_{\mathrm{peak}}$ (s)")
    ax2_top.set_title("Peak-Impact-Aligned Temporal Saliency (TP SisFall Falls)")
    ax2_top.legend(loc="upper right", framealpha=0.9)

    # Bottom panel: Representative TP fall heatmap
    fall_scores = predict_prob(fall_batch)
    best_idx = int(np.argmax(fall_scores))
    sample_sal = np.abs(fall_saliency[best_idx])
    im = ax2_bot.imshow(
        sample_sal.T,
        aspect="auto",
        origin="lower",
        extent=[0.0, 2.0, -0.5, 5.5],
        cmap="YlOrRd",
    )
    ax2_bot.set_yticks(range(6))
    ax2_bot.set_yticklabels(
        [r"$a_x$", r"$a_y$", r"$a_z$", r"$\omega_x$", r"$\omega_y$", r"$\omega_z$"]
    )
    ax2_bot.set_xlabel("Representative Fall Window Time (s, 200 samples @ 100 Hz)")
    ax2_bot.set_ylabel("Channel")
    cbar = fig2.colorbar(im, ax=ax2_bot, orientation="horizontal", pad=0.28, shrink=0.7)
    cbar.set_label("|Input x Gradient| Saliency Magnitude")

    fig2.tight_layout()
    fig2_pdf = out_dir / "fig_shap_temporal_saliency.pdf"
    fig2_png = out_dir / "fig_shap_temporal_saliency.png"
    fig2.savefig(fig2_pdf)
    fig2.savefig(fig2_png)
    plt.close(fig2)

    # --- Figure 3: Fall vs Challenging ADL Contrast ---
    fig3, ax3 = plt.subplots(figsize=(8.0, 4.5))
    x = np.arange(len(IMU_CHANNELS))
    width = 0.16
    ax3.bar(
        x - 2.0 * width,
        mean_ch_attr,
        width,
        label="TP Falls (F01-F15)",
        color=COLOR_CRIMSON,
        edgecolor=COLOR_NAVY,
        alpha=0.9,
    )
    adl_palette = [COLOR_NAVY, COLOR_TEAL, COLOR_AMBER, COLOR_SLATE]
    for offset_idx, (code, label_str) in enumerate(target_adls.items()):
        if code in adl_comparisons:
            vals = [adl_comparisons[code][ch] for ch in IMU_CHANNELS]
            ax3.bar(
                x + (offset_idx - 1.0) * width,
                vals,
                width,
                label=label_str,
                color=adl_palette[offset_idx % len(adl_palette)],
                alpha=0.85,
            )
    ax3.set_xticks(x)
    ax3.set_xticklabels([r"$a_x$", r"$a_y$", r"$a_z$", r"$\omega_x$", r"$\omega_y$", r"$\omega_z$"])
    ax3.set_ylabel("Relative Feature Attribution")
    ax3.set_title("Channel Attributions: TP Falls vs. High-Acceleration ADLs (Waist SisFall)")
    ax3.legend(loc="upper right", framealpha=0.9, ncol=2)
    ax3.set_ylim(0, max(mean_ch_attr) + 0.16)
    fig3.tight_layout()
    fig3_pdf = out_dir / "fig_shap_fall_vs_adl_contrast.pdf"
    fig3_png = out_dir / "fig_shap_fall_vs_adl_contrast.png"
    fig3.savefig(fig3_pdf)
    fig3.savefig(fig3_png)
    plt.close(fig3)

    # --- Figure 4: Occlusion Faithfulness Ablation ---
    fig4, (ax4_l, ax4_r) = plt.subplots(1, 2, figsize=(8.5, 3.8))
    ch_drops = [faithfulness["per_channel_occlusion_delta_p"][ch] for ch in IMU_CHANNELS]
    ax4_l.bar(IMU_CHANNELS, ch_drops, color=COLOR_TEAL, edgecolor=COLOR_NAVY, alpha=0.9)
    ax4_l.axhline(0.0, color=COLOR_SLATE, lw=0.8)
    ax4_l.set_ylabel(r"Mean $\Delta P(\mathrm{fall})$ Upon Zeroing")
    ax4_l.set_title("Single-Channel Occlusion Impact")

    comp_labels = ["Top-2 Ch", "Bot-2 Ch", "Top-20% Time", "Bot-20% Time"]
    comp_vals = [
        faithfulness["top2_salient_channels_delta_p"],
        faithfulness["bottom2_salient_channels_delta_p"],
        faithfulness["top_salient_temporal_delta_p"],
        faithfulness["bottom_salient_temporal_delta_p"],
    ]
    comp_colors = [COLOR_CRIMSON, COLOR_SLATE, COLOR_AMBER, COLOR_SLATE]
    ax4_r.bar(comp_labels, comp_vals, color=comp_colors, edgecolor=COLOR_NAVY, alpha=0.9)
    ax4_r.axhline(0.0, color=COLOR_SLATE, lw=0.8)
    ax4_r.set_ylabel(r"Mean $\Delta P(\mathrm{fall})$ Upon Occlusion")
    ax4_r.set_title("Faithfulness: Salient vs. Non-Salient Occlusion")
    ax4_r.tick_params(axis="x", rotation=15)

    fig4.tight_layout()
    fig4_pdf = out_dir / "fig_shap_faithfulness_ablation.pdf"
    fig4_png = out_dir / "fig_shap_faithfulness_ablation.png"
    fig4.savefig(fig4_pdf)
    fig4.savefig(fig4_png)
    plt.close(fig4)

    summary_data = {
        "evidence_tier": "locally checked (offline waist SisFall Input x Gradient saliency; not exact SHAP or wrist wearable)",
        "model_path": str(model_path),
        "threshold": threshold,
        "total_test_windows": int(len(test_windows)),
        "evaluated_fall_windows": int(len(fall_batch)),
        "accelerometer_share_pct": round(accel_share * 100.0, 2),
        "gyroscope_share_pct": round(gyro_share * 100.0, 2),
        "channel_metrics": channel_metrics,
        "temporal_phase_metrics": temporal_metrics,
        "peak_aligned_temporal_metrics": {
            k: v for k, v in peak_aligned.items() if k not in ("rel_time_s", "mean_aligned_profile")
        },
        "confusion_strata": stratified_summary,
        "occlusion_faithfulness": faithfulness,
        "adl_comparisons": adl_comparisons,
        "exported_figures": [
            fig1_pdf.name,
            fig2_pdf.name,
            fig3_pdf.name,
            fig4_pdf.name,
        ],
    }

    json_path = out_dir / "shap_attribution_metrics.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary_data, f, indent=2)

    print(f"[OK] Saliency & faithfulness evaluation complete -> {out_dir}")
    print(
        f"[OK] Peak-aligned impact core [-0.2, +0.4s]: {peak_aligned['impact_core_pct']:.1f}% "
        f"| Channel faithfulness gap: {faithfulness['channel_faithfulness_gap']:+.4f} "
        f"| Temporal faithfulness gap: {faithfulness['temporal_faithfulness_gap']:+.4f}"
    )
    return summary_data


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate Input x Gradient saliency, TP/FP/FN stratification, and occlusion faithfulness."
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data/processed_sisfall"),
        help="Path to processed SisFall directory containing windows.npy and meta.csv",
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=Path("data/processed_sisfall/model/spark_cnn_upgraded.keras"),
        help="Path to trained Keras model",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("docs/SPARK_Final_Defense/Figures"),
        help="Output directory for generated publication figures and metrics",
    )
    parser.add_argument(
        "--n-samples",
        type=int,
        default=300,
        help="Max windows per stratum to evaluate",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.50,
        help="Operating threshold for TP/FP/FN/TN stratification",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility",
    )

    args = parser.parse_args()
    evaluate_held_out_shap(
        data_dir=args.data,
        model_path=args.model,
        out_dir=args.out_dir,
        n_samples=args.n_samples,
        seed=args.seed,
        threshold=args.threshold,
    )


if __name__ == "__main__":
    main()
