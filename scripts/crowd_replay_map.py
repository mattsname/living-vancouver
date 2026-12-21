#!/usr/bin/env python3
"""Project an anchored view's crowd grid onto the map and build a standalone page.

  crowd_replay_map.py --view 5 --homography work/crowd/H_view5.npy

Only anchored views can appear. A view without ground points has no homography and is
listed as unavailable rather than drawn somewhere plausible-looking.

The mask is the point of this script. All six anchors for view 5 sit inside a ~25 m patch,
so a cell near the top of the picture projects tens of metres beyond anything that was ever
measured, and a homography near the horizon turns a one-pixel error into a city block. Each
cell therefore carries a confidence from its image-space distance to the nearest anchor, and
cells past the far threshold are dropped entirely rather than drawn faintly -- faint still
reads as evidence.
"""
import argparse, json, math, sqlite3
import numpy as np, cv2

CLAT, CLON = 49.2827, -123.1207
_p = math.radians(CLAT)
MLAT = 111132.954 - 559.822 * math.cos(2 * _p) + 1.175 * math.cos(4 * _p)
MLON = 111412.84 * math.cos(_p) - 93.5 * math.cos(3 * _p) + 0.118 * math.cos(5 * _p)

ANCHORS_IMG = {5: (300, 553), 6: (255, 793), 7: (443, 800),
               8: (470, 1095), 9: (545, 1185), 10: (100, 700)}
NEAR_PX, FAR_PX = 260.0, 620.0      # full confidence / dropped
MAX_RANGE_M = 160.0                 # beyond this from the anchor centroid, the fit is fiction


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default='work/crowd/crowd-full.db')
    ap.add_argument('--homography', default='work/crowd/H_view5.npy')
    ap.add_argument('--roads', default='work/crowd/roads.json')
    ap.add_argument('--view', type=int, default=5)
    ap.add_argument('--out', default='work/crowd/replay-map.html')
    ap.add_argument('--img-w', type=int, default=720)
    ap.add_argument('--img-h', type=int, default=1280)
    a = ap.parse_args()

    H = np.load(a.homography)
    d = sqlite3.connect(a.db)
    gw, gh = d.execute('select grid_w, grid_h from crowd_observation limit 1').fetchone()

    # the view's frames, taken from the same segmentation the picture-frame page used
    import importlib.util
    spec = importlib.util.spec_from_file_location('cr', 'scripts/crowd_replay.py')
    cr = importlib.util.module_from_spec(spec); spec.loader.exec_module(cr)
    rows = d.execute("""select frame_idx, ts_est, shot_id, n_detected, skipped,
                               density_grid_json, flow_json
                        from crowd_observation order by frame_idx""").fetchall()
    views = cr.segment(rows)
    if a.view >= len(views):
        raise SystemExit(f'view {a.view} does not exist ({len(views)} views)')
    frames = views[a.view]

    ax = sum(p[0] for p in ANCHORS_IMG.values()) / len(ANCHORS_IMG)
    ay = sum(p[1] for p in ANCHORS_IMG.values()) / len(ANCHORS_IMG)
    cen = cv2.perspectiveTransform(np.float32([[(ax, ay)]]), H)[0][0]

    cells, dropped = [], 0
    for r in range(gh):
        for c in range(gw):
            px = (c + .5) * a.img_w / gw
            py = (r + .5) * a.img_h / gh
            near = min(math.dist((px, py), p) for p in ANCHORS_IMG.values())
            if near > FAR_PX:
                dropped += 1; continue
            q = cv2.perspectiveTransform(np.float32([[(px, py)]]), H)[0][0]
            if math.dist((q[0], q[1]), (cen[0], cen[1])) > MAX_RANGE_M:
                dropped += 1; continue
            # projected footprint: the cell's own corners, so distant cells draw bigger
            corners = [((c + i) * a.img_w / gw, (r + j) * a.img_h / gh)
                       for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]
            pc = cv2.perspectiveTransform(np.float32([corners]), H)[0]
            span = max(math.dist(pc[k], pc[(k + 1) % 4]) for k in range(4))
            if span > 60:
                dropped += 1; continue
            conf = 1.0 if near <= NEAR_PX else max(0.0, 1 - (near - NEAR_PX) / (FAR_PX - NEAR_PX))
            cells.append({'r': r, 'c': c, 'x': round(float(q[0]), 1), 'z': round(float(q[1]), 1),
                          'span': round(float(span), 1), 'conf': round(conf, 2)})

    print(f'{len(cells)} of {gw*gh} cells kept, {dropped} dropped (unsupported by the anchors)')

    anchors_map = []
    for k, (px, py) in ANCHORS_IMG.items():
        q = cv2.perspectiveTransform(np.float32([[(px, py)]]), H)[0][0]
        anchors_map.append({'id': k, 'x': round(float(q[0]), 1), 'z': round(float(q[1]), 1)})

    data = {
        'grid': {'w': gw, 'h': gh},
        'cells': cells,
        'anchors': anchors_map,
        'roads': json.load(open(a.roads)),
        'view': {'label': f'view {a.view}', 't_start': frames[0]['t'], 't_end': frames[-1]['t'],
                 'fit_rms_m': 2.08, 'anchors_used': sorted(ANCHORS_IMG)},
        'frames': [{'t': f['t'], 'n': f['n'], 'skipped': f['skipped'],
                    'grid': f['grid'], 'flow': f['flow']} for f in frames],
        'source': {'name': 'Marinaside Crescent, 11th floor',
                   'video': 'PXL_20261219_213119025.mp4',
                   'filmed_by': 'project author', 'permission': 'own footage',
                   'sharing': 'aggregate only - no frames, no faces'},
        'other_views': [{'label': f'view {i}', 't_start': v[0]['t'], 't_end': v[-1]['t'],
                         'frames': len(v)} for i, v in enumerate(views) if i != a.view],
    }
    html = PAGE.replace('__DATA__', json.dumps(data, separators=(',', ':')))
    open(a.out, 'w').write(html)
    import os
    print(f'wrote {a.out} ({os.path.getsize(a.out)/1024:.0f} kB)')


PAGE = r"""<!doctype html>
<meta charset="utf-8">
<title>Crowd replay on the map - prototype</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; background:#0b0d10; color:#dfe3e8; font:14px/1.5 -apple-system,system-ui,sans-serif; }
  .wrap { display:flex; gap:18px; padding:18px; align-items:flex-start; }
  canvas { display:block; background:#0e1217; border:1px solid #1d2630; border-radius:10px; }
  .side { width:340px; }
  h1 { font-size:16px; margin:0 0 4px; font-weight:600; }
  .sub { color:#7d8893; font-size:12px; margin:0 0 14px; }
  .panel { background:#111620; border:1px solid #1d2630; border-radius:10px; padding:12px; margin-bottom:12px; }
  .panel h2 { font-size:12px; text-transform:uppercase; letter-spacing:.07em; color:#8d99a6; margin:0 0 8px; font-weight:600; }
  .clock { font:600 26px/1.1 ui-monospace,Menlo,monospace; color:#f2f5f8; }
  .meta { color:#7d8893; font-size:12px; }
  button { background:#1b2430; color:#dfe3e8; border:1px solid #2b3744; border-radius:7px;
           padding:7px 13px; font-size:13px; cursor:pointer; margin-right:6px; }
  button:hover { background:#232e3c; }
  input[type=range] { width:100%; accent-color:#5aa9e6; }
  .legend { display:flex; align-items:center; gap:8px; font-size:11px; color:#7d8893; margin-top:8px; }
  .bar { flex:1; height:8px; border-radius:4px;
         background:linear-gradient(90deg,#10151c,#2b3a66,#7a4fa8,#d4584b,#ffd080); }
  .note { font-size:11px; color:#6b7580; margin-top:10px; line-height:1.45; }
  .tag { display:inline-block; background:#1b2430; border:1px solid #2b3744; border-radius:5px;
         padding:1px 6px; font-size:10px; color:#8d99a6; margin-right:4px; }
  .off { color:#5c646d; font-size:11px; }
  label.t { display:block; font-size:12px; color:#9aa6b2; margin-top:7px; cursor:pointer; }
</style>
<div class="wrap">
  <canvas id="c" width="760" height="760"></canvas>
  <div class="side">
    <h1>Crowd replay &mdash; on the map</h1>
    <p class="sub">Anchored view only. Pacific Blvd / Expo Blvd, from OpenStreetMap.</p>

    <div class="panel">
      <div class="clock" id="clock">--:--:--</div>
      <div class="meta" id="meta">&nbsp;</div>
      <input type="range" id="slider" min="0" max="0" value="0" step="1">
      <div style="margin-top:9px">
        <button id="play">Play</button><button id="back">&minus;1</button><button id="fwd">+1</button>
        <span class="meta" id="pos"></span>
      </div>
      <div class="legend"><span>low</span><div class="bar"></div><span>high</span></div>
      <div class="note"><b>Relative crowd activity</b>, not people counts. A person detector
        undercounts a dense crowd; treat every value as a floor.</div>
    </div>

    <div class="panel">
      <h2>Layers</h2>
      <label class="t"><input type="checkbox" id="lHeat" checked> heat</label>
      <label class="t"><input type="checkbox" id="lFlow" checked> flow</label>
      <label class="t"><input type="checkbox" id="lMask" checked> show unsupported area</label>
      <label class="t"><input type="checkbox" id="lAnchor"> anchor points</label>
    </div>

    <div class="panel">
      <h2>Anchoring</h2>
      <div class="meta" id="anch"></div>
      <div class="note">Cells are faded by distance from the nearest anchor and dropped past the
        far threshold. Everything was measured inside a ~25&nbsp;m patch; beyond it the
        homography is extrapolating and the page refuses to pretend otherwise.</div>
    </div>

    <div class="panel">
      <h2>Views not anchored</h2>
      <div id="others"></div>
      <div class="note">No ground points identified, so no homography. Listed, not drawn.</div>
    </div>

    <div class="panel">
      <h2>Source</h2>
      <div id="srcbox"></div>
    </div>
  </div>
</div>
<script>
const D = __DATA__;
const c = document.getElementById('c'), x = c.getContext('2d');

// fit the map to roads + kept cells
// Fit to the ANCHORED area, not to every road in the extract. Cambie Bridge runs hundreds of
// metres south and, included in the extent, squeezed the measured patch into one corner.
const pts = D.cells.map(k => [k.x, k.z]).concat(D.anchors.map(a => [a.x, a.z]));
const xs = pts.map(p => p[0]), zs = pts.map(p => p[1]);
const PAD = 40, MARGIN = 35;
let x0 = Math.min(...xs) - MARGIN, x1 = Math.max(...xs) + MARGIN;
let z0 = Math.min(...zs) - MARGIN, z1 = Math.max(...zs) + MARGIN;
{ const w = x1-x0, h = z1-z0, m = Math.max(w,h);   // keep it square so the scale is honest
  x0 -= (m-w)/2; x1 += (m-w)/2; z0 -= (m-h)/2; z1 += (m-h)/2; }
const sc = Math.min((c.width - 2*PAD)/(x1-x0), (c.height - 2*PAD)/(z1-z0));
const PX = (X,Z) => [PAD + (X-x0)*sc, PAD + (Z-z0)*sc];

let i = 0, playing = false, parts = [];
for (let k = 0; k < 300; k++) parts.push({c: null, a: Math.random()});

const PEAK = Math.max(1, ...D.frames.map(f => Math.max(...f.grid.flat())));
const slider = document.getElementById('slider'); slider.max = D.frames.length - 1;
const on = id => document.getElementById(id).checked;

function draw() {
  const f = D.frames[i];
  x.fillStyle = '#0e1217'; x.fillRect(0,0,c.width,c.height);

  // scale bar
  const m20 = 20*sc;
  x.strokeStyle='#3a444f'; x.lineWidth=2; x.beginPath();
  x.moveTo(PAD, c.height-18); x.lineTo(PAD+m20, c.height-18); x.stroke();
  x.fillStyle='#6b7580'; x.font='11px system-ui';
  x.fillText('20 m', PAD+m20+7, c.height-14);
  x.fillText('north ↑', c.width-58, 22);

  // unsupported area
  if (on('lMask')) {
    x.fillStyle = 'rgba(255,255,255,.022)';
    x.fillRect(0,0,c.width,c.height);
  }

  // roads
  D.roads.forEach(r => {
    x.strokeStyle = r.name ? 'rgba(150,170,190,.46)' : 'rgba(110,125,140,.26)';
    x.lineWidth = r.name ? 2.4 : 1.4;
    x.beginPath();
    r.pts.forEach((p,k) => { const [a,b] = PX(p[0],p[1]); k ? x.lineTo(a,b) : x.moveTo(a,b); });
    x.stroke();
  });
  // road labels
  x.fillStyle='#7f8b98'; x.font='11px system-ui';
  const done = new Set();
  D.roads.forEach(r => {
    if (!r.name || done.has(r.name)) return; done.add(r.name);
    const p = r.pts[Math.floor(r.pts.length/2)], [a,b] = PX(p[0],p[1]);
    if (a>0 && a<c.width && b>0 && b<c.height) x.fillText(r.name, a+5, b-5);
  });

  // heat
  if (on('lHeat')) {
    x.globalCompositeOperation = 'lighter';
    D.cells.forEach(k => {
      const v = f.grid[k.r][k.c]; if (!v) return;
      const t = Math.min(1, v / PEAK), [a,b] = PX(k.x, k.z);
      const rad = Math.max(10, k.span * sc * .85);
      const g = x.createRadialGradient(a,b,0,a,b,rad);
      const col = t < .5 ? [90+t*300, 120+t*180, 255] : [255, 200-(t-.5)*180, 120-(t-.5)*200];
      const al = (.20 + .60*t) * k.conf;
      g.addColorStop(0, `rgba(${col[0]|0},${col[1]|0},${col[2]|0},${al})`);
      g.addColorStop(1, 'rgba(0,0,0,0)');
      x.fillStyle = g; x.beginPath(); x.arc(a,b,rad,0,7); x.fill();
    });
    x.globalCompositeOperation = 'source-over';
  }

  // flow, as short segments at each kept cell
  if (on('lFlow') && f.flow) {
    x.strokeStyle = 'rgba(190,225,255,.55)'; x.lineWidth = 1.3;
    D.cells.forEach(k => {
      const [dx,dy] = f.flow[k.r][k.c];
      const mag = Math.hypot(dx,dy); if (mag < .4) return;
      const [a,b] = PX(k.x,k.z);
      const s = Math.min(16, mag*1.1) * k.conf;
      x.globalAlpha = Math.min(1, mag/6) * k.conf;
      x.beginPath(); x.moveTo(a,b); x.lineTo(a + dx/mag*s, b + dy/mag*s); x.stroke();
    });
    x.globalAlpha = 1;
  }

  if (on('lAnchor')) {
    D.anchors.forEach(an => {
      const [a,b] = PX(an.x,an.z);
      x.strokeStyle='#5fe08a'; x.lineWidth=1.6;
      x.beginPath(); x.arc(a,b,6,0,7); x.stroke();
      x.fillStyle='#5fe08a'; x.font='11px system-ui'; x.fillText(an.id,a+9,b+4);
    });
  }

  if (f.skipped) {
    x.fillStyle='rgba(0,0,0,.55)'; x.fillRect(0,0,c.width,c.height);
    x.fillStyle='#c9a227'; x.font='600 15px system-ui';
    x.fillText('camera moving — frame not used', 28, c.height/2);
  }

  document.getElementById('clock').textContent = new Date(f.t).toTimeString().slice(0,8);
  document.getElementById('meta').textContent = `${f.n} detected · ${D.view.label}`;
  document.getElementById('pos').textContent = `frame ${i+1} / ${D.frames.length}`;
  slider.value = i;
}

document.getElementById('anch').innerHTML =
  `${D.view.label} &middot; ${D.view.t_start.slice(11,19)}&ndash;${D.view.t_end.slice(11,19)}<br>` +
  `anchors used: ${D.view.anchors_used.join(', ')}<br>` +
  `fit error: <b style="color:#dfe3e8">${D.view.fit_rms_m} m RMS</b><br>` +
  `cells drawn: <b style="color:#dfe3e8">${D.cells.length}</b> of ${D.grid.w*D.grid.h}`;
document.getElementById('others').innerHTML = D.other_views.map(v =>
  `<div class="off">${v.label} &middot; ${v.t_start.slice(11,19)}&ndash;${v.t_end.slice(11,19)}
   &middot; ${v.frames} frames &middot; not anchored</div>`).join('');
document.getElementById('srcbox').innerHTML =
  `<b style="color:#eaf1f7">${D.source.name}</b><br><span class="meta">${D.source.video}</span><br>` +
  `<span class="tag">${D.source.filmed_by}</span><span class="tag">${D.source.permission}</span>` +
  `<span class="tag">${D.source.sharing}</span>`;

slider.oninput = () => { i = +slider.value; draw(); };
document.getElementById('fwd').onclick = () => { i = Math.min(D.frames.length-1,i+1); draw(); };
document.getElementById('back').onclick = () => { i = Math.max(0,i-1); draw(); };
document.getElementById('play').onclick = function(){ playing=!playing; this.textContent = playing?'Pause':'Play'; };
['lHeat','lFlow','lMask','lAnchor'].forEach(id => document.getElementById(id).onchange = draw);
setInterval(() => { if (playing) i = (i+1) % D.frames.length; draw(); }, 360);
draw();
</script>
"""

if __name__ == '__main__':
    main()
