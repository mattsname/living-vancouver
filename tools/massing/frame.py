"""The bake's local frame, re-exported so the massing tools can import it by name.

tools/bake/geo.py is the one definition of the frame -- origin, metres per degree, tile size,
the raster grid's north edge -- and is shared with shared/geo.ts. Duplicating any of it here
would mean the massing could drift out of the frame the city is baked in, so this only forwards.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bake'))

from geo import (  # noqa: E402,F401
    LAT0, LON0, M_LAT, M_LON, S, W, N, E, TILE, CELL,
    AREA_BOXES, area_boxes, area_bounds, area_box,
    fwd, inv, to_local,
    X0, N0, X1, N1, TX0, TY0, TX1, TY1, GX0, GN0, GW, GH,
)

# The rasters are indexed from the frame's north edge down, as bake.py does it:
#   row = (N_END - north) / res,  col = (east - GX0) / res
N_END = (TY1 + 1) * TILE
