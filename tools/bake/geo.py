"""Local metric frame shared with shared/geo.ts. x = east, n = north, metres from CENTER."""
import math, numpy as np
LAT0, LON0 = 49.2827, -123.1207
_p = math.radians(LAT0)
M_LAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
M_LON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)
S, W, N, E = 48.99, -123.30, 49.45, -122.55
TILE = 1000
# How much of the frame to bake. The frame itself never changes, so widening the area
# only adds tiles: baked tiles, saved views and the height grid all stay valid.
#
# A value is one (south, west, north, east) box, or a list of them. The Port of Vancouver is
# not a rectangle -- it is the water and the land beside it, in three arms that meet at the
# city -- and the rectangle containing those arms is 2,912 tiles against the arms' 1,292. The
# extra 1,620 are North Shore and Coquitlam mountain, where HRDEM covers 27% of the land and
# a port demo has nothing to show.
AREA_BOXES = {'phase1': (49.265, -123.17, 49.318, -123.09),   # downtown, the West End, Stanley Park, north False Creek
              # phase1 and the first ring south of False Creek: Kitsilano, Fairview, Mount
              # Pleasant. 57 LiDAR tiles against phase1's 38, and 25,122 buildings against 7,401,
              # because phase1 is mostly water, park and a few hundred towers.
              'phase2': (49.255, -123.19, 49.318, -123.075),
              # what 'all' meant before the port: the City of Vancouver, First and Second
              # Narrows, Burrard Inlet west of Hastings, and the Fraser north arm.
              'city': (49.17, -123.28, 49.35, -123.00),
              # Burrard Inlet east of the Second Narrows: Vancouver Wharves, the Burnaby
              # refineries, Port Moody and Pacific Coast Terminals.
              'inlet': (49.26, -123.05, 49.34, -122.83),
              # Roberts Bank out to Deltaport and Westshore, the Tsawwassen causeway, Ladner,
              # Boundary Bay. The terminals stand on fill, so most of this box is water.
              'delta': (48.99, -123.20, 49.15, -122.95),
              # the Fraser from the mouth to South Surrey: Tilbury, Annacis Island, the New
              # Westminster quay, Fraser Surrey Docks, the Pattullo and Alex Fraser crossings.
              'fraser': (49.10, -123.22, 49.24, -122.72),
              'all': (S, W, N, E)}
AREA_BOXES['port'] = [AREA_BOXES[k] for k in ('city', 'inlet', 'delta', 'fraser')]
def area_boxes(name):
    """Every box in an area, as a list of (south, west, north, east)."""
    v = AREA_BOXES[name if name in AREA_BOXES else 'all']
    return list(v) if isinstance(v, list) else [v]
def area_bounds(name):
    """The one box that contains an area, for callers that only want an envelope."""
    bs = area_boxes(name)
    return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))
def area_box(name):
    """The area itself in frame metres: one box, or the union where an area has several."""
    import shapely
    gs = []
    for s, w, n, e in area_boxes(name):
        (x0, n0), (x1, n1) = (fwd(w, s), fwd(e, n))
        gs.append(shapely.box(float(x0), float(n0), float(x1), float(n1)))
    return gs[0] if len(gs) == 1 else shapely.union_all(gs)
def fwd(lon, lat): return (np.asarray(lon) - LON0) * M_LON, (np.asarray(lat) - LAT0) * M_LAT
def inv(x, n): return np.asarray(x) / M_LON + LON0, np.asarray(n) / M_LAT + LAT0
def to_local(geom):
    import shapely
    return shapely.transform(geom, lambda c: np.column_stack(fwd(c[:, 0], c[:, 1])))
X0, N0 = (float(v) for v in fwd(W, S)); X1, N1 = (float(v) for v in fwd(E, N))
TX0, TY0, TX1, TY1 = math.floor(X0 / TILE), math.floor(N0 / TILE), math.floor(X1 / TILE), math.floor(N1 / TILE)
# global height grid: 32 cells per tile
CELL = TILE / 32
GX0, GN0 = TX0 * TILE, TY0 * TILE
GW, GH = (TX1 - TX0 + 1) * 32 + 1, (TY1 - TY0 + 1) * 32 + 1
