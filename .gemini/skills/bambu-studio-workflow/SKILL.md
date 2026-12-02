---
name: bambu-studio-workflow
description: Validate STL manifolds and slice parts headlessly via Bambu Studio CLI for the Bambu Lab A1 (0.4 mm nozzle) with External Spool TPU 95A profiles, then open .3mf projects for manual Print plate review.
---

# Bambu Studio Workflow (Bambu Lab A1 + TPU 95A)

- Use `tools/bambu_workflow.py` (`inspect`, `verify-stl`, `build-preset`, `slice`, `open`) and see [`docs/BAMBU_A1_TPU_WORKFLOW.md`](../../docs/BAMBU_A1_TPU_WORKFLOW.md) for the end-to-end procedure.
- Always flatten Bambu Studio preset inheritance chains (`inherits` + machine `include` templates) into standalone JSONs before passing `--load-settings` or `--load-filaments` to `bambu-studio.exe`.
- Explicitly set `"curr_bed_type": "Textured PEI Plate"` in the flattened process JSON; otherwise Bambu Studio CLI falls back to `Cool Plate` (`30 °C`) instead of `45 °C` and omits the Textured PEI Z-offset.
- Override stock `Generic TPU @BBL A1` (`240 °C`) for Anycubic TPU 95A Black (`AHTPBK-101` / `SP-0005`, `200–230 °C`): `225 °C` initial / `220 °C` print nozzle, `45 °C` bed, `3.2 mm³/s`, `0.4 mm` retraction, `1.22 g/cm³`, **External Spool** only (never AMS Lite).
- Run `bambu-studio.exe` with `cwd` set to an isolated output directory outside the repository root so `result.json` does not pollute Git.
- Never auto-start a physical print or heat the printer unattended; open the exported `.3mf` in Bambu Studio for visual toolpath review and manual **Print plate** confirmation.
