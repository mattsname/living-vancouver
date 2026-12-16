import * as THREE from 'three';
import { U } from '../engine/env.ts';
import type { Engine } from '../engine/engine.ts';
import { fTime, h } from './dom.ts';

export interface Closure { id: string; name: string; what: string; line: [number, number][]; width: number; corridors: string[]; severs?: string[]; alternative: string; minutes: number }
export interface Simulation {
  closure: Closure; basis: 'simulated';
  cutTrips: number; cutRoutes: { route: string; name: string; short: string; trips: number }[];
  byHour: number[];
  corridors: { route: string; name: string; short: string; normalTripsPerHour: number; addedTripsPerHour: number; load: number; extraMinutes: number }[];
  peakDisplacedPerHour: number; typicalDetourMinutes: number;
  micromobility: { docksNear: number; bikesNear: number; looseNear: number; extraTripsPerHour: number; coverage: number };
  recovery: { backlogTrips: number; clearMinutes: number; totalMinutes: number };
  assumptions: string[];
}
export interface Measurement {
  from: number; to: number;
  hours: { day: string; hour: number; p50: number | null; p90: number | null; bunch: number; canceled: number; buses: number; normalP50: number | null; normalBunch: number | null; delta: number | null }[];
  worst: { day: string; hour: number; delta: number } | null;
  recoveryHours: number | null; daysOfHistory: number; note: string;
}

/**
 * The disruption simulator, and the view that measures a real one.
 *
 * Everything the simulator shows is marked simulated and the model is spelled out underneath
 * it, because a plausible-looking number about a bridge closing is exactly the sort of thing
 * that gets quoted back as fact. The measurement view is the opposite and is marked observed:
 * it only reads what the recorder wrote down.
 */
export class Disruption {
  closures: Closure[] = [];
  sim: Simulation | null = null;
  measurement: Measurement | null = null;
  picked = '';
  hour = new Date().getHours();
  tab: 'simulate' | 'measure' = 'simulate';
  /** hours back the measurement window starts */
  windowHours = 6;
  private busy = false;
  onChange: () => void = () => {};
  private band: THREE.Mesh;
  private fade = 0;

  constructor(private en: Engine) {
    const g = new THREE.BufferGeometry();
    for (const [k, n] of [['position', 3], ['ex', 3]] as const) {
      const a = new THREE.BufferAttribute(new Float32Array(4096 * n), n); a.setUsage(THREE.DynamicDrawUsage); g.setAttribute(k, a);
    }
    this.band = new THREE.Mesh(g, new THREE.ShaderMaterial({
      side: THREE.DoubleSide, transparent: true, depthWrite: false, depthTest: false,
      uniforms: { ...U, uFade: { value: 0 } },
      // ex.xy is the sideways offset in metres, ex.z the distance along the closed segment,
      // which the fragment shader turns into the moving hatch
      vertexShader: 'attribute vec3 ex; varying float vS; void main(){ vS=ex.z; vec3 p=position; p.xz+=ex.xy; gl_Position=projectionMatrix*viewMatrix*vec4(p,1.); gl_Position.z-=.0019*gl_Position.w; }',
      fragmentShader: 'precision highp float; uniform float uFade,uTime,uLamps; varying float vS; void main(){ float d=step(.5,fract(vS*.02-uTime*.25)); vec3 c=mix(vec3(.84,.30,.24),vec3(1.,.82,.5),d*.45); gl_FragColor=vec4(c*(1.+uLamps*.5),uFade*(.34+.18*d)); }',
    }));
    this.band.frustumCulled = false; this.band.renderOrder = 46; this.band.visible = false;
    en.scene.add(this.band);
    en.onFrame.push((dt) => {
      const want = this.sim && this.tab === 'simulate' ? 1 : 0;
      this.fade += (want - this.fade) * Math.min(1, dt * 5);
      this.band.visible = this.fade > 0.01;
      (this.band.material as THREE.ShaderMaterial).uniforms.uFade.value = this.fade;
    });
  }

  async load() {
    try { this.closures = await (await fetch('/api/disruption')).json(); } catch { this.closures = []; }
    this.onChange();
  }

  async pick(id: string) {
    this.picked = id; this.busy = true; this.onChange();
    try {
      this.sim = await (await fetch(`/api/disruption?id=${encodeURIComponent(id)}&hour=${this.hour}`)).json();
      if (this.sim?.closure) this.drawBand(this.sim.closure);
    } catch { this.sim = null; }
    this.busy = false; this.onChange();
  }

  async loadMeasurement() {
    this.busy = true; this.onChange();
    try { this.measurement = await (await fetch(`/api/disruption/measure?hours=${this.windowHours}`)).json(); } catch { this.measurement = null; }
    this.busy = false; this.onChange();
  }

  /** A hatched band across the closed segment, so you can see where it is. */
  private drawBand(c: Closure) {
    const pos = this.band.geometry.getAttribute('position') as THREE.BufferAttribute;
    const ex = this.band.geometry.getAttribute('ex') as THREE.BufferAttribute;
    let n = 0, run = 0;
    for (let k = 0; k + 1 < c.line.length; k++) {
      const [x0, z0] = c.line[k], [x1, z1] = c.line[k + 1];
      const dx = x1 - x0, dz = z1 - z0, L = Math.hypot(dx, dz) || 1, nx = (-dz / L) * c.width, nz = (dx / L) * c.width;
      const steps = Math.max(1, Math.ceil(L / 60));
      for (let i = 0; i < steps && n + 6 <= 4096; i++) {
        const a = i / steps, b = (i + 1) / steps;
        const ax = x0 + dx * a, az = z0 + dz * a, bx = x0 + dx * b, bz = z0 + dz * b;
        const ay = this.en.city.height(ax, az) + 3, by = this.en.city.height(bx, bz) + 3;
        const v = (px: number, py: number, pz: number, side: number, along: number) => { pos.setXYZ(n, px, py, pz); ex.setXYZ(n, nx * side, nz * side, along); n++; };
        v(ax, ay, az, 1, run); v(ax, ay, az, -1, run); v(bx, by, bz, 1, run + L / steps);
        v(bx, by, bz, 1, run + L / steps); v(ax, ay, az, -1, run); v(bx, by, bz, -1, run + L / steps);
        run += L / steps;
      }
    }
    for (const a of [pos, ex]) { a.clearUpdateRanges(); a.addUpdateRange(0, n * 3); a.needsUpdate = true; }
    this.band.geometry.setDrawRange(0, n);
  }

  render(el: HTMLElement, fly: (x: number, z: number) => void) {
    const kids: (Node | null)[] = [
      h('div', { class: 'dh' }, h('h2', {}, 'Disruption'),
        h('div', { class: 'chips tabs' },
          ...(['simulate', 'measure'] as const).map((t) => h('button', { class: this.tab === t ? 'on' : '', onclick: () => { this.tab = t; if (t === 'measure' && !this.measurement) void this.loadMeasurement(); else this.onChange(); } }, t === 'simulate' ? 'What if' : 'What happened')))),
    ];
    if (this.tab === 'simulate') kids.push(...this.simulateUi(fly));
    else kids.push(...this.measureUi());
    el.replaceChildren(...(kids.filter(Boolean) as Node[]));
  }

  private simulateUi(fly: (x: number, z: number) => void): (Node | null)[] {
    const out: (Node | null)[] = [
      h('p', { class: 'simtag' }, 'Simulated. None of this is happening.'),
      h('div', { class: 'chips' }, ...this.closures.map((c) => h('button', { class: this.picked === c.id ? 'on' : '', onclick: () => void this.pick(c.id) }, c.name.replace(/,.*$/, '')))),
    ];
    if (this.busy) { out.push(h('p', { class: 'quiet' }, 'Modelling…')); return out; }
    const s = this.sim;
    if (!s || !s.closure) { out.push(h('p', { class: 'quiet' }, 'Choose a closure to model.')); return out; }
    const hours = ['Early', 'Morning peak', 'Midday', 'Afternoon peak', 'Evening', 'Late'];
    const hourOf = [6, 8, 12, 17, 20, 23];
    out.push(
      h('p', { class: 'detail' }, s.closure.what),
      h('div', { class: 'chips' }, ...hours.map((n, i) => h('button', { class: this.hour === hourOf[i] ? 'on' : '', onclick: () => { this.hour = hourOf[i]; void this.pick(this.picked); } }, n))),
      h('div', { class: 'stats' },
        stat(String(s.cutTrips), 'trips a day cut'),
        stat(String(s.peakDisplacedPerHour), 'per hour at the peak'),
        stat(`+${s.typicalDetourMinutes} min`, 'on a typical crossing'),
        stat(fmtDur(s.recovery.totalMinutes), 'to get back to normal')),
      h('div', { class: 'acts' }, h('button', { onclick: () => fly(s.closure.line[0][0], s.closure.line[0][1]) }, 'Show me where'),
        h('span', { class: 'quiet' }, `Instead: ${s.closure.alternative}`)),
      h('div', { class: 'dh' }, h('h2', {}, 'Routes cut')),
      h('div', { class: 'chips small' }, ...s.cutRoutes.slice(0, 12).map((r) => h('span', { class: 'tag', title: r.name }, `${r.short} · ${r.trips}`))),
      h('div', { class: 'dh' }, h('h2', {}, 'Where they go')),
      ...s.corridors.map((c) => h('div', { class: 'bar' },
        h('span', {}, `${c.short}`),
        h('div', { class: 'track' }, h('i', { style: `width:${Math.min(100, (c.load / 2) * 100).toFixed(0)}%;--c:${c.load > 1.6 ? '#c4473c' : c.load > 1.25 ? '#e0a526' : '#5f9a6a'}` })),
        h('em', {}, `${c.normalTripsPerHour}/h + ${c.addedTripsPerHour} · +${c.extraMinutes} min`))),
      h('div', { class: 'dh' }, h('h2', {}, 'Bikes and scooters nearby')),
      h('p', { class: 'quiet' }, `${s.micromobility.bikesNear} Mobi bikes at ${s.micromobility.docksNear} docks and ${s.micromobility.looseNear} loose vehicles are within reach of the cut stops, against ${s.micromobility.extraTripsPerHour} extra short trips an hour the model expects: ${Math.round(s.micromobility.coverage * 100)}% covered.`),
      h('div', { class: 'dh' }, h('h2', {}, 'Recovery')),
      h('p', { class: 'quiet' }, `${s.closure.minutes} min closed, a backlog of about ${s.recovery.backlogTrips} trips, ${fmtDur(s.recovery.clearMinutes)} to clear it once service resumes.`),
      h('div', { class: 'dh' }, h('h2', {}, 'What the model assumes')),
      h('ul', { class: 'assume' }, ...s.assumptions.map((a) => h('li', {}, a))),
    );
    return out;
  }

  private measureUi(): (Node | null)[] {
    const out: (Node | null)[] = [
      h('p', { class: 'obstag' }, 'Observed. Read from the recorder, not modelled.'),
      h('div', { class: 'chips' }, ...[3, 6, 12, 24].map((n) => h('button', { class: this.windowHours === n ? 'on' : '', onclick: () => { this.windowHours = n; void this.loadMeasurement(); } }, `Last ${n} h`))),
    ];
    if (this.busy) { out.push(h('p', { class: 'quiet' }, 'Reading the record…')); return out; }
    const m = this.measurement;
    if (!m || !m.hours.length) { out.push(h('p', { class: 'quiet' }, m?.note ?? 'Nothing recorded for this window yet. The recorder writes an hourly summary; come back after it has run for an hour.')); return out; }
    const max = Math.max(60, ...m.hours.map((x) => Math.abs(x.delta ?? 0)));
    out.push(
      h('p', { class: 'quiet' }, m.note),
      ...m.hours.map((x) => h('div', { class: 'bar' },
        h('span', {}, `${String(x.hour).padStart(2, '0')}:00`),
        h('div', { class: 'track mid' }, h('i', {
          style: `width:${Math.min(50, (Math.abs(x.delta ?? 0) / max) * 50).toFixed(0)}%;margin-left:${x.delta != null && x.delta < 0 ? (50 - Math.min(50, (Math.abs(x.delta) / max) * 50)).toFixed(0) : 50}%;--c:${(x.delta ?? 0) > 60 ? '#c4473c' : (x.delta ?? 0) < -60 ? '#5f9fd0' : '#5f9a6a'}`,
        })),
        h('em', {}, x.delta == null ? '–' : `${x.delta > 0 ? '+' : ''}${Math.round(x.delta / 60)} min vs normal`))),
      m.worst ? h('p', { class: 'quiet' }, `Worst hour: ${m.worst.day} at ${String(m.worst.hour).padStart(2, '0')}:00, ${Math.round(m.worst.delta / 60)} min worse than that hour usually is.` + (m.recoveryHours != null ? ` Back inside its normal band ${m.recoveryHours} hour${m.recoveryHours === 1 ? '' : 's'} later.` : ' It has not come back inside its normal band yet.')) : null,
      h('p', { class: 'note' }, `${m.daysOfHistory} day${m.daysOfHistory === 1 ? '' : 's'} of history. Lateness is the network-wide median deviation from the timetable, from TransLink's own trip predictions. Last read ${fTime(m.to)}.`),
    );
    return out;
  }
}

const stat = (v: string, l: string) => h('div', { class: 'stat' }, h('b', {}, v), h('span', {}, l));
const fmtDur = (m: number) => (m < 90 ? `${Math.round(m)} min` : `${(m / 60).toFixed(1)} h`);
