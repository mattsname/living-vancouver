"""Burrard Street Bridge: the main span -- two concrete galleries and a steel through-arch.

OSM tags this `bridge=beam`, so the generator adds no superstructure at all and the bake draws
866 m of bare deck. That is right for Granville, Cambie, Oak and Knight. It is wrong here:
REFERENCES-WANTED.md called this "the one beam bridge where that is a real loss", and it is,
because the two art-deco pylons and the arch between them are most of what anyone pictures.

What the photographs settled, and the file that settled it:

  a steel through-arch over the deck    23_Burrard_Street_Bridge_04 -- the top chord springs
                                        from deck level at each gallery and crowns in the
                                        middle. A bowstring, with the roadway on the lower chord
  two pale concrete galleries           23_..._04, _07 -- they straddle the roadway, one pylon
                                        each side joined over the deck, and they rise a little
                                        above the arch crown
  an arched opening in each gallery     23_..._04 -- too fine to model at 600 m, but it is why
                                        the galleries read as portals rather than piers
  plate girders under the approaches    23_..._04 -- the deck either side rides on steel girders
                                        on concrete piers. The bake already draws that deck

Measured from the LiDAR along the OSM centreline, 5 m steps:

  galleries        47.3 m, at 520 m and 620 m along -- so 100 m apart, centred at 570 m
  arch crown       46.9 m, flat over 560-590 m
  deck             36.0 m across the main span
  arch springing   meets the deck at the galleries, which is what sets the parabola

The deck took two goes. Sampled down the centreline the LiDAR returns 45-47 m everywhere
between the galleries, because the arch fills the cross-section; the first build read 30.5 off
the approach just short of the span and used that, which put the deck 5.5 m low. Sampling
across the full width instead shows a dead-flat band at 35.7-36.3 m at offsets +-12 to +-16,
outboard of the arch ribs, running the whole length of the span. That is the roadway, and the
bridge crests over the main span rather than running level into it.

This is also why the model now declares deck_z: the bake reads deck heights off the same
centreline and drew the roadway riding over the top of the arch. See models.py.

The galleries clear the arch crown by 0.4 m. That is a small number and it is the right small
number: in _04 the pylons show just above the steelwork and no more.

Only the main span is modelled. The 866 m way is mostly approach viaduct, and the bake's own
LiDAR deck for it is correct -- there is nothing above it to add.

REJECTED -- the bridge is backdrop, not subject:
  23_..._05, _06   aquabus ferries at Granville Island; the bridge is a band across the top
  23_..._03        fog, the arch is not readable
"""
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

SPAN = 100.0             # gallery centre to gallery centre
DECK = 36.0              # see the note below: 30.5 was the approach, not the span
CROWN = 46.9
GALLERY = 47.3
DECK_W = 22.0
GIRDER = 3.4             # the deck structure's depth


def tube(a, b, r, segs=5):
    a, b = Vector(a), Vector(b)
    d = b - a
    if d.length < 0.4:
        return
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=r, depth=d.length,
                                        location=(a + b) / 2)
    bpy.context.active_object.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()


def box(cx, cy, cz, l, w, h):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
    bpy.context.active_object.scale = (l, w, h)


def arch_z(x):
    """The top chord: a parabola springing from deck level at the galleries."""
    t = min(abs(x) / (SPAN / 2), 1.0)
    return DECK + (CROWN - DECK) * (1.0 - t * t)


# --- the two galleries. One pylon each side of the roadway, joined by a lintel over it.
for sx in (-1, 1):
    gx = sx * SPAN / 2
    for sy in (-1, 1):
        gy = sy * (DECK_W / 2 + 2.6)
        box(gx, gy, GALLERY / 2, 7.0, 5.2, GALLERY)             # the pylon, down to its pier
        box(gx, gy, GALLERY - 1.2, 8.2, 6.4, 2.4)               # the cap
    # the lintel joining the two pylons over the road. Hung off GALLERY, not off DECK: tied to
    # the deck it rose with it when the deck was corrected to 36 and stood proud of the pylons.
    box(gx, 0.0, GALLERY - 6.0, 5.0, DECK_W + 5.2, 2.6)

# --- the through-arch, both sides
N = 20
xs = [-SPAN / 2 + SPAN * i / N for i in range(N + 1)]
for sy in (-1, 1):
    y = DECK_W / 2 * sy
    top = [(x, y, arch_z(x)) for x in xs]
    low = [(x, y, DECK + 1.0) for x in xs]
    for i in range(N):
        tube(top[i], top[i + 1], 0.68, 6)
        tube(top[i], low[i + 1], 0.34, 4)
        tube(low[i], top[i + 1], 0.34, 4)
    for i in range(1, N):
        if arch_z(xs[i]) - DECK > 2.5:
            tube(low[i], top[i], 0.38, 5)

# sway bracing between the two arches, over the roadway
for i in range(2, N - 1, 2):
    x = xs[i]
    z = arch_z(x)
    if z - DECK > 7.0:
        tube((x, -DECK_W / 2, z), (x, DECK_W / 2, z), 0.3, 4)

# --- the deck and the girders carrying it
box(0.0, 0.0, DECK - GIRDER / 2, SPAN + 24.0, DECK_W + 2.0, GIRDER)
for sy in (-1, 1):
    tube((-SPAN / 2 - 12, sy * DECK_W / 2, DECK - GIRDER),
         (SPAN / 2 + 12, sy * DECK_W / 2, DECK - GIRDER), 0.8, 6)

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'burrard'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  galleries {GALLERY} m, arch crown {CROWN} m, deck {DECK} m, span {SPAN:.0f} m')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 1100, 600
w = bpy.data.worlds.new('w'); scn.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.30, 0.34, 0.39, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.70, 0.68, 0.62, 1)
b.inputs['Roughness'].default_value = 0.6
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.0
sun.rotation_euler = (math.radians(52), 0, math.radians(205))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 55

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/bb'
for nm, (az, el, dist) in {'elevation': (180, 6, 230), 'three-quarter': (215, 18, 220)}.items():
    a, e = math.radians(az), math.radians(el)
    tgt = Vector((0, 0, 34))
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
