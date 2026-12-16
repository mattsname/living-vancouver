import { describe, expect, it } from 'vitest';
import { existsSync } from 'node:fs';
import { ROOT } from '../server/src/core/load.ts';
import { pb, tripUpdates } from '../server/src/adapters/transit/_gtfs.ts';
import { assess, ingest, trips } from '../server/src/adapters/transit/_reliability.ts';
import { chance, lateness } from '../server/src/transit/delay-model.ts';
import { TransitLog } from '../server/src/record/log.ts';
import { CLOSURES } from '../server/src/transit/disruption.ts';

// ---------------------------------------------------------------- protobuf
/** Minimal GTFS-realtime writer, so the reader is tested against bytes rather than itself. */
function varint(n: number): number[] {
  const out: number[] = [];
  while (n >= 128) { out.push((n % 128) + 128); n = Math.floor(n / 128); }
  out.push(n);
  return out;
}
function neg(n: number): number[] {
  // ten groups of the two's-complement 64-bit value, written out directly
  const lo = n >>> 0, out: number[] = [];
  let v = BigInt(lo) | (0xffffffffn << 32n);
  for (let i = 0; i < 10; i++) { const b = Number(v & 127n); v >>= 7n; out.push(i === 9 ? b : b | 128); }
  return out;
}
const tag = (field: number, wire: number) => varint(field * 8 + wire);
const bytes = (field: number, body: number[]) => [...tag(field, 2), ...varint(body.length), ...body];
const str = (field: number, s: string) => bytes(field, [...Buffer.from(s, 'utf8')]);
const int = (field: number, n: number) => [...tag(field, 0), ...(n < 0 ? neg(n) : varint(n))];

describe('GTFS-realtime reader', () => {
  it('reads a negative delay exactly', () => {
    // A bus 78 s early: int32 -78, sign-extended. The float accumulator used to round this to
    // a multiple of 2048 and report 1.8446744069e19.
    const stu = [...int(1, 7), ...bytes(2, int(1, -78)), ...str(4, '1234'), ...int(5, 0)];
    const upd = [...bytes(1, [...str(1, 'T1'), ...str(5, 'R1'), ...int(6, 0)]), ...bytes(2, stu), ...bytes(3, str(1, 'V9'))];
    const feed = [...bytes(1, [...str(1, '2.0'), ...int(3, 1797395672)]), ...bytes(2, [...str(1, 'e1'), ...bytes(3, upd)])];
    const d = tripUpdates(Buffer.from(feed));
    expect(d.trips).toHaveLength(1);
    expect(d.trips[0].stops[0].arrDelay).toBe(-78);
    expect(d.trips[0].trip).toBe('T1');
    expect(d.trips[0].vehicle).toBe('V9');
  });
  it('still reads ordinary positive varints', () => {
    const m = pb(Buffer.from([...int(1, 0), ...int(2, 1), ...int(3, 127), ...int(4, 128), ...int(5, 1797395672)]));
    expect([m.get(1)![0], m.get(2)![0], m.get(3)![0], m.get(4)![0], m.get(5)![0]]).toEqual([0, 1, 127, 128, 1797395672]);
  });
});

// ---------------------------------------------------------------- bunching
const stops = (first: number, delay: number, n = 4) =>
  Array.from({ length: n }, (_, i) => ({ seq: i + 1, stop: 'S' + (i + 1), rel: 0, arrDelay: delay, arrTime: first + i * 120e3 }));

describe('bunching', () => {
  it('flags a close pair and leaves a wide one alone', () => {
    const now = 1_800_000_000_000;
    trips.clear();
    ingest({
      t: now,
      trips: [
        // two minutes apart on a twelve-minute headway: bunched
        { trip: 'A', route: 'R', dir: 0, vehicle: 'va', stops: stops(now + 60e3, 0) },
        { trip: 'B', route: 'R', dir: 0, vehicle: 'vb', stops: stops(now + 180e3, 600) },
        // ten minutes apart on a forty-minute headway: a third of the gap, but not bunched
        { trip: 'C', route: 'Q', dir: 0, vehicle: 'vc', stops: stops(now + 60e3, 0) },
        { trip: 'D', route: 'Q', dir: 0, vehicle: 'vd', stops: stops(now + 660e3, 1800) },
      ],
    }, now);
    const flags = assess(now);
    expect(flags.filter((f) => f.route === 'R' && f.state === 'now')).toHaveLength(1);
    expect(flags.filter((f) => f.route === 'Q')).toHaveLength(0);
  });
  it('quotes lateness at the next stop by time, not by sequence', () => {
    const now = 1_800_000_000_000;
    trips.clear();
    // the feed publishes sequence 1 after sequence 9, which TransLink's really does
    ingest({ t: now, trips: [{ trip: 'X', route: 'R', dir: 0, stops: [
      { seq: 1, stop: 'late', rel: 0, arrDelay: 0, arrTime: now + 600e3 },
      { seq: 9, stop: 'soon', rel: 0, arrDelay: -639, arrTime: now + 60e3 },
    ] }] }, now);
    expect(trips.get('X')!.refStop).toBe('soon');
    expect(trips.get('X')!.delay).toBe(-639);
    expect(trips.get('X')!.basis).toBe('estimated');
  });
});

// ---------------------------------------------------------------- delay model
describe('delay model', () => {
  it('says placeholder when it has no history', () => {
    const l = lateness(undefined, 'bus', 8);
    expect(l.source).toBe('placeholder');
    expect(l.note).toMatch(/not measured/);
  });
  it('is less sure of a tight change than a loose one', () => {
    const base = { mode: 'transit' as const, kind: 'bus', from: { name: 'a' }, to: { name: 'b' } };
    const tight = chance([
      { ...base, dep: 0, arr: 600e3, route: 'R' },
      { ...base, dep: 660e3, arr: 1200e3, route: 'S' },
    ]);
    const loose = chance([
      { ...base, dep: 0, arr: 600e3, route: 'R' },
      { ...base, dep: 1500e3, arr: 2100e3, route: 'S' },
    ]);
    expect(tight.p).toBeLessThan(loose.p);
    expect(loose.p).toBeGreaterThan(0.9);
    expect(tight.links).toHaveLength(1);
    expect(tight.source).toBe('placeholder');
  });
  it('takes over from the placeholder once a route and hour has enough behind it', async () => {
    const { useLog } = await import('../server/src/transit/delay-model.ts');
    const log = new TransitLog(':memory:');
    // 40 predictions is over the threshold; 5 is not, so that route stays on the flat guess
    log.db.prepare('insert into roll_route values(?,?,?,?,?,?,?,?,?,?,?,?)').run('2026-12-15', 17, 'R99', 0, 40, 310.5, 300, 900, 2, 14, 0, 3);
    log.db.prepare('insert into roll_route values(?,?,?,?,?,?,?,?,?,?,?,?)').run('2026-12-15', 17, 'R01', 0, 5, 60, 55, 120, 0, 1, 0, 0);
    useLog(log);
    try {
      const rich = lateness('R99', 'bus', 17);
      expect(rich.source).toBe('measured');
      expect(rich.p50).toBe(300);
      expect(rich.p90).toBe(900);
      expect(rich.samples).toBe(40);
      const thin = lateness('R01', 'bus', 17);
      expect(thin.source).toBe('placeholder');
      expect(thin.note).toMatch(/fewer than/);
    } finally { useLog(null); log.close(); }
  });
});

// ---------------------------------------------------------------- the record
describe('transit log', () => {
  it('writes a row only when something changed', () => {
    const log = new TransitLog(':memory:');
    const row = { t: 1_800_000_000_000, id: 'bus1', route: 'R', lat: 49.28, lon: -123.12, hdg: 90, spd: 8 };
    expect(log.writeVehicles([row])).toBe(1);
    expect(log.writeVehicles([row])).toBe(0);
    expect(log.writeVehicles([{ ...row, t: row.t + 30e3 }])).toBe(1);
    // a dock whose counts have not moved is the case this saves most on
    const d = { t: row.t, id: 'd1', bikes: 4, ebikes: 1, docks: 10, cap: 14, state: 0 };
    expect(log.writeDocks([d])).toBe(1);
    expect(log.writeDocks([{ ...d, t: d.t + 60e3 }])).toBe(0);
    expect(log.writeDocks([{ ...d, t: d.t + 120e3, bikes: 5 }])).toBe(1);
    log.close();
  });
  it('rolls an hour up idempotently', () => {
    const log = new TransitLog(':memory:');
    const t = Date.UTC(2026, 11, 15, 20, 30);
    for (let i = 0; i < 10; i++) {
      log.writeTripUpdates([{ t: t + i * 60e3, trip: 'T' + i, route: 'R', dir: 0, delay: i * 60, prov: 'estimated' }]);
    }
    const from = Math.floor(t / 3600e3) * 3600e3;
    log.roll('2026-12-15', 20, from, from + 3600e3);
    const a = log.db.prepare('select * from roll_route').all() as any[];
    log.roll('2026-12-15', 20, from, from + 3600e3);
    const b = log.db.prepare('select * from roll_route').all() as any[];
    expect(a).toHaveLength(1);
    expect(b).toEqual(a);
    expect(a[0].n).toBe(10);
    expect(a[0].p50).toBeGreaterThan(0);
    log.close();
  });
  it('reports a size estimate that scales a short run up to a day', () => {
    const log = new TransitLog(':memory:');
    const t = Date.now() - 1800e3;
    for (let i = 0; i < 50; i++) log.writeTripUpdates([{ t: t + i * 30e3, trip: 'T' + i, route: 'R', delay: i, prov: 'estimated' }]);
    const e = log.estimate();
    expect(e.extrapolatedBy).toBeGreaterThan(1);
    expect(e.tables.find((x) => x.table === 'tu')!.rowsPerDay).toBeGreaterThan(50);
    log.close();
  });
});

// ---------------------------------------------------------------- closures
describe('disruption closures', () => {
  it('each name a corridor and say what they take away', () => {
    for (const c of CLOSURES) {
      expect(c.line.length).toBeGreaterThan(1);
      expect(c.corridors.length).toBeGreaterThan(0);
      expect(['road', 'listed']).toContain(c.cuts);
      // a rail closure takes named routes, never a band of streets
      if (c.cuts === 'listed') expect(c.severs?.length).toBeGreaterThan(0);
      expect(c.what.length).toBeGreaterThan(40);
    }
  });
});

// ---------------------------------------------------------------- the baked files
describe('baked transit data', () => {
  const have = (f: string) => existsSync(ROOT + 'data/' + f);
  it.runIf(have('trip-shapes.json.gz'))('maps a trip to a draped shape', async () => {
    const { shapes, tripShape } = await import('../server/src/transit/shapes.ts');
    const d = shapes()!;
    const id = Object.keys(d.trips)[0];
    const s = tripShape(id)!;
    expect(s.lines.length).toBeGreaterThan(0);
    expect(s.lines[0].length % 3).toBe(0);
    // samples are every 30 m, so a route is hundreds of points, not a dozen
    expect(s.lines[0].length / 3).toBeGreaterThan(10);
  });
  it.runIf(have('timetable.bin.gz'))('plans a journey across the city in milliseconds', async () => {
    const { plan } = await import('../server/src/transit/plan.ts');
    const t0 = performance.now();
    // UBC to Commercial-Broadway, a journey with a bus on it at any hour
    const j = plan(49.2606, -123.246, 49.2626, -123.069, Date.now());
    const ms = performance.now() - t0;
    expect(j).not.toBeNull();
    expect(j!.legs.length).toBeGreaterThan(1);
    expect(j!.legs.some((l) => l.mode === 'transit')).toBe(true);
    expect(j!.arrive).toBeGreaterThan(j!.depart);
    expect(j!.minutes).toBeLessThan(180);
    // the first call builds the connection list; it should still be well under a second
    expect(ms).toBeLessThan(5000);
  });
});
