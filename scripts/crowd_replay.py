#!/usr/bin/env python3
"""Build a standalone crowd replay page from crowd_observation rows.

  crowd_replay.py [--db work/crowd/crowd-full.db] [--out work/crowd/replay.html]

Multi-source by construction. A source is one camera: a name, the file it came from, the
real start time, where the camera was, and who filmed it and under what permission. A source
holds one or more VIEWS, because a handheld camera that pans is not one camera -- it is
several, each pointing somewhere different, each needing its own anchors and its own
homography later. Views are found from the flow vectors rather than declared by hand.

Everything on the page is aggregate: per-cell counts and per-cell flow. No frame, no crop,
no face. The heat scale is deliberately labelled relative, because the underlying detector
undercounts a dense crowd and the numbers are a floor, not a census.
"""
import argparse, json, math, sqlite3

# A view ends when the camera has wandered far enough from where the view began. Per-frame
# drift alone is too twitchy: a 2 s sample of a handheld phone is never zero. Cumulative
# displacement from the view's first frame is what actually says "this is somewhere else".
VIEW_DRIFT_PX = 45.0
VIEW_JUMP_PX = 14.0     # a single step this large is a deliberate re-aim, not drift
MIN_VIEW_FRAMES = 3


def segment(rows):
    """rows: (idx, ts, shot, n, skipped, grid, flow) -> list of views."""
    views, cur, ax, ay, cx, cy = [], [], 0.0, 0.0, 0.0, 0.0
    for r in rows:
        g = json.loads(r[6]) if r[6] else None
        if g:
            dx = sum(c[0] for row in g for c in row) / (len(g) * len(g[0]))
            dy = sum(c[1] for row in g for c in row) / (len(g) * len(g[0]))
        else:
            dx = dy = 0.0
        step = math.hypot(dx, dy)
        cx, cy = cx + dx, cy + dy
        away = math.hypot(cx - ax, cy - ay)
        if cur and (away > VIEW_DRIFT_PX or step > VIEW_JUMP_PX):
            views.append(cur)
            cur, ax, ay = [], cx, cy
        cur.append({'idx': r[0], 't': r[1], 'n': r[3], 'skipped': r[4],
                    'grid': json.loads(r[5]), 'flow': g, 'step': round(step, 1)})
    if cur:
        views.append(cur)
    # fold away slivers into the previous view rather than pretending they are a vantage point
    out = []
    for v in views:
        if out and len(v) < MIN_VIEW_FRAMES:
            out[-1].extend(v)
        else:
            out.append(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default='work/crowd/crowd-full.db')
    ap.add_argument('--out', default='work/crowd/replay.html')
    a = ap.parse_args()

    d = sqlite3.connect(a.db)
    rows = d.execute("""select frame_idx, ts_est, shot_id, n_detected, skipped,
                               density_grid_json, flow_json
                        from crowd_observation order by frame_idx""").fetchall()
    gw, gh = d.execute('select grid_w, grid_h from crowd_observation limit 1').fetchone()
    views = segment(rows)

    source = {
        'id': 'matt-marinaside',
        'name': 'Marinaside Crescent, 11th floor',
        'video': 'PXL_20261219_213119025.mp4',
        'start_local': '2026-12-19T14:31:19-07:00',
        'camera': {'lat': 49.2735, 'lon': -123.1175, 'height_m': 33,
                   'note': '11th floor, approximate; exact address withheld'},
        'provenance': {'filmed_by': 'project author', 'permission': 'own footage',
                       'sharing': 'aggregate only -- no frames, no faces'},
        'views': [],
    }
    print(f'{len(views)} views from {len(rows)} frames\n')
    print('view  frames  used   time range            detections  peak  mean drift/frame')
    for i, v in enumerate(views):
        used = sum(1 for f in v if not f['skipped'])
        det = sum(f['n'] for f in v)
        peak = max(f['n'] for f in v)
        drift = sum(f['step'] for f in v) / len(v)
        print(f'{i:4d}  {len(v):6d}  {used:4d}   {v[0]["t"][11:19]}-{v[-1]["t"][11:19]}'
              f'  {det:10d}  {peak:4d}  {drift:14.1f}')
        source['views'].append({
            'id': f'v{i}', 'label': f'view {i}',
            't_start': v[0]['t'], 't_end': v[-1]['t'],
            'anchors': [], 'homography': None,
            'frames': [{'t': f['t'], 'idx': f['idx'], 'n': f['n'],
                        'skipped': f['skipped'], 'grid': f['grid'], 'flow': f['flow']} for f in v],
        })

    data = {'grid': {'w': gw, 'h': gh}, 'sources': [source]}
    html = PAGE.replace('__DATA__', json.dumps(data, separators=(',', ':')))
    open(a.out, 'w').write(html)
    import os
    print(f'\nwrote {a.out}  ({os.path.getsize(a.out)/1024:.0f} kB, data embedded, opens offline)')


PAGE = r"""<!doctype html>
<meta charset="utf-8">
<title>Crowd replay - prototype</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; background:#0b0d10; color:#dfe3e8; font:14px/1.5 -apple-system,system-ui,sans-serif; }
  .wrap { display:flex; gap:18px; padding:18px; align-items:flex-start; }
  .stage { position:relative; background:#05070a; border:1px solid #1d2630; border-radius:10px; }
  canvas { display:block; border-radius:10px; }
  .side { width:330px; }
  h1 { font-size:16px; margin:0 0 4px; font-weight:600; }
  .sub { color:#7d8893; font-size:12px; margin:0 0 14px; }
  .panel { background:#111620; border:1px solid #1d2630; border-radius:10px; padding:12px; margin-bottom:12px; }
  .panel h2 { font-size:12px; text-transform:uppercase; letter-spacing:.07em; color:#8d99a6; margin:0 0 8px; font-weight:600; }
  .clock { font:600 26px/1.1 ui-monospace,SFMono-Regular,Menlo,monospace; color:#f2f5f8; }
  .meta { color:#7d8893; font-size:12px; }
  .ctl { display:flex; gap:8px; align-items:center; margin-top:10px; }
  button { background:#1b2430; color:#dfe3e8; border:1px solid #2b3744; border-radius:7px;
           padding:7px 13px; font-size:13px; cursor:pointer; }
  button:hover { background:#232e3c; }
  input[type=range] { width:100%; accent-color:#5aa9e6; }
  .v { padding:7px 9px; border-radius:7px; border:1px solid transparent; cursor:pointer; font-size:12px; }
  .v:hover { background:#161d28; }
  .v.on { background:#17293b; border-color:#2b5a80; }
  .v b { color:#eaf1f7; font-weight:600; }
  .v span { color:#7d8893; }
  .legend { display:flex; align-items:center; gap:8px; font-size:11px; color:#7d8893; margin-top:8px; }
  .bar { flex:1; height:8px; border-radius:4px;
         background:linear-gradient(90deg,#10151c,#2b3a66,#7a4fa8,#d4584b,#ffd080); }
  .note { font-size:11px; color:#6b7580; margin-top:10px; line-height:1.45; }
  .tag { display:inline-block; background:#1b2430; border:1px solid #2b3744; border-radius:5px;
         padding:1px 6px; font-size:10px; color:#8d99a6; margin-right:4px; }
</style>
<div class="wrap">
  <div class="stage"><canvas id="c" width="540" height="960"></canvas></div>
  <div class="side">
    <h1>Crowd replay &mdash; prototype</h1>
    <p class="sub">Picture-frame space. Not georeferenced yet.</p>

    <div class="panel">
      <div class="clock" id="clock">--:--:--</div>
      <div class="meta" id="meta">&nbsp;</div>
      <input type="range" id="slider" min="0" max="0" value="0" step="1">
      <div class="ctl">
        <button id="play">Play</button>
        <button id="back">&minus;1</button>
        <button id="fwd">+1</button>
        <span class="meta" id="pos"></span>
      </div>
      <div class="legend"><span>low</span><div class="bar"></div><span>high</span></div>
      <div class="note">Brightness is <b>relative crowd activity</b>, not a count of people.
        The detector undercounts dense crowds; treat it as a floor.</div>
    </div>

    <div class="panel">
      <h2>Views</h2>
      <div id="views"></div>
      <div class="note">A handheld camera that pans is several cameras. Each view gets its own
        anchors and homography once the ground points are identified.</div>
    </div>

    <div class="panel">
      <h2>Sources</h2>
      <div id="sources"></div>
    </div>
  </div>
</div>
<script>
const DATA = __DATA__;
const GW = DATA.grid.w, GH = DATA.grid.h;
const src = DATA.sources[0];
const frames = []; src.views.forEach((v, vi) => v.frames.forEach(f => frames.push({...f, vi})));
frames.sort((a, b) => a.idx - b.idx);

const c = document.getElementById('c'), x = c.getContext('2d');
const CW = c.width / GW, CH = c.height / GH;
let i = 0, playing = false, parts = [];

for (let k = 0; k < 420; k++) parts.push({x: Math.random()*c.width, y: Math.random()*c.height, a: Math.random()});

const slider = document.getElementById('slider');
slider.max = frames.length - 1;

function peak() { return Math.max(1, ...frames.map(f => Math.max(...f.grid.flat()))); }
const PEAK = peak();

function draw() {
  const f = frames[i];
  x.fillStyle = '#05070a'; x.fillRect(0, 0, c.width, c.height);

  // grid
  x.strokeStyle = 'rgba(255,255,255,.035)'; x.lineWidth = 1;
  for (let r = 0; r <= GH; r++) { x.beginPath(); x.moveTo(0, r*CH); x.lineTo(c.width, r*CH); x.stroke(); }
  for (let k = 0; k <= GW; k++) { x.beginPath(); x.moveTo(k*CW, 0); x.lineTo(k*CW, c.height); x.stroke(); }

  // heat: soft glow per cell
  x.globalCompositeOperation = 'lighter';
  for (let r = 0; r < GH; r++) for (let k = 0; k < GW; k++) {
    const v = f.grid[r][k]; if (!v) continue;
    const t = Math.min(1, v / PEAK), cxp = k*CW + CW/2, cyp = r*CH + CH/2;
    const g = x.createRadialGradient(cxp, cyp, 0, cxp, cyp, CW*1.25);
    const col = t < .5 ? [90 + t*300, 120 + t*180, 255] : [255, 200 - (t-.5)*180, 120 - (t-.5)*200];
    g.addColorStop(0, `rgba(${col[0]|0},${col[1]|0},${col[2]|0},${.22 + .62*t})`);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    x.fillStyle = g; x.beginPath(); x.arc(cxp, cyp, CW*1.25, 0, 7); x.fill();
  }
  x.globalCompositeOperation = 'source-over';

  // flow particles
  if (f.flow) {
    x.strokeStyle = 'rgba(190,225,255,.5)'; x.lineWidth = 1.2;
    for (const p of parts) {
      const k = Math.min(GW-1, Math.max(0, Math.floor(p.x / CW)));
      const r = Math.min(GH-1, Math.max(0, Math.floor(p.y / CH)));
      const [dx, dy] = f.flow[r][k];
      const nx = p.x + dx*1.5, ny = p.y + dy*1.5;
      x.globalAlpha = p.a * .8;
      x.beginPath(); x.moveTo(p.x, p.y); x.lineTo(nx, ny); x.stroke();
      p.x = nx; p.y = ny; p.a -= .012;
      if (p.a <= 0 || p.x < 0 || p.y < 0 || p.x > c.width || p.y > c.height) {
        p.x = Math.random()*c.width; p.y = Math.random()*c.height; p.a = 1;
      }
    }
    x.globalAlpha = 1;
  }

  if (f.skipped) {
    x.fillStyle = 'rgba(0,0,0,.6)'; x.fillRect(0, 0, c.width, c.height);
    x.fillStyle = '#c9a227'; x.font = '600 15px -apple-system,system-ui,sans-serif';
    x.fillText('camera moving — frame not used', 24, c.height/2);
  }

  const d = new Date(f.t);
  document.getElementById('clock').textContent = d.toTimeString().slice(0, 8);
  document.getElementById('meta').textContent =
    `${f.n} detected · ${src.views[f.vi].label}` + (f.skipped ? ' · skipped' : '');
  document.getElementById('pos').textContent = `frame ${i+1} / ${frames.length}`;
  slider.value = i;
  document.querySelectorAll('.v').forEach((e, k) => e.classList.toggle('on', k === f.vi));
}

src.views.forEach((v, k) => {
  const used = v.frames.filter(f => !f.skipped).length;
  const det = v.frames.reduce((s, f) => s + f.n, 0);
  const e = document.createElement('div');
  e.className = 'v';
  e.innerHTML = `<b>${v.label}</b> <span>${v.t_start.slice(11,19)}–${v.t_end.slice(11,19)}`
    + ` · ${v.frames.length} frames (${used} used) · ${det} detections</span>`;
  e.onclick = () => { i = frames.findIndex(f => f.vi === k); draw(); };
  document.getElementById('views').appendChild(e);
});

document.getElementById('sources').innerHTML = DATA.sources.map(s => `
  <div style="margin-bottom:8px">
    <b style="color:#eaf1f7">${s.name}</b><br>
    <span class="meta">${s.video}<br>starts ${s.start_local.slice(11,19)} local
    · ${s.views.length} views</span><br>
    <span class="tag">${s.provenance.filmed_by}</span>
    <span class="tag">${s.provenance.permission}</span>
    <span class="tag">${s.provenance.sharing}</span>
  </div>`).join('');

slider.oninput = () => { i = +slider.value; draw(); };
document.getElementById('fwd').onclick = () => { i = Math.min(frames.length-1, i+1); draw(); };
document.getElementById('back').onclick = () => { i = Math.max(0, i-1); draw(); };
document.getElementById('play').onclick = function () {
  playing = !playing; this.textContent = playing ? 'Pause' : 'Play';
};
setInterval(() => {
  if (playing) { i = (i + 1) % frames.length; }
  draw();
}, 320);
draw();
</script>
"""

if __name__ == '__main__':
    main()
