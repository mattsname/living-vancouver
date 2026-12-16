"""The two City of Vancouver open datasets the massing needs and the bake does not fetch.

  property-addresses        99,705 civic addresses as points. The bake has never had an
                            address for anything: selection shows Overture's name and nothing
                            else, so an unnamed building is unidentifiable in the interface.
  issued-building-permits   52,978 permits. Filtered to 'New Building' issued in 2022 or later,
                            these are the sites where the 2022 point cloud may be looking at a
                            hole in the ground, or at whatever stood there before.

Both come from the open data API -- opendata.vancouver.ca -- which answers scripted requests
and is already where the bake gets its trees, streetlights and neighbourhood boundaries. That
is not the same host as the LiDAR and the orthophotos, which is why those two are blocked and
these two are not.

Downloaded once into .work/src by tools/massing/fetch.sh; nothing here writes into .geo.
"""
import csv
import json
import os
import sys

import numpy as np
import shapely

from frame import fwd

csv.field_size_limit(1 << 24)

SRC = os.environ.get('MASSING_SRC', '.work/src')
# The cloud was flown in 2022. A new building permitted that year or later may not be in it --
# either not yet built, or built after the flight.
REBUILT_FROM = 2022
# 'New Building' and 'Demolition' only. 'Addition / Alteration' was in this set to begin with
# and is useless as a flag: it covers a tenant fit-out and a window replacement, and every
# building in the trial block had one, so every building came back flagged. What changes a
# building's massing is a new one going up or an old one coming down.
NEW_WORK = {'new building', 'demolition / deconstruction'}


def _points(path, lon_key, lat_key, keep=None):
    """Rows with a frame position, as (x, n, row)."""
    out = []
    with open(path, encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f, delimiter=','):
            if keep is not None and not keep(row):
                continue
            g = row.get('geom')
            lon = lat = None
            if g:
                try:
                    c = json.loads(g)
                    c = c.get('geometry', c).get('coordinates')
                    if isinstance(c[0], (int, float)):
                        lon, lat = float(c[0]), float(c[1])
                except Exception:
                    lon = None
            if lon is None:
                p = (row.get('geo_point_2d') or '').split(',')
                if len(p) != 2:
                    continue
                try:
                    lat, lon = float(p[0]), float(p[1])
                except ValueError:
                    continue
            x, n = fwd(lon, lat)
            out.append((float(x), float(n), row))
    return out


def addresses(src=SRC):
    """Civic addresses in the frame, as (STRtree, rows) ready to query by footprint."""
    rows = _points(f'{src}/addresses.csv', 'lon', 'lat')
    pts = shapely.points([(x, n) for x, n, _ in rows])
    return shapely.STRtree(pts), rows


def address_for(tree, rows, fp):
    """The address of a footprint: every civic address point inside it, lowest number first.

    A tower has dozens -- Park Place carries one per strata lot -- so the registry gets the
    lowest street number and a count, which is how a building is named in conversation anyway
    ("666 Burrard"), not the whole list.
    """
    hit = tree.query(fp, predicate='contains')
    if not len(hit):
        # a footprint drawn tight can miss its own address point; try a 4 m collar
        hit = tree.query(shapely.buffer(fp, 4.0), predicate='contains')
    if not len(hit):
        return '', 0
    got = []
    for i in hit:
        r = rows[int(i)][2]
        num = r.get('civic_number') or ''
        st = (r.get('std_street') or '').strip()
        try:
            got.append((int(num), f'{num} {st}'.strip()))
        except ValueError:
            got.append((1 << 30, f'{num} {st}'.strip()))
    got.sort()
    return got[0][1], len(got)


def new_builds(src=SRC, since=REBUILT_FROM):
    """Permits for new buildings issued in `since` or later, as (STRtree, rows)."""
    def keep(r):
        try:
            if int(r.get('issueyear') or 0) < since:
                return False
        except ValueError:
            return False
        return (r.get('typeofwork') or '').strip().lower() in NEW_WORK
    rows = _points(f'{src}/permits.csv', 'lon', 'lat', keep)
    if not rows:
        return None, []
    pts = shapely.points([(x, n) for x, n, _ in rows])
    return shapely.STRtree(pts), rows


def rebuilt_since(tree, rows, fp, radius=12.0):
    """Any post-2022 'New Building' permit on this footprint, as a short note or ''.

    A permit's point is geocoded to the civic address, which sits at the street line rather
    than in the middle of the building, so the test is a collar and not containment.
    """
    if tree is None:
        return ''
    hit = tree.query(shapely.buffer(fp, radius), predicate='contains')
    if not len(hit):
        return ''
    best = None
    for i in hit:
        r = rows[int(i)][2]
        yr = int(r.get('issueyear') or 0)
        if best is None or yr > best[0]:
            best = (yr, (r.get('typeofwork') or '').strip(), r.get('permitnumber') or '')
    return f'{best[1]} {best[0]} ({best[2]})' if best else ''


if __name__ == '__main__':
    t, rows = addresses()
    print(f'{len(rows):,} addresses')
    t2, rows2 = new_builds()
    print(f'{len(rows2):,} new-building permits since {REBUILT_FROM}')
    sys.exit(0)
