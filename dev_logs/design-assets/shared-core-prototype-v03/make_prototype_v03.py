"""SPARK shared core v03 draft: internal layout on top of v02. Dimensions in mm.

The MPU6050 is the board measured in di03-fit-coupon-v01/TRIAL_01_MEASUREMENTS.md.
Other module sizes are retail-listing nominals, not caliper measurements.
"""

import itertools
import sys
from pathlib import Path

import cadquery as cq

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent / "shared-core-prototype-v02"))
import make_prototype as v2  # noqa: E402
from make_prototype import DOCK, PLATE, SOCKET_DEPTH, SOCKET_R, box, post, slab  # noqa: E402

W, L, H, FLOOR = 76, 88, 17, 3.5  # v02 core: 76 x 85 x 19
IX, IY = W / 2 - 2.5, L / 2 - 2.5  # interior half sizes
PAD, ESP_Z = 6.5, 7.5  # battery/charger seat, MCU seat
LID_POSTS = [(-33, 39), (33, 39), (3.3, -38)]
ESP = (21.3, -12.6)
TP = (-20, 27.2)
BAT = (-18, -15)
BOOST = (-3.2, 20)
IMU = (15.2, 32.5)
IMU_PCB = (15.57, 20.15)  # measured HW-123E
IMU_POCKET = v2.IMU  # 16.3 x 20.5
SW_Y, SW_Z = 28.3, 10.4


def span(x0, x1, y0, y1, z0, z1):
    return box(x1 - x0, y1 - y0, z1 - z0, (x0 + x1) / 2, (y0 + y1) / 2, z0)


def frame(w, ln, h, x, y, z, t=1):
    return box(w + 2 * t, ln + 2 * t, h, x, y, z).cut(box(w, ln, h + 1, x, y, z))


def core():
    b = slab(W, L, H, r=5).cut(slab(W - 5, L - 5, H, FLOOR, 1))
    adds = [
        span(-33.5, -30.5, -37, 8, 3, PAD),
        span(-5.5, -2.5, -37, 8, 3, PAD),  # battery rails
        span(-0.5, 0.7, -IY, 11.5, 3, 12),  # battery side rib
        span(-IX, 0.7, 11.5, 13, 3, 12),  # battery/charger divider
        span(-26, -14, 17, 20, 3, PAD),
        span(-26, -14, 34, 37, 3, PAD),  # charger pads
        span(-30, -28.8, 13, 33, 3, 9),
        span(-11.2, -10, 13, 40, 3, 9),  # charger guides
        span(5.9, 7.1, -IY, 15, 3, 10),  # MCU side rib
        span(12.3, 30.3, -31.5, -28.5, 3, ESP_Z),
        span(12.3, 30.3, 7, 10, 3, ESP_Z),
        span(7.3, 10.8, 16.2, 18.2, 3, 10.5),
        span(31.8, IX, 16.2, 18.2, 3, 10.5),  # MCU end stops
        frame(11.6, 11.1, 2.5, *BOOST, 3),
        frame(*IMU_POCKET[::-1], 2.5, *IMU, 3),
        span(31.4, IX, SW_Y - 5.6, SW_Y + 5.6, 3, 8.4),  # switch shelf and cheeks
        span(31.4, IX, SW_Y - 5.6, SW_Y - 4.5, 3, 12.6),
        span(31.4, IX, SW_Y + 4.5, SW_Y + 5.6, 3, 12.6),
        post(-2.6, 37.5, 3, 1.25, 11),
        post(1.6, 31, 3, 1.25, 11),  # harness S-bend pegs
    ]
    for a in adds:
        b = b.union(a)
    for (x, y), r in zip(LID_POSTS, (4.2, 4.2, 3.2), strict=True):
        b = b.union(post(x, y, 1, r, H - 1)).cut(post(x, y, 6, 1.15, H))
    for x in (-21, 21):  # deeper than v02 so an M2.5 x 8 dock screw cannot bottom out
        b = b.union(post(x, 0, 0, 4, PAD)).cut(post(x, 0, -1, 1.15, 6))
    for x, y in DOCK:
        b = b.cut(post(x, y, -1, SOCKET_R, 1 + SOCKET_DEPTH))
    b = b.cut(span(TP[0] - 5, TP[0] + 5, 40, 46, 7.4, 12.4))  # CHG port
    b = b.cut(span(ESP[0] - 11, ESP[0] + 11, -46, -40, 8.4, 13))  # PROG ports
    b = b.cut(span(-5, 5, 41, 46, 8.5, H + 1))  # harness notch
    b = b.cut(span(35, 39, SW_Y - 2, SW_Y + 2, SW_Z - 1.1, SW_Z + 1.1))  # switch slot
    return b


def core_lid():
    lip = box(W - 5.6, L - 5.6, 1.6, z=-1.5).cut(box(W - 8.6, L - 8.6, 4, z=-2))
    for (x, y), r in zip(LID_POSTS, (4.8, 4.8, 3.8), strict=True):
        lip = lip.cut(post(x, y, -3, r, 3))
    lip = lip.cut(span(-5.5, 5.5, 38, 46, -3, 0))
    lid = slab(W, L, 3, r=5).union(lip)
    for x, y in LID_POSTS:
        lid = lid.cut(post(x, y, -3, 1.45, 8))
    return lid


def wrist():
    b, lid = v2.enclosure(34, 39, 10)
    b = b.union(slab(19.6, 24.6, 3, 2).cut(slab(*IMU_POCKET, 4, 2.5, 0.5)))
    b = b.cut(slab(8, 10, 8, 4, 1, 0, -19))  # harness exit now faces the core
    wings = slab(53, 33, 3, r=5)
    for x in (-22, 22):
        wings = wings.cut(slab(3.5, 26, 6, -1, 1.5, x))
    b = b.union(wings.cut(box(*IMU_POCKET, 1, z=2.5)))
    for y in (-9.45, 9.45):
        lid = lid.union(box(8, 1.2, 5.9, 0, y, -5.8))  # hold-down ribs on the PCB ends
    return b, lid


def parts():  # component envelopes in core coordinates
    x, y = ESP
    esp = (
        box(27.94, 57.15, 1.6, x, y, ESP_Z)
        .union(box(18, 25.5, 3.1, x, y + 22, ESP_Z + 1.6))
        .union(box(24, 30, 3.1, x, y - 13, ESP_Z + 1.6))
    )
    return {
        "battery": slab(34.5, 52.5, 6.2, PAD, 1.5, *BAT),
        "charger": box(17, 28, 1.6, *TP, PAD)
        .union(box(9, 8, 3.2, TP[0], TP[1] + 11.2, PAD + 1.6))
        .union(box(13, 20, 4, TP[0], TP[1] - 3, PAD + 1.6)),
        "mcu": esp,
        "boost": box(11, 10.5, 3, *BOOST, FLOOR),
        "imu (waist)": box(*IMU_PCB[::-1], 3.3, *IMU, FLOOR),
        "switch": box(3.9, 8.7, 3.7, IX - 1.95, SW_Y, SW_Z - 1.85).union(
            box(5, 6, 1, IX - 6.4, SW_Y, SW_Z - 0.5)
        ),
    }


def vol(a, b):
    return a.intersect(b).val().Volume() if a.intersect(b).vals() else 0


def gap(a, b):
    return a.val().distance(b.val())


if __name__ == "__main__":
    c, cl = core(), core_lid()
    w, wl = wrist()
    P = parts()
    printed = {"core": c, "core_lid": cl, "wrist": w, "wrist_lid": wl}
    for n, s in printed.items():
        assert len(s.solids().vals()) == 1 and s.val().isValid(), n
        bb = s.val().BoundingBox()
        print(f"{n:16s} {bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f}")
        cq.exporters.export(s, str(OUT / f"{n}.step"))
        p = (
            s.rotate((0, 0, 0), (1, 0, 0), 180) if n.endswith("lid") else s
        )  # lids print outer face down
        cq.exporters.export(p.translate((0, 0, -p.val().BoundingBox().zmin)), str(OUT / f"{n}.stl"))
    bad = []
    lidup = cl.translate((0, 0, H))
    print("\npart          overlap core/lid   gap to lid")
    for n, s in P.items():
        a, b_ = vol(s, c), vol(s, lidup)
        print(f"{n:13s} {a:7.3f} {b_:7.3f}   {gap(s, lidup):6.2f}")
        if a > 1e-3 or b_ > 1e-3:
            bad.append(n)
    for (n, a), (m, b_) in itertools.combinations(P.items(), 2):
        if vol(a, b_) > 1e-3:
            bad.append((n, m))
    print(
        "battery-charger gap",
        round(gap(P["battery"], P["charger"]), 2),
        "| battery to MCU",
        round(gap(P["battery"], P["mcu"]), 2),
    )
    swollen = slab(34.5, 52.5, 6.2 * 1.2, PAD, 1.5, *BAT)
    assert vol(swollen, lidup) < 1e-3
    # Plug paths: straight run from each receptacle out through the wall.
    for n, s in {
        "CHG": box(9, 6, 3.2, TP[0], 43.5, PAD + 1.6),
        "PROG": box(21, 6, 3.2, ESP[0], -43.5, ESP_Z + 1.6),
    }.items():
        if vol(s, c) > 1e-3:
            bad.append("port " + n)
    assert vol(c, lidup) < 1e-3, "lid lip hits core"
    docked = c.translate((0, 0, PLATE))
    assert vol(docked, v2.carrier(94, 49, 32)) < 1e-3, "dock"
    imu = box(*IMU_PCB, 1.6, z=2.5).union(box(IMU_PCB[0], 17.5, 1.7, z=4.1))
    for pcb, pocket in zip(IMU_PCB, IMU_POCKET, strict=True):
        assert 0.2 <= pocket - pcb <= 0.8, "IMU pocket too tight or too loose"
    wlu = wl.translate((0, 0, 10))
    print(
        "wrist imu overlap",
        round(vol(imu, w), 3),
        round(vol(imu, wlu), 3),
        "| rib to PCB gap",
        round(gap(imu, wlu), 2),
    )
    if vol(imu, w) > 1e-3 or vol(imu, wlu) > 1e-3 or vol(w, wlu) > 1e-3:
        bad.append("wrist")
    # Compare with v02: the measured IMU fits; the battery and charger do not.
    old = v2.build()
    f2 = P["battery"].translate((-18.25 - BAT[0], 0, 0))
    print(
        "v02 control: IMU in wrist pocket overlap",
        round(vol(box(*IMU_PCB, 1.6, z=3), old["wrist"]), 2),
        "mm3; battery side gap in bay",
        round(gap(f2, old["core"]), 2),
        "; charger overlap",
        round(vol(P["charger"], old["core"]), 1),
        "mm3",
    )
    print("PROBLEMS:", bad or "none")
    assert not bad
    # Arm node as worn; module envelopes are named placeholder_* so they are not mistaken for prints.
    wy = 100.5  # keeps v02's 37 mm gap between core and wrist
    placed = {
        "forearm_carrier": v2.carrier(94, 49, 32),
        "core": docked,
        "core_lid": cl.translate((0, 0, PLATE + H)),
        "wrist": w.translate((0, wy, 0)),
        "wrist_lid": wl.translate((0, wy, 10)),
        "placeholder_wrist_imu": imu.translate((0, wy, 0)),
    }
    for n, s in P.items():
        if n != "imu (waist)":
            placed[f"placeholder_{n}"] = s.translate((0, 0, PLATE))
    for (n, a), (m, b_) in itertools.combinations(placed.items(), 2):
        assert vol(a, b_) < 2e-3, f"assembly: {n} overlaps {m}"
    asm = cq.Assembly()
    for n, s in placed.items():
        asm.add(s, name=n, color=cq.Color("steelblue" if n.startswith("placeholder") else "gray"))
    asm.save(str(OUT / "arm_assembly.step"))
    back = cq.importers.importStep(str(OUT / "arm_assembly.step"))
    assert len(back.solids().vals()) == sum(len(s.solids().vals()) for s in placed.values())
    print("assembly", len(placed), "parts,", len(back.solids().vals()), "solids")
