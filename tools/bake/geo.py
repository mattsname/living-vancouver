"""Local metric frame shared with shared/geo.ts. x = east, n = north, metres from CENTER."""
import math, numpy as np
LAT0, LON0 = 49.2827, -123.1207
_p = math.radians(LAT0)
M_LAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
M_LON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)
# The frame. Widened south and west on 17 December to reach Swartz Bay, the southern Gulf
# Islands and Langdale, so the ferries arrive somewhere instead of sailing off the edge.
# Keep in step with BOUNDS in shared/model.ts, which is the same numbers for the live feeds.
S, W, N, E = 48.60, -123.55, 49.45, -122.55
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
              # the Saanich Peninsula: Swartz Bay, where the Victoria ferry lands, and Sidney.
              'saanich': (48.60, -123.52, 48.78, -123.28),
              # the southern Gulf Islands -- Salt Spring, Galiano, Mayne, Pender, Saturna --
              # and the water between them, which is where the Tsawwassen sailings run.
              'gulf': (48.72, -123.55, 49.05, -123.12),
              # Howe Sound and the Sunshine Coast landing: Langdale, Gibsons, Bowen.
              'sunshine': (49.33, -123.55, 49.45, -123.28),
              # The whole rectangle. Almost never what you want: with the islands in the frame
              # it is 7,030 tiles against the 4,545 of 'all', and the difference is open Strait.
              'rect': (S, W, N, E)}
# Every box has to stay inside S/W/N/E. A box that pokes out does not fail -- the height grid
# is only built across the frame, and bake.py clamps a lookup to its edge, so a tile outside
# gets the frame edge's height smeared over it with no ground data behind it, and nothing says
# so. The gulf and sunshine boxes were drawn at a -123.58 west edge, kept it when the frame
# came in to -123.55, and cost 2.2 km of Salt Spring's west shoulder to pull back in.
AREA_BOXES['port'] = [AREA_BOXES[k] for k in ('city', 'inlet', 'delta', 'fraser')]
AREA_BOXES['islands'] = [AREA_BOXES[k] for k in ('saanich', 'gulf', 'sunshine')]
# What 'all' meant before the islands: the old frame, entire. Kept as a box rather than as the
# port's arms, because the city baked from it has the North Shore and Coquitlam mountain in it
# and dropping back to the arms would take them away again.
AREA_BOXES['mainland'] = (48.99, -123.30, 49.45, -122.55)
# 'all' stays the name for "everything we bake", so the command does not change. It is now the
# old frame plus the island corridors -- not the rectangle, which is mostly open Strait. The
# sea draws in the gaps between the corridors; checked before this was written, by baking a
# city of 35 tiles and flying out over the water that was never baked.
AREA_BOXES['all'] = [AREA_BOXES['mainland']] + AREA_BOXES['islands']
for _a, _v in AREA_BOXES.items():
    for _b in (_v if isinstance(_v, list) else [_v]):
        assert S <= _b[0] and W <= _b[1] and _b[2] <= N and _b[3] <= E, \
            f'area {_a} box {_b} is outside the frame {(S, W, N, E)}; see the note above'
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
