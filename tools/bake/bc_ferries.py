"""BC Ferries route geometry and timetable for the two terminals inside the frame.

  bc_ferries.py <gtfs.zip | url> data [AREA]

Horseshoe Bay and Tsawwassen are both in the frame, and the ships that work them are already on
the water in the AIS feed. What is missing is the line each one follows and when the next one
leaves, and neither is observable: a ship's position says nothing about which sailing it is.

Source is the GTFS feed BC Ferries has Trillium Solutions publish (Mobility Database mdb-690).
Read the registry record before changing this: the feed declares an EMPTY feed_license, so
nothing grants reuse and nothing forbids it. It is taken here once per bake, never polled, for
geometry, terminals and published departure times -- all of which are labelled `scheduled` where
they are shown, because a timetable is not an observation. Capacity and live sailing status are
deliberately absent; see the report for why the community API that has them is not used.

Six routes touch the frame:
  Tsawwassen - Swartz Bay, Tsawwassen - Duke Point, Tsawwassen - Southern Gulf Islands,
  Horseshoe Bay - Departure Bay, Horseshoe Bay - Langdale, Horseshoe Bay - Snug Cove.

Geometry is a ferry's track across water, so there is nothing to drape: y is sea level and the
renderer floats it on the tide like the SeaBus lines.
"""
import sys, json, csv, io, zipfile, urllib.request, collections, numpy as np, shapely
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *

SRC, OUT = sys.argv[1:3]
AREA = sys.argv[3] if len(sys.argv) > 3 else 'all'
blob = urllib.request.urlopen(SRC, timeout=60).read() if SRC.startswith('http') else open(SRC, 'rb').read()
z = zipfile.ZipFile(io.BytesIO(blob))
rd = lambda f: list(csv.DictReader(io.TextIOWrapper(z.open(f), 'utf-8-sig')))

s0, w0, n0_, e0 = area_bounds(AREA)
stops = {s['stop_id']: s for s in rd('stops.txt')}
near = {i for i, s in stops.items() if s0 <= float(s['stop_lat']) <= n0_ and w0 <= float(s['stop_lon']) <= e0}
routes = {r['route_id']: r for r in rd('routes.txt')}
trips = {t['trip_id']: t for t in rd('trips.txt')}

times = collections.defaultdict(list)
for r in rd('stop_times.txt'):
    times[r['trip_id']].append((int(r['stop_sequence']), r['stop_id'], r['departure_time'] or r['arrival_time']))

def secs(s):
    """GTFS times run past midnight: 25:10:00 is ten past one on the next morning."""
    try: h, m, x = (int(v) for v in s.split(':')); return h * 3600 + m * 60 + x
    except Exception: return None

keep_trips, keep_routes, keep_shapes = [], set(), set()
for tid, t in trips.items():
    seq = sorted(times.get(tid, []))
    if not any(s in near for _, s, _ in seq): continue
    deps = [[s, secs(tm)] for _, s, tm in seq if secs(tm) is not None]
    if len(deps) < 2: continue
    keep_routes.add(t['route_id'])
    if t.get('shape_id'): keep_shapes.add(t['shape_id'])
    keep_trips.append({'i': tid, 'r': t['route_id'], 's': t.get('shape_id', ''), 'v': t['service_id'],
                       'd': int(t.get('direction_id') or 0), 'h': t.get('trip_headsign', ''), 't': deps})

# ---- shapes, clipped to the frame with a margin so a ship leaving still has a line to follow
pts = collections.defaultdict(list)
for r in rd('shapes.txt'):
    if r['shape_id'] in keep_shapes:
        pts[r['shape_id']].append((int(r['shape_pt_sequence']), float(r['shape_pt_lon']), float(r['shape_pt_lat'])))
bx0, bn0 = fwd(w0, s0); bx1, bn1 = fwd(e0, n0_)
FRAME = shapely.box(float(bx0) - 3000, float(bn0) - 3000, float(bx1) + 3000, float(bn1) + 3000)

shapes_out = {}
for sid, raw in pts.items():
    if len(raw) < 2: continue
    a = np.array(sorted(raw)); x, n = fwd(a[:, 1], a[:, 2])
    g = shapely.LineString(np.column_stack([x, n])).simplify(8)
    x0, n0, x1, n1 = g.bounds; fx0, fn0, fx1, fn1 = FRAME.bounds
    if not (x0 >= fx0 and n0 >= fn0 and x1 <= fx1 and n1 <= fn1): g = g.intersection(FRAME)
    lines = []
    for q in (g.geoms if g.geom_type == 'MultiLineString' else [g]):
        if q.is_empty or q.geom_type != 'LineString' or q.length < 300: continue
        c = shapely.get_coordinates(q)
        lines.append([v for i in range(len(c)) for v in (round(float(c[i, 0]), 1), round(float(-c[i, 1]), 1), 0.0)])
    if lines: shapes_out[sid] = lines

cal = {c['service_id']: c for c in rd('calendar.txt')}
add, rm = collections.defaultdict(list), collections.defaultdict(list)
for d in rd('calendar_dates.txt'):
    (add if d['exception_type'] == '1' else rm)[d['service_id']].append(d['date'])
DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
used = {t['v'] for t in keep_trips}
services = {s: {'days': [int(cal[s][d]) for d in DAYS], 'from': cal[s]['start_date'], 'to': cal[s]['end_date'],
                'add': add.get(s, []), 'rm': rm.get(s, [])} for s in used if s in cal}

stops_out = {}
for i in {s for t in keep_trips for s, _ in t['t']}:
    s = stops.get(i)
    if not s: continue
    lat, lon = float(s['stop_lat']), float(s['stop_lon'])
    x, n = fwd(lon, lat)
    stops_out[i] = {'name': s['stop_name'], 'lat': lat, 'lon': lon, 'x': round(float(x), 1), 'z': round(float(-n), 1),
                    'inFrame': i in near}

routes_out = {r: {'name': routes[r]['route_long_name'], 'url': routes[r].get('route_url', ''),
                  'short': routes[r].get('route_short_name', '')} for r in keep_routes}

feed = rd('feed_info.txt')[0] if 'feed_info.txt' in z.namelist() else {}
doc = {'routes': routes_out, 'shapes': shapes_out, 'trips': keep_trips, 'services': services, 'stops': stops_out,
       'feed': {'publisher': feed.get('feed_publisher_name', ''), 'version': feed.get('feed_version', ''),
                'license': feed.get('feed_license', ''), 'start': feed.get('feed_start_date', ''),
                'end': feed.get('feed_end_date', ''), 'source': SRC,
                'baked': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime())}}
path = OUT + '/bc-ferries.json'
json.dump(doc, open(path, 'w'), separators=(',', ':'))
import os
print(f'{len(routes_out)} routes, {len(keep_trips)} sailings, {len(shapes_out)} shapes, '
      f'{sum(1 for s in stops_out.values() if s["inFrame"])} terminals in frame of {len(stops_out)} stops')
print(f'feed_license: {feed.get("feed_license", "") or "(empty -- no licence stated)"}  version {feed.get("feed_version", "?")}')
for r, v in routes_out.items(): print(f'  {r:7} {v["name"]}')
print(f'wrote {path}, {os.path.getsize(path) / 1e3:.0f} kB')
