/**
 * BC Ferries routes and sailing times, read from data/bc-ferries.json.
 *
 * Everything here is `scheduled`. A ship's position is observed and comes from AIS; which
 * sailing she is working is not published anywhere this project can read, so the next departure
 * is the one the timetable gives for the route she usually runs, and the interface says so.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

interface Doc {
  routes: Record<string, { name: string; url: string; short: string }>;
  shapes: Record<string, number[][]>;
  trips: { i: string; r: string; s: string; v: string; d: number; h: string; t: [string, number][] }[];
  services: Record<string, { days: number[]; from: string; to: string; add: string[]; rm: string[] }>;
  stops: Record<string, { name: string; lat: number; lon: number; x: number; z: number; inFrame: boolean }>;
  feed: { publisher: string; version: string; license: string; start: string; end: string; source: string; baked: string };
}

let doc: Doc | null | undefined;
export function ferries(dir = 'data'): Doc | null {
  if (doc !== undefined) return doc;
  try {
    doc = JSON.parse(readFileSync(join(process.cwd(), dir, 'bc-ferries.json'), 'utf8')) as Doc;
    console.log(`BC Ferries: ${Object.keys(doc.routes).length} routes, ${doc.trips.length} sailings, feed ${doc.feed.version}${doc.feed.license ? '' : ' (no licence stated)'}`);
  } catch (e) {
    doc = null;
    console.warn('BC Ferries schedule unavailable; run tools/bake/bc_ferries.py:', String(e).slice(0, 120));
  }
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
  return { ymd: `${p.year}${p.month}${p.day}`, dow: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(p.weekday), sec: +p.hour * 3600 + +p.minute * 60 + +p.second };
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

export interface Sailing { from: string; to: string; depart: number; headsign: string; dir: number; trip: string; minutes: number; crossing: number | null }

/**
 * The next sailings on one route from the terminals inside the frame. A trip that began
 * yesterday is still yesterday's service past midnight, so both days are tried.
 */
export function nextSailings(routeId: string, now = Date.now(), limit = 6, dir = 'data'): Sailing[] {
  const d = ferries(dir); if (!d) return [];
  const v = vanNow(now), out: Sailing[] = [];
  const days: [string, number, number][] = [[v.ymd, v.dow, v.sec], [shift(v.ymd, 1), (v.dow + 1) % 7, v.sec - 86400]];
  const ok = new Map<string, boolean>();
  for (const [ymd, dow, sec] of days) {
    for (const t of d.trips) {
      if (t.r !== routeId) continue;
      const k = t.v + ymd;
      if (!ok.has(k)) ok.set(k, runs(d.services[t.v], ymd, dow));
      if (!ok.get(k)) continue;
      // the first in-frame terminal this sailing leaves from, and where it is going
      const i = t.t.findIndex(([s]) => d.stops[s]?.inFrame);
      if (i < 0 || i === t.t.length - 1) continue;
      const [fromId, dep] = t.t[i], [toId, arr] = t.t[t.t.length - 1];
      if (dep < sec) continue;
      out.push({
        from: d.stops[fromId]?.name ?? fromId, to: d.stops[toId]?.name ?? toId,
        depart: now + (dep - sec) * 1000, headsign: t.h, dir: t.d, trip: t.i,
        minutes: Math.round((dep - sec) / 60), crossing: arr > dep ? Math.round((arr - dep) / 60) : null,
      });
    }
    if (out.length >= limit) break;
  }
  return out.sort((a, b) => a.depart - b.depart).slice(0, limit);
}

export interface FerryRoute {
  route: string; name: string; url: string;
  lines: number[][];
  terminals: { id: string; name: string; x: number; z: number; y: number; inFrame: boolean }[];
  sailings: Sailing[];
  feed: Doc['feed'];
}

/** The line and the timetable for one route, in the shape the route overlay already draws. */
export function ferryRoute(routeId: string, now = Date.now(), dir = 'data'): FerryRoute | null {
  const d = ferries(dir); if (!d) return null;
  const r = d.routes[routeId]; if (!r) return null;
  // the shapes this route's sailings use, longest first; one line each way is enough to read
  const ids = new Set(d.trips.filter((t) => t.r === routeId && t.s).map((t) => t.s));
  const lines = [...ids].flatMap((i) => d.shapes[i] ?? []).sort((a, b) => b.length - a.length).slice(0, 4);
  const stops = new Set(d.trips.filter((t) => t.r === routeId).flatMap((t) => t.t.map(([s]) => s)));
  return {
    route: routeId, name: r.name, url: r.url, lines,
    terminals: [...stops].filter((s) => d.stops[s]).map((s) => ({ id: s, name: d.stops[s].name, x: d.stops[s].x, z: d.stops[s].z, y: 0, inFrame: d.stops[s].inFrame })),
    sailings: nextSailings(routeId, now, 6, dir),
    feed: d.feed,
  };
}
