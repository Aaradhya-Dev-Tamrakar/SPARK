# SPARK — Examiner-Style Audit

**Date:** 2026-12-07 · **Scope:** thesis draft (`docs/SPARK_Final_Defense`), training pipeline, firmware, gateway, tests, tracker.
**Method:** source reading, local `uv run pytest` / `uv run ruff check`, and one new offline experiment (Layer 1 gate replay on SisFall, §2). No model was retrained, no Colab used, no repo file other than this one was changed.

---

## 1. Verdict

| Criterion | Score | One-line reason |
|---|---|---|
| Problem & motivation | 7/10 | Real need (elderly, Nepal, low-cost); stated clearly. |
| System design | 7/10 | Gate→INT8 CNN→gateway is coherent and defensible — but the gate as coded defeats it (§2). |
| Implementation | 4/10 | Gateway and training are real; firmware driver, interpreter, transport are stubs. Gate logic fixed in #48. |
| Experimental rigor | 6/10 | Subject-grouped split with leakage asserts, val-tuned thresholds. Single seed, ~4–8 test subjects, no CIs, two non-comparable generations. |
| Results | 4/10 | Best operating point 0.898 sens / 0.762 spec, below own ≥0.90/0.90 target; INT8 costs 8 pts specificity. |
| Thesis writing | 5/10 | Unusually honest, but written as a compliance audit: it argues against its own contribution. |
| Literature | 4/10 | 23 references; background chapter mostly corrects citation metadata rather than positioning the work. |
| **Overall today** | **≈ 5/10 — pass, not memorable** | |
| **Reachable with §4 items 1–5** | **≈ 7.5–8/10** | |

---

## 2. Critical finding: the Layer 1 gate rejected every SisFall fall — **fixed in #48 (`0a97f2e`)**

> **Status (2026-12-07):** gate now triggers on any `|a| ≥ 2.5 g` sample. `tests/test_layer1_gate.py` compiles and runs the C++ host suite and replays SisFall (asserts ≥ 95 % fall pass, ≥ 65 % ADL filter). Docs synced in #49. The analysis below describes the pre-fix code.

Pre-fix, `firmware/main/layer1/gate.cpp:37-49` triggered the CNN only when `|a| ≥ 2.5 g` is held **continuously for > 300 ms**. Fall impacts are short spikes.

Replay of the exact gate logic over all processed SisFall windows (ADXL345 counts / 256 → g; median at rest = 0.999 g, sanity-checked), aggregated per trial:

| | Trials | Any sample ≥ 2.5 g | Gate as coded triggers |
|---|---|---|---|
| FALL | 1,798 | **97.4 %** | **0.0 %** |
| ADL | 2,702 | 28.8 % | 0.0 % |

Longest continuous ≥ 2.5 g run inside fall windows: median 0 ms, p90 50 ms, p99 100 ms. A 300 ms hold is physically unreachable.

- The header's own spec (`gate.h:10`, step 3: "if threshold exceeded → queue window") says trigger on exceedance; step 2's 300 ms belongs to the **skip** condition. The code merged the two.
- `firmware/test/test_gate.cpp` passes because it feeds synthetic sustained-high input; it encodes the bug rather than catching it.
- Caveat: SisFall is waist-mounted; wrist peaks are typically larger but not longer. The conclusion holds.

**Why it matters for examiners:** the gate is the system's headline idea. Fixed, this replay becomes a strong result — "an exceedance gate passes 97.4 % of fall trials while filtering 71 % of ADL trials before the CNN runs" — the first quantitative evidence for the two-layer design. Turn the bug into a gate-calibration section (sweep threshold × hold, report fall-pass vs ADL-filter curve, add a SisFall-replay regression test).

---

## 3. Other findings

### 3.1 Results and method
- **Held-out (Oct, FP32):** default 0.806/0.856, Youden 0.739/0.915, safety 0.898/0.762, AUC 0.927. Thresholds tuned on validation — correct.
- **Quantization (Aug):** INT8 vs FP32 at τ = .3919: specificity −0.080, AUC −0.047. Large for PTQ on a 9.3 k-param model; quantization-aware training should recover most of it.
- **Statistical support:** one seed (`RANDOM_SEED = 42`), GroupShuffleSplit 80/10/10 over 38 subjects → ~4 test subjects in October. No subject-level CIs. Leave-subjects-out CV (e.g. 5-fold grouped) with mean ± CI is the single cheapest rigor upgrade.
- **Literature gap:** many published SisFall numbers come from window-level or random splits where subjects leak across sets. Running your own pipeline on a random split vs your subject split quantifies that inflation and reframes your lower numbers as the honest ones. This is a contribution, not an excuse.
- **No end-to-end metric:** classifier recall hides gate misses (the thesis says this itself). After the gate fix, report system-level sensitivity = gate pass × CNN recall, and false alarms per hour of ADL.

### 3.2 Number provenance (still open)
| Quantity | Values | Sources |
|---|---|---|
| Safety threshold (Oct) | 0.4236 vs 0.4065 | `training/colab_run_output.txt:147` vs `data/processed_sisfall/model/model_config.json` (+ both `evidence/` copies) |
| INT8 model bytes | 18,904 (Aug) vs 18,912 (Oct, in firmware header) | Results ch. §5 |
| Sampling rate | model 100 Hz vs driver ODR target 200 Hz | `prepare_sisfall.py`, `mpu6050.h:51` |
| Test count | thesis: 65 passed; **now 105 passed** | `05_results.tex` vs local run |
| Ruff | thesis: 23 findings; **now 4** (all in `dev_logs/design-assets/shared-core-prototype-v01/make_prototype.py`) | `05_results.tex` vs local run |
| Held-out INT8 metrics for the Oct model | missing | — |

Fix by one rerun on Colab from a pinned commit that writes threshold, split manifest (subject IDs), FP32 and INT8 metrics into a single JSON, then regenerate both tables from it.

### 3.3 Implementation inventory
| Component | Status |
|---|---|
| `layer1/gate.cpp` | Implemented; exceedance trigger fixed in #48 (§2) |
| `comms/output.cpp`, `peak_features.cpp` | Encoding implemented; UART/BLE writes TODO (`output.cpp:98,113`) |
| `drivers/mpu6050.cpp` | Stub — no I2C, returns zeros |
| `tflite/inference.cpp` | Stub — no MicroInterpreter, fixed output |
| `models/spark_cnn_int8.h` | Real 18,912-byte model embedded |
| `data_logger.cpp` | Skeleton |
| Gateway (receiver, storage, server, HTML/PDF report, explainer) | Implemented, ~3 k lines, tested |
| Training (`train_cnn`, `quantize_model`, `evaluate_shap`, `fidelity_verifier`) | Implemented |
| Tests | 105 pytest pass; firmware host tests for gate and wire format |

### 3.4 Thesis framing
- Abstract sentence 1: "SPARK currently provides offline human-fall model artifacts … while its physical wearable pipeline remains incomplete." An examiner's first impression is a list of absences.
- `02_background.tex` closes with "It does not establish novelty, clinical suitability …". Half the background chapter corrects proposal citation metadata — that belongs in an appendix.
- The evidence discipline is a genuine strength; keep it in tables and a limitations section, but let the body state what was built, what was measured and what it means. Write contributions positively and bound them precisely.
- Robotics appendix: keep to a page.

---

## 4. Ranked actions

| # | Action | Needs | Effort | Effect on examiner |
|---|---|---|---|---|
| 1 | ~~Fix gate; add SisFall-replay test~~ (done, #48). Write gate-calibration section with pass/filter curve | Nothing | ½–1 day | Removes a fatal flaw; adds first evidence for the core design |
| 2 | Rewrite abstract, intro contributions and conclusion in a positive, bounded voice; move citation corrections to an appendix | Nothing | 1–2 days | Changes the first five minutes of the defense |
| 3 | One pinned Colab run: 5-fold grouped CV, mean ± CI, split manifest, single threshold, FP32 **and** INT8 metrics, random-split comparison | Colab (≈1–2 CU on T4, unassign at end) | 1 day | Settles provenance; turns low numbers into a methodological finding |
| 4 | Quantization-aware training to close the −0.08 specificity gap | Colab | 1 day | Strengthens the edge-AI claim |
| 5 | Order one ESP32-S3 + MPU6050 (≈ NPR 2,560); real driver + TFLM interpreter; measure latency, arena, current | Parts | 1–2 weeks | Converts "design" to "demonstrated" — the biggest single lift |
| 6 | Ethics approval + 5–10 volunteer scripted-ADL pilot | Approval, parts | Weeks | Makes the Nepal claim real |
| 7 | Freeze enclosure/portal work until #5 lands | — | — | Frees time |

Items 1–2 need no hardware or compute and should be done first.

---

## 5. Not checked

- Thesis chapters 03, 04, 06, 08 and back matter read only partially; no line-by-line claim audit.
- Gateway code read by structure and tests, not reviewed line by line.
- Gate replay is per-trial on 2 s windows of waist-mounted SisFall; it does not model the gate's 10 s queue timeout across trials or wrist placement.
- Fleet-Orchestrator sweeps for this audit returned no output (worker recorded `kind=code`, ignored `--target-repo`, and saved no `result_text`); all findings here are from direct inspection.
