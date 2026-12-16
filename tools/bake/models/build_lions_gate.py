"""Lions Gate Bridge: the towers and cables, measured off the reference archive.

The deck is already drawn by the bake from LiDAR first returns, so this model is only what
stands above it. Heights are absolute metres above sea level (z: "sea" in the manifest), which
is what lets the two line up without either knowing about the other.

What the photographs settled, and the file that settled it:

  tower rises ~54 m above the deck       02_Lions_Gate_Bridge_04 — measured off the tower
                                         elevation: 440 px above deck against 465 px below, on
                                         a tower whose published height is 111 m above its base
  two legs, X-braced, tapering inward    02_Lions_Gate_Bridge_04 and _05
  two X panels above deck, three below   02_Lions_Gate_Bridge_04
  an arched portal just above the deck   02_Lions_Gate_Bridge_04 — the curved member is clear
  small finials on each leg top          02_Lions_Gate_Bridge_04, _05

The correction that mattered: the generator had the towers 115 m above the deck, from a formula
of 11% of span. They are 54 m. More than double, and the silhouette is the whole bridge.

Deck heights from the bake's own profile: the suspended main span runs 255..893 m along the
crossing and sits at 63-66 m; the anchor is its midpoint.
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

MAIN = 473.0             # main span between towers
DECK = 63.1              # deck at the anchor, metres above sea
TOWER_TOP = 111.0        # above sea
TOWER_BASE = 2.0         # pier top
DECK_W = 13.0
LEG_BASE = 9.0           # half-spacing of the legs at the base
LEG_TOP = 5.6            # and at the top: they lean in
SAG = 0.082              # cable sag as a fraction of span, read off _05


def tube(a, b, r, segs=6):
    a, b = Vector(a), Vector(b)
    d = b - a
    L = d.length
    if L < 0.4:
        return
    bpy.ops.mesh.primitive_cylinder_add(vertices=segs, radius=r, depth=L, location=(a + b) / 2)
    bpy.context.active_object.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()


def tower(x):
    """Two legs, X-braced, with an arched portal over the deck and finials on top."""
    for sy in (-1, 1):
        y0, y1 = LEG_BASE * sy, LEG_TOP * sy
        tube((x, y0, TOWER_BASE), (x, y1, TOWER_TOP), 1.5, 8)
        # finial
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=2.0, depth=3.0,
                                            location=(x, y1, TOWER_TOP + 1.5))
        bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=2.0, radius2=0.3, depth=3.4,
                                        location=(x, y1, TOWER_TOP + 4.6))

    def yat(z):
        t = (z - TOWER_BASE) / (TOWER_TOP - TOWER_BASE)
        return LEG_BASE + (LEG_TOP - LEG_BASE) * t

    # horizontal struts: three below the deck, two above, which is what the elevation shows
    lows = [TOWER_BASE + (DECK - TOWER_BASE) * f for f in (0.33, 0.66)]
    highs = [DECK + (TOWER_TOP - DECK) * f for f in (0.33, 0.68, 1.0)]
    for z in lows + highs:
        y = yat(z)
        tube((x, -y, z), (x, y, z), 1.0, 6)
    # X-bracing in every panel
    panels = [(TOWER_BASE, lows[0]), (lows[0], lows[1]), (lows[1], DECK - 3.0),
              (DECK + 7.0, highs[0]), (highs[0], highs[1]), (highs[1], highs[2])]
    for z0, z1 in panels:
        ya, yb = yat(z0), yat(z1)
        tube((x, -ya, z0), (x, yb, z1), 0.62, 5)
        tube((x, ya, z0), (x, -yb, z1), 0.62, 5)
    # the arched portal sitting just above the deck
    ya = yat(DECK + 5.0)
    steps = 9
    pts = []
    for i in range(steps + 1):
        t = i / steps
        pts.append((x, -ya + 2 * ya * t, DECK + 3.0 + math.sin(math.pi * t) * 5.0))
    for i in range(steps):
        tube(pts[i], pts[i + 1], 0.85, 5)


def cable(sy):
    """Main cable: a parabola between the tower tops, then straight runs to the anchorages."""
    y = LEG_TOP * sy
    n = 26
    low = DECK + 4.0
    pts = []
    for i in range(n + 1):
        t = i / n
        x = -MAIN / 2 + MAIN * t
        z = TOWER_TOP - (TOWER_TOP - low) * (4 * t * (1 - t))
        pts.append((x, y, z))
    for i in range(n):
        tube(pts[i], pts[i + 1], 0.75, 5)
        # hangers down to the deck
        if 1 <= i <= n - 1 and i % 2 == 0:
            tube(pts[i], (pts[i][0], y, DECK + 0.5), 0.22, 4)
    # the side spans, running down to the anchorages
    for sx in (-1, 1):
        a = (sx * MAIN / 2, y, TOWER_TOP)
        b = (sx * (MAIN / 2 + 190.0), y, DECK - 14.0)
        tube(a, b, 0.75, 5)


tower(-MAIN / 2)
tower(MAIN / 2)
cable(-1)
cable(1)

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'lions-gate'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  towers {TOWER_TOP - DECK:.0f} m above the deck, main span {MAIN:.0f} m')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 1100, 560
w = bpy.data.worlds.new('w'); scn.world = w; w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.30, 0.34, 0.39, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.42, 0.54, 0.49, 1)
b.inputs['Roughness'].default_value = 0.55
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.0
sun.rotation_euler = (math.radians(52), 0, math.radians(205))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 58

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/lg'
for nm, (az, el, dist) in {'elevation': (180, 4, 900), 'tower': (200, 10, 300)}.items():
    a, e = math.radians(az), math.radians(el)
    tgt = Vector((0, 0, 70)) if nm == 'elevation' else Vector((-MAIN / 2, 0, 70))
    cam.location = Vector((dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                           dist * math.sin(e) + 55)) + Vector((tgt.x, 0, 0))
    cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scn.render.filepath = f'{out}_{nm}.png'
    bpy.ops.render.render(write_still=True)
print('  rendered')

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
