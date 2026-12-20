#!/usr/bin/env python3
"""Phase analysis of the 2026-12-19 MLS Cup parade capture.

  tools/parade-analysis.py [db]

Phases come from first-hand observation, logged in the capture's own notes table.
The closure was two-staged: Cambie eastward at 13:32, then Davie eastward at 14:00.

Corridors are lat/lon bands, not real road geometry. Pacific Blvd and Expo Blvd run
roughly parallel 200-400 m apart along the north shore of False Creek, which is enough
separation for a band to tell them apart, but a bus on a cross street near the boundary
can land in the wrong one. Treat the split as indicative, not exact.
"""
import sqlite3, sys, time

DB = sys.argv[1] if len(sys.argv) > 1 else 'events/2026-12-19-mls-cup-parade.db'
T = lambda hm: int(time.mktime(time.strptime('2026-12-19 ' + hm, '%Y-%m-%d %H:%M')))

PHASES = [
    ('P0 baseline',        '12:58', '13:32'),
    ('P1 closed @Cambie',  '13:32', '14:00'),
    ('P2 closed @Davie',   '14:00', '15:00'),
    ('P3 reopened 1-lane', '15:00', '16:05'),
    ('P4 re-closed',       '16:05', '17:30'),
    ('P5 recovery',        '17:30', '18:00'),
]
BANDS = {
    'Pacific Blvd':  (49.2715, 49.2755, -123.1250, -123.1040),
    'Expo Blvd':     (49.2758, 49.2800, -123.1180, -123.1030),
    'Cambie Bridge': (49.2690, 49.2745, -123.1105, -123.1055),
}

d = sqlite3.connect('file:' + DB + '?mode=ro', uri=True)


def band_sql(b):
    s, n, w, e = BANDS[b]
    return f'lat between {s} and {n} and lon between {w} and {e}'


def hdr(t):
    print('\n' + '=' * 76 + '\n' + t + '\n' + '=' * 76)


hdr('1a. DELAY BY PHASE, per corridor   (seconds; negative = running early)')
print(f"{'phase':22s}" + ''.join(f'{b:>18s}' for b in BANDS))
for name, a, b in PHASES:
    row = f'{name:22s}'
    for bn in BANDS:
        r = d.execute(f"""select round(avg(delay),0), count(distinct id) from vehicles
                          where ts>=? and ts<? and delay is not null and {band_sql(bn)}""",
                      (T(a), T(b))).fetchone()
        row += f'{(str(int(r[0])) + "s/" + str(r[1]) + "veh") if r[0] is not None else "-":>18s}'
    print(row)

hdr('1b. DELAY BY ROUTE AND PHASE, Pacific Blvd corridor  (busiest 10 routes)')
top = [r[0] for r in d.execute(f"""select name, count(*) c from vehicles
       where name is not null and {band_sql('Pacific Blvd')}
       group by name order by c desc limit 10""")]
print(f"{'route':8s}" + ''.join(f'{p[0][:10]:>12s}' for p in PHASES))
for rt in top:
    line = f'{rt:8s}'
    for name, a, b in PHASES:
        v = d.execute(f"""select round(avg(delay),0) from vehicles where name=? and ts>=? and ts<?
                          and delay is not null and {band_sql('Pacific Blvd')}""",
                      (rt, T(a), T(b))).fetchone()[0]
        line += f'{(str(int(v)) + "s") if v is not None else "-":>12s}'
    print(line)

hdr('2. EXPO BLVD vs PACIFIC BLVD   (distinct vehicles seen per phase)')
print('Matt observed Expo stayed open while Pacific and Nelson jammed. If buses diverted,')
print('Pacific should thin out while Expo holds up or grows.\n')
print(f"{'phase':22s}{'Pacific':>10s}{'Expo':>10s}{'Expo share':>12s}")
for name, a, b in PHASES:
    p = d.execute(f"select count(distinct id) from vehicles where ts>=? and ts<? and {band_sql('Pacific Blvd')}",
                  (T(a), T(b))).fetchone()[0]
    e = d.execute(f"select count(distinct id) from vehicles where ts>=? and ts<? and {band_sql('Expo Blvd')}",
                  (T(a), T(b))).fetchone()[0]
    sh = f'{100*e/(p+e):.0f}%' if (p + e) else '-'
    print(f'{name:22s}{p:>10d}{e:>10d}{sh:>12s}')

hdr('3. CORRIDOR HEADWAY, Pacific Blvd  (gap between successive buses of a route)')
print('Observed headway: first sighting of each distinct vehicle on a route, differenced.')
print('Bunching shows up as the median falling while the spread widens.\n')
print(f"{'phase':22s}{'n gaps':>8s}{'median':>9s}{'p90':>9s}")
for name, a, b in PHASES:
    rows = d.execute(f"""select name, id, min(ts) f from vehicles
                         where ts>=? and ts<? and name is not null and {band_sql('Pacific Blvd')}
                         group by name, id order by name, f""", (T(a), T(b))).fetchall()
    gaps, prev_rt, prev_t = [], None, None
    for rt, _id, t in rows:
        if rt == prev_rt and prev_t is not None:
            g = t - prev_t
            if 0 < g < 3600:
                gaps.append(g)
        prev_rt, prev_t = rt, t
    if gaps:
        gaps.sort()
        med = gaps[len(gaps) // 2]
        p90 = gaps[int(len(gaps) * 0.9)]
        print(f'{name:22s}{len(gaps):>8d}{med:>8d}s{p90:>8d}s')
    else:
        print(f'{name:22s}{"-":>8s}')

hdr('4. RECOVERY: 15-minute delay profile per corridor')
base = {}
for bn in BANDS:
    v = d.execute(f"""select round(avg(delay),0) from vehicles where ts>=? and ts<? and delay is not null
                      and {band_sql(bn)}""", (T('12:58'), T('13:32'))).fetchone()[0]
    base[bn] = v
print('baseline (P0, 12:58-13:32): ' + ', '.join(f'{k} {int(v)}s' for k, v in base.items() if v is not None))
print(f"\n{'time':8s}" + ''.join(f'{b:>16s}' for b in BANDS))
for t0 in range(T('12:45'), T('18:00'), 900):
    line = time.strftime('%H:%M', time.localtime(t0)).ljust(8)
    for bn in BANDS:
        v = d.execute(f"""select round(avg(delay),0) from vehicles where ts>=? and ts<? and delay is not null
                          and {band_sql(bn)}""", (t0, t0 + 900)).fetchone()[0]
        line += f'{(str(int(v)) + "s") if v is not None else "-":>16s}'
    print(line)
print('\nReturn to baseline = first 15-min bucket at or below the P0 figure after 16:05.')
for bn in BANDS:
    if base[bn] is None:
        continue
    back = None
    for t0 in range(T('16:05'), T('18:00'), 900):
        v = d.execute(f"""select round(avg(delay),0) from vehicles where ts>=? and ts<? and delay is not null
                          and {band_sql(bn)}""", (t0, t0 + 900)).fetchone()[0]
        if v is not None and v <= base[bn]:
            back = t0
            break
    print(f'  {bn:16s} ' + (time.strftime("%H:%M", time.localtime(back)) if back
                            else 'NOT recovered by 18:00 (capture ended)'))
