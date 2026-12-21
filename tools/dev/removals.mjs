/** Writes removals.json for the dev edit mode. Localhost only, and never part of the city.
 *
 *  The edit mode in the browser decides which buildings should not be there. A browser cannot
 *  write a file in the repository, so this listens on 127.0.0.1 and does it.
 *
 *  Deliberately a separate process rather than a route on server/src/main.ts. That server
 *  answers the public site, it is GET-only by design (`if (req.method !== 'GET' ...) 405` in
 *  main.ts), and the one thing it must never grow is a way to write to disk. Keeping the
 *  writer here means the public server's shape does not change at all, and that nothing can be
 *  written unless somebody has deliberately started this.
 *
 *    node tools/dev/removals.mjs            # then open the city on localhost and press shift+E
 *    REMOVALS_PORT=8799 node tools/dev/removals.mjs
 *
 *  Every save keeps the previous file as removals.json.bak, so an accidental confirmation is
 *  one `mv` away from being undone.
 */
import { createServer } from 'node:http';
import { copyFile, readFile, stat, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const FILE = join(ROOT, 'removals.json');
const PORT = Number(process.env.REMOVALS_PORT ?? 8799);
const HOST = '127.0.0.1';
const MAX = 1 << 20;
// Any page served from this machine over http, on any port. Not a set of hard-coded ports:
// that was the first version and it listed 5173 and $PORT, which meant the writer silently
// 403'd the moment two dev servers came up on 5180 and 5181 to compare two bakes -- a failure
// that looks from the browser like "nothing happened".
//
// Widening it costs nothing that was being protected. The server binds 127.0.0.1, so only
// something already running on this machine can reach it at all; the origin check is about
// which *page* may read the reply, and every page that can reach a loopback port is also on
// this machine. https is excluded because the dev server does not serve it and a page that
// claims to is not one of ours.
const LOCAL = /^http:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/;

// A save used to be a blind overwrite of the whole file, and the edit mode reads it exactly
// once when the page opens. So a tab left open from an earlier session held a stale list, and
// the next save silently replaced whatever was on disk with it. That is how two painted areas
// around Canada Place disappeared: the browser had loaded zero zones, named its first new one
// "area 1" from its own count, and wrote a file with the older two gone. They came back only
// because they had been committed the night before.
//
// The version is the file's mtime and size. The client is handed it on load and must send it
// back; if the file has moved on since, the save is refused rather than applied. Cheap, and it
// turns silent loss into a message.
const version = async () => {
  try { const s = await stat(FILE); return `${Math.round(s.mtimeMs)}-${s.size}`; }
  catch { return 'absent'; }
};

const cors = (res, origin) => {
  if (!LOCAL.test(origin)) return false;
  res.setHeader('access-control-allow-origin', origin);
  res.setHeader('access-control-allow-headers', 'content-type');
  res.setHeader('access-control-allow-methods', 'POST, OPTIONS');
  return true;
};

const server = createServer(async (req, res) => {
  const origin = req.headers.origin ?? '';
  if (!cors(res, origin)) { res.writeHead(403).end('origin not allowed'); return; }
  if (req.method === 'OPTIONS') { res.writeHead(204).end(); return; }
  // The edit mode asks for the running total on open. The dev server's publicDir is
  // web/static, so /removals.json is not served there and the file has to come from here.
  if (req.method === 'GET' && req.url === '/removals') {
    let doc = { buildings: [], zones: [] };
    try { doc = JSON.parse(await readFile(FILE, 'utf8')); } catch { /* no file yet */ }
    const v = await version();
    res.writeHead(200, { 'content-type': 'application/json', etag: v })
       .end(JSON.stringify({ ...doc, _version: v }));
    return;
  }
  if (req.method !== 'POST' || req.url !== '/removals') { res.writeHead(404).end(); return; }
  let body = '';
  for await (const c of req) {
    body += c;
    if (body.length > MAX) { res.writeHead(413).end(); req.destroy(); return; }
  }
  let doc;
  try { doc = JSON.parse(body); } catch { res.writeHead(400).end('not json'); return; }
  const now = await version();
  if (doc._version === undefined) {
    res.writeHead(400).end('missing _version — reload the page so it can read the current file');
    return;
  }
  if (doc._version !== now) {
    res.writeHead(409, { 'content-type': 'application/json' }).end(JSON.stringify({
      error: 'removals.json changed since this page loaded it; saving would discard that change',
      yours: doc._version, current: now,
    }));
    return;
  }
  const keys = [...new Set((doc.buildings ?? []).map(String))].filter((k) => /^[0-9a-f]{6,32}$/.test(k));
  if (keys.length !== (doc.buildings ?? []).length) {
    res.writeHead(400).end('keys must be hex'); return;
  }
  // Painted areas. Stored as lon/lat rings so they survive a change of frame -- a ring in local
  // metres would silently move if CENTER ever did. Validated here rather than trusted, because
  // this writes a file the bake then obeys: a ring outside the world, or one with two points in
  // it, would be a polygon the bake cannot use and would only fail hours later.
  const zones = [];
  for (const z of doc.zones ?? []) {
    const poly = (z.poly ?? []).map((p) => [Number(p[0]), Number(p[1])]);
    if (poly.length < 3 || poly.length > 2000) { res.writeHead(400).end('a zone needs 3 to 2000 points'); return; }
    if (poly.some(([lon, lat]) => !Number.isFinite(lon) || !Number.isFinite(lat) || Math.abs(lat) > 90 || Math.abs(lon) > 180)) {
      res.writeHead(400).end('zone points must be lon,lat'); return;
    }
    zones.push({
      id: String(z.id ?? '').slice(0, 40) || `zone-${zones.length + 1}`,
      name: String(z.name ?? '').slice(0, 80) || 'unnamed area',
      mode: z.mode === 'all' ? 'all' : 'generated',
      poly: poly.map(([lon, lat]) => [+lon.toFixed(6), +lat.toFixed(6)]),
    });
  }
  const out = {
    note: doc.note ?? 'Buildings the bake leaves out, by Overture id prefix.',
    buildings: keys.sort(),
    zones,
  };
  try {
    if (existsSync(FILE)) await copyFile(FILE, FILE + '.bak');
    await writeFile(FILE, JSON.stringify(out, null, 1) + '\n');
  } catch (e) {
    res.writeHead(500).end(String(e)); return;
  }
  console.log(`${new Date().toISOString()}  wrote ${keys.length} building${keys.length === 1 ? '' : 's'} and ${zones.length} area${zones.length === 1 ? '' : 's'} to removals.json`);
  res.writeHead(200, { 'content-type': 'application/json' })
     .end(JSON.stringify({ ok: true, n: keys.length, zones: zones.length, _version: await version() }));
});

server.listen(PORT, HOST, async () => {
  let n = 0;
  let z = 0;
  try { const d = JSON.parse(await readFile(FILE, 'utf8')); n = (d.buildings ?? []).length; z = (d.zones ?? []).length; } catch { /* no file yet */ }
  console.log(`removals writer on http://${HOST}:${PORT}  ->  ${FILE} (${n} building${n === 1 ? '' : 's'}, ${z} area${z === 1 ? '' : 's'})`);
  console.log('open the city on localhost and press shift+E');
});
