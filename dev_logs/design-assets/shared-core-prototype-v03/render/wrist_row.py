import bpy, sys, json, math
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view as w2c

SRC, OUT = sys.argv[sys.argv.index("--") + 1 :]
W, H = 2000, 700
sc = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)


def mat(rgb, rough=0.5, metal=0):
    m = bpy.data.materials.new("m")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


PLA = mat((0.06, 0.065, 0.072), 0.6)
BLUE = mat((0.01, 0.10, 0.33))
BLACK = mat((0.015, 0.015, 0.018))
CAN = mat((0.62, 0.62, 0.60), 0.35, 0.6)
CHIP = mat((0.02, 0.02, 0.022), 0.4)
GOLD = mat((0.75, 0.50, 0.12), 0.35, 0.7)
FOIL = mat((0.60, 0.62, 0.65), 0.4, 0.5)
TAPE = mat((0.85, 0.50, 0.04))
RED = mat((0.6, 0.02, 0.02))
STEEL = mat((0.5, 0.5, 0.52), 0.3, 0.8)
cur = []


def add(o, m):
    o.data.materials.clear()
    o.data.materials.append(m)
    cur.append(o)
    return o


def box(w, l, h, x, y, z, m, bev=0):  # z is the bottom face
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z + h / 2))
    o = bpy.context.object
    o.scale = (w, l, h)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bev:
        b = o.modifiers.new("b", "BEVEL")
        b.width = bev
        b.segments = 3
    return add(o, m)


def cyl(r, h, p, m, axis=None):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=p, vertices=48)
    o = bpy.context.object
    if axis:
        o.rotation_euler = Vector(axis).to_track_quat("Z", "Y").to_euler()
    return add(o, m)


def pads(n, y, span, z):
    for i in range(n):
        cyl(0.55, 0.12, (-span / 2 + span * i / (n - 1), y, z), GOLD)


def stl(n):
    bpy.ops.wm.stl_import(filepath=f"{SRC}/{n}.stl", global_scale=1, use_scene_unit=False)
    o = add(bpy.context.object, PLA)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(30))


d = Vector((-0.38, 0.26, 0.89)).normalized()
rt = Vector((0, 1, 0)).cross(d).normalized()
up = d.cross(rt)


def lid():
    stl("core_lid")


def base():
    stl("core")


def screws():  # M2.5 x 8, x4
    for i in range(4):
        c = up * (15 - 10 * i)
        cyl(1.25, 8, c + rt * 1, STEEL, rt)
        cyl(2.4, 1.8, c - rt * 3.9, STEEL, rt)


def mpu():  # 15 x 20 x 3
    box(15, 20, 1.6, 0, 0, 0, BLUE, 0.3)
    box(4, 4, 0.9, 1, -1, 1.6, CHIP)
    box(3, 1.6, 1.4, -4, 5, 1.6, CHIP)
    box(1.6, 1, 0.6, 4.5, 4, 1.6, CAN)
    pads(8, -8.7, 13, 1.65)


def esp():  # 25 x 50 x 7
    for x in (-11.2, 11.2):
        box(2.4, 46, 2.3, x, 0, 0, CHIP)
    box(25, 50, 1.6, 0, 0, 2.3, BLACK, 0.3)
    box(18, 25.5, 0.8, 0, 11.5, 3.9, BLACK)
    box(15.8, 17.6, 2.3, 0, 8.6, 4.7, CAN, 0.3)
    for x in (-5.5, 5.5):
        box(8.9, 7.3, 3.1, x, -21, 3.9, CAN, 0.8)
    box(3.5, 3.5, 0.9, 0, -10, 3.9, CHIP)
    for x in (-6, 6):
        box(3, 3, 1.5, x, -10, 3.9, CAN)
    for s in (-1, 1):
        for i in range(18):
            cyl(0.5, 0.12, (s * 11.4, -21.5 + 43 * i / 17, 3.95), GOLD)


def tp():  # 15 x 17 x 2
    box(15, 17, 1.1, 0, 0, 0, BLUE, 0.3)
    box(8.9, 5, 1.6, 0, -6.4, 0.4, CAN, 0.6)
    box(4, 5, 0.9, -2, 1.5, 1.1, CHIP)
    box(3, 3, 0.8, 4, 2, 1.1, CHIP)
    pads(4, 7.2, 11, 1.15)


def lipo():  # 32 x 52 x 7
    box(32, 49, 7, 0, -1.5, 0, FOIL, 1.4)
    box(30, 4.5, 5, 0, 23.7, 1, TAPE, 0.5)
    for i, m in enumerate((RED, CHIP)):
        c = bpy.data.curves.new("w", "CURVE")
        c.dimensions = "3D"
        c.bevel_depth = 0.65
        s = c.splines.new("BEZIER")
        s.bezier_points.add(2)
        for bp, p in zip(
            s.bezier_points, ((9 + 3 * i, 25, 3.5), (15 + 3 * i, 29, 4), (18.5 + 2 * i, 16, 4))
        ):
            bp.co = p
            bp.handle_left_type = bp.handle_right_type = "AUTO"
        o = bpy.data.objects.new("w", c)
        sc.collection.objects.link(o)
        add(o, m)


def boost():  # 11 x 10.5, height assumed 3
    box(11, 10.5, 1, 0, 0, 0, BLUE, 0.2)
    box(4.2, 4.2, 2, -2, 0.8, 1, CHIP, 0.4)
    box(2.6, 2.6, 0.9, 3, 1, 1, CHIP)
    pads(3, -4.2, 7, 1.05)


def switch():  # assumed 8.5 x 3.7 x 3.5 body
    box(8.5, 3.7, 3.5, 0, 0, 0, CAN, 0.2)
    box(2, 1.6, 3, -1.6, 0, 3.5, CHIP)
    for x in (-2.5, 0, 2.5):
        box(0.6, 0.4, 3, x, 0, -3, GOLD)


def tube(pts, m, r=0.55):
    c = bpy.data.curves.new("w", "CURVE")
    c.dimensions = "3D"
    c.bevel_depth = r
    sp = c.splines.new("BEZIER")
    sp.bezier_points.add(len(pts) - 1)
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    o = bpy.data.objects.new("w", c)
    sc.collection.objects.link(o)
    add(o, m)


def lid():
    stl("wrist_lid")


def base():
    stl("wrist")


def mpu():  # measured HW-123E, 15.57 x 20.15
    box(15.57, 20.15, 1.6, 0, 0, 0, BLUE, 0.3)
    box(4, 4, 0.9, 1, 0, 1.6, CHIP)
    box(1.6, 3, 1.7, 3.5, -5.5, 1.6, CHIP)
    box(1, 1.6, 0.6, 3.5, 5, 1.6, CAN)
    for i in range(8):
        cyl(0.55, 0.12, (-6.7, -8.89 + 2.54 * i, 1.65), GOLD)


def wires():
    for i, m in enumerate((RED, CHIP, GOLD, BLUE)):
        tube(
            [
                (-3 + 2 * i, 20, 0),
                (-4.2 + 2 * i, 8, 0),
                (-1.8 + 2 * i, -6, 0),
                (-3 + 2 * i, -20, 0),
            ],
            m,
        )


ITEMS = [
    ("lid", lid, 46),
    ("screws", screws, 30),
    ("mpu", mpu, 34),
    ("wires", wires, 32),
    ("base", base, 68),
]
total = sum(i[2] for i in ITEMS)
s = -total / 2
groups = {}
bpy.context.view_layer.update()
for n, f, slot in ITEMS:
    cur = []
    f()
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    pts = [o.matrix_world @ Vector(c) for o in cur for c in o.bound_box]
    if n not in ("screws", "lipo"):
        print(
            "SIZE", n, [round(max(p[i] for p in pts) - min(p[i] for p in pts), 2) for i in range(3)]
        )
    mid = sum(
        ((max(p @ a for p in pts) + min(p @ a for p in pts)) / 2 * a for a in (rt, up)), Vector()
    )
    off = rt * (s + slot / 2) - mid
    s += slot
    for o in cur:
        o.location = o.location + off
    groups[n] = [p + off for p in pts]
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = "ORTHO"
cam.data.clip_end = 5000
cam.data.ortho_scale = total * 1.05
cam.matrix_world = Matrix.Translation(d * 1000) @ Matrix((rt, up, d)).transposed().to_4x4()


def sun(v, e, a):
    l = bpy.data.lights.new("s", "SUN")
    l.energy = e
    l.angle = math.radians(a)
    o = bpy.data.objects.new("s", l)
    o.rotation_euler = (rt * v[0] + up * v[1] + d * v[2]).to_track_quat("Z", "Y").to_euler()
    sc.collection.objects.link(o)


sun((-0.7, 0.9, 1.1), 3.2, 10)
sun((0.9, 0.1, 0.8), 1.0, 30)
w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
bg = w.node_tree.nodes["Background"]
bg.inputs[0].default_value = (1, 1, 1, 1)
bg.inputs[1].default_value = 0.75
sc.render.engine = "CYCLES"
sc.cycles.samples = 24
sc.cycles.use_denoising = True
sc.view_settings.view_transform = "Standard"
sc.render.film_transparent = True
sc.render.resolution_x = W
sc.render.resolution_y = H
sc.render.resolution_percentage = 100
bpy.context.view_layer.update()
b = {}
for n, l in groups.items():
    q = [w2c(sc, cam, v) for v in l]
    X = [a.x * W for a in q]
    Y = [(1 - a.y) * H for a in q]
    b[n] = [min(X), min(Y), max(X), max(Y)]
    assert min(X) > 0 and max(X) < W and min(Y) > 0 and max(Y) < H, n
json.dump(b, open(OUT + "/boxes.json", "w"))
sc.render.filepath = OUT + "/raw.png"
bpy.ops.render.render(write_still=True)
