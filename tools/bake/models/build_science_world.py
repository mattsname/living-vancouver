"""Science World, from the LiDAR for size and the photographs for character.

  footprint   100 x 92 m          measured
  sphere      53 m across         measured above 25 m
  base        98 x 88 m, 12-20 m  where the mass sits
  peak        52.4 m              measured

What the photographs settle, which no measurement would have:

  - It is a sphere, not a dome. Truncated about a fifth of the way up, so the equator is its
    widest point and reads well clear of the roof. A hemisphere was the first mistake.
  - The sphere sits at the north end of the base, overhanging the water, not centred on it.
  - The base is a low polygonal drum with a flat stepped roof, two storeys, not a tapered cone.
  - A red drum rings the sphere where it meets the roof: the signage band.
  - Outriggers splay from the roof up to the sphere's lower third.
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

R = 26.5                 # sphere radius
PEAK = 52.4
CENTRE = PEAK - R        # 25.9 m, so the crown lands on the measured peak
CUT = 11.0               # world z where the sphere stops; well below its equator
BASE_H = 14.0
SPHERE_N = 11.0          # how far north of the base centre the sphere sits


LOBE_X = -12.0


def ico(radius, cut_world, cz, subdiv=3):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdiv, radius=radius, location=(0, 0, 0))
    ob = bpy.context.active_object
    bm = bmesh.new(); bm.from_mesh(ob.data)
    for v in list(bm.verts):
        if v.co.z < cut_world - cz:
            bm.verts.remove(v)
    bm.to_mesh(ob.data); bm.free()
    ob.location = (LOBE_X, SPHERE_N, cz)
    return ob


# --- the geodesic lattice
dome = ico(R, CUT, CENTRE)
dome.name = 'lattice'
wf = dome.modifiers.new('wire', 'WIREFRAME')
wf.thickness = 0.85
wf.use_replace = True
wf.use_even_offset = True

# --- glazing inside the lattice
skin = ico(R - 0.5, CUT + 0.2, CENTRE)
skin.name = 'skin'

# --- the signage drum where the sphere meets the roof
bpy.ops.mesh.primitive_cylinder_add(vertices=26, radius=1.0, depth=4.2,
                                    location=(LOBE_X, SPHERE_N, BASE_H + 1.4))
band = bpy.context.active_object
band.name = 'band'
rb = math.sqrt(max(R * R - (CUT - CENTRE) ** 2, 1.0)) + 1.2
band.scale = (rb, rb, 1.0)

# --- the podium, traced from the aerial: a circular lobe with the sphere on it, fused to a
# rectangular wing running east. A single drum was the third mistake -- the plan is two shapes.
LOBE_R = 35.0            # the circular lobe, 70 m across, carrying the sphere
WING_W, WING_L = 42.0, 84.0   # the rectangular wing, deeper north-south than it is wide
WING_X = 32.0            # its centre, east of the lobe, so the two overlap into one shape
LOBE_X = -12.0           # the lobe sits west of centre; together they span the measured 100 m

bpy.ops.mesh.primitive_cylinder_add(vertices=30, radius=LOBE_R, depth=BASE_H,
                                    location=(LOBE_X, SPHERE_N * 0.45, BASE_H / 2))
lobe = bpy.context.active_object
lobe.name = 'lobe'
lobe.scale = (1.0, 0.96, 1.0)

bpy.ops.mesh.primitive_cube_add(size=1, location=(WING_X, SPHERE_N * 0.1, BASE_H / 2))
wing = bpy.context.active_object
wing.name = 'wing'
wing.scale = (WING_W, WING_L, BASE_H)

# the wing's sawtooth roof: ridges running across it, which is what reads from the air
for i in range(6):
    y = -WING_L / 2 + 6.0 + i * 10.4
    bpy.ops.mesh.primitive_cube_add(size=1,
        location=(WING_X, SPHERE_N * 0.1 + y, BASE_H + 1.3))
    r = bpy.context.active_object
    r.name = f'sawtooth{i}'
    r.scale = (WING_W * 0.92, 4.2, 2.6)
    r.rotation_euler = (math.radians(14), 0, 0)

# a parapet ring on the lobe, so the roof is not a blank lid
bpy.ops.mesh.primitive_cylinder_add(vertices=30, radius=LOBE_R * 0.93, depth=2.2,
                                    location=(LOBE_X, SPHERE_N * 0.45, BASE_H + 0.9))
cap = bpy.context.active_object
cap.name = 'parapet'
cap.scale = (1.0, 0.96, 1.0)

# --- the west entrance, a low glazed box on the far side of the lobe
bpy.ops.mesh.primitive_cube_add(size=1, location=(LOBE_X - 26.0, -22.0, 5.5))
w1 = bpy.context.active_object
w1.name = 'entry'
w1.scale = (22.0, 24.0, 11.0)

# --- outriggers: struts splaying from the roof up to the sphere's lower third
ring = []
for i in range(8):
    a = math.radians(22.5 + i * 45)
    x0, y0 = LOBE_X + math.cos(a) * (LOBE_R * 0.88), SPHERE_N * 0.45 + math.sin(a) * (LOBE_R * 0.84)
    x1, y1 = LOBE_X + math.cos(a) * (rb * 0.72), SPHERE_N + math.sin(a) * (rb * 0.72)
    z1 = CUT + 5.0
    d = Vector((x1 - x0, y1 - y0, z1 - BASE_H))
    L = d.length
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.6, depth=L,
                                        location=((x0 + x1) / 2, (y0 + y1) / 2, (BASE_H + z1) / 2))
    s = bpy.context.active_object
    s.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    ring.append(s)

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = dome
bpy.ops.object.convert(target='MESH')
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'science-world'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

lo = min(v.co.z for v in ob.data.vertices)
for v in ob.data.vertices:
    v.co.z -= lo
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  target 100 x 92 x 52.4 m')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 920, 620
w = bpy.data.worlds.new('w'); scn.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.26, 0.29, 0.34, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.78, 0.76, 0.72, 1)
b.inputs['Roughness'].default_value = 0.5
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.2
sun.rotation_euler = (math.radians(50), 0, math.radians(205))   # behind the camera
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 58

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/sw'
for nm, (az, el, dist) in {'persp': (200, 14, 205), 'air': (215, 38, 215), 'plan': (180, 88, 230)}.items():
    a, e = math.radians(az), math.radians(el)
    cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                    dist * math.sin(e) + 12)
    cam.rotation_euler = (Vector((0, 4, 26)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scn.render.filepath = f'{out}_{nm}.png'
    bpy.ops.render.render(write_still=True)
print('  rendered')

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
