"""Local metric frame shared with shared/geo.ts. x = east, n = north, metres from CENTER."""
import math, numpy as np
LAT0, LON0 = 49.2827, -123.1207
_p = math.radians(LAT0)
M_LAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
M_LON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)
S, W, N, E = 49.17, -123.28, 49.35, -123.00
TILE = 1000
# How much of the frame to bake. The frame itself never changes, so widening the area
# only adds tiles: baked tiles, saved views and the height grid all stay valid.
AREA_BOXES = {'phase1': (49.265, -123.17, 49.318, -123.09),   # downtown, the West End, Stanley Park, north False Creek
              # phase1 and the first ring south of False Creek: Kitsilano, Fairview, Mount
              # Pleasant. 57 LiDAR tiles against phase1's 38, and 25,122 buildings against 7,401,
              # because phase1 is mostly water, park and a few hundred towers.
              'phase2': (49.255, -123.19, 49.318, -123.075),
              'all': (S, W, N, E)}
def area_box(name):
    s, w, n, e = AREA_BOXES[name if name in AREA_BOXES else 'all']
    import shapely
    (x0, n0), (x1, n1) = (fwd(w, s), fwd(e, n))
    return shapely.box(float(x0), float(n0), float(x1), float(n1))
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
