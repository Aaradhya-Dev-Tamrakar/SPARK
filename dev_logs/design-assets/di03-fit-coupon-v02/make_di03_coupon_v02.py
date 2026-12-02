"""Generate the SPARK DI-03 TPU 95A fit-test coupon v02 (STEP + STL).

Updates v01 based on physical Trial 01 caliper measurements (MPU6050 HW-123E
measured 20.15 x 15.57 mm vs v01 printed rib-to-rib gap of 15.02 mm):
1. Zone 1 MPU6050 friction-fit pocket widened from 15.5 mm to 16.0 mm
   (20.5 x 16.0 x 4.0 mm, 3.5 mm floor, 0.25 mm lateral retention ribs yielding
   a 15.50 mm nominal rib-to-rib gap, 6.0 mm I2C cable exit).
2. LED diffuser thin-wall window (8.0 x 8.0 mm recess to 0.8 mm membrane).
3. Zone 2 M2.5 screw boss column (9.0 mm OD boss, 2.1 mm x 6.5 mm blind pilot
   hole with 1.0 mm solid bottom floor inside a 13.0 x 16.0 mm inspection bay).
"""

from __future__ import annotations

from pathlib import Path

import cadquery as cq

OUT_DIR = Path(__file__).resolve().parent


def rounded_box(
    length: float,
    width: float,
    height: float,
    radius: float,
    origin: tuple[float, float, float],
) -> cq.Workplane:
    """Create a Z-vertical filleted box anchored at its minimum corner."""
    return (
        cq.Workplane("XY")
        .box(length, width, height, centered=(False, False, False))
        .edges("|Z")
        .fillet(radius)
        .translate(origin)
    )


def build_coupon_v02() -> cq.Workplane:
    """Build the single-solid DI-03 TPU 95A fit-test coupon v02."""
    outer = rounded_box(54.0, 30.0, 7.5, 3.0, (0.0, 0.0, 0.0))

    # Feature 1: Zone 1 MPU6050 pocket (20.5 x 16.0 mm, 3.5 mm floor) + 6.0 mm cable exit.
    imu_pocket = rounded_box(20.5, 16.0, 4.5, 0.8, (4.0, 7.0, 3.5))
    cable_exit = cq.Workplane("XY").box(6.0, 6.0, 3.5, centered=False).translate((-1.0, 12.0, 4.5))

    # Feature 2: LED diffuser window (0.8 mm membrane floor).
    led_window = rounded_box(8.0, 8.0, 7.2, 0.8, (27.0, 11.0, 0.8))

    # Feature 3: Zone 2 M2.5 boss bay (2.0 mm floor) around integral 9.0 mm OD boss.
    boss_bay = rounded_box(13.0, 16.0, 6.0, 1.5, (37.5, 7.0, 2.0))
    boss_column = cq.Workplane("XY").circle(4.5).extrude(7.5).translate((44.0, 15.0, 0.0))
    pilot_hole = cq.Workplane("XY").circle(1.05).extrude(7.0).translate((44.0, 15.0, 1.0))

    # Support-free lateral retention ribs: 0.25 mm inward from y=7.0 and y=23.0 -> 15.50 mm gap.
    rib_south = cq.Workplane("XY").box(12.0, 0.35, 3.7, centered=False).translate((8.25, 6.90, 3.5))
    rib_north = (
        cq.Workplane("XY").box(12.0, 0.35, 3.7, centered=False).translate((8.25, 22.75, 3.5))
    )

    coupon = (
        outer.cut(imu_pocket.union(cable_exit).union(led_window).union(boss_bay))
        .union(boss_column)
        .union(rib_south)
        .union(rib_north)
        .cut(pilot_hole)
    )
    return coupon


def main() -> None:
    """Validate and export STEP + STL files for the DI-03 fit-test coupon v02."""
    coupon = build_coupon_v02()
    solid = coupon.val()
    assert solid.isValid() and len(solid.Solids()) == 1
    bounds = solid.BoundingBox()
    print(
        f"Valid solid: {bounds.xlen:.2f} x {bounds.ylen:.2f} x {bounds.zlen:.2f} mm, "
        f"{solid.Volume():.1f} mm^3"
    )
    cq.exporters.export(coupon, str(OUT_DIR / "di03-fit-coupon-v02.step"))
    cq.exporters.export(
        coupon,
        str(OUT_DIR / "di03-fit-coupon-v02.stl"),
        tolerance=0.05,
        angularTolerance=0.12,
    )


if __name__ == "__main__":
    main()
