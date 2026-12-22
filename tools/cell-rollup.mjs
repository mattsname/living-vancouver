#!/usr/bin/env node
/**
 * Raw transit rows -> delay rolled up by place and hour, before the raw rows prune.
 *
 *   node tools/cell-rollup.mjs [--db data/transit-log.db] [--from 2026-12-17] [--to 2026-12-22] [--dry]
 *
 * WHY THIS EXISTS, which is the whole point of it:
 *
 * The existing roll-up is by route and hour, and a route wanders across the city. Asked whether
 * the MLS Cup parade disrupted anything, the route roll-up says no -- 19 December reads 43 to
 * 70 seconds of mean delay through the afternoon where the Friday before reads 146 to 326. A
 * kilometre of closed boulevard averaged across two hundred routes is invisible next to a
 * normal commuter peak. The field notes found +112 s on Pacific Boulevard because they looked
 * only at Pacific Boulevard.
 *
 * So this rolls delay up by *where it happened* instead. Any corridor can then be asked about
 * afterwards by naming the cells it passes through, without having to decide the corridors now
 * and without touching the raw rows again -- which matters, because they prune after seven days
 * and four of the six recorded days are already more than half gone.
 *
 * WHERE THE DELAY COMES FROM. `veh` has positions and no delay; `tu` has delay and no position.
 * They share a vehicle id, so each trip update is placed at wherever that vehicle was nearest in
 * time, within TOLERANCE. `veh.spd` is always null -- TransLink does not publish speed -- so
 * delay is the only measure available, and a road that has shut shows up as buses arriving late
 * rather than as buses moving slowly.
 *
 * The grid is half the bin the micro table uses, about 150 m, which puts three to eight cells
 * along a city block's worth of closure. Hour by hour so the join stays in memory: roughly sixty
 * thousand positions and fifty thousand updates per hour, rather than thirteen million at once.
 */
import Database from 'better-sqlite3';
import { existsSync } from 'node:fs';
import { vanParts } from '../shared/time.ts';

const args = process.argv.slice(2);
const flag = (n, d) => { const i = args.indexOf('--' + n); return i < 0 ? d : args[i + 1]; };
const dry = args.includes('--dry');
const path = flag('db', 'data/transit-log.db');
if (!existsSync(path)) { console.error(`no such database: ${path}`); process.exit(2); }

/** Half of recorder.ts's LAT_BIN/LON_BIN: about 150 m at this latitude. In units of 1e-5 deg. */
const GLAT = 135, GLON = 205;
/** How far from a trip update, in seconds, a position may be and still be called its place. */
const TOLERANCE = 180;

const db = new Database(path);
db.pragma('journal_mode = WAL');
db.exec(`create table if not exists roll_cell(
  day text, hour integer, glat integer, glon integer,
  n integer, p50 integer, p90 integer, late5 integer, early integer,
  primary key(day, hour, glat, glon)) without rowid`);

const span = db.prepare('select min(t) a, max(t) b from tu where delay is not null').get();
if (!span.a) { console.error('no trip updates with a delay'); process.exit(1); }
const dayOf = (s) => { const v = vanParts(s * 1000); return `${v.y}-${String(v.mo + 1).padStart(2, '0')}-${String(v.day).padStart(2, '0')}`; };
console.log(`${path}: trip updates from ${dayOf(span.a)} to ${dayOf(span.b)}`);

const from = flag('from', dayOf(span.a)), to = flag('to', dayOf(span.b));
const hours = [];
for (let t = Math.floor(span.a / 3600) * 3600; t <= span.b; t += 3600) {
  const v = vanParts(t * 1000);
  const day = `${v.y}-${String(v.mo + 1).padStart(2, '0')}-${String(v.day).padStart(2, '0')}`;
  if (day >= from && day <= to) hours.push({ t, day, hour: v.h });
}
console.log(`${hours.length} hours to roll, ${from} to ${to}`);

const qVeh = db.prepare('select t, id, lat, lon from veh where t >= ? and t < ? and lat is not null');
const qTu = db.prepare('select t, veh, delay from tu where t >= ? and t < ? and delay is not null and veh is not null');
const put = db.prepare('insert or replace into roll_cell values(?,?,?,?,?,?,?,?,?)');

const pct = (a, p) => a[Math.min(a.length - 1, Math.floor(a.length * p))];
let wrote = 0, placed = 0, orphan = 0;

for (const { t, day, hour } of hours) {
  // every position this hour, by vehicle, in time order
  const byVeh = new Map();
  for (const r of qVeh.all(t - TOLERANCE, t + 3600 + TOLERANCE)) {
    let a = byVeh.get(r.id); if (!a) byVeh.set(r.id, (a = []));
    a.push(r);
  }
  for (const a of byVeh.values()) a.sort((x, y) => x.t - y.t);

  // each delay reading, placed where its vehicle was
  const cells = new Map();
  for (const u of qTu.all(t, t + 3600)) {
    const a = byVeh.get(u.veh);
    if (!a) { orphan++; continue; }
    // nearest in time: the list is short, and a scan beats a binary search's edge cases here
    let best = null, bd = Infinity;
    for (const p of a) { const d = Math.abs(p.t - u.t); if (d < bd) { bd = d; best = p; } else if (p.t > u.t) break; }
    if (!best || bd > TOLERANCE) { orphan++; continue; }
    placed++;
    const k = `${Math.round(best.lat / GLAT)},${Math.round(best.lon / GLON)}`;
    let c = cells.get(k); if (!c) cells.set(k, (c = []));
    c.push(u.delay);
  }

  // one transaction per hour, not per row: the recorder is writing to this database while we
  // read it, and 828,000 implicit transactions would take the write lock 828,000 times
  const flush = db.transaction(() => {
    for (const [k, list] of cells) {
      list.sort((x, y) => x - y);
      const [glat, glon] = k.split(',').map(Number);
      put.run(day, hour, glat, glon, list.length, pct(list, 0.5), pct(list, 0.9),
        list.filter((d) => d > 300).length, list.filter((d) => d < -120).length);
    }
  });
  if (!dry) flush();
  wrote += cells.size;
}

console.log(`${placed.toLocaleString()} delay readings placed, ${orphan.toLocaleString()} had no position within ${TOLERANCE}s`);
console.log(dry ? `--dry: ${wrote.toLocaleString()} cell-hours would be written` : `wrote ${wrote.toLocaleString()} cell-hours`);
if (!dry) {
  const g = db.prepare('select count(*) n, count(distinct day) d, sum(n) r from roll_cell').get();
  console.log(`roll_cell now: ${g.n.toLocaleString()} rows over ${g.d} days, ${g.r.toLocaleString()} readings`);
}
