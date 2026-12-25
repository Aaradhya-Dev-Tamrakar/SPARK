import bpy, sys, json, math
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view as w2c

SRC, OUT = sys.argv[sys.argv.index("--") + 1 :]
W, H = 2400, 1350
sc = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)


def mat(name, rgb, emit=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = 0.55
    return m


LID, BODY, CARR, ALT, LINE = (
    mat("lid", (0.42, 0.50, 0.56)),
    mat("body", (0.07, 0.12, 0.18)),
    mat("carrier", (0.02, 0.30, 0.22)),
    mat("alt", (0.45, 0.30, 0.10)),
    mat("line", (0.7, 0.05, 0.03)),
)

U = Vector((1, 1, 0)).normalized()  # screen right for the camera below
WY = 150
alt = U * 290
# name: (material, exploded position, assembled position or None, un-print rotation)
P = {
    "forearm_carrier": (CARR, (0, 0, 0), (0, 0, 0), None),
    "core": (BODY, (0, 0, 48), (0, 0, 3.5), None),
    "core_lid": (LID, (0, 0, 122), (0, 0, 22.5), None),
    "wrist": (BODY, (0, WY, 0), (0, 99, 0), None),
    "wrist_lid": (LID, (0, WY, 48), (0, 99, 10), None),
    "belt_carrier": (ALT, tuple(alt + Vector((0, 0, 125))), None, None),
    "forearm_carrier_curved_R120": (ALT, tuple(alt + Vector((0, 0, 62))), None, ("X", -90)),
    "waistband_clip": (ALT, tuple(alt), None, ("Y", -90)),
}
anch = {}
for n, (m, pos, asm, rot) in P.items():
    bpy.ops.wm.stl_import(filepath=f"{SRC}/{n}.stl", global_scale=1, use_scene_unit=False)
    o = bpy.context.object
    if rot:
        o.data.transform(Matrix.Rotation(math.radians(rot[1]), 4, rot[0]))
    vs = [v.co for v in o.data.vertices]
    c = [(min(v[i] for v in vs) + max(v[i] for v in vs)) / 2 for i in range(3)]
    if rot:
        o.data.transform(Matrix.Translation((-c[0], -c[1], -c[2])))
    o.location = pos
    o.data.materials.clear()
    o.data.materials.append(m)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(30))
    vs = [v.co for v in o.data.vertices]
    print("PART", n, [round(max(v[i] for v in vs) - min(v[i] for v in vs), 2) for i in range(3)])
    o.visible_shadow = m not in (LID, ALT)
    anch[n] = [o.matrix_basis @ v for v in vs]


def line(x, y, z0, z1):
    bpy.ops.mesh.primitive_cylinder_add(radius=0.35, depth=z1 - z0, location=(x, y, (z0 + z1) / 2))
    bpy.context.object.data.materials.append(LINE)


for x in (-33, 33):
    for y in (-37.5, 37.5):
        line(x, y, 48 + 19, 122)  # core lid screws
for x in (-21, 21):
    line(x, 0, 3.5, 48)  # dock screws
for x in (-12, 12):
    for y in (-14.5, 14.5):
        line(x, WY + y, 10, 48)  # wrist lid screws

el = math.radians(30)
d = Vector((math.cos(el) * math.sqrt(0.5), -math.cos(el) * math.sqrt(0.5), math.sin(el)))
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
sc.collection.objects.link(cam)
sc.camera = cam
cam.data.type = "ORTHO"
cam.data.clip_end = 5000
cam.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
R = cam.rotation_euler.to_matrix()
allv = [v for l in anch.values() for v in l]
xs = [v @ R.col[0] for v in allv]
ys = [v @ R.col[1] for v in allv]
cam.data.ortho_scale = max((max(xs) - min(xs)) * 1.40, (max(ys) - min(ys)) * 1.32 * W / H)
cam.location = (
    R.col[0] * ((max(xs) + min(xs)) / 2) + R.col[1] * ((max(ys) + min(ys)) / 2) + d * 1500
)


def sun(rot, e, ang):
    l = bpy.data.lights.new("s", "SUN")
    l.energy = e
    l.angle = math.radians(ang)
    o = bpy.data.objects.new("s", l)
    o.rotation_euler = [math.radians(a) for a in rot]
    sc.collection.objects.link(o)


sun((35, 10, 75), 1.7, 8)
sun((60, 0, 20), 0.6, 30)
w = bpy.data.worlds.new("w")
sc.world = w
w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
w.node_tree.nodes["Background"].inputs[1].default_value = 0.5
sc.render.engine = "CYCLES"
sc.cycles.samples = 32
sc.cycles.use_denoising = True
sc.view_settings.view_transform = "Standard"
sc.render.film_transparent = True
sc.render.resolution_x = W
sc.render.resolution_y = H
sc.render.resolution_percentage = 100
bpy.context.view_layer.update()
boxes = {}
for n, l in anch.items():
    q = [w2c(sc, cam, v) for v in l]
    X = [a.x * W for a in q]
    Y = [(1 - a.y) * H for a in q]
    L = X.index(min(X))
    Rr = X.index(max(X))
    boxes[n] = dict(l=[X[L], Y[L]], r=[X[Rr], Y[Rr]], top=min(Y), bot=max(Y))
json.dump(boxes, open(OUT + "/boxes.json", "w"))
sc.render.filepath = OUT + "/raw.png"
bpy.ops.render.render(write_still=True)
