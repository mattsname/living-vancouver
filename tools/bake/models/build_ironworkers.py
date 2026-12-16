"""Ironworkers Memorial Second Narrows Crossing: a deck cantilever truss.

The generator had this backwards. `superstructure(kind='truss')` draws a top chord rising above
the deck, which is a through-truss -- the family the OSM tag names, and the wrong member of it.
The Ironworkers carries its roadway on top of the steel, and the truss hangs below: deepest
over the piers, shallowing to mid-span. That inversion is the whole profile.

  03_Ironworkers_..._06 (Vancouver_4.jpg)   the only usable elevation in the folder. Taken from
                                            below, it shows the curved lower chord deepening
                                            towards the pier and the cross-braced web beneath
                                            the deck. The rail bridge is visible behind it,
                                            which is how the mix-up below was spotted

Measured by the bake: 2,449 m along the crossing, deck 13..65 m, median 54 m, bearing 359.
Main span 335 m, published.

REJECTED -- wrong bridge. The folder conflates two structures that stand side by side at the
Second Narrows. These show the CN rail bridge, a vertical-lift span with two tall towers, not
the Ironworkers road bridge:

  03_..._02_general_view_Second_Narrows_Rail_Bridge.jpg        source filename says so outright
  03_..._03_general_view_Second_Narrows_Bridge_..._DSC09391    lift towers, flat truss
  03_..._04_general_view_Second_Narrows_Bridge_..._DSC09395    same
  03_..._05_general_view_Second_Narrows_Bridge.jpg             same
  03_..._10_general_view_Second_Narrow_Bridge.jpg              same

They are not waste: they are good references for the Second Narrows Rail Bridge, which is on
the wanted list and is currently drawn as a plain truss. Moved to that job rather than binned.

REJECTED -- not this bridge, not this continent:
  03_..._11_general_view_Xin_Hua_Men_6203   Xinhua Gate, Beijing. Nothing to do with Vancouver.
                                            The second image in this archive found to be of a
                                            different place entirely -- the other is in the
                                            Harbour Centre folder and is Hong Kong

REJECTED -- no massing information:
  03_..._07  railway tracks at sunset, bridge not in frame
  03_..._08, _09, _12  from a car on the deck; road surface and signs only
  03_..._01  construction stage, and of the rail bridge
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

MAIN = 335.0             # main span, published
SIDE = 110.0             # the flanking cantilever arms
DECK = 54.0              # median deck height above sea, from the bake
DECK_W = 13.3
DEEP = 32.0              # truss depth over the piers
SHALLOW = 8.5            # and at mid-span


def tube(a, b, r, segs=5):
    a, b = Vector(a), Vector(b)
    d = b - a
    L = d.length
    if L < 0.4:
        return
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=r, depth=L, location=(a + b) / 2)
    bpy.context.active_object.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()


def depth_at(x):
    """Truss depth below the deck. Deep over the piers at +-MAIN/2, shallow at the centre and
    tapering away over the side spans. This is the cantilever profile the elevation shows."""
    a = abs(x)
    if a <= MAIN / 2:
        t = a / (MAIN / 2)
        return SHALLOW + (DEEP - SHALLOW) * t ** 1.7
    t = min((a - MAIN / 2) / SIDE, 1.0)
    return DEEP * (1 - t) + 5.0 * t


HALF = MAIN / 2 + SIDE
N = 34
xs = [-HALF + 2 * HALF * i / N for i in range(N + 1)]

for sy in (-1, 1):
    y = DECK_W / 2 * sy
    # lower chord
    low = [(x, y, DECK - depth_at(x)) for x in xs]
    for i in range(N):
        tube(low[i], low[i + 1], 1.5, 6)
    # verticals and a zigzag web between the chords
    for i, x in enumerate(xs):
        d = depth_at(x)
        if d > 3:
            tube((x, y, DECK), (x, y, DECK - d), 0.9, 5)
        if i < N:
            nd = depth_at(xs[i + 1])
            tube((x, y, DECK - d), (xs[i + 1], y, DECK), 0.75, 5)

# cross-bracing between the two trusses, under the deck
for i in range(0, N + 1, 3):
    x = xs[i]
    d = depth_at(x)
    if d > 3:
        tube((x, -DECK_W / 2, DECK - d), (x, DECK_W / 2, DECK - d), 0.45, 5)

# the piers the cantilevers sit on
for sx in (-1, 1):
    x = sx * MAIN / 2
    for sy in (-1, 1):
        y = DECK_W / 2 * sy * 0.8
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=2.6, depth=DECK - DEEP,
                                            location=(x, y, (DECK - DEEP) / 2))

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'ironworkers'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  deck truss: {DEEP:.0f} m deep at the piers, {SHALLOW:.0f} m at mid-span, all below the deck')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 1100, 520
w = bpy.data.worlds.new('w'); scn.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.30, 0.34, 0.39, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.46, 0.52, 0.48, 1)
b.inputs['Roughness'].default_value = 0.55
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.0
sun.rotation_euler = (math.radians(50), 0, math.radians(205))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 55

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/iw'
a, e = math.radians(180), math.radians(6)
dist = 760
cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                dist * math.sin(e) + 45)
cam.rotation_euler = (Vector((0, 0, 42)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
scn.render.filepath = f'{out}_elevation.png'
bpy.ops.render.render(write_still=True)
print('  rendered')

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
