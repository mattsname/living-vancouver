#!/usr/bin/env python3
"""The ground the parade crowd actually stood on, in engine metres.

  .geo/venv/bin/python tools/parade_areas.py [--out work/crowd/plaza.json]

Two things come out of the OSM extract, both of them about where a person could physically be.

Matt's note on the Plaza crowd is that it was "contained in the car park around the stage, not
strung along the road". That car park is a real polygon in OSM and the stage point he gave --
49.274996, -123.110901 -- falls inside it, so the crowd's footprint does not have to be guessed
as a disc. Measured from `.geo/osm/layers.pkl`: the car park is 11,328 m2, and the Plaza of
Nations square itself is a separate 5,777 m2 polygon 30 m away, which is where the crowd that
did not fit in the car park went.

The second is the kerb. A crowd stands behind it, and the first attempt put it at a flat 9 m
from the centreline, which is wrong twice over: Pacific Boulevard is a divided road, so the
route chained from it is one carriageway and not the whole boulevard, and that carriageway is
two lanes for most of its length and four for part of it. The figures stood in the asphalt.
So the half-width is taken per segment from `bake.py`'s own WIDTH/DEFL rule, which is what
decides how wide the road is actually drawn -- the crowd lines the kerb the city has, not a
kerb computed a second way. The rule is duplicated below rather than imported because bake.py
runs the whole bake on import; if it changes, this prints numbers that can be compared.

Written out rather than read at render time because the extract is 110 MB of pickle behind a
shapely import, and the two polygons it is wanted for are 60 points. Rerun it if the OSM extract
is rebuilt; the numbers it prints are the check that it found the same ground.

The pickle's y axis is `n`, positive north, as everything under tools/bake is. The engine's is
z = -n (shared/geo.ts), and the conversion happens here so nothing downstream has to remember.
"""
import argparse, json, math, pickle, sys

STAGE_LAT, STAGE_LON = 49.274996, -123.110901
CLAT, CLON = 49.2827, -123.1207
_p = math.radians(CLAT)
MLAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
MLON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--layers', default='.geo/osm/layers.pkl')
    ap.add_argument('--out', default='work/crowd/plaza.json')
    a = ap.parse_args()
    try:
        from shapely.geometry import Point
    except ImportError:
        raise SystemExit('needs shapely: run with .geo/venv/bin/python')

    x, n = (STAGE_LON - CLON) * MLON, (STAGE_LAT - CLAT) * MLAT
    stage = Point(x, n)
    print(f'stage at x={x:.1f} z={-n:.1f}')

    d = pickle.load(open(a.layers, 'rb'))
    out = []
    for geom, kind, name, _ in d['area']:
        if kind not in ('parking', 'plaza'):
            continue
        dist = geom.distance(stage)
        if dist > 60:
            continue
        # a MULTIPOLYGON here is one or two parts; take the part nearest the stage
        parts = list(geom.geoms) if geom.geom_type == 'MultiPolygon' else [geom]
        g = min(parts, key=lambda p: p.distance(stage))
        ring = [[round(px, 1), round(-pn, 1)] for px, pn in g.exterior.simplify(1.5).coords]
        out.append({'kind': kind, 'name': name, 'area': round(g.area), 'dist': round(dist, 1), 'ring': ring})
        print(f'  {kind:<8} {g.area:>8.0f} m2  {dist:>5.1f} m away  {len(ring):>3} points  {name}')

    if not out:
        raise SystemExit('no car park or plaza found within 60 m of the stage -- check the extract frame')
    out.sort(key=lambda o: -o['area'])

    kerb = road_halfwidths(d)
    json.dump({'stage': [round(x, 1), round(-n, 1)], 'areas': out, 'kerb': kerb}, open(a.out, 'w'))
    print(f'wrote {a.out}: {sum(o["area"] for o in out):,} m2 over {len(out)} polygons, '
          f'{len(kerb)} kerb samples')


# bake.py's road widths, for class 3 (secondary), which is what Pacific Boulevard is tagged
WIDTH3, DEFL3 = 3.4, 2


def road_halfwidths(layers):
    """Every Pacific Boulevard vertex with the half-width the bake would draw there.

    Returns [[x, z, half], ...]. The crowd model takes the nearest of these to each route point,
    so the kerb follows the road widening from two lanes to four instead of being one number.
    """
    seen, out, widths = set(), [], {}
    for row in layers['road']:
        geom, cls, link, _br, tn, _ly, name, ln, ow, *_rest = row
        if name != 'Pacific Boulevard' or tn:
            continue
        one = ow in ('yes', '1', '-1')
        dflt = 1 if link else (DEFL3 if not one else max(1, DEFL3))
        try:
            n = max(1, min(8, int(float(str(ln).split(';')[0]))))
        except Exception:
            n = dflt
        w = n * WIDTH3 + 1.5                      # bake.py: class 2-4 and not a link
        half = max(w * 0.5, 5.0)                  # bake.py: `half = max(w * 0.5, 5.0)`
        widths[n] = round(half, 2)
        for px, pn in geom.coords:
            k = (round(px, 1), round(-pn, 1))
            if k in seen:
                continue
            seen.add(k)
            out.append([k[0], k[1], round(half, 2)])
    for n in sorted(widths):
        print(f'  {n} lanes -> kerb {widths[n]} m from the carriageway centreline')
    return out


if __name__ == '__main__':
    main()
