/**
 * The transit record: a second SQLite file that keeps what the live view throws away.
 *
 * The live server holds one moment and a 48-hour reel of gzipped frames. Neither answers "is
 * the 99 B-Line usually six minutes late at four in the afternoon", because neither keeps a
 * column you can group by. This does: narrow integer rows per vehicle fix, per trip prediction,
 * per dock count and per vessel fix, with an hourly roll-up beside them.
 *
 * It is a separate file on purpose. `living.db` is the city's memory and is pruned on the
 * city's terms (48 hours of frames); this grows for months and should be backed up, pruned and
 * vacuumed on its own schedule, and a corrupt one must not take the city down with it.
 *
 * Two tiers:
 *
 *   raw      every distinct observation, kept RECORD_RAW_DAYS (7 by default). Big: see
 *            `estimate()`, which reports measured bytes per row rather than guessing.
 *   roll_*   one row per hour per route, dock or cell, kept for ever. Tiny -- about 400 kB a
 *            month -- and it is what the delay model and the disruption measurements read, so
 *            the raw tier can be pruned hard without losing the history that matters.
 *
 * Nothing is written twice. A bus reporting the same fix twice, a dock whose counts have not
 * moved and a prediction that has not changed are all dropped by `changed()`, which is where
 * most of the volume savings come from: dock rows fall by about fifty times.
 */
import Database from 'better-sqlite3';
import { vanDayKey, vanParts } from '../../../shared/time.ts';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

export interface VehRow { t: number; id: string; trip?: string; route?: string; dir?: number; lat: number; lon: number; hdg?: number; spd?: number; occ?: number; stop?: string; st?: number }
export interface TuRow { t: number; trip: string; route?: string; dir?: number; veh?: string; seq?: number; stop?: string; arr?: number; dep?: number; delay: number | null; rel?: number; prov: string }
export interface DockRow { t: number; id: string; bikes: number; ebikes: number; docks: number; cap: number; state: number }
export interface MicroRow { t: number; glat: number; glon: number; n: number }
export interface AisRow { t: number; id: string; mmsi?: string; name?: string; cls?: string; lat: number; lon: number; hdg?: number; spd?: number; nav?: number }
export interface BunchRow { t: number; route: string; dir: number; stop: string; lead: string; follow: string; headway: number; scheduled: number; projected: number; state: string }

const SCHEMA = 1;
/** Positions are kept to five decimal places: about a metre, four bytes as an integer. */
const E5 = (v: number) => Math.round(v * 1e5);
export const fromE5 = (v: number) => v / 1e5;

/** Half the micro bin: about 150 m, in units of 1e-5 degrees, which is how veh stores lat/lon. */
const GLAT = 135, GLON = 205;
/** How far in seconds a position may be from an update and still be called its place. */
const CELL_TOL = 180;

export class TransitLog {
  db: Database.Database;
  /** rows offered, rows written -- the difference is what `changed()` saved */
  readonly tally = { offered: 0, written: 0 };
  private last = new Map<string, string>();

  constructor(path: string) {
    if (path !== ':memory:') mkdirSync(dirname(path), { recursive: true });
    this.db = new Database(path);
    this.db.pragma('journal_mode = WAL');
    this.db.pragma('synchronous = NORMAL');
    this.db.pragma('journal_size_limit = 33554432');
    this.db.pragma('cache_size = -16000');
    this.db.exec(`
      create table if not exists veh(t integer, id text, trip text, route text, dir integer, lat integer, lon integer, hdg integer, spd integer, occ integer, stop text, st integer, primary key(id, t)) without rowid;
      create index if not exists veh_t on veh(t);
      create index if not exists veh_trip on veh(trip);
      create table if not exists tu(t integer, trip text, route text, dir integer, veh text, seq integer, stop text, arr integer, dep integer, delay integer, rel integer, prov text, primary key(trip, t)) without rowid;
      create index if not exists tu_t on tu(t);
      create index if not exists tu_route on tu(route, dir, t);
      create table if not exists dock(t integer, id text, bikes integer, ebikes integer, docks integer, cap integer, state integer, primary key(id, t)) without rowid;
      create index if not exists dock_t on dock(t);
      create table if not exists micro(t integer, glat integer, glon integer, n integer, primary key(glat, glon, t)) without rowid;
      create index if not exists micro_t on micro(t);
      create table if not exists ais(t integer, id text, mmsi text, name text, cls text, lat integer, lon integer, hdg integer, spd integer, nav integer, primary key(id, t)) without rowid;
      create index if not exists ais_t on ais(t);
      create table if not exists bunch(t integer, route text, dir integer, stop text, lead text, follow text, headway integer, scheduled integer, projected integer, state text, primary key(t, route, dir, lead, follow)) without rowid;
      create index if not exists bunch_t on bunch(t);

      create table if not exists roll_route(day text, hour integer, route text, dir integer, n integer, mean real, p50 integer, p90 integer, early integer, late5 integer, canceled integer, bunch integer, primary key(day, hour, route, dir)) without rowid;
      create table if not exists roll_dock(day text, hour integer, id text, n integer, fill real, empty integer, full integer, primary key(day, hour, id)) without rowid;
      create table if not exists roll_micro(day text, hour integer, glat integer, glon integer, n real, primary key(day, hour, glat, glon)) without rowid;
      create table if not exists roll_cell(day text, hour integer, glat integer, glon integer, n integer, p50 integer, p90 integer, late5 integer, early integer, primary key(day, hour, glat, glon)) without rowid;
      create table if not exists roll_sys(day text, hour integer, buses integer, trips integer, p50 integer, p90 integer, bunch integer, canceled integer, vessels integer, docks integer, bikes integer, micro integer, primary key(day, hour)) without rowid;
      create table if not exists meta(k text primary key, v text);
    `);
    const have = Number(this.get1<{ v: string }>("select v from meta where k='schema'")?.v ?? 0);
    if (!have) this.db.prepare("insert or replace into meta values('schema',?)").run(String(SCHEMA));
    else if (have !== SCHEMA) console.warn(`transit log schema ${have}, expected ${SCHEMA}`);
    this.db.prepare("insert or ignore into meta values('started',?)").run(String(Date.now()));
    this.ins = {
      veh: this.db.prepare('insert or replace into veh values(?,?,?,?,?,?,?,?,?,?,?,?)'),
      tu: this.db.prepare('insert or replace into tu values(?,?,?,?,?,?,?,?,?,?,?,?)'),
      dock: this.db.prepare('insert or replace into dock values(?,?,?,?,?,?,?)'),
      micro: this.db.prepare('insert or replace into micro values(?,?,?,?)'),
      ais: this.db.prepare('insert or replace into ais values(?,?,?,?,?,?,?,?,?,?)'),
      bunch: this.db.prepare('insert or replace into bunch values(?,?,?,?,?,?,?,?,?,?)'),
    };
  }

  private get1<T>(sql: string, ...a: unknown[]): T | undefined { return this.db.prepare(sql).get(...a) as T | undefined; }

  /** True the first time a key is offered a given shape, so unchanged rows are never written. */
  private changed(key: string, shape: string): boolean {
    this.tally.offered++;
    if (this.last.get(key) === shape) return false;
    this.last.set(key, shape);
    // a day of distinct buses, docks, cells and ships is a few thousand keys; this is the cap
    if (this.last.size > 40000) for (const k of [...this.last.keys()].slice(0, 10000)) this.last.delete(k);
    this.tally.written++;
    return true;
  }
  /** Forget a heartbeat key so the next offer is written even if nothing changed. */
  heartbeat(prefix: string) { for (const k of this.last.keys()) if (k.startsWith(prefix)) this.last.delete(k); }

  private ins: Record<'veh' | 'tu' | 'dock' | 'micro' | 'ais' | 'bunch', Database.Statement>;

  writeVehicles(rows: VehRow[]) {
    const w = rows.filter((r) => this.changed('v' + r.id, `${r.t}`));
    this.db.transaction(() => { for (const r of w) this.ins.veh.run(sec(r.t), r.id, r.trip ?? null, r.route ?? null, r.dir ?? null, E5(r.lat), E5(r.lon), round(r.hdg), dm(r.spd), r.occ ?? null, r.stop ?? null, r.st ?? null); })();
    return w.length;
  }
  writeTripUpdates(rows: TuRow[]) {
    // the shape is what a reader would notice changing: lateness, the stop it is about, cancellation
    const w = rows.filter((r) => this.changed('u' + r.trip, `${r.delay}|${r.stop}|${r.rel}`));
    this.db.transaction(() => { for (const r of w) this.ins.tu.run(sec(r.t), r.trip, r.route ?? null, r.dir ?? null, r.veh ?? null, r.seq ?? null, r.stop ?? null, sec(r.arr), sec(r.dep), r.delay ?? null, r.rel ?? null, r.prov); })();
    return w.length;
  }
  writeDocks(rows: DockRow[]) {
    const w = rows.filter((r) => this.changed('d' + r.id, `${r.bikes}|${r.ebikes}|${r.docks}|${r.state}`));
    this.db.transaction(() => { for (const r of w) this.ins.dock.run(sec(r.t), r.id, r.bikes, r.ebikes, r.docks, r.cap, r.state); })();
    return w.length;
  }
  writeMicro(rows: MicroRow[]) {
    const w = rows.filter((r) => this.changed(`m${r.glat},${r.glon}`, String(r.n)));
    this.db.transaction(() => { for (const r of w) this.ins.micro.run(sec(r.t), r.glat, r.glon, r.n); })();
    return w.length;
  }
  writeAis(rows: AisRow[]) {
    // a ship at anchor swings a few metres all night; round to 20 m before deciding it moved
    const w = rows.filter((r) => this.changed('s' + r.id, `${Math.round(r.lat * 5e3)},${Math.round(r.lon * 5e3)},${r.nav ?? ''}`));
    this.db.transaction(() => { for (const r of w) this.ins.ais.run(sec(r.t), r.id, r.mmsi ?? null, r.name ?? null, r.cls ?? null, E5(r.lat), E5(r.lon), round(r.hdg), dm(r.spd), r.nav ?? null); })();
    return w.length;
  }
  writeBunching(rows: BunchRow[]) {
    const w = rows.filter((r) => this.changed(`b${r.route}/${r.dir}/${r.lead}/${r.follow}`, `${r.state}|${Math.round(r.headway / 30)}`));
    this.db.transaction(() => { for (const r of w) this.ins.bunch.run(sec(r.t), r.route, r.dir, r.stop, r.lead, r.follow, r.headway, r.scheduled, r.projected, r.state); })();
    return w.length;
  }

  // ---------------------------------------------------------------- roll-up
  /**
   * Summarize one hour into the roll-up tables. Idempotent: re-running an hour replaces it, so
   * the hour in progress can be rolled repeatedly and the last pass wins.
   */
  roll(day: string, hour: number, from: number, to: number) {
    const a = sec(from), b = sec(to);
    this.db.transaction(() => {
      this.db.prepare('delete from roll_route where day=? and hour=?').run(day, hour);
      const route = this.db.prepare(`
        select route, dir, count(*) n, avg(delay) mean,
               sum(case when delay < -60 then 1 else 0 end) early,
               sum(case when delay > 300 then 1 else 0 end) late5,
               sum(case when rel = 3 then 1 else 0 end) canceled
        from tu where t >= ? and t < ? and route is not null group by route, dir`).all(a, b) as any[];
      const q = this.db.prepare('select delay from tu where t >= ? and t < ? and route = ? and dir is ? and delay is not null order by delay');
      const bq = this.db.prepare('select count(*) n from bunch where t >= ? and t < ? and route = ? and dir is ?');
      const put = this.db.prepare('insert or replace into roll_route values(?,?,?,?,?,?,?,?,?,?,?,?)');
      for (const r of route) {
        const d = (q.all(a, b, r.route, r.dir) as any[]).map((x) => x.delay as number);
        put.run(day, hour, r.route, r.dir, r.n, r.mean == null ? null : +r.mean.toFixed(1), pct(d, 0.5), pct(d, 0.9), r.early, r.late5, r.canceled, (bq.get(a, b, r.route, r.dir) as any).n);
      }

      this.db.prepare('delete from roll_dock where day=? and hour=?').run(day, hour);
      this.db.prepare(`insert or replace into roll_dock
        select ?, ?, id, count(*), round(avg(case when cap > 0 then 1.0*bikes/cap else 0 end), 3),
               sum(case when bikes = 0 then 1 else 0 end), sum(case when docks = 0 then 1 else 0 end)
        from dock where t >= ? and t < ? group by id`).run(day, hour, a, b);

      this.rollCells(day, hour, a!, b!);

      this.db.prepare('delete from roll_micro where day=? and hour=?').run(day, hour);
      this.db.prepare('insert or replace into roll_micro select ?, ?, glat, glon, round(avg(n), 2) from micro where t >= ? and t < ? group by glat, glon').run(day, hour, a, b);

      // named parameters, not ?1/?2: better-sqlite3 counts a repeated numbered parameter once
      // per occurrence and then refuses the call as over-supplied
      const sys = this.db.prepare(`select
          (select count(distinct id) from veh where t >= @a and t < @b) buses,
          (select count(distinct trip) from tu where t >= @a and t < @b) trips,
          (select count(*) from bunch where t >= @a and t < @b and state='now') bunch,
          (select count(distinct trip) from tu where t >= @a and t < @b and rel = 3) canceled,
          (select count(distinct id) from ais where t >= @a and t < @b) vessels,
          (select count(distinct id) from dock where t >= @a and t < @b) docks,
          (select cast(avg(bikes) as int) from dock where t >= @a and t < @b) bikes,
          (select cast(sum(n) as int) from (select glat, glon, avg(n) n from micro where t >= @a and t < @b group by glat, glon)) micro`).get({ a, b }) as any;
      const all = (this.db.prepare('select delay from tu where t >= ? and t < ? and delay is not null order by delay').all(a, b) as any[]).map((x) => x.delay as number);
      this.db.prepare('insert or replace into roll_sys values(?,?,?,?,?,?,?,?,?,?,?,?)')
        .run(day, hour, sys.buses, sys.trips, pct(all, 0.5), pct(all, 0.9), sys.bunch, sys.canceled, sys.vessels, sys.docks, sys.bikes, sys.micro);
    })();
  }

  /**
   * Delay rolled up by *where* it happened, in cells of about 150 m.
   *
   * The route roll-up above cannot see a closure: a kilometre of shut road averaged over two
   * hundred routes vanishes into the normal peak. Measured on the MLS Cup parade, by route the
   * day reads quieter than the Friday before it; by cell, Pacific Boulevard steps from -22 s to
   * +224 s at one o'clock and holds two to four times the city median until five.
   *
   * `veh` has positions and no delay, `tu` has delay and no position, and they share a vehicle
   * id -- so each update is placed where that vehicle was nearest in time. Done in JS rather
   * than SQL because a correlated subquery per update is fifty thousand index probes an hour;
   * loading the hour's positions into a map first is one pass and about a second.
   */
  rollCells(day: string, hour: number, a: number, b: number) {
    const byVeh = new Map<string, { t: number; lat: number; lon: number }[]>();
    for (const r of this.db.prepare('select t, id, lat, lon from veh where t >= ? and t < ? and lat is not null').all(a - CELL_TOL, b + CELL_TOL) as any[]) {
      let list = byVeh.get(r.id); if (!list) byVeh.set(r.id, (list = []));
      list.push(r);
    }
    for (const list of byVeh.values()) list.sort((x, y) => x.t - y.t);

    const cells = new Map<string, number[]>();
    for (const u of this.db.prepare('select t, veh, delay from tu where t >= ? and t < ? and delay is not null and veh is not null').all(a, b) as any[]) {
      const list = byVeh.get(u.veh); if (!list) continue;
      let best: { t: number; lat: number; lon: number } | null = null, bd = Infinity;
      for (const p of list) { const d = Math.abs(p.t - u.t); if (d < bd) { bd = d; best = p; } else if (p.t > u.t) break; }
      if (!best || bd > CELL_TOL) continue;
      const k = `${Math.round(best.lat / GLAT)},${Math.round(best.lon / GLON)}`;
      let c = cells.get(k); if (!c) cells.set(k, (c = []));
      c.push(u.delay);
    }

    this.db.prepare('delete from roll_cell where day=? and hour=?').run(day, hour);
    const put = this.db.prepare('insert or replace into roll_cell values(?,?,?,?,?,?,?,?,?)');
    for (const [k, list] of cells) {
      list.sort((x, y) => x - y);
      const [glat, glon] = k.split(',').map(Number);
      put.run(day, hour, glat, glon, list.length, pct(list, 0.5), pct(list, 0.9),
        list.filter((d) => d > 300).length, list.filter((d) => d < -120).length);
    }
  }

  /** Hours that have raw rows but no roll-up yet, oldest first. */
  pendingHours(limit = 48): { day: string; hour: number; from: number; to: number }[] {
    const r = this.db.prepare(`select distinct t/3600 h from tu where t >= (select coalesce(max(t), 0) - 86400*14 from tu) order by h`).all() as any[];
    const done = new Set((this.db.prepare('select day, hour from roll_sys').all() as any[]).map((x) => `${x.day}|${x.hour}`));
    const out = [];
    const nowH = Math.floor(Date.now() / 3600e3);
    for (const { h } of r) {
      const { day, hour } = hourKey(h * 3600e3);
      // the hour in progress is rolled every pass; closed hours only once
      if (h !== nowH && done.has(`${day}|${hour}`)) continue;
      out.push({ day, hour, from: h * 3600e3, to: (h + 1) * 3600e3 });
      if (out.length >= limit) break;
    }
    return out;
  }

  // ---------------------------------------------------------------- upkeep
  /** Drop raw rows older than `rawDays`. Roll-ups are never pruned here. */
  prune(rawDays: number) {
    const cut = sec(Date.now() - rawDays * 86400e3)!;
    let n = 0;
    for (const t of ['veh', 'tu', 'dock', 'micro', 'ais', 'bunch']) n += this.db.prepare(`delete from ${t} where t < ?`).run(cut).changes;
    return n;
  }

  /**
   * Measured size, not a guess: SQLite's own page accounting per table, the rows written in the
   * last full day, and what that implies for a month. `dbstat` is a compile-time option that
   * better-sqlite3 ships with; if it is missing the byte columns come back null and the row
   * counts still work.
   */
  estimate() {
    const tables = ['veh', 'tu', 'dock', 'micro', 'ais', 'bunch', 'roll_route', 'roll_dock', 'roll_micro', 'roll_sys'];
    let bytes: Record<string, number> = {};
    try {
      for (const r of this.db.prepare("select name, sum(pgsize) b from dbstat where name not like 'sqlite_%' group by name").all() as any[]) bytes[r.name] = r.b;
    } catch { bytes = {}; }
    const day = 86400, nowS = sec(Date.now())!;
    const span = this.get1<any>('select min(t) a, max(t) b from tu');
    // With less than a day recorded, counting the last 24 hours understates the daily rate by
    // however short the run has been -- 43 minutes of data looked like 85 MB a month instead of
    // 2.8 GB. Scale by what was actually observed, and say how long that was.
    const observed = span?.a && span.b > span.a ? span.b - span.a : 0;
    const scale = observed && observed < day ? day / Math.max(600, observed) : 1;
    const out = tables.map((name) => {
      const n = (this.get1<any>(`select count(*) n from ${name}`)?.n ?? 0) as number;
      // a roll-up table has no t column; count its rows and leave the rate blank
      const raw = !name.startsWith('roll_');
      const perDay = raw ? Math.round(((this.get1<any>(`select count(*) n from ${name} where t >= ?`, nowS - day)?.n ?? 0) as number) * scale) : 0;
      // dbstat reports the table's own pages; indexes are named separately, so fold them in
      const own = Object.entries(bytes).filter(([k]) => k === name || k.startsWith(name + '_')).reduce((s, [, v]) => s + v, 0);
      return { table: name, rows: n, bytes: own || null, bytesPerRow: n && own ? +(own / n).toFixed(1) : null, rowsPerDay: raw ? perDay : null, mbPerMonth: raw && own && n ? +((own / n) * perDay * 30 / 1e6).toFixed(1) : null };
    });
    const file = (this.get1<any>('pragma page_count')?.page_count ?? 0) * (this.get1<any>('pragma page_size')?.page_size ?? 0);
    return {
      fileBytes: file,
      fileMb: +(file / 1e6).toFixed(1),
      from: span?.a ? span.a * 1000 : null,
      to: span?.b ? span.b * 1000 : null,
      days: span?.a ? +((span.b - span.a) / 86400).toFixed(2) : 0,
      /** >1 when the daily rates are extrapolated from a run shorter than a day */
      extrapolatedBy: +scale.toFixed(1),
      tables: out,
      rawMbPerMonth: +out.filter((x) => x.mbPerMonth).reduce((s, x) => s + x.mbPerMonth!, 0).toFixed(1),
      dedupe: { ...this.tally, kept: this.tally.offered ? +(this.tally.written / this.tally.offered).toFixed(3) : null },
    };
  }

  /** Hourly system summary for the measurement views. */
  sys(fromDay: string, toDay: string) { return this.db.prepare('select * from roll_sys where day between ? and ? order by day, hour').all(fromDay, toDay) as any[]; }
  /** Per-route hourly summary; the delay model reads this. */
  routeRollup(route?: string) {
    return route
      ? this.db.prepare('select * from roll_route where route = ? order by day, hour').all(route) as any[]
      : this.db.prepare('select * from roll_route order by day, hour limit 20000').all() as any[];
  }
  vacuum() { this.db.pragma('wal_checkpoint(TRUNCATE)'); }
  close() { this.db.close(); }
}

const sec = (ms: number | undefined) => (ms == null ? null : Math.round(ms / 1000));
const round = (v: number | undefined) => (v == null || !Number.isFinite(v) ? null : Math.round(v));
/** speed in decimetres a second: one byte of range we care about, no float */
const dm = (v: number | undefined) => (v == null || !Number.isFinite(v) ? null : Math.round(v * 10));
function pct(sorted: number[], p: number) { return sorted.length ? Math.round(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))]) : null; }

/** Local day and hour in Vancouver, which is how a timetable is read. */

export function hourKey(t: number): { day: string; hour: number } {
  const v = vanParts(t);
  return { day: vanDayKey(t), hour: v.h };
}
