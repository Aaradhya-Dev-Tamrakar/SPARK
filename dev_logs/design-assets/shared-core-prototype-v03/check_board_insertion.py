import sys

sys.path.insert(0, ".")
from make_prototype_v03 import *

c = core()
P = parts()
mcu = P["mcu"].union(
    box(21, 8, 3.2, ESP[0], -41.175 + 4 - 1, ESP_Z + 1.6)
)  # USB shells, assumed 1 mm overhang
chg = P["charger"]


def sweep(name, s, yedge, z, sign, angs):
    # USB end stays at the wall; the far end swings up. sign: +1 USB at +y, -1 at -y
    print(name)
    for a in angs:
        t = s.rotate((0, yedge, z), (1, yedge, z), -sign * a)
        best = min(
            (
                (round(vol(t.translate((0, -sign * b, h)), c), 3), b, h)
                for b in (0, 0.3, 0.8, 1.5, 2.5)
                for h in (0, 0.3, 0.8)
            ),
            key=lambda q: q,
        )
        print("  tilt", a, "least overlap", best)
    a = angs[-1]
    t = s.rotate((0, yedge, z), (1, yedge, z), -sign * a)
    print(
        "  lift out:",
        [round(vol(t.translate((0, -sign * 2.5, h)), c), 2) for h in (0, 1, 2, 4, 8, 12)],
    )
    print("  straight drop:", [round(vol(s.translate((0, 0, h)), c), 2) for h in (0, 1, 2, 4, 6)])


sweep("charger", chg, TP[1] + 14, PAD, 1, (0, 1, 2, 4, 6, 9, 12))
sweep("mcu", mcu, ESP[1] - 28.575, ESP_Z, -1, (0, 0.5, 1, 2, 3, 4))
