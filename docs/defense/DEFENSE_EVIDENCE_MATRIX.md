# SPARK — Defense Evidence Matrix & Viva Readiness Guide

**Issue:** [#55](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/55) · **Prepared:** December 2026  
**Scope:** Maps recurring methodological challenges and examiner Q&A themes observed at IEEE NEPCON 2026 Day 1 (11 December 2026, Kathmandu; private transcript archive retained outside this repository) to SPARK claims, inspected repository artifacts, SHA-256 provenance, `AGENTS.md` evidence tiers, and remaining gaps.  
**Privacy & Citation Rule:** This public document paraphrases conference Q&A themes and cites wall-clock timestamps only. No raw conference transcript text is reproduced here.

---

## 1. Evidence Tier Definitions (`AGENTS.md`)

Every claim in this matrix carries an explicit evidence tier:

- **proposed** — idea, hypothesis, roadmap, or unprinted concept render.
- **specified** — documented design, protocol, or locked contract.
- **implemented** — inspectable source code, CAD script, or exported artifact in the repo.
- **locally checked** — verified by a named software test, replay, or host build (supports only what it exercises).
- **benchmark observation** — offline dataset result naming dataset, split, model artifact, and run identity.
- **physically measured** — measured on identified physical hardware with recorded procedure and uncertainty.

> **Waist-vs-Wrist Boundary:** All SisFall dataset metrics are **waist-mounted** offline benchmark observations. Transfer to a **dorsal wrist-worn** ESP32-S3 + MPU-6050 remains an untested hypothesis until paired human-subject comparison is executed under institutional approval.

---

## 2. NEPCON Examiner Theme → SPARK Evidence Matrix

| # | NEPCON Theme & Timestamp | Examiner Question Pattern (Paraphrased) | Mapped SPARK Claim | Repo File / Artifact Citation & Hash | Evidence Tier | Remaining Gap / Required Action |
|---|---|---|---|---|---|---|
| **M01** | **Headline Metric vs. Measured Endpoint** (`17:45:32`, `17:48:37`) | Challenges whether a classifier demo actually detects real-world accidents/events or only classifies pre-segmented sensor windows. | SPARK's primary goal is human fall detection; current CNN results measure pre-segmented 2 s window classification on waist-mounted SisFall, not end-to-end wearable fall detection. | `docs/SPARK_Final_Defense/Chapters/05_results.tex`; `docs/SPARK_Final_Defense/evidence/source_manifest.json` | **benchmark observation** (window-level) / **proposed** (real-world fall detection) | End-to-end cascade evaluation (Layer 1 gate + Layer 2 CNN + 2 s dedup + false alarms per non-fall hour) is queued in Track T2 (#10) and physical trial validation remains open. |
| **M02** | **Cascade / Multi-Stage Ranking & Gate Losses** (`18:24:25–18:28:01`) | Highlights that strong isolated stage scores can invert or degrade end-to-end; estimated pipeline metrics are weaker than direct measurement. | Layer 1 (`|a| >= 2.5g`) filters trials before Layer 2 INT8 CNN; system sensitivity equals `P(gate pass) × P(CNN fall | gate pass)`, so gate misses are unrecoverable. | `firmware/main/layer1/gate.cpp` (`SHA256: 90c15779...fbd7068`); `tests/test_layer1_gate.py`; `dev_logs/SPARK_EXAMINER_AUDIT.md` | **locally checked** (gate replay: 97.4% of 1,798 fall trials pass, 71.2% of 2,702 ADL trials filtered) | Replace multiplicative assumption with direct raw-trial cascade replay on held-out SisFall (T2, #10). Wrist-placement gate recall remains unmeasured. |
| **M03** | **Dataset Independence & Split Leakage** (`17:43:48–17:50:00`) | Flags single train/test splits and overlapping windows from the same recording/subject inflating reported generalization. | Training pipeline enforces subject-grouped splitting (`GroupShuffleSplit` on 38 SisFall subjects) with leakage assertions. | `training/train_cnn.py` (`SHA256: e9fb82b6...d9601`); `docs/SPARK_Final_Defense/evidence/current_inspection.txt` | **implemented** / **benchmark observation** (single seed 42; ~4–8 test subjects) | Immutable held-out subject ID manifest and subject-clustered bootstrap 95% CIs required (T2, #10). |
| **M04** | **Artifact Provenance & Threshold Reconciliation** (`15:29:10–15:34:00`) | Probes how thresholds were calibrated and whether evaluation artifacts match the deployed system. | Firmware embeds the 18,912-byte October INT8 FlatBuffer (`dd0e8e3d...5a2ea`), not the older August 18,904-byte file (`fd948fa0...c1fb6`). October threshold conflicts between `0.4236` (log) and `0.4065` (config). | `firmware/main/models/spark_cnn_int8.h` (`SHA256: b00e1cba...f5710`); `docs/SPARK_Final_Defense/evidence/model_config.json` (`cf737dd7...3cae`); `october_colab_excerpt.txt` | **locally checked** (byte identity only; **NOT** interpreter execution) | Run paired FP32 vs. INT8 evaluation of the October artifacts with validation-only threshold selection (T2, #10). Note: 89.81% safety sensitivity remains below 90% target. |
| **M05** | **Sampling Rate, Interpolation & Fixed Window Duration** (`12:31–12:44`, `12:42:17`) | Questions whether upsampling/interpolation creates physical frequency information or merely changes preprocessing, and flags high variance on small test sets. | Model preprocessing uses **100 Hz, 200 samples (2.0 s)** from 200 Hz SisFall via decimation; planned firmware logger targets 200 Hz. | `training/data_prep/prepare_sisfall.py` (`SHA256: 6e6aba47...a26e`); `docs/DATA_COLLECTION_PROTOCOL.md`; `firmware/main/drivers/mpu6050.h` | **implemented** (100 Hz prep) / **specified** (200 Hz logger) | Reconcile sensor unit scaling (raw counts vs. physical `g`/`dps`) and anti-aliased 200 Hz → 100 Hz decimation contract (T1, #70). Sampling-rate ablation remains future work. |
| **M06** | **Mathematical Foundations Under Progressive Questioning** (`12:42:44–12:43:31`, `18:05:27–18:08:32`) | Examiners drill step-by-step from headline algorithm names down to core math (e.g., loss definition, entropy, probability assumptions, convergence). | SPARK uses a compact 1D CNN with Asymmetric Focal Loss (`gamma=2.0, alpha=0.75`), Youden's *J* threshold calibration, and input-times-gradient attribution (`X * dP(FALL)/dX`). | `training/train_cnn.py`; `docs/SPARK_Final_Defense/evidence/model_config.json`; `gateway/shap_pipeline/explainer.py` (`bb4451bd...a5a2`) | **implemented** | Team must verbally derive `|a|`, Youden's *J*, focal loss weighting, and input-times-gradient saliency (explicitly distinguishing it from exact Shapley values). |
| **M07** | **Efficiency Claims Need Hardware Measurements** (`15:44:34–15:49:00`, `17:16:20–17:19:40`) | Challenges claims that fewer parameters or "tiny" architectures automatically imply low latency, low energy, or real-time edge operation. | Embedded model file is 18,912 bytes (18.47 KB). Historical laptop OpenVINO timings (0.131 ms CPU / 0.200 ms GPU / 0.383 ms NPU) do **not** establish ESP32-S3 latency. Battery life (8.5–12.2 h nominal at 90–130 mA) is a datasheet `C/I` estimate. | `docs/SPARK_Final_Defense/Chapters/05_results.tex` (`\ref{tab:power_budget}`); `firmware/main/tflite/inference.cpp` (`8fe1000e...90e1`, stub) | **specified** (power budget) / **implemented** (model header bytes) | Implement TFLite Micro `MicroInterpreter` on ESP32-S3, measure tensor arena peak RAM, per-inference latency, total acquisition-to-alert latency, and per-mode current. |
| **M08** | **Physical Domain Features vs. Learned Representations** (`17:25–17:38`) | Shows domain-specific physical features can outperform generic embeddings; challenges whether retrospective fits generalize prospectively. | SPARK pairs a physical magnitude gate (`|a| >= 2.5g`) with a 6-channel raw-IMU 1D CNN. No controlled RF/DT baseline exists yet in the same split. | `firmware/main/layer1/gate.cpp`; `training/train_cnn.py` | **implemented** (gate + CNN) / **proposed** (RF/DT controlled ablation) | Prospective forward/unseen-subject testing and a controlled handcrafted-feature baseline (RF/DT on identical folds) remain open. |
| **M09** | **Dataset Bias & Geographic/Cohort Generalization** (`18:15:27–18:19:21`) | Asks what happens when a model trained on a public/foreign dataset faces biased labels or local Nepalese populations. | SisFall consists of waist-worn recordings (young/older adults, Spain/Colombia cohort), not Nepali elderly wrist-worn falls. `DATA_COLLECTION_PROTOCOL.md` specifies a 34-activity Nepal cohort protocol (`F01–F15`, `D01–D19`). | `docs/DATA_COLLECTION_PROTOCOL.md`; `docs/DATA_COLLECTION_MASTER_PLAN.md`; `training/data_prep/prepare_nepal_cohort.py` | **specified** (protocol) / **proposed** (Nepal cohort collection) | Institutional ethics approval, hardware logger bring-up (`mpu6050.cpp` currently stubbed), and consented volunteer data collection remain open. |
| **M10** | **Explainability Faithfulness & Non-Causal Limits** (`15:02:42–15:07:31`, `18:27:22`) | Probes whether explanations reflect genuine physical causes or spurious correlations, and whether annotators agree. | Gateway computes input-times-gradient saliency (legacy `shap` filename prefix, **not** Shapley values). Fixed 0.8–1.4 s segment receives 31.0% mass vs. 30% duration share — no concentration claim supported. | `training/evaluate_shap.py`; `docs/SPARK_Final_Defense/Figures/shap_attribution_metrics.json`; `gateway/shap_pipeline/explainer.py` | **benchmark observation** (300 fall-labelled + ≤30/ADL windows, August split) | Upgrade to peak-impact-aligned temporal saliency, TP/FP/FN stratification, and channel/segment occlusion faithfulness checks (T2, #10). |
| **M11** | **Verification, Deterministic Guardrails & Abstention** (`12:49:09–12:54:00`) | Highlights value of wrapping probabilistic components with deterministic checks and explicit failure/abstention states. | Wire Format v1 enforces fixed JSON schema; gateway validates payloads and uses explicit peak-feature fallback when raw waveforms are omitted. | `docs/WIRE_FORMAT_v1.md` (`SHA256: 59a71e15...cdb9e`); `gateway/receiver/wire_format.py`; `gateway/server.py` | **implemented** / **locally checked** (software unit tests) | Fault-injected SIL replay (drops, corrupt JSON, burst ADLs, clock wrap) and API hardening tracked in T4 (#71). |
| **M12** | **Uncertainty Reporting & Small-Sample Safeguards** (`12:42:17`, `18:24:25–18:33:37`) | Critiques point-estimate-only reporting without confidence intervals, class-wise errors, or sample-size caveats. | Thesis explicitly flags missing subject-clustered 95% CIs and warns that subgroups with `n < 30` lack sufficient support for ranking. | `docs/SPARK_Final_Defense/Chapters/05_results.tex` | **specified** (statistical policy) | Add subject-clustered bootstrap 95% CIs and per-activity F01–F15 / D01–D19 confusion counts (T2, #10). |
| **M13** | **Trust, Accountability & Lifecycle Governance** (`11:45:17–11:52:29`) | Emphasizes lifecycle auditing (design → train → deploy → monitor → audit) and separating verified evidence from claims. | SPARK maintains `evidence/source_manifest.json` with SHA-256 hashes, immutable tracker logs, and explicit claim tiers in `AGENTS.md`. | `AGENTS.md`; `docs/SPARK_Final_Defense/BackPages/evidence_register.tex`; `dev_logs/SPARK_TRACKER.md` | **implemented** / **specified** | Complete physical device, real BLE transport, and approved volunteer cohort evidence before claiming end-to-end readiness. |

---

## 3. Known Doc/Code Discrepancies Fixed in Track T3 (#55)

1. **`docs/DATA_COLLECTION_PROTOCOL.md`** — Removed obsolete Layer 1 pre-impact gate text (`Δt < 300 ms`) to match #48 (`|a| >= 2.5g` single-sample exceedance).
2. **`docs/team_briefings/AARADHYA_START_HERE.md`** — Updated Layer 1 gate diagram text (removed `Δt < 300ms`) and corrected `gateway/server.py` description from `FastAPI` to stdlib `http.server.ThreadingHTTPServer`.
3. **`AGENT.md`** — Deduplicated §4 skill rows (`autodesk-fusion`, `blender`, `freecad`, `bambu-studio-workflow`) and replaced hardcoded `file:///d:/...` paths with portable relative links.

### Companion Open PRs (December 26, 2026 — Pending Maintainer Review)

- **T1 (#70, PR #74):** `training/sensor_contract.py` + `docs/SENSOR_SCALING_CONTRACT.md` (sensor count/physical-unit and 200→100 Hz decimation contract).
- **T2 (#10, PR #76):** `docs/SPARK_Final_Defense/evidence/october_provenance_manifest.json`, `cascade_replay_report.json`, and `Figures/shap_attribution_metrics.json` (0 Colab CUs, locally checked waist-mounted SisFall benchmarks).
- **T4 (#71, PR #75):** `tools/sil_wearable_emulator.py`, hardened `gateway/server.py`, and `docs/GATEWAY_API_v1.json`.
- **T5 (#72, PR #73):** `dev_logs/design-assets/shared-core-prototype-v03/check_vendor_tolerances.py` + `PRE_ORDER_VENDOR_CHECKLIST.md` + Draft PR #60 audit.

---

## 4. Isolated Viva Q&A Cards (By Team Owner)

### Card A — Aaradhya Dev Tamrakar (ML Pipeline, Gateway & Thesis Architect)

- **Scope:** `training/`, `gateway/shap_pipeline/`, `gateway/server.py`, `docs/SPARK_Final_Defense/`.
- **Q1 (M04 — Provenance):** *Your firmware header holds an 18,912-byte model, but your August INT8 report is 18,904 bytes. Does August prove the firmware model works?*  
  - **Answer:** No. The 18,912-byte header (`dd0e8e3d...5a2ea`) matches `spark_cnn_int8_upgraded.tflite`, not the 18,904-byte August artifact. Byte equality proves identity only, not execution. October INT8 requires its own paired FP32-vs-INT8 evaluation manifest (Track T2, #10).
- **Q2 (M06 — Math):** *Explain Asymmetric Focal Loss and Youden's J without looking at code.*  
  - **Answer:** Focal loss scales cross-entropy by `(1 - p_t)^gamma` to focus updates on hard examples, and `alpha = 0.75` up-weights fall windows to penalize missed falls (false negatives). Youden's `J = Sensitivity + Specificity - 1` selects the operating threshold on the **validation** split only, keeping the test split strictly held out.
- **Q3 (M10 — Explainability):** *You call your figures "SHAP." Did you compute Shapley values?*  
  - **Answer:** No. The `shap` filename prefix is legacy. The gateway computes **input-times-gradient saliency** (`X * dP(FALL)/dX`), which is local sensitivity—not axiomatic Shapley values and not causal proof. Fixed-segment averaging gave 31.0% in 0.8–1.4 s (30% of window duration), so we explicitly do **not** claim temporal impact concentration until peak-impact alignment and occlusion faithfulness checks run.
- **Q4 (M01 — Scope):** *Are you detecting falls in elderly Nepalese wearers?*  
  - **Answer:** Not yet. Current benchmark observations are offline, waist-mounted SisFall 2 s windows. Wrist placement, elderly kinematics, and physical hardware validation are open work.
- **Evidence to Cite:** `docs/SPARK_Final_Defense/evidence/source_manifest.json`, `training/train_cnn.py`, `gateway/shap_pipeline/explainer.py`, `gateway/server.py` (stdlib `ThreadingHTTPServer`).

---

### Card B — Rupesh Kadel (Embedded Firmware — ESP32-S3)

- **Scope:** `firmware/main/`, `firmware/test/`, `docs/WIRE_FORMAT_v1.md`.
- **Q1 (M02 — Layer 1 Gate):** *Why did you remove the 300 ms sustained threshold hold from Layer 1?*  
  - **Answer:** SisFall impact spikes above `2.5g` are brief (median continuous duration 0 ms, p90 50 ms, p99 100 ms). A continuous `> 300 ms` hold rejected **100%** of fall trials (0.0% pass). Switching to single-sample exceedance (`|a| >= 2.5g`, PR #48) passes **97.4%** of fall trials while filtering **71.2%** of ADL trials offline (waist-mounted SisFall).
- **Q2 (M05 — Sampling & Scaling):** *What breaks if you feed 200 Hz raw MPU-6050 counts straight into the 100 Hz SisFall CNN?*  
  - **Answer:** Two mismatches: (1) doubling the sample rate cuts physical window duration in half (200 samples = 1 s instead of 2 s) and shifts frequency content; (2) ADXL345 (`±16g` 13-bit, `0.00390625 g/LSB`) and ITG3200 (`±2000 dps` 16-bit, `0.06103515625 dps/LSB`) differ from MPU-6050 (`2048 LSB/g`, `16.4 LSB/dps`). Both require the physical-unit + anti-aliased decimation contract (Track T1, #70).
- **Q3 (M07 — Stubs & Memory):** *Is the INT8 CNN currently running on the ESP32-S3?*  
  - **Answer:** No. `firmware/main/models/spark_cnn_int8.h` contains the verified 18,912-byte FlatBuffer, but `mpu6050.cpp` and `tflite/inference.cpp` are still stubs. Hardware bring-up must measure real I2C ODR/jitter, TFLite Micro tensor arena peak RAM, per-inference latency, and active/BLE current before claiming edge runtime performance.
- **Q4 (M11 — Wire Format):** *Why doesn't Wire Format v1 send raw waveforms?*  
  - **Answer:** v1 keeps payloads compact (`event_id`, `device_id`, `firmware_version`, `timestamp_ms`, `confidence`, and 6 signed `peak_features` in `g`/`dps`) for reliable BLE GATT notification. Adding raw windows or `layer1_triggered` requires a versioned schema change synchronized across `firmware/` and `gateway/`.
- **Evidence to Cite:** `firmware/main/layer1/gate.cpp`, `tests/test_layer1_gate.py`, `firmware/main/tflite/inference.cpp`, `firmware/main/drivers/mpu6050.cpp`, `docs/WIRE_FORMAT_v1.md`.

---

### Card C — Sankalpa Lamsal (Mechanical CAD, Enclosure & Power Safety)

- **Scope:** `dev_logs/design-assets/`, `docs/BAMBU_A1_TPU_WORKFLOW.md`, `docs/SPARK_Component_Order_Form.xlsx`.
- **Q1 (M07/M09 — Placement & Axis Frame):** *How does wrist mounting affect the ML model?*  
  - **Answer:** SisFall data are waist-mounted; our enclosure mounts on the dorsal wrist (`+X` toward fingertips, `+Y` radial/thumb, `+Z` outward normal). Strap slip, rotation, or loose fit corrupts the sensor frame relative to gravity and impact. Compression sleeve + Velcro retention minimizes skin-motion artifacts, but waist-to-wrist transfer remains a hypothesis to test with paired wrist/waist nodes.
- **Q2 (Evidence Boundary — Renders vs. Fit):** *Does a collision-checked v03 CAD render prove the enclosure fits the hardware?*  
  - **Answer:** No. A CAD render is **proposed/specified** geometry checked in software only. Only the MPU-6050 pocket matches a physically measured board (December 2, 2026); ESP32-S3, TP4056, boost converter, and 603450 LiPo envelopes are retail-listing estimates until physically caliper-measured pre-print (Track T5, #72).
- **Q3 (Safety — Charging & TPU):** *Why two separate USB-C ports and off-body charging?*  
  - **Answer:** Electrical safety lock: one port for ESP32-S3 programming, one for TP4056 + DW01A battery charging. The device must **never** be charged while worn on the body. Printed TPU 95A defects (stringing/rough top surfaces on DI-03 v02) are logged in `TPU_PRINT_HANDOFF.md` with controlled follow-up trials; print settings and fit are never inferred from photos alone.
- **Q4 (BOM & Fasteners):** *Why M2.5 machine screws with hex pockets instead of brass heat-set inserts?*  
  - **Answer:** Captive hex pockets avoid overseas lead times on imported brass inserts while using locally available M2.5 hardware (`NPR 300` in the locked BOM). Screw length and boss clearance remain subject to physical wall-thickness verification.
- **Evidence to Cite:** `dev_logs/design-assets/di03-fit-coupon-v02/TPU_PRINT_HANDOFF.md`, `dev_logs/design-assets/shared-core-prototype-v03/PROTOTYPE_HANDOFF.md`, `docs/SPARK_Component_Order_Form.xlsx`.

---

### Card D — Sonia Thapa (Layer 3 Display Client & Cohort Protocol Logistics)

- **Scope:** Layer 3 display client (consumes `gateway/server.py`), `docs/team_briefings/SONIA_START_HERE.md`, `docs/DATA_COLLECTION_PROTOCOL.md`.
- **Q1 (Architecture — Display Only):** *Why doesn't the mobile client connect directly to the ESP32-S3 over BLE or compute SHAP locally?*  
  - **Answer:** Architecture lock (`AGENT.md` §1): the wearable handles gated sensing and compact INT8 inference; the laptop gateway (`gateway/server.py`, stdlib `ThreadingHTTPServer`) owns BLE ingestion, JSON event storage, attribution fallback/saliency, and HTML/PDF dossiers. The Layer 3 client is **display-only** over local HTTP/SSE.
- **Q2 (M11 — Graceful Degradation):** *What should the UI show when a live event lacks a raw waveform?*  
  - **Answer:** Wire Format v1 omits raw waveforms, so the gateway produces peak-feature attribution fallback, **not** time-series gradient saliency. The UI must display the diagnostic non-causal notice and never present peak bars as causal proof of a fall.
- **Q3 (M09/M12 — Human Cohort Ethics):** *Can volunteers start recording simulated falls right now?*  
  - **Answer:** No. Volunteer recording requires validated acquisition firmware, physical crash-mat safety setup (30 cm mat, two spotters, inclusion/exclusion screening), signed informed consent, and institutional approval. The 34-activity matrix (`F01–F15`, `D01–D19`) in `docs/DATA_COLLECTION_PROTOCOL.md` is **specified**, not yet executed.
- **Q4 (M12 — Alert Triage & False Alarms):** *What does the caregiver see during repeated high-acceleration ADLs?*  
  - **Answer:** Events are triaged by confidence tier (Red `>= 0.85`, Amber `0.75–0.85`, Blue `< 0.75`). Duplicate alarms within the cascade merge window (2 s in T2 replay) are collapsed, and false-alarm rate per non-fall hour must be reported alongside sensitivity once end-to-end tests complete.
- **Evidence to Cite:** `docs/team_briefings/SONIA_START_HERE.md`, `docs/DATA_COLLECTION_PROTOCOL.md`, `gateway/server.py`, `docs/WIRE_FORMAT_v1.md`.
