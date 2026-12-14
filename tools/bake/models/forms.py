"""Parametric forms for Vancouver's landmarks.

Most of a city is correctly a box. These are the shapes that are not, written once each and
instantiated from the measured footprint, height and bearing of a particular building. A form
takes metres and returns Blender objects; placement, scale checking and export happen elsewhere.

The point is not fidelity. It is that the silhouette should be the building's own: a saucer on a
stem for Harbour Centre, shoulders stepping to a crown for the Marine Building, a plate that
turns as it rises for Vancouver House. At the distance a port is flown from, the outline is the
whole of what reads.
"""
import bpy, bmesh, math
from mathutils import Vector


def _mesh(name, verts, faces):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def _ring(cx, cy, rx, ry, z, n, rot=0.0):
    return [(cx + math.cos(2 * math.pi * i / n + rot) * rx,
             cy + math.sin(2 * math.pi * i / n + rot) * ry, z) for i in range(n)]


def _loft(rows, n, cap_top=True, cap_bottom=True):
    verts, faces = [], []
    for r in rows:
        verts.extend(r)
    for k in range(len(rows) - 1):
        a, b = k * n, (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            faces.append([a + i, a + j, b + j, b + i])
    if cap_top:
        faces.append(list(range((len(rows) - 1) * n, len(rows) * n)))
    if cap_bottom:
        faces.append(list(range(n - 1, -1, -1)))
    return verts, faces


def box_tower(L, W, H, **kw):
    """The default: a rectangular prism. Here so a form can be swapped out for it."""
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, H / 2))
    ob = bpy.context.active_object
    ob.scale = (L, W, H)
    return [ob]


def setback_tower(L, W, H, steps=4, shrink=0.78, podium=0.18, **kw):
    """Art deco: a podium, then a shaft stepping inward to a crown.

    The Marine Building and the Sun Tower both work this way -- the silhouette is shoulders,
    and a plain box throws all of them away.
    """
    obs = []
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, H * podium / 2))
    p = bpy.context.active_object
    p.scale = (L, W, H * podium)
    obs.append(p)
    z = H * podium
    l, w = L * 0.86, W * 0.86
    span = (H - z) / steps
    for s in range(steps):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, z + span / 2))
        b = bpy.context.active_object
        b.scale = (l, w, span)
        obs.append(b)
        z += span
        l *= shrink
        w *= shrink
    return obs


def saucer_tower(L, W, H, disc_at=0.80, disc_r=1.9, disc_h=0.07, **kw):
    """A slender shaft with a disc near the top: Harbour Centre.

    The disc is wider than the shaft by design -- it is the only reason the building is
    recognisable, and an extruded footprint renders it as a plain column.
    """
    obs = []
    shaft = min(L, W) * 0.52
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=shaft / 2, depth=H,
                                        location=(0, 0, H / 2))
    obs.append(bpy.context.active_object)
    # the podium the shaft rises from
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, H * 0.06))
    p = bpy.context.active_object
    p.scale = (L, W, H * 0.12)
    obs.append(p)
    # the saucer: a shallow drum with a brim
    zc = H * disc_at
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=shaft * disc_r / 2,
                                        depth=H * disc_h, location=(0, 0, zc))
    obs.append(bpy.context.active_object)
    bpy.ops.mesh.primitive_cone_add(vertices=24, radius1=shaft * disc_r / 2,
                                    radius2=shaft * 0.6, depth=H * disc_h * 1.1,
                                    location=(0, 0, zc - H * disc_h))
    obs.append(bpy.context.active_object)
    # mast
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=shaft * 0.05, depth=H * 0.1,
                                        location=(0, 0, H * 0.96))
    obs.append(bpy.context.active_object)
    return obs


def twist_tower(L, W, H, turn=38.0, flare=1.35, n=4, **kw):
    """A plate that rotates and widens as it rises: Vancouver House.

    It starts nearly triangular at the base, where the bridge ramps pinch it, and opens into a
    rectangle at the top. The turn is what the eye reads.
    """
    rows = []
    SEG = 18
    for k in range(SEG + 1):
        t = k / SEG
        rot = math.radians(turn) * t
        kx = (0.46 + 0.54 * t) * flare ** t
        ky = (0.30 + 0.70 * t) * flare ** t
        rows.append(_ring(0, 0, L / 2 * kx, W / 2 * ky, H * t, n, rot))
    v, f = _loft(rows, n)
    return [_mesh('twist', v, f)]


def chateau(L, W, H, roof=0.3, **kw):
    """A steep pitched roof with dormers over a masonry block: the Hotel Vancouver.

    The green copper roof is a third of the height and is the whole of why anyone knows it.
    """
    obs = []
    body = H * (1 - roof)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, body / 2))
    b = bpy.context.active_object
    b.scale = (L, W, body)
    obs.append(b)
    # the roof: a hipped wedge
    hl, hw = L / 2, W / 2
    rh = H * roof
    v = [(-hl, -hw, body), (hl, -hw, body), (hl, hw, body), (-hl, hw, body),
         (-hl * 0.26, -hw * 0.18, body + rh), (hl * 0.26, -hw * 0.18, body + rh),
         (hl * 0.26, hw * 0.18, body + rh), (-hl * 0.26, hw * 0.18, body + rh)]
    f = [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [4, 5, 6, 7]]
    obs.append(_mesh('roof', v, f))
    # corner turrets, which the hotel has at each end
    for sx in (-1, 1):
        bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=min(L, W) * 0.13, radius2=0,
                                        depth=rh * 1.5,
                                        location=(sx * hl * 0.82, 0, body + rh * 0.75))
        obs.append(bpy.context.active_object)
    return obs


def scalloped_slab(L, W, H, lobes=3, depth=0.3, **kw):
    """A slab whose long faces bow in and out: The Butterfly.

    Modelled as a lofted plan whose long edges follow a sine, so the flanks read as curved
    rather than flat, which is the difference between this and every other point tower.
    """
    SEG, n = 14, 24
    rows = []
    for k in range(SEG + 1):
        t = k / SEG
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n
            x = math.cos(a) * L / 2
            bow = 1.0 + depth * math.sin(lobes * math.pi * (x / L + 0.5))
            pts.append((x, math.sin(a) * W / 2 * bow, H * t))
        rows.append(pts)
    v, f = _loft(rows, n)
    return [_mesh('scallop', v, f)]


def domed_tower(L, W, H, dome=0.14, **kw):
    """A shaft with a cupola: the Sun Tower, the Dominion Building."""
    obs = []
    body = H * (1 - dome)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, body / 2))
    b = bpy.context.active_object
    b.scale = (L, W, body)
    obs.append(b)
    r = min(L, W) * 0.46
    bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=r * 1.15, depth=H * 0.03,
                                        location=(0, 0, body + H * 0.015))
    obs.append(bpy.context.active_object)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=14, ring_count=7, radius=r,
                                         location=(0, 0, body + H * 0.02))
    d = bpy.context.active_object
    d.scale = (1, 1, H * dome / r * 0.9)
    obs.append(d)
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=r * 0.12, radius2=0, depth=H * 0.06,
                                    location=(0, 0, H * 0.99))
    obs.append(bpy.context.active_object)
    return obs


def stepped_wedge(L, W, H, **kw):
    """A long low building whose roof steps or slopes: convention centres, terminals."""
    obs = []
    for k, (fx, fz) in enumerate(((1.0, 0.55), (0.78, 0.8), (0.52, 1.0))):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(L * 0.5 * (1 - fx) * 0.5, 0,
                                                          H * fz / 2))
        b = bpy.context.active_object
        b.scale = (L * fx, W * (1 - k * 0.12), H * fz)
        obs.append(b)
    return obs


FORMS = {
    'box': box_tower,
    'setback': setback_tower,
    'saucer': saucer_tower,
    'twist': twist_tower,
    'chateau': chateau,
    'scalloped': scalloped_slab,
    'domed': domed_tower,
    'wedge': stepped_wedge,
}
