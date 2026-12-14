#!/bin/sh
# Read the server's own usage history:  tools/dev/usage.sh [user@host]
#
# The app writes a status line every ten minutes -- viewers, peak, requests, rate-limited,
# errors, streamed MB, memory -- and Docker keeps five 10 MB rotations of them, which at this
# volume is a few weeks. Nothing extra has to be installed on the server to measure it; the
# measuring already happens, and this is the part that was missing: a way to read it back.
#
# Prints a daily rollup and leaves the parsed series in .geo/usage.json for plotting.
set -e
cd "$(dirname "$0")/../.."
H=${1:-root@5.222.107.91}
mkdir -p .geo

ssh -o BatchMode=yes "$H" 'cd /opt/living-vancouver && docker compose logs --no-color app 2>/dev/null | grep "info status"' > .geo/status.log
[ -s .geo/status.log ] || { echo "no status lines came back -- is the app running on $H?"; exit 1; }

python3 - <<'PY'
import re, json
from collections import defaultdict

rows = []
for line in open('.geo/status.log'):
    when = re.search(r'(20\d\d-\d\d-\d\dT\d\d:\d\d)', line)
    kv = dict(re.findall(r'(\w+)=([0-9.]+)', line))
    if when and 'viewers' in kv:
        kv['t'] = when.group(1)
        rows.append(kv)
rows.sort(key=lambda r: r['t'])
n = lambda r, k: float(r.get(k, 0))

series = [{'t': r['t'], 'v': int(n(r, 'viewers')), 'p': int(n(r, 'peak')), 'req': int(n(r, 'req')),
           'mb': round(n(r, 'streamMB'), 1), 'lim': int(n(r, 'limited')), 'err': int(n(r, 'err')),
           'rss': int(n(r, 'rss'))} for r in rows]
json.dump(series, open('.geo/usage.json', 'w'), separators=(',', ':'))

day = defaultdict(lambda: {'mb': 0.0, 'req': 0, 'peak': 0, 'lim': 0, 'err': 0})
for r in series:
    d = day[r['t'][:10]]
    d['mb'] += r['mb']; d['req'] += r['req']; d['lim'] += r['lim']; d['err'] += r['err']
    d['peak'] = max(d['peak'], r['p'])

print(f"{len(series)} samples, {series[0]['t']} -> {series[-1]['t']}\n")
print(f"{'date':<12}{'requests':>10}{'streamed':>11}{'busiest':>9}{'blocked':>9}{'errors':>8}")
for k in sorted(day):
    d = day[k]
    print(f"{k:<12}{d['req']:>10,}{d['mb']:>9,.0f} MB{d['peak']:>9}{d['lim']:>9,}{d['err']:>8}")
tot = sum(d['mb'] for d in day.values()); req = sum(d['req'] for d in day.values())
print(f"\ntotal {req:,} requests, {tot:,.0f} MB streamed, "
      f"{sum(d['err'] for d in day.values())} errors")
print("series written to .geo/usage.json")
PY
