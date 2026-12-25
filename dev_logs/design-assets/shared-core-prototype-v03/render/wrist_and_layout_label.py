import json
from PIL import Image, ImageDraw, ImageFont

F = lambda s, w="": ImageFont.truetype(f"C:/Windows/Fonts/segoeui{w}.ttf", s)
INK, SUB, PILL, AMB = (24, 26, 30), (82, 88, 96), (44, 45, 48), (150, 82, 10)


def sheet(raw, H, top, title, lines, foot):
    r = Image.open(raw).convert("RGBA")
    im = Image.new("RGBA", (r.width, H), (247, 245, 241, 255))
    im.alpha_composite(r, (0, top))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((18, 40, im.width - 18, H - 115), 30, outline=(190, 188, 184), width=3)
    w = d.textlength(title, font=F(42, "b"))
    d.rounded_rectangle((50, 22, 50 + w + 80, 98), 36, fill=PILL)
    d.text((90, 59), title, font=F(42, "b"), fill="white", anchor="lm")
    for i, l in enumerate(lines):
        d.text((70, 122 + 40 * i), l, font=F(30), fill=INK)
    w = d.textlength(foot, font=F(36, "b")) / 2 + 50
    c = im.width / 2
    d.rounded_rectangle((c - w, H - 93, c + w, H - 21), 36, fill=PILL)
    d.text((c, H - 58), foot, font=F(36, "b"), fill="white", anchor="mm")
    return im, d


# wrist exploded
T = 170
im, d = sheet(
    "wr/raw.png",
    1190,
    T,
    "Wrist IMU Pod — Exploded View (v02 CAD)",
    [
        "The lid and base are the v02 STL geometry. The screws, sensor board and wires are placeholders at the same scale."
    ],
    "PLACEHOLDER PARTS — FIT AND DIMENSIONS UNVALIDATED",
)
b = json.load(open("wr/boxes.json"))
Y = 825
for n, t, sub in [
    ("lid", "Wrist lid", ["34 × 39 × 3 mm", "v02 CAD"]),
    ("screws", "Screws (×4)", ["M2.5 × 8 mm", "length assumed"]),
    ("mpu", "MPU6050 (HW-123E)", ["15.57 × 20.15 mm*", "measured board"]),
    ("wires", "Harness", ["VCC, GND, SDA, SCL", "to forearm core"]),
    ("base", "Wrist base", ["53 × 39 × 10 mm, with strap slots", "v02 CAD"]),
]:
    x = (b[n][0] + b[n][2]) / 2
    d.line([(x, b[n][3] + T + 12), (x, Y - 10)], fill=INK, width=3)
    d.text((x, Y), t, font=F(32, "b"), fill=INK, anchor="ma")
    for i, s in enumerate(sub):
        d.text(
            (x, Y + 48 + 36 * i), s, font=F(27), fill=AMB if "assumed" in s else SUB, anchor="ma"
        )
d.text(
    (70, 1010),
    "* Measured with calipers on December 2, 2026. The v02 pocket is 16.3 × 20.5 mm, so this board fits it.",
    font=F(27),
    fill=AMB,
)
im.convert("RGB").save("wr/out.png", optimize=True)
# internal layout
T = 200
im, d = sheet(
    "in/raw.png",
    1650,
    T,
    "Internal Layout — Draft",
    [
        "Lids removed. The MPU6050 is a measured board. Other sizes are typical retail listings, so measure the real parts before printing."
    ],
    "DRAFT CAD — COLLISION-CHECKED IN SOFTWARE, NOT PRINTED",
)
a = json.load(open("in/anchors.json"))


def lab(n, x, y, t, sub, side):
    px, py = a[n]
    py += T
    k = 1 if side == "r" else -1
    d.line([(x - k * 12, y), (x - k * 50, y), (px, py)], fill=(200, 60, 40), width=3)
    d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=(200, 60, 40))
    an = "lm" if side == "r" else "rm"
    d.text((x, y), t, font=F(30, "b"), fill=INK, anchor=an)
    for i, s in enumerate(sub):
        d.text((x, y + 37 + 33 * i), s, font=F(25), fill=SUB, anchor=an)


d.text((904, 250), "Shared core, 76 × 88 × 17 mm", font=F(34, "b"), fill=INK, anchor="mm")
d.text((2070, 560), "Wrist pod, 53 × 39 × 10 mm", font=F(34, "b"), fill=INK, anchor="mm")
lab("chg", 400, 400, "CHARGE port", ["USB-C, far end"], "l")
lab("charger", 400, 560, "TP4056 charger", ["17 × 28 mm", "rib separates it from battery"], "l")
lab("boost", 400, 730, "5 V boost", ["11 × 10.5 mm"], "l")
lab("trunk", 400, 890, "Wire channel", ["runs between battery and MCU"], "l")
lab(
    "battery",
    400,
    1070,
    "1100 mAh LiPo",
    ["34.5 × 52.5 × 6.2 mm", "on rails, room above to swell"],
    "l",
)
R = 1400
lab("harness", R, 340, "Wrist harness", ["S-bend pegs resist pull"], "r")
lab("imu", R, 480, "MPU6050 seat", ["waist node only"], "r")
lab("switch", R, 620, "Slide switch", ["knob through side wall"], "r")
lab("mcu", R, 800, "ESP32-S3", ["28 × 63 mm with antenna", "antenna ~14 mm from battery"], "r")
lab("post", R, 1150, "Third lid screw", ["replaces two corner posts"], "r")
lab("prog", R, 1310, "PROG ports", ["USB-C ×2"], "r")
R = 2420
lab("w_post", R, 650, "Lid screw post", ["×4"], "r")
lab("w_slot", R, 790, "Strap slot", ["26 mm long"], "r")
lab("w_imu", R, 930, "MPU6050", ["pocket 16.3 × 20.5 mm", "lid ribs hold it down"], "r")
lab("w_exit", R, 1110, "Harness exit", ["moved to face the core"], "r")
im.convert("RGB").save("in/out.png", optimize=True)
