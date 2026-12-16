"""Transit geometry from a plain GTFS feed: rail and ferry lines with tunnels and viaducts,
and bus route shapes that follow the road.  -> city/shapes.json

shapes.py does this for the MBTA, but it leans on route_patterns.txt, an MBTA extension that
says which trip is representative of a route. TransLink publishes ordinary GTFS, so the
representative shapes are found the plain way instead: count the trips on each shape and keep
the busiest few per route and direction, dropping any that merely retrace one already kept.

Everything is keyed by route_id, which is what the vehicle adapters put in props.route and what
the client looks up to snap a vehicle to its line.

  shapes_gtfs.py .geo .geo/misc/gtfs.zip web/public/city [AREA]
"""
import sys, json, pickle, csv, io, zipfile, gzip, collections, numpy as np, shapely
from shapely import STRtree
from scipy import ndimage
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *

GEO, GTFS, OUT = sys.argv[1:4]
AREA = sys.argv[4] if len(sys.argv) > 4 else 'all'
L = pickle.load(open(GEO + '/osm/layers.pkl', 'rb')); rails = L['rail']; roads = [r for r in L['road'] if r[3] or r[4]]

_h = gzip.open(OUT + '/height.bin.gz').read()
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

# GTFS route_type -> what the client draws, and which OSM railway tags that sort of line runs on.
# SkyTrain is tagged light_rail above ground and subway in the downtown tunnels, so take both.
KIND = {0: 'lightrail', 1: 'subway', 2: 'commuter', 3: 'bus', 4: 'ferry', 715: 'bus'}
FAM = {'subway': {'subway', 'light_rail'}, 'lightrail': {'light_rail', 'tram', 'subway'}, 'commuter': {'rail'}}

def flags(p, typ):
    """Which sampled points are in tunnel, and which are on a bridge, from the OSM rail layer."""
    src = [(g, br, tn) for g, k, br, tn, *_ in rails if k in FAM.get(typ, set())]
    if not src: return np.zeros(len(p), bool), np.zeros(len(p), bool)
    t = STRtree([s[0] for s in src]); pts = shapely.points(p)
    idx = t.query_nearest(pts, max_distance=22, all_matches=False)
    u = np.zeros(len(p), bool); b = np.zeros(len(p), bool)
    for i, k in idx.T: b[i], u[i] = src[k][1] and not src[k][2], src[k][2]
    return u, b


_road_br = None
def road_flags(p):
    """The same question for buses, asked of the road layer.

    A bus route over Lions Gate was being laid on the terrain, which under a bridge is the
    water: the deck rides 60 m above it and the bus sank to sea level. Rail paths already
    carried their bridges -- this is what buses were missing.
    """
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
trips = collections.Counter()
for t in rd('trips.txt'):
    if t.get('shape_id'): trips[(t['route_id'], t.get('direction_id', '0'), t['shape_id'])] += 1
want = {s for _, _, s in trips}
pts = collections.defaultdict(list)
for r in rd('shapes.txt'):
    if r['shape_id'] in want:
        pts[r['shape_id']].append((int(r['shape_pt_sequence']), float(r['shape_pt_lon']), float(r['shape_pt_lat'])))

# the frame, with a margin so a route that clips the corner still gets drawn
s0, w0, n0_, e0 = area_bounds(AREA)
bx0, bn0 = fwd(w0, s0); bx1, bn1 = fwd(e0, n0_)
FRAME = shapely.box(float(bx0) - 400, float(bn0) - 400, float(bx1) + 400, float(bn1) + 400)

def line_of(sid):
    a = np.array(sorted(pts[sid])); x, n = fwd(a[:, 1], a[:, 2])
    return shapely.LineString(np.column_stack([x, n]))

# busiest shapes first, per route and direction, skipping any that retrace one already taken
by_rd = collections.defaultdict(list)
for (rid, d, sid), n in trips.items(): by_rd[(rid, d)].append((n, sid))
chosen = collections.defaultdict(list)
for (rid, d), lst in by_rd.items():
    kept = []
    for _, sid in sorted(lst, reverse=True):
        if len(kept) >= 4: break
        if sid not in pts or len(pts[sid]) < 2: continue
        g = line_of(sid).simplify(3)
        # Clip, don't just test: a bus route to Langley is 40 km of geometry for the 3 km of it
        # that is actually in frame, and shapes.json is read whole before the city appears.
        #
        # But clip only when there is something to clip. A bus route is rarely a simple line --
        # route 14 doubles back through the UBC loop -- and intersecting a self-touching line
        # with a polygon nodes it at every crossing, so an entirely in-frame route came back as
        # three disconnected pieces with the bus's own line broken under it. Containment is a
        # bounds test, so asking first is nearly free. (trip_shapes.py does the same thing.)
        x0, n0, x1, n1 = g.bounds; fx0, fn0, fx1, fn1 = FRAME.bounds
        if not (x0 >= fx0 and n0 >= fn0 and x1 <= fx1 and n1 <= fn1): g = g.intersection(FRAME)
        # A clip against a box can also yield a GeometryCollection -- a LineString plus the Point
        # where the route merely touches the boundary -- and reading only MultiLineString dropped
        # the whole route when that happened.
        for part in (g.geoms if hasattr(g, 'geoms') else [g]):
            if part.is_empty or part.geom_type != 'LineString' or part.length < 150: continue
            if len(kept) >= 4 or any(part.hausdorff_distance(o) < 25 for o in kept): continue
            kept.append(part); chosen[rid].append((d, part))

rail, bus = {}, {}
for rid, lines in chosen.items():
    r = routes[rid]; typ = KIND.get(int(r['route_type']), 'bus')
    if typ == 'bus':
        for d, g in lines:
            m = max(2, int(g.length / 30) + 1)
            p = shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, m)))
            u, b = road_flags(p)
            y = height(p[:, 0], p[:, 1])
            h = ndimage.median_filter(np.clip(hag(p[:, 0], p[:, 1]), 0, 60), 5)
            y = y + np.where(b & ~u, h, 0)
            y = np.where(u, np.maximum(y - 9, 0), y)
            y = ndimage.gaussian_filter1d(y, 1.6, mode='nearest') + 0.3
            flat = [v for i in range(m) for v in (int(round(p[i, 0])), int(round(-p[i, 1])), round(float(y[i]), 1))]
            bus.setdefault(rid, []).append([int(d)] + flat)
        continue
    for _, g in lines:
        if typ == 'ferry':
            p = shapely.get_coordinates(g); q = np.column_stack([p, np.zeros(len(p))]); fl = np.zeros(len(p), int)
        else:
            m = max(2, int(g.length / 18) + 1)
            p = shapely.get_coordinates(shapely.line_interpolate_point(g, np.linspace(0, g.length, m)))
            zz = height(p[:, 0], p[:, 1]); u, b = flags(p, typ)
            u = ndimage.binary_closing(ndimage.binary_opening(u, iterations=1), iterations=3)
            h = ndimage.median_filter(np.clip(hag(p[:, 0], p[:, 1]), 0, 45), 5)
            zz = zz + np.where(b & ~u, h, 0)
            zz = np.where(u, np.minimum(zz - 12, 3 if typ == 'subway' else zz - 8), zz + 0.3)
            zz = ndimage.gaussian_filter1d(zz, 2.2, mode='nearest')
            q = np.column_stack([p, zz]); fl = u.astype(int) + 2 * (b & ~u)
        R = rail.setdefault(rid, dict(color='#' + (r.get('route_color') or '888888'),
                                      name=r.get('route_long_name') or r.get('route_short_name'), type=typ, lines=[]))
        R['lines'].append([round(float(v), 1) for t_ in zip(q[:, 0], -q[:, 1], q[:, 2], fl) for v in t_])

json.dump(dict(rail=rail, bus=bus), open(OUT + '/shapes.json', 'w'), separators=(',', ':'))
print(f'{len(rail)} rail routes, {len(bus)} bus routes, '
      f'{sum(len(v) for v in rail.values() for v in v["lines"]) + sum(len(b) for v in bus.values() for b in v)} numbers')
for rid, R in rail.items():
    print(f'  {R["type"]:9} {rid:8} {R["name"][:28]:28} {len(R["lines"])} line(s)')
