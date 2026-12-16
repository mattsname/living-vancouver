/**
 * The baked per-shape geometry, read once and answered from memory.
 *
 * `tools/bake/trip_shapes.py` writes data/trip-shapes.json.gz: 1,066 draped shapes, the stops
 * each of them calls at, and the trip_id -> shape_id map for all 63,000 trips. About 3.5 MB
 * gzipped, 25 MB as live objects, which is why the browser is never sent the whole thing -- it
 * asks about one trip, the one a person clicked on, and gets a few kilobytes back.
 */
import { gunzipSync } from 'node:zlib';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

/** [x, z, y] triplets in the local metric frame, draped on the terrain and on bridge decks. */
export type Line = number[];
/** [stop_id, x, z, y, name, code, scheduled arrival as HH:MM:SS of the service day] */
export type Stop = [string, number, number, number, string, string, string];
export interface ShapeDoc { lines: Line[]; stops: Stop[]; type: string }
export interface RouteDoc { short: string; name: string; color: string | null; type: string; url: string }
interface Doc {
  shapes: Record<string, ShapeDoc>;
  /** trip_id -> [shape_id, route_id, direction_id, headsign] */
  trips: Record<string, [string, string, number, string]>;
  routes: Record<string, RouteDoc>;
  feed: { baked: string; area: string };
}

let doc: Doc | null | undefined;
export function shapes(dir = 'data'): Doc | null {
  if (doc !== undefined) return doc;
  try {
    doc = JSON.parse(gunzipSync(readFileSync(join(process.cwd(), dir, 'trip-shapes.json.gz'))).toString()) as Doc;
    console.log(`trip shapes: ${Object.keys(doc.shapes).length} shapes, ${Object.keys(doc.trips).length} trips, baked ${doc.feed.baked}`);
  } catch (e) {
    doc = null;
    console.warn('trip shapes unavailable; run tools/bake/trip_shapes.py:', String(e).slice(0, 120));
  }
  return doc;
}

export interface TripShape {
  trip: string;
  shape: string;
  route: string;
  routeName: string;
  routeShort: string;
  color: string | null;
  dir: number;
  headsign: string;
  type: string;
  lines: Line[];
  stops: { id: string; x: number; z: number; y: number; name: string; code: string; sched: string }[];
}

/** Everything the interface needs to draw one trip's route, or null if the trip is unknown. */
export function tripShape(tripId: string, dir = 'data'): TripShape | null {
  const d = shapes(dir); if (!d) return null;
  const t = d.trips[tripId]; if (!t) return null;
  const [shapeId, routeId, direction, headsign] = t;
  const s = d.shapes[shapeId]; if (!s) return null;
  const r = d.routes[routeId];
  return {
    trip: tripId, shape: shapeId, route: routeId,
    routeName: r?.name ?? routeId, routeShort: (r?.short ?? '').replace(/^0+(?=\d)/, ''), color: r?.color ?? null,
    dir: direction, headsign, type: s.type, lines: s.lines,
    stops: s.stops.map(([id, x, z, y, name, code, sched]) => ({ id, x, z, y, name, code, sched })),
  };
}

let names: Map<string, string> | null = null;
/** The public name of a stop, so a feed never shows a reader a bare stop id. */
export function stopName(stopId: string, dir = 'data'): string | null {
  if (!names) {
    names = new Map();
    for (const s of Object.values(shapes(dir)?.shapes ?? {})) for (const st of s.stops) if (!names.has(st[0])) names.set(st[0], st[4]);
  }
  return names.get(stopId) ?? null;
}
/** The same name with the direction prefix dropped: "Eastbound Hastings St @ Main St" reads badly in a sentence. */
export const shortStop = (stopId: string, dir = 'data') => stopName(stopId, dir)?.replace(/^(North|South|East|West)bound\s+/i, '') ?? null;

/** Which shape a trip runs, without the geometry. Used by the planner and the simulator. */
export function shapeOfTrip(tripId: string, dir = 'data') { return shapes(dir)?.trips[tripId]?.[0] ?? null; }
export function routeInfo(routeId: string, dir = 'data') { return shapes(dir)?.routes[routeId] ?? null; }
/** Every shape belonging to a route, longest first: the simulator draws a corridor from these. */
export function routeShapes(routeId: string, dir = 'data'): { shape: string; doc: ShapeDoc }[] {
  const d = shapes(dir); if (!d) return [];
  const ids = new Set<string>();
  for (const [, t] of Object.entries(d.trips)) if (t[1] === routeId) ids.add(t[0]);
  return [...ids].filter((i) => d.shapes[i]).map((i) => ({ shape: i, doc: d.shapes[i] }))
    .sort((a, b) => b.doc.lines.reduce((s, l) => s + l.length, 0) - a.doc.lines.reduce((s, l) => s + l.length, 0));
}
