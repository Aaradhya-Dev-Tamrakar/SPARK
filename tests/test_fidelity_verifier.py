"""
test_fidelity_verifier.py

Unit and regression tests for training/fidelity_verifier.py:
    1. Pure-NumPy Spearman rho and Kendall tau-b (including ties and constant edge cases)
    2. Analytical ESP32-S3 Flash & Internal SRAM footprint checks
    3. Development-only subject-grouped split isolation (zero test-subject leakage)
    4. Statistical fidelity verdicts (PASS, DRIFT_DETECTED / Goodhart's Law, INSUFFICIENT_DATA)
    5. End-to-end two-loop audit orchestration, serialization, and CLI --demo mode
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from training.fidelity_verifier import (
    CandidateEvaluation,
    SiliconBudget,
    compute_fidelity_report,
    compute_ground_truth_utility,
    estimate_silicon_footprint,
    kendall_tau_b,
    main,
    make_development_proxy_split,
    run_two_loop_audit,
    spearman_rank_correlation,
)


class TestRankCorrelations:
    """Tests for pure-NumPy Spearman rho and Kendall tau-b."""

    def test_perfect_positive_and_negative(self):
        x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        y_pos = np.array([10.0, 20.0, 30.0, 40.0, 50.0])
        y_neg = np.array([50.0, 40.0, 30.0, 20.0, 10.0])

        assert spearman_rank_correlation(x, y_pos) == pytest.approx(1.0)
        assert kendall_tau_b(x, y_pos) == pytest.approx(1.0)
        assert spearman_rank_correlation(x, y_neg) == pytest.approx(-1.0)
        assert kendall_tau_b(x, y_neg) == pytest.approx(-1.0)

    def test_tied_ranks(self):
        x = np.array([1.0, 2.0, 2.0, 4.0])
        y = np.array([10.0, 20.0, 20.0, 30.0])

        assert spearman_rank_correlation(x, y) == pytest.approx(1.0)
        assert kendall_tau_b(x, y) == pytest.approx(1.0)

    def test_constant_and_short_arrays_return_zero(self):
        const = np.array([0.5, 0.5, 0.5])
        varied = np.array([0.1, 0.2, 0.3])

        assert spearman_rank_correlation(const, varied) == 0.0
        assert kendall_tau_b(const, varied) == 0.0
        assert spearman_rank_correlation(np.array([1.0]), np.array([2.0])) == 0.0
        assert kendall_tau_b(np.array([1.0]), np.array([2.0])) == 0.0

    def test_length_mismatch_raises(self):
        with pytest.raises(ValueError, match="same length"):
            spearman_rank_correlation(np.array([1.0, 2.0]), np.array([1.0]))
        with pytest.raises(ValueError, match="same length"):
            kendall_tau_b(np.array([1.0, 2.0]), np.array([1.0]))


class TestSiliconFootprintAndUtility:
    """Tests for ESP32-S3 Flash/SRAM budgets and ground-truth utility scoring."""

    def test_spark_baseline_passes_silicon_budget(self):
        footprint = estimate_silicon_footprint(param_count=16000, max_conv_channels=64)

        assert footprint["flash_bytes"] == 18560
        assert footprint["within_flash_budget"] is True
        assert footprint["sram_arena_bytes"] < 40 * 1024
        assert footprint["within_sram_budget"] is True

    def test_oversized_model_fails_flash_and_sram_budgets(self):
        footprint = estimate_silicon_footprint(param_count=140000, max_conv_channels=128)

        assert footprint["within_flash_budget"] is False
        assert footprint["within_sram_budget"] is False

    def test_ground_truth_utility_flags_ptq_drop_and_low_sensitivity(self):
        utility_ok, feasible_ok, violations_ok = compute_ground_truth_utility(
            int8_sensitivity=0.94,
            int8_specificity=0.95,
            int8_f1=0.93,
            flash_bytes=18560,
            sram_arena_bytes=37824,
            fp32_sensitivity=0.948,
        )
        assert feasible_ok is True
        assert violations_ok == []

        utility_bad, feasible_bad, violations_bad = compute_ground_truth_utility(
            int8_sensitivity=0.88,
            int8_specificity=0.96,
            int8_f1=0.91,
            flash_bytes=18560,
            sram_arena_bytes=37824,
            fp32_sensitivity=0.95,
        )
        assert feasible_bad is False
        assert len(violations_bad) == 2
        assert utility_bad < utility_ok


class TestDevelopmentProxySplit:
    """Tests for subject-grouped split isolation between proxy and held-out test sets."""

    def test_zero_subject_leakage(self):
        rng = np.random.default_rng(42)
        subjects = np.repeat([f"SA{i:02d}" for i in range(1, 21)], 10)
        labels = rng.integers(0, 2, size=subjects.shape[0])

        proxy_train_idx, proxy_val_idx, test_idx = make_development_proxy_split(
            subjects=subjects,
            labels=labels,
            seed=42,
        )

        s_ptrain = set(subjects[proxy_train_idx])
        s_pval = set(subjects[proxy_val_idx])
        s_test = set(subjects[test_idx])

        assert len(proxy_train_idx) > 0
        assert len(proxy_val_idx) > 0
        assert len(test_idx) > 0
        assert s_ptrain.isdisjoint(s_pval)
        assert s_ptrain.isdisjoint(s_test)
        assert s_pval.isdisjoint(s_test)


class TestFidelityReport:
    """Tests for fidelity verdicts including Goodhart's Law drift detection."""

    def test_insufficient_data_below_three_candidates(self):
        evals = [
            CandidateEvaluation(
                candidate_id="c1",
                proxy_score=0.90,
                ground_truth_utility=0.91,
                fp32_sensitivity=0.92,
                int8_sensitivity=0.91,
                int8_specificity=0.93,
                int8_f1=0.90,
                flash_bytes=18560,
                sram_arena_bytes=37824,
                proxy_feasible=True,
                ground_truth_feasible=True,
            )
        ]
        report = compute_fidelity_report(evals)
        assert report.verdict == "INSUFFICIENT_DATA"
        assert report.num_candidates == 1

    def test_aligned_candidates_pass(self):
        specs = [
            ("c1", 0.89, 0.905, 0.910, 0.92, 0.89, True),
            ("c2", 0.91, 0.925, 0.930, 0.93, 0.91, True),
            ("c3", 0.94, 0.945, 0.950, 0.95, 0.93, True),
            ("c4", 0.60, 0.880, 0.920, 0.93, 0.88, False),
        ]
        evals = []
        for cid, p_score, int8_s, fp32_s, spec, f1, ok in specs:
            sram = 37824 if ok else 45000
            util, gt_ok, _ = compute_ground_truth_utility(
                int8_sensitivity=int8_s,
                int8_specificity=spec,
                int8_f1=f1,
                flash_bytes=18560,
                sram_arena_bytes=sram,
                fp32_sensitivity=fp32_s,
            )
            evals.append(
                CandidateEvaluation(
                    candidate_id=cid,
                    proxy_score=p_score,
                    ground_truth_utility=util,
                    fp32_sensitivity=fp32_s,
                    int8_sensitivity=int8_s,
                    int8_specificity=spec,
                    int8_f1=f1,
                    flash_bytes=18560,
                    sram_arena_bytes=sram,
                    proxy_feasible=ok,
                    ground_truth_feasible=gt_ok,
                )
            )

        report = compute_fidelity_report(evals)
        assert report.verdict == "PASS"
        assert report.top_k_preservation is True
        assert report.spearman_rho == pytest.approx(1.0)
        assert report.kendall_tau == pytest.approx(1.0)

    def test_goodhart_drift_detected_when_proxy_favors_quantization_fragile_model(self):
        # Proxy rewards high FP32 candidate whose INT8 sensitivity drops below 90%
        # (and > 1.5% PTQ drop) or whose SRAM exceeds 40 KB.
        rows = [
            ("safe-baseline", 0.90, 0.930, 0.938, 0.94, 0.92, 37824, True),
            ("safe-tuned", 0.92, 0.945, 0.950, 0.95, 0.93, 37824, True),
            ("goodhart-fragile", 0.98, 0.860, 0.975, 0.96, 0.89, 37824, True),
            ("goodhart-sram-overflow", 0.96, 0.940, 0.950, 0.95, 0.93, 48000, True),
        ]
        evals = []
        for cid, p_score, int8_s, fp32_s, spec, f1, sram, p_ok in rows:
            util, gt_ok, _ = compute_ground_truth_utility(
                int8_sensitivity=int8_s,
                int8_specificity=spec,
                int8_f1=f1,
                flash_bytes=18560,
                sram_arena_bytes=sram,
                fp32_sensitivity=fp32_s,
            )
            evals.append(
                CandidateEvaluation(
                    candidate_id=cid,
                    proxy_score=p_score,
                    ground_truth_utility=util,
                    fp32_sensitivity=fp32_s,
                    int8_sensitivity=int8_s,
                    int8_specificity=spec,
                    int8_f1=f1,
                    flash_bytes=18560,
                    sram_arena_bytes=sram,
                    proxy_feasible=p_ok,
                    ground_truth_feasible=gt_ok,
                )
            )

        report = compute_fidelity_report(evals)
        assert report.verdict == "DRIFT_DETECTED"
        assert report.top_k_preservation is False
        assert any("failed ground-truth constraints" in r for r in report.reasons)


class TestTwoLoopAuditAndCli:
    """Tests for run_two_loop_audit, report serialization, and CLI --demo."""

    def test_run_two_loop_audit_and_serialization(self):
        candidates = [
            {"candidate_id": "a", "p": 0.90, "s": 0.915, "ch": 64},
            {"candidate_id": "b", "p": 0.93, "s": 0.942, "ch": 64},
            {"candidate_id": "c", "p": 0.91, "s": 0.928, "ch": 64},
            {"candidate_id": "d", "p": 0.55, "s": 0.935, "ch": 128},
        ]

        def proxy_fn(cand: dict, budget: SiliconBudget) -> dict:
            fp = estimate_silicon_footprint(16000, max_conv_channels=cand["ch"], budget=budget)
            return {
                "proxy_score": cand["p"],
                "proxy_feasible": fp["within_flash_budget"] and fp["within_sram_budget"],
            }

        def gt_fn(cand: dict, budget: SiliconBudget) -> dict:
            fp = estimate_silicon_footprint(16000, max_conv_channels=cand["ch"], budget=budget)
            return {
                "fp32_sensitivity": cand["s"] + 0.005,
                "int8_sensitivity": cand["s"],
                "int8_specificity": 0.94,
                "int8_f1": 0.92,
                "flash_bytes": fp["flash_bytes"],
                "sram_arena_bytes": fp["sram_arena_bytes"],
            }

        report = run_two_loop_audit(candidates, proxy_fn, gt_fn)
        assert report.verdict == "PASS"
        assert report.num_candidates == 4

        payload = report.to_dict()
        assert payload["verdict"] == "PASS"
        assert len(payload["evaluations"]) == 4

        md = report.to_markdown()
        assert "# SPARK Two-Loop Fidelity Report" in md
        assert "`PASS`" in md
        assert "locally checked" in md

    def test_cli_demo_writes_reports(self, tmp_path: Path):
        json_path = tmp_path / "fidelity.json"
        md_path = tmp_path / "fidelity.md"

        exit_code = main(["--demo", "--report-json", str(json_path), "--report-md", str(md_path)])
        assert exit_code == 0
        assert json_path.exists()
        assert md_path.exists()

        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert data["verdict"] == "PASS"
        assert data["num_candidates"] == 5
