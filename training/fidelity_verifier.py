#!/usr/bin/env python3
"""
fidelity_verifier.py

Two-loop proxy and statistical fidelity verifier for SPARK's Layer-2 1D CNN
training and INT8 TFLite Micro quantization pipeline.

Implements a fast inner-loop proxy vs. slow outer-loop ground-truth verification
gate so rapid hyperparameter/architecture exploration stays aligned with:
    1. INT8 clinical/safety metrics (Sensitivity >= 90%, PTQ drop <= 1.5%)
    2. ESP32-S3 silicon memory budgets (Flash <= 120 KB, Internal SRAM < 40 KB)
    3. Strict subject-grouped split isolation (zero test-subject leakage)
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
from sklearn.model_selection import GroupShuffleSplit

TRAIN_FRAC = 0.8
VAL_FRAC = 0.1


@dataclass(frozen=True)
class SiliconBudget:
    """Hard hardware and safety constraints for SPARK on ESP32-S3."""

    max_flash_bytes: int = 120 * 1024
    max_sram_arena_bytes: int = 40 * 1024
    min_sensitivity: float = 0.90
    max_ptq_sensitivity_drop: float = 0.015


@dataclass(frozen=True)
class CandidateEvaluation:
    """Paired inner-loop proxy and outer-loop ground-truth evaluation record."""

    candidate_id: str
    proxy_score: float
    ground_truth_utility: float
    fp32_sensitivity: float
    int8_sensitivity: float
    int8_specificity: float
    int8_f1: float
    flash_bytes: int
    sram_arena_bytes: int
    proxy_feasible: bool
    ground_truth_feasible: bool
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FidelityReport:
    """Statistical fidelity audit summary comparing proxy and ground-truth loops."""

    num_candidates: int
    spearman_rho: float
    kendall_tau: float
    constraint_agreement_rate: float
    top_k_preservation: bool
    verdict: Literal["PASS", "DRIFT_DETECTED", "INSUFFICIENT_DATA"]
    reasons: list[str]
    evaluations: list[CandidateEvaluation] = field(default_factory=list)
    evidence_status: str = "locally checked"

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report to a JSON-compatible dictionary."""
        return asdict(self)

    def to_markdown(self) -> str:
        """Render a concise Markdown audit report."""
        lines = [
            "# SPARK Two-Loop Fidelity Report",
            "",
            f"- **Verdict:** `{self.verdict}`",
            f"- **Evidence status:** `{self.evidence_status}`",
            f"- **Candidates audited:** {self.num_candidates}",
            f"- **Spearman rho:** {self.spearman_rho:.4f}",
            f"- **Kendall tau-b:** {self.kendall_tau:.4f}",
            f"- **Constraint agreement:** {self.constraint_agreement_rate:.2%}",
            f"- **Top-1 preservation:** {self.top_k_preservation}",
        ]
        if self.reasons:
            lines.extend(["", "## Findings", *[f"- {reason}" for reason in self.reasons]])
        if self.evaluations:
            lines.extend(
                [
                    "",
                    "## Candidate Summary",
                    "",
                    "| Candidate | Proxy | GT Utility | INT8 Sens | Flash (B) | SRAM (B) | Proxy OK | GT OK |",
                    "|---|---:|---:|---:|---:|---:|:---:|:---:|",
                ]
            )
            for item in self.evaluations:
                lines.append(
                    f"| {item.candidate_id} | {item.proxy_score:.4f} | "
                    f"{item.ground_truth_utility:.4f} | {item.int8_sensitivity:.4f} | "
                    f"{item.flash_bytes} | {item.sram_arena_bytes} | "
                    f"{'YES' if item.proxy_feasible else 'NO'} | "
                    f"{'YES' if item.ground_truth_feasible else 'NO'} |"
                )
        return "\n".join(lines)


def estimate_silicon_footprint(
    param_count: int,
    max_conv_channels: int = 64,
    window_samples: int = 200,
    channels: int = 6,
    flatbuffer_overhead_bytes: int = 2560,
    runtime_overhead_bytes: int = 10240,
    budget: SiliconBudget | None = None,
) -> dict[str, int | bool]:
    """
    Estimate INT8 Flash and ESP32-S3 Internal SRAM Arena bytes analytically.

    Uses 1 byte per INT8 weight plus FlatBuffer metadata overhead for Flash, and
    peak simultaneous activation buffers + esp-nn pointwise/depthwise scratch +
    TFLM interpreter overhead for Internal SRAM.
    """
    if param_count < 0 or max_conv_channels <= 0 or window_samples <= 0 or channels <= 0:
        raise ValueError("Model geometry parameters must be positive (param_count >= 0).")

    active_budget = budget or SiliconBudget()
    flash_bytes = int(param_count + flatbuffer_overhead_bytes)

    stage1_channels = max(1, max_conv_channels // 2)
    pooled_samples = max(1, window_samples // 2)
    stage1_activation = window_samples * channels + window_samples * stage1_channels
    stage2_activation = pooled_samples * stage1_channels + pooled_samples * max_conv_channels
    activation_bytes = max(stage1_activation, stage2_activation)

    pointwise_scratch = 24 * max_conv_channels + 16384 + 64
    depthwise_scratch = max(4288, 2 * (5 + window_samples) + 32)
    operator_scratch = max(pointwise_scratch, depthwise_scratch)

    sram_arena_bytes = int(activation_bytes + operator_scratch + runtime_overhead_bytes)

    return {
        "flash_bytes": flash_bytes,
        "sram_arena_bytes": sram_arena_bytes,
        "within_flash_budget": flash_bytes <= active_budget.max_flash_bytes,
        "within_sram_budget": sram_arena_bytes < active_budget.max_sram_arena_bytes,
    }


def _average_ranks(values: np.ndarray) -> np.ndarray:
    """Compute 1-based average ranks with tie handling in pure NumPy."""
    n = values.size
    order = np.argsort(values, kind="mergesort")
    sorted_vals = values[order]
    ranks = np.empty(n, dtype=np.float64)

    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        avg_rank = 0.5 * (i + 1 + j)
        ranks[order[i:j]] = avg_rank
        i = j
    return ranks


def spearman_rank_correlation(x: np.ndarray, y: np.ndarray) -> float:
    """Compute tie-aware Spearman rank correlation in pure NumPy."""
    x_arr = np.asarray(x, dtype=np.float64).ravel()
    y_arr = np.asarray(y, dtype=np.float64).ravel()
    if x_arr.size != y_arr.size:
        raise ValueError("Input arrays must have the same length.")
    if x_arr.size < 2:
        return 0.0

    rx = _average_ranks(x_arr)
    ry = _average_ranks(y_arr)
    dx = rx - rx.mean()
    dy = ry - ry.mean()
    denom = float(np.sqrt(np.sum(dx * dx) * np.sum(dy * dy)))
    if denom <= 1e-12:
        return 0.0
    return float(np.clip(np.sum(dx * dy) / denom, -1.0, 1.0))


def _tie_pair_count(values: np.ndarray) -> int:
    """Count tied pairs sum(t_i * (t_i - 1) // 2) in a 1D array."""
    _, counts = np.unique(values, return_counts=True)
    return int(np.sum(counts * (counts - 1) // 2))


def kendall_tau_b(x: np.ndarray, y: np.ndarray) -> float:
    """Compute tie-adjusted Kendall tau-b rank correlation in pure NumPy."""
    x_arr = np.asarray(x, dtype=np.float64).ravel()
    y_arr = np.asarray(y, dtype=np.float64).ravel()
    if x_arr.size != y_arr.size:
        raise ValueError("Input arrays must have the same length.")
    n = x_arr.size
    if n < 2:
        return 0.0

    n0 = n * (n - 1) // 2
    n1 = _tie_pair_count(x_arr)
    n2 = _tie_pair_count(y_arr)
    denom_sq = (n0 - n1) * (n0 - n2)
    if denom_sq <= 0:
        return 0.0

    idx_i, idx_j = np.triu_indices(n, k=1)
    dx = x_arr[idx_i] - x_arr[idx_j]
    dy = y_arr[idx_i] - y_arr[idx_j]
    prod = dx * dy
    concordant = int(np.sum(prod > 0))
    discordant = int(np.sum(prod < 0))
    return float(np.clip((concordant - discordant) / np.sqrt(denom_sq), -1.0, 1.0))


def compute_ground_truth_utility(
    int8_sensitivity: float,
    int8_specificity: float,
    int8_f1: float,
    flash_bytes: int,
    sram_arena_bytes: int,
    fp32_sensitivity: float,
    budget: SiliconBudget = SiliconBudget(),
) -> tuple[float, bool, list[str]]:
    """
    Score an outer-loop INT8 evaluation against SPARK safety and silicon budgets.

    Returns `(utility_score, is_feasible, violations)`. Infeasible candidates
    receive explicit constraint penalties so they rank strictly below valid models.
    """
    violations: list[str] = []
    penalty = 0.0

    if int8_sensitivity < budget.min_sensitivity:
        deficit = budget.min_sensitivity - int8_sensitivity
        violations.append(f"INT8 sensitivity {int8_sensitivity:.4f} < {budget.min_sensitivity:.4f}")
        penalty += 0.30 + deficit

    ptq_drop = fp32_sensitivity - int8_sensitivity
    if ptq_drop > budget.max_ptq_sensitivity_drop:
        excess = ptq_drop - budget.max_ptq_sensitivity_drop
        violations.append(
            f"PTQ sensitivity drop {ptq_drop:.4f} > {budget.max_ptq_sensitivity_drop:.4f}"
        )
        penalty += 0.25 + excess

    if flash_bytes > budget.max_flash_bytes:
        ratio = (flash_bytes - budget.max_flash_bytes) / budget.max_flash_bytes
        violations.append(f"Flash {flash_bytes} B > {budget.max_flash_bytes} B")
        penalty += 0.25 + min(0.5, ratio)

    if sram_arena_bytes >= budget.max_sram_arena_bytes:
        ratio = (sram_arena_bytes - budget.max_sram_arena_bytes) / budget.max_sram_arena_bytes
        violations.append(f"SRAM arena {sram_arena_bytes} B >= {budget.max_sram_arena_bytes} B")
        penalty += 0.25 + min(0.5, ratio)

    base_utility = 0.55 * int8_sensitivity + 0.25 * int8_specificity + 0.20 * int8_f1
    is_feasible = len(violations) == 0
    return float(base_utility - penalty), is_feasible, violations


def compute_fidelity_report(
    evaluations: list[CandidateEvaluation],
    min_spearman: float = 0.70,
    min_kendall: float = 0.55,
    min_constraint_agreement: float = 0.80,
    top1_utility_gap_tol: float = 0.03,
) -> FidelityReport:
    """
    Audit statistical alignment between fast proxy scores and ground-truth INT8 utility.
    """
    n = len(evaluations)
    if n < 3:
        return FidelityReport(
            num_candidates=n,
            spearman_rho=0.0,
            kendall_tau=0.0,
            constraint_agreement_rate=0.0,
            top_k_preservation=False,
            verdict="INSUFFICIENT_DATA",
            reasons=[f"Need at least 3 candidates for statistical fidelity check; got {n}."],
            evaluations=list(evaluations),
        )

    proxy_scores = np.array([e.proxy_score for e in evaluations], dtype=np.float64)
    gt_utilities = np.array([e.ground_truth_utility for e in evaluations], dtype=np.float64)

    rho = spearman_rank_correlation(proxy_scores, gt_utilities)
    tau = kendall_tau_b(proxy_scores, gt_utilities)
    agreement = float(np.mean([e.proxy_feasible == e.ground_truth_feasible for e in evaluations]))

    top_proxy = max(evaluations, key=lambda e: e.proxy_score)
    feasible_gt = [e for e in evaluations if e.ground_truth_feasible]
    if feasible_gt:
        best_gt_utility = max(e.ground_truth_utility for e in feasible_gt)
        top_k_ok = top_proxy.ground_truth_feasible and (
            (best_gt_utility - top_proxy.ground_truth_utility) <= top1_utility_gap_tol
        )
    else:
        best_gt_utility = max(e.ground_truth_utility for e in evaluations)
        top_k_ok = (best_gt_utility - top_proxy.ground_truth_utility) <= top1_utility_gap_tol

    reasons: list[str] = []
    if rho < min_spearman:
        reasons.append(f"Spearman rho {rho:.4f} < {min_spearman:.4f} (ranking divergence).")
    if tau < min_kendall:
        reasons.append(f"Kendall tau-b {tau:.4f} < {min_kendall:.4f} (pairwise swap drift).")
    if agreement < min_constraint_agreement:
        reasons.append(f"Constraint agreement {agreement:.2%} < {min_constraint_agreement:.2%}.")
    if not top_k_ok:
        if feasible_gt and not top_proxy.ground_truth_feasible:
            reasons.append(
                f"Top-1 proxy candidate '{top_proxy.candidate_id}' failed ground-truth constraints."
            )
        else:
            gap = best_gt_utility - top_proxy.ground_truth_utility
            reasons.append(
                f"Top-1 proxy candidate '{top_proxy.candidate_id}' trails best ground-truth "
                f"utility by {gap:.4f} (> {top1_utility_gap_tol:.4f})."
            )

    verdict: Literal["PASS", "DRIFT_DETECTED", "INSUFFICIENT_DATA"] = (
        "DRIFT_DETECTED" if reasons else "PASS"
    )
    if not reasons:
        reasons.append("Fast proxy aligns with INT8 ground-truth utility and constraints.")

    return FidelityReport(
        num_candidates=n,
        spearman_rho=rho,
        kendall_tau=tau,
        constraint_agreement_rate=agreement,
        top_k_preservation=top_k_ok,
        verdict=verdict,
        reasons=reasons,
        evaluations=list(evaluations),
    )


def make_development_proxy_split(
    subjects: np.ndarray,
    labels: np.ndarray,
    seed: int = 42,
    proxy_val_frac: float = 0.25,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Construct a development-only subject-grouped split for inner-loop proxy checks.

    Mirrors train_cnn.py's 80/10/10 GroupShuffleSplit to isolate `test_idx`
    completely untouched, then splits `train_idx` by subject into
    `(proxy_train_idx, proxy_val_idx)` with strict zero-leakage assertions.
    """
    subjects_arr = np.asarray(subjects)
    labels_arr = np.asarray(labels)
    if subjects_arr.shape[0] != labels_arr.shape[0]:
        raise ValueError("subjects and labels must have identical length.")

    gss1 = GroupShuffleSplit(n_splits=1, train_size=TRAIN_FRAC, random_state=seed)
    trainval_idx, test_idx = next(gss1.split(subjects_arr, labels_arr, groups=subjects_arr))

    rem_subjects = subjects_arr[trainval_idx]
    rem_labels = labels_arr[trainval_idx]
    val_frac_of_remaining = VAL_FRAC / (TRAIN_FRAC + VAL_FRAC)
    gss2 = GroupShuffleSplit(n_splits=1, train_size=1.0 - val_frac_of_remaining, random_state=seed)
    train_sub_idx, val_sub_idx = next(gss2.split(rem_subjects, rem_labels, groups=rem_subjects))
    train_idx = trainval_idx[train_sub_idx]
    outer_val_idx = trainval_idx[val_sub_idx]

    train_subjects = subjects_arr[train_idx]
    train_labels = labels_arr[train_idx]
    if np.unique(train_subjects).size < 2:
        raise ValueError("Need at least 2 distinct subjects in train split for proxy split.")

    gss_proxy = GroupShuffleSplit(n_splits=1, test_size=proxy_val_frac, random_state=seed + 1)
    p_train_sub, p_val_sub = next(
        gss_proxy.split(train_subjects, train_labels, groups=train_subjects)
    )
    proxy_train_idx = train_idx[p_train_sub]
    proxy_val_idx = train_idx[p_val_sub]

    s_ptrain = set(subjects_arr[proxy_train_idx])
    s_pval = set(subjects_arr[proxy_val_idx])
    s_oval = set(subjects_arr[outer_val_idx])
    s_test = set(subjects_arr[test_idx])

    assert not (s_ptrain & s_pval), "Subject leakage between proxy_train and proxy_val"
    assert not (s_ptrain & s_test), "Subject leakage between proxy_train and test"
    assert not (s_pval & s_test), "Subject leakage between proxy_val and test"
    assert not (s_ptrain & s_oval), "Subject leakage between proxy_train and outer_val"
    assert not (s_pval & s_oval), "Subject leakage between proxy_val and outer_val"

    return proxy_train_idx, proxy_val_idx, test_idx


def evaluate_fast_proxy_cnn(
    candidate: dict[str, Any],
    windows: np.ndarray,
    labels: np.ndarray,
    subjects: np.ndarray,
    budget: SiliconBudget = SiliconBudget(),
    seed: int = 42,
) -> dict[str, Any]:
    """
    Fast inner-loop proxy evaluator using the development-only split and analytical
    ESP32-S3 footprint estimation (lazy-imports TensorFlow / train_cnn).
    """
    import tensorflow as tf

    from training.train_cnn import (
        AsymmetricFocalLoss,
        build_model,
        evaluate,
        find_optimal_threshold,
    )

    proxy_train_idx, proxy_val_idx, _ = make_development_proxy_split(
        subjects=subjects, labels=labels, seed=seed
    )

    conv2_filters = int(candidate.get("conv2_filters", 64))
    dropout = float(candidate.get("dropout", 0.2))
    batch_norm = bool(candidate.get("batch_norm", True))
    epochs = int(candidate.get("proxy_epochs", 5))
    alpha = float(candidate.get("focal_alpha", 0.75))
    gamma = float(candidate.get("focal_gamma", 2.0))

    tf.keras.utils.set_random_seed(seed)
    model = build_model(
        input_shape=windows.shape[1:],
        dropout_rate=dropout,
        use_batch_norm=batch_norm,
    )
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
        loss=AsymmetricFocalLoss(gamma=gamma, alpha=alpha),
        metrics=["accuracy"],
    )
    model.fit(
        windows[proxy_train_idx],
        labels[proxy_train_idx],
        epochs=epochs,
        batch_size=64,
        verbose=0,
    )

    probs = model.predict(windows[proxy_val_idx], verbose=0)[:, 1]
    threshold = find_optimal_threshold(labels[proxy_val_idx], probs)
    metrics = evaluate(labels[proxy_val_idx], probs, threshold=threshold)

    footprint = estimate_silicon_footprint(
        param_count=int(model.count_params()),
        max_conv_channels=conv2_filters,
        window_samples=int(windows.shape[1]),
        channels=int(windows.shape[2]),
        budget=budget,
    )
    proxy_feasible = (
        bool(footprint["within_flash_budget"])
        and bool(footprint["within_sram_budget"])
        and float(metrics["sensitivity"]) >= budget.min_sensitivity
    )
    proxy_score = (
        0.55 * float(metrics["sensitivity"])
        + 0.25 * float(metrics["specificity"])
        + 0.20 * float(metrics["f1"])
    )
    if not proxy_feasible:
        proxy_score -= 0.30

    return {
        "proxy_score": float(proxy_score),
        "proxy_feasible": proxy_feasible,
        "metadata": {
            "proxy_sensitivity": float(metrics["sensitivity"]),
            "proxy_specificity": float(metrics["specificity"]),
            "proxy_f1": float(metrics["f1"]),
            "estimated_flash_bytes": int(footprint["flash_bytes"]),
            "estimated_sram_bytes": int(footprint["sram_arena_bytes"]),
        },
    }


def evaluate_ground_truth_cnn(
    candidate: dict[str, Any],
    windows: np.ndarray,
    labels: np.ndarray,
    subjects: np.ndarray,
    budget: SiliconBudget = SiliconBudget(),
    seed: int = 42,
) -> dict[str, Any]:
    """
    Slow outer-loop evaluator wrapping train_cnn + full-integer TFLite quantization
    on the untouched subject-grouped test split (lazy-imports TensorFlow).
    """
    import tensorflow as tf

    from training.quantize_model import (
        evaluate_tflite_int8,
        make_representative_dataset_generator,
    )
    from training.train_cnn import (
        AsymmetricFocalLoss,
        build_model,
        evaluate,
        find_optimal_threshold,
        subject_stratified_split,
    )

    train_idx, val_idx, test_idx = subject_stratified_split(subjects, labels, seed=seed)

    conv2_filters = int(candidate.get("conv2_filters", 64))
    dropout = float(candidate.get("dropout", 0.2))
    batch_norm = bool(candidate.get("batch_norm", True))
    epochs = int(candidate.get("epochs", 15))
    alpha = float(candidate.get("focal_alpha", 0.75))
    gamma = float(candidate.get("focal_gamma", 2.0))
    num_calib = int(candidate.get("num_calibration", 200))

    tf.keras.utils.set_random_seed(seed)
    model = build_model(
        input_shape=windows.shape[1:],
        dropout_rate=dropout,
        use_batch_norm=batch_norm,
    )
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
        loss=AsymmetricFocalLoss(gamma=gamma, alpha=alpha),
        metrics=["accuracy"],
    )
    model.fit(
        windows[train_idx],
        labels[train_idx],
        validation_data=(windows[val_idx], labels[val_idx]),
        epochs=epochs,
        batch_size=64,
        verbose=0,
    )

    val_probs = model.predict(windows[val_idx], verbose=0)[:, 1]
    threshold = find_optimal_threshold(labels[val_idx], val_probs)
    fp32_probs = model.predict(windows[test_idx], verbose=0)[:, 1]
    fp32_metrics = evaluate(labels[test_idx], fp32_probs, threshold=threshold)

    converter = tf.lite.TFLiteConverter.from_keras_model(model)
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = make_representative_dataset_generator(
        windows[train_idx],
        labels[train_idx],
        num_samples=min(num_calib, len(train_idx)),
        seed=seed,
    )
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8
    tflite_bytes = converter.convert()

    int8_probs = evaluate_tflite_int8(tflite_bytes, windows[test_idx])
    int8_metrics = evaluate(labels[test_idx], int8_probs, threshold=threshold)

    footprint = estimate_silicon_footprint(
        param_count=int(model.count_params()),
        max_conv_channels=conv2_filters,
        window_samples=int(windows.shape[1]),
        channels=int(windows.shape[2]),
        budget=budget,
    )

    return {
        "fp32_sensitivity": float(fp32_metrics["sensitivity"]),
        "int8_sensitivity": float(int8_metrics["sensitivity"]),
        "int8_specificity": float(int8_metrics["specificity"]),
        "int8_f1": float(int8_metrics["f1"]),
        "flash_bytes": len(tflite_bytes),
        "sram_arena_bytes": int(footprint["sram_arena_bytes"]),
        "metadata": {"threshold": float(threshold)},
    }


def run_two_loop_audit(
    candidates: list[dict[str, Any]],
    proxy_fn: Callable[[dict[str, Any], SiliconBudget], dict[str, Any]],
    ground_truth_fn: Callable[[dict[str, Any], SiliconBudget], dict[str, Any]],
    budget: SiliconBudget = SiliconBudget(),
) -> FidelityReport:
    """
    Execute inner-loop proxy scoring and outer-loop ground-truth verification
    across candidate configs, returning a statistical FidelityReport.
    """
    evaluations: list[CandidateEvaluation] = []
    for idx, candidate in enumerate(candidates):
        cid = str(candidate.get("candidate_id", f"candidate-{idx + 1}"))
        proxy_out = proxy_fn(candidate, budget)
        gt_out = ground_truth_fn(candidate, budget)

        fp32_sens = float(gt_out["fp32_sensitivity"])
        int8_sens = float(gt_out["int8_sensitivity"])
        int8_spec = float(gt_out["int8_specificity"])
        int8_f1 = float(gt_out["int8_f1"])
        flash_bytes = int(gt_out["flash_bytes"])
        sram_bytes = int(gt_out["sram_arena_bytes"])

        utility, gt_feasible, violations = compute_ground_truth_utility(
            int8_sensitivity=int8_sens,
            int8_specificity=int8_spec,
            int8_f1=int8_f1,
            flash_bytes=flash_bytes,
            sram_arena_bytes=sram_bytes,
            fp32_sensitivity=fp32_sens,
            budget=budget,
        )

        merged_meta = {
            **dict(proxy_out.get("metadata", {})),
            **dict(gt_out.get("metadata", {})),
            "violations": violations,
        }

        evaluations.append(
            CandidateEvaluation(
                candidate_id=cid,
                proxy_score=float(proxy_out["proxy_score"]),
                ground_truth_utility=utility,
                fp32_sensitivity=fp32_sens,
                int8_sensitivity=int8_sens,
                int8_specificity=int8_spec,
                int8_f1=int8_f1,
                flash_bytes=flash_bytes,
                sram_arena_bytes=sram_bytes,
                proxy_feasible=bool(proxy_out["proxy_feasible"]),
                ground_truth_feasible=gt_feasible,
                metadata=merged_meta,
            )
        )

    return compute_fidelity_report(evaluations)


def _run_demo() -> FidelityReport:
    """Run a deterministic synthetic self-check without requiring SisFall data."""
    candidates = [
        {
            "candidate_id": "spark-baseline-cnn",
            "proxy_score": 0.912,
            "proxy_feasible": True,
            "fp32_sensitivity": 0.935,
            "int8_sensitivity": 0.928,
            "int8_specificity": 0.940,
            "int8_f1": 0.915,
            "param_count": 16000,
            "max_conv_channels": 64,
        },
        {
            "candidate_id": "focal-tuned-alpha080",
            "proxy_score": 0.936,
            "proxy_feasible": True,
            "fp32_sensitivity": 0.955,
            "int8_sensitivity": 0.948,
            "int8_specificity": 0.945,
            "int8_f1": 0.932,
            "param_count": 16200,
            "max_conv_channels": 64,
        },
        {
            "candidate_id": "lightweight-32ch",
            "proxy_score": 0.898,
            "proxy_feasible": True,
            "fp32_sensitivity": 0.915,
            "int8_sensitivity": 0.908,
            "int8_specificity": 0.930,
            "int8_f1": 0.895,
            "param_count": 9800,
            "max_conv_channels": 32,
        },
        {
            "candidate_id": "regularized-bn-drop03",
            "proxy_score": 0.924,
            "proxy_feasible": True,
            "fp32_sensitivity": 0.944,
            "int8_sensitivity": 0.936,
            "int8_specificity": 0.942,
            "int8_f1": 0.922,
            "param_count": 16500,
            "max_conv_channels": 64,
        },
        {
            "candidate_id": "oversized-128ch",
            "proxy_score": 0.620,
            "proxy_feasible": False,
            "fp32_sensitivity": 0.962,
            "int8_sensitivity": 0.951,
            "int8_specificity": 0.950,
            "int8_f1": 0.940,
            "param_count": 58000,
            "max_conv_channels": 128,
        },
    ]

    def _demo_proxy(cand: dict[str, Any], _budget: SiliconBudget) -> dict[str, Any]:
        return {
            "proxy_score": cand["proxy_score"],
            "proxy_feasible": cand["proxy_feasible"],
        }

    def _demo_gt(cand: dict[str, Any], budget: SiliconBudget) -> dict[str, Any]:
        fp = estimate_silicon_footprint(
            param_count=cand["param_count"],
            max_conv_channels=cand["max_conv_channels"],
            budget=budget,
        )
        return {
            "fp32_sensitivity": cand["fp32_sensitivity"],
            "int8_sensitivity": cand["int8_sensitivity"],
            "int8_specificity": cand["int8_specificity"],
            "int8_f1": cand["int8_f1"],
            "flash_bytes": int(fp["flash_bytes"]),
            "sram_arena_bytes": int(fp["sram_arena_bytes"]),
        }

    return run_two_loop_audit(candidates, _demo_proxy, _demo_gt)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for SPARK two-loop fidelity audits."""
    parser = argparse.ArgumentParser(
        description="SPARK Two-Loop Proxy & Statistical Fidelity Verifier"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run a deterministic synthetic self-check audit without requiring SisFall data.",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Optional output path for JSON fidelity report.",
    )
    parser.add_argument(
        "--report-md",
        type=Path,
        default=None,
        help="Optional output path for Markdown fidelity report.",
    )
    args = parser.parse_args(argv)

    if not args.demo:
        parser.error(
            "Specify --demo for synthetic self-check (dataset runner is library-callable)."
        )

    report = _run_demo()
    md = report.to_markdown()
    print(md)

    if args.report_json is not None:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    if args.report_md is not None:
        args.report_md.parent.mkdir(parents=True, exist_ok=True)
        args.report_md.write_text(md + "\n", encoding="utf-8")

    return 0 if report.verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
