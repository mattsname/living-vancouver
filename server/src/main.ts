import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { createReadStream, existsSync, readFileSync, statSync, type Stats } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';
import { brotliCompressSync, constants, gunzipSync, gzip, gzipSync } from 'node:zlib';
import { promisify } from 'node:util';
import { CENTER, inBounds, type Entity } from '../../shared/model.ts';
import { toLat as toLatLocal, toLon as toLonLocal } from '../../shared/geo.ts';
import { Busy, BodyCache, clientKey, Gate, RateLimiter } from './core/guard.ts';
import { installLog } from './core/log.ts';
import { startWatchdog } from './core/watchdog.ts';
import { Streams } from './core/stream.ts';
import { Db } from './core/db.ts';
import { loadEnv } from './core/env.ts';
import { loadAdapters, loadRegistry, ROOT } from './core/load.ts';
import { Runner } from './core/runtime.ts';
import { Store } from './core/store.ts';
import { userAgent } from './core/http.ts';
import { Intelligence } from './intel/engine.ts';
import { Recorder } from './record/recorder.ts';

loadEnv(); installLog(); startWatchdog();
const gz = promisify(gzip);
const PORT = +(process.env.PORT ?? 8787), HOST = process.env.HOST ?? '0.0.0.0';
const DATA = join(ROOT, process.env.DATA_DIR ?? 'data');
const FRAME_HOURS = +(process.env.FRAME_HOURS ?? 48), EVENT_DAYS = +(process.env.EVENT_DAYS ?? 30), FRAME_MS = 15000;

const store = new Store();
let db: Db | null = null;
try { db = new Db(join(DATA, 'living.db')); } catch (e) { console.error('history disabled:', e); }
/**
 * Kept events, in their own file because `living.db` is a rolling window and this is not.
 *
 * The prune below drops frames older than FRAME_HOURS, 48 by default, which is right for a
 * recording whose job is "what happened recently" and fatal for one whose job is "the
 * afternoon of the nineteenth". Imported into living.db, the parade survived until the next
 * prune tick and then quietly went, fifteen minutes later. So it lives here, nothing writes to
 * it at runtime, and `block` falls through to it for any five minutes the rolling window has
 * forgotten or never had. The slider's range stays the rolling window's, deliberately: an event
 * is reached by name, not by scrubbing back through days of nothing.
 */
let events: Db | null = null;
if (existsSync(join(DATA, 'events.db'))) {
  try { events = new Db(join(DATA, 'events.db'), true); console.log(`kept events: ${events.range().frames} frames`); }
  catch (e) { console.error('kept events unavailable:', e); }
}
/**
 * Named stretches of road, built by tools/corridors.py, with the roll-up cells each one covers
 * already worked out. Loaded once: the server should not be doing geometry per request, and the
 * cell grid is a recording detail nothing else needs to know about.
 */
let corridors: { glat: number; glon: number; corridors: { key: string; label: string; metres: number; line: [number, number][]; cells: [number, number][] }[] } | null = null;
try {
  if (existsSync(join(DATA, 'corridors.json'))) {
    corridors = JSON.parse(readFileSync(join(DATA, 'corridors.json'), 'utf8'));
    console.log(`${corridors!.corridors.length} corridors`);
  }
} catch (e) { console.error('corridors unavailable:', e); }

const registry = loadRegistry();
const skip = (process.env.DISABLE_ADAPTERS ?? '').split(',').filter(Boolean).map((s) => new RegExp(s.trim()));
const adapters = (await loadAdapters()).filter((a) => !skip.some((r) => r.test(a.id)));
const runners = adapters.map((a) => new Runner(a, store, db));
console.log(`${adapters.length} adapters, ${registry.length} registry records`);
// moving things first, everything else staggered so start-up is gentle on everyone
const startPolling = () => runners.sort((a, b) => a.adapter.intervalMs - b.adapter.intervalMs).forEach((r, i) => r.start(Math.min(i * 220, 20000)));
for (const a of adapters) if (!registry.some((r) => r.id === a.id)) console.warn(`adapter ${a.id} has no registry record`);

const intel = new Intelligence(store, db);

/** The long record, in its own file so it can be pruned, backed up and lost separately. */
let recorder: Recorder | null = null;
if ((process.env.RECORD ?? '1') !== '0') {
  try {
    recorder = new Recorder(store, join(DATA, process.env.RECORD_DB ?? 'transit-log.db'), {
      intervalMs: +(process.env.RECORD_INTERVAL_MS ?? 30e3),
      rawDays: +(process.env.RECORD_RAW_DAYS ?? 7),
      heartbeatMs: +(process.env.RECORD_HEARTBEAT_MS ?? 600e3),
    }).start();
    console.log(`recording transit to ${process.env.RECORD_DB ?? 'transit-log.db'}, ${process.env.RECORD_RAW_DAYS ?? 7} days of raw rows`);
    // the delay model reads the roll-up and takes over from its placeholder on its own
    (await import('./transit/delay-model.ts')).useLog(recorder.log);
  } catch (e) { console.error('transit log disabled:', e); }
}

const seen = new Map<string, string>();
const safe = (name: string, fn: () => void) => () => { try { fn(); } catch (e) { console.error(`${name}:`, e); } };
const timers = [
  setInterval(safe('flush', () => store.flush()), 1000),
  setInterval(safe('sweep', () => { store.sweep(); runners.forEach((r) => r.checkStale()); }), 10000),
  setInterval(safe('frame', () => db?.writeFrame(store)), FRAME_MS),
  setInterval(safe('events', () => db?.writeEvents(store, seen)), 60000),
  setInterval(safe('prune', () => db?.prune(FRAME_HOURS, EVENT_DAYS)), 15 * 60e3),
  setInterval(safe('intel', () => intel.tick()), 20000),
];
setTimeout(safe('intel', () => intel.tick()), 15000);

// ---------------------------------------------------------------- protection
const TRUST = process.env.TRUST_PROXY ?? '';
const limiter = new RateLimiter(), heavy = new Gate(2, 12), relay = new Gate(4, 24), blocks = new BodyCache(24e6);
setInterval(() => limiter.prune(), 60000);
const streams = new Streams(store, +(process.env.MAX_CLIENTS ?? 400), +(process.env.MAX_STREAMS_PER_IP ?? 8));
const tally = { req: 0, limited: 0, err: 0 };
/** [tokens per second, burst] per visitor. Sized so an enthusiastic person never notices. */
const LIMITS = { tiles: [60, 2500], page: [5, 60], api: [3, 40], history: [2, 30], lookup: [0.5, 12], stream: [0.2, 12] } as const;
const allow = (k: string, c: keyof typeof LIMITS) => limiter.take(c + k, LIMITS[c][0], LIMITS[c][1]);
const tooMany = (res: ServerResponse, s = 10) => { tally.limited++; res.writeHead(429, { 'retry-after': String(s), 'cache-control': 'no-store', 'content-type': 'application/json' }).end('{"error":"slow down"}'); };
setInterval(() => { const ok = runners.filter((r) => r.health.state === 'ok').length; console.log(`status viewers=${streams.size} peak=${streams.peak} sources=${ok}/${runners.filter((r) => r.health.state !== 'dormant').length} entities=${store.entities.size} events=${store.events.size} req=${tally.req} limited=${tally.limited} err=${tally.err} streamMB=${(streams.sent / 1e6).toFixed(1)} rss=${Math.round(process.memoryUsage().rss / 1e6)}MB`); tally.req = tally.limited = tally.err = 0; streams.sent = 0; streams.peak = streams.size; }, 10 * 60e3);

// ---------------------------------------------------------------- http
const MIME: Record<string, string> = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.webp': 'image/webp', '.woff2': 'font/woff2', '.bin': 'application/octet-stream', '.ico': 'image/x-icon', '.webmanifest': 'application/manifest+json',
};
function send(req: IncomingMessage, res: ServerResponse, body: unknown, status = 200, cache = 'no-store') {
  const s = Buffer.from(JSON.stringify(body)), gz = s.length > 1200 && /\bgzip\b/.test(String(req.headers['accept-encoding'] ?? ''));
  res.writeHead(status, { 'content-type': 'application/json', 'cache-control': cache, 'x-content-type-options': 'nosniff', ...(gz ? { 'content-encoding': 'gzip' } : {}) });
  res.end(gz ? gzipSync(s, { level: 5 }) : s);
}
const DIST = join(ROOT, 'dist'), PUB = join(ROOT, 'web/public');
/** Files never change under a running server, so their stats (and brotli of small text) are cached. */
const stats = new Map<string, Stats | null>(); const brs = new Map<string, Buffer>(); const tiles = new BodyCache(+(process.env.TILE_CACHE_MB ?? 96) * 1e6);
const stat = (p: string) => { let x = stats.get(p); if (x === undefined) { try { x = statSync(p); if (!x.isFile()) x = null; } catch { x = null; } if (stats.size > 20000) stats.clear(); stats.set(p, x); } return x; };
const SECURITY = { 'x-content-type-options': 'nosniff', 'referrer-policy': 'strict-origin-when-cross-origin', 'permissions-policy': 'camera=(), microphone=(), geolocation=()', 'x-frame-options': 'SAMEORIGIN' };
const CSP = "default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self'; font-src 'self' data:; connect-src 'self' https://cloudflareinsights.com; frame-ancestors 'self'; base-uri 'none'; form-action 'none'";
/** Absolute URLs for link previews need the public address. */
const PUBLIC_URL = (process.env.PUBLIC_URL ?? '').replace(/\/+$/, '');
let indexHtml: Buffer | null = null;
function index(req: IncomingMessage, res: ServerResponse) {
  indexHtml ??= Buffer.from(readFileSync(join(DIST, 'index.html'), 'utf8').replaceAll('%PUBLIC_URL%', PUBLIC_URL));
  res.writeHead(200, { ...SECURITY, 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-cache', 'content-security-policy': CSP, 'content-length': String(indexHtml.length) }); res.end(req.method === 'HEAD' ? undefined : indexHtml);
}
function file(req: IncomingMessage, res: ServerResponse, u: URL) {
  let rel = ''; try { rel = normalize(decodeURIComponent(u.pathname)).replace(/^([/\\])+/, ''); } catch { res.writeHead(400).end(); return; }
  if (rel.includes('\0') || rel.split(/[/\\]/).includes('..')) { res.writeHead(400).end(); return; }
  const city = rel.startsWith('city/'), key = clientKey(req, TRUST); if (!allow(key, city || rel.startsWith('assets/') ? 'tiles' : 'page')) return tooMany(res);
  if (rel === '' || rel === 'index.html') return stat(join(DIST, 'index.html')) ? index(req, res) : void res.writeHead(503, { 'content-type': 'text/plain' }).end('not built yet: npm run build');
  for (const root of city ? [PUB] : [DIST]) for (const enc of ['gzip', ''] as const) {
    const f = join(root, rel), p = enc ? f + '.gz' : f; if (!p.startsWith(root)) continue; const st = stat(p); if (!st) continue;
    const tag = `"${st.size.toString(36)}-${Math.round(st.mtimeMs).toString(36)}"`, versioned = rel.startsWith('assets/') || (city && u.searchParams.has('v'));
    const head: Record<string, string> = { ...SECURITY, 'content-type': MIME[extname(f)] ?? 'application/octet-stream', etag: tag, 'accept-ranges': 'none', 'cache-control': versioned ? 'public, max-age=31536000, immutable' : rel === 'city/meta.json' ? 'public, max-age=60, must-revalidate' : 'public, max-age=3600' };
    if (req.headers['if-none-match'] === tag) { res.writeHead(304, head).end(); return; }
    if (!enc && /\.(js|css|svg|json|webmanifest)$/.test(f) && st.size < 3e6 && /\bbr\b/.test(String(req.headers['accept-encoding'] ?? ''))) { let b = brs.get(p); if (!b) brs.set(p, (b = brotliCompressSync(readFileSync(p), { params: { [constants.BROTLI_PARAM_QUALITY]: 9 } }))); res.writeHead(200, { ...head, 'content-encoding': 'br', vary: 'accept-encoding', 'content-length': String(b.length) }); res.end(req.method === 'HEAD' ? undefined : b); return; }
    // video needs ranges for Safari
    const m = /^bytes=(\d+)-(\d*)$/.exec(String(req.headers.range ?? '')); if (!enc && m && extname(f) === '.mp4') { const a = +m[1], z = Math.min(m[2] ? +m[2] : st.size - 1, st.size - 1); if (a > z) { res.writeHead(416, { 'content-range': `bytes */${st.size}` }).end(); return; } res.writeHead(206, { ...head, 'accept-ranges': 'bytes', 'content-range': `bytes ${a}-${z}/${st.size}`, 'content-length': String(z - a + 1) }); if (req.method === 'HEAD') res.end(); else pipe(createReadStream(p, { start: a, end: z }), res); return; }
    res.writeHead(200, { ...head, ...(extname(f) === '.mp4' ? { 'accept-ranges': 'bytes' } : {}), ...(enc ? { 'content-encoding': 'gzip' } : {}), 'content-length': String(st.size) }); if (req.method === 'HEAD') { res.end(); return; }
    // small files go out from memory in one write, which is several times cheaper than a file stream under load
    if (st.size <= 400e3) { let b = tiles.get(p); if (b) { res.end(b); return; } const slot = p; readFile(slot).then((x) => { tiles.set(slot, x); res.end(x); }, () => res.destroy()); return; }
    pipe(createReadStream(p), res); return;
  }
  res.writeHead(404, { ...SECURITY, 'content-type': 'text/plain', 'cache-control': city ? 'public, max-age=60' : 'no-store' }).end('not found');
}
function pipe(s: ReturnType<typeof createReadStream>, res: ServerResponse) { s.on('error', () => res.destroy()); res.on('close', () => s.destroy()); s.pipe(res); }

/** Small response cache shared by every client so on-demand lookups never multiply upstream traffic. */
const memo = new Map<string, { at: number; v: Promise<unknown> }>();
function cached<T>(key: string, ttl: number, fn: () => Promise<T>): Promise<T> {
  const m = memo.get(key); if (m && Date.now() - m.at < ttl) return m.v as Promise<T>;
  const v = fn(); memo.delete(key); memo.set(key, { at: Date.now(), v }); v.catch(() => memo.delete(key));
  while (memo.size > 160) memo.delete(memo.keys().next().value!);
  return v;
}
let predictBudget = 3; setInterval(() => { predictBudget = Math.min(3, predictBudget + 1); }, 20000);

const num = (v: string | null, d: number) => { const n = Number(v); return v && Number.isFinite(n) ? n : d; };
async function api(req: IncomingMessage, res: ServerResponse, u: URL) {
  const q = u.searchParams;
  const key = clientKey(req, TRUST), P = u.pathname, cls = P === '/api/stream' ? 'stream' : P.startsWith('/api/history/') || P === '/api/snapshot' ? 'history' : P === '/api/predictions' || P === '/api/img' ? 'lookup' : 'api';
  if (P !== '/api/health' && !allow(key, cls)) return tooMany(res);
  switch (u.pathname) {
    case '/api/stream': if (streams.open(req, res, key) === 'full') tooMany(res, 30); return;
    case '/api/snapshot': { const raw = streams.snapshot().raw; return body(res, await cachedBody('snap', 2000, () => gz(raw, { level: 4 })), 'no-store'); }
    case '/api/health': {
      const up = runners.filter((r) => r.health.state === 'ok').length;
      return send(req, res, { ok: up > 0, sources: { ok: up, total: runners.length }, entities: store.entities.size, events: store.events.size, viewers: streams.size, uptimeS: Math.round(process.uptime()), rssMb: Math.round(process.memoryUsage().rss / 1e6) });
    }
    case '/api/sources': {
      return body(res, await cachedBody('sources', 10000, () => {
        const past = new Map((db?.health() ?? []).map((h) => [h.id, h]));
        return gz(JSON.stringify(registry.map((r) => { const h = store.health.get(r.id), p = past.get(r.id); return { ...r, health: h ?? null, lastSuccess: h?.lastSuccess ?? p?.last_success ?? null, reliability: p && p.ok + p.fail ? p.ok / (p.ok + p.fail) : null }; })));
      }), 'public, max-age=10');
    }
    case '/api/near': {
      const lat = num(q.get('lat'), NaN), lon = num(q.get('lon'), NaN), r = Math.min(num(q.get('r'), 800), 5000);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) return send(req, res, { error: 'lat, lon required' }, 400);
      return send(req, res, { entities: store.entityIndex.near(lat, lon, r).slice(0, 60).map((x) => ({ ...x.v, d: Math.round(x.d) })), events: store.eventIndex.near(lat, lon, r).slice(0, 60).map((x) => ({ ...x.v, d: Math.round(x.d) })) });
    }
    case '/api/history/range': {
      // `events` versions the kept-event file. Block bodies cache for a day, which is right for
      // a recording that never changes and wrong for one that gets rebuilt: a corrected
      // events.db was invisible to anyone who had already scrubbed through it. The client
      // appends this to its block requests, so rebuilding the file changes the URL.
      const ev = events ? statSync(join(DATA, 'events.db')).mtimeMs : 0;
      return send(req, res, db ? { ...db.range(), events: Math.round(ev), density: await cached('density', 60000, async () => db!.density()) } : { from: 0, to: 0, frames: 0, events: 0, density: [] });
    }
    case '/api/history/block': {
      // whole five-minute blocks: identical for everyone, so the CDN and a small cache absorb replays
      const b = num(q.get('b'), NaN), end = (b + 1) * 300e3; if (!db || !Number.isInteger(b) || b < 5e6 || b > 2e7) return send(req, res, { error: 'bad block' }, 400);
      const closed = end < Date.now() - 20e3, k = `b${b}${closed ? '' : ':' + Math.floor(Date.now() / 15000)}`; let out = blocks.get(k);
      if (!out) { out = await heavy.run(async () => { const hit = blocks.get(k); if (hit) return hit; let f = db!.block(b); if (!f.length && events) f = events.block(b); return gz('[' + f.map((x) => `{"t":${x.t * 1000},"rows":${gunzipSync(x.body).toString()}}`).join(',') + ']', { level: 5 }); }); blocks.set(k, out); }
      return body(res, out, closed ? 'public, max-age=86400' : 'public, max-age=10');
    }
    case '/api/history/context': {
      const t = Math.floor(num(q.get('t'), Date.now()) / 300e3) * 300e3;
      return body(res, await cachedBody('ctx' + t, 60000, () => heavy.run(() => gz(JSON.stringify({ env: db?.envAt(t) ?? [], events: [], obs: db?.obsBetween(t - 3600e3, t + 300e3) ?? [] })))), 'public, max-age=60');
    }
    case '/api/predictions': {
      const id = q.get('stop') ?? '';
      if (!/^[\w.-]{1,40}$/.test(id)) return send(req, res, { error: 'bad stop' }, 400);
      const r = runners.find((x) => x.adapter.id === 'mbta-vehicles'); if (!r) return send(req, res, []);
      const hit = memo.get('p:' + id);
      if (!(hit && Date.now() - hit.at < 25000) && predictBudget <= 0) return send(req, res, { error: 'busy' }, 429);
      const { stopPredictions } = await import('./adapters/transit/_predictions.ts');
      return send(req, res, await cached('p:' + id, 25000, () => { predictBudget--; return stopPredictions(r.ctx, id); }));
    }
    case '/api/trip': {
      // the route one selected bus is working, with its stops. Immutable per trip for the life
      // of a signup period, so it caches hard.
      const id = q.get('id') ?? '';
      if (!/^[\w.:-]{1,60}$/.test(id)) return send(req, res, { error: 'bad trip' }, 400);
      const { tripShape } = await import('./transit/shapes.ts');
      const s = tripShape(id, process.env.DATA_DIR ?? 'data');
      if (!s) return send(req, res, { error: 'unknown trip' }, 404, 'public, max-age=300');
      return send(req, res, s, 200, 'public, max-age=86400');
    }
    case '/api/plan': {
      const [a, b] = ['from', 'to'].map((k) => (q.get(k) ?? '').split(',').map(Number));
      if (a.length !== 2 || b.length !== 2 || [...a, ...b].some((v) => !Number.isFinite(v))) return send(req, res, { error: 'from and to must be lat,lon' }, 400);
      if (!inBounds(a[0], a[1], 0.08) || !inBounds(b[0], b[1], 0.08)) return send(req, res, { error: 'outside the city' }, 400);
      const at = Math.min(Math.max(num(q.get('at'), Date.now()), Date.now() - 6 * 3600e3), Date.now() + 7 * 86400e3);
      // `by` asks the other question: not "when do I get there if I go now" but "when must I
      // leave to be there then", which is the one that matters when something starts at a time
      const by = q.get('by') ? Math.min(Math.max(num(q.get('by'), 0), Date.now() - 6 * 3600e3), Date.now() + 7 * 86400e3) : 0;
      const key = `pl:${a.map((v) => v.toFixed(4))}>${b.map((v) => v.toFixed(4))}@${by ? 'by' + Math.floor(by / 60e3) : Math.floor(at / 60e3)}`;
      return send(req, res, await cached(key, 45e3, async () => heavy.run(async () => {
        const { plan, planArriveBy } = await import('./transit/plan.ts');
        const { chance } = await import('./transit/delay-model.ts');
        const t0 = performance.now();
        const dataDir = process.env.DATA_DIR ?? 'data';
        const j = by ? planArriveBy(a[0], a[1], b[0], b[1], by, dataDir) : plan(a[0], a[1], b[0], b[1], at, dataDir);
        if (!j) return { error: by ? 'nothing gets there in time' : 'no journey found', ms: Math.round(performance.now() - t0) };
        return { ...j, by: by || undefined, chance: chance(j.legs, j.arrive), ms: Math.round(performance.now() - t0) };
      })), 200, 'public, max-age=30');
    }
    /**
     * How late the buses were on one named stretch of road, hour by hour, against the city at
     * the same hours. The comparison is the point: a closure is invisible in the city-wide
     * figure -- the parade Saturday reads quieter than the Friday before it -- and only shows
     * when a corridor is set against its own surroundings.
     */
    case '/api/corridor': {
      if (!corridors || !recorder) return send(req, res, { error: 'no corridor data' }, 503);
      const key = q.get('key') ?? '';
      if (!key) return send(req, res, corridors.corridors.map((c) => ({ key: c.key, label: c.label, metres: c.metres, line: c.line })), 200, 'public, max-age=3600');
      const c = corridors.corridors.find((x) => x.key === key);
      if (!c) return send(req, res, { error: 'unknown corridor' }, 404);
      const from = num(q.get('from'), Date.now() - 7 * 86400e3), to = num(q.get('to'), Date.now());
      const ck = `co:${key}:${Math.floor(from / 3600e3)}:${Math.floor(to / 3600e3)}`;
      return send(req, res, await cached(ck, 60e3, async () => heavy.run(async () => {
        const { vanParts } = await import('../../shared/time.ts');
        const log = recorder!.log.db;
        const where = c.cells.map(() => '(glat=? and glon=?)').join(' or ');
        const args = c.cells.flat();
        const days = new Set<string>();
        for (let t = from; t <= to + 3600e3; t += 3600e3) { const v = vanParts(t); days.add(`${v.y}-${String(v.mo + 1).padStart(2, '0')}-${String(v.day).padStart(2, '0')}`); }
        const dl = [...days].sort();
        const inDays = dl.map(() => '?').join(',');
        const here = log.prepare(`select day, hour, sum(n) n, cast(avg(p50) as int) p50, cast(avg(p90) as int) p90
          from roll_cell where day in (${inDays}) and (${where}) group by day, hour order by day, hour`).all(...dl, ...args) as any[];
        const city = log.prepare(`select day, hour, sum(n) n, cast(avg(p50) as int) p50
          from roll_cell where day in (${inDays}) group by day, hour`).all(...dl) as any[];
        const cm = new Map(city.map((r) => [`${r.day}|${r.hour}`, r]));
        return {
          key: c.key, label: c.label, metres: c.metres, cells: c.cells.length, line: c.line,
          hours: here.map((r) => {
            const o = cm.get(`${r.day}|${r.hour}`);
            // `excess` is the number to read. A ratio misbehaves exactly where it matters: on
            // the parade day 11:00 reads 4.8x off 106 s against 22 s, larger than 13:00's 3.9x
            // off 224 s against 57 s, and noon goes negative because the corridor was running
            // early. Seconds above the city at the same hour has none of that -- the parade
            // afternoon reads +167, +143, +116, +110, +72 with -52 before it and -96 after.
            return { day: r.day, hour: r.hour, n: r.n, p50: r.p50, p90: r.p90, cityP50: o?.p50 ?? null,
              excess: o?.p50 == null ? null : r.p50 - o.p50,
              ratio: o && o.p50 > 30 ? +(r.p50 / o.p50).toFixed(2) : null };
          }),
        };
      })), 200, 'public, max-age=60');
    }
    case '/api/disruption': {
      // no id: the list a visitor chooses from. With one: the model's answer, all simulated.
      const { CLOSURES, simulate } = await import('./transit/disruption.ts');
      const id = q.get('id') ?? '';
      if (!id) return send(req, res, CLOSURES, 200, 'public, max-age=600');
      if (!/^[\w-]{1,32}$/.test(id)) return send(req, res, { error: 'bad closure' }, 400);
      const hour = Math.min(23, Math.max(0, Math.round(num(q.get('hour'), new Date().getHours()))));
      const c = CLOSURES.find((x) => x.id === id);
      if (!c) return send(req, res, { error: 'unknown closure' }, 404);
      // The bike and scooter supply near the closure is the one measured input to the model.
      // Sampled at every vertex of the closed segment, not just its middle, because the middle
      // of the Lions Gate is open water and a closure is only as cut off as its ends.
      const near = { docks: 0, bikes: 0, loose: 0 };
      const counted = new Set<string>();
      for (const [x, z] of c.line) for (const e of store.entityIndex.near(toLatLocal(z), toLonLocal(x), 1800)) {
        const v = e.v as Entity;
        if (v.kind !== 'bikeshare' || counted.has(v.id)) continue;
        counted.add(v.id);
        if (v.props.capacity != null) { near.docks++; near.bikes += Number(v.props.bikes) || 0; } else near.loose++;
      }
      return send(req, res, await cached(`sim:${id}:${hour}:${Math.floor(Date.now() / 120e3)}`, 120e3, async () =>
        heavy.run(async () => simulate(id, hour, near, process.env.DATA_DIR ?? 'data') ?? { error: 'the timetable is not baked' })), 200, 'public, max-age=60');
    }
    case '/api/disruption/measure': {
      const { measure } = await import('./transit/disruption.ts');
      const hours = Math.min(72, Math.max(1, Math.round(num(q.get('hours'), 6))));
      const to = Date.now(), from = to - hours * 3600e3;
      return send(req, res, await cached(`meas:${hours}:${Math.floor(to / 300e3)}`, 300e3, async () => measure(recorder?.log ?? null, from, to)), 200, 'public, max-age=120');
    }
    case '/api/ferry': {
      // the line a BC Ferries ship follows and when the next one leaves. The timetable moves,
      // so this is cached for a minute rather than a day like a bus trip.
      const id = q.get('route') ?? '';
      if (!/^[\w.:-]{1,24}$/.test(id)) return send(req, res, { error: 'bad route' }, 400);
      const { ferryRoute } = await import('./transit/ferries.ts');
      const r = await cached('f:' + id, 60000, async () => ferryRoute(id, Date.now(), process.env.DATA_DIR ?? 'data'));
      if (!r) return send(req, res, { error: 'unknown route' }, 404, 'public, max-age=300');
      return send(req, res, r, 200, 'public, max-age=60');
    }
    case '/api/record': {
      if (!recorder) return send(req, res, { running: false, reason: 'RECORD=0 or the log could not be opened' });
      return send(req, res, await cached('record', 20000, async () => recorder!.status()), 200, 'public, max-age=20');
    }
    case '/api/img': return image(req, res, q);
  }
  send(req, res, { error: 'not found' }, 404);
}

const cachedBody = (k: string, ttl: number, fn: () => Promise<Buffer>) => cached('body:' + k, ttl, fn);
const body = (res: ServerResponse, b: Buffer, cache: string) => { res.writeHead(200, { ...SECURITY, 'content-type': 'application/json', 'content-encoding': 'gzip', 'content-length': String(b.length), 'cache-control': cache }); res.end(b); };

/** Image relay for radar frames and cameras. Only URLs that live data already references are allowed. */
async function image(req: IncomingMessage, res: ServerResponse, q: URLSearchParams) {
  const url = q.get('u') ?? '';
  if (!allowedImage(url)) return send(req, res, { error: 'not allowed' }, 403);
  try {
    const { type, body } = await cached('i:' + url, 60000, () => relay.run(async () => {
      const r = await fetch(url, { signal: AbortSignal.timeout(15000), headers: { 'user-agent': userAgent() }, redirect: 'error' });
      const type = r.headers.get('content-type') ?? '';
      if (!r.ok || !/^image\/(png|jpe?g|gif|webp)/.test(type)) throw new Error('upstream ' + r.status);
      const body = Buffer.from(await r.arrayBuffer()); if (body.length > 6e6) throw new Error('too large');
      return { type, body };
    }));
    res.writeHead(200, { 'content-type': type, 'cache-control': 'public, max-age=60', 'x-content-type-options': 'nosniff' }).end(body);
  } catch { res.writeHead(502).end(); }
}
let imgAt = 0, imgSet = new Set<string>(), imgPrefix: string[] = [];
function allowedImage(url: string) {
  if (!url.startsWith('https://')) return false;
  if (Date.now() - imgAt > 15000) {
    imgAt = Date.now(); imgSet = new Set(); imgPrefix = [];
    for (const e of store.entities.values() as Iterable<Entity>) if (typeof e.props.image === 'string') imgSet.add(e.props.image);
    const r: any = store.envs.get('radar')?.value;
    if (r) { if (r.url) imgSet.add(r.url); for (const f of r.frames ?? []) if (f.url) imgSet.add(f.url); for (const u of [r.template, r.url, ...(r.frames ?? []).map((f: any) => f.url)]) { const i = typeof u === 'string' ? u.indexOf('{') : -1; if (i > 12) imgPrefix.push(u.slice(0, i)); } }
  }
  return imgSet.has(url) || imgPrefix.some((p) => url.startsWith(p) && !url.includes('..'));
}

const server = createServer({ keepAliveTimeout: 65000, headersTimeout: 15000, requestTimeout: 20000, maxHeaderSize: 16384 }, (req, res) => {
  tally.req++; let u: URL; try { u = new URL(req.url ?? '/', 'http://x'); } catch { res.writeHead(400).end(); return; }
  if (req.method !== 'GET' && req.method !== 'HEAD') { res.writeHead(405).end(); return; }
  const fail = (e: unknown) => { if (e instanceof Busy) return res.headersSent ? void res.destroy() : tooMany(res, 5); tally.err++; console.error(u.pathname, e); if (!res.headersSent) send(req, res, { error: 'internal' }, 500); else res.destroy(); };
  if (u.pathname.startsWith('/api/')) api(req, res, u).catch(fail); else try { file(req, res, u); } catch (e) { fail(e); }
});
server.maxConnections = +(process.env.MAX_CONNECTIONS ?? 2000); server.on('clientError', (_e, sock) => { if (sock.writable) sock.end('HTTP/1.1 400 Bad Request\r\nconnection: close\r\n\r\n'); });
// own the port before polling: a second copy must never query every source twice
server.on('error', (e) => { console.error('cannot serve:', e); process.exit(1); });
server.listen(PORT, HOST, () => { console.log(`Living Vancouver server on http://localhost:${PORT}`); startPolling(); });

process.on('unhandledRejection', (e) => console.error('unhandled', e));
let faults = 0; setInterval(() => { faults = 0; }, 60000).unref();
process.on('uncaughtException', (e) => { console.error('uncaught', e); if (++faults > 20) process.exit(1); }); // repeated faults: let the supervisor start clean
let closing = false;
for (const s of ['SIGINT', 'SIGTERM'] as const) process.on(s, () => {
  if (closing) process.exit(0); closing = true;
  runners.forEach((r) => r.stop()); timers.forEach(clearInterval);
  safe('final', () => { db?.writeEvents(store, seen); db?.close(); })();
  safe('record', () => { recorder?.stop(); recorder?.log.close(); })();
  streams.closeAll(); server.closeIdleConnections(); server.close(() => process.exit(0)); setTimeout(() => process.exit(0), 1500);
});
