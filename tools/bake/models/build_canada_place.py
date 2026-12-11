"""Canada Place, from the LiDAR for size and the photographs for the sails.

Measured along the pier's own axis, which runs at bearing 62 degrees:

  footprint   523 x 109 m
  south end   -220..-100 m   peaks 91-95 m    the Pan Pacific hotel
  middle      -100..+100 m   peaks 55-56 m    the five sails over a 30 m roof
  north end   +100..+300 m   20-27 m          the terminal and its prow

So the sails stand about 26 m above the roof they sit on, and the hotel at the landward end is
nearly twice their height. That ordering is the silhouette from the water: a tall block, then
five white peaks stepping away from it, then the pier running out to a point.

Each sail is a tensioned fabric cone with concave sides and a mast at the tip, not a smooth
cone -- the inward curve is what makes them read as fabric rather than as tents.
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

PIER_L, PIER_W = 523.0, 109.0
ROOF = 24.0              # the terminal roof. The measured median of 30-37 m in the sail
                         # zone counts the sails' own lower skirts; the roof itself is lower
SAIL_TOP = 56.0          # measured peak of the sails
HOTEL_TOP = 94.9         # measured peak at the landward end
N_SAILS = 5
SAIL_SPACING = 44.0
SAIL_R = 20.5            # each sail spans most of the roof's width, as in the photographs


def sail(x, y, base, top, r):
    """A fabric cone: a ring of ribs drawn in towards a mast, so the sides fall concave."""
    segs, rings = 16, 7
    bm = bmesh.new()
    rows = []
    for ri in range(rings + 1):
        t = ri / rings
        # concave profile: the radius falls away faster than linearly near the top
        rr = r * (1.0 - t) ** 2.1          # sharper fall-off: fabric, not a cone
        zz = base + (top - base) * t
        row = [bm.verts.new((x + math.cos(a) * rr * 1.08,
                             y + math.sin(a) * rr,
                             zz))
               for a in (2 * math.pi * k / segs for k in range(segs))]
        rows.append(row)
    for ri in range(rings):
        a_, b_ = rows[ri], rows[ri + 1]
        for k in range(segs):
            j = (k + 1) % segs
            try:
                bm.faces.new((a_[k], a_[j], b_[j], b_[k]))
            except ValueError:
                pass
    me = bpy.data.meshes.new('sail')
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new('sail', me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


# --- the pier deck, running the full length
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 4.0))
deck = bpy.context.active_object
deck.name = 'pier'
deck.scale = (PIER_L - 60, PIER_W, 8.0)

# --- the terminal building the sails sit on, narrower than the pier
bpy.ops.mesh.primitive_cube_add(size=1, location=(10.0, 0, ROOF / 2 + 4.0))
term = bpy.context.active_object
term.name = 'terminal'
term.scale = (336.0, 50.0, ROOF - 4.0)   # narrower than the pier: promenades run either side

# --- the north prow: the pier narrowing to a point
bm = bmesh.new()
pts = [(PIER_L / 2 - 30, -PIER_W / 2 + 14), (PIER_L / 2 - 30, PIER_W / 2 - 14),
       (PIER_L / 2, 12), (PIER_L / 2, -12)]
vs = [bm.verts.new((px, py, 4.0)) for px, py in pts] + \
     [bm.verts.new((px, py, 22.0)) for px, py in pts]
bm.faces.new(vs[4:8])
for k in range(4):
    j = (k + 1) % 4
    bm.faces.new((vs[k], vs[j], vs[j + 4], vs[k + 4]))
me = bpy.data.meshes.new('prow'); bm.to_mesh(me); bm.free()
prow = bpy.data.objects.new('prow', me)
bpy.context.scene.collection.objects.link(prow)

# --- the five sails, stepping along the middle of the pier
for i in range(N_SAILS):
    x = -(N_SAILS - 1) / 2 * SAIL_SPACING + i * SAIL_SPACING - 6.0
    s = sail(x, 0.0, ROOF - 1.0, SAIL_TOP, SAIL_R)
    # a mast carrying on past the fabric
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.7, depth=6.0,
                                        location=(x, 0, SAIL_TOP + 3.0))

# --- the Pan Pacific at the landward end: a block with a drum tower on it
bpy.ops.mesh.primitive_cube_add(size=1, location=(-196.0, 0, 30.0))
hb = bpy.context.active_object
hb.name = 'hotel-base'
hb.scale = (96.0, 86.0, 60.0)

bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=22.0, depth=38.0,
                                    location=(-186.0, 6.0, 76.0))
ht = bpy.context.active_object
ht.name = 'hotel-tower'

bpy.ops.mesh.primitive_uv_sphere_add(radius=20.0, location=(-186.0, 6.0, 95.0))
hd = bpy.context.active_object
hd.name = 'hotel-dome'
hd.scale = (1.0, 1.0, 0.42)

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = deck
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'canada-place'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
lo = min(v.co.z for v in ob.data.vertices)
for v in ob.data.vertices:
    v.co.z -= lo
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  target {PIER_L:.0f} x {PIER_W:.0f} x {HOTEL_TOP:.0f} m')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 1000, 560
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
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 60

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/cp'
for nm, (az, el, dist) in {'water': (195, 12, 640), 'air': (215, 34, 700), 'plan': (180, 86, 820)}.items():
    a, e = math.radians(az), math.radians(el)
    cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                    dist * math.sin(e) + 20)
    cam.rotation_euler = (Vector((0, 0, 34)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scn.render.filepath = f'{out}_{nm}.png'
    bpy.ops.render.render(write_still=True)
print('  rendered')

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
