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
 * polls, every thirty seconds from 12:58 to 17:59 -- just in the other shape.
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
 * `--shift` moves every frame along the time axis, and the parade needs it. The capture machine
 * was running on UTC-7 while Vancouver was on UTC-8, so the wall clock it showed -- and wrote
 * into the notes, and which Matt confirms is the right one, the procession passing Marinaside
 * at 14:32 -- is an hour ahead of what its epochs decode to in Vancouver. `--shift 3600` puts
 * the recording back under the clock it was kept by.
 *
 * It is not a fudge to make a picture line up, and there is a check that says so: unshifted the
 * capture reads 11:58-16:59 and stops 31 minutes short of the parade's end; shifted it reads
 * 12:58-17:59 and contains the whole of 14:00-17:30 with an hour to spare at the front. A
 * recording made to cover an event covers it.
 */
import Database from 'better-sqlite3';
import { gzipSync } from 'node:zlib';
import { existsSync } from 'node:fs';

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
    Math.round(e.heading ?? -1), +(e.speed ?? 0).toFixed(1), e.label ?? '', String(e.props?.color ?? '')]);
}

const ts = [...frames.keys()].sort((a, b) => a - b);
const when = (s) => new Date(s * 1000).toLocaleString('en-CA', { timeZone: 'America/Vancouver', hour12: false });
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
