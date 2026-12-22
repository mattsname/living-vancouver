/**
 * A journey planner: X to Y by transit, with the live buses on it and a chance of arriving.
 *
 * Why this and not OpenTripPlanner. OTP is better at this -- it has street routing, fare rules,
 * accessibility, bicycles, and years of work behind it. It is also a JVM holding a graph built
 * from GTFS and an OSM extract, roughly 2 GB resident, started and kept alive beside the city.
 * This server has three runtime dependencies and 169 MB resident on a machine that is also
 * drawing Vancouver. Adding a second runtime to answer a question the baked timetable already
 * contains is the wrong trade for this project. What OTP would add that is actually missed is
 * street-accurate walking: here, walking is straight-line distance with a 1.35 detour factor,
 * which is close in a grid and wrong across a park or a railway. The report says so.
 *
 * The algorithm is Connection Scan (Dibbelt, Pajor, Strasser, Wagner). Every connection in the
 * day, sorted by departure, is visited once; a connection can be ridden if its trip has already
 * been boarded, or if you could be standing at its departure stop in time. That is the whole
 * thing, and on 760,000 connections it answers in a few milliseconds without an index.
 */
import { connections, stopsNear, timetable, vanNow, type Timetable } from './timetable.ts';
import { tripOfVehicle, trips as liveTrips } from '../adapters/transit/_reliability.ts';

/** Seconds to change vehicles at one stop, beyond any published transfer time. */
const CHANGE = 90;
const MAX_WALK = 800;

export interface Leg {
  mode: 'walk' | 'transit';
  dep: number; arr: number;
  from: { name: string; lat: number; lon: number; stop?: string };
  to: { name: string; lat: number; lon: number; stop?: string };
  /** walk legs */
  metres?: number;
  /** transit legs */
  route?: string; routeShort?: string; routeName?: string; color?: string; kind?: string;
  trip?: string; headsign?: string; shape?: string; calls?: number;
  /** the live vehicle working this trip, if the feed has one */
  vehicle?: string; delay?: number; delayBasis?: string;
}

export interface Journey {
  depart: number; arrive: number; minutes: number; transfers: number;
  walkMetres: number;
  legs: Leg[];
}

interface Label { arr: number; conn: number; walkFrom: number; walkSec: number }

/**
 * The latest journey that still gets you there by `by`.
 *
 * Not a reverse connection scan, which is the proper way and a much larger change: this scans
 * departures forward and keeps the last one that lands in time. It is affordable because the
 * expensive part of `plan` is loading the day's connections, which happens once -- measured on
 * this machine, the first call is 734 ms and every call after it is 1 to 3 ms. Thirty-odd
 * plans to answer an arrive-by is therefore about a tenth of a second.
 *
 * Coarse then fine, rather than a binary search, because arrival is not monotonic in departure:
 * leaving five minutes later can catch an express and arrive sooner, and a bisection can settle
 * inside one of those pockets and report a departure much earlier than necessary.
 *
 * Returns the journey plus the slack it leaves, so the panel can say how long you would be
 * standing there, which is the thing an arrive-by is actually asking about.
 */
export function planArriveBy(fromLat: number, fromLon: number, toLat: number, toLon: number, by: number, dir = 'data'): (Journey & { slackS: number }) | null {
  const WINDOW = 3 * 3600e3;                       // how far back to look for a departure
  const earliest = Math.max(Date.now() - 6 * 3600e3, by - WINDOW);
  let best: Journey | null = null;
  const tryAt = (at: number) => {
    if (at < earliest || at > by) return;
    const j = plan(fromLat, fromLon, toLat, toLon, at, dir);
    if (j && j.arrive <= by && (!best || j.depart > best.depart)) best = j;
  };
  for (let at = earliest; at <= by; at += 5 * 60e3) tryAt(at);
  if (!best) return null;
  // refine: the coarse pass found a five-minute bucket, so walk the minutes after it
  const from = (best as Journey).depart;
  for (let k = 1; k <= 6; k++) tryAt(from + k * 60e3);
  const b = best as Journey;
  return { ...b, slackS: Math.round((by - b.arrive) / 1000) };
}

/**
 * Earliest arrival from one point to another. Returns the single best journey, or null.
 * `at` is epoch ms to leave after.
 */
export function plan(fromLat: number, fromLon: number, toLat: number, toLon: number, at: number, dir = 'data'): Journey | null {
  const t = timetable(dir), c = connections(at, dir);
  if (!t || !c) return null;
  const v = vanNow(at), t0 = v.sec;
  const origins = stopsNear(fromLat, fromLon, MAX_WALK, 30, dir);
  const targets = stopsNear(toLat, toLon, MAX_WALK, 30, dir);
  if (!origins.length || !targets.length) return null;
  const endWalk = new Map(targets.map((x) => [x.stop, x.walk]));

  const N = t.h.stops.id.length;
  const best = new Float64Array(N).fill(Infinity);           // earliest you can be at this stop
  const label: (Label | null)[] = new Array(N).fill(null);
  const ridden = new Int32Array(Math.ceil(c.n ? t.h.trips.id.length : 1)).fill(-1);  // connection you boarded each trip at
  for (const o of origins) { best[o.stop] = t0 + o.walk; label[o.stop] = { arr: t0 + o.walk, conn: -1, walkFrom: -1, walkSec: o.walk }; }

  // walking straight there can beat any bus for a short hop
  let goal = Infinity, goalStop = -1;
  const direct = Math.hypot((toLon - fromLon) * 111195 * Math.cos((fromLat * Math.PI) / 180), (toLat - fromLat) * 111195) * 1.35;
  if (direct <= 1600) { goal = t0 + Math.round(direct / 1.25); goalStop = -2; }
  for (const x of targets) if (best[x.stop] + x.walk < goal) { goal = best[x.stop] + x.walk; goalStop = x.stop; }

  let i = lowerBound(c.dep, c.n, t0);
  for (; i < c.n; i++) {
    const d = c.dep[i];
    if (d > goal) break;                                     // nothing later can arrive earlier
    const tr = c.trip[i];
    const on = ridden[tr] >= 0;
    if (!on) {
      const ready = best[c.from[i]];
      // boarding needs the change time; staying on the vehicle does not
      if (!(ready < Infinity && ready + CHANGE <= d)) continue;
      ridden[tr] = i;
    }
    const a = c.arr[i], s = c.to[i];
    if (a < best[s]) {
      best[s] = a; label[s] = { arr: a, conn: i, walkFrom: -1, walkSec: 0 };
      const w = endWalk.get(s);
      if (w != null && a + w < goal) { goal = a + w; goalStop = s; }
      for (const [to, sec] of t.foot.get(s) ?? []) {
        if (a + sec < best[to]) {
          best[to] = a + sec; label[to] = { arr: a + sec, conn: -1, walkFrom: s, walkSec: sec };
          const w2 = endWalk.get(to);
          if (w2 != null && a + sec + w2 < goal) { goal = a + sec + w2; goalStop = to; }
        }
      }
    }
  }
  if (goalStop === -1 || !Number.isFinite(goal)) return null;

  const midnight = at - t0 * 1000;
  const ms = (sec: number) => midnight + sec * 1000;
  const here = { name: 'Start', lat: fromLat, lon: fromLon };
  const there = { name: 'Destination', lat: toLat, lon: toLon };
  if (goalStop === -2) {
    const legs: Leg[] = [{ mode: 'walk', dep: ms(t0), arr: ms(goal), from: here, to: there, metres: Math.round(direct) }];
    return { depart: ms(t0), arrive: ms(goal), minutes: Math.round((goal - t0) / 60), transfers: 0, walkMetres: Math.round(direct), legs };
  }

  // walk back through the labels, then reverse
  const legs: Leg[] = [];
  const w = endWalk.get(goalStop)!;
  legs.push({ mode: 'walk', dep: ms(best[goalStop]), arr: ms(best[goalStop] + w), from: stopEnd(t, goalStop), to: there, metres: Math.round(targets.find((x) => x.stop === goalStop)!.d * 1.35) });
  let s = goalStop;
  for (let guard = 0; guard < 64; guard++) {
    const l = label[s];
    if (!l) break;
    if (l.conn < 0 && l.walkFrom < 0) break;                 // reached an origin stop
    if (l.conn < 0) {
      legs.push({ mode: 'walk', dep: ms(l.arr - l.walkSec), arr: ms(l.arr), from: stopEnd(t, l.walkFrom), to: stopEnd(t, s), metres: Math.round((l.walkSec - 30) * 1.1) });
      s = l.walkFrom; continue;
    }
    // walk the ride back to where this trip was boarded
    const tr = c.trip[l.conn], board = ridden[tr];
    legs.push(rideLeg(t, c, board, l.conn, ms, dir));
    s = c.from[board];
  }
  const o = origins.find((x) => x.stop === s);
  if (o) legs.push({ mode: 'walk', dep: ms(t0), arr: ms(t0 + o.walk), from: here, to: stopEnd(t, s), metres: Math.round(o.d * 1.35) });
  legs.reverse();
  const merged = mergeWalks(legs);
  return {
    depart: merged[0].dep, arrive: merged[merged.length - 1].arr,
    minutes: Math.round((merged[merged.length - 1].arr - merged[0].dep) / 60000),
    transfers: Math.max(0, merged.filter((l) => l.mode === 'transit').length - 1),
    walkMetres: merged.filter((l) => l.mode === 'walk').reduce((a, l) => a + (l.metres ?? 0), 0),
    legs: merged,
  };
}

function rideLeg(t: Timetable, c: NonNullable<ReturnType<typeof connections>>, board: number, alight: number, ms: (s: number) => number, dir: string): Leg {
  const tr = c.trip[board], ri = t.h.trips.route[tr], h = t.h;
  const tripId = h.trips.id[tr];
  // what the live feeds know about this very trip, if it is running now
  const st = liveTrips.get(tripId);
  let vehicle: string | undefined;
  for (const [veh, tid] of tripOfVehicle) if (tid === tripId) { vehicle = veh; break; }
  return {
    mode: 'transit',
    dep: ms(c.dep[board]), arr: ms(c.arr[alight]),
    from: stopEnd(t, c.from[board]), to: stopEnd(t, c.to[alight]),
    route: h.routes.id[ri], routeShort: (h.routes.short[ri] || '').replace(/^0+(?=\d)/, ''), routeName: h.routes.name[ri],
    color: h.routes.color[ri] || undefined, kind: KIND[h.routes.type[ri]] ?? 'bus',
    trip: tripId, headsign: h.trips.headsign[tr], shape: h.trips.shape[tr] || undefined,
    calls: c.seq[alight] - c.seq[board] + 1,
    vehicle: st?.vehicle ?? vehicle, delay: st?.delay ?? undefined, delayBasis: st?.basis,
  };
}
const KIND: Record<number, string> = { 0: 'lightrail', 1: 'subway', 2: 'commuter', 3: 'bus', 4: 'ferry', 715: 'shuttle' };
const stopEnd = (t: Timetable, i: number) => ({ name: t.h.stops.name[i], lat: t.h.stops.lat[i], lon: t.h.stops.lon[i], stop: t.h.stops.id[i] });

/** Two walks in a row are one walk. The scan produces them whenever a footpath lands on a stop. */
function mergeWalks(legs: Leg[]): Leg[] {
  const out: Leg[] = [];
  for (const l of legs) {
    const p = out[out.length - 1];
    if (p && p.mode === 'walk' && l.mode === 'walk') { p.to = l.to; p.arr = l.arr; p.metres = (p.metres ?? 0) + (l.metres ?? 0); continue; }
    out.push(l);
  }
  // a nought-metre walk between a stop and itself is noise
  return out.filter((l, i) => !(l.mode === 'walk' && (l.metres ?? 0) < 25 && i > 0 && i < out.length - 1));
}

function lowerBound(a: Int32Array, n: number, v: number) {
  let lo = 0, hi = n;
  while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] < v) lo = m + 1; else hi = m; }
  return lo;
}
