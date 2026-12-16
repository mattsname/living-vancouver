"""Dump a named building's real plan outline, ready for a Blender script to extrude.

  .geo/venv/bin/python tools/bake/models/footprint.py "Hotel Europe" hotel-europe

Writes `plan/<slug>.json`: the outline in metres, centred on its own bounding box and rotated
so +X runs along the bearing the manifest will place it with -- which is exactly the OBJ
contract, so a build script can extrude the ring and be done.

Why this exists. Most downtown blocks are rectangles and a box is the right answer, so the
build scripts carry their own parametric geometry. But where the plan *is* the building -- a
flatiron's wedge, a hotel's E-shaped wings, a library's ellipse -- approximating it by hand is
strictly worse than reading the polygon that is already in the bake's own data. The shape comes
out right the first time and stays right.

Heights still come from the LiDAR and shape still comes from photographs. This settles plan
only, which is the one thing a photograph is worst at.
"""
import json, math, os, sys

import duckdb
import numpy as np
import shapely

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'bake'))

from geo import fwd, inv, GX0, TILE, TY1  # noqa: E402


def load(name):
    """The largest Overture polygon carrying this name, in local metres."""
    con = duckdb.connect()
    con.execute('install spatial; load spatial')
    rows = con.execute(
        "select wkb from '.geo/overture/building.parquet' where name = ?", [name]).fetchall()
    best = None
    for (wkb,) in rows:
        g = shapely.from_wkb(bytes(wkb))
        for part in (g.geoms if g.geom_type.startswith('Multi') else [g]):
            cc = shapely.get_coordinates(part)
            if len(cc) < 4:
                continue
            x, n = fwd(cc[:, 0], cc[:, 1])
            p = shapely.Polygon(np.column_stack([x, n]))
            if not p.is_valid:
                p = p.buffer(0)
            if p.geom_type != 'Polygon' or p.is_empty:
                continue
            if best is None or p.area > best.area:
                best = p
    return best


def heights(poly):
    """Height stats inside the polygon, so the caller can sanity-check what it is extruding."""
    from rasterio.features import rasterize
    from rasterio.transform import Affine
    hag = np.load(os.path.join(ROOT, '.geo/ras/hag2.npy'), mmap_mode='r')
    n_end = (TY1 + 1) * TILE
    x0, n0, x1, n1 = poly.bounds
    w, h = int((x1 - x0) // 2), int((n1 - n0) // 2)
    if w < 2 or h < 2:
        return {}
    m = rasterize([(poly, 1)], out_shape=(h, w), transform=Affine(2, 0, x0, 0, -2, n1),
                  dtype='u1').astype(bool)
    r0, c0 = int((n_end - n1) / 2), int((x0 - GX0) / 2)
    win = np.asarray(hag[r0:r0 + h, c0:c0 + w]).astype('f4') / 10
    v = win[m & (win < 6000)]
    v = v[np.isfinite(v)]
    if not len(v):
        return {}
    return {'p50': round(float(np.median(v)), 1), 'p90': round(float(np.percentile(v, 90)), 1),
            'max': round(float(v.max()), 1)}


def bearing(poly):
    """Of the long axis of the minimum rotated rectangle, degrees clockwise from north."""
    c = shapely.get_coordinates(poly.minimum_rotated_rectangle)
    e = [math.hypot(*(c[i + 1] - c[i])) for i in range(4)]
    i = 0 if e[0] > e[1] else 1
    d = c[i + 1] - c[i]
    d = d / np.linalg.norm(d)
    return math.degrees(math.atan2(d[0], d[1])) % 360, max(e[0], e[1]), min(e[0], e[1])


def simplify(ring, tol=0.8, cap=160):
    """Drop points the eye cannot see. Overture outlines carry survey noise down to centimetres
    and a model looked at from 600 m does not need it."""
    p = shapely.Polygon(ring)
    for t in (tol, 1.5, 2.5, 4.0):
        s = p.simplify(t, preserve_topology=True)
        if len(shapely.get_coordinates(s)) <= cap:
            return s
    return s


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    name, slug = sys.argv[1], sys.argv[2]
    poly = load(name)
    if poly is None:
        sys.exit(f'no Overture polygon named {name!r}')
    brg, long_m, short_m = bearing(poly)
    poly = simplify(poly)

    # rotate so the long axis lies along +X, then centre on the bounding box
    th = math.radians(brg)
    cc = shapely.get_coordinates(poly.exterior)[:-1]
    cx, cy = poly.centroid.x, poly.centroid.y
    dx, dy = cc[:, 0] - cx, cc[:, 1] - cy
    u = dx * math.sin(th) + dy * math.cos(th)
    v = dx * math.cos(th) - dy * math.sin(th)
    u -= (u.max() + u.min()) / 2
    v -= (v.max() + v.min()) / 2

    # counter-clockwise, so an extruding script gets outward normals without guessing
    if shapely.Polygon(np.column_stack([u, v])).exterior.is_ccw is False:
        u, v = u[::-1], v[::-1]

    lon, lat = inv(cx, cy)
    out = {'name': name, 'slug': slug, 'lon': round(float(lon), 5), 'lat': round(float(lat), 5),
           'bearing': round(brg), 'long_m': round(long_m, 1), 'short_m': round(short_m, 1),
           'heights': heights(poly), 'area_m2': round(poly.area),
           'ring': [[round(float(a), 2), round(float(b), 2)] for a, b in zip(u, v)]}
    d = os.path.join(HERE, 'plan')
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f'{slug}.json')
    with open(path, 'w') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    print(f'  {name}: {len(out["ring"])} points, {out["long_m"]} x {out["short_m"]} m, '
          f'bearing {out["bearing"]}, heights {out["heights"]}')
    print(f'  wrote {os.path.relpath(path, ROOT)}')


if __name__ == '__main__':
    main()
