import { bearing, distM } from '../../core/adapter.ts';

/** Runway ends at YVR (OurAirports, public domain): ident, threshold lat, lon. Pairs are opposite ends.
 *  The two parallels run east-west along the north and south edges of Sea Island; 13/31 cuts across
 *  them. OurAirports also lists a closed 3500 ft strip, which is left out. */
const PAIRS: [string, number, number, string, number, number][] = [
  ['08L', 49.205002, -123.200996, '26R', 49.200600, -123.160004],
  ['08R', 49.190102, -123.208000, '26L', 49.184399, -123.161003],
  ['13', 49.199902, -123.200996, '31', 49.184200, -123.181999],
];
export const YVR = { lat: 49.193901, lon: -123.183998 };
export interface RunwayEnd { id: string; lat: number; lon: number; hdg: number; len: number }
export const RUNWAYS: RunwayEnd[] = PAIRS.flatMap(([a, alat, alon, b, blat, blon]) => {
  const len = distM(alat, alon, blat, blon);
  return [{ id: a, lat: alat, lon: alon, hdg: bearing(alat, alon, blat, blon), len }, { id: b, lat: blat, lon: blon, hdg: bearing(blat, blon, alat, alon), len }];
});

export interface Fix { lat: number; lon: number; alt: number; track: number; gs: number; vr: number }
/** Which runway, if any, this low fix is flying an approach to or climbing out from. */
export function classify(f: Fix): { op: 'arr' | 'dep'; rwy: string } | undefined {
  if (f.alt > 1100 || f.gs < 45) return;
  let best: { op: 'arr' | 'dep'; rwy: string; score: number } | undefined;
  for (const r of RUNWAYS) {
    const turn = Math.abs(((f.track - r.hdg + 540) % 360) - 180);
    if (turn > 12) continue;
    const d = distM(r.lat, r.lon, f.lat, f.lon), brg = bearing(r.lat, r.lon, f.lat, f.lon) - r.hdg, k = Math.PI / 180;
    const along = d * Math.cos(brg * k), cross = Math.abs(d * Math.sin(brg * k)); // along: metres past the threshold
    // final approach: before the threshold, descending or very low, near a 3 degree path
    if (along < 300 && along > -16000 && f.vr < 1 && f.alt < -along * 0.075 + 160 && cross < 180 + -along * 0.02) {
      const s = cross + turn * 25; if (!best || s < best.score) best = { op: 'arr', rwy: r.id, score: s };
    }
    // initial climb: past most of the runway, climbing
    else if (along > r.len * 0.35 && along < r.len + 4500 && f.vr > 2.5 && cross < 200 + Math.max(0, along - r.len) * 0.12) {
      const s = cross + turn * 25; if (!best || s < best.score) best = { op: 'dep', rwy: r.id, score: s };
    }
  }
  return best && { op: best.op, rwy: best.rwy };
}

/** Rolling record of who used which runway; a movement counts once two fixes agree. */
export class RunwayLog {
  private seen = new Map<string, { t: number; n: number; op: 'arr' | 'dep'; rwy: string }>();
  add(hex: string, op: 'arr' | 'dep', rwy: string, t: number) {
    const k = hex + op + rwy, p = this.seen.get(k);
    if (!p) this.seen.set(k, { t, n: 1, op, rwy });
    else if (t > p.t) { p.t = t; p.n++; }
  }
  summary(now = Date.now(), windowMs = 45 * 60e3) {
    const arr: Record<string, number> = {}, dep: Record<string, number> = {}; let last = 0;
    for (const [k, s] of this.seen) {
      if (now - s.t > windowMs) { this.seen.delete(k); continue; }
      if (s.n < 2) continue;
      const o = s.op === 'arr' ? arr : dep; o[s.rwy] = (o[s.rwy] ?? 0) + 1; last = Math.max(last, s.t);
    }
    const ids = (o: Record<string, number>) => Object.entries(o).sort((a, b) => b[1] - a[1]).map(([r]) => r);
    return { arrivals: ids(arr), departures: ids(dep), arrivalCounts: arr, departureCounts: dep, windowMin: windowMs / 60e3, last };
  }
}
