"""Extrusion, and the current bake's own height rule, kept side by side so they can be compared.

`extrude` is lifted from tools/bake/bake.py, unchanged in behaviour and spread back out over
several lines. It is copied rather than imported because importing bake.py runs it: the module
loads every raster, reads the whole Overture table and builds the models at import time, which
is right for a bake and wrong for a tool that wants one function.

`current_height` mirrors what bake.py does to a footprint today. Same percentiles, same
Overture precedence, same clamp. It exists so the registry can print the height the city is
built with now beside the tiers it would be built with instead, and so the report's triangle
counts are measured against the real thing and not against a remembered version of it.

Keep both in step with bake.py. If the bake's rule changes, the comparison stops meaning
anything and this says so loudly rather than quietly drifting -- see check_against_bake().
"""
import numpy as np
import shapely
from mapbox_earcut import triangulate_float64

Q = 16.0          # the tile format's quantisation: int16 at 1/16 m, as in bake.py


def polys(g):
    """A geometry as a list of Polygons. Overture gives some buildings a MultiPolygon -- a
    terrace, a building with a courtyard block, a footprint digitised in two pieces -- and
    bake.py splits those the same way before extruding."""
    if g.is_empty:
        return []
    if g.geom_type == 'Polygon':
        return [g]
    return [q for q in getattr(g, 'geoms', []) if q.geom_type == 'Polygon' and not q.is_empty]


def extrude(p, z0, z1, below=4.0):
    """A polygon raised from z0 to z1, walls and a cap, as (vertices, triangle indices).

    `below` sinks the base, so a building standing on a slope has no gap under its uphill wall.
    """
    o = shapely.geometry.polygon.orient(p)
    rings = ([np.asarray(o.exterior.coords)[:-1, :2]]
             + [np.asarray(r.coords)[:-1, :2] for r in o.interiors])
    V, I, n = [], [], 0
    for r in rings:
        k = len(r)
        V.append(np.column_stack([r, np.full(k, z0 - below)]))
        V.append(np.column_stack([r, np.full(k, z1)]))
        j = (np.arange(k) + 1) % k
        a = np.arange(k)
        I.append(np.column_stack([n + a, n + j, n + k + a, n + j, n + k + j, n + k + a]))
        n += 2 * k
    v = np.concatenate(rings)
    t = triangulate_float64(v, np.cumsum([len(r) for r in rings]).astype('u4')).reshape(-1, 3)
    if len(t):
        A = v[t]
        cr = ((A[:, 1, 0] - A[:, 0, 0]) * (A[:, 2, 1] - A[:, 0, 1])
              - (A[:, 1, 1] - A[:, 0, 1]) * (A[:, 2, 0] - A[:, 0, 0]))
        t = np.where((cr < 0)[:, None], t[:, ::-1], t)
        V.append(np.column_stack([v, np.full(len(v), z1)]))
        I.append(t + n)
    return np.concatenate(V), np.concatenate([x.reshape(-1) for x in I])


def current_height(cells, area, overture_height, num_floors):
    """The one height today's bake gives this footprint, in metres above its own ground.

    `cells` is the height-above-ground values inside the footprint, with nodata removed.
    Mirrors bake.py's building_tile(). Returns (height, how) where `how` names what decided it.
    """
    h = None
    how = 'default'
    if len(cells) >= 2:
        p60 = float(np.percentile(cells, 60))
        if p60 > 2.2:
            h = float(np.percentile(cells, 92) if area < 350 else np.percentile(cells, 80))
            how = 'lidar p92' if area < 350 else 'lidar p80'
    if overture_height and overture_height > 2:
        h = float(overture_height)
        how = 'overture height'
    elif num_floors and (h is None or h < num_floors * 2.4):
        h = num_floors * 3.3 + 1
        how = 'overture floors'
    if h is None:
        h = 3.2 if area < 40 else 7.5 if area < 400 else 8
        how = 'default'
    return float(np.clip(h, 2.4, 260)), how


def check_against_bake(bake_py='tools/bake/bake.py'):
    """Shout if bake.py's height rule has moved out from under current_height().

    Not a parse of the expression -- just the lines it lives on. A change there is a signal to
    come and look, not a failure.
    """
    want = ['p30, p60, p92 = np.percentile(cell, [30, 60, 92])',
            'h = float(p92 if BAREA[k] < 350 else np.percentile(cell, 80))',
            'if hgt and hgt > 2: h = float(hgt)',
            'h = float(np.clip(h, 2.4, 260))']
    try:
        src = open(bake_py).read()
    except OSError:
        return ['could not read ' + bake_py]
    return [w for w in want if w not in src]


def tri_count(idx):
    return len(np.asarray(idx).reshape(-1)) // 3
