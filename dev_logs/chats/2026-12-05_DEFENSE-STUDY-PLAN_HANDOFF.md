# Session Handoff — Aaradhya Defense Study Plan

**Date:** 2026-12-05
**Repo:** `F:\Aaradhya-Dev-Tamrakar\SPARK` (branch `main`)
**Owner of the work:** Aaradhya Dev Tamrakar (Project Lead, Systems Architect, gateway and ML)

---

## 1. What was asked

1. Prepare a study plan so Aaradhya can defend the project in terms of coding and decisions. Output as markdown.
2. Save the plan to the repo's `dev_logs/` folder, on `main`.
3. Run ponytail review on the commit (follow-up).
4. Create this handoff for the whole chat.

## 2. What was done

- **Study plan written and committed.**
  - File: `dev_logs/AARADHYA_DEFENSE_STUDY_PLAN.md` (206 lines).
  - Commit: `dcd0ce8` `docs(dev-logs): add Aaradhya defense study plan`.
  - Pushed to both remotes: `Aaradhya-Dev-Tamrakar/SPARK` and `AaradhyaDT/SPARK`. Both are public.
  - First written to `docs/team_briefings/`, then moved to `dev_logs/`. Companion links were fixed to match the new location.
- **Plan contents:**
  - §0: nine briefing-vs-code mismatches (D1–D9).
  - §1: study method.
  - §2: four-week plan with checkpoints (data/model, quantization/edge, gateway/wire/explainability, system decisions and mock defense).
  - §3: decision log (chosen, rejected, reason, evidence).
  - §4: 25 practice questions.
  - §5: daily routine.
  - §6: day-before checklist.
- **Commit method:** `sync.bat` is not on the bash PATH, so `sync.ps1` was run instead via `powershell -NoProfile -ExecutionPolicy Bypass -File ./sync.ps1 -m "..."`. Its checks passed.
  - `sync.ps1` runs `git add -A`. To keep unrelated files out of the commit, the two untracked prototype folders were stashed before the sync and restored after it.
- **No AI attribution** lines were added to the commit, following the user's memory rule.
- **Ponytail review run** on `dcd0ce8`. Findings were reported, not applied (see §4).
- **Ponytail mode** was toggled several times (off, lite, ultra, off, lite, off). The session-start hook now reports `full`.
- **Model** switched to `claude-haiku-5-5` by the user.

## 3. Key findings about the project (from the code and docs)

Briefing or thesis statement vs what the code does:

| ID | Briefing / thesis | Code |
|---|---|---|
| D1 | Gateway is FastAPI | stdlib `http.server.ThreadingHTTPServer` (`gateway/server.py`) |
| D2 | CNN has BatchNorm, sigmoid head | Conv1D(32,k5) → ReLU → MaxPool → Conv1D(64,k3) → ReLU → GAP → Dense(32) → Dense(2, softmax) (`training/train_cnn.py`) |
| D3 | Serial at 921600 baud | default 115200 (`gateway/receiver/receiver.py:159`) |
| D4 | Real-time gradient attribution at gateway (Novelty Claim 3) | Wire v1 sends only 6 `peak_features`; without `raw_window` the explainer falls back to peak features. Gradient path runs only on replay or evaluation data |
| D5 | 87.81% sensitivity, 0.9185 AUC | Latest logged Colab run: AUC 0.9272; sensitivity 0.806 / 0.739 / 0.898 at thresholds 0.50 / 0.56 / 0.42 (`training/colab_run_output.txt`) |
| D6 | Firmware samples at 200 Hz | Model trained on 100 Hz resampled windows. **Not verified** whether firmware inference path downsamples |
| D7 | Payload fits one BLE packet | Doc says 250–350 bytes, needs MTU ≥ 185 or 2–3 packets. GATT UUIDs and MTU still open |
| D8 | "SHAP" | Input × gradient saliency, not Shapley values. Module name is historical |
| D9 | Test counts 56 / 73 | Not re-counted; re-run `uv run pytest` |

Other facts:
- Layer 1 gate: |a| > 2.5 g and 300 ms (`firmware/main/layer1/gate.h`). Creates a recall ceiling for impacts that never cross 2.5 g at the wrist.
- Training: subject-grouped 80/10/10 split, focal loss or balanced class weights, Youden and safety-constrained thresholds (sensitivity ≥ 0.90).
- Quantization: full INT8 post-training, int8 input and output, representative dataset of 200 windows, 18.5 KB model.
- Repo visibility: both remotes are **public**.

## 4. Open items (not done)

1. **Decide where the plan lives.** It is public on both remotes, and §0 and §4 list the project's weak spots. Options: keep it and fix §0 before the defense, or move it to an ignored folder and remove it in a new commit. Removing it from history needs a force-push, which needs the user's explicit OK.
2. **Fix ponytail review finding 2.** Week 2 names `firmware/tools/build_placeholder_model` and `representative_dataset`. Those are functions in `firmware/tools/make_placeholder_model.py`, not files.
3. **Verify D6 before keeping it.** Grep the firmware inference path in `firmware/main/` for a 100 Hz downsample. If it exists, drop D6.
4. **Thesis check (not done).** Confirm whether `docs/SPARK_Final_Defense/` uses the old numbers (D2, D5).
5. **Re-run `uv run pytest` and `uv run ruff check`** to get the real test count (D9).
6. **Untracked folders left alone:** `dev_logs/design-assets/di03-full-pla-v01/` and `scratch/prototype_runs/di03-full-pla-v01/`. Not part of this work; do not commit them with the plan.
7. **Status line** for ponytail not set up. Offered to add it to `C:\Users\Aaradhya\.claude\settings.json`; user did not answer.

## 5. Review findings (dcd0ce8), not yet applied

- **Must fix:** none.
- **Should fix:**
  1. Public exposure of weak spots (see §4.1).
  2. Wrong file paths in Week 2 (see §4.2).
  3. D6 stated as a confirmed mismatch without verification (see §4.3).
- **Verdict given:** decide on 1 first; fix 2 and 3 when convenient.
- **Not checked:** thesis PDF numbers (D2, D5).

## 6. Working rules to keep

- Commit only on user request. Work was committed directly to `main` because the user asked for it there.
- Never add Co-Authored-By or "Generated with" lines to commits or PRs (user memory rule).
- Do not run `git add -A` on this repo without excluding the two untracked prototype folders. Use the stash trick in §2, or stage files by name.
- Use `sync.ps1`, not raw git push, because the repo has a `sync.ps1` gate.
- For a pending decision, ask one question, not a list.

## 7. How to resume

1. Read `dev_logs/AARADHYA_DEFENSE_STUDY_PLAN.md` (committed as `dcd0ce8`).
2. Ask Aaradhya the open decision in §4.1.
3. If approved, apply fixes §4.2 and §4.3, then re-run checks.
4. Work through §4.4 and §4.5 before the next briefing update.
5. Keep ponytail at its current level unless the user changes it.
