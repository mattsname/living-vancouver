#!/usr/bin/env python3
"""Named stretches of road, and the cells the delay roll-up buckets them into.

  .geo/venv/bin/python tools/corridors.py [--out data/corridors.json]

`roll_cell` in the transit log answers "how late were the buses here", for about 150 m of
"here". That is deliberately corridor-agnostic -- it was written in a hurry before the raw rows
pruned, and binning by place rather than by route meant the corridors did not have to be
decided that day. This is where they get decided.

Each corridor is a named stretch of one street between two cross streets, the polyline for
drawing it, and the list of cells it passes through for querying it. Precomputed here because
the server should not be doing geometry at request time, and because the cell grid is a
recording detail that the rest of the city has no reason to know about.

The grid must match `GLAT`/`GLON` in server/src/record/log.ts. If one moves, both move, and
every row already written becomes a row about somewhere else.
"""
import argparse, json, math, pickle

GLAT, GLON = 135, 205          # must match server/src/record/log.ts
BOX = (-4000, -3000, 4000, 4000)

CLAT, CLON = 49.2827, -123.1207
_p = math.radians(CLAT)
MLAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
MLON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)

# street, from, to, label. Chosen for what they are near rather than for being famous: the
# parade corridor first, then the downtown streets a closure there pushes traffic onto.
CORRIDORS = [
    ('pacific', 'Pacific Boulevard', 'Davie Street', 'Pat Quinn Way', 'Pacific Blvd, Davie to Pat Quinn'),
    ('georgia', 'West Georgia Street', 'Burrard Street', 'Beatty Street', 'W Georgia St, Burrard to Beatty'),
    ('hastings', 'West Hastings Street', 'Burrard Street', 'Main Street', 'W Hastings St, Burrard to Main'),
    ('granville', 'Granville Street', 'West Georgia Street', 'Drake Street', 'Granville St, Georgia to Drake'),
    ('burrard', 'Burrard Street', 'West Georgia Street', 'Pacific Street', 'Burrard St, Georgia to Pacific'),
    ('nelson', 'Nelson Street', 'Expo Boulevard', 'Pacific Boulevard', 'Nelson St, Expo to Pacific'),
    ('expo', 'Expo Boulevard', 'Beatty Street', 'Quebec Street', 'Expo Blvd, Beatty to Quebec'),
]


def chain(segs, max_step=140.0):
    pts = []
    for s in segs:
        pts.extend(s)
    pts = list(dict.fromkeys(pts))
    if len(pts) < 2:
        return pts
    cx = sum(p[0] for p in pts) / len(pts); cz = sum(p[1] for p in pts) / len(pts)
    cur = max(pts, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cz) ** 2)
    out, left = [cur], set(pts) - {cur}
    while left:
        nxt = min(left, key=lambda p: (p[0] - cur[0]) ** 2 + (p[1] - cur[1]) ** 2)
        if math.dist(nxt, cur) > max_step:
            break
        out.append(nxt); left.discard(nxt); cur = nxt
    return out


def cells_of(line, step=40.0):
    """Every cell the line passes through, densified so none is stepped over."""
    out = set()
    for i in range(len(line) - 1):
        (x0, z0), (x1, z1) = line[i], line[i + 1]
        n = max(1, int(math.dist((x0, z0), (x1, z1)) // step))
        for k in range(n + 1):
            f = k / n
            x = x0 + (x1 - x0) * f; z = z0 + (z1 - z0) * f
            lat = CLAT - z / MLAT; lon = CLON + x / MLON
            out.add((round(lat * 1e5 / GLAT), round(lon * 1e5 / GLON)))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--layers', default='.geo/osm/layers.pkl')
    ap.add_argument('--out', default='data/corridors.json')
    a = ap.parse_args()
    d = pickle.load(open(a.layers, 'rb'))

    streets = {}
    for row in d['road']:
        geom, cls, link, br, tn, ly, name, *_rest = row
        if not name or tn:
            continue
        pts = [(round(x, 1), round(-n, 1)) for x, n in geom.coords]
        if all(not (BOX[0] <= x <= BOX[2] and BOX[1] <= z <= BOX[3]) for x, z in pts):
            continue
        streets.setdefault(name, []).append(pts)
    lines = {n: chain(s) for n, s in streets.items()}

    def cum_of(l):
        c = [0.0]
        for i in range(1, len(l)):
            c.append(c[-1] + math.dist(l[i - 1], l[i]))
        return c

    out = []
    for key, street, frm, to, label in CORRIDORS:
        if street not in lines or frm not in lines or to not in lines:
            missing = [n for n in (street, frm, to) if n not in lines]
            print(f'  !! {key}: no geometry for {missing}')
            continue
        # Find the two crossings against every raw point of the street, not against a chain:
        # chaining a long street end to end breaks wherever OSM leaves a gap wider than the step,
        # and a broken chain silently cuts the wrong stretch. Then rebuild a chain over just the
        # box those two crossings make, which is short enough to be continuous.
        raw = [p for seg in streets[street] for p in seg]
        def meet(other):
            op = [p for seg in streets[other] for p in seg]
            return min(((p, min(math.dist(p, q) for q in op)) for p in raw), key=lambda r: r[1])
        pa, d0 = meet(frm); pb, d1 = meet(to)
        pad = 150.0
        bx = (min(pa[0], pb[0]) - pad, min(pa[1], pb[1]) - pad, max(pa[0], pb[0]) + pad, max(pa[1], pb[1]) + pad)
        near = [[p for p in seg if bx[0] <= p[0] <= bx[2] and bx[1] <= p[1] <= bx[3]] for seg in streets[street]]
        # a longer step than the global chain uses: inside a box drawn round two crossings of
        # the same street, every point belongs to that stretch, so a gap is a gap in OSM's
        # geometry rather than a jump to a different road
        line = chain([s for s in near if s], max_step=400.0)
        if len(line) < 2:
            print(f'  !! {key}: {len(line)} points inside the crossing box'); continue
        cum = cum_of(line)
        s0 = cum[min(range(len(line)), key=lambda k: math.dist(line[k], pa))]
        s1 = cum[min(range(len(line)), key=lambda k: math.dist(line[k], pb))]
        lo, hi = min(s0, s1), max(s0, s1)
        seg = [p for p, c in zip(line, cum) if lo - 1e-6 <= c <= hi + 1e-6]
        if len(seg) < 2:
            print(f'  !! {key}: cut produced {len(seg)} points'); continue
        cells = cells_of(seg)
        print(f'  {key:<11} {label:<36} {hi-lo:>6.0f} m  {len(seg):>3} pts  {len(cells):>3} cells '
              f'(ends matched within {max(d0,d1):.0f} m)')
        out.append({'key': key, 'street': street, 'label': label,
                    'metres': round(hi - lo), 'line': seg, 'cells': cells})

    json.dump({'glat': GLAT, 'glon': GLON, 'corridors': out}, open(a.out, 'w'))
    print(f'wrote {a.out}: {len(out)} corridors, {sum(len(c["cells"]) for c in out)} cells')


if __name__ == '__main__':
    main()
