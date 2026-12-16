// Find a live bus actually standing on a bridge deck, and photograph it there.
//   node tools/dev/bus-on-bridge.mjs <outdir> [url]
// The point of the shot is the deck height, so the test is vertical, not just horizontal: a bus
// within the bridge's footprint AND lifted well above sea level is on the deck. One sitting at
// y~0 would be the bug the bridge commit fixed.
import { launch } from './browser.mjs';

const OUT = process.argv[2] ?? 'shots';
const URL = process.argv[3] ?? 'http://localhost:8793/';

// x, z, and how wide a circle counts as "on this bridge"
const BRIDGES = [
  { n: 'burrard',   x: -1135, z: 934,   r: 260, dist: 300, tilt: 11 },
  { n: 'granville', x: -859,  z: 1335,  r: 300, dist: 320, tilt: 11 },
  { n: 'cambie',    x: 742,   z: 979,   r: 280, dist: 300, tilt: 11 },
  { n: 'lionsgate', x: -1230, z: -3581, r: 500, dist: 420, tilt: 10 },
];

const b = await launch(1600, 900);
const p = await b.newPage({ viewport: { width: 1600, height: 900 } });
await p.goto(URL, { waitUntil: 'commit' });
await p.waitForFunction(() => window.lb?.e?.city?.meta && window.lb.e.city.frame > 3, null, { timeout: 90000 });
await p.waitForFunction(() => !document.querySelector('.boot'), null, { timeout: 60000 }).catch(() => {});
await p.evaluate(() => {
  try { lb.app.select(null); lb.app.close(); } catch { /* ignore */ }
  document.getElementById('ui').style.opacity = 0;
  document.querySelectorAll('.boot,.welcome,.caption,.toast').forEach((n) => n.remove());
  lb.labels.on = true; lb.clock.setLight(13); lb.clock.fire();
  lb.e.setQuality('high'); lb.e.pxBudget = 1e9;
});
await p.waitForTimeout(6000);

for (const B of BRIDGES) {
  // poll: a bus has to actually be crossing, and at some hours none is
  let hit = null;
  for (let tries = 0; tries < 12 && !hit; tries++) {
    hit = await p.evaluate((B) => {
      const out = [];
      for (const t of lb.fleet.tracks.values()) {
        if (t.e.kind !== 'bus') continue;
        const v = lb.fleet.pos(t.e.id); if (!v) continue;
        const d = Math.hypot(v.x - B.x, v.z - B.z);
        if (d < B.r) out.push({ id: t.e.id, label: t.e.label, x: v.x, y: v.y, z: v.z, d, hd: t.hd });
      }
      out.sort((a, b) => a.d - b.d);
      return out[0] ?? null;
    }, B);
    if (!hit) await p.waitForTimeout(5000);
  }
  if (!hit) { console.log(`${B.n}: no bus crossing in the last minute`); continue; }
  // ground height under the bus, so the deck lift can be stated rather than asserted
  const g = await p.evaluate(([x, z]) => lb.e.city.height(x, z), [hit.x, hit.z]);
  const az = (hit.hd ?? 0) + 55;
  await p.evaluate(([x, z, dist, az, tilt, y]) => {
    lb.e.rig.follow = null;
    lb.e.rig.snap({ x, z, dist, az, tilt });
    lb.e.rig.focusY = y;
  }, [hit.x, hit.z, B.dist, az, B.tilt, hit.y]);
  await p.waitForTimeout(1500);
  await p.waitForFunction(() => lb.e.city.pending === 0 && lb.e.city.stats().queue === 0, null, { timeout: 60000 }).catch(() => {});
  await p.waitForTimeout(2500);
  const f = `${OUT}/bus-${B.n}.png`;
  await p.screenshot({ path: f });
  console.log(`${f}  ${hit.label}  bus y=${hit.y.toFixed(1)} m, terrain under it ${g.toFixed(1)} m, lifted ${(hit.y - g).toFixed(1)} m`);
}
await b.close();
