#!/usr/bin/env python3
"""Capture raw transit state for one event into SQLite. Stdlib only, no deps.

  event-capture.py <db-path> <until-epoch-seconds> [event-id]

Reads the running app's own /api/snapshot, which is already being fed by the
TransLink pollers -- no second poller, no second API key. Vehicles every 30 s,
service alerts every 60 s. Everything is stored with its raw JSON so nothing is
lost to a parsing decision made in a hurry.
"""
import json, sqlite3, sys, time, urllib.request, gzip

DB, UNTIL = sys.argv[1], float(sys.argv[2])
EVENT = sys.argv[3] if len(sys.argv) > 3 else 'event'
API = 'http://localhost:8787/api/snapshot'
# downtown, the Pacific Blvd corridor, and the Cambie and Granville bridges,
# including the south landing of both.
S, W, N, E = 49.255, -123.155, 49.300, -123.085
KINDS = ('bus', 'subway', 'vessel')

DDL = """
create table if not exists vehicles(ts int, id text, kind text, route text, name text,
  vehicle text, trip text, stop text, lat real, lon real, delay int, delay_basis text, raw text);
create index if not exists vehicles_ts on vehicles(ts);
create index if not exists vehicles_route on vehicles(name);
create table if not exists alerts(id text primary key, first_seen int, last_seen int,
  title text, raw text);
create table if not exists alert_obs(ts int, id text, raw text);
create table if not exists traffic(ts int, source text, raw text);
create table if not exists notes(ts int, kind text, text text);
create table if not exists poll(ts int, what text, n int, ms int, err text);
"""

db = sqlite3.connect(DB, timeout=30)
db.executescript(DDL)
db.execute('pragma journal_mode=wal')
db.commit()


def fetch():
    req = urllib.request.Request(API, headers={'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=25) as r:
        b = r.read()
    if b[:2] == b'\x1f\x8b':
        b = gzip.decompress(b)
    return json.loads(b)


def inbox(e):
    la, lo = e.get('lat'), e.get('lon')
    return la is not None and lo is not None and S <= la <= N and W <= lo <= E


tick = 0
while time.time() < UNTIL:
    t0 = time.time()
    ts = int(t0)
    try:
        d = fetch()
        up = [e for e in d.get('up', []) if e.get('kind') in KINDS and inbox(e)]
        rows = []
        for e in up:
            p = e.get('props') or {}
            rows.append((ts, e.get('id'), e.get('kind'), p.get('route'), p.get('name'),
                         p.get('vehicle'), p.get('trip'), p.get('stop'), e.get('lat'), e.get('lon'),
                         p.get('delay'), p.get('delayBasis'), json.dumps(e, separators=(',', ':'))))
        db.executemany('insert into vehicles values(?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
        db.execute('insert into poll values(?,?,?,?,?)',
                   (ts, 'vehicles', len(rows), int((time.time() - t0) * 1000), None))

        # alerts every other tick -> 60 s
        if tick % 2 == 0:
            al = [e for e in d.get('ev', []) if 'alert' in str(e.get('kind', '')).lower()]
            for a in al:
                raw = json.dumps(a, separators=(',', ':'))
                db.execute('insert into alert_obs values(?,?,?)', (ts, a.get('id'), raw))
                db.execute("""insert into alerts(id, first_seen, last_seen, title, raw)
                              values(?,?,?,?,?)
                              on conflict(id) do update set last_seen=excluded.last_seen,
                                                            raw=excluded.raw""",
                           (a.get('id'), ts, ts, a.get('title'), raw))
            db.execute('insert into poll values(?,?,?,?,?)',
                       (ts, 'alerts', len(al), int((time.time() - t0) * 1000), None))
        db.commit()
    except Exception as e:  # a blip must not end the capture
        try:
            db.execute('insert into poll values(?,?,?,?,?)', (ts, 'error', 0, 0, str(e)[:300]))
            db.commit()
        except Exception:
            pass
    tick += 1
    time.sleep(max(1.0, 30 - (time.time() - t0)))

db.execute('insert into notes values(?,?,?)', (int(time.time()), 'system', 'capture ended'))
db.commit()
db.close()
