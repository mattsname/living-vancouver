"""Turn a plan outline from footprint.py into Blender geometry.

Pure Python and bpy only -- no shapely, no numpy -- because this is imported by scripts running
inside Blender's own interpreter, which has neither.

The two things every building built from a real footprint needs: extrude the ring between two
heights, and offset the ring outward so a cornice or a canopy can oversail it.
"""
import json
import math
import os

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))


def load_plan(slug):
    with open(os.path.join(HERE, 'plan', f'{slug}.json')) as f:
        return json.load(f)


def mesh(verts, faces, name='m'):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def offset_ring(ring, d):
    """Push a closed ring outward by d metres (inward if negative).

    Shift each edge along its outward normal, then intersect each shifted edge with the next.
    The ring is counter-clockwise, so the outward normal of edge p->q is (dy, -dx) normalised.

    Nearly-parallel neighbours give a vanishing determinant and an intersection point out at
    infinity; fall back to the shifted corner itself, which is within a hair of right for the
    shallow angles that trigger it.
    """
    n = len(ring)
    shifted = []
    for i in range(n):
        (px, py), (qx, qy) = ring[i], ring[(i + 1) % n]
        ex, ey = qx - px, qy - py
        L = math.hypot(ex, ey)
        if L < 1e-9:
            shifted.append(None)
            continue
        nx, ny = ey / L, -ex / L
        shifted.append(((px + nx * d, py + ny * d), (qx + nx * d, qy + ny * d)))

    out = []
    for i in range(n):
        a = shifted[i - 1]
        b = shifted[i]
        if a is None or b is None:
            out.append(ring[i])
            continue
        (ax, ay), (bx, by) = a
        (cx, cy), (dx_, dy_) = b
        r1x, r1y = bx - ax, by - ay
        r2x, r2y = dx_ - cx, dy_ - cy
        den = r1x * r2y - r1y * r2x
        if abs(den) < 1e-7:
            out.append((cx, cy))
            continue
        t = ((cx - ax) * r2y - (cy - ay) * r2x) / den
        out.append((ax + r1x * t, ay + r1y * t))
    return out


def hull(ring):
    """Convex hull, counter-clockwise (monotone chain).

    Needed wherever a ring gets fan-triangulated from its centre: a fan over a non-convex ring
    folds back on itself at the concave corners and renders as a dark wedge cut out of the
    surface. Overture outlines pick up small notches at loading bays and stair cores that no
    sweeping roof plane follows anyway.
    """
    pts = sorted(set((round(x, 3), round(y, 3)) for x, y in ring))
    if len(pts) < 3:
        return list(ring)

    def half(ps):
        out = []
        for p in ps:
            while len(out) >= 2:
                (ax, ay), (bx, by) = out[-2], out[-1]
                if (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) > 0:
                    break
                out.pop()
            out.append(p)
        return out

    return half(pts)[:-1] + half(pts[::-1])[:-1]


def resample_ring(ring, n, start=None):
    """Walk a closed ring and return n points spaced equally along its perimeter.

    Lofting one plan shape into a different one needs both rings to have the same number of
    points and to start at corresponding corners -- otherwise the loft shears, which looks like
    a twist that is not there. `start` is a point to begin nearest to; pass the same landmark
    corner for both rings and they stay in register.
    """
    m = len(ring)
    seg = [math.dist(ring[i], ring[(i + 1) % m]) for i in range(m)]
    total = sum(seg)
    if total < 1e-6:
        return [ring[0]] * n
    off = 0
    if start is not None:
        off = min(range(m), key=lambda i: math.dist(ring[i], start))
    ring = ring[off:] + ring[:off]
    seg = seg[off:] + seg[:off]
    out, i, run = [], 0, 0.0
    for k in range(n):
        want = total * k / n
        while run + seg[i] < want and i < m - 1:
            run += seg[i]
            i += 1
        t = (want - run) / seg[i] if seg[i] > 1e-9 else 0.0
        a, b = ring[i], ring[(i + 1) % m]
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def extrude(ring, z0, z1, cap_top=True, cap_bottom=True, name='mass'):
    """A prism on the ring between two heights."""
    n = len(ring)
    verts = [(x, y, z0) for x, y in ring] + [(x, y, z1) for x, y in ring]
    faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    if cap_top:
        faces.append(list(range(n, 2 * n)))
    if cap_bottom:
        faces.append(list(range(n - 1, -1, -1)))
    return mesh(verts, faces, name)


def taper(ring_a, ring_b, z0, z1, cap_top=True, name='taper'):
    """A loft between two rings of the same length -- a battered wall, or a cornice's underside."""
    n = len(ring_a)
    verts = [(x, y, z0) for x, y in ring_a] + [(x, y, z1) for x, y in ring_b]
    faces = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    if cap_top:
        faces.append(list(range(n, 2 * n)))
    return mesh(verts, faces, name)


def cornice(ring, z0, z1, out=1.0, name='cornice'):
    """A projecting band: flares out from the wall, runs vertical, returns to the parapet."""
    wide = offset_ring(ring, out)
    taper(ring, wide, z0, z0 + (z1 - z0) * 0.45, cap_top=False, name=name)
    extrude(wide, z0 + (z1 - z0) * 0.45, z1, cap_bottom=False, name=name)


def finish(name, render=None):
    """Join everything, drop it to z=0, report, and optionally light and frame it."""
    bpy.ops.object.select_all(action='SELECT')
    bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
    bpy.ops.object.join()
    ob = bpy.context.active_object
    ob.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    lo = min(v.co.z for v in ob.data.vertices)
    for v in ob.data.vertices:
        v.co.z -= lo
    d = ob.dimensions
    print(f'  built {d.x:.1f} x {d.y:.1f} x {d.z:.1f} m, {len(ob.data.polygons):,} faces')
    return ob


def studio(ob, colour=(0.72, 0.62, 0.54, 1), bg=(0.30, 0.34, 0.39, 1), res=(900, 760)):
    scn = bpy.context.scene
    scn.render.engine = 'BLENDER_EEVEE_NEXT'
    scn.render.resolution_x, scn.render.resolution_y = res
    w = bpy.data.worlds.new('w')
    scn.world = w
    w.use_nodes = True
    w.node_tree.nodes['Background'].inputs[0].default_value = bg
    mat = bpy.data.materials.new('clay')
    mat.use_nodes = True
    b = mat.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = colour
    b.inputs['Roughness'].default_value = 0.6
    ob.data.materials.append(mat)
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    scn.collection.objects.link(sun)
    sun.data.energy = 4.2
    sun.rotation_euler = (math.radians(50), 0, math.radians(205))
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    scn.collection.objects.link(cam)
    scn.camera = cam
    cam.data.lens = 50
    return cam


def shoot(cam, out, views, target_z):
    from mathutils import Vector
    scn = bpy.context.scene
    for nm, (az, el, dist) in views.items():
        a, e = math.radians(az), math.radians(el)
        tgt = Vector((0, 0, target_z))
        cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                        dist * math.sin(e) + tgt.z)
        cam.rotation_euler = (tgt - cam.location).to_track_quat('-Z', 'Y').to_euler()
        scn.render.filepath = f'{out}_{nm}.png'
        bpy.ops.render.render(write_still=True)
    print('  rendered')
