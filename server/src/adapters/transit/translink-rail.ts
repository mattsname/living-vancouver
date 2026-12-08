import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { defineAdapter } from '../../core/adapter.ts';
import { inBounds, type Entity, type EntityKind } from '../../../../shared/model.ts';

/** data/rail-schedule.json, written by tools/bake/rail_schedule.py out of the static GTFS. */
interface Doc {
  routes: Record<string, { name: string; color: string; type: EntityKind }>;
  shapes: Record<string, { d: number[]; la: number[]; lo: number[] }>;
  services: Record<string, { days: number[]; from: string; to: string; add: string[]; rm: string[] }>;
  trips: { i: string; r: string; s: string; v: string; d: number; h: string; t: [number, number][] }[];
}

let doc: Doc | null | undefined;
function load(): Doc | null {
  if (doc !== undefined) return doc;
  try { doc = JSON.parse(readFileSync(join(process.cwd(), 'data/rail-schedule.json'), 'utf8')) as Doc; }
  catch { doc = null; }
  return doc;
}

/** Local date as YYYYMMDD, weekday Monday=0, and seconds since local midnight. */
function vanNow(now: number) {
  const f = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Vancouver', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', weekday: 'short',
  });
  const p: Record<string, string> = {};
  for (const x of f.formatToParts(now)) p[x.type] = x.value;
  const dow = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(p.weekday);
  return { ymd: `${p.year}${p.month}${p.day}`, dow, sec: +p.hour * 3600 + +p.minute * 60 + +p.second };
}
const shift = (ymd: string, days: number) => {
  const d = new Date(`${ymd.slice(0, 4)}-${ymd.slice(4, 6)}-${ymd.slice(6)}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10).replace(/-/g, '');
};

function runs(s: Doc['services'][string] | undefined, ymd: string, dow: number) {
  if (!s) return false;
  if (s.rm.includes(ymd)) return false;
  if (s.add.includes(ymd)) return true;
  return s.from <= ymd && ymd <= s.to && s.days[dow] === 1;
}

/** Where along the shape, in the feed's own distance units, and which way it is pointing. */
function at(sh: Doc['shapes'][string], dist: number) {
  const d = sh.d; let lo = 0, hi = d.length - 1;
  if (dist <= d[0]) hi = 1; else if (dist >= d[hi]) lo = hi - 1;
  else { while (hi - lo > 1) { const m = (lo + hi) >> 1; if (d[m] <= dist) lo = m; else hi = m; } }
  const span = d[hi] - d[lo], f = span > 0 ? Math.min(1, Math.max(0, (dist - d[lo]) / span)) : 0;
  const lat = sh.la[lo] + (sh.la[hi] - sh.la[lo]) * f, lon = sh.lo[lo] + (sh.lo[hi] - sh.lo[lo]) * f;
  const dy = sh.la[hi] - sh.la[lo], dx = (sh.lo[hi] - sh.lo[lo]) * Math.cos((lat * Math.PI) / 180);
  return { lat, lon, heading: (Math.atan2(dx, dy) * 180) / Math.PI };
}

/**
 * SkyTrain, the SeaBus and West Coast Express, run from the published timetable.
 *
 * TransLink reports no position for any of them: zero vehicles and zero trip updates against
 * all five route ids, in both realtime feeds. The trains are driverless. So these are where
 * the timetable says they should be, interpolated between the stops a trip is booked to call
 * at, and they say `scheduled` rather than `observed` because that is what they are. On a line
 * running every two to five minutes it is rarely far wrong; when a train is held, it will be.
 */
export default defineAdapter({
  id: 'translink-rail',
  intervalMs: 10e3,
  staleAfterMs: 120e3,
  async poll(ctx) {
    const d = load();
    if (!d) throw new Error('data/rail-schedule.json is missing; run tools/bake/rail_schedule.py');
    const now = Date.now(), v = vanNow(now), out: Entity[] = [];
    // a trip that began before midnight is still yesterday's service, at 24:00 and beyond
    const days: [string, number, number][] = [
      [v.ymd, v.dow, v.sec],
      [shift(v.ymd, -1), (v.dow + 6) % 7, v.sec + 86400],
    ];
    const ok = new Map<string, boolean>();
    for (const t of d.trips) {
      const sh = d.shapes[t.s]; if (!sh) continue;
      for (const [ymd, dow, sec] of days) {
        if (sec < t.t[0][0] || sec > t.t[t.t.length - 1][0]) continue;
        const k = t.v + ymd;
        if (!ok.has(k)) ok.set(k, runs(d.services[t.v], ymd, dow));
        if (!ok.get(k)) continue;
        let i = 0; while (i < t.t.length - 2 && t.t[i + 1][0] <= sec) i++;
        const [t0, d0] = t.t[i], [t1, d1] = t.t[i + 1];
        const f = t1 > t0 ? (sec - t0) / (t1 - t0) : 0;
        const p = at(sh, d0 + (d1 - d0) * f);
        if (!inBounds(p.lat, p.lon)) break;
        const r = d.routes[t.r];
        out.push({
          id: 'translink-rail:' + t.i, kind: r?.type ?? 'subway', source: 'translink-rail', basis: 'scheduled',
          label: r?.name ?? 'SkyTrain', lat: p.lat, lon: p.lon, heading: p.heading, t: now, expires: now + 60e3,
          props: { route: t.r, color: r?.color, to: t.h || undefined, dir: t.d, trip: t.i },
        });
        break;
      }
    }
    ctx.setEntities(out);
  },
});
