"""Bake Vancouver into quantized binary tiles for the renderer.

  web/public/city/
    meta.json                     frame constants, tile list, labels, places
    height.bin                    int16 (1/16 m) terrain grid
    g/{x}_{y}.bin                 ground, 1 km
    f/{x}_{y}.bin                 ground, 4 km far LOD
    b/{x}_{y}.bin  m/  l/         buildings: full, mid, far (4 km)
    t/{x}_{y}.bin                 trees + street lights
"""
import sys, os, json, struct, pickle, gzip, math, time, collections, traceback, re, shutil
import numpy as np, shapely, mapbox_earcut as earcut
from shapely.geometry import box, Polygon, LineString
from shapely import STRtree
from scipy import ndimage
from scipy.spatial import cKDTree
from rasterio.features import rasterize, shapes
from rasterio.transform import Affine
import multiprocessing
from multiprocessing import Pool
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *

GEO, OUT = sys.argv[1], sys.argv[2]
ONLY = sys.argv[3] if len(sys.argv) > 3 else ''
Q = 16.0
for d in 'gfbmlt': os.makedirs(f'{OUT}/{d}', exist_ok=True)
MAT = {k: i for i, k in enumerate(['land', 'park', 'wood', 'grass', 'pitch', 'cemetery', 'golf', 'beach', 'wetland', 'rock', 'residential', 'commercial', 'industrial', 'campus', 'railyard', 'construction', 'parking', 'plaza', 'aerodrome', 'apron', 'pier', 'seawall', 'track', 'playground', 'scrub', 'reserve', 'pool', 'sidewalk', 'footpath', 'service', 'street', 'avenue', 'highway', 'runway', 'taxiway', 'rail', 'breakwater', 'water', 'deckside', 'busway', 'concourse'])}
t0 = time.time()
def log(*a): print(f'[{time.time() - t0:6.1f}]', *a, flush=True)

# ------------------------------------------------------------------ inputs
L = pickle.load(open(GEO + '/osm/layers.pkl', 'rb'))
import duckdb
con = duckdb.connect()
ov = con.execute(f"select subtype, class, name, is_salt, wkb from '{GEO}/overture/water.parquet' where subtype not in ('physical','human_made')").fetchall()
ocean = [to_local(shapely.from_wkb(bytes(r[4]))) for r in ov if r[0] == 'ocean']
ocean = [g if g.is_valid else g.buffer(0) for g in ocean]
inland = [(g, n) for g, w, n, s, td in L['water'] if g.area > 250 and w not in ('wastewater',)]
big_ocean = shapely.union_all(ocean)
shapely.prepare(big_ocean)
piers = [g for g, k, fl in L['pier'] if fl != 'yes' and g.area > 30]
log('water', len(ocean), len(inland), 'piers', len(piers))

# height grid: smooth DTM, water filled from nearest shore
dtm = np.load(GEO + '/ras/dtm10f.npy'); H10, W10 = dtm.shape; N_END = (TY1 + 1) * TILE
T10 = Affine(10, 0, GX0, 0, -10, N_END)
wet = rasterize([(g, 1) for g in ocean + [g for g, _ in inland] if not g.is_empty], out_shape=dtm.shape, transform=T10, dtype='u1', all_touched=True).astype(bool)
pier_r = rasterize([(g, 1) for g in piers], out_shape=dtm.shape, transform=T10, dtype='u1').astype(bool) if piers else np.zeros_like(wet)
wet &= ~pier_r
dtm[pier_r & (dtm < 2.2)] = 2.6
idx = ndimage.distance_transform_edt(wet, return_distances=False, return_indices=True)
land10 = dtm[idx[0], idx[1]]
land10 = ndimage.gaussian_filter(land10, 0.9)
land10 = np.maximum(land10, 1.15)
gx = GX0 + np.arange(GW) * CELL; gn = GN0 + np.arange(GH) * CELL
HG = ndimage.map_coordinates(land10, np.meshgrid((N_END - gn) / 10 - .5, (gx - GX0) / 10 - .5, indexing='ij'), order=1, mode='nearest').astype('f4')  # [row=north, col=east]
HG = np.round(HG * Q) / Q
LOWG = ndimage.minimum_filter(ndimage.gaussian_filter(HG, 1), 13); LOWG = ndimage.gaussian_filter(LOWG, 4)
log('height grid', HG.shape, HG.min(), HG.max())
def bil(G, x, n):
    fx = np.clip((np.asarray(x) - GX0) / CELL, 0, GW - 1.001); fn = np.clip((np.asarray(n) - GN0) / CELL, 0, GH - 1.001)
    i, j = fx.astype(int), fn.astype(int); a, b = fx - i, fn - j
    return (G[j, i] * (1 - a) + G[j, i + 1] * a) * (1 - b) + (G[j + 1, i] * (1 - a) + G[j + 1, i + 1] * a) * b
def height(x, n): return bil(HG, x, n)
HAG = np.load(GEO + '/ras/hag2.npy', mmap_mode='r')
CAN = np.load(GEO + '/ras/chm2.npy', mmap_mode='r')   # canopy height, vegetation returns only
def hag_at(x, n):
    c = np.clip(((np.asarray(x) - GX0) / 2).astype(int), 0, HAG.shape[1] - 1); r = np.clip(((N_END - np.asarray(n)) / 2).astype(int), 0, HAG.shape[0] - 1)
    v = HAG[r, c].astype('f4') / 10; return np.where(v > 6000, np.nan, v)

# water levels
def water_level(g):
    b = shapely.get_coordinates(g.exterior if g.geom_type == 'Polygon' else g.geoms[0].exterior); h = height(b[:, 0], b[:, 1]) if len(b) else np.array([2.])
    p10, p60 = np.percentile(h, [8, 60]); return float(p10), float(p60)
W_ITEMS = []
for g, n in inland:
    for p in shapely.get_parts(g):
        lo, hi = water_level(p); tidal = False
        if lo < 2.2 and p.area > 3000 and p.distance(big_ocean) < 12: tidal = p.intersection(big_ocean.buffer(12) if False else p.buffer(0)).area > 0 and p.buffer(8).intersection(big_ocean).area > 20
        lvl = None if (hi - lo > 5 and p.area > 60000) else lo - 0.5
        W_ITEMS.append((p, lvl, tidal, n))
names = [w[3] for w in W_ITEMS if w[2]]; log('tidal inland polys', len(names), [x for x in names if x][:20])
# Coal Harbour and False Creek are tidal sea water and the generic test above finds them.
# Lost Lagoon sits behind its causeway and Beaver Lake above it, so neither moves with the tide.
def fresh(n): return any(k in (n or '') for k in ('Lost Lagoon', 'Beaver Lake', 'Trout Lake', 'Pond', 'Reservoir'))
W_ITEMS = [(p, lvl, tidal and not fresh(n), n) for p, lvl, tidal, n in W_ITEMS]
wt_geo = [w[0] for w in W_ITEMS]
ocean_parts = [p for g in ocean for p in shapely.get_parts(g)]
wt_tree, oc_tree, pier_tree = STRtree(wt_geo), STRtree(ocean_parts), STRtree(piers)
area_order = ['residential', 'commercial', 'industrial', 'campus', 'aerodrome', 'railyard', 'cemetery', 'reserve', 'park', 'golf', 'wetland', 'wood', 'scrub', 'grass', 'beach', 'rock', 'construction', 'parking', 'apron', 'plaza', 'track', 'pitch', 'playground', 'pool']
AREAS = sorted([(p, c) for g, c, n, s in L['area'] for p in shapely.get_parts(g) if p.geom_type == 'Polygon' and p.area > 20], key=lambda a: (area_order.index(a[1]), -a[0].area))
ar_tree = STRtree([a[0] for a in AREAS])
log('areas', len(AREAS))

# ------------------------------------------------------------------ roads
WIDTH = {0: 3.7, 1: 3.6, 2: 3.5, 3: 3.4, 4: 3.4, 5: 3.2, 6: 3.0, 7: 3.0, 8: 2.0, 9: 2.4}
DEFL = {0: 3, 1: 2, 2: 3, 3: 2, 4: 2, 5: 2, 6: 1, 7: 2, 8: 1, 9: 1}
def lanes(s, d):
    try: return max(1, min(8, int(float(s.split(';')[0]))))
    except Exception: return d
ROADS = []
for g, c, link, br, tn, ly, name, ln, ow, svc, ref, sw, hw, ms, _tl, bs in L['road']:
    if tn: continue
    one = ow in ('yes', '1', '-1')
    d = 1 if link else (DEFL[c] if (not one or c in (0,)) else max(1, DEFL[c] - (1 if c > 3 else 0)))
    n = lanes(ln, d); w = n * WIDTH[c]
    if c == 5: w = max(w, 5.0 if one else 7.2) ; w += 1.8 if not one else 2.2
    if c in (2, 3, 4) and not link: w += 1.5
    if c == 0 or c == 1: w += 2.2
    if c == 6: w = 3.2 if svc in ('driveway', 'parking_aisle', 'alley', 'drive-through') else 4.4
    if c == 8: w = 2.4 if hw in ('cycleway',) else 1.8
    if c == 7: w = 5
    mat = {0: 'highway', 1: 'highway', 2: 'avenue', 3: 'avenue', 4: 'street', 5: 'street', 6: 'service', 7: 'plaza', 8: 'footpath', 9: 'footpath'}[c]
    if hw == 'busway': mat = 'busway'
    try: lyr = int(float(ly))
    except Exception: lyr = 0
    if hw == 'footway' and g.length < 4: continue
    ROADS.append((g, c, MAT[mat], w, br, lyr, one, n, name, link, bs))
rd_tree = STRtree([r[0] for r in ROADS])
RAILS = [(g, k, br, tn, n, s, bs) for g, k, br, tn, ly, n, s, u, bs in L['rail'] if not tn]
rl_tree = STRtree([r[0] for r in RAILS])
RUN = [(g, k, (float(w) if w.replace('.', '').isdigit() else (45 if k == 'runway' else 22))) for g, k, r, w in L['runway']]
rn_tree = STRtree([r[0] for r in RUN])
log('roads', len(ROADS), 'rails', len(RAILS))

# bridge deck profiles: LiDAR first returns over decks, median filtered, tied to neighbours
def profile(g, br):
    ll = g.length; m = max(2, int(math.ceil(ll / 8)) + 1); s = np.linspace(0, ll, m)
    p = shapely.get_coordinates(shapely.line_interpolate_point(g, s)); z = height(p[:, 0], p[:, 1])
    if not br: return s, p, z
    d = (p[min(1, m - 1)] - p[0]) if m < 3 else np.gradient(p, axis=0); d = np.broadcast_to(d, p.shape); nn = np.linalg.norm(d, axis=1, keepdims=True) + 1e-9
    o = np.column_stack([-d[:, 1], d[:, 0]]) / nn
    S = np.stack([hag_at(p[:, 0] + o[:, 0] * k, p[:, 1] + o[:, 1] * k) for k in (-3, -1.5, 0, 1.5, 3)])
    with np.errstate(all='ignore'):
        import warnings; warnings.simplefilter('ignore')
        h = np.nanmedian(S, axis=0)
    h = np.where(np.isfinite(h), h, np.nan)
    if np.isfinite(h).sum() == 0: h[:] = 0
    else:
        bad = ~np.isfinite(h); h[bad] = np.interp(s[bad], s[~bad], h[~bad])
    h = ndimage.median_filter(h, size=9, mode='nearest') if m > 4 else np.full(m, np.median(h))
    h = np.clip(h, 0, 62)
    return s, p, z + h
def strut(mesh, a, b, r, mat, taper=1.0):
    """A square-section member from a to b, both (x, n, z). The frame it draws is suggested
    rather than engineered: at the scale this renders, a tower reads by its silhouette and a
    cable by its curve, and a faithful lattice would be a thousand invisible triangles."""
    a = np.asarray(a, 'f8'); b = np.asarray(b, 'f8')
    d = b - a; L = float(np.linalg.norm(d))
    if L < 0.5: return
    d = d / L
    up = np.array([0.0, 0.0, 1.0])
    if abs(d[2]) > 0.95: up = np.array([1.0, 0.0, 0.0])
    u = np.cross(d, up); u /= np.linalg.norm(u) + 1e-9
    v = np.cross(d, u)
    V = []
    for p, rr in ((a, r), (b, r * taper)):
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            e = p + u * rr * sx + v * rr * sy
            V.append([e[0], e[1], e[2], 0])
    I = []
    for f in range(4):
        p0, p1 = f, (f + 1) % 4
        I += [p0, p1, p0 + 4, p1, p1 + 4, p0 + 4]
    I += [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6]
    mesh.add(np.array(V, 'f8'), np.tile([mat, 128, 0, 0], (8, 1)), I)


def superstructure(mesh, p, z, zg, kind, w):
    """What stands above a bridge deck, from its OSM bridge:structure.

    The deck itself is already drawn -- LiDAR first returns, median filtered, tied down where
    the bridge meets the ground -- and for a beam bridge that is the whole bridge. Everything
    here is what a deck alone cannot show: the towers and cables of Lions Gate, the cantilever
    truss of the Ironworkers, the fans of Port Mann and Golden Ears.

    It is generated rather than measured because the LiDAR does not hold it. Measured in a 50 m
    corridor over each crossing, the Ironworkers' truss contributes 0.0% of cells above its own
    deck -- the structure is simply absent -- and Lions Gate loses all returns over the Narrows.
    What the surface does carry is the deck, which is what the bake was already using.
    """
    n = len(p)
    if n < 8: return
    span = float(np.hypot(*(p[-1] - p[0])))
    if span < 120: return
    mid = n // 2
    clear = float(np.median(z - zg))              # how high the deck rides over the ground
    if clear < 6: return
    d = p[min(mid + 1, n - 1)] - p[max(mid - 1, 0)]
    d = d / (np.hypot(*d) + 1e-9)
    o = np.array([-d[1], d[0]])
    half = max(w * 0.5, 5.0)
    M = MAT['deckside']

    def tower(j, h):
        """Two legs and a cross-brace, straddling the deck."""
        base = z[j] - 2.0
        top = z[j] + h
        legs = []
        for sg in (-1, 1):
            q = p[j] + o * half * sg
            strut(mesh, (q[0], q[1], base), (q[0], q[1], top), 2.2, M, taper=0.55)
            legs.append((q, top))
        for f in (0.62, 0.95):
            a = legs[0][0]; b = legs[1][0]; zz = z[j] + h * f
            strut(mesh, (a[0], a[1], zz), (b[0], b[1], zz), 1.5, M)
        return legs

    if kind == 'suspension':
        # towers at the quarter points, a catenary between them, hangers down to the deck
        h = min(max(span * 0.11, 28.0), 115.0)
        ja, jb = int(n * 0.27), int(n * 0.73)
        tower(ja, h); tower(jb, h)
        for sg in (-1, 1):
            pts = []
            for j in range(n):
                t = (j - ja) / max(jb - ja, 1)
                if j < ja or j > jb:
                    # the side spans: a straight run down to the deck at the abutment
                    tt = (ja - j) / max(ja, 1) if j < ja else (j - jb) / max(n - 1 - jb, 1)
                    zz = z[j] + h * (1 - min(tt, 1.0)) * 0.55
                else:
                    sag = 4 * t * (1 - t)                   # 0 at the towers, 1 mid-span
                    zz = z[j] + h * (1 - sag * 0.86)
                q = p[j] + o * half * sg
                pts.append((q[0], q[1], zz))
            for j in range(len(pts) - 1):
                strut(mesh, pts[j], pts[j + 1], 0.55, M)
            for j in range(ja + 2, jb - 1, 2):
                q = p[j] + o * half * sg
                if pts[j][2] - z[j] > 3:
                    strut(mesh, pts[j], (q[0], q[1], z[j]), 0.3, M)

    elif kind == 'cable-stayed':
        # a single tower at each third, fans running to the deck either side of it
        h = min(max(span * 0.13, 30.0), 120.0)
        for jt in (int(n * 0.3), int(n * 0.7)):
            tower(jt, h)
            apex = z[jt] + h * 0.92
            for sg in (-1, 1):
                q0 = p[jt] + o * half * sg
                for k in range(3, int(n * 0.22), 3):
                    for j in (jt - k, jt + k):
                        if 1 <= j < n - 1:
                            q = p[j] + o * half * sg
                            strut(mesh, (q0[0], q0[1], apex), (q[0], q[1], z[j] + 1.0), 0.32, M)

    elif kind in ('truss', 'arch'):
        # a through-truss: top chord over the centre span, verticals and a zigzag web
        h = min(max(span * 0.085, 14.0), 46.0)
        ja, jb = int(n * 0.16), int(n * 0.84)
        for sg in (-1, 1):
            top = []
            for j in range(ja, jb + 1):
                t = (j - ja) / max(jb - ja, 1)
                rise = math.sin(math.pi * t) ** 0.7 if kind == 'arch' else min(1.0, math.sin(math.pi * t) * 1.9)
                q = p[j] + o * half * sg
                top.append((q[0], q[1], z[j] + 1.5 + h * rise))
            for j in range(len(top) - 1):
                strut(mesh, top[j], top[j + 1], 0.75, M)
            for k in range(0, len(top), 2):
                j = ja + k
                q = p[j] + o * half * sg
                if top[k][2] - z[j] > 3:
                    strut(mesh, top[k], (q[0], q[1], z[j]), 0.45, M)
            for k in range(0, len(top) - 2, 2):
                j = ja + k
                q = p[min(j + 2, n - 1)] + o * half * sg
                strut(mesh, (q[0], q[1], z[min(j + 2, n - 1)]), top[k], 0.3, M)
        # portal bracing across the top at each end of the centre span
        for k in (0, len(top) - 1):
            j = ja + k
            a = p[j] + o * half; b = p[j] - o * half
            zz = z[j] + 1.5 + h * (min(1.0, math.sin(math.pi * (k / max(len(top) - 1, 1))) * 1.9)
                                   if kind != 'arch' else math.sin(math.pi * (k / max(len(top) - 1, 1))) ** 0.7)
            if zz - z[j] > 4:
                strut(mesh, (a[0], a[1], zz), (b[0], b[1], zz), 0.8, M)


# OSM tags bridge:structure on every crossing here that has one, but two need help: it calls
# the Alex Fraser a suspension bridge, which it is not, and leaves the Second Narrows rail
# bridge untagged. Keyed on a name fragment, lowercase.
# 'second narrows rail' matched nothing: OSM names that crossing "North Shore Industrial
# Line" and tags it bridge:structure=beam. The rule read as though it were doing something
# and was not. Keyed on the real name now -- second-narrows-rail.obj replaces that way, so
# the generated truss stays suppressed, but the rule is at least true.
STRUCTURE_FIX = [('alex fraser', 'cable-stayed'), ('north shore industrial line', 'truss'),
                 # The Pattullo's replacement opened as the stal̕əw̓asəm (Riverview) Bridge and
                 # OSM carries the new name with no bridge:structure on it at all. It is a
                 # cable-stayed crossing; without this it draws as a bare deck over the Fraser.
                 ('riverview', 'cable-stayed'), ('stal̕əw̓asəm', 'cable-stayed')]
# Ways that run alongside a crossing and share its tagging rather than being it.
BRIDGE_ALIAS = ('bike route', 'bike path', 'multi-use path', 'sidewalk', 'greenway', 'connector')
# A pedestrian suspension footbridge is a different object to a suspension bridge: Capilano is
# 120 m of cable and plank, and the generator would stand 28 m towers over it.
BRIDGE_MIN_WIDTH = 6.0


def structure_of(name, tagged):
    nm = (name or '').lower()
    for frag, kind in STRUCTURE_FIX:
        if frag in nm:
            return kind
    return tagged or ''


NODES = collections.defaultdict(list)
# Whole crossings, not the way fragments OSM splits them into. A superstructure has to be
# generated against the full span -- the towers of a suspension bridge sit at its quarter
# points, and a fragment does not know where those are. Keyed by name, so the eight ways of
# the Ironworkers become one 2.6 km crossing. Assigned later to the tile holding the midpoint.
SPANS = {}
BR = [i for i, r in enumerate(ROADS) if r[4]]
BRR = [i for i, r in enumerate(RAILS) if r[2]]
PROF = {}
def key(c): return (round(c[0] * 4), round(c[1] * 4))
for tag, idxs, arr in (('r', BR, ROADS), ('t', BRR, RAILS)):
    for i in idxs:
        s, p, z = profile(arr[i][0], True); PROF[(tag, i)] = [s, p, z]
        NODES[key(p[0])].append((tag, i, 0)); NODES[key(p[-1])].append((tag, i, -1))
# reconcile heights at shared nodes; where a bridge meets the ground, meet the ground
ground_nodes = set()
for r in ROADS:
    if not r[4]:
        for c in (r[0].coords[0], r[0].coords[-1]): ground_nodes.add(key(c))
for r in RAILS:
    if not r[2]:
        for c in (r[0].coords[0], r[0].coords[-1]): ground_nodes.add(key(c))
NH = {}
for k, ends in NODES.items():
    zs = [PROF[(t, i)][2][e] for t, i, e in ends]; x, n = k[0] / 4, k[1] / 4; zg = float(height(x, n))
    NH[k] = zg if (k in ground_nodes) else float(np.median(zs))
for (t, i), (s, p, z) in PROF.items():
    a, b = NH[key(p[0])], NH[key(p[-1])]; LN = max(s[-1], 1e-6)
    da, db = a - z[0], b - z[-1]; R = min(LN / 2, 90)
    z = z + da * np.clip(1 - s / R, 0, 1) + db * np.clip(1 - (LN - s) / R, 0, 1)
    if len(z) > 5: z = ndimage.gaussian_filter1d(z, 1.6, mode='nearest'); z[0], z[-1] = a, b
    if len(z) <= 5: z = np.interp(s, [0, LN], [a, b]) if LN < 40 else z
    PROF[(t, i)][2] = z
log('bridges', len(BR), len(BRR))

# Stitch the fragments of each named crossing into one centreline, in order along it, and keep
# the ones with a superstructure worth drawing. A bridge arrives as up to 56 separate ways.
_by_name = collections.defaultdict(list)
for tag, idxs, arr in (('r', BR, ROADS), ('t', BRR, RAILS)):
    for i in idxs:
        if (tag, i) not in PROF: continue
        nm = arr[i][8] if tag == 'r' else arr[i][4]
        kind = structure_of(nm, arr[i][10] if tag == 'r' else arr[i][6])
        if kind not in ('suspension', 'cable-stayed', 'truss', 'arch') or not nm: continue
        # The bike route and sidewalk slung beside a crossing are mapped as their own named
        # ways carrying the same bridge:structure, so Alex Fraser arrives three times and
        # would get three sets of towers standing in each other. Keep the carriageway.
        if any(f in nm.lower() for f in BRIDGE_ALIAS): continue
        # the sidewalk and bike-route ways alongside a crossing carry its name too; one
        # superstructure per crossing, so keep the widest carriageway and drop the rest
        wd = arr[i][3] if tag == 'r' else 3.6
        _by_name[(nm, kind)].append((i, tag, wd))
for (nm, kind), parts in _by_name.items():
    wmax = max(w for _, _, w in parts)
    if wmax < BRIDGE_MIN_WIDTH: continue
    # The reference is the width of the LONGEST piece, not the widest piece.
    #
    # "Keep the widest" was picking a 99 m ramp stub at a junction, 20.7 m across because six
    # lanes fan out there, and throwing away the 2,018 m deck beside it at 13.3 m -- because the
    # stub carries the bridge's name too. What was left was 99 m of road, which thins to fewer
    # than the eight samples a span needs, so Golden Ears got no towers at all and said nothing.
    # The deck is the long thing. Width still does the job it was added for: the bike route
    # slung beside a crossing is 2.4 m against 13.3 and is nowhere near the reference.
    wref = max(parts, key=lambda q: PROF[(q[1], q[0])][0][-1])[2]
    tol = max(2.0, wref * 0.25)
    use = [(i, t) for i, t, w in parts if abs(w - wref) <= tol]
    pts = []
    for i, t in use:
        s_, p_, z_ = PROF[(t, i)]
        pts.append(np.column_stack([p_, z_]))
    if not pts: continue
    A = np.vstack(pts)
    # order along the crossing's own long axis, then thin to about one sample per 12 m
    mu = A[:, :2].mean(0)
    _, _, vt = np.linalg.svd(A[:, :2] - mu)
    t_ = (A[:, :2] - mu) @ vt[0]
    A = A[np.argsort(t_)]
    keep = [0]
    for j in range(1, len(A)):
        if np.hypot(*(A[j, :2] - A[keep[-1], :2])) > 12:
            keep.append(j)
    A = A[keep]
    if len(A) < 8: continue
    mid = A[len(A) // 2]
    SPANS[(nm, kind)] = (A[:, :2], A[:, 2], float(mid[0]), float(mid[1]), wmax)
log('spans with a superstructure', len(SPANS),
    sorted({k for _, k in SPANS}) if SPANS else '')

# Hand-authored OBJ models, placed by anchor and bearing. A generator works from a formula and
# a formula will not match a real structure, so where one of these exists it wins: a model that
# names a bridge in "replaces" suppresses that bridge's generated superstructure entirely.
import models as _models


def model_base(md, ax, an):
    """Where the model's own z=0 sits in the world."""
    m = md['z_mode']
    if m == 'ground':
        return float(height(np.array([ax]), np.array([an]))[0])
    if m == 'sea':
        return 0.0
    try:
        return float(m)
    except (TypeError, ValueError):
        return 0.0



# ------------------------------------------------------------------ mesh helpers
class Mesh:
    def __init__(s): s.v = []; s.a = []; s.i = []; s.n = 0
    def add(s, xyz, attr, idx):
        s.v.append(xyz); s.a.append(attr); s.i.append(np.asarray(idx, 'i8').reshape(-1) + s.n); s.n += len(xyz)
    def arrays(s, ox, on):
        if not s.n: return None
        v = np.concatenate(s.v); a = np.concatenate(s.a); i = np.concatenate(s.i).astype('u4')
        p = np.empty((len(v), 4), 'i2'); p[:, 0] = np.clip(np.round((v[:, 0] - ox) * Q), -32767, 32767); p[:, 1] = np.clip(np.round(v[:, 2] * Q), -32767, 32767)
        p[:, 2] = np.clip(np.round(-(v[:, 1] - on) * Q), -32767, 32767); p[:, 3] = np.clip(v[:, 3], -32767, 32767)
        return p, a.astype('u1'), i
def write(path, head, secs):
    """secs: name -> ndarray. 4-byte aligned."""
    body = b''; tab = {}
    for k, a in secs.items():
        if a is None: continue
        b = np.ascontiguousarray(a).tobytes(); tab[k] = [len(body), a.size, a.dtype.str[1:], int(a.shape[-1]) if a.ndim > 1 else 1]; body += b + b'\0' * (-len(b) % 4)
    h = json.dumps({**head, 's': tab}, separators=(',', ':'), ensure_ascii=True).encode(); h += b' ' * (-len(h) % 4)
    d = struct.pack('<4sI', b'LBT1', len(h)) + h + body
    with open(path + '.gz', 'wb') as f: f.write(gzip.compress(d, 6))
def secs(prefix, mesh, ox, on):
    r = mesh.arrays(ox, on)
    if r is None: return {}
    p, a, i = r
    if len(p) < 65536: i = i.astype('u2')
    return {prefix + 'p': p, prefix + 'a': a, prefix + 'i': i}
def tri_poly(p):
    ext = np.asarray(p.exterior.coords)[:-1, :2]; rings = [ext] + [np.asarray(r.coords)[:-1, :2] for r in p.interiors]
    v = np.concatenate(rings); e = np.cumsum([len(r) for r in rings]).astype('u4')
    return v, earcut.triangulate_float64(v, e).reshape(-1, 3)
def polys(g):
    if g is None or g.is_empty: return
    for p in shapely.get_parts(g):
        if p.geom_type == 'Polygon' and p.area > 0.05: yield p
        elif p.geom_type == 'GeometryCollection': yield from polys(p)
def grid_cells(x0, n0, size, k):
    s = size / k; i, j = np.meshgrid(np.arange(k), np.arange(k)); i, j = i.ravel(), j.ravel()
    return shapely.box(x0 + i * s, n0 + j * s, x0 + (i + 1) * s, n0 + (j + 1) * s)
def drape(mesh, g, cells, ctree, mat, hf, rnd=0):
    """Triangulate polygon g over terrain cells."""
    for p in polys(g):
        hit = ctree.query(p, predicate='intersects')
        if not len(hit): continue
        shapely.prepare(p)
        full = shapely.contains_properly(p, cells[hit])
        for c in hit[full]:
            v = shapely.get_coordinates(cells[c])[:4]; z = hf(v[:, 0], v[:, 1])
            mesh.add(np.column_stack([v, z, np.zeros(4)]), np.tile([mat, 128, 0, rnd], (4, 1)), [0, 1, 2, 0, 2, 3])
        for q in shapely.intersection(p, cells[hit[~full]]):
            for r in polys(q):
                try: v, t = tri_poly(r)
                except Exception: continue
                if not len(t): continue
                # earcut may emit either winding; force CCW seen from above
                A = v[t]; cr = (A[:, 1, 0] - A[:, 0, 0]) * (A[:, 2, 1] - A[:, 0, 1]) - (A[:, 1, 1] - A[:, 0, 1]) * (A[:, 2, 0] - A[:, 0, 0])
                t = np.where((cr < 0)[:, None], t[:, ::-1], t)
                mesh.add(np.column_stack([v, hf(v[:, 0], v[:, 1]), np.zeros(len(v))]), np.tile([mat, 128, 0, rnd], (len(v), 1)), t)
def densify(c, step):
    d = np.hypot(*np.diff(c, axis=0).T); n = np.maximum(1, np.ceil(d / step).astype(int)); out = [c[0]]
    for k in range(len(d)):
        for j in range(1, n[k] + 1): out.append(c[k] + (c[k + 1] - c[k]) * (j / n[k]))
    return np.asarray(out)
def ribbon(mesh, c, w, mat, z, info=0, cap=True, along0=0.0, skirt=0.0, skmat=None):
    """c: (k,2) centreline, z: (k,) heights. across stored 0..255, along in 1/4 m."""
    if len(c) < 2: return
    d = np.diff(c, axis=0); ln = np.hypot(d[:, 0], d[:, 1]); ok = ln > 0.02
    if not ok.all():
        keep = np.concatenate([[True], ok]); c, z = c[keep], z[keep]
        if len(c) < 2: return
        d = np.diff(c, axis=0); ln = np.hypot(d[:, 0], d[:, 1])
    u = d / ln[:, None]; nrm = np.column_stack([-u[:, 1], u[:, 0]]); a = np.vstack([nrm[:1], nrm]); b = np.vstack([nrm, nrm[-1:]])
    m = a + b; ml = np.hypot(m[:, 0], m[:, 1]); m = np.where(ml[:, None] < 0.3, b, m / np.maximum(ml, 1e-6)[:, None])
    k = np.clip(1 / np.maximum((m * b).sum(1), 0.5), 1, 1.8)[:, None]; hw = w / 2
    l, r = c + m * hw * k, c - m * hw * k; s = along0 + np.concatenate([[0], np.cumsum(ln)]); sv = np.mod(s, 8000) * 4
    if s[-1] - s[0] < 8000 and sv[-1] < sv[0]: sv = s * 4 - (s[0] // 8000) * 32000
    N = len(c); w8 = min(255, int(round(w * 4)))
    v = np.empty((2 * N, 4)); v[0::2, :2] = l; v[1::2, :2] = r; v[0::2, 2] = v[1::2, 2] = z; v[0::2, 3] = v[1::2, 3] = sv
    at = np.empty((2 * N, 4)); at[:] = [mat, 0, w8, info]; at[0::2, 1] = 0; at[1::2, 1] = 255
    i = np.arange(N - 1) * 2; idx = np.column_stack([i + 1, i + 3, i, i, i + 3, i + 2])
    mesh.add(v, at, idx)
    if cap:
        for e, sg in ((0, -1), (N - 1, 1)):
            dirv = u[0 if e == 0 else -1] * sg; nv = np.array([-dirv[1], dirv[0]]); th = np.linspace(0, math.pi, 5)
            pts = c[e] + hw * (np.outer(np.cos(th), nv) * -1 + np.outer(np.sin(th), dirv)); V = np.column_stack([pts, np.full(5, z[e]), np.full(5, sv[e])])
            ac = np.tile([mat, 128, w8, info], (5, 1)); ac[:, 1] = np.clip(127.5 - 127.5 * np.cos(th) * 1, 0, 255)
            mesh.add(V, ac, [0, 1, 2, 0, 2, 3, 0, 3, 4])
    if skirt:
        for side, sg in ((l, 1), (r, -1)):
            V = np.empty((2 * N, 4)); V[0::2, :2] = V[1::2, :2] = side; V[0::2, 2] = z + (0.75 if skmat is not None else 0); V[1::2, 2] = z - skirt; V[:, 3] = 0
            A = np.tile([skmat if skmat is not None else MAT['deckside'], 128, 0, 0], (2 * N, 1)); j = np.arange(N - 1) * 2
            I = np.column_stack([j, j + 1, j + 2, j + 1, j + 3, j + 2]) if sg > 0 else np.column_stack([j, j + 2, j + 1, j + 1, j + 2, j + 3]); mesh.add(V, A, I)
        V = np.empty((2 * N, 4)); V[0::2, :2] = l; V[1::2, :2] = r; V[0::2, 2] = V[1::2, 2] = z - skirt; V[:, 3] = 0
        mesh.add(V, np.tile([MAT['deckside'], 128, 0, 0], (2 * N, 1)), np.column_stack([i, i + 3, i + 1, i, i + 2, i + 3]))
def clip_lines(g, bx):
    r = shapely.intersection(g, bx)
    for p in shapely.get_parts(r):
        if p.geom_type == 'LineString' and p.length > 0.1: yield p
        elif p.geom_type in ('MultiLineString', 'GeometryCollection'): yield from clip_lines(p, bx)
def land_water(bx, simp=0):
    oc = shapely.union_all([shapely.intersection(ocean_parts[k], bx) for k in oc_tree.query(bx, predicate='intersects')] or [Polygon()])
    wt, tid = [], []
    for k in wt_tree.query(bx, predicate='intersects'):
        q = shapely.intersection(wt_geo[k], bx)
        if q.is_empty: continue
        (tid if W_ITEMS[k][2] else wt).append((q, k))
    oc = shapely.union_all([oc] + [q for q, _ in tid]); inl = shapely.union_all([q for q, _ in wt] or [Polygon()])
    pr = shapely.union_all([shapely.intersection(piers[k], bx) for k in pier_tree.query(bx, predicate='intersects')] or [Polygon()])
    if simp: oc, inl = oc.simplify(simp), inl.simplify(simp); oc = oc if oc.is_valid else oc.buffer(0); inl = inl if inl.is_valid else inl.buffer(0)
    land = bx.difference(oc).difference(inl)
    return land, oc, inl, wt, pr
def skirt_edges(mesh, g, bx, hf, depth, mat):
    """Vertical faces along every shore edge that is not a tile edge."""
    x0, n0, x1, n1 = bx.bounds
    for p in polys(g):
        for r in [p.exterior] + list(p.interiors):
            c = np.asarray(shapely.geometry.polygon.orient(Polygon(r)).exterior.coords)[:, :2]
            if r is not p.exterior: c = c[::-1]
            m = (c[1:] + c[:-1]) / 2; e = 0.02
            on = (abs(m[:, 0] - x0) < e) | (abs(m[:, 0] - x1) < e) | (abs(m[:, 1] - n0) < e) | (abs(m[:, 1] - n1) < e)
            k = np.where(~on)[0]
            if not len(k): continue
            a, b = c[k], c[k + 1]; za, zb = hf(a[:, 0], a[:, 1]), hf(b[:, 0], b[:, 1]); n = len(k); V = np.empty((4 * n, 4)); V[:, 3] = 0
            V[0::4] = np.column_stack([a, za, 0 * za]); V[1::4] = np.column_stack([b, zb, 0 * zb]); V[2::4] = np.column_stack([a, za - depth, 0 * za]); V[3::4] = np.column_stack([b, zb - depth, 0 * zb])
            o = np.arange(n) * 4; mesh.add(V, np.tile([mat, 128, 0, 0], (4 * n, 1)), np.column_stack([o, o + 2, o + 1, o + 1, o + 2, o + 3]))
def coarse(g):  # height function for the far LOD, sampled on 125 m nodes so neighbours agree
    return lambda x, n: height(x, n)

def ground_tile(tx, ty):
    x0, n0 = tx * TILE, ty * TILE; bx = box(x0, n0, x0 + TILE, n0 + TILE)
    if not bx.intersects(LIMIT): return None
    land, oc, inl, wt, pr = land_water(bx)
    hasland = not land.is_empty and land.area > 1 or pr.area > 1
    if not hasland and inl.area < 1: return None
    cells = grid_cells(x0, n0, TILE, 32); ct = STRtree(cells)
    base, ov_, st, wa = Mesh(), Mesh(), Mesh(), Mesh()
    drape(base, land, cells, ct, MAT['land'], height)
    skirt_edges(base, land, bx, height, 7, MAT['seawall'])
    po = pr.difference(land).buffer(0)
    pz = lambda x, n: np.maximum(height(x, n), 2.5)
    if not po.is_empty: drape(base, po, cells, ct, MAT['pier'], pz); skirt_edges(base, po, bx, pz, 1.6, MAT['pier'])
    for q, k in wt:
        lvl = W_ITEMS[k][1]; hf = (lambda x, n, l=lvl: np.full(np.shape(x), l)) if lvl is not None else (lambda x, n: np.maximum(bil(LOWG, x, n) - 0.4, 0.75))
        drape(wa, q.buffer(0), cells, ct, MAT['water'], hf)
    # overlays, painter's order
    seen_land = land if land.area < TILE * TILE - 1 else None
    byc = collections.defaultdict(list)
    for k in ar_tree.query(bx, predicate='intersects'): byc[AREAS[k][1]].append(k)
    for c in area_order:
        for k in sorted(byc.get(c, [])):
            q = shapely.intersection(AREAS[k][0], bx)
            if seen_land is not None and not q.is_empty: q = shapely.intersection(q, seen_land)
            drape(ov_, q, cells, ct, MAT[c], height, rnd=k % 256)
    rk = [k for k in rd_tree.query(bx.buffer(20), predicate='intersects')]
    surf = sorted([k for k in rk if not ROADS[k][4]], key=lambda k: (-ROADS[k][1], k))
    def pieces(k):
        g = ROADS[k][0]
        for p in clip_lines(g, bx.buffer(0.01)):
            c = densify(shapely.get_coordinates(p)[:, :2], 24); s0 = float(shapely.line_locate_point(g, shapely.points(c[0])));  yield c, s0
    P = {k: list(pieces(k)) for k in surf}
    for k in surf:   # sidewalk casings under everything
        _, cl, mat, w, _, _, one, nl, _, link, *_r = ROADS[k]
        if cl in (2, 3, 4, 5) and not link:
            for c, s0 in P[k]: ribbon(ov_, c, w + (4.4 if cl < 5 else 3.4), MAT['sidewalk'], height(c[:, 0], c[:, 1]))
    for k in surf:
        _, cl, mat, w, _, _, one, nl, _, link, *_r = ROADS[k]; info = min(nl, 15) | (16 if one else 0) | (32 if link else 0)
        for c, s0 in P[k]: ribbon(ov_, c, w, mat, height(c[:, 0], c[:, 1]), info, along0=s0)
    for k in rn_tree.query(bx.buffer(40), predicate='intersects'):
        g, kd, w = RUN[k]
        if kd == 'taxiway':
            for p in clip_lines(g, bx): c = densify(shapely.get_coordinates(p)[:, :2], 24); ribbon(ov_, c, w, MAT['taxiway'], height(c[:, 0], c[:, 1]))
    for k in rn_tree.query(bx.buffer(40), predicate='intersects'):
        g, kd, w = RUN[k]
        if kd == 'runway':
            for p in clip_lines(g, bx): c = densify(shapely.get_coordinates(p)[:, :2], 24); ribbon(ov_, c, max(w, 30), MAT['runway'], height(c[:, 0], c[:, 1]), 0, cap=False, along0=float(shapely.line_locate_point(g, shapely.points(c[0]))))
    for k in rl_tree.query(bx, predicate='intersects'):
        g, kd, br, tn, nm, sv, _bs = RAILS[k]
        if br: continue
        for p in clip_lines(g, bx): c = densify(shapely.get_coordinates(p)[:, :2], 24); ribbon(ov_, c, 3.0, MAT['rail'], height(c[:, 0], c[:, 1]), 1 if kd in ('light_rail', 'tram') else 0, cap=False, along0=float(shapely.line_locate_point(g, shapely.points(c[0]))))
    # elevated structures, assigned to the tile containing their midpoint
    for tag, arr, tree in (('r', ROADS, rd_tree), ('t', RAILS, rl_tree)):
        for k in tree.query(bx, predicate='intersects'):
            if (tag, k) not in PROF: continue
            s, p, z = PROF[(tag, k)]; m = p[len(p) // 2]
            if not (x0 <= m[0] < x0 + TILE and n0 <= m[1] < n0 + TILE): continue
            if tag == 'r': w, mat, info = ROADS[k][3], ROADS[k][2], min(ROADS[k][7], 15) | (16 if ROADS[k][6] else 0); cl = ROADS[k][1]
            else: w, mat, info, cl = 3.6, MAT['rail'], 0, 2
            sw_ = cl in (2, 3, 4, 5) and tag == 'r'
            ribbon(st, p, w + (3.0 if sw_ else 0.8), MAT['sidewalk'] if sw_ else MAT['deckside'], z - 0.06, cap=False, skirt=1.3 if cl < 6 else 0.5, skmat=MAT['deckside'] if cl < 6 else None)
            ribbon(st, p, w, mat, z + 0.05, info, cap=False)
            zg = height(p[:, 0], p[:, 1]); up = z - zg
            if cl < 6 or tag == 't':
                for j in range(3, len(p) - 3, 4 if cl > 1 else 5):
                    if up[j] > 4.5 and up[j] < 30:
                        d = p[j + 1] - p[j - 1]; d = d / (np.hypot(*d) + 1e-9); o = np.array([-d[1], d[0]])
                        for off in ([0] if w < 9 else [-w * .3, w * .3]):
                            q = p[j] + o * off; r = 0.8; V = []
                            for sx, sn in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                                e = q + d * r * sx + o * r * sn; V += [[e[0], e[1], zg[j] - 5, 0], [e[0], e[1], z[j] - 1.0, 0]]
                            I = []
                            for f in range(4): a_, b_ = f * 2, ((f + 1) % 4) * 2; I += [a_, b_, a_ + 1, b_, b_ + 1, a_ + 1]
                            st.add(np.array(V), np.tile([MAT['deckside'], 128, 0, 0], (8, 1)), I)
    # towers, cables and trusses, once per crossing, in the tile holding its midpoint
    for (nm, kind), (sp, sz, mx, mn, sw) in SPANS.items():
        if x0 <= mx < x0 + TILE and n0 <= mn < n0 + TILE:
            superstructure(st, sp, sz, height(sp[:, 0], sp[:, 1]), kind, sw)
    # hand-authored structures (bridges, infrastructure), in the tile holding their anchor
    for md in MODELS:
        if md['kind'] != 'structure': continue
        ax, an = md['anchor']
        if not (x0 <= ax < x0 + TILE and n0 <= an < n0 + TILE): continue
        # NOT `base`: that name is the ground mesh, three lines down. Shadowing it with this
        # float cost three ground tiles -- Lions Gate, the Second Narrows and Burrard -- which
        # failed with "'float' object has no attribute 'arrays'" and were written as holes.
        # Latent since structure models were added and only reachable once one is placed.
        v = md['xyz']; mz = model_base(md, ax, an)
        V = np.column_stack([v[:, 0], v[:, 1], v[:, 2] + mz, np.zeros(len(v))])
        st.add(V, np.tile([md['mat'], 128, 0, 0], (len(V), 1)), md['idx'].reshape(-1))
    S_ = {**secs('b', base, x0 + 500, n0 + 500), **secs('o', ov_, x0 + 500, n0 + 500), **secs('s', st, x0 + 500, n0 + 500), **secs('w', wa, x0 + 500, n0 + 500)}
    if not S_: return None
    write(f'{OUT}/g/{tx}_{ty}.bin', {}, S_)
    return (tx, ty, base.n, ov_.n, st.n)

def far_tile(tx, ty):
    SZ = 4000; x0, n0 = tx * SZ, ty * SZ; bx = box(x0, n0, x0 + SZ, n0 + SZ)
    if not bx.intersects(LIMIT): return None
    bx = bx.intersection(LIMIT)
    land, oc, inl, wt, pr = land_water(bx, 6)
    if land.is_empty and inl.is_empty: return None
    cells = grid_cells(x0, n0, SZ, 32); ct = STRtree(cells); base, ov_, wa = Mesh(), Mesh(), Mesh()
    drape(base, land, cells, ct, MAT['land'], height); skirt_edges(base, land, bx, height, 7, MAT['seawall'])
    for q, k in wt:
        if q.area < 3000: continue
        lvl = W_ITEMS[k][1]; hf = (lambda x, n, l=lvl: np.full(np.shape(x), l)) if lvl is not None else (lambda x, n: np.maximum(bil(LOWG, x, n) - 0.4, 0.75))
        drape(wa, q.simplify(5).buffer(0), cells, ct, MAT['water'], hf)
    byc = collections.defaultdict(list)
    for k in ar_tree.query(bx, predicate='intersects'):
        if AREAS[k][0].area > 4000 and AREAS[k][1] not in ('parking', 'pitch', 'track', 'playground', 'pool') or AREAS[k][0].area > 15000: byc[AREAS[k][1]].append(k)
    for c in area_order:
        for k in byc.get(c, []):
            g = AREAS[k][0].simplify(8); q = shapely.intersection(g if g.is_valid else g.buffer(0), bx); q = shapely.intersection(q, land); drape(ov_, q, cells, ct, MAT[c], height, rnd=k % 256)
    for k in sorted(rd_tree.query(bx, predicate='intersects'), key=lambda k: -ROADS[k][1]):
        g, cl, mat, w, br, ly, one, nl, _, link, *_r = ROADS[k]
        if cl > 5: continue
        for p in clip_lines(g.simplify(4), bx):
            c = densify(shapely.get_coordinates(p)[:, :2], 125); z = height(c[:, 0], c[:, 1])
            if ('r', k) in PROF: s, pp, zz = PROF[('r', k)]; z = np.maximum(z, np.interp([shapely.line_locate_point(g, shapely.points(q)) for q in c], s, zz))
            ribbon(ov_, c, w + (2.5 if cl < 5 else 1.0), mat, z, min(nl, 15) | (16 if one else 0), cap=False)
    for k in rl_tree.query(bx, predicate='intersects'):
        if RAILS[k][0].length < 40 or RAILS[k][5]: continue
        g_ = RAILS[k][0]
        for p in clip_lines(g_.simplify(4), bx):
            c = densify(shapely.get_coordinates(p)[:, :2], 125); z = height(c[:, 0], c[:, 1])
            # A rail line on a bridge rides its deck, the same way the road above does two
            # loops up. Without this the track was laid on the terrain, and under a bridge the
            # terrain is the water: the Second Narrows rail crossing had its lift span standing
            # over a line of rail running along the bottom of the inlet. PROF already holds the
            # deck profile for every bridge way -- rails included, BRR builds it -- so the only
            # thing missing was asking for it.
            if ('t', k) in PROF:
                s_, pp_, zz_ = PROF[('t', k)]
                z = np.maximum(z, np.interp([shapely.line_locate_point(g_, shapely.points(q)) for q in c], s_, zz_))
            ribbon(ov_, c, 4, MAT['rail'], z, 0, cap=False)
    for k in rn_tree.query(bx, predicate='intersects'):
        g, kd, w = RUN[k]
        for p in clip_lines(g, bx): c = densify(shapely.get_coordinates(p)[:, :2], 125); ribbon(ov_, c, w, MAT[kd], height(c[:, 0], c[:, 1]), 0, cap=False)
    S_ = {**secs('b', base, x0 + 2000, n0 + 2000), **secs('o', ov_, x0 + 2000, n0 + 2000), **secs('w', wa, x0 + 2000, n0 + 2000)}
    # int16/16 covers ±2047 m; the 4 km tile spans ±2000
    if not S_: return None
    write(f'{OUT}/f/{tx}_{ty}.bin', {}, S_)
    return (tx, ty, base.n, ov_.n)

# ------------------------------------------------------------------ buildings
LIMIT = area_box(ONLY) if ONLY in AREA_BOXES else box(X0, N0, X1, N1)
STY = {k: i for i, k in enumerate(['wood', 'brick', 'brownstone', 'stone', 'concrete', 'glass', 'industrial', 'civic', 'structure', 'modern'])}

MODELS = _models.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models'),
                      fwd, MAT.get, lambda s_: STY.get(s_), log)
MODEL_REPLACES = {m['replaces'] for m in MODELS if m['replaces']}
for _m in MODELS:
    if _m['replaces']:
        for _k in [k for k in SPANS if k[0] == _m['replaces']]:
            del SPANS[_k]
            log(f'  {_m["name"]} replaces the generated {_k[0]}')
# A bridge deck's height comes from the LiDAR surface along its centreline (see profile()).
# For a through truss or a through arch that surface is the superstructure, not the road, so
# the deck gets drawn on top of the steel instead of running through it: sampled down the
# middle, Burrard reads 45-47 m everywhere between its galleries, because the arch fills the
# whole cross-section. Its roadway is at 36 and the arch crowns at 46.9, and the bake drew the
# road over the arch. The deck is visible in the LiDAR, but only outboard of the arch ribs at
# +-12 to +-16 m, and sampling that wide falls off the deck entirely on the approaches.
# A model that declares deck_z has already measured the roadway, so let it say. Only the
# model's own extent is overridden, blended to the LiDAR profile either side.
MODEL_DECK = {m['replaces']: m for m in MODELS if m.get('deck_z') is not None and m['replaces']}
for _tag, _idxs, _arr, _ni in (('r', BR, ROADS, 8), ('t', BRR, RAILS, 4)):
    for _i in _idxs:
        _md = MODEL_DECK.get((_arr[_i][_ni] or '').strip())
        if _md is None:
            continue
        _s, _p, _z = PROF[(_tag, _i)]
        (_x0, _n0), (_x1, _n1) = _md['xy_min'], _md['xy_max']
        _in = (_p[:, 0] >= _x0) & (_p[:, 0] <= _x1) & (_p[:, 1] >= _n0) & (_p[:, 1] <= _n1)
        if not _in.any():
            continue
        _a = int(np.argmax(_in)); _b = len(_in) - 1 - int(np.argmax(_in[::-1]))
        _was = float(np.median(_z[_a:_b + 1]))
        # anchor on the last station outside the model either side, so the joins stay smooth
        _kx = [_s[_a - 1] if _a > 0 else _s[_a] - 1.0, (_s[_a] + _s[_b]) / 2,
               _s[_b + 1] if _b + 1 < len(_s) else _s[_b] + 1.0]
        _kv = [float(_z[_a - 1]) if _a > 0 else _md['deck_z'], _md['deck_z'],
               float(_z[_b + 1]) if _b + 1 < len(_z) else _md['deck_z']]
        _z[_a:_b + 1] = np.interp(_s[_a:_b + 1], _kx, _kv)
        PROF[(_tag, _i)][2] = _z
        log(f'  {_md["name"]}: {_arr[_i][_ni]} deck set to {_md["deck_z"]:.1f} m over '
            f'{_s[_b] - _s[_a]:.0f} m; the LiDAR surface there read {_was:.1f} m')
# Reading structures straight off the LiDAR surface, for the port's unmapped industry.
#
# The gate is veg5.npy, Metro Vancouver's land cover, used as a negative filter: extrude the
# tall surface except where the land cover says it is a plant. The obvious gate -- only inside
# OSM industrial land use -- was tried first and is wrong here, because OSM tags the Roberts
# Bank terminals 'reserve' and 'wetland' and puts no industrial polygon, no rail and no road
# on them at all. Asking the land cover "is this a building?" fails too; it calls the reclaimed
# ground under both terminals Water. Asking "is this a tree?" is the question it answers well.
STRUCT_MIN = 4.0          # below this is trucks, single-stacked containers and noise
STRUCT_MAX = 80.0         # Westshore's shiploaders are ~70 m; past 80 is transmission wire
STRUCT_BAND = 4.0         # height quantisation; a crane becomes a few stepped terraces
STRUCT_MIN_AREA = 40.0    # m2, drops vectorised speckle
VEG = np.load(GEO + '/ras/veg5.npy', mmap_mode='r') if os.path.exists(GEO + '/ras/veg5.npy') else None
if VEG is None:
    log('no veg5.npy: structures will not be read off the LiDAR surface '
        '(run tools/bake/fetch_landcover.py)')
# Was anything standing here when somebody flew it before? 0 no older look, 1 was bare,
# 2 was standing. A ship moves between flights and a crane does not, and nothing else in a
# static surface tells them apart: Overture's ocean polygon covers the Deltaport, Westshore and
# Centerm wharves alike, and Centerm's deck sits lower than boats afloat in Coal Harbour.
# Only meaningful where two epochs exist, which is the city and its harbour. See epoch_mask.py.
WAS = np.load(GEO + '/ras/was10.npy', mmap_mode='r') if os.path.exists(GEO + '/ras/was10.npy') else None
if WAS is None:
    log('no was10.npy: vessels moored during the scan will be built as structures '
        '(run tools/bake/epoch_mask.py)')
# Water where a structure read off the surface is a vessel rather than a building, for the
# berths that only one flight has ever seen and where the epoch test therefore cannot help.
# Hand-maintained because no open dataset marks a berth: OSM gives Centerm and Vanterm no
# landuse and no pier, and tags Roberts Bank a nature reserve.
BERTHS = []
BERTH_FILE = os.path.join(os.path.dirname(__file__), 'data', 'berths.geojson')
if os.path.exists(BERTH_FILE):
    for f in json.load(open(BERTH_FILE))['features']:
        g = to_local(shapely.geometry.shape(f['geometry']))
        BERTHS.append(g if g.is_valid else g.buffer(0))
    if BERTHS: log('berths', len(BERTHS), 'from data/berths.geojson')
berth_tree = STRtree(BERTHS) if BERTHS else None
# Berth faces: seaward of each, only things taller than keep_above survive. The cranes are the
# tallest objects on a container quay by a wide margin and they stand in a line, so a height
# floor applied on the water side alone takes the moored ships and leaves the cranes. See
# data/quays.geojson for why the five more obvious tests do not work.
QUAYS = []
QUAY_FILE = os.path.join(os.path.dirname(__file__), 'data', 'quays.geojson')
if os.path.exists(QUAY_FILE):
    for f in json.load(open(QUAY_FILE))['features']:
        p = f['properties']
        ln = to_local(shapely.geometry.shape(f['geometry']))
        br = math.radians(p.get('seaward_bearing', 0))
        QUAYS.append(dict(line=ln, nrm=(math.sin(br), math.cos(br)),
                          off=float(p.get('offset_m', 20)), keep=float(p.get('keep_above_m', 35)),
                          name=p.get('name', '?')))
    if QUAYS: log('quay faces', len(QUAYS), 'from data/quays.geojson')
quay_tree = STRtree([q['line'] for q in QUAYS]) if QUAYS else None
hoods = json.load(open(GEO + '/misc/hoods.geojson'))
HOODS = []
for f in hoods['features']:
    g = to_local(shapely.geometry.shape(f['geometry'])); g = g if g.is_valid else g.buffer(0); HOODS.append((f['properties'].get('name') or f['properties'].get('Name') or f['properties'].get('neighborhood') or '?', g))
HTREE = STRtree([g for _, g in HOODS])
# Vancouver's local areas are coarser than Boston's neighbourhoods, so these only steer the
# representative facade material: glass point towers downtown, heritage brick in the old
# warehouse districts, wood frame almost everywhere else.
GLASS = {'Downtown', 'West End', 'Fairview'}
BRICK = {'Strathcona', 'Mount Pleasant', 'Grandview-Woodland'}
rows = con.execute(f"select height, num_floors, min_height, roof_shape, subtype, class, has_parts, name, wkb, id from '{GEO}/overture/building.parquet'").fetchall()
bg = shapely.from_wkb([bytes(r[8]) for r in rows]); bg = shapely.transform(bg, lambda c: np.column_stack(fwd(c[:, 0], c[:, 1])))
cent = shapely.get_coordinates(shapely.centroid(bg)); bt = np.floor(cent / TILE).astype(int); BYT = collections.defaultdict(list)
for k, (a, b) in enumerate(bt): BYT[(int(a), int(b))].append(k)
BAREA = shapely.area(bg)
NB = [(g.representative_point(), n, b, g.area) for g, n, b, h, wd in L['named_building']]; NBT = STRtree([x[0] for x in NB])
log('overture buildings', len(rows), 'hoods', len(HOODS))
def hood_at(x, n):
    r = HTREE.query(shapely.points(x, n), predicate='within'); return HOODS[r[0]][0] if len(r) else ''
def style(hood, h, area, cls, sub, rnd):
    if cls in ('industrial', 'warehouse', 'factory', 'hangar') or sub == 'industrial': return 'industrial'
    if cls in ('church', 'cathedral', 'chapel', 'civic', 'government', 'library', 'museum', 'courthouse', 'university', 'college', 'school', 'hospital') or sub in ('civic', 'religious', 'education', 'medical'):
        return 'glass' if h > 60 and rnd < .4 else ('brick' if rnd < .5 else 'civic')
    # the skyline is glass point towers on concrete podiums, not a masonry one
    if h > 70: return 'glass' if rnd < .84 else 'concrete'
    if h > 28: return 'glass' if (hood in GLASS and rnd < .74) else ('modern' if rnd < .4 else 'concrete' if rnd < .72 else 'glass')
    if hood in BRICK: return 'brick' if rnd < .78 else ('stone' if rnd < .88 else 'wood')
    if h < 14.5 and area < 420: return 'wood' if rnd < .93 else 'brick'   # the house stock is overwhelmingly wood frame
    if area > 1800 and h < 13: return 'industrial' if rnd < .6 else 'concrete'
    return 'wood' if rnd < .42 else 'brick' if rnd < .68 else 'concrete' if rnd < .88 else 'modern'
# Named landmarks get the material they are known for. (pattern, style, tint)
# tints, read by the building shader: 1 gilded dome · 2 mirror glass · 3 white steeple · 5 ballpark green · 6 lit sign · 9 white structure
# Matched against Overture's name, which carries 1,899 named buildings inside the phase 1 area.
LANDMARKS = [(re.compile(p, re.I), sty, tint) for p, sty, tint in [
    (r'^canada place|convention centre west', 'structure', 9), (r'^bc place', 'structure', 9), (r'^science world', 'structure', 9),
    (r'shangri-?la|^trump|vancouver house|^living shangri', 'glass', 0), (r'harbour centre|^one wall centre|bentall|^scotia tower|^td tower|^mnp tower', 'glass', 2),
    (r'marine building|^sun tower|christ church cathedral|^law courts|art gallery|^orpheum|hotel vancouver', 'stone', 0),
    (r'^woodward|gastown|^dominion building|^hotel europe', 'brick', 0),
    (r'^rogers arena|^queen elizabeth theatre|^vancouver public library', 'concrete', 0), (r'^lions gate|^burrard bridge|^cambie bridge', 'structure', 9)]]
def landmark(nm):
    for rx, sty, tint in LANDMARKS:
        if rx.search(nm or ''): return sty, tint
    return None
# A model with no `replaces` has no Overture building behind it and so no real name to show when
# somebody clicks it. Its file name is the next best thing: sun-tower.obj reads better as
# "Sun Tower" than as itself.
def pretty(f): return re.sub(r'\.obj$', '', f).replace('-', ' ').replace('_', ' ').title()
def rnd01(x, n): return (math.sin(x * 12.9898 + n * 78.233) * 43758.5453) % 1.0
# A building's own key: the first 12 hex digits of its Overture id. Stable across rebuilds,
# which the tile-local index is not -- a tile's buildings are in whatever order the Overture
# table came back in, so "the fourth record in tile 0_0" means a different building after the
# next Overture release. 48 bits over 250,000 footprints is a one in four thousand chance of
# any collision at all, against 36 bytes a building for the whole id in every tile header.
def bkey(oid): return re.sub(r'[^0-9a-f]', '', (oid or '').lower())[:12]
# Footprints to leave out: things standing in the water, canopies traced as buildings, polygons
# simply drawn wrong. Judged by eye in the dev edit mode (web/src/ui/edit.ts) and committed, so
# a rebuild does not undo the judgement. Listing nothing is the normal state.
REMOVED = set()
_RM = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'removals.json')
if os.path.exists(_RM):
    try:
        _r = json.load(open(_RM))
        REMOVED = {str(k).lower() for k in (_r.get('buildings', []) if isinstance(_r, dict) else _r)}
        _ZN = _r.get('zones', []) if isinstance(_r, dict) else []
    except Exception as _e:
        log(f'removals.json unreadable, removing nothing: {_e}'); _ZN = []
else: _ZN = []
if REMOVED: log('removals', len(REMOVED), 'buildings from removals.json')
# Painted areas: "build nothing here". A key removes one named building, which is the right tool
# for a tower and the wrong one for a shoreline -- the mess along a berth is a ship that was tied
# up when the aircraft flew, read off the LiDAR surface by the structure pass, and it has no
# name to remove. An area has no such requirement: it removes whatever the bake would invent
# inside it.
#
#   mode 'generated' (the default) takes only the invented shapes, so a real warehouse on the
#     same pier survives. This is what shoreline clean-up wants.
#   mode 'all' also takes Overture's buildings. Blunter, and occasionally what you mean.
#
# Stored in removals.json as lon/lat rings, because that is what survives a change of frame.
ZONES = {'generated': [], 'all': []}
for _z in _ZN if isinstance(_ZN, list) else []:
    try:
        _ring = [(float(a), float(b)) for a, b in _z.get('poly', [])]
        if len(_ring) < 3: continue
        _p = to_local(Polygon(_ring))
        if not _p.is_valid: _p = _p.buffer(0)
        if _p.is_empty: continue
        ZONES['all' if _z.get('mode') == 'all' else 'generated'].append((_z.get('name') or _z.get('id') or '?', _p))
    except Exception as _e:
        log(f'  zone skipped, unreadable: {str(_e)[:80]}')
_ZTREE = {k: (STRtree([p for _, p in v]) if v else None) for k, v in ZONES.items()}
def in_zone(geom, kind):
    """Is this shape inside a painted area?

    kind='generated' is asked by the structure pass, and an 'all' area catches those too --
    "remove everything here" has to include the invented shapes or it does not mean what it says.
    kind='real' is asked for an Overture footprint, and only an 'all' area takes one of those.
    """
    pt = geom.representative_point()
    for k in (('generated', 'all') if kind == 'generated' else ('all',)):
        t = _ZTREE[k]
        if t is None: continue
        for j in t.query(pt):
            if ZONES[k][j][1].contains(pt): return True
    return False
if any(ZONES.values()):
    log('zones', len(ZONES['generated']), "'generated' +", len(ZONES['all']), "'all' from removals.json")
# Read a roof as a stack of tiers instead of as one height. On by default since the 16 December
# integration; BAKE_TIERS=0 goes back to one prism per footprint.
#
# It was opt-in while it was being judged, because it changes what the city looks like, not just
# how it is built: Overture states 25 m for Park Place and the surface has 140, and 17 buildings
# on the downtown tile are at least 40 m taller than the single prism draws them. The side-by-side
# is in tools/massing/README.md and in OVERNIGHT_REPORT-geometry.md, and the reading it gives is
# the better one -- a skyline instead of a plateau -- for 0.9-1.8% more triangles on screen.
TIERS = os.environ.get('BAKE_TIERS', '1') == '1'
if TIERS:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'massing'))
    import tiers as _tiers
    log('roofs read as tiers (tools/massing/tiers.py); BAKE_TIERS=0 for one prism per footprint')
# Roof colour measured off the city's imagery basemap, carried to the shader as four bytes a
# vertex. On by default wherever the tiers are, because the two together are the thing that was
# being judged; BAKE_COLOUR=0 turns it off and BAKE_COLOUR=1 turns it on without the tiers.
#
# This is the one part of the bake that talks to a network, so it is written to not matter if
# it fails: a patch that will not fetch leaves that tile's buildings with no colour and the
# shader falls back to the palette, which is what every tile looked like before this existed.
# Patches are cached on disk by bounding box, so a second run over the same ground is free.
COLOUR = os.environ.get('BAKE_COLOUR', '1' if TIERS else '0') == '1'
_ORTHO_FAILED = set()
if COLOUR:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'massing'))
    import look as _look, ortho as _ortho
    log('roof colour from ' + _ortho.SERVICE.rsplit('/services/', 1)[-1])


def roof_rgb(poly):
    """A building's measured roof colour, or None if the imagery cannot answer for it."""
    if not COLOUR: return None
    key = (round(poly.bounds[0] / 500), round(poly.bounds[1] / 500))
    if key in _ORTHO_FAILED: return None
    try:
        return _ortho.roof_colour(poly.bounds, poly)
    except Exception as e:
        _ORTHO_FAILED.add(key)                 # one complaint per 500 m square, then give up
        log(f'  no imagery for {key}, those buildings keep the palette: {str(e)[:70]}')
        return None
class BMesh:
    def __init__(s): s.p = []; s.a = []; s.i = []; s.c = []; s.n = 0; s.info = []; s.lit = False
    def add(s, v, base, sty, rnd, idx, top, ox, on, tint=0, rgb=None):
        q = np.empty((len(v), 4), 'i2'); q[:, 0] = np.clip(np.round((v[:, 0] - ox) * Q), -32767, 32767); q[:, 1] = np.clip(np.round(v[:, 2] * Q), -32767, 32767)
        q[:, 2] = np.clip(np.round(-(v[:, 1] - on) * Q), -32767, 32767); q[:, 3] = np.clip(np.round((v[:, 2] - base) * 8), -32767, 32767)
        a = np.tile(np.array([sty, int(rnd * 255), min(255, int(round(top - base))), tint], 'u1'), (len(v), 1))
        # Measured colour, rgb plus how far to trust it. 0 means nothing was measured, which is
        # also what the attribute reads as when a tile has no `c` section at all, so a building
        # without a colour and a whole city baked without colour look the same to the shader.
        col = np.tile(np.array([*(rgb or (0, 0, 0)), 0 if rgb is None else 200], 'u1'), (len(v), 1))
        if rgb is not None: s.lit = True
        s.p.append(q); s.a.append(a); s.c.append(col); s.i.append(np.asarray(idx, 'i8').reshape(-1) + s.n); s.n += len(v)
    def secs(s, pre=''):
        if not s.n: return {}
        i = np.concatenate(s.i).astype('u4'); i = i.astype('u2') if s.n < 65536 else i
        out = {pre + 'p': np.concatenate(s.p), pre + 'a': np.concatenate(s.a), pre + 'i': i}
        # only carry the section when something in the tile actually has a colour; an all-zero
        # `c` is three bytes a vertex saying nothing
        if s.lit: out[pre + 'c'] = np.concatenate(s.c)
        return out
def extrude(p, z0, z1, below=4.0):
    ext = [np.asarray(shapely.geometry.polygon.orient(p).exterior.coords)[:-1, :2]] + [np.asarray(r.coords)[:-1, :2] for r in shapely.geometry.polygon.orient(p).interiors]
    V, I, n = [], [], 0
    for r in ext:
        k = len(r); V.append(np.column_stack([r, np.full(k, z0 - below)])); V.append(np.column_stack([r, np.full(k, z1)])); j = (np.arange(k) + 1) % k; a = np.arange(k)
        I.append(np.column_stack([n + a, n + j, n + k + a, n + j, n + k + j, n + k + a])); n += 2 * k
    v = np.concatenate(ext); t = earcut.triangulate_float64(v, np.cumsum([len(r) for r in ext]).astype('u4')).reshape(-1, 3)
    if len(t):
        A = v[t]; cr = (A[:, 1, 0] - A[:, 0, 0]) * (A[:, 2, 1] - A[:, 0, 1]) - (A[:, 1, 1] - A[:, 0, 1]) * (A[:, 2, 0] - A[:, 0, 0]); t = np.where((cr < 0)[:, None], t[:, ::-1], t)
        V.append(np.column_stack([v, np.full(len(v), z1)])); I.append(t + n)
    return np.concatenate(V), np.concatenate([x.reshape(-1) for x in I])
def obb(p):
    r = shapely.minimum_rotated_rectangle(p)
    if r.geom_type != 'Polygon': return None
    c = np.asarray(shapely.geometry.polygon.orient(r).exterior.coords)[:4, :2]; a, b = np.hypot(*(c[1] - c[0])), np.hypot(*(c[2] - c[1]))
    if a < b: c = np.roll(c, -1, axis=0); a, b = b, a
    return c, a, b, r.area
def gable(c, z0, eave, ridge, hip, below=4.0):
    m1, m2 = (c[1] + c[2]) / 2, (c[3] + c[0]) / 2; d = m2 - m1; m1, m2 = m1 + d * hip, m2 - d * hip
    V = np.array([[*q, z0 - below] for q in c] + [[*q, eave] for q in c] + [[*m1, ridge], [*m2, ridge]])
    I = []
    for k in range(4): j = (k + 1) % 4; I += [k, j, 4 + k, j, 4 + j, 4 + k]
    I += [4, 5, 8, 4, 8, 9, 6, 7, 9, 6, 9, 8, 5, 6, 8, 7, 4, 9]
    return V, np.array(I)
def building_tile(tx, ty):
    x0, n0 = tx * TILE, ty * TILE; ox, on = x0 + 500, n0 + 500; B, M = BMesh(), BMesh(); names = {}; info = []; keys = []; tall = []
    mask = np.zeros((520, 520), bool); T = Affine(2, 0, x0 - 20, 0, -2, n0 + TILE + 20)
    def emit_mid(foot, z0, top, sty, r, tint=0, rgb=None):
        o = obb(foot)
        if o is None: return
        c, a, b, ar = o
        if foot.area / max(ar, 1) > 0.72 or foot.area < 350: v, i = extrude(Polygon(c), z0, top, 3)
        else:
            s = foot.simplify(2.5)
            if not s.is_valid or s.geom_type != 'Polygon': s = Polygon(c)
            v, i = extrude(Polygon(s.exterior), z0, top, 3)
        M.add(v, z0, sty, r, i, top, ox, on, tint, rgb); tall.append((v, z0, sty, r, i, top, foot.area, tint, rgb))
    def rec(x_0, n_0, x_1, n_1, z0, top, name, key=''):
        k = 0
        if name: k = names.setdefault(name, len(names) + 1)
        info.append([round((x_0 - ox) * 4), round((n_0 - on) * 4), round((x_1 - ox) * 4), round((n_1 - on) * 4), round(z0 * 4), round(top * 4), k])
        # one key per info row, in the same order, so the client can name what it picked
        keys.append(key)
    # Boston had an official 3D model to lay down first. Vancouver publishes no equivalent, so
    # every building here is an Overture footprint raised to a LiDAR-measured height, which is
    # the path Boston already used for everything outside the city line.
    ks = BYT.get((tx, ty), [])
    if ks:
        gs = [bg[k] for k in ks]; lab = rasterize([(g, i + 1) for i, g in enumerate(gs)], out_shape=(520, 520), transform=T, dtype='i4')
        r0 = int((N_END - (n0 + TILE + 20)) / 2); c0 = int((x0 - 20 - GX0) / 2); H = np.full((520, 520), 65535, 'u2')
        rr, cc = slice(max(r0, 0), min(r0 + 520, HAG.shape[0])), slice(max(c0, 0), min(c0 + 520, HAG.shape[1])); H[rr.start - r0:rr.stop - r0, cc.start - c0:cc.stop - c0] = HAG[rr, cc]
        order = np.argsort(lab, axis=None, kind='stable'); sl = lab.ravel()[order]; sh = H.ravel()[order]
        # the same window again as metres and NaN, plus the canopy beside it, which is what
        # tiers_for wants. Only built when it is going to be used.
        if TIERS:
            Hm = np.where(H == 65535, np.nan, H).astype('f4') / 10
            Cm = np.zeros((520, 520), 'f4'); Cm[rr.start - r0:rr.stop - r0, cc.start - c0:cc.stop - c0] = CAN[rr, cc]
            Cm = np.where(Cm > 60000, 0, Cm) / 10
            others = shapely.union_all(gs)
        for i, k in enumerate(ks):
            hgt, fl, minh, rs, sub, cls, parts, name, _, oid = rows[k]; g = gs[i]; a, b = np.searchsorted(sl, [i + 1, i + 2]); cell = sh[a:b]; x, n = cent[k]
            if BAREA[k] < 12: continue
            bk = bkey(oid)
            if bk and bk in REMOVED: continue
            # only an 'all' area takes a real footprint; a 'generated' one leaves it standing
            if ZONES['all'] and in_zone(g, 'real'): continue
            # a hand-made model of this building stands in for its footprint, so do not also
            # extrude the footprint: a box would sit inside the model
            if name and name in MODEL_REPLACES: continue
            cell = cell[cell != 65535] / 10.0; h = None; eave = None; est = False
            if len(cell) >= 2:
                p30, p60, p92 = np.percentile(cell, [30, 60, 92]); med = cell[cell > 2.0]
                if p60 > 2.2: h = float(p92 if BAREA[k] < 350 else np.percentile(cell, 80)); eave = float(p30)
            if hgt and hgt > 2: h = float(hgt)
            elif fl and (h is None or h < fl * 2.4): h = fl * 3.3 + 1
            if h is None: h = 3.2 if BAREA[k] < 40 else 7.5 if BAREA[k] < 400 else 8; est = True
            h = float(np.clip(h, 2.4, 260)); r = rnd01(x, n); parts_ = list(polys(g))
            lm = landmark(name)
            # ---- tiers, when asked for. One footprint, several stacked prisms.
            if TIERS:
                ts, tf = _tiers.tiers_for(g, Hm, Cm, T, others=others)
                # Overture's height is kept for the top tier where the surface agrees with it:
                # a percentile of a pitched crown comes in a few metres low. Where they
                # disagree badly the surface wins, which is the whole point.
                if ts and hgt and abs(hgt - tf['max_height']) <= max(6.0, .12 * tf['max_height']):
                    ts[-1]['level'] = float(hgt)
                if ts:
                    cg = shapely.get_coordinates(g); z0 = float(height(cg[:, 0], cg[:, 1]).min())
                    sty, tint = (STY[lm[0]], lm[1]) if lm else (STY[style(hood_at(x, n), ts[-1]['level'], BAREA[k], cls or '', sub or '', r)], 0)
                    top = z0 + ts[-1]['level']
                    rec(*g.bounds, z0, top, name or '', bk)
                    # measured off the topmost tier: that is the roof a camera over the city
                    # sees, and the only part of the building the imagery can show
                    rgb = roof_rgb(max(polys(ts[-1]['parts'][0]) or parts_, key=lambda q: q.area))
                    floor = z0
                    for ti, t_ in enumerate(ts):
                        lvl = z0 + t_['level']
                        if lvl <= floor + .5: continue
                        for part in t_['parts']:
                            for p in polys(part):
                                v, t = extrude(p, floor, lvl, 3.0 if ti == 0 else 1.0)
                                B.add(v, z0, sty, r, t, top, ox, on, tint, rgb)
                        floor = lvl
                    emit_mid(max(parts_, key=lambda q: q.area), z0, top, sty, r, tint, rgb)
                    continue
                # no tierable surface: fall through to the single prism, as before
            for p in parts_:
                c = shapely.get_coordinates(p); z0 = float(height(c[:, 0], c[:, 1]).min()); area = p.area; o = obb(p)
                sty, tint = (STY[lm[0]], lm[1]) if lm else (STY[style(hood_at(x, n), h, area, cls or '', sub or '', r)], 0)
                if o is None: continue
                rec(*p.bounds, z0, z0 + h, name or '', bk)
                rgb = roof_rgb(p)
                if sty == 0 and area < 420 and o[3] and area / o[3] > 0.6 and 4 < h < 14 and o[2] > 4:
                    # LiDAR gives ridge height; pitch is representative
                    rise = min(o[2] * .42, h * .42, 4.2) * (0.55 + r * .45); rise = min(rise, max(1.0, h - 2.6)); hip = 0.0 if r < .7 else min(.3, o[2] / o[1] * .4)
                    ps = p.simplify(0.6); 
                    if area / o[3] > 0.83: v, t = gable(o[0], z0, z0 + h - rise, z0 + h, hip)
                    else:
                        v, t = extrude(ps if ps.geom_type == 'Polygon' and ps.is_valid else p, z0, z0 + h - rise); v1, t1 = gable(o[0] * .86 + o[0].mean(0) * .14, z0, z0 + h - rise - .1, z0 + h, hip, 0); t = np.concatenate([t, t1 + len(v)]); v = np.concatenate([v, v1])
                    B.add(v, z0, sty, r, t, z0 + h, ox, on, tint, rgb)
                else:
                    ps = p.simplify(0.35)
                    if ps.geom_type != 'Polygon' or not ps.is_valid: ps = p
                    v, t = extrude(ps, z0, z0 + h); B.add(v, z0, sty, r, t, z0 + h, ox, on, tint, rgb)
                    if h > 18 and area > 250:   # plant room
                        q = p.buffer(-max(3, math.sqrt(area) * .2)); q = max(polys(q), key=lambda e: e.area, default=None)
                        if q is not None and q.area > 30: v, t = extrude(q.simplify(1), z0 + h, z0 + h + 3.2, 0.1); B.add(v, z0, sty, r, t, z0 + h, ox, on, tint, rgb)
                emit_mid(p, z0, z0 + (h if sty else h * .88), sty, r, tint, rgb)
        mask |= lab > 0

    # ---- structures nobody mapped, read off the LiDAR surface
    # Overture and OSM both stop at the terminal gate. Deltaport and Westshore have no building
    # footprint in either source -- zero, on all three of their tiles -- so the loop above built
    # nothing there and the busiest container terminal in Canada baked as empty asphalt. HRDEM
    # did measure them: 31 m of gantry crane at Roberts Bank, 70 m of coal stacker next door.
    # Where the height raster is the only description of a place, it is the one to use.
    #
    # Two things make this safe to do. It is gated on OSM calling the ground industrial, which
    # is how a crane is told from a cottonwood: outside the city there is no canopy class, so
    # raw height alone would extrude every hedgerow in Delta into a wall. And it is banded
    # rather than outlined -- these shapes are 17-25% fill, legs and booms with sky between --
    # so one prism around a blob would seal off a whole terminal. Slicing the surface into
    # height bands keeps a crane reading as a narrow ridge standing over a low apron.
    bxt = box(x0, n0, x0 + TILE, n0 + TILE)
    r0s, c0s = int((N_END - (n0 + TILE)) / 2), int((x0 - GX0) / 2)
    if VEG is not None and r0s >= 0 and c0s >= 0 and r0s + 500 <= HAG.shape[0] and c0s + 500 <= HAG.shape[1]:
        T2 = Affine(2, 0, x0, 0, -2, n0 + TILE)
        # veg5 is 5 m on the same frame origin; nearest-sample it onto these 2 m cells
        vr0, vc0 = int((N_END - (n0 + TILE)) / 5), int((x0 - GX0) / 5)
        vi = np.clip(vr0 + (np.arange(500) * 2 // 5), 0, VEG.shape[0] - 1)
        vj = np.clip(vc0 + (np.arange(500) * 2 // 5), 0, VEG.shape[1] - 1)
        plant = np.asarray(VEG[vi[:, None], vj[None, :]]).astype(bool)
        # Inside the city the canopy model is the better witness by a long way: it comes from
        # the vegetation returns of a 49 points/m2 classified cloud, against a 5 m land cover
        # fitted to 2020 satellite imagery. Measured without this, the land cover alone let
        # enough of Kitsilano's and Dunbar's street trees through to grow those tiles 26-35%,
        # and Mount Pleasant 62% -- all of it trees extruded as sheds. Outside the city chm2 is
        # nodata, reads as no canopy, and the land cover carries the gate by itself.
        can = np.asarray(CAN[r0s:r0s + 500, c0s:c0s + 500]).astype('f4') / 10
        plant |= np.where(can > 6000, 0, can) > 2.0
        # a plant's crown spreads past the cell the classifier put it in, so give it a margin
        yard = ~ndimage.binary_dilation(plant, iterations=2)
        # and nothing already built from a footprint
        yard &= ~ndimage.binary_dilation(mask[10:510, 10:510], iterations=2)
        # Bridges are drawn from OSM already, deck profile and all, so reading them off the
        # surface as well builds a second messy copy beside the real one: the Ironworkers
        # Memorial sprouts protrusions and the rail bridge next to it comes out doubled. A
        # bridge is also the one structure whose LiDAR return is nowhere near its own ground,
        # so the band heights are meaningless there.
        span = ([ROADS[k][0].buffer(ROADS[k][3] / 2 + 12) for k in rd_tree.query(bxt, predicate='intersects') if ROADS[k][4]]
                + [RAILS[k][0].buffer(14) for k in rl_tree.query(bxt, predicate='intersects') if RAILS[k][2]])
        if span:
            yard &= ~rasterize([(g, 1) for g in span if not g.is_empty], out_shape=(500, 500),
                               transform=T2, dtype='u1').astype(bool)
        # Vessels moored when the scan was flown. Where an older flight saw this ground bare,
        # whatever is standing on it now arrived and will leave: a ship, not a crane. Where
        # there was no older look (value 0) nothing is claimed and the cell is left alone.
        if WAS is not None:
            wi = np.clip(int((N_END - (n0 + TILE)) / 10) + (np.arange(500) * 2 // 10), 0, WAS.shape[0] - 1)
            wj = np.clip(int((x0 - GX0) / 10) + (np.arange(500) * 2 // 10), 0, WAS.shape[1] - 1)
            yard &= np.asarray(WAS[wi[:, None], wj[None, :]]) != 1
        # and the berths that only one flight has ever seen
        if berth_tree is not None:
            bk = berth_tree.query(bxt, predicate='intersects')
            if len(bk):
                yard &= ~rasterize([(BERTHS[k], 1) for k in bk], out_shape=(500, 500),
                                   transform=T2, dtype='u1').astype(bool)
        h = HAG[r0s:r0s + 500, c0s:c0s + 500].astype('f4') / 10
        h = np.where((h > STRUCT_MIN) & (h < STRUCT_MAX) & yard, h, 0)
        # ships moored when the scan was flown: seaward of a berth face, keep only the cranes
        if quay_tree is not None:
            qk = quay_tree.query(bxt.buffer(400), predicate='intersects')
            if len(qk):
                wx_ = x0 + (np.arange(500) * 2 + 1)
                wn_ = (n0 + TILE) - (np.arange(500) * 2 + 1)
                for k in qk:
                    q = QUAYS[k]
                    c = shapely.get_coordinates(q['line'])
                    ax, an = float(c[0][0]), float(c[0][1])
                    bx_, bn_ = float(c[-1][0]), float(c[-1][1])
                    tx_, tn_ = bx_ - ax, bn_ - an
                    L = math.hypot(tx_, tn_) or 1.0
                    tx_, tn_ = tx_ / L, tn_ / L
                    dx = wx_[None, :] - ax; dn = wn_[:, None] - an
                    sea = dx * q['nrm'][0] + dn * q['nrm'][1]       # metres seaward of the face
                    along = dx * tx_ + dn * tn_                     # metres along it
                    out = (sea > q['off']) & (along > -120) & (along < L + 120)
                    h = np.where(out & (h < q['keep']), 0, h)
        if (h > 0).any():
            # a 3x3 maximum first: at 2 m a crane leg is one cell wide and vectorises into
            # slivers, and taking the local max thickens it into something with a face
            h = ndimage.maximum_filter(h, 3) * (h > 0)
            band = np.ceil(h / STRUCT_BAND).astype('i2')          # 0 where nothing stands
            for geom, bv in shapes(band, mask=band > 0, transform=T2, connectivity=4):
                top_h = float(bv) * STRUCT_BAND
                p = shapely.geometry.shape(geom)
                if p.area < STRUCT_MIN_AREA:
                    continue
                p = p.simplify(1.5)
                if p.geom_type != 'Polygon' or not p.is_valid or p.area < STRUCT_MIN_AREA:
                    continue
                # a painted area: the ship at the berth, the rubbish under the deck
                if in_zone(p, 'generated'):
                    continue
                cc = shapely.get_coordinates(p)
                z0 = float(height(cc[:, 0], cc[:, 1]).min())
                sty = STY['structure'] if top_h > 12 else STY['industrial']
                r = rnd01(*p.representative_point().coords[0])
                v, t = extrude(p, z0, z0 + top_h)
                B.add(v, z0, sty, r, t, z0 + top_h, ox, on, 0)
                emit_mid(p, z0, z0 + top_h, sty, r)   # no colour: a crane is mostly sky
            mask[10:510, 10:510] |= band > 0
    # hand-authored building models go into the building mesh, so they take the same shading,
    # windows and night lighting as every other building rather than reading as terrain.
    #
    # Three things a model used to miss that a generated building got, all of them because the
    # model path skipped the code that hands them out:
    #
    #   the tint.  LANDMARKS gives Canada Place and BC Place tint 9, white structure, and the
    #     mirror-glass towers tint 2. B.add defaults tint to 0, so every model drew in its flat
    #     palette colour -- canada-place.obj came out the same grey as a warehouse while the
    #     generated footprint it replaced would have been white.
    #   the name.  rec() was passed md['name'], which is the file name. Clicking Science World
    #     in the city said "science-world.obj". The manifest already knows the real name: it is
    #     in `replaces`, because that is the Overture building the model stands in for.
    #   the mid LOD.  Generated buildings call emit_mid() and so exist in the m/ mesh the city
    #     swaps to at middle distance. Models did not, so the thirteen landmarks dropped out of
    #     the scene at the LOD line and reappeared on the way back in.
    for md in MODELS:
        if md['kind'] != 'building': continue
        ax, an = md['anchor']
        if not (x0 <= ax < x0 + TILE and n0 <= an < n0 + TILE): continue
        v = md['xyz']; base = model_base(md, ax, an)
        V = np.column_stack([v[:, 0], v[:, 1], v[:, 2] + base])
        top = float(V[:, 2].max())
        nm = md['replaces'] or pretty(md['name'])
        # the tint from LANDMARKS, but never the style: the manifest's `material` was chosen by
        # whoever authored the model, looking at the building, and is the better authority. A
        # tint is an extra the generated path would have applied on top of it.
        lm = landmark(nm); sty, tint = md['mat'], (lm[1] if lm else 0)
        r = rnd01(ax, an)
        hull = shapely.MultiPoint(V[:, :2]).convex_hull
        rgb = roof_rgb(hull) if hull.geom_type == 'Polygon' and hull.area > 20 else None
        B.add(V, base, sty, r, md['idx'].reshape(-1), top, ox, on, tint, rgb)
        rec(*shapely.MultiPoint(V[:, :2]).bounds, base, top, nm, 'model:' + md['name'])
        # The mid and far meshes get the model itself, not a simplification of it.
        #
        # The first attempt put its convex hull through emit_mid(), on the reasoning that the
        # m/ mesh exists to be cheap and a landmark is a few pixels wide at that distance. The
        # hull of Canada Place is a 567 m slab, and extruded from its base to the top of its
        # masts it drew a featureless white wall 60 m high across the whole of Coal Harbour --
        # which is what the city showed the moment the camera stepped past FULL.
        #
        # There is no cheap shape that stands in for a landmark. The reason a model exists at
        # all is that no generated form matches it, and that is as true at 2 km as at 200 m.
        # Nineteen models is about 25,000 triangles against the 94,908 vertices phase 1's far
        # mesh already carries, and they are exactly the things worth seeing from far away.
        idx = md['idx'].reshape(-1)
        M.add(V, base, sty, r, idx, top, ox, on, tint, rgb)
        tall.append((V, base, sty, r, idx, top, float(hull.area), tint, rgb))
    out = None
    if B.n:
        nl = [''] * (len(names) + 1)
        for k, v in names.items(): nl[v] = k
        write(f'{OUT}/b/{tx}_{ty}.bin', {'names': nl, 'keys': keys}, {**B.secs(), 'info': np.clip(np.array(info), -32767, 32767).astype('i2')}); write(f'{OUT}/m/{tx}_{ty}.bin', {}, M.secs()) if M.n else None
        out = (tx, ty, B.n, M.n)
    # ---- trees from LiDAR canopy maxima
    r0 = int((N_END - (n0 + TILE)) / 2); c0 = int((x0 - GX0) / 2); pts = np.zeros((0, 3)); H0 = None
    if r0 >= 0 and c0 >= 0 and r0 + 500 <= HAG.shape[0] and c0 + 500 <= HAG.shape[1]:
        # canopy from the vegetation returns alone, so no building can be mistaken for a tree;
        # the footprint mask stays as a backstop against misclassified roofs
        H = CAN[r0:r0 + 500, c0:c0 + 500].astype('f4') / 10; H[H > 6000] = 0; H0 = H.copy()  # before masking: a street tree stands in the road the mask removes
        bm = ndimage.binary_dilation(mask[10:510, 10:510], iterations=1); bx = box(x0, n0, x0 + TILE, n0 + TILE)
        T2 = Affine(2, 0, x0, 0, -2, n0 + TILE)
        kill = [g for g in (shapely.intersection(ocean_parts[k], bx) for k in oc_tree.query(bx, predicate='intersects')) if not g.is_empty] + [wt_geo[k] for k in wt_tree.query(bx, predicate='intersects')]
        kill += [ROADS[k][0].buffer(ROADS[k][3] / 2 + 5) for k in rd_tree.query(bx, predicate='intersects') if ROADS[k][4]] + [ROADS[k][0].buffer(ROADS[k][3] / 2 + 1) for k in rd_tree.query(bx, predicate='intersects') if ROADS[k][1] < 2] + [RUN[k][0].buffer(RUN[k][2] / 2 + 30) for k in rn_tree.query(bx, predicate='intersects')] + [RAILS[k][0].buffer(4) for k in rl_tree.query(bx, predicate='intersects')] + [AREAS[k][0] for k in ar_tree.query(bx, predicate='intersects') if AREAS[k][1] in ('aerodrome', 'pitch', 'apron')]
        if kill: bm |= rasterize([(g, 1) for g in kill if not g.is_empty], out_shape=(500, 500), transform=T2, dtype='u1').astype(bool)
        # 34 m was a New England hardwood ceiling; the firs and cedars in Stanley Park reach 70
        H = np.where(bm, 0, H); S = ndimage.gaussian_filter(H, .8); peak = (S == ndimage.maximum_filter(S, size=5)) & (H > 3.4) & (H < 72) & (S > 1.6)
        rr, cc = np.where(peak); pts = np.column_stack([cc * 2 + 1 + (np.sin(rr * 12.9 + cc * 7.7) * .9), 1000 - (rr * 2 + 1) + (np.cos(rr * 3.3 + cc * 9.1) * .9), H[rr, cc]])
        if len(pts) > 5200: pts = pts[np.argsort((rr * 7919 + cc * 104729) % 100003)[:5200]]
    # ---- the city's own street trees, which the canopy mask above has just removed
    # A street tree stands in the road, and the road is killed off above so that a parked bus
    # never becomes a maple. The city lists those trees by genus, so they come back here by
    # name instead of being guessed at.
    ct = CTREES.get((tx, ty))
    cpts = np.zeros((0, 4))
    if ct is not None and len(ct):
        lx, ly = ct[:, 0] - x0, ct[:, 1] - n0
        ins = (lx >= 0) & (lx < TILE) & (ly >= 0) & (ly < TILE)
        lx, ly, sp_, ch = lx[ins], ly[ins], ct[ins, 2], ct[ins, 3]
        hh_ = ch
        if H0 is not None and len(lx):
            # the survey height can be decades old, so take what the 2022 LiDAR saw where it saw
            # anything: the tallest return in the 6 m around the trunk
            rr_ = np.clip(((TILE - ly) / 2).astype(int), 0, 499); cc_ = np.clip((lx / 2).astype(int), 0, 499)
            win = np.stack([H0[np.clip(rr_ + dr, 0, 499), np.clip(cc_ + dc, 0, 499)] for dr in (-1, 0, 1) for dc in (-1, 0, 1)])
            m_ = win.max(0); hh_ = np.where(m_ > 3, m_, ch)
        ok = hh_ > 2
        cpts = np.column_stack([lx[ok], ly[ok], np.clip(hh_[ok], 0, 72), sp_[ok]])
    if len(pts) and len(cpts):
        # a canopy peak within 5 m of a listed tree is that tree; keep the city's name for it
        d, _ = cKDTree(cpts[:, :2]).query(pts[:, :2], distance_upper_bound=5.)
        pts = pts[~np.isfinite(d)]
    pts = np.vstack([np.column_stack([pts, np.zeros(len(pts))]), cpts]) if len(pts) else cpts
    tr = np.zeros((len(pts), 4), 'i2')
    if len(pts):
        z = height(pts[:, 0] + x0, pts[:, 1] + n0); tr[:, 0] = np.round((pts[:, 0] - 500) * Q); tr[:, 1] = np.round(z * Q); tr[:, 2] = np.round(-(pts[:, 1] - 500) * Q)
        # tenths of a metre in the low ten bits, species index above them: 102.3 m of headroom
        # against a 72 m ceiling, and room for 31 species, in the int16 that was already there
        tr[:, 3] = np.minimum(np.round(pts[:, 2] * 10), 1023) + pts[:, 3].astype(int) * 1024
        tr = tr[np.random.default_rng((tx + 100) * 1000 + ty + 100).permutation(len(tr))]
    li = LIGHTS.get((tx, ty)); la = np.zeros((0, 4), 'i2')
    if li is not None:
        # a lamp may carry its own height (bridge cables); nan means stand it on the ground
        z = np.where(np.isfinite(li[:, 2]), li[:, 2], height(li[:, 0], li[:, 1]))
        la = np.zeros((len(li), 4), 'i2'); la[:, 0] = np.round((li[:, 0] - ox) * Q); la[:, 1] = np.round(z * Q); la[:, 2] = np.round(-(li[:, 1] - on) * Q)
    if len(tr) or len(la): write(f'{OUT}/t/{tx}_{ty}.bin', {}, {'t': tr if len(tr) else None, 'l': la if len(la) else None})
    keep = [t for t in tall if t[5] - t[1] > 11 or t[6] > 380]
    return (tx, ty, B.n, M.n, len(tr), len(la), keep)
import csv as _csv
LIGHTS = collections.defaultdict(list)
# the city's export carries one "lat, lon" column rather than two, and a BOM on the header
for r in _csv.DictReader(open(GEO + '/misc/streetlights.csv', encoding='utf-8-sig')):
    try:
        lat, lon = (float(v) for v in r['geo_point_2d'].split(','))
        x, n = fwd(lon, lat)
    except Exception: continue
    # nan height means "stand it on the ground"; a bridge supplies its own, below
    LIGHTS[(int(x // TILE), int(n // TILE))].append((float(x), float(n), float('nan')))
# Lamps a model carries with it -- the cable lights of a suspension bridge. The city's
# street-lighting export covers city streets, so a provincial bridge has no lamps in it at all
# and reads at night as a bare deck floating over the water, which is how Lions Gate looked.
for _m in MODELS:
    _la = _m.get('lamps')
    if _la is None:
        continue
    for _x, _n, _z in _la:
        LIGHTS[(int(_x // TILE), int(_n // TILE))].append((float(_x), float(_n), float(_z)))
    log(f'{_m["name"]}: {len(_la)} cable lights')
LIGHTS = {k: np.array(v) for k, v in LIGHTS.items()}

# ---- street trees, by genus
# The city names the genus of all 184,190 of its trees, so a tree's shape and the colour it
# turns can be the species it actually is rather than a hash of where it stands. Group 0 is
# left for a tree found in the LiDAR canopy that the city does not list: a park Douglas fir or
# something in a back garden, which keeps the old guess-from-position behaviour.
# Order is fixed: the renderer indexes it, and it is published in meta.json as 'species'.
SPECIES = ['unknown', 'maple', 'cherry', 'oak', 'ash', 'hornbeam', 'linden', 'cedar', 'beech',
           'magnolia', 'crabapple', 'hawthorn', 'elm', 'ironwood', 'dogwood', 'chestnut',
           'douglas-fir', 'katsura', 'plane', 'pine', 'honey-locust', 'sweetgum', 'birch',
           'poplar', 'conifer', 'broadleaf']
SPI = {k: i for i, k in enumerate(SPECIES)}
GENUS = {'ACER': 'maple', 'PRUNUS': 'cherry', 'QUERCUS': 'oak', 'FRAXINUS': 'ash',
         'CARPINUS': 'hornbeam', 'TILIA': 'linden', 'THUJA': 'cedar', 'FAGUS': 'beech',
         'MAGNOLIA': 'magnolia', 'MALUS': 'crabapple', 'CRATAEGUS': 'hawthorn', 'ULMUS': 'elm',
         'PARROTIA': 'ironwood', 'CORNUS': 'dogwood', 'AESCULUS': 'chestnut',
         'PSEUDOTSUGA': 'douglas-fir', 'CERCIDIPHYLLUM': 'katsura', 'PLATANUS': 'plane',
         'PINUS': 'pine', 'GLEDITSIA': 'honey-locust', 'LIQUIDAMBAR': 'sweetgum',
         'BETULA': 'birch', 'POPULUS': 'poplar',
         # everything else that is unmistakably a conifer; the rest fall to broadleaf
         'PICEA': 'conifer', 'ABIES': 'conifer', 'TSUGA': 'conifer', 'CEDRUS': 'conifer',
         'CHAMAECYPARIS': 'conifer', 'JUNIPERUS': 'conifer', 'LARIX': 'conifer',
         'METASEQUOIA': 'conifer', 'SEQUOIA': 'conifer', 'SEQUOIADENDRON': 'conifer',
         'TAXUS': 'conifer', 'CRYPTOMERIA': 'conifer', 'CALOCEDRUS': 'conifer',
         'CUPRESSUS': 'conifer', 'PSEUDOLARIX': 'conifer', 'TAXODIUM': 'conifer'}
CTREES = collections.defaultdict(list)
_tp = GEO + '/misc/trees.csv'
if os.path.exists(_tp):
    for r in _csv.DictReader(open(_tp, encoding='utf-8-sig')):
        try:
            lat, lon = (float(v) for v in r['geo_point_2d'].split(','))
            x, n = fwd(lon, lat)
        except Exception: continue
        sp = SPI[GENUS.get(r['genus_name'].strip().upper(), 'broadleaf')]
        try: h = float(r['height_m'] or 0)
        except ValueError: h = 0.
        CTREES[(int(x // TILE), int(n // TILE))].append((float(x), float(n), sp, h))
    CTREES = {k: np.array(v) for k, v in CTREES.items()}
    log('street trees', sum(len(v) for v in CTREES.values()), 'in', len(CTREES), 'tiles')
else:
    CTREES = {}
    log('street trees', 'no trees.csv; canopy only')

# ------------------------------------------------------------------ resume
# A bake of the whole frame is hours of work, and the machine it runs on may not have the memory
# to reach the end of it in one go. Killed at hour three, this used to have nothing to show: the
# tiles were on disk but the manifest, the height grid and the far meshes are all written at the
# very end, and a second run recomputed every tile to get back to where it was.
#
# So each finished job also writes down what it returned. A tile file on disk is NOT the test --
# the directory may still hold the previous city, whose tiles would otherwise read as this run's
# work and be skipped into the new manifest. Only a sidecar this run wrote counts, and only when
# the stamp beside them agrees about the frame, the area and the inputs.
#
# The sidecars exist because a building tile returns more than a file: it returns the far-LOD
# items its 4 km parent is assembled from, in memory, at the end. Skipping a building tile means
# having kept that list, or the far mesh comes out with a hole in it.
RESUME = f'{OUT}/.resume'
def _stamp():
    """What a set of sidecars has to agree with before this run may trust them."""
    src = []
    for p in (f'{GEO}/osm/layers.pkl', f'{GEO}/ras/dtm10f.npy', f'{GEO}/ras/hag2.npy',
              f'{GEO}/ras/chm2.npy', f'{GEO}/ras/veg5.npy', f'{GEO}/ras/was10.npy',
              f'{GEO}/misc/trees.csv'):
        try: st = os.stat(p); src.append([os.path.basename(p), st.st_size, int(st.st_mtime)])
        except OSError: src.append([os.path.basename(p), None, None])
    return {'area': ONLY, 'frame': [S, W, N, E], 'tiers': TIERS, 'colour': COLOUR,
            'removals': sorted(REMOVED),
            'zones': [[k, n, round(g.area)] for k in ZONES for n, g in ZONES[k]], 'src': src}
def _side(job): return f'{RESUME}/{job[0]}_{job[1]}_{job[2]}.pkl.gz'
def run(job):
    k, tx, ty = job
    try: r = {'g': ground_tile, 'f': far_tile, 'b': building_tile}[k](tx, ty)
    except Exception: print('ERR', job, traceback.format_exc()[-900:], flush=True); return k, None
    # Written only on success, so a tile that failed is tried again rather than skipped. Via a
    # .part, so a kill between open and close cannot leave a half-written one to be believed.
    try:
        with gzip.open(_side(job) + '.part', 'wb', compresslevel=1) as f: pickle.dump((k, r), f, protocol=5)
        os.replace(_side(job) + '.part', _side(job))
    except Exception as e: print('WARN could not write resume sidecar for', job, e, flush=True)
    return k, r
if __name__ == '__main__':
    jobs = []
    rng = [(tx, ty) for tx in range(TX0, TX1 + 1) for ty in range(TY0, TY1 + 1)]
    # ground and far tiles test LIMIT themselves; building tiles do not, so cut the job list
    # here and every kind of tile covers the same ground
    if ONLY in AREA_BOXES: rng = [(x, y) for x, y in rng if box(x * TILE, y * TILE, (x + 1) * TILE, (y + 1) * TILE).intersects(LIMIT)]
    elif ONLY == 'core': rng = [(x, y) for x, y in rng if -4 <= x <= 5 and -4 <= y <= 4]
    jobs += [('b', *t) for t in rng] + [('g', *t) for t in rng]
    fr = sorted({(math.floor(x / 4), math.floor(y / 4)) for x, y in rng}); jobs += [('f', *t) for t in fr]
    jobs.sort(key=lambda j: (abs(j[1]) + abs(j[2])) * (4 if j[0] == 'f' else 1))
    man = {'g': [], 'f': [], 'b': [], 'm': [], 'l': [], 't': []}; far = collections.defaultdict(list); tot = collections.Counter()

    def fold(k, r):
        """Put one job's result where the final write expects to find it."""
        if r is None: return
        if k == 'g': man['g'].append(r[:2]); tot['gbase'] += r[2]; tot['gover'] += r[3]
        elif k == 'f': man['f'].append(r[:2]); tot['fover'] += r[3]
        else:
            tx, ty, bn, mn, tn, ln, keep = r; tot['bv'] += bn; tot['mv'] += mn; tot['trees'] += tn
            if bn: man['b'].append((tx, ty))
            if mn: man['m'].append((tx, ty))
            if tn or ln: man['t'].append((tx, ty))
            far[(math.floor(tx / 4), math.floor(ty / 4))] += keep

    # Take up whatever an earlier run of this same bake got through, and start the rest fresh if
    # it was a different bake. BAKE_RESUME=0 forces a clean run without having to delete anything.
    stamp, keeping = _stamp(), False
    if os.environ.get('BAKE_RESUME', '1') == '1' and os.path.exists(f'{RESUME}/stamp.json'):
        try: keeping = json.load(open(f'{RESUME}/stamp.json')) == stamp
        except Exception: keeping = False
        if not keeping: log('resume: the sidecars here are from a different bake; starting over')
    if not keeping: shutil.rmtree(RESUME, ignore_errors=True)
    os.makedirs(RESUME, exist_ok=True)
    json.dump(stamp, open(f'{RESUME}/stamp.json', 'w'))
    done, todo = [], []
    for j in jobs:
        if keeping and os.path.exists(_side(j)): done.append(j)
        else: todo.append(j)
    for j in done:
        try:
            with gzip.open(_side(j), 'rb') as f: k, r = pickle.load(f)
            fold(k, r)
        except Exception as e:
            log(f'resume: {_side(j)} would not read ({e}); baking that tile again')
            os.remove(_side(j)); todo.append(j)
    if done: log(f'resume: {len(done)} tiles already done, {len(todo)} to go')
    jobs = todo
    # 18 was chosen when the frame was the city and each worker's share of it was small. macOS
    # starts workers with spawn, so every one re-imports this module and builds its own copy of
    # the 615,731 buildings, 332,679 roads and their trees: measured at the port's frame, that
    # is ~1 GB and ~2 min of setup per worker, so memory binds long before cores do. 18 workers
    # would want ~19 GB. Six measured 7.8 GB all in and baked phase1 clean; BAKE_JOBS overrides.
    jobs_n = int(os.environ.get('BAKE_JOBS') or min(os.cpu_count() or 4, 6))
    log(f'pool of {jobs_n} ({os.cpu_count()} cores, {multiprocessing.get_start_method()} start)')
    if jobs:
        with Pool(jobs_n) as p:
            for c, (k, r) in enumerate(p.imap_unordered(run, jobs, chunksize=1)):
                # every 40, not every 400: this is the only progress a detached bake reports, and
                # at two workers on the whole frame 400 tiles is over an hour of silence
                if c % 40 == 0: log(c, '/', len(jobs), dict(tot))
                fold(k, r)
    # A far tile is 4 km and its coordinates are int16 at 1/16 m from its centre, so anything
    # past 2047.9 m is outside what the format can say. A 4 km tile reaches 2000 m, which left
    # 48 m of headroom and was always true -- until models started reaching the far mesh. Lions
    # Gate is 864 m end to end and sits 1,559 m from its far tile's centre, so it clears by
    # about 50 m. B.add clips rather than wraps, which would smear a bridge into a wall, so
    # anything that would clip is dropped and said out loud instead.
    for (tx, ty), items in far.items():
        B = BMesh(); ox, on = tx * 4000 + 2000, ty * 4000 + 2000
        for v, z0, sty, r, i, top, a, tint, rgb in items:
            if max(np.abs(v[:, 0] - ox).max(), np.abs(v[:, 1] - on).max()) > 2040:
                log(f'  far tile {tx}_{ty}: dropped a {a:.0f} m2 item that reaches past what '
                    'an int16 tile can hold'); continue
            B.add(v, z0, sty, r, i, top, ox, on, tint, rgb)
        if B.n: write(f'{OUT}/l/{tx}_{ty}.bin', {}, B.secs()); man['l'].append((tx, ty)); tot['lv'] += B.n
    # The pool hands tiles back in whatever order the workers finish, so these lists came out
    # permuted from one run to the next -- and codec.py hashes meta.json into the city version,
    # which made the version of two identical cities differ. The client reads each list straight
    # into a Set, so the order was never load-bearing. mtime=0 on the height grid is the same
    # argument: without it the gzip header carries the clock. (The tiles themselves get this
    # from codec.py, which rewrites every one of them.)
    for v in man.values(): v.sort()
    HG16 = np.round(HG * Q).astype('<i2')
    open(f'{OUT}/height.bin.gz', 'wb').write(gzip.compress(HG16.tobytes(), 6, mtime=0))
    places = [dict(n=n, k=k, x=round(x), y=round(y)) for x, y, k, n, pop in L['place'] if k in ('city', 'town', 'suburb', 'neighbourhood', 'village', 'hamlet', 'quarter', 'island', 'islet', 'locality', 'square')]
    islands = []
    poi = [dict(n=n, k=f'{k}={v}', x=round(x), y=round(y), a=round(a), w=1 if wd else 0) for x, y, k, v, n, wd, a, oid in L['poi'] if X0 < x < X1 and N0 < y < N1]
    hd = [dict(n=n, x=round(g.representative_point().x), y=round(g.representative_point().y), a=round(g.area), r=[[round(a), round(b)] for a, b in max(polys(g), key=lambda p: p.area).simplify(12).exterior.coords]) for n, g in HOODS]
    st = {}
    for g, c, m, w, br, ly, one, nl, name, link, *_r in ROADS:
        if name and c <= 5:
            p = g.interpolate(.5, normalized=True); k = (name, round(p.x / 2500), round(p.y / 2500))
            if k not in st or g.length > st[k][2]: st[k] = (round(p.x), round(p.y), g.length)
    json.dump(dict(lat0=LAT0, lon0=LON0, mLat=M_LAT, mLon=M_LON, tile=TILE, cell=CELL, gx0=GX0, gn0=GN0, gw=GW, gh=GH, mats=list(MAT), styles=list(STY), species=SPECIES, tiles=man, hoods=hd, built=time.strftime('%Y-%m-%d')), open(f'{OUT}/meta.json', 'w'), separators=(',', ':'))
    json.dump(dict(places=places, poi=poi, streets=[[k[0], v[0], v[1]] for k, v in st.items()]), open(f'{OUT}/places.json', 'w'), separators=(',', ':'))
    # The manifest is written, so there is nothing left to resume to. Dropped rather than kept
    # because $OUT is what pack-city.sh tars whole, and these are only a crash's spare parts.
    shutil.rmtree(RESUME, ignore_errors=True)
    log('done', dict(tot), {k: len(v) for k, v in man.items()})
