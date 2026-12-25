import json, sys
from PIL import Image, ImageDraw, ImageFont

src, out = sys.argv[1:]
b = json.load(open(src + "/boxes.json"))
r = Image.open(src + "/raw.png").convert("RGBA")
TOP = 215
im = Image.new("RGBA", (r.width, 1310), (247, 245, 241, 255))
im.alpha_composite(r, (0, TOP))
d = ImageDraw.Draw(im)
F = lambda s, w="": ImageFont.truetype(f"C:/Windows/Fonts/segoeui{w}.ttf", s)
INK, SUB, PILL, AMB = (24, 26, 30), (82, 88, 96), (44, 45, 48), (150, 82, 10)
d.rounded_rectangle((18, 40, im.width - 18, 1195), 30, outline=(190, 188, 184), width=3)
d.rounded_rectangle((50, 22, 960, 98), 36, fill=PILL)
d.text(
    (505, 59), "Common Core — Exploded View (v02 CAD)", font=F(42, "b"), fill="white", anchor="mm"
)
d.text(
    (70, 122),
    "The lid and base are the v02 STL geometry. Everything between them is a simplified placeholder block, drawn to the same scale.",
    font=F(30),
    fill=INK,
)
d.text(
    (70, 162),
    "On the arm node the MPU6050 sits in the separate wrist pod; on the waist node it stays with the core.",
    font=F(30),
    fill=INK,
)
L = [
    ("lid", "Enclosure lid", ["76 × 85 × 3 mm", "v02 CAD"]),
    ("screws", "Screws (×4)", ["M2.5 × 8 mm", "length assumed"]),
    ("mpu", "MPU6050", ["IMU", "15 × 20 × 3 mm"]),
    ("esp", "ESP32-S3", ["MCU board", "25 × 50 × 7 mm*"]),
    ("tp", "TP4056", ["charger", "15 × 17 × 2 mm"]),
    ("lipo", "1100 mAh LiPo", ["battery", "32 × 52 × 7 mm"]),
    ("boost", "5 V boost", ["11 × 10.5 mm", "height assumed"]),
    ("switch", "Slide switch", ["on / off", "size assumed"]),
    ("base", "Enclosure base", ["76 × 85 × 19 mm", "v02 CAD"]),
]
Y = 985
prev = 0
for n, t, sub in L:
    x0, y0, x1, y1 = b[n]
    x = (x0 + x1) / 2
    y = y1 + TOP
    d.line([(x, y + 14), (x, Y - 12)], fill=INK, width=3)
    d.text((x, Y), t, font=F(31, "b"), fill=INK, anchor="ma")
    w = d.textlength(t, font=F(31, "b"))
    for i, s in enumerate(sub):
        d.text(
            (x, Y + 46 + 36 * i), s, font=F(27), fill=AMB if "assumed" in s else SUB, anchor="ma"
        )
        w = max(w, d.textlength(s, font=F(27)))
    assert x - w / 2 > prev + 8, (n, x - w / 2, prev)
    prev = x + w / 2
d.text(
    (70, 1130),
    "* Size from the project notes. A 44-pin board needs at least 53.3 mm of pin row, so the real board will be longer. Measure before fitting.",
    font=F(27),
    fill=AMB,
)
d.rounded_rectangle((im.width / 2 - 690, 1217, im.width / 2 + 690, 1289), 36, fill=PILL)
d.text(
    (im.width / 2, 1252),
    "PLACEHOLDER ELECTRONICS — FIT AND DIMENSIONS UNVALIDATED",
    font=F(38, "b"),
    fill="white",
    anchor="mm",
)
im.convert("RGB").save(out, optimize=True)
