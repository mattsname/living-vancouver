#!/usr/bin/env python3
"""Reconstruct the parade crowd along Pacific Boulevard, 14:00-17:30.

  crowd_model.py [--out work/crowd/parade-model.html]
  crowd_model.py --json web/static/parade/mls-cup-2026.json     # the same model, for the city

The model is built once and has two consumers: the standalone page this writes, and the crowd
layer in the 3D city, which reads the --json form. They must not drift apart -- a figure
standing in the city and a blob on the page are the same number or one of them is lying -- so
there is one `build()` and two ways of printing it.

This is a RECONSTRUCTION, not a measurement, and the page says so in as many words. There is
no footage that covers ninety minutes of Pacific Boulevard; what exists is a handful of
moments, from a window, a news helicopter and some phones. The model is the thing that joins
them up, and every moment it is pinned to is drawn on the timeline so a viewer can see which
parts are observed and which are interpolation.

Three things move:

  lining    people gathered along the kerb before the parade arrives. Builds through the
            early afternoon, holds, then decays behind the procession as people follow it
            or go home.
  front     the procession itself: a travelling bulge, narrow and bright, moving east at a
            walking pace set by the observations rather than assumed.
  plaza     the destination. Mass accumulates as the front arrives and the following crowd
            drains into it, holds for a couple of hours of stage and music, then disperses.

Density is relative throughout. The one hard number we have -- twenty people detected in a
frame -- is a floor from a detector that cannot resolve a packed crowd, so putting absolute
counts on this would be inventing precision.
"""
import argparse, calendar, json, math

CLAT, CLON = 49.2827, -123.1207
_p = math.radians(CLAT)
MLAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
MLON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)
toX = lambda lon: (lon - CLON) * MLON
toZ = lambda lat: -(lat - CLAT) * MLAT

DAVIE = (toX(-123.1235), toZ(49.2740))        # parade start, Davie & Pacific
PLAZA = (toX(-123.110901), toZ(49.274996))    # Plaza of Nations stage, given by Matt. The
                                              # crowd massed in the car park around it, off
                                              # the south side of Pacific Blvd -- so the route
                                              # ending short of this point is correct, not an
                                              # error: the road passes, the crowd turns in.

# Everything the reconstruction is pinned to. `kind` drives how it is drawn on the timeline.
OBSERVATIONS = [
    dict(t='14:00', kind='note',  where=None,
         what='Pacific Blvd EB fully closed from Davie eastward', src='field notes'),
    dict(t='14:15', kind='video', where='plaza',
         what='Crowd lining both sides near Plaza of Nations, waiting; road still open to cars',
         src='reference clip, caption "Plaza of Nations 2:15 pm"'),
    dict(t='14:24', kind='video', where=0.45,
         what='Procession mid-route, dense crowd packing both sidewalks',
         src='Global News replay, t=1800s'),
    dict(t='14:32', kind='video', where='marinaside',
         what='Procession passing Marinaside; 20 people detected, a floor not a count',
         src='own clip, anchored view 5'),
    dict(t='14:40', kind='note',  where='marinaside',
         what='Crowd tapers to stragglers behind the procession', src='field notes'),
    dict(t='14:50', kind='video', where='plaza',
         what='Buses arriving at Plaza of Nations, road ahead of them clear',
         src='reference clip'),
    dict(t='15:00', kind='note',  where='plaza',
         what='Procession complete; celebration under way', src='field notes + reference clip'),
    dict(t='15:45', kind='note',  where='marinaside',
         what='Pacific EB down to one lane, traffic slow', src='field notes'),
    dict(t='16:05', kind='note',  where='marinaside',
         what='Pacific EB closed again between Nelson and Paquin Way; gridlock', src='field notes'),
    dict(t='16:15', kind='data',  where='marinaside',
         what='Bus delay in the corridor peaks at +357 s', src='transit capture'),
    dict(t='17:30', kind='note',  where=None,
         what='All closures lifted, traffic flowing normally', src='field notes'),
    # Not a moment on the timeline -- it is the density the whole model is scaled by, and it is
    # first-hand, so it belongs with the things the reconstruction is pinned to rather than
    # buried in a constant. `where=None` keeps it off the route; `t` is the fullest minute.
    dict(t='15:40', kind='note',  where=None,
         what='Car park tight but you could still shuffle out; the square beside it less full',
         src='Matt, who was standing in it'),
]

# 13:30 to 17:45. Matt asked for 13:30-17:30 and this runs a quarter of an hour past it, on
# purpose: the notes put "All closures lifted; traffic flowing normally" at 17:30 exactly, so a
# window ending there would show every street still red on its final frame and never show the
# thing he actually asked to see -- when they reopened and how long the city took to settle.
# Fifteen minutes of clear road is the answer to that question. Put T1 back to 17*60+30 if the
# tail is unwanted; nothing else needs changing.
T0, T1, STEP = 13 * 60 + 30, 17 * 60 + 45, 1   # minutes since midnight, 1-minute steps

# Vancouver's offset on 19 December 2026, stated rather than looked up -- shared/time.ts carries
# the same number and the full argument for it. British Columbia stopped changing its clocks:
# the last transition is 2026-03-08 and the province has been on UTC-7 since.
#
# An earlier version of this file said -8, on the strength of an experiment that had been
# misread. The parade capture was compared against the server's own recording and a one-hour
# offset came out, but the file compared had already had an hour added to it, so the measurement
# was cancelling that shift. Re-run against the raw capture it is zero. At -7 the clip's
# filename, 21:31:19Z, is 14:31 -- which is where Matt puts the procession, with nothing
# anywhere needing to have been wrong.
UTC_OFFSET_H = -7

# ---------------------------------------------------------------- the shape of the afternoon
#
# Matt's account, which is what this is a reconstruction of: a mass follows the buses from Davie
# east along Pacific Boulevard, growing as it goes; it arrives and congregates at the Plaza of
# Nations; that holds through the afternoon and then lets go.
#
# The pace is not chosen. It is pinned to the one measured thing in the whole model -- the head
# of the parade passing Matt's window at Marinaside between 14:31 and 14:35 -- so the front
# covers the 399 m to Marinaside in the 33 minutes to 14:33 and the remaining 511 m in the 27
# minutes after it. That is slower at the start and faster later, which is also what a
# procession leaving a dense start does, but the reason it is in the file is the measurement.
GATHER_FROM = 13 * 60 + 30     # the route starts filling
STEP_OFF = 14 * 60             # the buses leave Davie
MARINASIDE_AT = 14 * 60 + 33   # measured: the head passes the window, 14:31-14:35
ARRIVE = 15 * 60              # the head reaches the Plaza of Nations
PLAZA_FULL = 15 * 60 + 40      # congregated
PLAZA_HOLD = 17 * 60           # and holds until
PLAZA_GONE = 17 * 60 + 30      # dispersed

# The measured window, in minutes. Everything outside it is the model joining observations up.
MEASURED = (14 * 60 + 31, 14 * 60 + 35)

# ---------------------------------------------------------------- the streets that closed
#
# Read straight off the field notes in events/2026-12-19-mls-cup-parade.db, which are the only
# record of this: TransLink published nothing. The 13:33 note says so in as many words -- "no
# parade/closure/detour alerts, all 24 alerts are generic trip cancellations. Closure only
# observable via vehicle behaviour." So every line below is Matt watching out of a window.
#
# `state` is what the road is doing from that minute until the next entry:
#   closed   nothing through
#   reduced  open but not working -- the notes' "reduced capacity", then "down to one lane"
#   open     back to normal
#   done     this extent stops being the one that matters, because another entry takes over
#
# Each carries the note it came from, so the interface can show why a street is red rather than
# asking anyone to trust that it is.
CLOSURES = [
    dict(key='pacific-stage1', src='notes', at=[
        ('13:32', 'closed', 'Pacific Blvd CLOSED eastbound, Cambie St to Pat Quinn Way (observed)'),
        ('14:00', 'done', 'superseded: the closure extends west to Davie St'),
    ]),
    dict(key='pacific-full', src='notes', at=[
        ('14:00', 'closed', 'STAGE 2: Pacific Blvd EB fully closed from Davie St eastward'),
        ('15:00', 'reduced', 'Pacific Blvd EB reopened to cars, reduced capacity'),
        ('15:45', 'reduced', 'Pacific EB down to one lane, traffic slow'),
        ('16:05', 'done', 'superseded: closed again on a shorter extent'),
    ]),
    dict(key='pacific-late', src='notes', at=[
        ('16:05', 'closed', 'Pacific Blvd EB closed again, Nelson St to Pat Quinn Way'),
        ('17:30', 'open', 'All closures lifted; traffic flowing normally'),
    ]),
    dict(key='nelson', src='notes', at=[
        ('13:32', 'closed', 'Nelson St CLOSED southbound, Expo Blvd to Pacific Blvd (observed)'),
        # the notes go quiet on Nelson between Pacific reopening and the congestion reports
        ('15:00', 'open', 'not stated after this; Pacific Blvd reopened at 15:00'),
        ('15:45', 'reduced', 'Nelson SB between Expo and Pacific very slow, merging into the single lane'),
        ('16:05', 'closed', 'Nelson SB between Expo and Pacific CLOSED'),
        ('17:30', 'open', 'All closures lifted; traffic flowing normally'),
    ]),
    # Matt remembers Smithe closing northbound and the notes never mention it -- they record
    # Nelson, one street over, in both directions at different times. Drawn because he asked
    # for it and he was there, labelled as recollection because that is what it is, and the
    # span is inferred from "for most part" rather than observed.
    dict(key='smithe', src='recalled', at=[
        ('14:00', 'closed', 'Smithe St closed northbound \u2014 Matt\u2019s recollection, not in the field notes; the span is inferred'),
        ('17:30', 'open', 'All closures lifted'),
    ]),
]

# How full the route is before the buses leave, relative to the mass at its fullest. A quarter:
# enough to read as "people are waiting" from the air, well short of the body that arrives with
# the parade. Nothing measured this -- the 14:15 reference clip shows both sides lined but gives
# no density -- so it is a choice, and it is a visible one.
GATHER_LEVEL = 0.25
# How much bigger the mass is when it reaches the Plaza than when it leaves Davie.
GROW_FROM, GROW_TO = 0.45, 1.0
# How long the body of the crowd is behind the head, in metres, at the start and at the end.
MASS_LEN_FROM, MASS_LEN_TO = 130.0, 320.0


def chain(segs, start, end, max_step=130.0):
    """Order the Pacific Blvd fragments into one polyline running start -> end.

    Walks the vertices by nearest-neighbour rather than sorting them along the straight line
    between the ends. Pacific Boulevard curves most of the way round False Creek, so a chord
    projection interleaves fragments that are nowhere near each other -- the first attempt
    produced four jumps over 60 m and finished 171 m from where it should have.
    """
    import heapq
    pts = []
    for s in segs:
        pts.extend(tuple(p) for p in s)
    pts = list(dict.fromkeys(pts))                      # dedupe, keep order
    n = len(pts)
    adj = [[] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            d = math.dist(pts[i], pts[j])
            if d <= max_step:
                adj[i].append((j, d)); adj[j].append((i, d))
    a = min(range(n), key=lambda i: math.dist(pts[i], start))
    b = min(range(n), key=lambda i: math.dist(pts[i], end))
    dist = [math.inf] * n; prev = [-1] * n; dist[a] = 0
    pq = [(0.0, a)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u] + 1e-9: continue
        if u == b: break
        for v, w in adj[u]:
            if d + w < dist[v]:
                dist[v] = d + w; prev[v] = u; heapq.heappush(pq, (dist[v], v))
    if dist[b] is math.inf:
        raise SystemExit('no connected path along the route; raise max_step')
    path, u = [], b
    while u != -1:
        path.append(pts[u]); u = prev[u]
    path = path[::-1]
    # Densify. OSM draws a straight stretch of Pacific Blvd as a two-point segment over 100 m,
    # so the shortest path is correct but coarse; nothing below 90 m connects at all, which is
    # how we know the long hops are the road and not corner-cutting. Interpolating along them
    # is geometrically exact and makes the crowd band render smoothly.
    dense = [path[0]]
    for i in range(1, len(path)):
        a2, b2 = path[i-1], path[i]
        d = math.dist(a2, b2)
        for k in range(1, max(1, int(d // 15)) + 1):
            f = k / max(1, int(d // 15))
            dense.append((a2[0] + (b2[0]-a2[0])*f, a2[1] + (b2[1]-a2[1])*f))
    return dense


# How deep the crowd stands behind the kerb. The kerb itself is *not* a constant: it comes from
# `tools/parade_areas.py`, which reads the lane count off each Pacific Boulevard segment and
# runs it through bake.py's own width rule, so the crowd lines the kerb the city actually draws
# -- 5.0 m where the carriageway is two lanes, 7.55 m where it is four. A flat 9 m was the first
# attempt and it stood the figures in the asphalt, because the chained route is one carriageway
# of a divided road and not the whole boulevard.
#
# The 6 m behind it is the assumption that is left, and it is the one thing here that nothing
# measured: it is sidewalk plus verge, and the clip showing people on the sidewalk and not in
# the roadway is the only check on it.
WALK_M = 6.0
KERB_FALLBACK = 5.0
# What full density means, in people per square metre.
#
# 2.0/m2 is no longer a guess. Asked on 21 December to match the car park at its fullest against
# what he could physically do in it, Matt chose "tight, but I could shuffle out if I wanted" --
# which is the 2/m2 band: occasional contact, movement slow but possible, not the 3/m2 where you
# only move when the crowd moves. First-hand, from someone who was standing in it, so it is in
# OBSERVATIONS below rather than living only here.
#
# It is still not a count. The only hard count is twenty people in one video frame, from a
# detector that cannot resolve a packed crowd, so that remains a floor. What changed is that the
# density is now reported rather than assumed, and the crowd size follows from it.
PEAK_PER_M2 = 2.0
# The Plaza of Nations square is a separate polygon 30 m from the car park, and Matt's account
# is that the car park filled and the square less so. Half, which is the "busy but you could
# walk through it" band -- the one thing here still chosen rather than reported.
SQUARE_PER_M2 = 1.0


def build(route_path, roads_path, plaza_path, closures_path=None):
    segs = json.load(open(route_path))
    route = chain(segs, DAVIE, PLAZA)
    cum, total = [0.0], 0.0
    for i in range(1, len(route)):
        total += math.dist(route[i - 1], route[i])
        cum.append(total)
    print(f'route: {len(route)} points, {total:.0f} m from Davie to Plaza of Nations')

    # where the observed places fall along the route
    def s_of(pt):
        best, bs = 1e9, 0
        for i, p in enumerate(route):
            d = math.dist(p, pt)
            if d < best:
                best, bs = d, cum[i]
        return bs
    MARINASIDE = s_of((215.0, 945.0))
    S_PLAZA = total
    print(f'  Marinaside at {MARINASIDE:.0f} m along; Plaza at {S_PLAZA:.0f} m')

    def front_s(t):
        """Where the head of the parade is, in metres along the route.

        Two straight runs with the join at the measured moment, so the pace is set by the clip
        of the head passing Marinaside rather than by anything chosen.
        """
        if t < STEP_OFF: return None
        if t >= ARRIVE: return S_PLAZA
        if t <= MARINASIDE_AT:
            return MARINASIDE * (t - STEP_OFF) / (MARINASIDE_AT - STEP_OFF)
        return MARINASIDE + (S_PLAZA - MARINASIDE) * (t - MARINASIDE_AT) / (ARRIVE - MARINASIDE_AT)

    def ramp(t, a, b):
        return 0.0 if b <= a else max(0.0, min(1.0, (t - a) / (b - a)))

    N = 90                                        # samples along the route
    frames = []
    for t in range(T0, T1 + 1, STEP):
        f = front_s(t)
        # how big the body behind the head is now, and how long it is: both grow on the way
        grown = ramp(t, STEP_OFF, ARRIVE)
        amp = GROW_FROM + (GROW_TO - GROW_FROM) * grown
        mlen = MASS_LEN_FROM + (MASS_LEN_TO - MASS_LEN_FROM) * grown
        # and once the head is in, the body drains off the boulevard into the car park. Without
        # this the mass sat at the Plaza end of the road at full strength until half past five,
        # which is the crowd arriving and then never actually going anywhere.
        amp *= 1.0 - ramp(t, ARRIVE, PLAZA_FULL)
        if f is None:
            amp, mlen = 0.0, MASS_LEN_FROM

        still, dens = [], []
        for k in range(N):
            s = total * k / (N - 1)
            # People gathering along the route and waiting. Builds through the half hour before
            # the buses leave, then thins behind the mass as it passes and takes them with it.
            v = GATHER_LEVEL * ramp(t, GATHER_FROM, STEP_OFF)
            if f is not None and s < f:
                v *= max(0.10, 1 - (f - s) / 300.0)
            # and the kerb empties once the parade is in: what is left is stragglers, not a line
            v *= 1.0 - 0.8 * ramp(t, ARRIVE, PLAZA_FULL)
            # ahead of the head the kerb stays lined until the mass gets there
            still.append(round(v, 3))
            # the mass itself: a body trailing the head, longer and heavier as it goes
            m = 0.0
            if f is not None:
                back = f - s
                if back >= -40:                   # a little spills ahead of the buses
                    m = amp * math.exp(-(back * back) / (2 * (mlen * 0.5) ** 2))
            dens.append(round(v + m, 3))

        # The plaza. Nothing before the head arrives; it fills as the body drains in off the
        # boulevard, congregates, holds through the afternoon, then lets go.
        if t < ARRIVE:
            plaza = 0.0
        elif t < PLAZA_FULL:
            plaza = ramp(t, ARRIVE, PLAZA_FULL)
        elif t < PLAZA_HOLD:
            plaza = 1.0
        else:
            plaza = 1.0 - ramp(t, PLAZA_HOLD, PLAZA_GONE)
        frames.append({'t': f'{t//60:02d}:{t%60:02d}', 'front': None if f is None else round(f, 1),
                       'dens': dens, 'still': still, 'plaza': round(plaza, 3),
                       'amp': round(amp, 3), 'mlen': round(mlen, 1),
                       'measured': MEASURED[0] <= t <= MEASURED[1]})

    obs = []
    for o in OBSERVATIONS:
        w = o['where']
        s = (MARINASIDE if w == 'marinaside' else S_PLAZA if w == 'plaza'
             else None if w is None else total * w)
        obs.append({**o, 's': None if s is None else round(s, 1)})

    # the streets that closed: geometry from tools/parade_closures.py, timing from CLOSURES
    import os
    shut = []
    if closures_path and os.path.exists(closures_path):
        geo = {c['key']: c for c in json.load(open(closures_path))}
        mins = lambda t: int(t[:2]) * 60 + int(t[3:])
        for c in CLOSURES:
            g = geo.get(c['key'])
            if not g:
                print(f'  !! no geometry for closure {c["key"]}'); continue
            shut.append({**{k: g[k] for k in ('key', 'street', 'label', 'direction', 'line')},
                         'src': c['src'],
                         'at': [{'t': t, 'm': mins(t), 'state': st, 'why': why} for t, st, why in c['at']]})
        span = lambda c: f"{c['at'][0]['t']}-{c['at'][-1]['t']}"
        print(f'  closures: {len(shut)}')
        for c in shut:
            print(f"    {c['key']:<15} {c['label']:<44} {c['direction']:<11} {span(c):<13} {c['src']}")

    plaza = json.load(open(plaza_path)) if plaza_path else {'stage': list(PLAZA), 'areas': []}
    # the car park filled and the square did not, so each polygon carries its own density
    for o in plaza['areas']:
        o['perM2'] = PEAK_PER_M2 if o['kind'] == 'parking' else SQUARE_PER_M2
    ground = sum(o['area'] for o in plaza['areas'])
    if ground:
        print(f'  plaza ground: {ground:,} m2 over {len(plaza["areas"])} measured polygons')
        for o in plaza['areas']:
            print(f'    {o["kind"]:<8} {o["area"]:>6,} m2 x {o["perM2"]}/m2 = {o["area"] * o["perM2"]:>7,.0f} people when full')

    # the kerb at each route point: the nearest Pacific Boulevard vertex's half-width
    samples = plaza.get('kerb') or []
    kerb = []
    for x, z in route:
        if samples:
            kerb.append(min(samples, key=lambda s: (s[0] - x) ** 2 + (s[1] - z) ** 2)[2])
        else:
            kerb.append(KERB_FALLBACK)
    if samples:
        import collections
        tally = collections.Counter(kerb)
        print('  kerb along the route: ' + ', '.join(f'{n} points at {k} m' for k, n in sorted(tally.items())))

    return {'route': [[round(x, 1), round(z, 1)] for x, z in route],
            'cum': [round(c, 1) for c in cum], 'total': round(total, 1),
            'marinaside_s': round(MARINASIDE, 1), 'plaza': [round(PLAZA[0], 1), round(PLAZA[1], 1)],
            'davie': [round(DAVIE[0], 1), round(DAVIE[1], 1)],
            'roads': json.load(open(roads_path)) if roads_path else [],
            'frames': frames, 'observations': obs, 'N': N,
            'areas': plaza['areas'], 'kerb': kerb, 'walk': WALK_M, 'perM2': PEAK_PER_M2,
            # the one measured stretch, and the pace it pins
            'measured': [f'{MEASURED[0]//60:02d}:{MEASURED[0]%60:02d}', f'{MEASURED[1]//60:02d}:{MEASURED[1]%60:02d}'],
            'stepOff': f'{STEP_OFF//60:02d}:{STEP_OFF%60:02d}', 'arrive': f'{ARRIVE//60:02d}:{ARRIVE%60:02d}',
            'gatherLevel': GATHER_LEVEL, 'massLen': [MASS_LEN_FROM, MASS_LEN_TO],
            'closures': shut,
            'from': f'{T0//60:02d}:{T0%60:02d}', 'to': f'{T1//60:02d}:{T1%60:02d}',
            'date': '2026-12-19', 'tz': 'America/Vancouver', 'utcOffsetMin': UTC_OFFSET_H * 60,
            # the authority: epoch milliseconds, so no viewer's timezone database gets a vote
            'fromMs': int(calendar.timegm((2026, 12, 19, T0 // 60 - UTC_OFFSET_H, T0 % 60, 0, 0, 0, 0))) * 1000,
            'toMs': int(calendar.timegm((2026, 12, 19, T1 // 60 - UTC_OFFSET_H, T1 % 60, 0, 0, 0, 0))) * 1000,
            'title': 'MLS Cup parade', 'basis': 'reconstruction'}


def main():
    import os
    ap = argparse.ArgumentParser()
    ap.add_argument('--route', default='work/crowd/pacific.json')
    ap.add_argument('--roads', default='work/crowd/roads.json')
    ap.add_argument('--plaza', default='work/crowd/plaza.json')
    ap.add_argument('--closures', default='work/crowd/closures.json')
    ap.add_argument('--out', default='work/crowd/parade-model.html')
    ap.add_argument('--json', help='write the model itself, for the crowd layer in the city')
    a = ap.parse_args()

    # the page carries its own street map; the city already has the real streets
    data = build(a.route, a.roads if not a.json else None,
                 a.plaza if os.path.exists(a.plaza) else None, a.closures)
    out = a.json or a.out
    if a.json:
        os.makedirs(os.path.dirname(a.json) or '.', exist_ok=True)
        open(a.json, 'w').write(json.dumps(data, separators=(',', ':')))
    else:
        open(a.out, 'w').write(PAGE.replace('__DATA__', json.dumps(data, separators=(',', ':'))))
    print(f'wrote {out} ({os.path.getsize(out)/1024:.0f} kB, {len(data["frames"])} minutes)')


PAGE = r"""<!doctype html>
<meta charset="utf-8">
<title>Parade crowd reconstruction - Pacific Blvd</title>
<style>
  :root{color-scheme:dark}
  body{margin:0;background:#080a0d;color:#dfe3e8;font:14px/1.5 -apple-system,system-ui,sans-serif}
  .wrap{display:flex;gap:16px;padding:16px;align-items:flex-start}
  canvas{display:block;background:#0c1016;border:1px solid #1b242e;border-radius:10px}
  .side{width:352px}
  h1{font-size:17px;margin:0 0 3px;font-weight:600}
  .sub{color:#78838e;font-size:12px;margin:0 0 13px}
  .warn{background:#2a1f10;border:1px solid #5c4420;border-radius:8px;padding:9px 11px;
        font-size:12px;color:#e8c98a;margin-bottom:12px;line-height:1.45}
  .panel{background:#101620;border:1px solid #1b242e;border-radius:10px;padding:12px;margin-bottom:11px}
  .panel h2{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:#8a95a1;margin:0 0 8px;font-weight:600}
  .clock{font:600 30px/1.1 ui-monospace,Menlo,monospace;color:#f4f7fa}
  .meta{color:#78838e;font-size:12px}
  button{background:#1a2330;color:#dfe3e8;border:1px solid #2a3643;border-radius:7px;
         padding:7px 14px;font-size:13px;cursor:pointer;margin-right:6px}
  button:hover{background:#222e3c}
  input[type=range]{width:100%;accent-color:#ff9d4d}
  .ob{font-size:11.5px;padding:5px 7px;border-left:2px solid #2a3643;margin-bottom:3px;color:#8a95a1}
  .ob.on{border-left-color:#ff9d4d;background:#17202c;color:#dfe3e8}
  .ob b{color:#f4f7fa;font-weight:600}
  .ob .src{color:#5f6974;font-size:10.5px}
  .k{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;vertical-align:-1px}
  .legend{font-size:11px;color:#78838e;margin-top:7px}
</style>
<div class="wrap">
  <div>
    <canvas id="c" width="900" height="560"></canvas>
    <canvas id="tl" width="900" height="92" style="margin-top:10px"></canvas>
  </div>
  <div class="side">
    <h1>Parade crowd &mdash; reconstruction</h1>
    <p class="sub">Pacific Boulevard, Davie St &rarr; Plaza of Nations</p>

    <div class="warn"><b>This is a reconstruction, not a measurement.</b> No footage covers
      the full ninety minutes. The model joins up a handful of observed moments, each marked
      on the timeline below. Between them it is interpolating.</div>

    <div class="panel">
      <div class="clock" id="clock">14:00</div>
      <div class="meta" id="meta">&nbsp;</div>
      <input type="range" id="slider" min="0" max="0" value="0" step="1">
      <div style="margin-top:9px">
        <button id="play">Play</button><button id="back">&minus;5</button><button id="fwd">+5</button>
        <span class="meta" id="pos"></span>
      </div>
      <div class="legend">
        <span class="k" style="background:#ff9d4d"></span>procession &nbsp;
        <span class="k" style="background:#4d7fff"></span>crowd lining the route &nbsp;
        <span class="k" style="background:#c86cff"></span>Plaza of Nations
      </div>
    </div>

    <div class="panel">
      <h2>What it is pinned to</h2>
      <div id="obs"></div>
    </div>
  </div>
</div>
<script>
const D = __DATA__;
const c = document.getElementById('c'), x = c.getContext('2d');
const tl = document.getElementById('tl'), tx = tl.getContext('2d');

const all = D.route.concat(D.roads.flatMap(r => r.pts));
const xs = all.map(p => p[0]), zs = all.map(p => p[1]);
const PAD = 34;
let x0 = Math.min(...xs)-20, x1 = Math.max(...xs)+20, z0 = Math.min(...zs)-20, z1 = Math.max(...zs)+20;
const sc = Math.min((c.width-2*PAD)/(x1-x0), (c.height-2*PAD)/(z1-z0));
const PX = (X,Z) => [PAD+(X-x0)*sc, PAD+(Z-z0)*sc];

// position along the route -> map point
function at(s){
  for (let i=1;i<D.cum.length;i++){
    if (D.cum[i] >= s){
      const f = (s-D.cum[i-1])/Math.max(.001,(D.cum[i]-D.cum[i-1]));
      return [D.route[i-1][0]+(D.route[i][0]-D.route[i-1][0])*f,
              D.route[i-1][1]+(D.route[i][1]-D.route[i-1][1])*f];
    }
  }
  return D.route[D.route.length-1];
}

let i = 0, playing = false;
const slider = document.getElementById('slider'); slider.max = D.frames.length-1;

function draw(){
  const f = D.frames[i];
  x.fillStyle = '#0c1016'; x.fillRect(0,0,c.width,c.height);

  // streets
  D.roads.forEach(r => {
    x.strokeStyle = r.name ? 'rgba(130,148,166,.34)' : 'rgba(96,110,124,.18)';
    x.lineWidth = r.name ? 2 : 1.2; x.beginPath();
    r.pts.forEach((p,k) => { const [a,b]=PX(p[0],p[1]); k?x.lineTo(a,b):x.moveTo(a,b); });
    x.stroke();
  });

  // the route itself
  x.strokeStyle='rgba(180,200,220,.30)'; x.lineWidth=3; x.beginPath();
  D.route.forEach((p,k)=>{ const [a,b]=PX(p[0],p[1]); k?x.lineTo(a,b):x.moveTo(a,b); });
  x.stroke();

  // crowd density along the route
  x.globalCompositeOperation='lighter';
  for (let k=0;k<D.N;k++){
    const v = f.dens[k]; if (v < .02) continue;
    const s = D.total*k/(D.N-1), [a,b] = PX(...at(s));
    const t = Math.min(1,v), rad = (10 + 26*t)*Math.max(.55,sc*2.6);
    const g = x.createRadialGradient(a,b,0,a,b,rad);
    // blue when it is people waiting, orange as the procession passes
    const hot = Math.min(1, Math.max(0, (v-.45)/.55));
    const col = [77+178*hot, 127+30*hot, 255-178*hot];
    g.addColorStop(0, `rgba(${col[0]|0},${col[1]|0},${col[2]|0},${.08+.42*t})`);
    g.addColorStop(1,'rgba(0,0,0,0)');
    x.fillStyle=g; x.beginPath(); x.arc(a,b,rad,0,7); x.fill();
  }
  // plaza mass
  if (f.plaza > .02){
    const [a,b]=PX(D.plaza[0],D.plaza[1]);
    const rad = (26+54*f.plaza)*Math.max(.55,sc*2.6);
    const g=x.createRadialGradient(a,b,0,a,b,rad);
    g.addColorStop(0,`rgba(200,108,255,${.10+.46*f.plaza})`);
    g.addColorStop(1,'rgba(0,0,0,0)');
    x.fillStyle=g; x.beginPath(); x.arc(a,b,rad,0,7); x.fill();
  }
  x.globalCompositeOperation='source-over';

  // ends + the window
  const mark=(pt,label,col)=>{ const [a,b]=PX(pt[0],pt[1]);
    x.strokeStyle=col; x.lineWidth=1.5; x.beginPath(); x.arc(a,b,5,0,7); x.stroke();
    x.fillStyle=col; x.font='11px system-ui'; x.fillText(label,a+8,b+4); };
  mark(D.davie,'Davie St (start)','#8a95a1');
  mark(D.plaza,'Plaza of Nations','#c86cff');
  mark(at(D.marinaside_s),'your window','#5fe08a');

  x.fillStyle='#6d7783'; x.font='11px system-ui';
  x.fillText('north ↑', c.width-54, 20);
  const m100=100*sc; x.strokeStyle='#39424d'; x.lineWidth=2;
  x.beginPath(); x.moveTo(PAD,c.height-16); x.lineTo(PAD+m100,c.height-16); x.stroke();
  x.fillText('100 m', PAD+m100+7, c.height-12);

  document.getElementById('clock').textContent = f.t;
  document.getElementById('meta').textContent = f.front===null
    ? 'crowd gathering — procession has not started'
    : (f.front >= D.total ? 'procession at Plaza of Nations'
       : `procession ${Math.round(f.front)} m along, ${Math.round(D.total-f.front)} m to go`);
  document.getElementById('pos').textContent = `${i+1} / ${D.frames.length} min`;
  slider.value = i;
  drawTL();
  document.querySelectorAll('.ob').forEach((e,k)=>{
    const om = D.observations[k].t, cm = f.t;
    e.classList.toggle('on', Math.abs(mins(om)-mins(cm)) <= 4);
  });
}
const mins = s => +s.slice(0,2)*60 + +s.slice(3,5);

function drawTL(){
  tx.fillStyle='#0c1016'; tx.fillRect(0,0,tl.width,tl.height);
  const L=34, R=tl.width-14, W=R-L;
  const t0=mins(D.frames[0].t), t1=mins(D.frames[D.frames.length-1].t);
  const X=t=>L+W*(t-t0)/(t1-t0);
  // density heat strip: route position on y, time on x
  for (let k=0;k<D.frames.length;k++){
    const fr=D.frames[k], a=X(mins(fr.t)), w=Math.max(1,W/D.frames.length+1);
    for (let j=0;j<D.N;j++){
      const v=fr.dens[j]; if (v<.03) continue;
      const y=16+(1-j/(D.N-1))*46, t=Math.min(1,v);
      const hot=Math.min(1,Math.max(0,(v-.45)/.55));
      tx.fillStyle=`rgba(${77+178*hot|0},${127+30*hot|0},${255-178*hot|0},${.10+.55*t})`;
      tx.fillRect(a,y,w,46/D.N+1.3);
    }
  }
  tx.fillStyle='#6d7783'; tx.font='10px system-ui';
  tx.fillText('Plaza', 3, 20); tx.fillText('Davie', 3, 62);
  for(let t=t0;t<=t1;t+=30){ const a=X(t);
    tx.strokeStyle='rgba(255,255,255,.10)'; tx.beginPath(); tx.moveTo(a,14); tx.lineTo(a,64); tx.stroke();
    tx.fillStyle='#6d7783'; tx.fillText(`${(t/60|0)}:${String(t%60).padStart(2,'0')}`, a-13, 78); }
  // observation pins
  D.observations.forEach(o=>{ const a=X(mins(o.t));
    tx.fillStyle = o.kind==='video' ? '#ff9d4d' : o.kind==='data' ? '#5fe08a' : '#8a95a1';
    tx.beginPath(); tx.arc(a,8,3.4,0,7); tx.fill();
    tx.strokeStyle=tx.fillStyle; tx.globalAlpha=.4; tx.lineWidth=1;
    tx.beginPath(); tx.moveTo(a,11); tx.lineTo(a,64); tx.stroke(); tx.globalAlpha=1; });
  // now
  const a=X(mins(D.frames[i].t));
  tx.strokeStyle='#fff'; tx.lineWidth=1.6; tx.beginPath(); tx.moveTo(a,12); tx.lineTo(a,66); tx.stroke();
}

document.getElementById('obs').innerHTML = D.observations.map(o=>
  `<div class="ob"><b>${o.t}</b> ${o.what}<br><span class="src">${o.kind} &middot; ${o.src}</span></div>`).join('');

slider.oninput=()=>{i=+slider.value;draw();};
document.getElementById('fwd').onclick=()=>{i=Math.min(D.frames.length-1,i+5);draw();};
document.getElementById('back').onclick=()=>{i=Math.max(0,i-5);draw();};
document.getElementById('play').onclick=function(){playing=!playing;this.textContent=playing?'Pause':'Play';};
setInterval(()=>{ if(playing) i=(i+1)%D.frames.length; draw(); },110);
draw();
</script>
"""

if __name__ == '__main__':
    main()
