"""The trial area: the block bounded by four named streets, in frame metres.

Named streets rather than a hand-typed rectangle, because the downtown grid is rotated about
31 degrees off north and a north-aligned box either clips the corner buildings or swallows the
next block. The four centrelines are read out of the OSM extract, intersected pairwise, and the
quadrilateral through those four corners is the area.

  AREA_STREETS   the four streets, as (one pair facing each other, the other pair)

Extending the trial to another block means changing the four names, nothing else.
"""
import sys, os, pickle
import numpy as np
import shapely

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bake'))
from geo import fwd  # noqa: E402

# Burrard to Hornby, West Georgia to Dunsmuir -- one downtown block, which is enough to hold a
# heritage cathedral, a 1920s tower, a 1990s postmodern one and a 1980s glass slab.
AREA_STREETS = (('Burrard Street', 'Hornby Street'),
                ('West Georgia Street', 'Dunsmuir Street'))
# Where to look for those streets. Downtown Vancouver; a name like "Burrard Street" also
# matches the bridge approach and a stub in the West End, so the search is kept local.
SEARCH = (49.278, -123.135, 49.292, -123.108)        # south, west, north, east


def _centreline(roads, name, bx):
    """One street's centreline inside the search box, as a single line where possible."""
    segs = [r[0] for r in roads if r[6] == name and r[0].intersects(bx)]
    if not segs:
        raise SystemExit(f'no road named {name!r} in the search box')
    return shapely.line_merge(shapely.union_all(segs))


def _corner(a, b, name_a, name_b):
    """Where two centrelines cross. They are drawn as separate ways that meet at a node, so an
    exact intersection usually exists; a small buffer covers the cases where it does not."""
    p = shapely.intersection(a, b)
    if p.is_empty:
        p = shapely.intersection(a.buffer(6), b)
        if p.is_empty:
            raise SystemExit(f'{name_a} and {name_b} do not meet inside the search box')
    c = shapely.get_coordinates(shapely.centroid(p))[0]
    return float(c[0]), float(c[1])


def trial_polygon(layers_pkl='.geo/osm/layers.pkl', streets=AREA_STREETS, search=SEARCH):
    """The area as a shapely Polygon in frame metres, plus the four corners."""
    with open(layers_pkl, 'rb') as f:
        L = pickle.load(f)
    s, w, n, e = search
    (x0, n0), (x1, n1) = fwd(w, s), fwd(e, n)
    bx = shapely.box(float(x0), float(n0), float(x1), float(n1))
    (a1, a2), (b1, b2) = streets
    lines = {nm: _centreline(L['road'], nm, bx) for nm in (a1, a2, b1, b2)}
    # corners in order, so the quadrilateral does not come out as a bowtie
    cs = [_corner(lines[a1], lines[b1], a1, b1), _corner(lines[a2], lines[b1], a2, b1),
          _corner(lines[a2], lines[b2], a2, b2), _corner(lines[a1], lines[b2], a1, b2)]
    p = shapely.Polygon(cs)
    if not p.is_valid:
        p = p.buffer(0)
    return p, cs


if __name__ == '__main__':
    p, cs = trial_polygon()
    print(f'{p.area:,.0f} m2, {p.length:,.0f} m around')
    for (x, n) in cs:
        print(f'  {x:9.1f} {n:9.1f}')
