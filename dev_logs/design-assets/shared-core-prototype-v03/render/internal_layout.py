import bpy, sys, json, math
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view as w2c

SRC, OUT = sys.argv[sys.argv.index("--") + 1 :]
W, H = 2800, 1300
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


PLA = mat((0.17, 0.18, 0.20), 0.6)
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


d = Vector((-0.16, -0.34, 0.93)).normalized()
rt = Vector((0, 1, 0)).cross(d).normalized()
up = d.cross(rt)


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


OFF = Vector((112, 8, 0))
A = {}
stl("core")
core = cur[:]
cur = []


def B(x0, x1, y0, y1, z0, z1, m, bev=0):
    return box(x1 - x0, y1 - y0, z1 - z0, (x0 + x1) / 2, (y0 + y1) / 2, z0, m, bev)


# battery 34.5 x 52.5 x 6.2
B(-35.25, -0.75, -41.25, 7.5, 6.5, 12.7, FOIL, 1.4)
B(-34.5, -1.5, 7.2, 11.2, 7.3, 12, TAPE, 0.4)
A["battery"] = (-22, -22, 12.7)
# charger 17 x 28
B(-28.5, -11.5, 13.2, 41.2, 6.5, 8.1, BLUE, 0.3)
B(-24.5, -15.5, 35, 42.4, 8.1, 11.3, CAN, 1)
B(-23, -18, 18, 22, 8.1, 9.4, CHIP)
B(-21, -17, 26, 31, 8.1, 9.4, CHIP)
B(-26, -24, 26, 29, 8.1, 9.2, CAN)
A["charger"] = (-20, 24, 9.4)
# MCU 27.94 x 57.15 + antenna
x, y = 21.3, -12.6
B(x - 13.97, x + 13.97, y - 28.575, y + 28.575, 7.5, 9.1, BLACK, 0.3)
B(x - 9, x + 9, 9.2, 22.1, 9.1, 9.9, BLACK)
B(x - 9, x + 9, -3.4, 9.2, 9.1, 9.9, BLACK)
B(x - 7.9, x + 7.9, -2, 15.6, 9.9, 12.2, CAN, 0.3)
for s_ in (-6.5, 6.5):
    B(x + s_ - 4.5, x + s_ + 4.5, -42.2, -34.8, 9.1, 12.2, CAN, 1)
    B(x + s_ - 1.7, x + s_ + 1.7, -28, -24.5, 9.1, 10.8, CAN)
B(x - 2.5, x + 2.5, -20, -15, 9.1, 10, CHIP)
for s_ in (-1, 1):
    for i in range(22):
        cyl(0.6, 0.12, (x + s_ * 12.7, y - 26.67 + 2.54 * i, 9.15), GOLD)
A["mcu"] = (x + 3, 2, 12.2)
# boost 11 x 10.5 x 3
B(-8.7, 2.3, 14.75, 25.25, 3.5, 4.5, BLUE, 0.2)
B(-7, -2.8, 17.5, 21.7, 4.5, 6.5, CHIP, 0.4)
B(-1.2, 1.2, 18, 20.5, 4.5, 5.4, CHIP)
A["boost"] = (-5, 19.6, 6.5)
# waist IMU 21 x 16 x 3.3
B(5.125, 25.275, 24.715, 40.285, 3.5, 5.1, BLUE, 0.3)
B(13.5, 17.5, 30.5, 34.5, 5.1, 6, CHIP)
for i in range(8):
    cyl(0.55, 0.12, (6.3 + 2.54 * i, 39.2, 5.15), GOLD)
A["imu"] = (17.5, 32, 6)
# switch
B(31.6, 35.5, 23.95, 32.65, 8.55, 12.25, CAN, 0.2)
B(35.5, 38.7, 26, 27.5, 9.7, 11.1, CHIP)
for q in (-2.5, 0, 2.5):
    B(28, 31.6, 28.3 + q - 0.25, 28.3 + q + 0.25, 10.1, 10.7, GOLD)
A["switch"] = (33.5, 28.3, 12.25)
A["prog"] = (28, -43, 11)
A["chg"] = (-20, 43.5, 11)
A["post"] = (3.3, -38, 17)
A["trunk"] = (3.3, -12, 4)
tube(
    [
        (0, 58, 11),
        (0, 45, 10.8),
        (0.9, 37.5, 10.6),
        (-1.4, 31, 10.4),
        (3.3, 24, 9),
        (3.3, 8, 6),
        (3.3, -8, 5.5),
    ],
    CHIP,
    1.15,
)
A["harness"] = (0, 50, 11.8)
coreall = core + cur
cur = []
bpy.ops.wm.stl_import(filepath=f"{SRC}/wrist.stl", global_scale=1, use_scene_unit=False)
add(bpy.context.object, PLA)
bpy.ops.object.shade_smooth_by_angle(angle=math.radians(30))
box(15.57, 20.15, 1.6, 0, 0, 2.5, BLUE, 0.3)
box(4, 4, 0.9, 1, 0, 4.1, CHIP)
box(1.6, 3, 1.6, 3.5, -5.5, 4.1, CHIP)
for i in range(8):
    cyl(0.55, 0.12, (-6.7, -8.89 + 2.54 * i, 4.15), GOLD)
tube([(-6.7, -6, 5), (-3.5, -11.5, 7), (0, -19, 7.5), (0, -34, 7.5)], CHIP, 1.15)
for o in cur:
    o.location = o.location + OFF
A["w_imu"] = OFF + Vector((1, 1, 5))
A["w_exit"] = OFF + Vector((0, -26, 8))
A["w_slot"] = OFF + Vector((22, 6, 3))
A["w_post"] = OFF + Vector((12, 14.5, 10))
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = "ORTHO"
cam.data.clip_end = 5000
cam.data.ortho_scale = 268
cam.matrix_world = (
    Matrix.Translation(d * 1000 + rt * 48 + up * 4) @ Matrix((rt, up, d)).transposed().to_4x4()
)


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

json.dump(
    {n: [(q := w2c(sc, cam, Vector(p))).x * W, (1 - q.y) * H] for n, p in A.items()},
    open(OUT + "/anchors.json", "w"),
)
sc.render.filepath = OUT + "/raw.png"
bpy.ops.render.render(write_still=True)
