# Session handoff: shared-core v02 (2026-12-05)

**Tracking:** [SPARK issue #43](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/43), milestone Prototype Fit Validation.
**Branch:** `feat/shared-core-v02-#43` (checked out, pushed to `origin` and `aaradhyadt`). No PR opened.
**Evidence state:** CAD generated and checked in software, sliced headlessly, opened in Bambu Studio. Not printed, not fitted, not checked in Preview.

## Scope of this session

1. Searched the design files and latest designs to plan the next iteration (no changes).
2. Built shared-core v02 from the user's requests:
   - Four uniformly spaced dock pegs and sockets instead of three.
   - Parts moved so the core sits flat on the bed.
   - Optional curvature for the hand-sitting part.
   - PLA is the primary material, TPU secondary.
3. Sliced v02 with supports off. The plate fits all eight parts.
4. Committed the v02 work and the AGENTS.md attribution rule.
5. Opened the v02 plate in Bambu Studio for preview.

## Commits

| Commit | Branch | Contents |
|---|---|---|
| `fb2b1c3` | `feat/shared-core-v02-#43` | `feat(hardware): shared-core v02 four-peg dock, support-free PLA plate (#43)`. Source, STL/STEP exports, slice `.3mf`, `PROTOTYPE_HANDOFF.md`. |
| `e8c8944` | `feat/shared-core-v02-#43` | `docs(agents): forbid AI attribution in commits and PRs (#43)`. One line in `AGENTS.md`. |
| `f75c674` | `chore/di03-full-pla-trial-#4` | DI-03 PLA trial, 15 files including an 11 MB G-code file. Pushed, no PR. |

Repo `main` head at the start of this session was `33b1211`.

## Key facts and decisions

- **v02 dock:** four Ø4.8 × 2.2 mm pegs on the carriers, in a 36 × 36 mm square. Matching Ø5.5 × 2.5 mm blind sockets sit in the core underside. Core floor is 3.5 mm.
- **Print orientation:** core, lids, wrist and both flat carriers print flat. The waistband clip prints on its side, 55 mm tall, on a 386 mm² footprint. The optional curved carrier (R120) prints on its end, 49 mm tall, on a 371 mm² footprint.
- **Brim:** the default auto-brim produced none. The print file sets an outer brim of 5 mm explicitly.
- **Slice (supports off):** 1 plate, 3 h 50 min, 109.25 g. These are Bambu Studio estimates, not measured prints.
- **Support diagnosis:** with supports on, the only support (~0.4 g) is under the core, between Z 0.2 and 12.8 mm. That height matches the 12 mm lead-exit window tops, which print as bridges with supports off.
- **Attribution rule:** no `Co-Authored-By` trailers or "Generated with" lines in commits, PRs, issues or comments. The rule is in SPARK `AGENTS.md`. A harness reminder asked for a Claude co-author line; it was rejected and removed from history.
- **Commit tooling:** `sync.bat` mangled a commit message containing parentheses (it became `"feat(hardware):`). Use `sync.ps1` directly for messages with parentheses or spaces. Fixed by amend and force-push with lease.

## Bambu Studio state (not saved, nothing sent to printer)

- The v02 `.3mf` is open. The window title shows `*`, meaning unsaved changes.
- The eight part STLs were opened in the same window. They were probably imported on top of the plate's existing parts, which would duplicate them. Not confirmed; the visible parts in the last screenshot looked like one set, but the right edge of the plate was cut off.
- A second Bambu Studio process (no window title) also started. Not identified.
- The bambu-studio MCP tools are not loaded in this session, so opening was done with `bambu-studio.exe` directly.

## Open items (in priority order)

1. **Decide on the open unsaved plate:** close without saving so the `.3mf` stays as sliced, or leave it open for review.
2. **Preview the sliced `.3mf`:** check the 12 mm lead-exit window bridges on the core, and whether the 5 mm brim holds the tall clip and curved carrier.
3. **Print PLA and measure:** peg fit, screw engagement, clip retention. Record the results on issue #43 and in `PROTOTYPE_HANDOFF.md`.
4. **TPU:** the two tall parts (clip and curved carrier) are a likely TPU risk. They wobble on small footprints, and TPU strings and flexes more. Print them in PLA first to check fit. Not tested.
5. **Open a PR** for `feat/shared-core-v02-#43`, or split the AGENTS.md rule onto its own branch first. Not decided.

## Not done, not requested

- Propagating the AGENTS.md rule into the global CLAUDE.md via Agent-Customization-Sync.
- Fixing four pre-existing ruff errors in `shared-core-prototype-v01/make_prototype.py` (I001, E741 x2, C408).
- Issue #4 (DI-03 TPU bracer) is still open. Its PLA trial is on `chore/di03-full-pla-trial-#4` with no PR.

## Limits of this handoff

- Software checks (validity, watertightness, bed contact, no overlaps, slicer run) are not print evidence.
- The slicing and support-diagnosis scripts live in a session scratch folder, not in the repo. Re-running the slice requires the `tools/bambu_workflow.py` helpers and the preset flow described in the `bambu-studio-workflow` skill.
- Print time and filament figures are slicer estimates.

## Resume

From this repo: `uv run --no-project --with cadquery==2.6.1 --python 3.12 python make_prototype.py` regenerates the v02 parts in `dev_logs/design-assets/shared-core-prototype-v02/`. The script fails if any check does not pass.
