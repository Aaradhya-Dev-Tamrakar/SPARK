"""SPARK shared-core packaging mockup. Dimensions in mm, XY against the wearer."""
from pathlib import Path
import cadquery as cq

OUT = Path(__file__).resolve().parent
# Nominal packaging envelopes from DI-03. Hardware fit requires measurement.
IMU = (16.3, 20.5)
CORE = (76, 85)
DOCK_PINS = [(-19, -18), (19, -18), (-12, 20)]
STRAP_GAP = 3.5


def slab(w, l, h, z=0, r=2, x=0, y=0):
    return (cq.Workplane("XY").box(w, l, h, centered=(True, True, False))
            .edges("|Z").fillet(r).translate((x, y, z)))


def post(x, y, z, radius, h):
    return cq.Workplane("XY").center(x, y).circle(radius).extrude(h).translate((0, 0, z))


def enclosure(w, l, h, screw_offset=5):
    base = slab(w, l, h, r=5).cut(slab(w-5, l-5, h, 2.5, 3))
    lid = slab(w, l, 3, r=5)
    for x in (-w/2+screw_offset, w/2-screw_offset):
        for y in (-l/2+screw_offset, l/2-screw_offset):
            base = base.union(post(x, y, 1, 4.2, h-1))
            base = base.cut(post(x, y, 3, 1.15, h))
            lid = lid.cut(post(x, y, -1, 1.45, 5))
    return base, lid


def carrier(width, length, strap):
    plate = slab(width, length, 3.5, r=5)
    # Blind sockets index the core. Two removable screws engage underside bosses.
    for x, y in DOCK_PINS:
        plate = plate.cut(post(x, y, 0.8, 2.75, 4))
    for x in (-21, 21):
        plate = plate.cut(post(x, 0, -1, 1.45, 6))
    if strap:
        for x in (-(width/2-6), width/2-6):
            plate = plate.cut(slab(STRAP_GAP, strap+1, 6, -1, 1.5, x))
    return plate


def build():
    base, lid = enclosure(*CORE, 19)
    for x, y in DOCK_PINS:
        base = base.union(post(x, y, -2.4, 2.4, 3))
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
    belt = carrier(94, 53, 40)
    arm = carrier(94, 49, 32)
    clip = carrier(55, 56, 0)
    clip = clip.union(slab(39, 7, 9, -8, 3, 0, 23))
    clip = clip.union(slab(39, 49, 3, -8, 4, 0, 2))
    clip = clip.union(slab(30, 5, 1.5, -5, 2, 0, -18))
    return dict(core=base, core_lid=lid, wrist=wrist, wrist_lid=wrist_lid,
                forearm_carrier=arm, belt_carrier=belt, waistband_clip=clip)


if __name__ == "__main__":
    parts = build()
    assembly = cq.Assembly()
    for name, shape in parts.items():
        assert len(shape.solids().vals()) == 1 and shape.val().isValid(), name
        for ext in ("step", "stl"):
            cq.exporters.export(shape, str(OUT / f"{name}.{ext}"))
    for name, pos in {"core": (0,0,3.5), "core_lid": (0,0,22.5),
                      "forearm_carrier": (0,0,0), "wrist": (0,99,0),
                      "wrist_lid": (0,99,10)}.items():
        assembly.add(parts[name], name=name, loc=cq.Location(cq.Vector(*pos)))
    assembly.save(str(OUT / "arm_assembly.step"))
