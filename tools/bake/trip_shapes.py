"""Every GTFS shape, draped, so a selected bus can be shown the route it is actually working.

city/shapes.json already carries bus lines, but only the four busiest shapes per route and
direction, keyed by route_id. That is the right thing for the ambient route ribbons and the
wrong thing for a selected vehicle: route 49 has fourteen shapes, and the one a particular trip
runs may be the short-turn to Dunbar Loop rather than the full run to Metrotown. Drawing the
route's representative line instead would put the bus beside its own route.

So this bakes all 1,073 shapes, keyed by shape_id, plus the trip_id -> shape_id map the server
needs to answer "which line is this bus on". The draping is the same as shapes_gtfs.py, bridges
and tunnels included: a bus route over Lions Gate rides the deck, not the inlet.

Stops come from one representative trip per shape, which is sound because a shape is a
geometry and the trips that share it call at the same stops in the same order. Checked against
the feed: of the 1,072 shapes that appear in stop_times.txt, not one has two distinct stop
sequences among its trips. (A 1,073rd shape is referenced by trips.txt and has no stop times at
all; it comes out with a line and no stops.)

Output is data/trip-shapes.json.gz, read by the server, not the browser: 63,000 trips is a map
the client has no use for when it only ever asks about the one bus a person clicked.

  trip_shapes.py .geo .geo/misc/gtfs.zip web/public/city data [AREA]
"""
import sys, json, pickle, csv, io, zipfile, gzip, collections, numpy as np, shapely
from shapely import STRtree
from scipy import ndimage
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *

GEO, GTFS, CITY, OUT = sys.argv[1:5]
AREA = sys.argv[5] if len(sys.argv) > 5 else 'all'
L = pickle.load(open(GEO + '/osm/layers.pkl', 'rb')); rails = L['rail']; roads = [r for r in L['road'] if r[3] or r[4]]

_h = gzip.open(CITY + '/height.bin.gz').read()
if _h[:4] == b'LBH2':
    _n = GH * GW; _z = np.frombuffer(_h, 'u1', _n, 4).astype('i4') | (np.frombuffer(_h, 'u1', _n, 4 + _n).astype('i4') << 8)
    _d = ((_z >> 1) ^ -(_z & 1)).astype('i2').astype('i4')
    HG = np.cumsum(np.cumsum(_d).astype('i2').astype('i4').reshape(GH, GW), axis=1).astype('i2') / 16
else: HG = np.frombuffer(_h, '<i2').reshape(GH, GW) / 16

def height(x, n):
    fx = np.clip((np.asarray(x) - GX0) / CELL, 0, GW - 1.001); fn = np.clip((np.asarray(n) - GN0) / CELL, 0, GH - 1.001)
    i, j = fx.astype(int), fn.astype(int); a, b = fx - i, fn - j
    return (HG[j, i] * (1 - a) + HG[j, i + 1] * a) * (1 - b) + (HG[j + 1, i] * (1 - a) + HG[j + 1, i + 1] * a) * b

HAG = np.load(GEO + '/ras/hag2.npy', mmap_mode='r'); N_END = (TY1 + 1) * TILE
def hag(x, n):
    c = np.clip(((x - GX0) / 2).astype(int), 0, HAG.shape[1] - 1); r = np.clip(((N_END - n) / 2).astype(int), 0, HAG.shape[0] - 1)
    v = HAG[r, c] / 10.0; return np.where(v > 6000, 0, v)

KIND = {0: 'lightrail', 1: 'subway', 2: 'commuter', 3: 'bus', 4: 'ferry', 715: 'bus'}
FAM = {'subway': {'subway', 'light_rail'}, 'lightrail': {'light_rail', 'tram', 'subway'}, 'commuter': {'rail'}}

_rail_tree = {}
def rail_flags(p, typ):
    if typ not in _rail_tree:
        src = [(g, br, tn) for g, k, br, tn, *_ in rails if k in FAM.get(typ, set())]
        _rail_tree[typ] = (src, STRtree([s[0] for s in src]) if src else None)
    src, t = _rail_tree[typ]
    if t is None: return np.zeros(len(p), bool), np.zeros(len(p), bool)
    idx = t.query_nearest(shapely.points(p), max_distance=22, all_matches=False)
    u = np.zeros(len(p), bool); b = np.zeros(len(p), bool)
    for i, k in idx.T: b[i], u[i] = src[k][1] and not src[k][2], src[k][2]
    return u, b

_road_br = None
def road_flags(p):
    """Which sampled points are on a road bridge, and which are in a cut or tunnel."""
    global _road_br
    if _road_br is None:
        src = [(g, br, tn) for g, c, link, br, tn, *_ in roads]
        _road_br = (src, STRtree([s[0] for s in src])) if src else ([], None)
    src, t = _road_br
    if t is None: return np.zeros(len(p), bool), np.zeros(len(p), bool)
    idx = t.query_nearest(shapely.points(p), max_distance=26, all_matches=False)
    u = np.zeros(len(p), bool); b = np.zeros(len(p), bool)
    for i, k in idx.T: b[i], u[i] = src[k][1] and not src[k][2], src[k][2]
    return u, b

# ---- read the feed
z = zipfile.ZipFile(GTFS); rd = lambda f: csv.DictReader(io.TextIOWrapper(z.open(f), 'utf-8-sig'))
routes = {r['route_id']: r for r in rd('routes.txt')}
trips = list(rd('trips.txt'))
want = {t['shape_id'] for t in trips if t.get('shape_id')}

pts = collections.defaultdict(list)
for r in rd('shapes.txt'):
    if r['shape_id'] in want:
        pts[r['shape_id']].append((int(r['shape_pt_sequence']), float(r['shape_pt_lon']), float(r['shape_pt_lat'])))

# one representative trip per shape, for the stop list, and the route each shape belongs to
rep, shape_route = {}, {}
for t in trips:
    s = t.get('shape_id')
    if s and s not in rep: rep[s] = t['trip_id']; shape_route[s] = t['route_id']
rep_trip = {v: k for k, v in rep.items()}

stops = {s['stop_id']: s for s in rd('stops.txt')}
seq = collections.defaultdict(list)
for r in rd('stop_times.txt'):          # 92 MB, one pass, only the 1,073 representative trips kept
    sid = rep_trip.get(r['trip_id'])
    if sid: seq[sid].append((int(r['stop_sequence']), r['stop_id'], r.get('arrival_time', '')))

# the frame, with a wide margin: a selected bus should still show the next kilometre of its
# route as it leaves the city, even though there is no terrain out there to drape it on
s0, w0, n0_, e0 = area_bounds(AREA)
bx0, bn0 = fwd(w0, s0); bx1, bn1 = fwd(e0, n0_)
FRAME = shapely.box(float(bx0) - 1500, float(bn0) - 1500, float(bx1) + 1500, float(bn1) + 1500)

def drape(g, typ):
    """Sample a local-frame LineString every 30 m and lift it onto the ground, decks included."""
    m = max(2, int(g.length / 30) + 1)
    p = shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, m)))
    y = height(p[:, 0], p[:, 1])
    if typ == 'ferry':
        return p, np.zeros(m)
    if typ == 'bus':
        u, b = road_flags(p)
        h = ndimage.median_filter(np.clip(hag(p[:, 0], p[:, 1]), 0, 60), 5)
        y = y + np.where(b & ~u, h, 0)
        y = np.where(u, np.maximum(y - 9, 0), y)
        return p, ndimage.gaussian_filter1d(y, 1.6, mode='nearest') + 0.3
    u, b = rail_flags(p, typ)
    u = ndimage.binary_closing(ndimage.binary_opening(u, iterations=1), iterations=3)
    h = ndimage.median_filter(np.clip(hag(p[:, 0], p[:, 1]), 0, 45), 5)
    y = y + np.where(b & ~u, h, 0)
    y = np.where(u, np.minimum(y - 12, 3 if typ == 'subway' else y - 8), y + 0.3)
    return p, ndimage.gaussian_filter1d(y, 2.2, mode='nearest')

out_shapes, kept, dropped = {}, set(), 0
for sid, raw in pts.items():
    if len(raw) < 2: dropped += 1; continue
    a = np.array(sorted(raw)); x, n = fwd(a[:, 1], a[:, 2])
    g = shapely.LineString(np.column_stack([x, n])).simplify(3)
    # Clip only when there is something to clip. A bus route is rarely a simple line -- route 14
    # doubles back through the UBC loop -- and intersecting a self-touching line with a polygon
    # nodes it at every crossing, so an entirely in-frame route came back as three pieces with
    # the bus's own line broken under it. Containment is a bounds test; use it first.
    x0, n0, x1, n1 = g.bounds; fx0, fn0, fx1, fn1 = FRAME.bounds
    if not (x0 >= fx0 and n0 >= fn0 and x1 <= fx1 and n1 <= fn1): g = g.intersection(FRAME)
    # hasattr, not geom_type: a clip against a box also yields a GeometryCollection when the
    # route merely touches the boundary, and reading only MultiLineString dropped it whole
    parts = [q for q in (g.geoms if hasattr(g, 'geoms') else [g]) if not q.is_empty and q.geom_type == 'LineString' and q.length >= 120]
    if not parts: dropped += 1; continue
    rt = routes.get(shape_route.get(sid, ''), {})
    typ = KIND.get(int(rt.get('route_type', 3) or 3), 'bus')
    lines = []
    for q in parts:
        p, y = drape(q, typ)
        lines.append([v for i in range(len(p)) for v in (round(float(p[i, 0]), 1), round(float(-p[i, 1]), 1), round(float(y[i]), 1))])
    # the stops of this shape, lifted to the line so they sit on a deck with it
    st = []
    flat = np.array([[lines[0][i], lines[0][i + 1], lines[0][i + 2]] for i in range(0, len(lines[0]), 3)]) if lines else np.zeros((0, 3))
    for _, stop_id, arr in sorted(seq.get(sid, [])):
        s = stops.get(stop_id)
        if not s: continue
        sx, sn = fwd(float(s['stop_lon']), float(s['stop_lat'])); sx, sz = float(sx), float(-sn)
        if len(flat):
            d = np.hypot(flat[:, 0] - sx, flat[:, 1] - sz)
            k = int(d.argmin()); sy = float(flat[k, 2]) if d[k] < 120 else float(height(sx, -sz))
        else: sy = float(height(sx, -sz))
        st.append([stop_id, round(sx, 1), round(sz, 1), round(sy, 1), s['stop_name'], s.get('stop_code', ''), arr])
    out_shapes[sid] = {'lines': lines, 'stops': st, 'type': typ}
    kept.add(sid)

trip_map, headsigns = {}, {}
for t in trips:
    s = t.get('shape_id')
    if s in kept:
        trip_map[t['trip_id']] = [s, t['route_id'], int(t.get('direction_id') or 0), t.get('trip_headsign', '')]

route_map = {rid: {'short': r.get('route_short_name', ''), 'name': r.get('route_long_name') or r.get('route_short_name', ''),
                   'color': '#' + r['route_color'] if r.get('route_color') else None,
                   'type': KIND.get(int(r.get('route_type', 3) or 3), 'bus'), 'url': r.get('route_url', '')}
             for rid, r in routes.items()}

doc = {'shapes': out_shapes, 'trips': trip_map, 'routes': route_map,
       'feed': {'baked': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()), 'area': AREA}}
path = OUT + '/trip-shapes.json.gz'
gzip.open(path, 'wt').write(json.dumps(doc, separators=(',', ':')))
import os
print(f'{len(out_shapes)} shapes ({dropped} out of frame or too short), {len(trip_map)} trips, '
      f'{sum(len(s["stops"]) for s in out_shapes.values())} stop placements, '
      f'{sum(len(l) for s in out_shapes.values() for l in s["lines"]) // 3} samples')
print(f'wrote {path}, {os.path.getsize(path) / 1e6:.1f} MB gzipped')
