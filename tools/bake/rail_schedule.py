"""The published timetable for everything that runs on rails or water, compacted so a server
adapter can place a train from the clock.  -> data/rail-schedule.json

TransLink puts no SkyTrain, SeaBus or West Coast Express vehicle on its realtime feed: the
trains are driverless and the agency does not report them. What it does publish is the
schedule, and stop_times carries shape_dist_traveled, so a trip's distance along its own track
is known at every stop. Between two stops a train is somewhere on that stretch, and linear
interpolation is a better answer than nothing as long as it is labelled scheduled.

stop_times.txt is 87 MB, which is why this happens in the bake and not in the adapter.

  rail_schedule.py .geo/misc/gtfs.zip data/rail-schedule.json
"""
import sys, json, csv, io, zipfile, collections

GTFS, OUT = sys.argv[1:3]
z = zipfile.ZipFile(GTFS)
rd = lambda f: csv.DictReader(io.TextIOWrapper(z.open(f), 'utf-8-sig'))

# everything that is not a bus: the three SkyTrain lines, West Coast Express, the SeaBus
routes = {r['route_id']: r for r in rd('routes.txt') if r['route_type'] not in ('3', '715')}
trips = {}
for t in rd('trips.txt'):
    if t['route_id'] in routes and t.get('shape_id'):
        trips[t['trip_id']] = t
print(f'{len(routes)} non-bus routes, {len(trips)} trips')

def secs(s):
    """GTFS clock time, which runs past 24:00:00 for a trip that starts before midnight."""
    try:
        h, m, sec = (int(x) for x in s.split(':')); return h * 3600 + m * 60 + sec
    except Exception: return None

# one streaming pass over the big file, keeping only the trips we care about
stops = collections.defaultdict(list)
for s in rd('stop_times.txt'):
    if s['trip_id'] not in trips: continue
    t, d = secs(s['arrival_time'] or s['departure_time']), s.get('shape_dist_traveled')
    if t is None: continue
    stops[s['trip_id']].append((int(s['stop_sequence']), t, float(d) if d else None))

# the shapes those trips run on, as distance-along plus position
want = {t['shape_id'] for t in trips.values()}
pts = collections.defaultdict(list)
for r in rd('shapes.txt'):
    if r['shape_id'] in want:
        d = r.get('shape_dist_traveled')
        pts[r['shape_id']].append((int(r['shape_pt_sequence']), float(r['shape_pt_lat']), float(r['shape_pt_lon']), float(d) if d else None))

shapes = {}
for sid, v in pts.items():
    v.sort()
    lat = [round(x[1], 5) for x in v]; lon = [round(x[2], 5) for x in v]; dist = [x[3] for x in v]
    if any(d is None for d in dist):   # measure it ourselves if the feed left it out
        import math
        dist, run = [], 0.0
        for i, (_, la, lo, _) in enumerate(v):
            if i:
                p, q = v[i - 1], v[i]
                dy = (q[1] - p[1]) * 110.574; dx = (q[2] - p[2]) * 111.320 * math.cos(math.radians(q[1]))
                run += math.hypot(dx, dy)
            dist.append(run)
    shapes[sid] = {'d': [round(x, 4) for x in dist], 'la': lat, 'lo': lon}

# which days each service runs
services = {}
for c in rd('calendar.txt'):
    services[c['service_id']] = {
        'days': [int(c[d]) for d in ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')],
        'from': c['start_date'], 'to': c['end_date'], 'add': [], 'rm': [],
    }
for c in rd('calendar_dates.txt'):
    s = services.setdefault(c['service_id'], {'days': [0] * 7, 'from': '00000000', 'to': '99999999', 'add': [], 'rm': []})
    (s['add'] if c['exception_type'] == '1' else s['rm']).append(c['date'])

out_trips = []
for tid, t in trips.items():
    seq = sorted(stops.get(tid, []))
    if len(seq) < 2: continue
    # a first stop with no distance is the start of the line
    pairs = [(s[1], s[2] if s[2] is not None else (0.0 if i == 0 else None)) for i, s in enumerate(seq)]
    pairs = [(a, b) for a, b in pairs if b is not None]
    if len(pairs) < 2: continue
    out_trips.append({'i': tid, 'r': t['route_id'], 's': t['shape_id'], 'v': t['service_id'],
                      'd': int(t.get('direction_id') or 0), 'h': (t.get('trip_headsign') or '').strip(),
                      't': [[a, round(b, 4)] for a, b in pairs]})

doc = {
    'routes': {k: {'name': v.get('route_long_name') or v.get('route_short_name'),
                   'color': '#' + (v.get('route_color') or '888888'),
                   'type': {'0': 'lightrail', '1': 'subway', '2': 'commuter', '4': 'ferry'}.get(v['route_type'], 'subway')}
               for k, v in routes.items()},
    'shapes': shapes, 'services': services, 'trips': out_trips,
}
json.dump(doc, open(OUT, 'w'), separators=(',', ':'))
import os
print(f'{len(out_trips)} trips, {len(shapes)} shapes, {len(services)} services -> {OUT} '
      f'({os.path.getsize(OUT) / 1048576:.1f} MB)')
for rid, r in doc['routes'].items():
    n = sum(1 for t in out_trips if t['r'] == rid)
    print(f"  {r['type']:9} {rid:8} {r['name'][:28]:28} {n:5} trips/week")
