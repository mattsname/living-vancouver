"""Vancouver Public Library, Central Branch: a drum, a detached colonnade, and a tower.

Three masses, and the LiDAR separates them for you. Profiled along the long axis (bearing 225):

    -75..-35 m   83..94 m high     the federal office tower, at the NE end
    -30..+55 m   36..42 m high     the library drum
    +55..+75 m   21..32 m high     the outer screen arc, tapering away to the SW

So the tower is a third of the footprint's length and twice everything else's height, and the
94.4 m peak is the tower, not the library. A single box over this polygon would be 148 x 79 x 94
and wrong in every part of it.

What the photographs settled, and the file that settled it:

  the drum is glazed between heavy    31_..._11 — the piers are the facade; the glass sits well
  piers, not a glass cylinder         behind them. At 600 m the pier rhythm is the building
  the top storey is open to the sky   31_..._11, _10 — planters and sky show through the top
                                      ring. It is a roof garden behind an open colonnade, which
                                      is why the LiDAR median (36.6) sits 5 m below the max (41)
  a second wall stands clear of the   31_..._10 — the concourse runs between the two, and in
  drum, with a gap between them       _08 you can see sky through the screen's upper bays
  the screen ends in a tall blade     31_..._11 — a vertical fin with an arch cut through it
  the drum's wall is open-topped too  31_..._08 — shot from below, sky through the top bays

Heights are the LiDAR's, not the photographs'. In _11 the screen blade reads taller than the
drum; it is not, it is ~30 m nearer the camera. Photographs for shape, LiDAR for size.

31_..._01 is tagged `elevation` but is a rooftop panorama looking east. It was not used for
massing. It was worth opening anyway: it is the only view of the sawtooth glazed roof over the
concourse, which is why the roof here is ridged rather than flat.

REJECTED -- no massing information:
  31_..._05  a skylight, from underneath
  31_..._12  a green-roof planting detail
"""
import bpy, bmesh, math, sys
from mathutils import Vector

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

DRUM_X = 5.0             # the drum's centre, along the long axis
DRUM_A, DRUM_B = 36.0, 33.0
DRUM_SOLID = 33.0        # glazed up to here
DRUM_TOP = 41.0          # open colonnade above, to the parapet

SCR_X = 17.0             # the detached screen, concentric but pushed SW
SCR_A, SCR_B = 58.0, 43.0
SCR_TOP = 31.0
SCR_OPEN = 52.0          # half-angle of the gap facing the tower

TWR_X = -55.0
TWR_L, TWR_W = 40.0, 32.0
TWR_H = 85.0


def mesh(verts, faces, name='m'):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def box(cx, cy, l, w, z0, z1, rot=0.0):
    hl, hw = l / 2, w / 2
    c, s = math.cos(rot), math.sin(rot)
    plan = [(-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw)]
    p = [(cx + px * c - py * s, cy + px * s + py * c) for px, py in plan]
    v = [(x, y, z0) for x, y in p] + [(x, y, z1) for x, y in p]
    f = [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [4, 5, 6, 7], [3, 2, 1, 0]]
    return mesh(v, f, 'box')


def ell(cx, a, b, t):
    """Point and outward normal on an ellipse, t in radians from +X."""
    x, y = a * math.cos(t), b * math.sin(t)
    nx, ny = math.cos(t) / a, math.sin(t) / b
    n = math.hypot(nx, ny)
    return (cx + x, y), (nx / n, ny / n)


def band(cx, a, b, z0, z1, thick, t0=0.0, t1=360.0, steps=None):
    """A curved wall following an ellipse: a ribbon of quads, closed top and bottom."""
    t0, t1 = math.radians(t0), math.radians(t1)
    if steps is None:
        steps = max(8, int(abs(t1 - t0) / math.radians(7)))
    inner, outer = [], []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        (px, py), (nx, ny) = ell(cx, a, b, t)
        outer.append((px, py))
        inner.append((px - nx * thick, py - ny * thick))
    v, f = [], []
    for i in range(steps + 1):
        ox, oy = outer[i]
        ix, iy = inner[i]
        v += [(ox, oy, z0), (ox, oy, z1), (ix, iy, z0), (ix, iy, z1)]
    for i in range(steps):
        k, m = 4 * i, 4 * (i + 1)
        f += [[k, m, m + 1, k + 1],                 # outer face
              [k + 2, k + 3, m + 3, m + 2],         # inner face
              [k + 1, m + 1, m + 3, k + 3],         # top
              [k, k + 2, m + 2, m]]                 # bottom
    if abs(t1 - t0) < math.radians(359):            # cap the open ends
        f += [[0, 1, 3, 2], [4 * steps + 2, 4 * steps + 3, 4 * steps + 1, 4 * steps]]
    return mesh(v, f, 'band')


def disc(cx, a, b, z, steps=32):
    """A flat elliptical slab, as a triangle fan from the centre."""
    v = [(cx, 0.0, z)]
    for i in range(steps):
        t = 2 * math.pi * i / steps
        v.append((cx + a * math.cos(t), b * math.sin(t), z))
    f = [[0, 1 + i, 1 + (i + 1) % steps] for i in range(steps)]
    return mesh(v, f, 'disc')


def piers(cx, a, b, z0, z1, n, w, d, t0=0.0, t1=360.0):
    """Evenly spaced piers standing on an ellipse, each turned to face outward."""
    t0r, t1r = math.radians(t0), math.radians(t1)
    closed = abs(t1 - t0) > 359
    for i in range(n):
        t = t0r + (t1r - t0r) * (i / n if closed else i / (n - 1))
        (px, py), (nx, ny) = ell(cx, a, b, t)
        box(px - nx * d * 0.3, py - ny * d * 0.3, d, w, z0, z1, math.atan2(ny, nx))


# --- the drum: a glazed wall set back behind its piers, then an open ring on top
band(DRUM_X, DRUM_A - 1.6, DRUM_B - 1.6, 0.0, DRUM_SOLID, 1.2)
piers(DRUM_X, DRUM_A, DRUM_B, 0.0, DRUM_SOLID + 1.2, 34, 2.4, 3.0)
# the open colonnade over the roof garden: piers, no wall between them
piers(DRUM_X, DRUM_A, DRUM_B, DRUM_SOLID, DRUM_TOP, 34, 2.2, 2.6)
band(DRUM_X, DRUM_A, DRUM_B, DRUM_TOP - 1.6, DRUM_TOP, 2.8)        # the parapet they carry
disc(DRUM_X, DRUM_A - 2.0, DRUM_B - 2.0, DRUM_SOLID)               # the roof garden deck

# --- the detached screen, wrapping the SW and leaving the tower end open
A0, A1 = SCR_OPEN, 360.0 - SCR_OPEN
band(SCR_X, SCR_A - 1.4, SCR_B - 1.4, 0.0, SCR_TOP * 0.62, 1.1, A0, A1)
piers(SCR_X, SCR_A, SCR_B, 0.0, SCR_TOP, 24, 2.2, 2.8, A0, A1)
band(SCR_X, SCR_A, SCR_B, SCR_TOP - 1.4, SCR_TOP, 2.6, A0, A1)

# the blades the screen terminates in, one at each end of the arc
for t in (A0, A1):
    (px, py), (nx, ny) = ell(SCR_X, SCR_A, SCR_B, math.radians(t))
    box(px - nx * 1.4, py - ny * 1.4, 3.2, 7.0, 0.0, SCR_TOP * 1.22, math.atan2(ny, nx))

# --- the sawtooth glazing over the concourse, between the drum and the screen.
# Each ridge spans the gap radially. Where the two ellipses crowd together the span collapses
# and the prism degenerates into a sliver that pokes through the drum wall, so skip those.
RIDGES = 11
for i in range(RIDGES):
    t = math.radians(A0 + (A1 - A0) * (i + 0.5) / RIDGES)
    (ox, oy), _ = ell(SCR_X, SCR_A - 4.0, SCR_B - 3.5, t)
    (ix, iy), _ = ell(DRUM_X, DRUM_A + 2.5, DRUM_B + 2.5, t)
    span = math.hypot(ox - ix, oy - iy)
    if span < 9.0:
        continue
    ux, uy = (ox - ix) / span, (oy - iy) / span         # radial, across the concourse
    half = 3.2                                          # half the ridge's width, along the arc
    dx, dy = -uy * half, ux * half                      # tangential, along the concourse
    mx, my = (ox + ix) / 2, (oy + iy) / 2
    v = [(ix, iy, 11.5), (ox, oy, 11.5), (mx, my, 15.5)]
    verts = [(x + dx, y + dy, z) for x, y, z in v] + [(x - dx, y - dy, z) for x, y, z in v]
    mesh(verts, [[0, 1, 2], [5, 4, 3], [0, 3, 4, 1], [1, 4, 5, 2], [2, 5, 3, 0]], 'saw')

# --- the office tower at the NE end, its long face following the drum
box(TWR_X, 0.0, TWR_L, TWR_W, 0.0, TWR_H)
box(TWR_X + TWR_L / 2 - 1.0, 0.0, 3.0, TWR_W * 0.86, 0.0, TWR_H + 3.5)   # the blade on its face
box(TWR_X, 0.0, TWR_L * 0.5, TWR_W * 0.4, TWR_H, TWR_H + 4.0)            # plant on the roof

bpy.ops.object.select_all(action='SELECT')
bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
bpy.ops.object.join()
ob = bpy.context.active_object
ob.name = 'vpl'
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
lo = min(v.co.z for v in ob.data.vertices)
for v in ob.data.vertices:
    v.co.z -= lo
d = ob.dimensions
print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
print(f'  target 148 x 79 x 94  (drum {DRUM_TOP:.0f}, screen {SCR_TOP:.0f}, tower {TWR_H:.0f})')

scn = bpy.context.scene
scn.render.engine = 'BLENDER_EEVEE_NEXT'
scn.render.resolution_x, scn.render.resolution_y = 1000, 640
w_ = bpy.data.worlds.new('w'); scn.world = w_; w_.use_nodes = True
w_.node_tree.nodes['Background'].inputs[0].default_value = (0.30, 0.34, 0.39, 1)
mat = bpy.data.materials.new('clay'); mat.use_nodes = True
b = mat.node_tree.nodes['Principled BSDF']
b.inputs['Base Color'].default_value = (0.70, 0.58, 0.50, 1)
b.inputs['Roughness'].default_value = 0.62
ob.data.materials.append(mat)
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
scn.collection.objects.link(sun); sun.data.energy = 4.2
sun.rotation_euler = (math.radians(50), 0, math.radians(205))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scn.collection.objects.link(cam); scn.camera = cam; cam.data.lens = 50

out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/vpl'
for nm, (az, el, dist) in {'street': (205, 14, 260), 'aerial': (235, 52, 230)}.items():
    a, e = math.radians(az), math.radians(el)
    tgt = Vector((0, 0, 30))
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
