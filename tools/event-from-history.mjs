#!/usr/bin/env node
/**
 * A window of the rolling recording -> a kept event.
 *
 *   node tools/event-from-history.mjs <history.db> --from 2026-12-19T13:49 --to 2026-12-19T18:00
 *                                     [--out data/events.db] [--tz America/Vancouver] [--dry]
 *
 * The other way to make an events.db is `event-frames.mjs`, from a capture taken on the day by
 * `tools/event-capture.py`. This one is better when it is available, and for the parade it was:
 *
 *                              coverage              entities per frame   cadence
 *   the laptop's capture       12:58-17:59           ~249, a box round     30 s
 *                                                    the route
 *   the server's own record    13:49-19:29           ~1,370, the whole     15 s
 *                                                    frame
 *
 * The capture was aimed at Pacific Boulevard -- 49.255-49.300N, -123.155 to -123.085W -- so it
 * has the parade and nothing else in the city. The server was recording everything, all the
 * time, on a machine whose clock is right. For a replay the server's record wins on every axis
 * except the fields the frame format drops anyway, and it needs no `--shift`.
 *
 * The catch is that it is rolling: FRAME_HOURS is 48, so this only works if somebody reaches
 * the history before it prunes. For the parade that was two days and about an hour of margin.
 * The capture remains the thing that does not expire, which is why both tools exist.
 */
import Database from 'better-sqlite3';
import { existsSync, mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

const args = process.argv.slice(2);
const src = args.find((a) => !a.startsWith('--'));
const flag = (n, d) => { const i = args.indexOf('--' + n); return i < 0 ? d : args[i + 1]; };
const dry = args.includes('--dry');
const out = flag('out', 'data/events.db');
const tz = flag('tz', 'America/Vancouver');
const from = flag('from'), to = flag('to');
if (!src || !from || !to) { console.error('usage: event-from-history.mjs <history.db> --from <local> --to <local> [--out data/events.db] [--tz ...] [--dry]'); process.exit(2); }
if (!existsSync(src)) { console.error(`no such database: ${src}`); process.exit(2); }

/**
 * A wall-clock string -> epoch seconds. A trailing `Z` means it is already UTC and the zone is
 * not consulted at all, which is the form to use when it matters.
 *
 * It matters because the platform can be wrong. Run inside the deployed container, Node reports
 * `GMT-07:00` for America/Vancouver in December 2026; on the machine this was written on, and
 * in the truth established by the parade's own measurements, it is `GMT-08:00`. The container's
 * tzdata has Vancouver on permanent daylight time. A window asked for in local time therefore
 * came out an hour early and stopped half an hour before the parade did, which is the kind of
 * mistake that looks like data simply not existing.
 */
function at(local) {
  const u = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)Z$/.exec(local);
  if (u) return Math.round(Date.UTC(+u[1], +u[2] - 1, +u[3], +u[4], +u[5]) / 1000);
  const m = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)$/.exec(local);
  if (!m) { console.error(`bad time: ${local} (want 2026-12-19T13:49, or 2026-12-19T21:45Z for UTC)`); process.exit(2); }
  const guess = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]);
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: tz, timeZoneName: 'longOffset' }).formatToParts(new Date(guess));
  const o = /GMT([+-])(\d\d):(\d\d)/.exec(parts.find((p) => p.type === 'timeZoneName')?.value ?? '');
  const off = o ? (o[1] === '-' ? -1 : 1) * (+o[2] * 60 + +o[3]) * 60000 : 0;
  return Math.round((guess - off) / 1000);
}

const a = at(from), b = at(to);
const when = (s) => new Date(s * 1000).toLocaleString('en-CA', { timeZone: tz, hour12: false });
const db = new Database(src, { readonly: true });
const rows = db.prepare('select t, n, body from frames where t between ? and ? order by t').all(a, b);
if (!rows.length) {
  const r = db.prepare('select min(t) a, max(t) b from frames').get();
  console.error(`nothing in that window. ${src} holds ${r.a ? `${when(r.a)} to ${when(r.b)}` : 'no frames'}`);
  console.error('a rolling recording prunes: see FRAME_HOURS, and tools/event-frames.mjs for the capture instead');
  process.exit(1);
}
const ents = rows.reduce((s, r) => s + r.n, 0), bytes = rows.reduce((s, r) => s + r.body.length, 0);
console.log(`${rows.length} frames, ${when(rows[0].t)} to ${when(rows.at(-1).t)}`);
console.log(`  ${Math.round(ents / rows.length)} entities per frame, ${(bytes / 1e6).toFixed(1)} MB gzipped`);
const gaps = rows.slice(1).map((r, i) => r.t - rows[i].t).sort((x, y) => x - y);
console.log(`  cadence: median ${gaps[gaps.length >> 1]} s, longest gap ${gaps.at(-1)} s`);
if (dry) { console.log('--dry: nothing written'); process.exit(0); }

mkdirSync(dirname(out), { recursive: true });
const o = new Database(out);
// the one table a replay needs, in core/db.ts's shape, so the server's Db opens this unchanged
o.exec('create table if not exists frames(t integer primary key, n integer, body blob)');
const had = o.prepare('select count(*) n from frames').get().n;
const put = o.prepare('insert or replace into frames values(?,?,?)');
o.transaction(() => { for (const r of rows) put.run(r.t, r.n, r.body); })();
const g = o.prepare('select min(t) a, max(t) b, count(*) n from frames').get();
console.log(`${out}: ${had} frames before, ${g.n} now, ${when(g.a)} to ${when(g.b)}`);
console.log(`to undo: delete from frames where t between ${a} and ${b};`);
