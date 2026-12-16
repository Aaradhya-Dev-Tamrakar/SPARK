# Fusion + AI CAD demo for Sankalpa: session handoff

**Date:** December 16, 2026
**Related:** [#43](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/43) (shared-core v02), [#4](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/4) (bracer CAD, Sankalpa)
**Part:** flat forearm carrier from [`shared-core-prototype-v02`](../design-assets/shared-core-prototype-v02/PROTOTYPE_HANDOFF.md)

## Goal

Sankalpa is learning Fusion 360. Aaradhya is teaching the same part three ways, so Sankalpa can model by hand and also use AI: **manual**, **AI assist** (Sankalpa decides, AI helps) and **AI total** (AI builds, Sankalpa inspects). Aaradhya is rehearsing on their own laptop first.

## Where it stands

| Item | State |
|---|---|
| Claude Code to Fusion connection | Working. Server `http://127.0.0.1:27182/mcp`; Fusion must be open |
| AI total round | Done. Saved in Fusion (cloud) as **`SPARK Dec 16`** |
| Manual round | **Not started. Next step** |
| AI assist round | Not started; needs the manual model |
| AI total prompt in a fresh chat | Not tested. The build session had already read `make_prototype.py` |
| Printing, peg fit in the core | Not tested |

The only copy of the Fusion design is in Fusion's cloud. To rebuild it, run [`forearm_carrier_fusion.py`](../design-assets/shared-core-prototype-v02/forearm_carrier_fusion.py) through the Fusion connection. That file is a tidied copy of the script that built the model; the tidied copy itself has not been run.

## Continue from here

1. Open Fusion and start a Claude Code session in this repo. Ask: "What document is open in Fusion? Don't change anything."
2. Open a new design and save it by hand as `carrier_manual`.
3. Add user parameters in mm: `plate_w` 94, `plate_l` 49, `plate_t` 3.5, `slot_w` 3.5, `slot_l` 33, `peg_d` 4.8, `peg_h` 2.2.
4. Sketch a center rectangle at the origin on XY (`plate_w` × `plate_l`), extrude by `plate_t`, fillet the four vertical corners to 5 mm.
5. Close any open tool and ask AI to "check my plate" (read-only: sizes, constraints, parameters).
6. Add one slot and mirror it, one peg and pattern it, then the screw holes. Check against the table below.
7. Save a copy as `carrier_assist` and run the AI assist prompts.
8. Run the AI total prompt in a fresh chat and a new design, then demo to Sankalpa.

## Part dimensions (mm)

| Feature | Size |
|---|---|
| Plate | 94 × 49 × 3.5, corner radius 5 |
| 2 strap slots | 3.5 × 33, centred at X = ±41, corner radius 1.5 |
| 4 pegs | Ø4.8 × 2.2 tall at (±18, ±18), 0.4 chamfer on top |
| 2 screw holes | Ø2.9 through, at X = ±21, Y = 0 |

**Expected result:** 94 × 49 × 5.7 mm, 15,359.357 mm³, 40 faces, one solid. The AI-built model and `forearm_carrier.step` both measure this. The AI-built model has 14 user parameters, 13 timeline steps and 4 fully constrained sketches.

## Prompts

AI assist:

- "Look at my active design. List unconstrained sketches and hard-coded dimensions. Don't change anything."
- "Explain how to pattern this peg, and let me do it."
- "Add a 0.4 mm chamfer to the four peg tops only. Tell me which feature you added."

AI total:

> Build a forearm carrier in mm with named user parameters and an editable timeline. [paste the dimension table] Then report the overall size, body count and every parameter. Don't save or export.

## Teaching examples: "no errors" is not "correct"

1. **In Fusion, live:** set `plate_w` to 60 mm. Fusion reports no errors, but the strap slots cut into the screw holes. Set it back to 94.
2. **In CadQuery:** set `CURVE_R` to 40 in a scratch copy of `make_prototype.py`. The script prints `checks passed`, but the curved carrier shrinks from 94 to 87 mm wide and the slots remove 2,979 mm³ instead of 1,065 mm³ at R60, gouging the side walls.

**Rule for Sankalpa:** use AI total only for parts they could build and check themselves.

**Open design question:** DI-03 uses a 25.46 mm forearm inner radius, but the curved carrier follows 120 mm. Which radius does SPARK need?

## Fusion crash at 13:49

Fusion crashed around the time AI tried to save the new design by script; the request timed out. The log shows a key press in a text field being handled at the crash. The cause is not established, and the scripted save is not ruled out. Fusion recovered the design, and the measurements above were confirmed again afterwards.

- Save new designs by hand first. Avoid scripted `saveAs`.
- Don't click or type in Fusion while AI is working, and close any open tool first.
- After a timeout, check the state before retrying.
- AI works on the active tab, so name designs early; several `Untitled` tabs are easy to confuse.
