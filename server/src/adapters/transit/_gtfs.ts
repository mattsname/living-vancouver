import { inflateRawSync } from 'node:zlib';
import { csv } from '../../core/adapter.ts';

/** Just enough protobuf for GTFS-realtime: fields by number, each a list of varints, 32/64-bit values or byte slices. */
type Field = number | Buffer;
export function pb(buf: Buffer): Map<number, Field[]> {
  const out = new Map<number, Field[]>(); let i = 0;
  const varint = () => {
    let r = 0, m = 1, b, n = 0, lo = 0;
    do {
      if (i >= buf.length) throw new Error('truncated protobuf'); b = buf[i++];
      r += (b & 127) * m; m *= 128; if (n < 5) lo |= (b & 127) << (7 * n); n++;
    } while (b & 128);
    // A negative int32 or int64 is sign-extended to the full ten groups. Accumulated as a float
    // that rounds to a multiple of 2048, so a delay of -78 s came back as 1.8446744069e19 and
    // no arithmetic could recover the 78. The low 32 bits are exact, and are the number.
    return n < 10 ? r : lo | 0;
  };
  while (i < buf.length) {
    const tag = varint(), no = Math.floor(tag / 8), wt = tag & 7; let v: Field;
    if (wt === 0) v = varint();
    else if (wt === 1) { v = buf.subarray(i, i + 8); i += 8; }
    else if (wt === 2) { const n = varint(); if (i + n > buf.length) throw new Error('truncated protobuf'); v = buf.subarray(i, i + n); i += n; }
    else if (wt === 5) { v = buf.readFloatLE(i); i += 4; }
    else throw new Error('bad protobuf wire type ' + wt);
    (out.get(no) ?? out.set(no, []).get(no)!).push(v);
  }
  return out;
}
const msg = (m: Map<number, Field[]> | undefined, n: number) => { const v = m?.get(n)?.[0]; return Buffer.isBuffer(v) ? pb(v) : undefined; };
const str = (m: Map<number, Field[]> | undefined, n: number) => { const v = m?.get(n)?.[0]; return Buffer.isBuffer(v) ? v.toString('utf8') : undefined; };
const num = (m: Map<number, Field[]> | undefined, n: number) => { const v = m?.get(n)?.[0]; return typeof v === 'number' ? v : undefined; };

export interface RtVehicle { id: string; label?: string; trip?: string; route?: string; lat: number; lon: number; bearing?: number; speed?: number; t?: number; status?: number; stop?: string; occupancy?: number }
/** GTFS-realtime VehiclePositions. */
export function vehiclePositions(buf: Buffer): { t?: number; vehicles: RtVehicle[] } {
  const feed = pb(buf), head = msg(feed, 1), vehicles: RtVehicle[] = [];
  for (const e of feed.get(2) ?? []) {
    if (!Buffer.isBuffer(e)) continue;
    const ent = pb(e), v = msg(ent, 4), pos = msg(v, 2), trip = msg(v, 1), desc = msg(v, 8);
    const lat = num(pos, 1), lon = num(pos, 2); if (lat == null || lon == null || (!lat && !lon)) continue;
    const t = num(v, 5);
    vehicles.push({
      id: str(desc, 1) ?? str(ent, 1) ?? '', label: str(desc, 2), trip: str(trip, 1), route: str(trip, 5), lat, lon, bearing: num(pos, 3), speed: num(pos, 5),
      t: t ? t * 1000 : undefined, status: num(v, 4), stop: str(v, 7), occupancy: num(v, 9),
    });
  }
  const t = num(head, 3);
  return { t: t ? t * 1000 : undefined, vehicles };
}

export interface RtStopTime {
  /** stop_sequence within the trip */
  seq?: number;
  stop?: string;
  /** SCHEDULED 0 · SKIPPED 1 · NO_DATA 2 · UNSCHEDULED 3 */
  rel?: number;
  /** seconds; positive is late */
  arrDelay?: number;
  /** epoch ms */
  arrTime?: number;
  depDelay?: number;
  depTime?: number;
}
export interface RtTrip {
  trip: string;
  route?: string;
  dir?: number;
  /** the service date the trip belongs to, YYYYMMDD */
  date?: string;
  /** HH:MM:SS the trip was booked to start, for frequency-based service */
  startTime?: string;
  vehicle?: string;
  /** SCHEDULED 0 · ADDED 1 · UNSCHEDULED 2 · CANCELED 3 */
  rel?: number;
  /** epoch ms, when the producer last touched this trip */
  t?: number;
  /** trip-level delay in seconds, if the producer publishes one */
  delay?: number;
  /** remaining stops, earliest first */
  stops: RtStopTime[];
}

/** GTFS-realtime TripUpdates. */
export function tripUpdates(buf: Buffer): { t?: number; trips: RtTrip[] } {
  const feed = pb(buf), head = msg(feed, 1), trips: RtTrip[] = [];
  for (const e of feed.get(2) ?? []) {
    if (!Buffer.isBuffer(e)) continue;
    const ent = pb(e), u = msg(ent, 3), trip = msg(u, 1); if (!u || !trip) continue;
    const id = str(trip, 1); if (!id) continue;
    const t = num(u, 4), stops: RtStopTime[] = [];
    for (const s of u.get(2) ?? []) {
      if (!Buffer.isBuffer(s)) continue;
      const st = pb(s), arr = msg(st, 2), dep = msg(st, 3);
      const at = num(arr, 2), dt = num(dep, 2);
      stops.push({
        seq: num(st, 1), stop: str(st, 4), rel: num(st, 5),
        arrDelay: num(arr, 1), arrTime: at ? at * 1000 : undefined,
        depDelay: num(dep, 1), depTime: dt ? dt * 1000 : undefined,
      });
    }
    stops.sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0));
    trips.push({
      trip: id, route: str(trip, 5), dir: num(trip, 6), date: str(trip, 3), startTime: str(trip, 2), rel: num(trip, 4),
      vehicle: str(msg(u, 3), 1), t: t ? t * 1000 : undefined, delay: num(u, 5), stops,
    });
  }
  const ft = num(head, 3);
  return { t: ft ? ft * 1000 : undefined, trips };
}

/** Read selected files from a GTFS zip (central directory, stored or deflated; no zip64). */
export function unzip(buf: Buffer, names: string[]): Record<string, string> {
  const out: Record<string, string> = {};
  let e = buf.length - 22; while (e >= 0 && buf.readUInt32LE(e) !== 0x06054b50) e--;
  if (e < 0) throw new Error('not a zip file');
  let p = buf.readUInt32LE(e + 16); const n = buf.readUInt16LE(e + 10);
  for (let k = 0; k < n && buf.readUInt32LE(p) === 0x02014b50; k++) {
    const method = buf.readUInt16LE(p + 10), size = buf.readUInt32LE(p + 20), nl = buf.readUInt16LE(p + 28), xl = buf.readUInt16LE(p + 30), cl = buf.readUInt16LE(p + 32), off = buf.readUInt32LE(p + 42);
    const name = buf.toString('utf8', p + 46, p + 46 + nl);
    if (names.includes(name)) {
      const data = off + 30 + buf.readUInt16LE(off + 26) + buf.readUInt16LE(off + 28), body = buf.subarray(data, data + size);
      out[name] = (method === 8 ? inflateRawSync(body, { maxOutputLength: 50e6 }) : body).toString('utf8');
    }
    p += 46 + nl + xl + cl;
  }
  return out;
}

export interface GtfsRoute { name: string; color?: string }
export function gtfsRoutes(zip: Buffer): Record<string, GtfsRoute> {
  const f = unzip(zip, ['routes.txt']), out: Record<string, GtfsRoute> = {};
  for (const r of csv(f['routes.txt'] ?? '')) out[r.route_id] = { name: r.route_long_name || r.route_short_name, color: /^[0-9a-f]{6}$/i.test(r.route_color) ? '#' + r.route_color : undefined };
  return out;
}
