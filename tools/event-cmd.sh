#!/bin/sh
# Manual notes and a status read for the running event capture.
#
#   event log <kind> "<text>"     write a timestamped note
#   event rows                    row counts so far
#   event notes                   show the notes written so far
#   event tail                    last few polls, including any errors
#
# DB can be overridden:  EVENT_DB=/path/to.db event rows
export TZ=${TZ:-America/Vancouver}   # display in Matt's wall clock, not the server's UTC
DB=${EVENT_DB:-/opt/living-vancouver/events/2026-12-19-mls-cup-parade.db}
[ -f "$DB" ] || { echo "no capture db at $DB"; exit 1; }

case "$1" in
  log)
    shift; kind=$1; shift
    [ -n "$kind" ] && [ -n "$*" ] || { echo 'usage: event log <kind> "<text>"'; exit 1; }
    python3 - "$DB" "$kind" "$*" <<'PY'
import sqlite3, sys, time
d = sqlite3.connect(sys.argv[1], timeout=30)
t = int(time.time())
d.execute('insert into notes values(?,?,?)', (t, sys.argv[2], sys.argv[3]))
d.commit()
print(f'logged [{sys.argv[2]}] {sys.argv[3]}')
PY
    ;;
  rows|'')
    python3 - "$DB" <<'PY'
import sqlite3, sys, time
d = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True, timeout=30)
q = lambda s: d.execute(s).fetchone()[0]
print('vehicle rows  ', f'{q("select count(*) from vehicles"):,}')
print('  distinct veh', f'{q("select count(distinct id) from vehicles"):,}')
print('  with a delay', f'{q("select count(*) from vehicles where delay is not null"):,}')
print('alerts (uniq) ', q('select count(*) from alerts'))
print('alert sightings', q('select count(*) from alert_obs'))
print('traffic rows  ', q('select count(*) from traffic'))
print('notes         ', q('select count(*) from notes'))
r = d.execute('select min(ts), max(ts) from vehicles').fetchone()
if r and r[0]:
    f = lambda x: time.strftime('%H:%M:%S', time.localtime(x))
    print(f'window         {f(r[0])} -> {f(r[1])}  ({(r[1]-r[0])//60} min)')
e = q("select count(*) from poll where what='error'")
print('poll errors   ', e)
PY
    ;;
  notes)
    python3 - "$DB" <<'PY'
import sqlite3, sys, time
d = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)
for ts, k, t in d.execute('select ts,kind,text from notes order by ts'):
    print(time.strftime('%H:%M:%S', time.localtime(ts)), f'[{k}]', t)
PY
    ;;
  tail)
    python3 - "$DB" <<'PY'
import sqlite3, sys, time
d = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)
for ts, w, n, ms, err in d.execute('select * from poll order by ts desc limit 12'):
    print(time.strftime('%H:%M:%S', time.localtime(ts)), f'{w:9s} n={n:<5} {ms:>5}ms', err or '')
PY
    ;;
  *) sed -n '2,10p' "$0" ;;
esac
