"""Marine Building: a shaft, a stepped art deco crown, and a pyramidal copper roof.

What the photographs settled, and the file that settled it:

  the shaft runs uncut to ~72% of the height   26_Marine_Building_05 — the setbacks are all in
                                               the top quarter, not spread up the building. The
                                               batch model had five even steps over 78%, which
                                               is the wrong building
  four shallow setbacks in the crown           26_Marine_Building_02 — each steps in 2-4 m, and
                                               they are asymmetric rather than concentric
  a steep pyramidal roof, pale green copper    26_Marine_Building_02
  a small cylindrical lantern at the apex      26_Marine_Building_02, _05
  a lower wing about half height alongside     26_Marine_Building_05 — the tower does not fill
                                               the footprint; a lower block wraps the corner
  stepped corners rather than square ones      26_Marine_Building_02, _05

26_Marine_Building_11 is historical (1947) and was used only to confirm the massing is
unchanged, which it is. Nothing was measured from it.

The height correction: the LiDAR peak inside the Overture footprint is 143.3 m, but inset the
footprint by 4.8 m and it falls to 97.2 m. The 143 was the glass tower next door leaning into
the polygon. 97.2 matches the published 97.8, so the shaft is built to that and the SPEC entry
was wrong by 46%.
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

H = 97.2                 # corrected: the 143 m in the LiDAR was the neighbour
L, W = 46.0, 37.0        # the tower's own plan, not the whole block
WING_H = 0.46            # the lower wing, as a fraction of H
SHAFT = 0.72             # where the setbacks begin
ROOF = 0.90              # where the pyramid starts


def block(cx, cy, l, w, z0, z1, chamfer=1.8):
    """A prism with its corners cut back, which is how the real piers step."""
    hl, hw = l / 2, w / 2
    c = chamfer
    plan = [(-hl + c, -hw), (hl - c, -hw), (hl, -hw + c), (hl, hw - c),
            (hl - c, hw), (-hl + c, hw), (-hl, hw - c), (-hl, -hw + c)]
    n = len(plan)
    verts = [(cx + px, cy + py, z0) for px, py in plan] + \
            [(cx + px, cy + py, z1) for px, py in plan]
    faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    faces.append(list(range(n, 2 * n)))
    faces.append(list(range(n - 1, -1, -1)))
    me = bpy.data.meshes.new('b')
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new('b', me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


# --- the lower wing, wrapping the east corner. In _05 it is attached to the shaft and runs
# the full depth, not a separate slab standing off it.
block(L * 0.60, 0.0, L * 0.78, W * 1.02, 0.0, H * WING_H, 1.2)

# --- the shaft, rising uncut to the setbacks
block(0, 0, L, W, 0.0, H * SHAFT)

# --- the crown: four shallow setbacks, each stepping in and slightly back
steps = [(0.86, 0.88, 0.0, 0.0), (0.74, 0.78, 1.5, 0.0),
         (0.60, 0.64, 2.5, 0.5), (0.46, 0.50, 3.0, 0.5)]
z = H * SHAFT
span = H * (ROOF - SHAFT) / len(steps)
for kx, ky, ox, oy in steps:
    block(ox, oy, L * kx, W * ky, z, z + span, 1.4)
    z += span

# --- the pyramidal roof, steep, on the last setback
rl, rw = L * 0.46, W * 0.50
apex = H
v = [(3.0 - rl / 2, 0.5 - rw / 2, z), (3.0 + rl / 2, 0.5 - rw / 2, z),
     (3.0 + rl / 2, 0.5 + rw / 2, z), (3.0 - rl / 2, 0.5 + rw / 2, z),
     (3.0, 0.5, apex)]
f = [[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4], [3, 2, 1, 0]]
me = bpy.data.meshes.new('roof'); me.from_pydata(v, [], f); me.update()
bpy.context.scene.collection.objects.link(bpy.data.objects.new('roof', me))

# --- the lantern at the apex
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=2.0, depth=5.0,
                                    location=(3.0, 0.5, apex + 1.0))

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'marine-building'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
lo = min(v.co.z for v in ob.data.vertices)
for v in ob.data.vertices:
    v.co.z -= lo
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  target 52 x 50 x 97.2 m  (LiDAR peak 143.3 was the neighbour)')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 640, 900
w_ = bpy.data.worlds.new('w'); scn.world = w_; w_.use_nodes = True
w_.node_tree.nodes['Background'].inputs[0].default_value = (0.30, 0.34, 0.39, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.62, 0.52, 0.44, 1)
b.inputs['Roughness'].default_value = 0.6
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.2
sun.rotation_euler = (math.radians(52), 0, math.radians(210))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 58

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/mb'
for nm, (az, el, dist) in {'ne': (205, 12, 230), 'crown': (205, 26, 130)}.items():
    a, e = math.radians(az), math.radians(el)
    tgt = Vector((0, 0, H * 0.45)) if nm == 'ne' else Vector((0, 0, H * 0.84))
    cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                    dist * math.sin(e) + tgt.z)
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scn.render.filepath = f'{out}_{nm}.png'
    bpy.ops.render.render(write_still=True)
print('  rendered')

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
