#!/usr/bin/env node
/**
 * An event capture -> history frames, so the playback slider reaches the afternoon.
 *
 *   node tools/event-frames.mjs events/2026-12-19-mls-cup-parade.db [--db data/events.db]
 *                              [--shift 3600] [--dry]
 *
 * The event capture and the rolling history are two different schemas written by two different
 * things. `tools/capture-event` keeps a `vehicles` table -- one row per vehicle per poll, with
 * the whole entity in `raw` -- because an event wants the delay basis and the trip id kept, and
 * it has to outlive the seven-day prune. The renderer's playback reads `frames`: one gzipped
 * array of [id, kind, lat, lon, alt, heading, speed, label, color] per second, which is the
 * smallest thing a scrubbing client can pull in five-minute blocks.
 *
 * The parade fell in a gap. The rolling recording stops at 19 December 03:33 and picks up again
 * whenever the server was next started, so scrubbing to two in the afternoon showed a crowd on
 * an empty street. Everything needed to fill it was already captured -- 148,729 rows over 603
 * polls, every thirty seconds from 13:58 to 18:59 -- just in the other shape.
 *
 * Nothing here invents a position. `raw` is the entity the server already had, so the heading,
 * speed and label written out are the ones that were recorded; what this does is re-shape and
 * re-key them. Idempotent, and it only ever writes seconds that the capture covers, so running
 * it twice is a no-op.
 *
 * It writes `data/events.db`, not `living.db`, and that is not tidiness. The server prunes
 * `frames` older than FRAME_HOURS -- 48 by default -- every fifteen minutes. The first import
 * went into living.db, worked, and was silently gone on the next prune tick, because the
 * parade is two days old and a rolling window is supposed to forget. `events.db` is never
 * pruned and nothing writes to it at runtime; the server falls through to it for any block the
 * rolling window does not have.
 *
 * `--shift` moves every frame along the time axis. **The parade does not need it.** It was once
 * used with 3600 here, on the strength of an experiment that had been misread: the capture was
 * compared against the server's own recording of the same afternoon and a one-hour offset came
 * out, but the file being compared had already had an hour added to it, so the measurement was
 * cancelling that shift rather than finding one. Re-run against the raw capture the answer is
 * zero -- median 0 m over 1,001 buses, against 4.6 km at plus or minus an hour.
 *
 * The capture's clock was right all along, which two other things agree with: its `ts` stamps
 * sit a median of 49 s from TransLink's own feed timestamps inside `raw`, and an hour-slow
 * machine would show about -3600 there. The flag stays because some other capture may need it,
 * and because a tool that can only be right by accident is worse than one that asks.
 */
import Database from 'better-sqlite3';
import { gzipSync } from 'node:zlib';
import { existsSync } from 'node:fs';
import { vanClock24, vanDayKey, vanZone } from '../shared/time.ts';

const args = process.argv.slice(2);
const src = args.find((a) => !a.startsWith('--'));
const flag = (n, d) => { const i = args.indexOf('--' + n); return i < 0 ? d : args[i + 1]; };
const dry = args.includes('--dry');
const out = flag('db', 'data/events.db');
const shift = Math.round(Number(flag('shift', 0)));
if (!Number.isFinite(shift)) { console.error('--shift wants a number of seconds'); process.exit(2); }
if (!src) { console.error('usage: event-frames.mjs <capture.db> [--db data/events.db] [--shift 3600] [--dry]'); process.exit(2); }
if (!existsSync(src)) { console.error(`no such database: ${src}`); process.exit(2); }

// the kinds the renderer's fleet draws; MOVING in shared/model.ts is the authority and this is
// the subset an event capture can contain
const MOVING = new Set(['bus', 'subway', 'lightrail', 'commuter', 'amtrak', 'silverline', 'shuttle', 'ferry', 'vessel', 'aircraft', 'helicopter']);

const cap = new Database(src, { readonly: true });
const rows = cap.prepare('select ts, raw from vehicles order by ts').all();
if (!rows.length) { console.error('the capture has no vehicle rows'); process.exit(1); }

// The capture polls every 30 s but each poll's rows share one `ts`, so a frame is a poll. The
// history keys frames by whole seconds, which is what `ts` already is.
const frames = new Map();
let skipped = 0, broken = 0;
for (const { ts, raw } of rows) {
  let e;
  try { e = JSON.parse(raw); } catch { broken++; continue; }
  if (!MOVING.has(e.kind) || typeof e.lat !== 'number' || typeof e.lon !== 'number') { skipped++; continue; }
  const t = Math.round(ts > 2e10 ? ts / 1000 : ts) + shift;
  let f = frames.get(t); if (!f) frames.set(t, (f = new Map()));
  // same shape and same rounding as Db.writeFrame, so a replayed frame is indistinguishable
  // from a recorded one -- which is the point: the client must not need to know the difference
  f.set(e.id, [e.id, e.kind, +e.lat.toFixed(5), +e.lon.toFixed(5), Math.round(e.alt ?? 0),
    Math.round(e.heading ?? -1), +(e.speed ?? 0).toFixed(1), e.label ?? '', String(e.props?.color ?? ''),
    String(e.props?.route ?? '')]);
}

const ts = [...frames.keys()].sort((a, b) => a - b);
// through shared/time.ts, not the platform: node 24 and node 22 disagree about this
// city by an hour, and a tool that prints the wrong one sends you looking in the wrong place
const when = (s) => `${vanDayKey(s * 1000)} ${vanClock24(s * 1000)} ${vanZone(s * 1000)}`;
console.log(`${rows.length.toLocaleString()} rows -> ${ts.length} frames, ${when(ts[0])} to ${when(ts.at(-1))}`
  + (shift ? `  (shifted ${shift > 0 ? '+' : ''}${shift / 3600} h)` : ''));
console.log(`  ${skipped.toLocaleString()} rows were not a moving kind, ${broken} would not parse`);
const counts = ts.map((t) => frames.get(t).size);
console.log(`  ${Math.min(...counts)}-${Math.max(...counts)} entities per frame, median ${counts.slice().sort((a, b) => a - b)[counts.length >> 1]}`);

const db = new Database(out);
// the one table a replay needs, in the shape core/db.ts gives it, so the server's own Db can
// open this file and `block()` works on it unchanged
db.exec('create table if not exists frames(t integer primary key, n integer, body blob)');
const had = db.prepare('select count(*) n from frames where t between ? and ?').get(ts[0], ts.at(-1)).n;
const range = db.prepare('select min(t) a, max(t) b from frames').get();
console.log(range.a ? `${out}: frames ${when(range.a)} to ${when(range.b)}; ${had} already inside the capture's window`
  : `${out}: empty, creating`);
if (dry) { console.log('--dry: nothing written'); process.exit(0); }

const put = db.prepare('insert or replace into frames values(?,?,?)');
let wrote = 0, bytes = 0;
db.transaction(() => {
  for (const t of ts) {
    const body = gzipSync(JSON.stringify([...frames.get(t).values()]), { level: 6 });
    put.run(t, frames.get(t).size, body); wrote++; bytes += body.length;
  }
})();
const after = db.prepare('select min(t) a, max(t) b, count(*) n from frames').get();
console.log(`wrote ${wrote} frames, ${(bytes / 1e6).toFixed(1)} MB gzipped`);
console.log(`${out} now spans ${when(after.a)} to ${when(after.b)}, ${after.n.toLocaleString()} frames`);
console.log(`to undo: delete from frames where t between ${ts[0]} and ${ts.at(-1)};`);
