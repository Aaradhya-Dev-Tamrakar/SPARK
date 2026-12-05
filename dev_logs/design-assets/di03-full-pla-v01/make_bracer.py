"""DI-03 rigid packaging mockup. Millimetres; Z runs from forearm to wrist."""

from math import sqrt
from pathlib import Path

import cadquery as cq

OUT = Path(__file__).resolve().parent
R = 25.46
WALL = 3.5


def block(x0, x1, y0, y1, z0, z1):
    return cq.Solid.makeBox(x1-x0, y1-y0, z1-z0, cq.Vector(x0, y0, z0))


def bore(x, y, z, radius, depth):
    return cq.Solid.makeCylinder(radius, depth, cq.Vector(x, y, z), cq.Vector(0, 1, 0))


def cuff():
    a, b = R / sqrt(2), (R + WALL) / sqrt(2)
    return (cq.Workplane("XY").moveTo(-b, -b)
            .threePointArc((0, R+WALL), (b, -b)).lineTo(a, -a)
            .threePointArc((0, R), (-a, -a)).close().extrude(145).val())


# Rounded tray and sensor pad sit on the dorsal arc. Trim their undersides
# to keep the entire lumen clear for a cylindrical 160 mm reference mandrel.
shell = cuff()
tray = cq.Workplane(obj=block(-35,35,22,41,0,85)).edges("|Y").fillet(3).val()
sensor = cq.Workplane(obj=block(-14,14,22,34,109,145)).edges("|Y").fillet(3).val()
shell = shell.fuse(tray, sensor, block(-6,6,26,33,80,117))
shell = shell.cut(cq.Solid.makeCylinder(R,146))

# Component envelopes with a continuous wall separating charger and cell.
for bounds in [(-32,-5.5,31,44,3,55), (0,33.5,31,44,26,80),
               (3,21,31,44,3,21), (-8.15,8.15,30.4,36,116,136.5),
               (-3.5,3.5,30.4,32.9,76,117), (-8,2,31,35,75,79),
               (-8,0,31,35,52,77), (-6,4,32,35,16,20)]:
    shell = shell.cut(block(*bounds))

# Ports open through the proximal wall. A flanged plate slides down in a
# transverse groove and is captured by the lid.
shell = shell.cut(block(-27,24,31,43,-1,3.1),
                  block(-29,26,30,43,0.7,2.5))
insert = block(-26.75,23.75,31.2,40.75,0,2.9).fuse(
    block(-28.75,25.75,30.25,40.75,0.95,2.25))
for x in (-18.75,12):
    insert = insert.cut(block(x-5.1,x+5.1,32,37,-1,5))

lid = cq.Workplane(obj=block(-35,35,41,44,0,85)).edges("|Y").fillet(3).val()
for x,z in [(-30,13+50),(-30,78),(-1,8),(28,10)]:
    shell = shell.cut(bore(x,34.5,z,1.05,7))
    lid = lid.cut(bore(x,40.5,z,1.45,5), bore(x,42.7,z,2.6,2))
for z in (34,44):
    lid = lid.cut(block(-22,-19,40.9,43.2,z,z+5))

# Rounded slots cut through thickened strap lands on both flanks.
for start in (12,99):
    for side in (-1,1):
        land = block(22,28,-16,-8,start-3,start+45)
        slot = block(17,32,-14.4,-9.6,start,start+42)
        slot = cq.Workplane(obj=slot).edges("|X").fillet(2.3).val()
        if side < 0:
            land, slot = land.mirror("YZ"), slot.mirror("YZ")
        land = land.cut(cq.Solid.makeCylinder(R + 0.02,146))
        shell = shell.fuse(land).cut(slot)
shell = shell.clean()
parts = {"shell": shell, "lid": lid.clean(), "port-insert": insert.clean()}
for name, part in parts.items():
    assert part.isValid() and len(part.Solids()) == 1, name
    cq.exporters.export(part, str(OUT / f"{name}.step"))
    print_part = part
    if name == "lid":
        print_part = part.rotate((0,0,0),(1,0,0),90)
    if name == "port-insert":
        print_part = part.rotate((0,0,0),(1,0,0),180)
    print_part = print_part.translate((0,0,-print_part.BoundingBox().zmin))
    cq.exporters.export(print_part, str(OUT / f"{name}.stl"), tolerance=0.025)
for a,b in [("shell","lid"),("shell","port-insert"),("lid","port-insert")]:
    assert parts[a].intersect(parts[b]).Volume() < 1e-5, (a,b)
