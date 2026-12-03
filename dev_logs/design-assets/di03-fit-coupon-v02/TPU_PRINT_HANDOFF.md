# DI-03 v02 TPU Print Handoff

**Date:** 2026-12-03  
**Status:** Printed parts observed in user-submitted photos; printer, exact filament batch, drying history, and slicer profile for those physical prints are not confirmed in the photos. Fit and dimensions have not been measured.

## Observations from the photos

- Fine strings span the recessed pockets and bridge between features on both coupons.
- Top faces and upper edges look rough and uneven, with scattered raised or glossy blemishes.
- Side walls look more uniform than the exposed top faces.
- These are visual observations only. The photos do not establish dimensional accuracy, board retention, or the cause of the surface defects.

## Working diagnosis

Stringing is consistent with TPU oozing during travel. Moisture is one candidate; temperature, travel/retraction behavior, speed, and filament path are also candidates. The uneven upper surfaces could involve bridging or top-surface extrusion/cooling. Change one variable at a time so the next print helps distinguish causes.

## Next controlled TPU trial

1. Identify the printer used for this TPU run and confirm the selected printer, nozzle, filament, and process profile before slicing.
2. Record the spool label and whether it was dried, including dryer temperature and duration. The user reports a dryer with a 55 °C TPU setting and a 45 °C PLA setting. These are available settings, not verified manufacturer drying instructions for this particular spool.
3. Dry the TPU separately from PLA printing. If one dryer chamber is serving active PLA spools at 45 °C, do not run the chamber at 55 °C concurrently; finish the PLA run or move TPU to a separate dryer. Follow the spool-specific manufacturer instructions where available.
4. Keep the current validated TPU profile as the baseline. First compare a dry-spool run against the observed stringing. Do not raise nozzle temperature to address roughness until the spool range and profile are confirmed.
5. If strings remain, reduce travel ooze with a small, documented temperature step within the spool rating or adjust travel/retraction only if the printer profile supports it. Avoid aggressive retraction on flexible filament.
6. Inspect bridging and top-surface settings separately after stringing improves. Photograph the same faces under similar lighting and retain the sliced project and report.
7. Then measure the coupon envelope and rib gap with calipers; test the actual MPU6050 board for seating, solder/header clearance, and retention while gently flexed. Record measured values and the component variant.

## Evidence and limits

- **Observed:** the submitted photos show at least two printed coupons with repeated strings and rough top faces.
- **Not established:** which printer produced these pieces, exact TPU brand/batch, moisture content, temperatures, retraction, dimensions, or fit outcome.
- **Not yet tested:** whether drying alone resolves the defects, and whether v02 fits or flexes acceptably with the actual board.
- Preserve the original photos in the user's source location; do not copy personal chat attachments into the public repository. Attach them to the issue only if the user later requests it.

## Related records

- Geometry and fit question: [`make_di03_coupon_v02.py`](make_di03_coupon_v02.py)
- Slicer and thermal baseline: [`../../../docs/BAMBU_A1_TPU_WORKFLOW.md`](../../../docs/BAMBU_A1_TPU_WORKFLOW.md)
- Ongoing issue: [#30](https://github.com/Aaradhya-Dev-Tamrakar/SPARK/issues/30)
