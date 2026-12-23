# blender -b -P export.py -- in.glb out.json ref.png
import bpy, bmesh, json, sys, math
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]
src, out, ref = argv[:3]
# 例: left_eye=0.2 tail=0.15 （Decimate の比率）
RATIOS = {k: float(v) for k, v in (a.split('=') for a in argv[3:])}
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene
scene.frame_set(0)
for ob in scene.objects:
    if ob.name in RATIOS:
        m = ob.modifiers.new("dec", "DECIMATE")
        m.ratio = RATIOS[ob.name]
dg = bpy.context.evaluated_depsgraph_get()

def lin2srgb(c):
    return [round(255 * (12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055)) for x in c[:3]]

import struct
_d = open(src, "rb").read()
_j = json.loads(_d[20:20 + struct.unpack_from("<I", _d, 12)[0]])
GLTF_COLORS = {m["name"]: m.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1]) for m in _j["materials"]}
objs = []
for ob in scene.objects:
    if ob.type != "MESH" or ob.name.startswith("Icosphere"):
        continue  # Icosphere は importer が作るボーン表示用の形状
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    me.calc_loop_triangles()
    mw = ev.matrix_world
    tris = []
    for lt in me.loop_triangles:
        mat = me.materials[lt.material_index] if me.materials else None
        # ノード経由だと頂点カラーに繋がった色が取れないので、glTF の baseColorFactor を使う
        col = lin2srgb(GLTF_COLORS.get(mat.name if mat else None, [1, 1, 1]))
        tris.append({"v": [list(mw @ me.vertices[i].co) for i in lt.vertices], "c": col, "m": mat.name if mat else None})
    objs.append({"name": ob.name, "tris": tris})
    ev.to_mesh_clear()
json.dump(objs, open(out, "w"))
for o in objs:
    print(o["name"], len(o["tris"]), {t["m"] for t in o["tris"]}, {tuple(t["c"]) for t in o["tris"]})
# 参照画像（正面やや上から）
lo = [min(v[i] for o in objs for t in o["tris"] for v in t["v"]) for i in range(3)]
hi = [max(v[i] for o in objs for t in o["tris"] for v in t["v"]) for i in range(3)]
print("bbox", lo, hi)
ctr = Vector([(a + b) / 2 for a, b in zip(lo, hi)])
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam
d = 9
cam.location = ctr + Vector((0, -d * math.cos(math.radians(20)), d * math.sin(math.radians(20))))
cam.rotation_euler = (math.radians(70), 0, 0)
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.render.resolution_x = scene.render.resolution_y = 500
scene.render.filepath = ref
bpy.ops.render.render(write_still=True)
