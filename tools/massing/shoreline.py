"""Buildings whose footprint is mostly over water. Lists them. Removes nothing.

Overture's building layer carries footprints that stand on water, and the bake extrudes every
one of them: a boat shed digitised over its own berth, a canopy traced off the water beside a
wharf, a float that has since moved, a polygon simply drawn wrong. They come out as blocks
standing in the sea, which is the most visible kind of wrong a city model can be.

Not everything over water is a mistake, so this keeps:

  piers and quays      a building standing on a pier is standing on something. OSM's
                       man_made=pier / quay polygons, which the bake already lays down as
                       ground (MAT['pier'] in bake.py).
  floating things      floating=yes, building=houseboat, boathouse, a float home moorage.
  marinas              leisure=marina, and the buildings inside one.

What is left is a list, with the water it sits over, how much of it does, and why nothing kept
it. Nothing here deletes, hides or edits anything: a footprint over water may still be a real
building this does not know about, and the judgement is the removals tool's -- see
web/src/ui/edit.ts and tools/massing/removals.py.

  shoreline.py --area city --out .work/out
  shoreline.py --area port --out .work/out --frac 0.75

Writes over-water.csv and over-water.geojson, the second of which drops into any map viewer.
"""
import argparse
import csv
import json
import os
import pickle
import sys

import duckdb
import numpy as np
import shapely

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from frame import area_box, fwd, inv, to_local  # noqa: E402

GEO = os.environ.get('MASSING_GEO', '.geo')
FRAC = 0.6          # of the footprint over water before it is listed
MIN_AREA = 8.0      # m2; below this is a kiosk-sized sliver and the list is long enough

# OSM tags that say a building over water belongs there
KEEP_TAG = [
    ('floating', 'yes'), ('building', 'houseboat'), ('building', 'boathouse'),
    ('building', 'float_home'), ('leisure', 'marina'), ('leisure', 'slipway'),
    ('man_made', 'pier'), ('man_made', 'quay'), ('man_made', 'breakwater'),
    ('amenity', 'boat_storage'), ('amenity', 'boat_rental'), ('mooring', 'yes'),
    ('waterway', 'boatyard'), ('seamark:type', 'mooring'),
]
KEEP_WORD = ('float home', 'floating home', 'houseboat', 'boathouse', 'marina', 'yacht club',
             'boat club', 'rowing club', 'sailing club', 'seaplane', 'float plane',
             'harbour air', 'fuel dock', 'dock office', 'pier', 'wharf', 'quay', 'ferry')
# Overture's own classes that mean the same thing
KEEP_CLASS = {'boathouse', 'houseboat', 'ferry_terminal'}


def water_geometry(where):
    """Everything that counts as water inside `where`, as one geometry, plus the parts' names.

    Overture's ocean and inland water, which is what the bake draws the sea from, and OSM's
    water areas, which catch the basins and docks Overture generalises away. Not the coastline
    as a line: a line has no inside, and the question here is whether a footprint is over
    water, which wants polygons.
    """
    con = duckdb.connect()
    rows = con.execute(
        "select subtype, class, name, wkb from "
        f"'{GEO}/overture/water.parquet' where subtype not in ('physical','human_made')"
    ).fetchall()
    named = []
    for subtype, cls, name, wkb in rows:
        g = to_local(shapely.from_wkb(bytes(wkb)))
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty or not g.intersects(where):
            continue
        named.append((g, name or subtype or 'water'))
    try:
        with open(f'{GEO}/osm/layers.pkl', 'rb') as f:
            L = pickle.load(f)
    except OSError:
        L = {'water': [], 'pier': []}
    for g, kind, name, salt, tidal in L.get('water', []):
        if g.is_empty or not g.intersects(where):
            continue
        named.append((g if g.is_valid else g.buffer(0), name or kind or 'water'))
    piers = [g if g.is_valid else g.buffer(0) for g, k, fl in L.get('pier', [])
             if not g.is_empty and g.intersects(where)]
    return named, piers


def osm_tagged(where):
    """OSM building areas inside `where` with their tags, for the keep test."""
    try:
        with open(f'{GEO}/osm/layers.pkl', 'rb') as f:
            L = pickle.load(f)
    except OSError:
        return []
    # named_building carries (geometry, name, building value, height, wikidata); the full tag
    # dict is only kept for building:part. Enough for the name words and the building value.
    out = []
    for g, name, b, h, wd in L.get('named_building', []):
        if not g.is_empty and g.intersects(where):
            out.append((g, {'building': b or '', 'name': name or ''}))
    return out


def keep_reason(name, cls, subtype, tags, on_pier, in_marina):
    """Why this building is allowed to stand over water, or ''."""
    if on_pier:
        return 'on an OSM pier or quay'
    if in_marina:
        return 'inside a marina'
    if (cls or '').lower() in KEEP_CLASS or (subtype or '').lower() in KEEP_CLASS:
        return f'overture class {cls or subtype}'
    for k, v in KEEP_TAG:
        if (tags.get(k) or '').lower() == v:
            return f'osm {k}={v}'
    blob = f'{name} {tags.get("name", "")}'.lower()
    for word in KEEP_WORD:
        if word in blob:
            return f'named {word!r}'
    return ''


def run(args):
    where = area_box(args.area)
    con = duckdb.connect()
    rows = con.execute(
        'select id, name, class, subtype, height, wkb from '
        f"'{GEO}/overture/building.parquet'").fetchall()
    g = shapely.from_wkb([bytes(r[-1]) for r in rows])
    g = shapely.transform(g, lambda c: np.column_stack(fwd(c[:, 0], c[:, 1])))
    tree = shapely.STRtree(g)
    inside = tree.query(where, predicate='intersects')
    print(f'{args.area}: {len(inside):,} footprints', flush=True)

    named, piers = water_geometry(where)
    print(f'{len(named):,} water polygons, {len(piers):,} piers and quays', flush=True)
    wtree = shapely.STRtree([w for w, _ in named])
    ptree = shapely.STRtree(piers) if piers else None
    osmb = osm_tagged(where)
    otree = shapely.STRtree([a for a, _ in osmb]) if osmb else None
    marinas = [a for a, t in osmb if (t.get('building') or '').lower() == 'marina']
    mtree = shapely.STRtree(marinas) if marinas else None

    out = []
    for i in inside:
        fp = g[int(i)]
        area = float(shapely.area(fp))
        if area < MIN_AREA:
            continue
        hits = wtree.query(fp, predicate='intersects')
        if not len(hits):
            continue
        wet, which = 0.0, []
        for k in hits:
            w, nm = named[int(k)]
            a = float(shapely.area(shapely.intersection(fp, w)))
            if a > 0:
                wet += a
                which.append((a, nm))
        frac = min(wet / area, 1.0)
        if frac < args.frac:
            continue
        bid, name, cls, subtype, height, _ = rows[int(i)]
        tags = {}
        if otree is not None:
            for k in otree.query(fp, predicate='intersects'):
                if shapely.area(shapely.intersection(fp, osmb[int(k)][0])) > area * 0.4:
                    tags = osmb[int(k)][1]
                    break
        on_pier = bool(ptree is not None and len(ptree.query(fp, predicate='intersects'))
                       and any(shapely.area(shapely.intersection(fp, piers[int(k)])) > area * 0.3
                               for k in ptree.query(fp, predicate='intersects')))
        in_marina = bool(mtree is not None and len(mtree.query(fp, predicate='intersects')))
        reason = keep_reason(name, cls, subtype, tags, on_pier, in_marina)
        c = shapely.get_coordinates(shapely.centroid(fp))[0]
        lon, lat = (float(v) for v in inv(float(c[0]), float(c[1])))
        which.sort(reverse=True)
        out.append(dict(id=bid, name=name or '', cls=cls or '', subtype=subtype or '',
                        area=area, frac=frac, water=which[0][1] if which else '',
                        lon=lon, lat=lat, keep=reason, fp=fp,
                        height='' if height is None else round(float(height), 1)))
    out.sort(key=lambda r: (r['keep'] != '', -r['area']))
    return out


def write(out, outdir, area):
    os.makedirs(outdir, exist_ok=True)
    p = f'{outdir}/over-water.csv'
    with open(p, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'name', 'class', 'subtype', 'area_m2', 'over_water_frac',
                    'water', 'overture_height_m', 'lon', 'lat', 'kept_because'])
        for r in out:
            w.writerow([r['id'], r['name'], r['cls'], r['subtype'], f'{r["area"]:.0f}',
                        f'{r["frac"]:.2f}', r['water'], r['height'],
                        f'{r["lon"]:.6f}', f'{r["lat"]:.6f}', r['keep']])
    feats = []
    for r in out:
        ring = shapely.transform(r['fp'], lambda c: np.column_stack(inv(c[:, 0], c[:, 1])))
        feats.append(dict(type='Feature', geometry=json.loads(shapely.to_geojson(ring)),
                          properties={k: v for k, v in r.items() if k != 'fp'}))
    q = f'{outdir}/over-water.geojson'
    json.dump(dict(type='FeatureCollection', name=f'over water in {area}', features=feats),
              open(q, 'w'))
    return p, q


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--area', default='city')
    ap.add_argument('--out', default='.work/out')
    ap.add_argument('--frac', type=float, default=FRAC)
    args = ap.parse_args()
    out = run(args)
    p, q = write(out, args.out, args.area)
    kept = [r for r in out if r['keep']]
    print(f'\n{len(out)} footprints at least {args.frac:.0%} over water')
    print(f'  {len(kept)} kept: they are piers, floats or marinas')
    print(f'  {len(out) - len(kept)} with nothing to keep them')
    print(f'\n{p}\n{q}\n')
    for r in out:
        if r['keep']:
            continue
        print(f'  {(r["name"] or r["id"][:10])[:38]:40s} {r["area"]:8.0f} m2  '
              f'{r["frac"]:4.0%} over {r["water"][:26]:28s} {r["lat"]:.5f},{r["lon"]:.5f}')


if __name__ == '__main__':
    main()
