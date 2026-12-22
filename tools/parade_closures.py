#!/usr/bin/env python3
"""The streets Matt watched close, as geometry.

  .geo/venv/bin/python tools/parade_closures.py [--out work/crowd/closures.json]

The field notes name closures by street and cross street -- "Pacific Blvd CLOSED eastbound,
Cambie St to Pat Quinn Way" -- which is how a person describes a road and not something a
renderer can draw. This turns each of those into a polyline in engine metres, by chaining the
named street out of the OSM extract and cutting it at the two cross streets.

Everything here is the geometry only. *When* each one closed and reopened lives in
`scripts/crowd_model.py` beside the rest of the afternoon, because that is a reading of the
notes and belongs with the other readings of the notes.

One name is wrong in the source and is corrected here: the notes say "Pat Quinn Way" at 13:32
and "Paquin Way" at 16:05. There is no Paquin Way in Vancouver and there is a Pat Quinn Way
beside Rogers Arena, at the right end of the right street, so they are the same place written
down twice in a hurry.
"""
import argparse, json, math, pickle

# the corridor the parade and its closures happen in, in engine metres (x, z)
BOX = (-600, 500, 1600, 1400)


def chain(segs, max_step=140.0):
    """Order a street's fragments into one polyline, nearest-neighbour from an end.

    The same problem `crowd_model.chain` solves and for the same reason: OSM hands back a
    street as unordered pieces, and projecting them onto a straight line interleaves fragments
    that are nowhere near each other when the street bends.
    """
    pts = []
    for s in segs:
        pts.extend(s)
    pts = list(dict.fromkeys(pts))
    if len(pts) < 2:
        return pts
    # start from the point furthest from the centroid: an end, for a street that is a line
    cx = sum(p[0] for p in pts) / len(pts); cz = sum(p[1] for p in pts) / len(pts)
    cur = max(pts, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cz) ** 2)
    out, left = [cur], set(pts) - {cur}
    while left:
        nxt = min(left, key=lambda p: (p[0] - cur[0]) ** 2 + (p[1] - cur[1]) ** 2)
        if math.dist(nxt, cur) > max_step:
            break                       # a separate piece of the same name: stop rather than jump
        out.append(nxt); left.discard(nxt); cur = nxt
    return out


def cum_of(line):
    c = [0.0]
    for i in range(1, len(line)):
        c.append(c[-1] + math.dist(line[i - 1], line[i]))
    return c


def nearest_s(line, cum, pt):
    i = min(range(len(line)), key=lambda k: math.dist(line[k], pt))
    return cum[i], math.dist(line[i], pt)


def cut(line, cum, s0, s1):
    a, b = (s0, s1) if s0 <= s1 else (s1, s0)
    return [p for p, c in zip(line, cum) if a - 1e-6 <= c <= b + 1e-6]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--layers', default='.geo/osm/layers.pkl')
    ap.add_argument('--out', default='work/crowd/closures.json')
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
    for n, l in lines.items():
        if n in ('Pacific Boulevard', 'Nelson Street', 'Smithe Street', 'Expo Boulevard', 'Cambie Street Ramp'):
            print(f'  {n}: {len(l)} points, {cum_of(l)[-1]:.0f} m')

    def crossing(street, other):
        """Where two streets meet, as a distance along the first."""
        line = lines[street]; cum = cum_of(line)
        best = min(((nearest_s(line, cum, p)) for p in lines[other]), key=lambda r: r[1])
        return best                      # (s along `street`, how close the two came)

    out = []

    def add(key, street, frm, to, label, direction):
        line = lines[street]; cum = cum_of(line)
        s0, d0 = crossing(street, frm)
        s1, d1 = crossing(street, to)
        seg = cut(line, cum, s0, s1)
        print(f'  {key}: {street} {min(s0,s1):.0f}-{max(s0,s1):.0f} m ({abs(s1-s0):.0f} m, {len(seg)} pts); '
              f'{frm} within {d0:.0f} m, {to} within {d1:.0f} m')
        out.append({'key': key, 'street': street, 'from': frm, 'to': to,
                    'label': label, 'direction': direction, 'line': seg})

    # Pacific Boulevard, the whole stretch the notes ever mention, and the two sub-extents
    add('pacific-full', 'Pacific Boulevard', 'Davie Street', 'Pat Quinn Way',
        'Pacific Blvd, Davie St to Pat Quinn Way', 'eastbound')
    add('pacific-stage1', 'Pacific Boulevard', 'Cambie Street', 'Pat Quinn Way',
        'Pacific Blvd, Cambie St to Pat Quinn Way', 'eastbound')
    add('pacific-late', 'Pacific Boulevard', 'Nelson Street', 'Pat Quinn Way',
        'Pacific Blvd, Nelson St to Pat Quinn Way', 'eastbound')
    # Nelson Street, between Expo and Pacific
    add('nelson', 'Nelson Street', 'Expo Boulevard', 'Pacific Boulevard',
        'Nelson St, Expo Blvd to Pacific Blvd', 'southbound')
    # and Smithe, which Matt remembers closing and the notes do not mention -- carried so the
    # model can switch it on without this having to run again
    add('smithe', 'Smithe Street', 'Expo Boulevard', 'Pacific Boulevard',
        'Smithe St, Expo Blvd to Pacific Blvd', 'northbound')

    json.dump(out, open(a.out, 'w'))
    print(f'wrote {a.out}: {len(out)} closures, {sum(len(c["line"]) for c in out)} points')


if __name__ == '__main__':
    main()
