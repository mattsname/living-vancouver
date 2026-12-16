"""Building tags OSM has and the bake throws away.

tools/bake/osm_extract.py keeps one field off a building -- its name -- because that is all the
bake needs: the footprint comes from Overture and the height from LiDAR, and the material is
decided by neighbourhood and height in style(). Three things the massing wants are dropped on
the floor by that pass:

  addr:housenumber, addr:street        so a registry row can say where a building is
  building:material, building:colour   what it is actually faced in
  roof:material, roof:colour, roof:shape

So this is a second, narrower pass: every building area inside a bounding box, with its whole
tag dict, cached to a pickle. Narrow because it is read per trial area rather than per frame --
osmium still streams all 1.25 GB of the BC extract either way, but it only has to build
geometry for the handful of areas inside the box.

  osm_tags.py .geo/osm/bc.osm.pbf .work/src/downtown-tags.pkl 49.278 -123.135 49.292 -123.108

Nothing writes into .geo: the cache lands wherever the second argument says.
"""
import os
import pickle
import sys

import osmium
import shapely
from osmium.geom import WKBFactory

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from frame import to_local  # noqa: E402

PAD = 0.0015      # ~165 m, so a building straddling the box edge still comes in whole
WANT_PREFIX = ('addr:', 'building:', 'roof:')
WANT_KEY = {'building', 'name', 'height', 'building:levels', 'roof:shape', 'roof:levels',
            'layer', 'start_date', 'heritage', 'wikidata', 'amenity', 'shop', 'office',
            'tourism', 'historic', 'man_made'}


def wanted(tags):
    return {k: v for k, v in tags if k in WANT_KEY or k.startswith(WANT_PREFIX)}


def extract(pbf, south, west, north, east):
    """Every building area meeting the box, as (local geometry, tag dict)."""
    s, w, n, e = south - PAD, west - PAD, north + PAD, east + PAD
    fab = WKBFactory()
    out = []
    fp = osmium.FileProcessor(pbf).with_areas()
    for o in fp:
        if not o.is_area():
            continue
        t = o.tags
        if 'building' not in t and 'building:part' not in t:
            continue
        try:
            g = shapely.from_wkb(bytes.fromhex(fab.create_multipolygon(o)))
        except Exception:
            continue
        x0, n0, x1, n1 = g.bounds
        if x1 < w or x0 > e or n1 < s or n0 > n:
            continue
        g = to_local(g)
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty:
            continue
        out.append((g, wanted((x.k, x.v) for x in t)))
    return out


def covers(have, want):
    """Does a cached box contain the one being asked for?"""
    return (have[0] <= want[0] and have[1] <= want[1]
            and have[2] >= want[2] and have[3] >= want[3])


def load(cache, pbf, box):
    """The cache, built on first use. `box` is (south, west, north, east).

    A cache wider than the box asked for is still an answer -- it holds every building in it
    and more -- so containment rather than equality. The pass costs nine minutes because
    osmium streams the whole 1.25 GB BC extract whichever box it is given, and paying that
    again because a corner moved 200 m would be absurd.
    """
    if os.path.exists(cache):
        with open(cache, 'rb') as f:
            got = pickle.load(f)
        if covers(got.get('box', (9e9,) * 4), tuple(box)):
            return got['areas']
    areas = extract(pbf, *box)
    os.makedirs(os.path.dirname(cache) or '.', exist_ok=True)
    with open(cache, 'wb') as f:
        pickle.dump({'box': tuple(box), 'areas': areas}, f, protocol=5)
    return areas


if __name__ == '__main__':
    pbf, out = sys.argv[1], sys.argv[2]
    box = tuple(float(v) for v in sys.argv[3:7])
    areas = load(out, pbf, box)
    print(f'{len(areas)} building areas in {out}')
    keys = {}
    for _, t in areas:
        for k in t:
            keys[k] = keys.get(k, 0) + 1
    for k, n in sorted(keys.items(), key=lambda kv: -kv[1]):
        print(f'  {n:6d}  {k}')
