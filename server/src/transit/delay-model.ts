/**
 * How late a service is likely to be, and therefore whether a journey holds together.
 *
 * There are two models here and the interface always says which one answered.
 *
 *   placeholder   a flat guess per mode, written down below. It is not measured, it is not
 *                 Vancouver, and it is labelled "no history yet" everywhere it is used. It
 *                 exists so the planner can be built and read before the recorder has run.
 *
 *   measured      the same numbers from roll_route in the transit log: the median and 90th
 *                 percentile deviation for that route, in that hour of the day, over however
 *                 many days have been recorded. It takes over automatically, per route and per
 *                 hour, the moment there are enough samples -- there is nothing to switch on.
 *
 * MIN_SAMPLES is the line between them. Thirty predictions for one route in one hour is about
 * a day and a half of a frequent route, or a fortnight of an hourly one; below that the
 * percentiles jump around enough to be worse than the flat guess.
 */
import type { TransitLog } from '../record/log.ts';

const MIN_SAMPLES = 30;

/** Flat, honest, and wrong in detail: what a mode does when nothing has been measured. */
const PLACEHOLDER: Record<string, { p50: number; p90: number }> = {
  // seconds behind schedule. SkyTrain is driverless and runs to headway rather than timetable,
  // so it is treated as near-exact; a bus in traffic is not.
  bus: { p50: 60, p90: 360 },
  shuttle: { p50: 60, p90: 360 },
  subway: { p50: 0, p90: 90 },
  lightrail: { p50: 0, p90: 90 },
  commuter: { p50: 30, p90: 240 },
  ferry: { p50: 0, p90: 300 },
  walk: { p50: 0, p90: 0 },
};

export interface Lateness {
  p50: number;
  p90: number;
  /** where the numbers came from */
  source: 'measured' | 'placeholder';
  /** predictions behind a measured answer */
  samples: number;
  /** days of history the log holds */
  days: number;
  note: string;
}

let log: TransitLog | null = null;
/** Hand the model the recorder's log so it can start measuring. Safe to call with null. */
export function useLog(l: TransitLog | null) { log = l; }

const memo = new Map<string, { at: number; v: Lateness }>();

/** What this route does at this hour. `kind` is the fallback when there is no history. */
export function lateness(route: string | undefined, kind = 'bus', hour?: number): Lateness {
  const h = hour ?? new Date().getHours();
  const key = `${route ?? kind}|${h}`;
  const hit = memo.get(key);
  if (hit && Date.now() - hit.at < 10 * 60e3) return hit.v;
  const v = compute(route, kind, h);
  memo.set(key, { at: Date.now(), v });
  if (memo.size > 4000) memo.clear();
  return v;
}

function compute(route: string | undefined, kind: string, hour: number): Lateness {
  const base = PLACEHOLDER[kind] ?? PLACEHOLDER.bus;
  if (log && route) {
    try {
      const r = log.db.prepare(`select sum(n) n, avg(p50) p50, max(p90) p90, count(distinct day) d
                                from roll_route where route = ? and hour = ?`).get(route, hour) as any;
      if (r && r.n >= MIN_SAMPLES && r.p50 != null) {
        return {
          p50: Math.round(r.p50), p90: Math.round(r.p90 ?? r.p50 * 3), source: 'measured',
          samples: r.n, days: r.d ?? 0,
          note: `measured from ${r.n.toLocaleString()} predictions on this route at this hour over ${r.d} day${r.d === 1 ? '' : 's'}`,
        };
      }
      const any = log.db.prepare('select count(distinct day) d, sum(n) n from roll_route').get() as any;
      return { ...base, source: 'placeholder', samples: any?.n ?? 0, days: any?.d ?? 0, note: placeholderNote(any?.d ?? 0) };
    } catch { /* the log may not exist; fall through */ }
  }
  return { ...base, source: 'placeholder', samples: 0, days: 0, note: placeholderNote(0) };
}
const placeholderNote = (days: number) =>
  days > 0
    ? `a flat guess by mode, not measured: ${days} day${days === 1 ? '' : 's'} recorded so far, and this route and hour has fewer than ${MIN_SAMPLES} predictions in it`
    : 'a flat guess by mode, not measured: nothing has been recorded yet';

/**
 * Chance a journey arrives by its planned time.
 *
 * A journey fails where its slack runs out. At every change, the buffer is the booked gap
 * between arriving and departing; the connection holds if the feeding vehicle's lateness, minus
 * the lateness of the one being caught, stays inside it. Treating each deviation as roughly
 * normal with the measured median as its centre and (p90 - p50) / 1.28 as its spread gives a
 * probability per change, and the last leg's arrival gives one more.
 *
 * Where a vehicle is already running and its deviation is known, that number is used in place
 * of the distribution's centre: a bus that is six minutes down now will not be on time at your
 * stop, whatever it usually does.
 */
export interface Chance {
  /** 0..1 chance of arriving no later than `by` */
  p: number;
  /** per change, the buffer and the chance it holds */
  links: { at: string; bufferS: number; p: number; from: string; to: string }[];
  source: 'measured' | 'placeholder' | 'mixed';
  note: string;
  /** seconds of slack in the tightest change */
  tightestS: number | null;
  /** seconds past the planned arrival that nine journeys in ten beat */
  p90ArriveS: number;
}

interface PlanLeg { mode: string; dep: number; arr: number; route?: string; kind?: string; delay?: number; to: { name: string }; from: { name: string }; routeShort?: string }

export function chance(legs: PlanLeg[], by?: number): Chance {
  const links: Chance['links'] = [];
  const sources = new Set<string>();
  let p = 1, tightest: number | null = null;
  const transit = legs.filter((l) => l.mode === 'transit');

  for (let i = 0; i < transit.length; i++) {
    const a = transit[i], b = transit[i + 1];
    const la = lateness(a.route, a.kind ?? 'bus', new Date(a.dep).getHours());
    sources.add(la.source);
    // what we know now beats what the route usually does
    const centreA = typeof a.delay === 'number' ? a.delay : la.p50;
    const sdA = Math.max(30, (la.p90 - la.p50) / 1.2816);
    if (b) {
      const lb = lateness(b.route, b.kind ?? 'bus', new Date(b.dep).getHours());
      sources.add(lb.source);
      const centreB = typeof b.delay === 'number' ? b.delay : lb.p50;
      const sdB = Math.max(30, (lb.p90 - lb.p50) / 1.2816);
      // the walk between them is already in the booked gap; what is left is the buffer
      const buffer = Math.round((b.dep - a.arr) / 1000) - walkBetween(legs, a, b);
      const mu = centreA - centreB, sd = Math.hypot(sdA, sdB);
      const q = phi((buffer - mu) / sd);
      links.push({ at: a.to.name, bufferS: buffer, p: +q.toFixed(3), from: a.routeShort ?? a.route ?? '', to: b.routeShort ?? b.route ?? '' });
      if (tightest == null || buffer < tightest) tightest = buffer;
      p *= q;
    } else if (by) {
      const slack = Math.round((by - a.arr) / 1000);
      p *= phi((slack - centreA) / sdA);
    }
  }
  const src = sources.size === 0 ? 'placeholder' : sources.size > 1 ? 'mixed' : ([...sources][0] as 'measured' | 'placeholder');
  const sample = lateness(transit[0]?.route, transit[0]?.kind ?? 'bus', new Date(legs[0]?.dep ?? Date.now()).getHours());
  // "you are there by" is a more useful answer than a bare probability: the last leg's 90th
  // percentile, plus a wait for the next service wherever a change is better than even to fail
  const last = transit[transit.length - 1];
  let p90 = 0;
  if (last) {
    const l = lateness(last.route, last.kind ?? 'bus', new Date(last.dep).getHours());
    p90 = Math.max(0, typeof last.delay === 'number' ? Math.max(last.delay, l.p90) : l.p90);
    for (const k of links) if (k.p < 0.5) p90 += 900;   // a missed change costs the next headway
  }
  return {
    p: +Math.max(0, Math.min(1, p)).toFixed(3), links, source: src,
    tightestS: tightest, p90ArriveS: Math.round(p90),
    note: src === 'measured' ? sample.note
      : src === 'mixed' ? 'part measured from the recorded history, part a flat guess by mode where there is not enough of it yet'
        : sample.note,
  };
}

/** Walking time already inside a booked change, so it is not counted twice as buffer. */
function walkBetween(legs: PlanLeg[], a: PlanLeg, b: PlanLeg) {
  const i = legs.indexOf(a as any), j = legs.indexOf(b as any);
  let s = 0;
  for (let k = i + 1; k < j; k++) if (legs[k].mode === 'walk') s += Math.round((legs[k].arr - legs[k].dep) / 1000);
  return s;
}

/** Standard normal CDF, Abramowitz and Stegun 26.2.17. */
function phi(z: number) {
  const s = z < 0 ? -1 : 1, x = Math.abs(z) / Math.SQRT2;
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return 0.5 * (1 + s * y);
}
