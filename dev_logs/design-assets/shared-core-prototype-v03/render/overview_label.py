import json, sys
from PIL import Image, ImageDraw, ImageFont

src, out = sys.argv[1:]
b = json.load(open(src + "/boxes.json"))
r = Image.open(src + "/raw.png").convert("RGBA")
im = Image.new("RGBA", (r.width + 100, r.height), (245, 243, 238, 255))
im.alpha_composite(r)
d = ImageDraw.Draw(im)
F = lambda s, w="": ImageFont.truetype(f"C:/Windows/Fonts/segoeui{w}.ttf", s)
INK, SUB = (28, 34, 40), (88, 96, 104)
d.text((60, 40), "SPARK shared-core prototype v02: exploded view", font=F(52, "b"), fill=INK)
L = {  # part: (side, title, detail)
    "core_lid": ("l", "Core lid", "76 × 85 × 3 mm"),
    "core": ("l", "Core", "76 × 85 × 19 mm"),
    "forearm_carrier": ("l", "Forearm carrier", "94 × 49 × 5.7 mm"),
    "wrist_lid": ("r", "Wrist lid", "34 × 39 × 3 mm"),
    "wrist": ("r", "Wrist IMU pod", "53 × 39 × 10 mm"),
    "belt_carrier": ("r", "Belt carrier", "94 × 53 × 5.7 mm"),
    "forearm_carrier_curved_R120": ("r", "Curved forearm carrier", "R120, 94 × 49 × 15.3 mm"),
    "waistband_clip": ("r", "Waistband clip", "55 × 56 × 13.7 mm"),
}
for n, (s, t, sub) in L.items():
    x, y = b[n][s]
    k = -1 if s == "l" else 1
    d.line([(x + k * 8, y), (x + k * 48, y)], fill=SUB, width=3)
    for txt, f, c, dy in ((t, F(30, "b"), INK, -20), (sub, F(26), SUB, 16)):
        box = d.textbbox((x + k * 58, y + dy), txt, font=f, anchor="rm" if s == "l" else "lm")
        assert box[0] > 20 and box[2] < im.width - 20, (n, box)
        d.text((x + k * 58, y + dy), txt, font=f, fill=c, anchor="rm" if s == "l" else "lm")
top = 165
d.text((b["core_lid"]["l"][0], top), "Arm assembly", font=F(36, "b"), fill=(20, 60, 90))
d.text(
    (b["belt_carrier"]["l"][0], top),
    "Alternative carriers, same dock",
    font=F(36, "b"),
    fill=(130, 85, 25),
)
d.text(
    (60, im.height - 62),
    "Red lines are the screw axes. Rendered from the v02 STL files; electronics, screws, straps and wiring are not in the CAD. Spacing is illustrative.",
    font=F(26),
    fill=SUB,
)
im.convert("RGB").save(out, optimize=True)
