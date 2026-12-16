/**
 * The sampler. Every tick it reads what the adapters have already fetched and writes the parts
 * worth keeping to the transit log.
 *
 * It deliberately fetches nothing of its own. TransLink's key has a daily quota and the
 * position feed only refreshes every 30 s, so a recorder that polled the API a second time
 * would halve the budget to learn nothing: the store already holds the newest fix of every bus,
 * `_reliability.ts` already holds every trip prediction, and the GBFS adapters already hold
 * every dock and scooter. Reading from the store also means the recorder inherits the frame
 * clipping, the de-duplication between AIS feeds and the privacy salt for free.
 *
 * Tick at RECORD_INTERVAL_MS (30 s). The feeds themselves move at 20-90 s, so a faster tick
 * writes nothing new and a slower one would miss fixes.
 */
import type { Entity } from '../../../shared/model.ts';
import type { Store } from '../core/store.ts';
import { bunching, feed as tuFeed, trips } from '../adapters/transit/_reliability.ts';
import { hourKey, TransitLog, type AisRow, type DockRow, type MicroRow, type TuRow, type VehRow } from './log.ts';

/** About 300 m at this latitude. Decode with glat * LAT_BIN, glon * LON_BIN. */
export const LAT_BIN = 0.0027, LON_BIN = 0.0041;

export interface RecorderOpts {
  intervalMs?: number;
  rawDays?: number;
  /** force a row for everything this often, so a flat line is distinguishable from a gap */
  heartbeatMs?: number;
}

export class Recorder {
  readonly log: TransitLog;
  private timers: NodeJS.Timeout[] = [];
  private beat = 0;
  readonly stats = { ticks: 0, veh: 0, tu: 0, dock: 0, micro: 0, ais: 0, bunch: 0, lastTick: 0, errors: 0, lastError: '' };
  constructor(private store: Store, path: string, private opts: RecorderOpts = {}) {
    this.log = new TransitLog(path);
  }

  start() {
    const every = this.opts.intervalMs ?? 30e3;
    const safe = (name: string, fn: () => void) => () => { try { fn(); } catch (e) { this.stats.errors++; this.stats.lastError = String(e); console.error(`recorder ${name}:`, e); } };
    this.timers.push(setInterval(safe('tick', () => this.tick()), every));
    // roll up and prune off the sampling path: both take a transaction and a scan
    this.timers.push(setInterval(safe('roll', () => this.rollup()), 5 * 60e3));
    this.timers.push(setInterval(safe('prune', () => { this.log.prune(this.opts.rawDays ?? 7); this.log.vacuum(); }), 6 * 3600e3));
    setTimeout(safe('tick', () => this.tick()), 20e3);
    setTimeout(safe('roll', () => this.rollup()), 90e3);
    return this;
  }
  stop() { this.timers.forEach(clearInterval); this.timers = []; }

  tick(now = Date.now()) {
    this.stats.ticks++; this.stats.lastTick = now;
    const hb = this.opts.heartbeatMs ?? 10 * 60e3;
    if (now - this.beat > hb) { this.beat = now; for (const p of ['v', 'u', 'd', 'm', 's']) this.log.heartbeat(p); }

    const veh: VehRow[] = [], ais: AisRow[] = [], dock: DockRow[] = [];
    const cells = new Map<string, MicroRow>();
    for (const e of this.store.entities.values() as Iterable<Entity>) {
      const p = e.props as any;
      if (e.source === 'translink-vehicles') {
        veh.push({ t: e.t, id: String(p.vehicle ?? e.id), trip: str(p.trip), route: str(p.route), dir: p.dir, lat: e.lat, lon: e.lon, hdg: e.heading, spd: e.speed, occ: OCC.indexOf(String(p.occupancy)) >= 0 ? OCC.indexOf(String(p.occupancy)) : undefined, stop: str(p.stop), st: p.status });
      } else if (e.kind === 'vessel') {
        ais.push({ t: e.t, id: e.id, mmsi: str(p.mmsi), name: e.label, cls: str(p.class), lat: e.lat, lon: e.lon, hdg: e.heading, spd: e.speed, nav: NAV.indexOf(String(p.status)) >= 0 ? NAV.indexOf(String(p.status)) : undefined });
      } else if (e.source === 'mobi') {
        dock.push({ t: e.t, id: e.id.slice(5), bikes: n(p.bikes), ebikes: n(p.ebikes), docks: n(p.docks), cap: n(p.capacity), state: p.status ? (p.status === 'Out of service' ? 2 : 1) : 0 });
      } else if (e.kind === 'bikeshare') {
        // a loose scooter is not an individual worth following around the city; what the
        // disruption work needs is how many are standing in each block, so bin them
        const k = `${Math.round(e.lat / LAT_BIN)},${Math.round(e.lon / LON_BIN)}`;
        const c = cells.get(k);
        if (c) c.n++; else cells.set(k, { t: now, glat: Math.round(e.lat / LAT_BIN), glon: Math.round(e.lon / LON_BIN), n: 1 });
      }
    }

    const tu: TuRow[] = [];
    for (const s of trips.values()) {
      if (now - s.t > 5 * 60e3) continue;
      const ref = s.stops.find((x) => x.stop === s.refStop);
      tu.push({ t: s.t, trip: s.trip, route: s.route, dir: s.dir, veh: s.vehicle, seq: s.refSeq, stop: s.refStop, arr: ref?.arrTime, dep: ref?.depTime, delay: s.delay, rel: s.canceled ? 3 : 0, prov: s.basis });
    }

    this.stats.veh += this.log.writeVehicles(veh);
    this.stats.tu += this.log.writeTripUpdates(tu);
    this.stats.dock += this.log.writeDocks(dock);
    this.stats.micro += this.log.writeMicro([...cells.values()]);
    this.stats.ais += this.log.writeAis(ais);
    this.stats.bunch += this.log.writeBunching(bunching.map((b) => ({ t: now, route: b.route, dir: b.dir, stop: b.stop, lead: b.lead, follow: b.follow, headway: b.headway, scheduled: b.scheduled, projected: b.projected, state: b.state })));
  }

  rollup() {
    for (const h of this.log.pendingHours()) this.log.roll(h.day, h.hour, h.from, h.to);
  }

  /** What `/api/record` reports: is it running, what has it written, how big will it get. */
  status() {
    const now = Date.now();
    return {
      running: this.timers.length > 0,
      ...this.stats,
      tickAge: this.stats.lastTick ? Math.round((now - this.stats.lastTick) / 1000) : null,
      hour: hourKey(now),
      tripFeed: { ...tuFeed, tracked: trips.size, age: tuFeed.read ? Math.round((now - tuFeed.read) / 1000) : null },
      bunching: bunching.length,
      retentionDays: this.opts.rawDays ?? 7,
      size: this.log.estimate(),
    };
  }
}

const str = (v: unknown) => (v == null || v === '' ? undefined : String(v));
const n = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : 0);
/** Mirrors the labels translink-vehicles and _ais.ts put in props, so the log keeps the code. */
const OCC = ['EMPTY', 'MANY_SEATS_AVAILABLE', 'FEW_SEATS_AVAILABLE', 'STANDING_ROOM_ONLY', 'CRUSHED_STANDING_ROOM_ONLY', 'FULL', 'NOT_ACCEPTING_PASSENGERS'];
const NAV = ['Under way', 'At anchor', 'Not under command', 'Restricted maneuverability', 'Constrained by draft', 'Moored', 'Aground', 'Fishing', 'Under sail'];
