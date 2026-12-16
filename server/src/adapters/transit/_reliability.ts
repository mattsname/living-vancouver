/**
 * What the TransLink trip-update feed knows about how late each bus is, and where two buses on
 * one route are closing on each other.
 *
 * The feed gives, per trip, a predicted arrival and departure at every remaining stop with the
 * deviation from the timetable in seconds. Everything here is derived from that; nothing is
 * modelled. Two numbers come out of it:
 *
 *   lateness   the deviation at the stop the bus is working toward. Positive is behind. A
 *              deviation at a stop whose predicted time has already passed is a report of
 *              something that happened (`observed`); one still in the future is TransLink's
 *              own forecast (`estimated`), and is labelled that way everywhere it is shown.
 *
 *   headway    for a pair of trips on the same route and direction, the gap between their
 *              predicted arrivals at the first stop they both still have ahead of them,
 *              against the gap the timetable asks for. Buses bunch when that ratio collapses,
 *              and the rate at which it is collapsing says whether they will have met in a
 *              quarter of an hour.
 */
import type { RtStopTime, RtTrip } from './_gtfs.ts';

export interface TripState {
  trip: string;
  route?: string;
  dir?: number;
  vehicle?: string;
  date?: string;
  /** seconds of deviation at `refStop`; positive is late. null when the feed says NO_DATA. */
  delay: number | null;
  refStop?: string;
  refSeq?: number;
  /** predicted epoch ms at `refStop` */
  refTime?: number;
  basis: 'observed' | 'estimated';
  canceled: boolean;
  /** when we read it */
  t: number;
  /** remaining stops, as published */
  stops: RtStopTime[];
  /** recent (t, delay) pairs, oldest first, for the trend */
  history: [number, number][];
}

export interface BunchFlag {
  route: string;
  dir: number;
  /** the stop both trips still have ahead of them */
  stop: string;
  /** the trip in front, then the one catching it */
  lead: string;
  follow: string;
  leadVehicle?: string;
  followVehicle?: string;
  /** seconds between their predicted arrivals at `stop` right now */
  headway: number;
  /** seconds the timetable puts between them there */
  scheduled: number;
  /** seconds per second the gap is closing; positive means closing */
  closing: number;
  /** the gap in 15 minutes if it keeps closing at this rate */
  projected: number;
  /** when the pair reaches `stop` (epoch ms, the earlier of the two) */
  eta: number;
  /** `now` they are already within a third of the booked gap; `likely` they will be */
  state: 'now' | 'likely';
}

/** Live trip state by trip_id, and the trip each vehicle is working. */
export const trips = new Map<string, TripState>();
export const tripOfVehicle = new Map<string, string>();
/** Current bunching flags, worst first. */
export let bunching: BunchFlag[] = [];
/** When the trip-update feed was last read, and what it said about itself. */
export const feed = { t: 0, read: 0, trips: 0, canceled: 0 };

const HISTORY = 12;          // about six minutes of 30 s polls
const KEEP_MS = 30 * 60e3;   // forget a trip half an hour after its last update
const HORIZON_MS = 15 * 60e3;

/** The stop a trip's lateness should be quoted at: the next one it is predicted to reach. */
function reference(stops: RtStopTime[], now: number): RtStopTime | undefined {
  // stop_sequence is not always monotonic in this feed -- trip 15440379 published seq 1 with a
  // predicted time later than seq 9 -- so order the candidates by the clock, not the sequence.
  const usable = stops.filter((s) => s.rel !== 1 && s.rel !== 2 && (s.arrDelay != null || s.depDelay != null));
  const timed = usable.filter((s) => s.arrTime || s.depTime).sort((a, b) => (a.arrTime ?? a.depTime!) - (b.arrTime ?? b.depTime!));
  return timed.find((s) => (s.arrTime ?? s.depTime!) >= now) ?? timed[timed.length - 1] ?? usable[0];
}
const delayOf = (s: RtStopTime | undefined) => (s ? s.arrDelay ?? s.depDelay ?? null : null);
const timeOf = (s: RtStopTime | undefined) => (s ? s.arrTime ?? s.depTime : undefined);

/** Fold one read of the feed into the live state. */
export function ingest(d: { t?: number; trips: RtTrip[] }, now = Date.now()) {
  feed.t = d.t ?? now; feed.read = now; feed.trips = d.trips.length; feed.canceled = 0;
  for (const u of d.trips) {
    const canceled = u.rel === 3;
    if (canceled) feed.canceled++;
    const ref = canceled ? undefined : reference(u.stops, now);
    const delay = u.delay ?? delayOf(ref);
    const prev = trips.get(u.trip);
    const refTime = timeOf(ref);
    const s: TripState = {
      trip: u.trip, route: u.route, dir: u.dir, vehicle: u.vehicle, date: u.date,
      delay: delay ?? null, refStop: ref?.stop, refSeq: ref?.seq, refTime,
      basis: refTime != null && refTime <= now ? 'observed' : 'estimated',
      canceled, t: u.t ?? d.t ?? now, stops: u.stops, history: prev?.history ?? [],
    };
    if (delay != null && (!s.history.length || s.history[s.history.length - 1][0] !== s.t)) {
      s.history.push([s.t, delay]);
      if (s.history.length > HISTORY) s.history.shift();
    }
    trips.set(u.trip, s);
    if (u.vehicle) tripOfVehicle.set(u.vehicle, u.trip);
  }
  for (const [id, s] of trips) if (now - s.t > KEEP_MS) { trips.delete(id); if (s.vehicle && tripOfVehicle.get(s.vehicle) === id) tripOfVehicle.delete(s.vehicle); }
  bunching = assess(now);
}

/** Seconds per second at which a trip's lateness is growing, over the samples we have. */
function trend(h: [number, number][]): number {
  if (h.length < 3) return 0;
  const n = h.length, t0 = h[0][0];
  let sx = 0, sy = 0, sxx = 0, sxy = 0;
  for (const [t, d] of h) { const x = (t - t0) / 1000; sx += x; sy += d; sxx += x * x; sxy += x * d; }
  const den = n * sxx - sx * sx;
  return den ? (n * sxy - sx * sy) / den : 0;
}

/** Pairs of trips closing on each other, from the stops they both still have ahead. */
export function assess(now = Date.now()): BunchFlag[] {
  const byRoute = new Map<string, TripState[]>();
  for (const s of trips.values()) {
    if (s.canceled || s.route == null || s.dir == null || now - s.t > 5 * 60e3) continue;
    const k = s.route + '/' + s.dir;
    (byRoute.get(k) ?? byRoute.set(k, []).get(k)!).push(s);
  }
  const out: BunchFlag[] = [];
  for (const list of byRoute.values()) {
    if (list.length < 2) continue;
    // index each trip's upcoming stops once, so a route with a dozen buses stays cheap
    const idx = list.map((s) => {
      const m = new Map<string, { at: number; sched: number }>();
      for (const st of s.stops) {
        const at = timeOf(st), d = delayOf(st);
        if (st.stop && at != null && at >= now && d != null && !m.has(st.stop)) m.set(st.stop, { at, sched: at - d * 1000 });
      }
      return m;
    });
    for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) {
      const a = idx[i], b = idx[j];
      // the first stop they both still have ahead, which is where the gap between them is real
      let stop = '', at = Infinity, ha = 0, hs = 0;
      for (const [id, x] of a) { const y = b.get(id); if (!y) continue; const e = Math.min(x.at, y.at); if (e < at) { at = e; stop = id; ha = Math.abs(x.at - y.at) / 1000; hs = Math.abs(x.sched - y.sched) / 1000; } }
      // a pair sharing no stop is not a pair: different patterns of the same route number
      if (!stop || !Number.isFinite(at) || hs < 90) continue;
      const lead = (a.get(stop)!.at <= b.get(stop)!.at ? list[i] : list[j]), follow = lead === list[i] ? list[j] : list[i];
      // the gap closes when the bus in front falls further behind than the one behind it
      const closing = trend(lead.history) - trend(follow.history);
      const projected = Math.max(0, ha - closing * Math.min(HORIZON_MS, Math.max(0, at - now)) / 1000);
      const ratio = ha / hs, proj = projected / hs;
      // The ratio alone calls a ten-minute gap on a forty-minute headway "bunched", which is
      // not what a rider means. A bus is bunched when it is both out of place and close: the
      // gap has to be under six minutes as well as under a third of the booked one.
      const state: 'now' | 'likely' | null = ratio <= 0.34 && ha <= 360 ? 'now' : proj <= 0.34 && projected <= 360 && closing > 0.02 ? 'likely' : null;
      if (!state) continue;
      out.push({
        route: lead.route!, dir: lead.dir!, stop, lead: lead.trip, follow: follow.trip,
        leadVehicle: lead.vehicle, followVehicle: follow.vehicle,
        headway: Math.round(ha), scheduled: Math.round(hs), closing: +closing.toFixed(3),
        projected: Math.round(projected), eta: at, state,
      });
    }
  }
  return out.sort((x, y) => (x.state === y.state ? x.headway / x.scheduled - y.headway / y.scheduled : x.state === 'now' ? -1 : 1)).slice(0, 80);
}

/** The flag, if any, that a given vehicle is part of. */
export function flagForVehicle(vehicle: string): BunchFlag | undefined {
  return bunching.find((b) => b.leadVehicle === vehicle || b.followVehicle === vehicle);
}

/** What `translink-vehicles` hangs on a bus so the interface can colour and explain it. */
export function propsForTrip(tripId: string | undefined, vehicle: string | undefined, now = Date.now()) {
  const s = (tripId && trips.get(tripId)) || (vehicle ? trips.get(tripOfVehicle.get(vehicle) ?? '') : undefined);
  if (!s) return {};
  const flag = vehicle ? flagForVehicle(vehicle) : undefined;
  return {
    delay: s.delay ?? undefined,
    delayBasis: s.delay == null ? undefined : s.basis,
    delayStop: s.refStop,
    delayAge: Math.max(0, Math.round((now - s.t) / 1000)),
    canceled: s.canceled || undefined,
    bunching: flag ? (flag.state === 'now' ? 'now' : 'likely') : undefined,
    bunchingWith: flag ? (flag.leadVehicle === vehicle ? flag.followVehicle : flag.leadVehicle) : undefined,
    headway: flag ? flag.headway : undefined,
    headwayScheduled: flag ? flag.scheduled : undefined,
  };
}
