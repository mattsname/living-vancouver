"""Second Narrows rail bridge: two lift towers and a camelback truss, caught in the raised position.

Built from the five photographs that were filed under the Ironworkers (landmark 03) and are
actually of this bridge -- see build_ironworkers.py, where they were rejected and moved here:

  03_..._05_general_view_Second_Narrows_Bridge.jpg             the elevation everything came from
  03_..._02_general_view_Second_Narrows_Rail_Bridge.jpg        the filename says so outright
  03_..._03, _04  (DSC09391, DSC09395)                         confirm the tower and house form
  03_..._10_general_view_Second_Narrow_Bridge.jpg              same

OSM carries this as a 662 m way named "North Shore Industrial Line", tagged `beam`. A beam
bridge gets no superstructure, so the bake drew 662 m of bare deck for the one bridge on the
inlet whose superstructure is the point.

THE SCAN CAUGHT THE SPAN UP; THIS MODEL PUTS IT DOWN. The LiDAR profile along the way, in
5 m steps, is not ambiguous about what was flown:

    0..110 m    27-28 m    north approach, deck level
    128 m       75.6 m     the north lift tower
    150..275    63.6 m rising to 70.9 at 215, falling back to 63.2
    298 m       74.9 m     the south lift tower
    320..660    27.5 m     south approach, deck level

That rise and fall between the towers is a camelback top chord sitting 36 m above the approach
decks it is supposed to join: a ship was going under it.

The first build modelled it raised, to match. That was wrong, and the reason is the deck. The
bake draws every bridge deck as one continuous surface -- it has no way to draw a gap -- so a
raised span leaves a continuous rail deck running through thin air beneath it, with the model
floating 30 m overhead. A lift bridge is down whenever a train is due, which is almost always,
and down is the only position that agrees with the deck the bake can actually draw.

So the span is modelled lowered, at the height of the approaches either side, and the model
declares deck_z to stop the bake reading the deck off the truss above it. See models.py.

Measured, LiDAR unless noted:

  tower tops incl. machinery house   75.6 m (north), 74.9 m (south)
  tower separation                   170.0 m, which is the lift span
  truss depth at the towers          5.6 m    } from the elevation in _05, which shows the
  truss depth at mid-span            12.9 m   } span down
  deck, lowered                      27.8 m, continuous with the approaches

Counterweights ride up as the span rides down, so they sit high in the towers here, which is
where _05 shows them.
"""
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

SEP = 170.0              # tower centre to tower centre: the lift span
TOWER_TOP = 72.0         # top of the steelwork, below the machinery house
HOUSE_TOP = 75.6         # the LiDAR peak
PIER = 3.0
DECK = 27.8              # lowered, continuous with the approaches either side
CHORD_END = DECK + 5.6   # truss depth at the towers
CHORD_MID = DECK + 12.9  # and at mid-span
WIDTH = 9.0
TOWER_W = 11.0


def tube(a, b, r, segs=5):
    a, b = Vector(a), Vector(b)
    d = b - a
    L = d.length
    if L < 0.4:
        return
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=r, depth=L, location=(a + b) / 2)
    bpy.context.active_object.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()


def depth_at(x):
    """Truss depth below the top chord. A camelback: shallow at the ends, deep at mid-span,
    the curve a parabola through the three heights the LiDAR gives."""
    t = min(abs(x) / (SEP / 2), 1.0)
    return (CHORD_MID - DECK) - ((CHORD_MID - DECK) - (CHORD_END - DECK)) * t ** 2


def tower(x):
    """Four laced legs, a machinery house on top, and a counterweight hanging low."""
    for sy in (-1, 1):
        for sx in (-1, 1):
            lx = x + sx * TOWER_W / 2
            ly = sy * (WIDTH / 2 + 1.0)
            tube((lx, ly, PIER), (lx, ly, TOWER_TOP), 0.85, 6)
    # lacing: horizontal struts and an X in each panel, on all four faces
    zs = [PIER + (TOWER_TOP - PIER) * f for f in (0.0, 0.2, 0.4, 0.58, 0.74, 0.88, 1.0)]
    for i, z in enumerate(zs):
        for sy in (-1, 1):
            ly = sy * (WIDTH / 2 + 1.0)
            tube((x - TOWER_W / 2, ly, z), (x + TOWER_W / 2, ly, z), 0.5, 5)
        for sx in (-1, 1):
            lx = x + sx * TOWER_W / 2
            tube((lx, -(WIDTH / 2 + 1.0), z), (lx, WIDTH / 2 + 1.0, z), 0.5, 5)
        if i < len(zs) - 1:
            z1 = zs[i + 1]
            for sy in (-1, 1):
                ly = sy * (WIDTH / 2 + 1.0)
                tube((x - TOWER_W / 2, ly, z), (x + TOWER_W / 2, ly, z1), 0.38, 4)
                tube((x + TOWER_W / 2, ly, z), (x - TOWER_W / 2, ly, z1), 0.38, 4)
    # the machinery house, the widest thing on the bridge and the LiDAR peak
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, 0.0, (TOWER_TOP + HOUSE_TOP) / 2))
    bpy.context.active_object.scale = (TOWER_W + 3.0, WIDTH + 3.5, HOUSE_TOP - TOWER_TOP)
    # the pier
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=7.0, depth=PIER + 4.0,
                                        location=(x, 0.0, (PIER - 4.0) / 2 + 2.0))
    # the counterweight: up, because the span is down
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, 0.0, 58.0))
    bpy.context.active_object.scale = (TOWER_W - 2.0, WIDTH - 1.0, 9.0)


tower(-SEP / 2)
tower(SEP / 2)

# --- the lift span: a through-truss, deck on the bottom chord, camelback above it
N = 18
xs = [-SEP / 2 + SEP * i / N for i in range(N + 1)]
for sy in (-1, 1):
    y = WIDTH / 2 * sy
    top = [(x, y, DECK + depth_at(x)) for x in xs]
    bot = [(x, y, DECK) for x in xs]
    for i in range(N):
        tube(top[i], top[i + 1], 0.75, 6)
        tube(bot[i], bot[i + 1], 0.75, 6)
        tube(top[i], bot[i + 1], 0.45, 4)        # diagonals
        tube(bot[i], top[i + 1], 0.45, 4)
    for i in range(N + 1):
        tube(bot[i], top[i], 0.5, 5)             # verticals

# portal and sway bracing across the top chord
for i in range(0, N + 1, 2):
    x = xs[i]
    z = DECK + depth_at(x)
    tube((x, -WIDTH / 2, z), (x, WIDTH / 2, z), 0.42, 5)

# the deck itself
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, DECK - 0.6))
bpy.context.active_object.scale = (SEP, WIDTH + 1.0, 1.2)

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'second-narrows-rail'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  towers {HOUSE_TOP:.1f} m, span {SEP:.0f} m, deck lowered to {DECK:.1f} m '
      f'(approach decks are at 27.5; the scan caught the span up at ~58)')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 1100, 620
w = bpy.data.worlds.new('w'); scn.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.30, 0.34, 0.39, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.36, 0.46, 0.38, 1)
b.inputs['Roughness'].default_value = 0.58
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.0
sun.rotation_euler = (math.radians(50), 0, math.radians(205))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 55

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/snr'
for nm, (az, el, dist) in {'elevation': (180, 7, 300), 'three-quarter': (215, 20, 300)}.items():
    a, e = math.radians(az), math.radians(el)
    tgt = Vector((0, 0, 45))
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
