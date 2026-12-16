import { describe, expect, it } from 'vitest';
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { gunzipSync } from 'node:zlib';
import { loadAdapters, loadRegistry, ROOT } from '../server/src/core/load.ts';
import { sunMoon, phenology } from '../web/src/engine/sky.ts';
import { toLat, toLon, toX, toZ } from '../shared/geo.ts';
import { Path, aircraftModel, skyY } from '../web/src/live/fleet.ts';
import { decodeHeight, decodeTile } from '../web/src/engine/codec.ts';
import { LAYERS, layerOfEvent } from '../web/src/live/layers.ts';
import { Intelligence } from '../server/src/intel/engine.ts';
import { Store } from '../server/src/core/store.ts';
import type { CityEvent, Entity } from '../shared/model.ts';

describe('registry', async () => {
  const reg = loadRegistry(), ad = await loadAdapters();
  it('has unique ids and required fields', () => { expect(new Set(reg.map((r) => r.id)).size).toBe(reg.length); const bad = reg.filter((r) => !r.name || !r.provider || !r.license || !['live', 'near-real-time', 'scheduled', 'historical', 'static', 'simulated'].includes(r.class) || !['integrated', 'needs-key', 'baked', 'verified', 'restricted', 'unavailable', 'rejected'].includes(r.status)); expect(bad.map((r) => r.id)).toEqual([]); });
  it('describes every adapter', () => { const ids = new Set(reg.map((r) => r.id)); expect(ad.filter((a) => !ids.has(a.id)).map((a) => a.id)).toEqual([]); });
  it('never claims an integration that has no adapter', () => { const ids = new Set(ad.map((a) => a.id)); expect(reg.filter((r) => r.status === 'integrated' && !ids.has(r.id) && !ids.has((r.adapter ?? '').split(/[\s,\n]/)[0])).map((r) => r.id)).toEqual([]); });
  it('requires keys for everything marked needs-key', () => { expect(reg.filter((r) => r.status === 'needs-key').map((r) => r.id).filter((id) => { const a = ad.find((x) => x.id === id); return a && !a.requires?.length; })).toEqual([]); });
  it('polls no faster than every 4 seconds', () => expect(ad.filter((a) => a.poll && a.intervalMs < 4000).map((a) => a.id)).toEqual([]));
});

describe('sky', () => {
  it('puts the sun where the almanac says', () => { const rise = sunMoon(Date.parse('2026-11-30T07:46:00-08:00')).sun.alt, set = sunMoon(Date.parse('2026-11-30T16:17:00-08:00')).sun.alt; expect(Math.abs(rise + 0.8)).toBeLessThan(1); expect(Math.abs(set + 0.8)).toBeLessThan(1); const noon = sunMoon(Date.parse('2026-06-21T13:14:00-07:00')).sun; expect(noon.alt).toBeCloseTo(64.2, 0); expect(noon.az).toBeGreaterThan(176); expect(noon.az).toBeLessThan(184); });
  it('knows the moon phase', () => { expect(sunMoon(Date.parse('2026-11-24T14:54:00Z')).illum).toBeGreaterThan(0.98); expect(sunMoon(Date.parse('2026-12-09T00:52:00Z')).illum).toBeLessThan(0.03); });
  it('turns the leaves in October and drops them by December', () => { expect(phenology(Date.UTC(2026, 6, 1)).leaf).toBe(1); expect(phenology(Date.UTC(2026, 9, 20)).autumn).toBeGreaterThan(0.8); expect(phenology(Date.UTC(2026, 11, 5)).leaf).toBeLessThan(0.05); });
});

describe('geometry', () => {
  it('round-trips coordinates', () => { expect(toLon(toX(-71.0052))).toBeCloseTo(-71.0052, 9); expect(toLat(toZ(42.3643))).toBeCloseTo(42.3643, 9); });
  it('projects onto a path and back', () => { const p = new Path(Float32Array.from([0, 0, 5, 0, 100, 0, 5, 1, 100, 100, 9, 0])); expect(p.len).toBe(200); const [s, d] = p.project(50, 4); expect(s).toBeCloseTo(50); expect(d).toBeCloseTo(4); const o = p.at(150, { x: 0, y: 0, z: 0, tx: 0, tz: 0, u: 0 }); expect([o.x, o.z, o.y]).toEqual([100, 50, 7]); });
  it('picks plausible aircraft', () => { expect(aircraftModel('B789')).toBe('wide'); expect(aircraftModel('A321')).toBe('narrow'); expect(aircraftModel('E75L')).toBe('regional'); expect(aircraftModel('', 'A7')).toBe('heli'); expect(skyY(200)).toBe(200); expect(skyY(10000)).toBeLessThan(2500); });
  it('gives every switchable event a layer', () => { expect(layerOfEvent({ kind: 'sports', source: 'x' } as any)?.id).toBe('sports'); expect(new Set(LAYERS.map((l) => l.id)).size).toBe(LAYERS.length); });
});

const city = ROOT + 'web/public/city';
describe.skipIf(!existsSync(city + '/meta.json'))('baked city', () => {
  const meta = existsSync(city + '/meta.json') ? JSON.parse(readFileSync(city + '/meta.json', 'utf8')) : null;
  it('lists only tiles that exist', () => { for (const k of ['g', 'b', 'm', 't', 'f', 'l']) { const have = new Set(readdirSync(`${city}/${k}`)); expect(meta.tiles[k].filter(([x, y]: number[]) => !have.has(`${x}_${y}.bin.gz`))).toEqual([]); } });
  it('has sane downtown buildings with real names', () => { const b = gunzipSync(readFileSync(city + '/b/0_0.bin.gz')), n = b.readUInt32LE(4), head = JSON.parse(b.subarray(8, 8 + n).toString()); expect(b.subarray(0, 4).toString()).toBe('LBT2'); expect(head.names).toContain('Marine Building'); expect(head.s.info[1] / 7).toBeGreaterThan(200); });
  it('decodes tiles into geometry inside their own bounds', () => { const z = gunzipSync(readFileSync(city + '/b/0_0.bin.gz')), { s } = decodeTile(z.buffer.slice(z.byteOffset, z.byteOffset + z.byteLength) as ArrayBuffer); let far = 0; for (let i = 0; i < s.p.length; i += 4) far = Math.max(far, Math.abs(s.p[i] / 16)); expect(far).toBeGreaterThan(450); expect(far).toBeLessThan(1200); expect(Math.max(...Array.from(s.i.subarray(0, 3000) as Uint16Array))).toBeLessThan(s.p.length / 4); });
  it('puts Prospect Point above Coal Harbour', () => { const z = gunzipSync(readFileSync(city + '/height.bin.gz')), h = decodeHeight(z.buffer.slice(z.byteOffset, z.byteOffset + z.byteLength) as ArrayBuffer, meta.gw, meta.gh), at = (lat: number, lon: number) => h[Math.round((-toZ(lat) - meta.gn0) / meta.cell) * meta.gw + Math.round((toX(lon) - meta.gx0) / meta.cell)] / 16; expect(at(49.3125, -123.1425)).toBeGreaterThan(40); expect(at(49.2906, -123.1230)).toBeLessThan(6); });
});

// The edit mode can hide buildings and write a file. Both of those are fine on somebody's
// laptop and neither belongs on vancouver.mattsname.com, so the gate is worth a test that
// fails loudly rather than a comment somebody edits past. Asserted against the source, the
// way the renderer-portability tests are, because enabled() reads `location` and these run
// in node.
describe('dev edit mode stays on localhost', () => {
  const edit = readFileSync(ROOT + 'web/src/ui/edit.ts', 'utf8');
  const main = readFileSync(ROOT + 'web/src/main.ts', 'utf8');
  it('requires a localhost hostname', () => {
    const fn = edit.slice(edit.indexOf('export function enabled'), edit.indexOf('const PEN'));
    expect(fn).toMatch(/location\.hostname/);
    for (const h of ['localhost', '127.0.0.1', '::1']) expect(fn).toContain(h);
    // the query flag may only narrow, never widen: it is read after `local` has been decided
    expect(fn.indexOf('local')).toBeLessThan(fn.indexOf('edit'));
    expect(fn).toMatch(/if \(!local\) return false;/);
  });
  it('is never constructed without that check', () => {
    const line = main.split('\n').find((l) => l.includes('new EditMode'))!;
    expect(line).toMatch(/if \(editEnabled\(\)\)/);
    expect(main.match(/new EditMode/g)!.length).toBe(1);
  });
  it('writes through a separate localhost-only process', () => {
    const w = readFileSync(ROOT + 'tools/dev/removals.mjs', 'utf8');
    expect(w).toMatch(/const HOST = '127\.0\.0\.1'/);
    expect(w).toMatch(/server\.listen\(PORT, HOST/);
    // the public server answers GET and HEAD and nothing else; that must not have changed
    expect(readFileSync(ROOT + 'server/src/main.ts', 'utf8'))
      .toMatch(/req\.method !== 'GET' && req\.method !== 'HEAD'/);
  });
  // The first version of this listed two hard-coded ports, so the writer silently 403'd the
  // moment a second dev server came up to compare two bakes. It has to take any loopback port
  // and still refuse everything else.
  it('takes a save from any local dev port and from nowhere else', () => {
    const src = readFileSync(ROOT + 'tools/dev/removals.mjs', 'utf8');
    const m = src.match(/^const LOCAL = (\/.*\/);$/m);
    expect(m, 'removals.mjs should define a LOCAL origin pattern').toBeTruthy();
    const re = new RegExp(m![1].slice(1, -1));
    for (const o of ['http://localhost:5173', 'http://localhost:5180', 'http://localhost:5181',
      'http://127.0.0.1:8791', 'http://[::1]:5173', 'http://localhost']) expect(re.test(o), o).toBe(true);
    for (const o of ['https://vancouver.mattsname.com', 'http://evil.example.com',
      'http://localhost.evil.com:80', 'https://localhost:5173', '']) expect(re.test(o), o).toBe(false);
  });
});

// Skipped until somebody has run tools/massing/build.py, which writes into .work. When it has
// run, the tiles it wrote have to be loadable by the same decoder the city uses -- the whole
// point of writing the engine's own format rather than only glTF.
const massing = ROOT + '.work/tile00/massing/0_0.bin.gz';
describe.skipIf(!existsSync(massing))('massing tiles', () => {
  const read = (p: string) => { const z = gunzipSync(readFileSync(p)); return decodeTile(z.buffer.slice(z.byteOffset, z.byteOffset + z.byteLength) as ArrayBuffer); };
  it('decodes, with every index and coordinate in range', () => {
    const { head, s } = read(massing);
    const n = s.p.length / 4;
    expect(n).toBeGreaterThan(1000);
    expect(Math.max(...Array.from(s.i as Uint16Array))).toBeLessThan(n);
    // int16 at 1/16 m from the tile centre: anything past 2047.9 m has already wrapped
    let far = 0; for (let i = 0; i < s.p.length; i += 4) far = Math.max(far, Math.abs(s.p[i] / 16), Math.abs(s.p[i + 2] / 16));
    expect(far).toBeLessThan(2047.9);
    expect(s.info.length / 7).toBe(head.names.length - 1);
  });
  it('carries a measured colour the shader can read', () => {
    const { s } = read(massing);
    expect(s.c.length).toBe(s.p.length);
    let with_ = 0; for (let i = 3; i < s.c.length; i += 4) if (s.c[i] > 0) with_++;
    expect(with_).toBe(s.c.length / 4);
  });
  it('is the heavier of the two, and the comparison says by how much', () => {
    const now = ROOT + '.work/tile00/current/0_0.bin.gz';
    expect(read(now).s.c).toBeUndefined();            // the bake has no colour section
    const cmp = JSON.parse(readFileSync(ROOT + '.work/tile00/compare.json', 'utf8'));
    expect(cmp.tiers_triangles).toBeGreaterThan(cmp.current_triangles);
    expect(cmp.bin_bytes / cmp.current_bin_bytes).toBeLessThan(3);
  });
});

describe('removals', () => {
  const r = JSON.parse(readFileSync(ROOT + 'removals.json', 'utf8'));
  it('is a list of building keys the bake can match', () => {
    expect(Array.isArray(r.buildings)).toBe(true);
    for (const k of r.buildings) expect(k).toMatch(/^[0-9a-f]{6,32}$/);
    expect(new Set(r.buildings).size).toBe(r.buildings.length);
  });
  it('is respected by the bake', () => {
    const bake = readFileSync(ROOT + 'tools/bake/bake.py', 'utf8');
    expect(bake).toMatch(/REMOVED = set\(\)/);
    expect(bake).toMatch(/if bk and bk in REMOVED: continue/);
    // and the key the file holds is the one the tiles carry
    expect(bake).toMatch(/'keys': keys/);
  });
});

describe('intelligence', () => {
  const now = Date.now(), ev = (id: string, o: Partial<CityEvent>): CityEvent => ({ id, kind: '311', source: 'boston-311', title: 'Fallen tree: Elm St', t: now - 6e5, severity: 0, basis: 'observed', props: {}, lat: 42.3, lon: -71.1, ...o }), v = (id: string, o: Partial<Entity>): Entity => ({ id, kind: 'lightrail', source: 'mbta-vehicles', label: 'D', lat: 42.3465, lon: -71.0971, t: now, basis: 'observed', props: {}, ...o });
  const run = (f: (s: Store) => void) => { const s = new Store(); f(s); new Intelligence(s, null).tick(now); return [...s.observations.values()]; };
  it('links a storm with fallen trees as correlation, not cause', () => { const o = run((s) => { s.setEnv({ key: 'weather', value: { gustMps: 21, text: 'Windy' }, t: now, source: 'weather-now', basis: 'observed' }); for (let i = 0; i < 4; i++) s.putEvent(ev('t' + i, { lat: 42.3 + i * 0.02 })); }).find((x) => x.id === 'storm'); expect(o?.certainty).toBe('correlation'); expect(o?.evidence.length).toBe(4); expect(o?.text).not.toMatch(/caus|because/i); });
  it('says nothing about a calm day', () => expect(run((s) => s.setEnv({ key: 'weather', value: { gustMps: 3, tempC: 10 }, t: now, source: 'w', basis: 'observed' }))).toEqual([]));
  it('notices a crowd near a big game', () => { const o = run((s) => { s.putEntity({ ...v('venues:fenway-park', {}), kind: 'venue', label: 'Fenway Park', props: { venue: 'fenway-park', capacity: 37755 } }); s.putEvent(ev('g', { kind: 'sports', title: 'Yankees at Red Sox', start: now - 36e5, end: now + 72e5, place: 'Fenway Park', lat: 42.3465, lon: -71.0971, props: { venue: 'fenway-park' } })); for (let i = 0; i < 6; i++) s.putEntity(v('v' + i, { props: { occupancy: 'FULL' } })); }); expect(o.map((x) => x.certainty).sort()).toEqual(['correlation', 'observed']); });
  it('calls out a rare heavy but ignores routine jets and privacy-hidden types', () => { const o = run((s) => { s.putEntity(v('a', { kind: 'aircraft', lat: 49.20, lon: -123.20, alt: 900, props: { type: 'A388', typeName: 'Airbus A380' } })); s.putEntity(v('b', { kind: 'aircraft', lat: 49.20, lon: -123.20, alt: 900, props: { type: 'B738', typeName: 'Boeing 737-800' } })); s.putEntity(v('c', { kind: 'aircraft', lat: 49.20, lon: -123.20, alt: 900, props: {} })); }).filter((x) => x.id.startsWith('rare:')); expect(o.length).toBe(1); expect(o[0].text).toMatch(/A380/); });
  it('does not repeat a past report as if it were happening', () => expect(run((s) => s.putEvent(ev('c', { kind: 'crime-report', basis: 'historical', severity: 0 })))).toEqual([]));
});

describe('renderer portability', () => {
  const dir = ROOT + 'web/src/', src = (readdirSync(dir, { recursive: true }) as string[]).filter((f) => f.endsWith('.ts')).map((f) => readFileSync(dir + f, 'utf8')).join('\n');
  it('avoids shader features that Direct3D emulates slowly or inexactly', () => { expect(src).not.toMatch(/flat varying/); expect(src).not.toMatch(/exp2\(/); });
  it('keeps the default display mode free of extra passes', async () => { const { MODES } = await import('../web/src/engine/modes.ts'); expect(MODES.default).toEqual({ id: 'default', edges: null, overlay: false, mono: false }); for (const [id, m] of Object.entries(MODES)) { expect(m.id).toBe(id); if (m.edges) { for (const c of [...m.edges.line, ...m.edges.back]) { expect(c).toBeGreaterThanOrEqual(0); expect(c).toBeLessThanOrEqual(1); } expect(m.edges.keep).toBeLessThan(1); } } });
  it('orders quality tiers sensibly', async () => { const { SETTINGS, TIERS } = await import('../web/src/engine/device.ts'); for (let i = 1; i < TIERS.length; i++) { const a = SETTINGS[TIERS[i - 1]], b = SETTINGS[TIERS[i]]; expect(b.maxPx).toBeGreaterThan(a.maxPx); expect(b.city).toBeGreaterThan(a.city); expect(b.budget).toBeGreaterThan(a.budget); } expect(SETTINGS.high.refl && SETTINGS.high.ao).toBe(true); });
});
