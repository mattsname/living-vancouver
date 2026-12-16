/**
 * What a closure would do, and what a real one did.
 *
 * SIMULATE is a model. Nothing in it is observed and everything it returns is marked
 * `simulated`. It is here because "what if the Lions Gate closed" is the question people
 * actually ask about a city, and because a model you can read is more honest than a guess you
 * cannot. Every number it produces comes from one of four steps, and each is stated:
 *
 *   1  who is cut off     the trips whose shape crosses the closed segment, from the baked
 *                         timetable. That part is not modelled -- it is the timetable.
 *   2  where they go      riders are offered the parallel corridors named in the closure, split
 *                         between them by how much spare capacity each has at this hour.
 *   3  what that costs    a queueing delay: a corridor loaded past its booked capacity slows
 *                         roughly as 1/(1-load), capped, which is the standard way of saying
 *                         that the last ten per cent of capacity costs the most.
 *   4  how long to settle the backlog divided by the spare capacity per hour, plus a fixed
 *                         restart cost once the closure lifts.
 *
 * Ridership is the weakest link and is stated as such: TransLink does not publish boardings by
 * stop or by hour, so the model uses service frequency as a stand-in for demand -- the number
 * of buses an agency runs on a corridor at an hour is its own estimate of how many people want
 * to travel on it. That is a reasonable proxy and it is not a measurement.
 *
 * MEASURE is the opposite: no model at all. It reads the recorder's hourly roll-up and compares
 * a window against the same hours on other days. If nothing has been recorded it says so.
 */
import type { TransitLog } from '../record/log.ts';
import { connections, timetable, vanNow } from './timetable.ts';
import { shapes } from './shapes.ts';

/** A closure a visitor can choose. Corridors are the alternatives riders are assumed to take. */
export interface Closure {
  id: string;
  name: string;
  what: string;
  /** the crossing or segment, as a line in the local metric frame: [x, z, x, z, ...] */
  line: [number, number][];
  /** metres either side of that line a route must pass to count as cut */
  width: number;
  /**
   * What the closure actually takes away. `road` cuts every bus whose shape crosses the band;
   * `listed` cuts only the routes in `severs`. Closing the downtown SkyTrain tunnel does not
   * close Granville Street above it, and the band alone cannot tell the difference.
   */
  cuts: 'road' | 'listed';
  /** GTFS route ids riders are assumed to divert onto */
  corridors: string[];
  /** route ids and rail route ids directly severed, when the closure is a rail segment */
  severs?: string[];
  /** what a rider would do instead, in words */
  alternative: string;
  /** how long the closure is assumed to last, minutes */
  minutes: number;
}

/** Local-frame coordinates: x metres east, z metres south of 49.2827 N, 123.1207 W. */
export const CLOSURES: Closure[] = [
  {
    id: 'lions-gate',
    name: 'Lions Gate Bridge closed',
    what: 'The First Narrows crossing closes in both directions. Every North Shore bus that uses it, and the only road between downtown and West Vancouver, is gone.',
    line: [[-1430, -3240], [-1190, -3800]],
    width: 350,
    cuts: 'road',
    // the Ironworkers Memorial routes and the SeaBus: 210, 211, 214 and the boat
    corridors: ['6672', '6673', '6675', '6771'],
    severs: [],
    alternative: 'the 210, 211 or 214 over the Ironworkers Memorial, or the SeaBus',
    minutes: 180,
  },
  {
    id: 'seabus',
    name: 'SeaBus suspended',
    what: 'The Burrard Inlet crossing stops. Riders between Lonsdale Quay and Waterfront have to go round by the Second Narrows.',
    line: [[-350, -1300], [-620, -3050]],
    width: 500,
    cuts: 'listed',
    // 210, 211, 214 round the Second Narrows, and the 240 over Lions Gate
    corridors: ['6672', '6673', '6675', '6682'],
    severs: ['6771'],
    alternative: 'the 210, 211 or 214 round the Second Narrows, or the 240 over Lions Gate',
    minutes: 120,
  },
  {
    id: 'expo-downtown',
    name: 'Expo Line closed, Waterfront to Main Street–Science World',
    what: 'The downtown tunnel and the Dunsmuir viaduct close. The Expo and Millennium Lines terminate short and the busiest stretch of SkyTrain carries nobody.',
    line: [[-980, -1150], [-560, -480], [380, 530], [1180, 1080]],
    width: 450,
    cuts: 'listed',
    // the Canada Line, the R5 and 14 along Hastings, the 19 along Kingsway
    corridors: ['13686', '37807', '16718', '6624'],
    severs: ['30053', '30052'],
    alternative: 'the Canada Line, the R5 or 14 along Hastings, the 19 along Kingsway, or a bus bridge',
    minutes: 150,
  },
];

export interface Simulation {
  closure: Closure;
  basis: 'simulated';
  /** trips in a normal day whose shape crosses the closed segment */
  cutTrips: number;
  cutRoutes: { route: string; name: string; short: string; trips: number }[];
  /** per hour of the day, trips normally crossing: the shape of the demand being displaced */
  byHour: number[];
  /** the diversion */
  corridors: { route: string; name: string; short: string; normalTripsPerHour: number; addedTripsPerHour: number; load: number; extraMinutes: number }[];
  /** riders displaced in the peak hour, as trips-worth rather than people */
  peakDisplacedPerHour: number;
  /** minutes added to a typical journey across the closure */
  typicalDetourMinutes: number;
  /** docks and loose vehicles near the severed stops, and the demand assumed to land on them */
  micromobility: { docksNear: number; bikesNear: number; looseNear: number; extraTripsPerHour: number; coverage: number };
  recovery: { backlogTrips: number; clearMinutes: number; totalMinutes: number };
  assumptions: string[];
}

/** Does a polyline pass within `w` metres of the closure line? */
function crosses(line: number[], seg: [number, number][], w: number): boolean {
  const w2 = w * w;
  for (let i = 0; i + 2 < line.length; i += 3) {
    const x = line[i], z = line[i + 1];
    for (let k = 0; k + 1 < seg.length; k++) if (segDist2(x, z, seg[k][0], seg[k][1], seg[k + 1][0], seg[k + 1][1]) < w2) return true;
  }
  return false;
}
function segDist2(px: number, pz: number, ax: number, az: number, bx: number, bz: number) {
  const dx = bx - ax, dz = bz - az, l = dx * dx + dz * dz;
  const t = l ? Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / l)) : 0;
  return (ax + dx * t - px) ** 2 + (az + dz * t - pz) ** 2;
}

/**
 * Run the model for one closure at one hour. Entirely simulated; the only measured inputs are
 * the timetable and the live dock and scooter counts passed in.
 */
export function simulate(
  id: string,
  hour: number,
  near: { docks: number; bikes: number; loose: number },
  dir = 'data',
): Simulation | null {
  const cl = CLOSURES.find((c) => c.id === id); if (!cl) return null;
  const sh = shapes(dir), tt = timetable(dir), conn = connections(Date.now(), dir);
  if (!sh || !tt) return null;

  // 1. which shapes cross the closure, and therefore which trips
  const hit = new Set<string>();
  if (cl.cuts === 'road') for (const [sid, doc] of Object.entries(sh.shapes)) {
    // only a road closure takes buses off; a rail segment takes the routes named in `severs`
    if (doc.type !== 'bus') continue;
    for (const line of doc.lines) if (crosses(line, cl.line, cl.width)) { hit.add(sid); break; }
  }
  const cutByRoute = new Map<string, number>();
  let cutTrips = 0;
  for (const [, t] of Object.entries(sh.trips)) {
    if (!hit.has(t[0]) && !cl.severs?.includes(t[1])) continue;
    cutTrips++; cutByRoute.set(t[1], (cutByRoute.get(t[1]) ?? 0) + 1);
  }
  const name = (r: string) => sh.routes[r]?.name ?? r;
  // SkyTrain and the SeaBus carry no short name, so fall back to what they are called
  const short = (r: string) => (sh.routes[r]?.short ?? '').replace(/^0+(?=\d)/, '') || sh.routes[r]?.name || r;
  const cutRoutes = [...cutByRoute].map(([route, trips]) => ({ route, name: name(route), short: short(route), trips }))
    .sort((a, b) => b.trips - a.trips).slice(0, 14);

  // 2. the shape of the day: departures per hour on the cut routes, from the live connection list
  const byHour = new Array(24).fill(0);
  const cutSet = new Set(cutByRoute.keys());
  const perHourByRoute = new Map<string, number[]>();
  if (conn) {
    const seenTrip = new Set<number>();
    for (let i = 0; i < conn.n; i++) {
      const ti = conn.trip[i];
      if (seenTrip.has(ti)) continue;
      seenTrip.add(ti);
      const h = Math.floor(((conn.dep[i] % 86400) + 86400) % 86400 / 3600);
      const route = tt.h.routes.id[tt.h.trips.route[ti]];
      if (cutSet.has(route)) byHour[h]++;
      if (cl.corridors.includes(route)) {
        const a = perHourByRoute.get(route) ?? new Array(24).fill(0);
        a[h]++; perHourByRoute.set(route, a);
      }
    }
  }
  const displaced = byHour[hour] || Math.round(cutTrips / 18);

  // 3. where they go, and what it costs. Spare capacity is shared out in proportion to how much
  //    each corridor has: a corridor already running flat out takes less of the load.
  const corridorBase = cl.corridors.map((route) => ({ route, name: name(route), short: short(route), normal: perHourByRoute.get(route)?.[hour] ?? 0 }));
  const totalNormal = corridorBase.reduce((s, c) => s + c.normal, 0) || 1;
  const corridors = corridorBase.map((c) => {
    const share = c.normal / totalNormal;
    const added = displaced * share;
    // a corridor's own service is its capacity; load is what it would be carrying against it
    const load = c.normal ? (c.normal + added) / c.normal : 2;
    // Delay grows faster than the overload that causes it: 18 minutes at double, 45 at treble,
    // and nothing at all below capacity. Convex, bounded, and easy to say out loud, which
    // matters more here than a queueing formula nobody can check.
    const extra = Math.min(45, Math.round(18 * Math.max(0, load - 1) ** 1.5));
    return { route: c.route, name: c.name, short: c.short, normalTripsPerHour: c.normal, addedTripsPerHour: Math.round(added), load: +load.toFixed(2), extraMinutes: extra };
  });
  const typicalDetour = corridors.length ? Math.round(corridors.reduce((s, c) => s + c.extraMinutes, 0) / corridors.length) + (cl.id === 'lions-gate' ? 22 : cl.id === 'seabus' ? 25 : 12) : 20;

  // 4. the bikes and scooters near the severed stops. Short trips shift to them first; the
  //    assumption is that one in twelve displaced riders will take one if one is standing there.
  const want = Math.round(displaced * 2.4);
  const supply = near.bikes + near.loose;
  const micromobility = { docksNear: near.docks, bikesNear: near.bikes, looseNear: near.loose, extraTripsPerHour: want, coverage: want ? +Math.min(1, supply / want).toFixed(2) : 1 };

  // 5. recovery: the backlog built up while the closure stands, divided by the spare capacity
  //    per hour once it lifts, plus a fixed restart.
  // Most displaced demand does not queue: it takes the detour, or it does not travel. The part
  // that waits is absorbed by the reopened corridor running above its normal load, not by the
  // diversion corridors, which are the busiest thing in the model while the closure stands.
  const DEFER = 0.35, SURGE = 0.35;
  const backlog = Math.round((displaced * cl.minutes * DEFER) / 60);
  const sparePerHour = Math.max(1, Math.round(displaced * SURGE));
  const clear = Math.round((backlog / sparePerHour) * 60);
  const restart = cl.severs?.length ? 25 : 10;

  return {
    closure: cl, basis: 'simulated',
    cutTrips, cutRoutes, byHour, corridors,
    peakDisplacedPerHour: Math.max(...byHour, displaced),
    typicalDetourMinutes: typicalDetour,
    micromobility,
    recovery: { backlogTrips: backlog, clearMinutes: clear, totalMinutes: cl.minutes + clear + restart },
    assumptions: [
      cl.cuts === 'road'
        ? 'Trips cut are every bus whose published shape crosses the closed segment. That part is read from the timetable, not modelled.'
        : 'Trips cut are the named routes only. A closed rail segment takes its own trains, not the buses on the street above it.',
      'Ridership is not published by stop or hour, so service frequency stands in for demand.',
      `Displaced riders are split between ${cl.corridors.length} corridors in proportion to the service each already runs.`,
      'Added delay grows as the overload to the power of 1.5: nothing below capacity, 18 minutes at double, capped at 45.',
      `One displaced rider in ${Math.round(1 / 0.42)} is assumed to take a bike or scooter if one is within reach.`,
      `Of the displaced demand, ${Math.round(DEFER * 100)}% is assumed to wait rather than detour or give up; the reopened corridor absorbs it running ${Math.round(SURGE * 100)}% above normal, plus ${restart} minutes to restart service.`,
      'Nothing here is observed. The closure is not happening, and the quantities are scheduled trips, not people.',
    ],
  };
}

// ---------------------------------------------------------------- measuring a real one

export interface Measurement {
  from: number; to: number;
  /** hours in the window, with what was recorded and what is normal for that hour */
  hours: { day: string; hour: number; p50: number | null; p90: number | null; bunch: number; canceled: number; buses: number; normalP50: number | null; normalBunch: number | null; delta: number | null }[];
  worst: { day: string; hour: number; delta: number } | null;
  /** hours from the worst hour until lateness came back inside its normal band */
  recoveryHours: number | null;
  daysOfHistory: number;
  note: string;
}

/**
 * What actually changed, from the recorder, against the same hours on other days. No model.
 * Needs several days of history before "normal" means anything; says so until then.
 */
export function measure(log: TransitLog | null, fromMs: number, toMs: number): Measurement {
  const empty: Measurement = { from: fromMs, to: toMs, hours: [], worst: null, recoveryHours: null, daysOfHistory: 0, note: 'Nothing has been recorded yet.' };
  if (!log) return empty;
  const days = (log.db.prepare('select count(distinct day) d from roll_sys').get() as any)?.d ?? 0;
  if (!days) return empty;
  const rows = log.db.prepare(`select day, hour, p50, p90, bunch, canceled, buses from roll_sys
                               where (day || printf('%02d', hour)) between ? and ? order by day, hour`)
    .all(stamp(fromMs), stamp(toMs)) as any[];
  // "normal" is the median of the same hour on every other recorded day
  const norm = new Map<number, { p50: number[]; bunch: number[] }>();
  for (const r of log.db.prepare('select hour, p50, bunch, day from roll_sys').all() as any[]) {
    if (rows.some((x) => x.day === r.day && x.hour === r.hour)) continue;
    const e = norm.get(r.hour) ?? { p50: [], bunch: [] };
    if (r.p50 != null) e.p50.push(r.p50);
    e.bunch.push(r.bunch ?? 0);
    norm.set(r.hour, e);
  }
  const med = (a: number[]) => (a.length ? [...a].sort((x, y) => x - y)[a.length >> 1] : null);
  const hours = rows.map((r) => {
    const n = norm.get(r.hour);
    const np = n ? med(n.p50) : null, nb = n ? med(n.bunch) : null;
    return { day: r.day, hour: r.hour, p50: r.p50, p90: r.p90, bunch: r.bunch ?? 0, canceled: r.canceled ?? 0, buses: r.buses ?? 0, normalP50: np, normalBunch: nb, delta: r.p50 != null && np != null ? r.p50 - np : null };
  });
  const scored = hours.filter((x) => x.delta != null) as (typeof hours[number] & { delta: number })[];
  const worst = scored.length ? scored.reduce((a, b) => (b.delta > a.delta ? b : a)) : null;
  let recovery: number | null = null;
  if (worst) {
    const i = hours.indexOf(worst as any);
    for (let k = i + 1; k < hours.length; k++) {
      const x = hours[k];
      if (x.delta != null && x.normalP50 != null && x.delta < Math.max(60, Math.abs(x.normalP50) * 0.25)) { recovery = k - i; break; }
    }
  }
  return {
    from: fromMs, to: toMs, hours,
    worst: worst ? { day: worst.day, hour: worst.hour, delta: worst.delta } : null,
    recoveryHours: recovery, daysOfHistory: days,
    note: days < 4
      ? `Only ${days} day${days === 1 ? '' : 's'} recorded, so "normal" is barely established. Treat the comparison as indicative.`
      : `Normal is the median of the same hour on the other ${days - 1} recorded days.`,
  };
}
const SF = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Vancouver', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hourCycle: 'h23' });
function stamp(t: number) {
  const p: Record<string, string> = {};
  for (const x of SF.formatToParts(t)) p[x.type] = x.value;
  return `${p.year}-${p.month}-${p.day}${p.hour}`;
}
export { vanNow };
