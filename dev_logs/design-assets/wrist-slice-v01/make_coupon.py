from pathlib import Path

import cadquery as cq

out = Path(__file__).resolve().parent


def rounded_box(length, width, height, radius, origin):
    return (
        cq.Workplane("XY")
        .box(length, width, height, centered=(False, False, False))
        .edges("|Z")
        .fillet(radius)
        .translate(origin)
    )


outer = rounded_box(36, 27, 6, 3, (0, 0, 0))
pocket = rounded_box(21, 16, 5, 1, (7.5, 5.5, 2))
wire_exit = cq.Workplane("XY").box(10, 6, 4, centered=False).translate((27, 10.5, 3))
coupon = outer.cut(pocket.union(wire_exit))
solid = coupon.val()
assert solid.isValid() and len(solid.Solids()) == 1
bounds = solid.BoundingBox()
print(
    f"Valid solid: {bounds.xlen:.2f} x {bounds.ylen:.2f} x {bounds.zlen:.2f} mm, {solid.Volume():.1f} mm^3"
)
cq.exporters.export(coupon, str(out / "wrist-pocket-v01.step"))
cq.exporters.export(
    coupon, str(out / "wrist-pocket-v01.stl"), tolerance=0.05, angularTolerance=0.12
)
