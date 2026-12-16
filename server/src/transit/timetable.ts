/**
 * The baked timetable in memory, and the connection list a scan algorithm walks.
 *
 * data/timetable.bin.gz is a JSON header followed by four Int32 columns of 1.85 M stop calls.
 * Decoded it is about 35 MB and is read once. From it, for a given date, this builds the list
 * of connections -- every "this vehicle leaves stop A at t and reaches stop B at t'" -- sorted
 * by departure, which is all the Connection Scan Algorithm needs.
 *
 * Three service days go into one list, with times measured from today's midnight: yesterday's
 * trips that are still running after it, all of today, and the first hours of tomorrow. GTFS
 * times run past 86400 for exactly this reason, and a journey planned at eleven at night has to
 * be able to end at one in the morning.
 */
import { gunzipSync } from 'node:zlib';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

interface Header {
  stops: { id: string[]; name: string[]; code: string[]; lat: number[]; lon: number[] };
  routes: { id: string[]; short: string[]; name: string[]; type: number[]; color: string[] };
  trips: { id: string[]; route: number[]; service: number[]; dir: number[]; headsign: string[]; shape: string[]; span: [number, number][] };
  services: { id: string; days: number[]; from: string; to: string; add: string[]; rm: string[] }[];
  transfers: [number, number, number][];
  n: number;
  feed: { baked: string; skipped: number };
}

export interface Timetable {
  h: Header;
  stopIx: Map<string, number>;
  tripIx: Map<string, number>;
  /** footpaths out of each stop: [toStop, seconds] */
  foot: Map<number, [number, number][]>;
  st: { trip: Int32Array; stop: Int32Array; arr: Int32Array; dep: Int32Array };
}

let tt: Timetable | null | undefined;
export function timetable(dir = 'data'): Timetable | null {
  if (tt !== undefined) return tt;
  try {
    const raw = gunzipSync(readFileSync(join(process.cwd(), dir, 'timetable.bin.gz')));
    if (raw.subarray(0, 5).toString() !== 'LVTT1') throw new Error('not a timetable');
    const hl = raw.readUInt32LE(5), h = JSON.parse(raw.subarray(9, 9 + hl).toString()) as Header;
    let p = 9 + hl;
    const col = () => { const a = new Int32Array(h.n); Buffer.from(raw.buffer, raw.byteOffset + p, h.n * 4).copy(Buffer.from(a.buffer)); p += h.n * 4; return a; };
    const st = { trip: col(), stop: col(), arr: col(), dep: col() };
    const foot = new Map<number, [number, number][]>();
    for (const [a, b, t] of h.transfers) (foot.get(a) ?? foot.set(a, []).get(a)!).push([b, t]);
    tt = {
      h, st, foot,
      stopIx: new Map(h.stops.id.map((v, i) => [v, i])),
      tripIx: new Map(h.trips.id.map((v, i) => [v, i])),
    };
    console.log(`timetable: ${h.stops.id.length} stops, ${h.trips.id.length} trips, ${h.n} calls, baked ${h.feed.baked}`);
  } catch (e) {
    tt = null;
    console.warn('timetable unavailable; run tools/bake/timetable.py:', String(e).slice(0, 140));
  }
  return tt;
}

/** Local date as YYYYMMDD, weekday Monday=0, and seconds since local midnight. */
export function vanNow(now: number) {
  const f = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Vancouver', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', weekday: 'short',
  });
  const p: Record<string, string> = {};
  for (const x of f.formatToParts(now)) p[x.type] = x.value;
  return { ymd: `${p.year}${p.month}${p.day}`, dow: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(p.weekday), sec: +p.hour * 3600 + +p.minute * 60 + +p.second };
}
export const shiftYmd = (ymd: string, days: number) => {
  const d = new Date(`${ymd.slice(0, 4)}-${ymd.slice(4, 6)}-${ymd.slice(6)}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10).replace(/-/g, '');
};
function serviceRuns(s: Header['services'][number], ymd: string, dow: number) {
  if (s.rm.includes(ymd)) return false;
  if (s.add.includes(ymd)) return true;
  return !!s.from && s.from <= ymd && ymd <= s.to && s.days[dow] === 1;
}

/** Connections for one scan, as parallel arrays sorted by departure from today's midnight. */
export interface Connections {
  ymd: string;
  dep: Int32Array; arr: Int32Array; from: Int32Array; to: Int32Array; trip: Int32Array;
  /** index of the first call of this connection within the trip's span, for rebuilding legs */
  seq: Int32Array;
  n: number;
}

let cache: Connections | null = null;
/**
 * Build (and cache for the service day) the connection list. About 760,000 connections on a
 * weekday, 18 MB of typed arrays, a second to build and good until midnight.
 */
export function connections(now: number, dir = 'data'): Connections | null {
  const t = timetable(dir); if (!t) return null;
  const v = vanNow(now);
  if (cache && cache.ymd === v.ymd) return cache;
  const { h, st } = t;
  // [service date, weekday, offset in seconds from today's midnight, keep window]
  const days: [string, number, number, number, number][] = [
    [shiftYmd(v.ymd, -1), (v.dow + 6) % 7, -86400, 86400, 1e9],   // only what runs past midnight
    [v.ymd, v.dow, 0, 0, 1e9],
    [shiftYmd(v.ymd, 1), (v.dow + 1) % 7, 86400, 0, 7 * 3600],    // the small hours of tomorrow
  ];
  const active: number[][] = days.map(([ymd, dow]) => {
    const ok = h.services.map((s) => serviceRuns(s, ymd, dow));
    const out: number[] = [];
    for (let i = 0; i < h.trips.service.length; i++) if (ok[h.trips.service[i]]) out.push(i);
    return out;
  });

  let n = 0;
  for (let d = 0; d < days.length; d++) for (const ti of active[d]) n += Math.max(0, h.trips.span[ti][1] - 1);
  const dep = new Int32Array(n), arr = new Int32Array(n), from = new Int32Array(n), to = new Int32Array(n), trip = new Int32Array(n), seq = new Int32Array(n);
  let k = 0;
  for (let d = 0; d < days.length; d++) {
    const [, , off, lo, hi] = days[d];
    for (const ti of active[d]) {
      const [s0, len] = h.trips.span[ti];
      for (let i = 0; i < len - 1; i++) {
        const a = s0 + i, b = a + 1, dt = st.dep[a], at = st.arr[b];
        if (at < dt || dt < lo || dt > hi) continue;
        dep[k] = dt + off; arr[k] = at + off; from[k] = st.stop[a]; to[k] = st.stop[b]; trip[k] = ti; seq[k] = i; k++;
      }
    }
  }
  // one sort of an index, then gather: sorting six arrays in step any other way is slower
  const idx = new Int32Array(k);
  for (let i = 0; i < k; i++) idx[i] = i;
  const order = Array.from(idx.subarray(0, k)).sort((a, b) => dep[a] - dep[b]);
  const g = (src: Int32Array) => { const o = new Int32Array(k); for (let i = 0; i < k; i++) o[i] = src[order[i]]; return o; };
  cache = { ymd: v.ymd, dep: g(dep), arr: g(arr), from: g(from), to: g(to), trip: g(trip), seq: g(seq), n: k };
  console.log(`timetable: ${k} connections for ${v.ymd} (+ ${active[0].length} from the night before, ${active[2].length} from tomorrow)`);
  return cache;
}

/** Stops within `radius` metres of a point, nearest first, with a walking time. */
export function stopsNear(lat: number, lon: number, radius = 800, limit = 40, dir = 'data') {
  const t = timetable(dir); if (!t) return [];
  const { lat: la, lon: lo } = t.h.stops, mlat = 111195, mlon = 111195 * Math.cos((lat * Math.PI) / 180);
  const out: { stop: number; d: number; walk: number }[] = [];
  for (let i = 0; i < la.length; i++) {
    const dx = (lo[i] - lon) * mlon, dy = (la[i] - lat) * mlat;
    if (Math.abs(dx) > radius || Math.abs(dy) > radius) continue;
    const d = Math.hypot(dx, dy);
    // 1.25 m/s with a 1.35 detour factor: streets are not straight lines
    if (d <= radius) out.push({ stop: i, d, walk: Math.round((d * 1.35) / 1.25) });
  }
  return out.sort((a, b) => a.d - b.d).slice(0, limit);
}

export const stopName = (t: Timetable, i: number) => t.h.stops.name[i];
export const stopPos = (t: Timetable, i: number) => ({ lat: t.h.stops.lat[i], lon: t.h.stops.lon[i] });
