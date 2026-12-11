"""BC Place: a cable-supported fabric roof held by a ring of raked masts.

Measured:

  footprint   233 x 193 m, long axis at bearing 51 degrees
  bowl        40-55 m      the stadium drum, where most of the mass is
  roof        55-70 m      the membrane, doming towards the centre
  peak        82.5 m       mast tips

What the photographs give: the masts lean markedly outward, so their tips stand clear of the
bowl, and cables run from each tip down to the roof's edge ring and back out to the bowl. The
splay is the whole silhouette -- a crown of spokes round a white dome. Modelled upright they
would read as a fence.
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

# the bowl, sized so the bowl PLUS the mast rake spans the measured 233 x 193
RX, RY = 95.0, 79.0
BOWL = 42.0              # rim height
ROOF_EDGE = 50.0
ROOF_PEAK = 71.0
MAST_TOP = 82.5          # measured
N_MASTS = 36
RAKE = 1.22              # how far out the tips lean, as a multiple of the bowl radius


def tube(a, b, r, name='m', segs=5):
    a, b = Vector(a), Vector(b)
    d = b - a; L = d.length
    if L < 0.2: return None
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=r, depth=L,
                                        location=(a + b) / 2)
    ob = bpy.context.active_object
    ob.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    ob.name = name
    return ob


# --- the bowl: an elliptical drum, slightly battered
bm = bmesh.new()
rows = []
for z, k in ((0.0, 0.92), (BOWL * 0.45, 0.985), (BOWL, 1.0)):
    rows.append([bm.verts.new((math.cos(a) * RX * k, math.sin(a) * RY * k, z))
                 for a in (2 * math.pi * i / 40 for i in range(40))])
for ri in range(len(rows) - 1):
    for i in range(40):
        j = (i + 1) % 40
        bm.faces.new((rows[ri][i], rows[ri][j], rows[ri + 1][j], rows[ri + 1][i]))
me = bpy.data.meshes.new('bowl'); bm.to_mesh(me); bm.free()
bowl = bpy.data.objects.new('bowl', me)
bpy.context.scene.collection.objects.link(bowl)

# --- the roof membrane: a shallow dome on an edge ring, with the radial ribs the fabric shows
bm = bmesh.new()
rings = 5
rows = []
for ri in range(rings + 1):
    t = ri / rings
    rr = 1.0 - t
    z = ROOF_EDGE + (ROOF_PEAK - ROOF_EDGE) * math.sin(t * math.pi / 2)
    rows.append([bm.verts.new((math.cos(a) * RX * 0.93 * rr,
                               math.sin(a) * RY * 0.93 * rr, z))
                 for a in (2 * math.pi * i / 36 for i in range(36))])
for ri in range(rings - 1):
    for i in range(36):
        j = (i + 1) % 36
        bm.faces.new((rows[ri][i], rows[ri][j], rows[ri + 1][j], rows[ri + 1][i]))
apex = bm.verts.new((0, 0, ROOF_PEAK))
for i in range(36):
    bm.faces.new((rows[rings - 1][i], rows[rings - 1][(i + 1) % 36], apex))
me = bpy.data.meshes.new('roof'); bm.to_mesh(me); bm.free()
roof = bpy.data.objects.new('roof', me)
bpy.context.scene.collection.objects.link(roof)

# --- the masts, raked outward, each cable-stayed back to the roof edge
for i in range(N_MASTS):
    a = 2 * math.pi * i / N_MASTS
    bx, by = math.cos(a) * RX * 0.99, math.sin(a) * RY * 0.99
    tx, ty = math.cos(a) * RX * RAKE, math.sin(a) * RY * RAKE
    tube((bx, by, BOWL - 1.0), (tx, ty, MAST_TOP), 1.5, f'mast{i}')
    # the stay inward to the roof's edge ring
    ex, ey = math.cos(a) * RX * 0.72, math.sin(a) * RY * 0.72
    tube((tx, ty, MAST_TOP), (ex, ey, ROOF_EDGE + 6.0), 0.5, f'stay{i}')
    # and the backstay down to the bowl
    tube((tx, ty, MAST_TOP), (math.cos(a) * RX * 1.04, math.sin(a) * RY * 1.04, BOWL * 0.86),
         0.45, f'back{i}')

# --- the compression ring the masts stand on
bm = bmesh.new()
for z in (BOWL - 2.0, BOWL + 2.0):
    pass
bpy.ops.mesh.primitive_torus_add(major_radius=1.0, minor_radius=0.03,
                                 major_segments=48, minor_segments=6,
                                 location=(0, 0, BOWL))
ring = bpy.context.active_object
ring.name = 'ring'
ring.scale = (RX * 1.0, RY * 1.0, 70.0)

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bowl
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'bc-place'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
lo = min(v.co.z for v in ob.data.vertices)
for v in ob.data.vertices:
    v.co.z -= lo
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  target 233 x 193 x 82.5 m')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 980, 580
w = bpy.data.worlds.new('w'); scn.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.26, 0.29, 0.34, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.80, 0.78, 0.74, 1)
b.inputs['Roughness'].default_value = 0.5
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.2
sun.rotation_euler = (math.radians(48), 0, math.radians(200))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 58

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/bc'
for nm, (az, el, dist) in {'eye': (200, 11, 560), 'air': (215, 32, 620), 'plan': (180, 86, 700)}.items():
    a, e = math.radians(az), math.radians(el)
    cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                    dist * math.sin(e) + 18)
    cam.rotation_euler = (Vector((0, 0, 42)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scn.render.filepath = f'{out}_{nm}.png'
    bpy.ops.render.render(write_still=True)
print('  rendered')

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
