"""SPARK shared-core packaging mockup v02. Dimensions in mm, XY against the wearer.

v02 (#43): pegs moved from the core underside to the carriers so every part
prints without supports; four evenly spaced pegs; clip prints on its side.
"""
from pathlib import Path

import cadquery as cq

OUT = Path(__file__).resolve().parent
# Nominal packaging envelopes from DI-03. Hardware fit requires measurement.
IMU = (16.3, 20.5)
CORE = (76, 85)
CORE_FLOOR = 3.5   # v01: 2.5; thickened so the dock sockets stay blind
DOCK = [(x, y) for x in (-18, 18) for y in (-18, 18)]  # 36 x 36 mm square
PEG_R, PEG_H = 2.4, 2.2
SOCKET_R, SOCKET_DEPTH = 2.75, 2.5   # 0.35 mm radial clearance, same as v01
STRAP_GAP = 3.5
PLATE = 3.5
CURVE_R = 120.0    # optional curved forearm carrier; None skips it


def box(w, ln, h, x=0, y=0, z=0):
    return cq.Workplane("XY").box(w, ln, h, centered=(True, True, False)).translate((x, y, z))


def slab(w, ln, h, z=0, r=2, x=0, y=0):
    return box(w, ln, h).edges("|Z").fillet(r).translate((x, y, z))


def post(x, y, z, radius, h):
    return cq.Workplane("XY").center(x, y).circle(radius).extrude(h).translate((0, 0, z))


def peg(x, y, z):
    return (cq.Workplane("XY").center(x, y).circle(PEG_R).extrude(PEG_H)
            .faces(">Z").edges().chamfer(0.4).translate((0, 0, z)))


def enclosure(w, ln, h, screw_offset=5, floor=2.5):
    base = slab(w, ln, h, r=5).cut(slab(w-5, ln-5, h, floor, 3))
    lid = slab(w, ln, 3, r=5)
    for x in (-w/2+screw_offset, w/2-screw_offset):
        for y in (-ln/2+screw_offset, ln/2-screw_offset):
            base = base.union(post(x, y, 1, 4.2, h-1))
            base = base.cut(post(x, y, 3, 1.15, h))
            lid = lid.cut(post(x, y, -1, 1.45, 5))
    return base, lid


def dock_plate(plate):
    """Pegs index the core; two removable screws engage the core's underside bosses."""
    for x, y in DOCK:
        plate = plate.union(peg(x, y, PLATE))
    for x in (-21, 21):
        plate = plate.cut(post(x, 0, -30, 1.45, 60))
    return plate


def carrier(width, length, strap):
    plate = dock_plate(slab(width, length, PLATE, r=5))
    for x in (-(width/2-6), width/2-6):
        plate = plate.cut(slab(STRAP_GAP, strap+1, 6, -1, 1.5, x))
    return plate


def curved_carrier(width, length, strap, r):
    """Constant-thickness band following an arm of radius r, flat landing under the core."""
    band = (cq.Workplane("XZ").circle(r + PLATE).circle(r).extrude(length/2, both=True)
            .translate((0, 0, -r)).intersect(box(width, length, r + PLATE, z=-r)))
    plate = dock_plate(band.union(box(46, length, PLATE)))
    for x in (-(width/2-6), width/2-6):
        plate = plate.cut(slab(STRAP_GAP, strap+1, 60, -50, 1.5, x))
    return plate


def waistband_clip():
    # Full-width constant profile so the clip prints on its side without supports.
    w = 55
    clip = (box(w, 56, PLATE)                     # dock plate
            .union(box(w, 7, 9, 0, 23, -8))       # end wall
            .union(box(w, 49, 3, 0, 2, -8))       # lower jaw
            .union(box(w, 5, 1.5, 0, -18, -5)))   # grip ridge
    clip = dock_plate(clip)
    for x in (-21, 21):
        clip = clip.cut(post(x, 0, -9, 3, 5))     # driver access through the jaw
    return clip


def build():
    base, lid = enclosure(*CORE, 19, floor=CORE_FLOOR)
    for x, y in DOCK:
        base = base.cut(post(x, y, -1, SOCKET_R, 1 + SOCKET_DEPTH))
    for x in (-21, 21):
        base = base.union(post(x, 0, 0, 4, 5.5)).cut(post(x, 0, -1, 1.15, 5))
    # Separate battery and circuit bays. Leave ends open for insulated leads.
    base = base.union(slab(2, 54, 10, 2, 0.8))
    for x in (-19, 17):
        base = base.cut(slab(12, 8, 7, 6, 1, x, -42))
    base = base.cut(slab(10, 8, 10, 10, 1, 0, 42))
    wrist, wrist_lid = enclosure(34, 39, 10)
    # Shallow keyed PCB nest, open toward harness.
    seat = slab(IMU[0]+4, IMU[1]+4, 3, 2).cut(slab(*IMU, 4, 2, 0.5))
    wrist = wrist.union(seat).cut(slab(8, 10, 8, 4, 1, 0, 19))
    wings = slab(53, 33, 3, r=5)
    for x in (-22, 22):
        wings = wings.cut(slab(STRAP_GAP, 26, 6, -1, 1.5, x))
    wrist = wrist.union(wings)
    parts = {"core": base, "core_lid": lid, "wrist": wrist, "wrist_lid": wrist_lid,
             "forearm_carrier": carrier(94, 49, 32), "belt_carrier": carrier(94, 53, 40),
             "waistband_clip": waistband_clip()}
    if CURVE_R:
        parts[f"forearm_carrier_curved_R{CURVE_R:g}"] = curved_carrier(94, 49, 32, CURVE_R)
    return parts


# Parts that print in a different orientation from the assembly: (axis, degrees).
PRINT_ROTATION = {"waistband_clip": ((0, 1, 0), 90)}
if CURVE_R:
    PRINT_ROTATION[f"forearm_carrier_curved_R{CURVE_R:g}"] = ((1, 0, 0), 90)


def print_pose(name, shape):
    if name in PRINT_ROTATION:
        axis, deg = PRINT_ROTATION[name]
        shape = shape.rotate((0, 0, 0), axis, deg)
    bb = shape.val().BoundingBox()
    return shape.translate((0, 0, -bb.zmin))


def bed_contact(shape):
    """Area of downward faces lying on z = 0."""
    return sum(f.Area() for f in shape.faces("<Z").vals()
               if abs(f.Center().z) < 1e-6)


if __name__ == "__main__":
    assert PEG_H < SOCKET_DEPTH < CORE_FLOOR and PEG_R < SOCKET_R
    parts = build()
    assembly = cq.Assembly()
    for name, shape in parts.items():
        assert len(shape.solids().vals()) == 1 and shape.val().isValid(), name
        cq.exporters.export(shape, str(OUT / f"{name}.step"))
        printed = print_pose(name, shape)
        cq.exporters.export(printed, str(OUT / f"{name}.stl"))
        bb = printed.val().BoundingBox()
        print(f"{name:34s} {bb.xlen:6.1f} x {bb.ylen:6.1f} x {bb.zlen:5.1f} mm  "
              f"bed contact {bed_contact(printed):7.0f} mm^2")
    # v01 put the core on its pegs; v02 must sit flat with a full floor on the bed.
    assert bed_contact(parts["core"]) > 0.9 * CORE[0] * CORE[1], "core not flat on bed"
    # Docked parts must not overlap: pegs sit inside sockets with clearance.
    docked = parts["core"].translate((0, 0, PLATE))
    for name in ("forearm_carrier", "belt_carrier", "waistband_clip"):
        overlap = parts[name].intersect(docked).val().Volume()
        assert overlap < 1e-3, f"{name} interferes with core: {overlap:.3f} mm^3"
    for name, pos in {"core": (0, 0, PLATE), "core_lid": (0, 0, PLATE + 19),
                      "forearm_carrier": (0, 0, 0), "wrist": (0, 99, 0),
                      "wrist_lid": (0, 99, 10)}.items():
        assembly.add(parts[name], name=name, loc=cq.Location(cq.Vector(*pos)))
    assembly.save(str(OUT / "arm_assembly.step"))
    print("checks passed")
