"""The TransLink timetable, packed so a journey planner can hold it in memory.

  timetable.py .geo/misc/gtfs.zip data

stop_times.txt is 92 MB of text and 1.85 M rows. As JSON it is unusable; as four parallel
Int32 columns it is 30 MB, gzips to a few, and loads into typed arrays with no parsing. That is
what this writes: a JSON header describing stops, trips, routes, services and transfers, then
the columns, all gzipped into data/timetable.bin.gz.

The columns are sorted by trip and then by stop sequence, so one trip's calls are contiguous
and the connection list a scan algorithm needs is a single pass over them.

Times are seconds since local midnight and run past 86400: a trip that leaves at 25:10 is the
previous service day's, still running at ten past one. The server keeps that convention.
"""
import sys, json, csv, io, zipfile, gzip, struct, collections, numpy as np

GTFS, OUT = sys.argv[1:3]
z = zipfile.ZipFile(GTFS); rd = lambda f: csv.DictReader(io.TextIOWrapper(z.open(f), 'utf-8-sig'))

def secs(s):
    try:
        h, m, x = (int(v) for v in s.split(':')); return h * 3600 + m * 60 + x
    except Exception: return -1

routes = list(rd('routes.txt'))
route_ix = {r['route_id']: i for i, r in enumerate(routes)}
stops = list(rd('stops.txt'))
stop_ix = {s['stop_id']: i for i, s in enumerate(stops)}
trips = [t for t in rd('trips.txt') if t['route_id'] in route_ix]
trip_ix = {t['trip_id']: i for i, t in enumerate(trips)}

# one pass over the 92 MB, keeping only the four numbers each row contributes
rows = collections.defaultdict(list)
skipped = 0
for r in rd('stop_times.txt'):
    ti = trip_ix.get(r['trip_id']); si = stop_ix.get(r['stop_id'])
    a, d = secs(r['arrival_time']), secs(r['departure_time'])
    if ti is None or si is None or d < 0:
        skipped += 1; continue
    rows[ti].append((int(r['stop_sequence']), si, a if a >= 0 else d, d))

n = sum(len(v) for v in rows.values())
st_trip = np.empty(n, '<i4'); st_stop = np.empty(n, '<i4'); st_arr = np.empty(n, '<i4'); st_dep = np.empty(n, '<i4')
k = 0
trip_span = []                      # [first, count] into the columns, by trip index
for ti in range(len(trips)):
    v = sorted(rows.get(ti, []))
    trip_span.append([k, len(v)])
    for _, si, a, d in v:
        st_trip[k] = ti; st_stop[k] = si; st_arr[k] = a; st_dep[k] = d; k += 1

DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
cal = {c['service_id']: c for c in rd('calendar.txt')}
add, rm = collections.defaultdict(list), collections.defaultdict(list)
for d in rd('calendar_dates.txt'):
    (add if d['exception_type'] == '1' else rm)[d['service_id']].append(d['date'])
svc_ids = sorted({t['service_id'] for t in trips})
svc_ix = {s: i for i, s in enumerate(svc_ids)}
services = [{'id': s, 'days': [int(cal[s][d]) for d in DAYS] if s in cal else [0] * 7,
             'from': cal[s]['start_date'] if s in cal else '',
             'to': cal[s]['end_date'] if s in cal else '',
             'add': add.get(s, []), 'rm': rm.get(s, [])} for s in svc_ids]

# Published transfers, plus every pair of distinct stops within 180 m of each other. TransLink
# lists 10,569 transfers but only between the stops it considers a connection; a planner that
# cannot cross the street misses the obvious change.
tf = {}
for r in rd('transfers.txt'):
    a, b = stop_ix.get(r['from_stop_id']), stop_ix.get(r['to_stop_id'])
    if a is None or b is None or a == b or r['transfer_type'] == '3': continue
    t = int(r['min_transfer_time'] or 0) or 120
    tf[(a, b)] = min(t, tf.get((a, b), 10 ** 9))

lat = np.array([float(s['stop_lat']) for s in stops]); lon = np.array([float(s['stop_lon']) for s in stops])
mlat, mlon = 111195.0, 111195.0 * np.cos(np.radians(49.28))
cell = 180.0
gx = (lon * mlon / cell).astype(int); gy = (lat * mlat / cell).astype(int)
buckets = collections.defaultdict(list)
for i in range(len(stops)): buckets[(gx[i], gy[i])].append(i)
walk = 0
for i in range(len(stops)):
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for j in buckets.get((gx[i] + dx, gy[i] + dy), ()):
                if j <= i: continue
                d = np.hypot((lon[j] - lon[i]) * mlon, (lat[j] - lat[i]) * mlat)
                if d > 180: continue
                # 1.1 m/s is an unhurried walk; 30 s to find the other stop and look up
                t = int(d / 1.1) + 30
                for a, b in ((i, j), (j, i)):
                    if tf.get((a, b), 10 ** 9) > t: tf[(a, b)] = t; walk += 1

head = {
    'stops': {'id': [s['stop_id'] for s in stops], 'name': [s['stop_name'] for s in stops],
              'code': [s.get('stop_code', '') for s in stops],
              'lat': [round(float(x), 6) for x in lat], 'lon': [round(float(x), 6) for x in lon]},
    'routes': {'id': [r['route_id'] for r in routes], 'short': [r.get('route_short_name', '') for r in routes],
               'name': [r.get('route_long_name') or r.get('route_short_name', '') for r in routes],
               'type': [int(r.get('route_type') or 3) for r in routes],
               'color': ['#' + r['route_color'] if r.get('route_color') else '' for r in routes]},
    'trips': {'id': [t['trip_id'] for t in trips], 'route': [route_ix[t['route_id']] for t in trips],
              'service': [svc_ix[t['service_id']] for t in trips], 'dir': [int(t.get('direction_id') or 0) for t in trips],
              'headsign': [t.get('trip_headsign', '') for t in trips], 'shape': [t.get('shape_id', '') for t in trips],
              'span': trip_span},
    'services': services,
    'transfers': [[a, b, t] for (a, b), t in tf.items()],
    'n': n,
    'feed': {'baked': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()), 'skipped': skipped},
}
blob = json.dumps(head, separators=(',', ':')).encode()
path = OUT + '/timetable.bin.gz'
with gzip.open(path, 'wb', compresslevel=6) as f:
    f.write(b'LVTT1'); f.write(struct.pack('<I', len(blob))); f.write(blob)
    for col in (st_trip, st_stop, st_arr, st_dep): f.write(col.tobytes())
import os
print(f'{len(stops)} stops, {len(routes)} routes, {len(trips)} trips, {n} calls ({skipped} rows skipped), '
      f'{len(tf)} transfers ({walk} of them walks under 180 m), {len(services)} services')
print(f'wrote {path}, {os.path.getsize(path) / 1e6:.1f} MB gzipped, {(len(blob) + n * 16) / 1e6:.0f} MB in memory')
