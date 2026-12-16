import * as THREE from 'three';
import { U } from '../engine/env.ts';
import type { Engine } from '../engine/engine.ts';

/** What the server sends back for one trip. Geometry is already in the local metric frame. */
export interface TripShape {
  trip: string; shape: string; route: string; routeName: string; routeShort: string;
  color: string | null; dir: number; headsign: string; type: string;
  lines: number[][];
  stops: { id: string; x: number; z: number; y: number; name: string; code: string; sched: string }[];
}
export interface Sailing { from: string; to: string; depart: number; headsign: string; dir: number; trip: string; minutes: number; crossing: number | null }
/** The same geometry for a BC Ferries route, with the published timetable instead of stops. */
export interface FerryRoute {
  route: string; name: string; url: string;
  lines: number[][];
  terminals: { id: string; name: string; x: number; z: number; y: number; inFrame: boolean }[];
  sailings: Sailing[];
  feed: { publisher: string; version: string; license: string; source: string; baked: string };
}

const MAX = 240000;

/**
 * The route the selected vehicle is working, drawn on the ground under it.
 *
 * The ambient route ribbons in `fleet` are per route: the four busiest shapes of each, which is
 * what you want when a hundred lines are on screen at once and wrong when one bus is selected.
 * Route 49 publishes fourteen shapes, and a bus short-turning at Dunbar Loop drawn against the
 * full run to Metrotown looks like a bus that has left its route. So this asks the server which
 * shape that trip_id actually runs and draws that, with the stops it calls at.
 *
 * The geometry arrives draped -- the bake lifted it onto bridge decks and dropped it into cuts
 * -- so a 240 over Lions Gate runs along the deck at 61 m rather than through the inlet. One
 * ribbon and one set of stop medallions; both are thrown away on deselect.
 */
export class SelectedRoute {
  group = new THREE.Group();
  /** the trip now drawn, or null */
  trip: string | null = null;
  shape: TripShape | null = null;
  private ribbon: THREE.Mesh;
  private stops: THREE.Points;
  private pos: THREE.BufferAttribute;
  private ext: THREE.BufferAttribute;
  private sPos: THREE.BufferAttribute;
  private n = 0;
  private cache = new Map<string, TripShape | null>();
  private pending = '';
  private col = new THREE.Color('#f0a63c');

  constructor(private en: Engine) {
    en.scene.add(this.group);
    const g = new THREE.BufferGeometry();
    this.pos = new THREE.BufferAttribute(new Float32Array(MAX * 3), 3); this.pos.setUsage(THREE.DynamicDrawUsage);
    this.ext = new THREE.BufferAttribute(new Float32Array(MAX * 3), 3); this.ext.setUsage(THREE.DynamicDrawUsage);
    g.setAttribute('position', this.pos); g.setAttribute('ex', this.ext);
    this.ribbon = new THREE.Mesh(g, new THREE.ShaderMaterial({
      side: THREE.DoubleSide, transparent: true, depthWrite: false, depthTest: false,
      uniforms: { ...U, uMpp: { value: 1 }, uCol: { value: this.col }, uFade: { value: 0 } },
      // ex.xy is the sideways offset in metres at unit width; ex.z is distance along the line,
      // which the fragment shader turns into the travelling dash
      vertexShader: 'attribute vec3 ex; uniform float uMpp; varying float vS; void main(){ vS=ex.z; vec3 p=position; p.xz+=ex.xy*max(2.2,uMpp*2.1); gl_Position=projectionMatrix*viewMatrix*vec4(p,1.); gl_Position.z-=.0016*gl_Position.w; }',
      fragmentShader: 'precision highp float; uniform float uMpp,uTime,uLamps,uFade; uniform vec3 uCol; varying float vS; void main(){ float d=fract(vS/(uMpp*26.)-uTime*.22); float dash=.55+.45*smoothstep(.0,.12,d)*smoothstep(.62,.5,d); gl_FragColor=vec4(uCol*(1.+uLamps*.5)*dash,uFade*.85); }',
    }));
    this.ribbon.frustumCulled = false; this.ribbon.renderOrder = 41; this.group.add(this.ribbon);

    const sg = new THREE.BufferGeometry();
    this.sPos = new THREE.BufferAttribute(new Float32Array(400 * 3), 3); this.sPos.setUsage(THREE.DynamicDrawUsage);
    sg.setAttribute('position', this.sPos);
    this.stops = new THREE.Points(sg, new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, depthTest: false,
      uniforms: { ...U, uCol: { value: this.col }, uFade: { value: 0 }, uSize: { value: 7 } },
      vertexShader: 'uniform float uSize; void main(){ gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_Position.z-=.0018*gl_Position.w; gl_PointSize=uSize; }',
      fragmentShader: 'precision highp float; uniform vec3 uCol; uniform float uFade,uLamps; void main(){ vec2 p=gl_PointCoord*2.-1.; float d=length(p); if(d>1.) discard; float ring=smoothstep(1.,.74,d), core=smoothstep(.56,.42,d); vec3 c=mix(uCol,vec3(.99,.98,.95),core); gl_FragColor=vec4(c*(1.+uLamps*.9),ring*uFade); }',
    }));
    this.stops.frustumCulled = false; this.stops.renderOrder = 43; this.group.add(this.stops);
    this.group.visible = false;
    en.onFrame.push((dt) => this.tick(dt));
  }

  /** Fade in and out rather than appearing, and keep the dash scale honest as the view moves. */
  private fade = 0;
  private tick(dt: number) {
    const want = this.trip ? 1 : 0;
    this.fade += (want - this.fade) * Math.min(1, dt * 6);
    if (this.fade < 0.01 && !want) { this.group.visible = false; return; }
    this.group.visible = this.n > 0;
    const m = this.ribbon.material as THREE.ShaderMaterial, s = this.stops.material as THREE.ShaderMaterial;
    m.uniforms.uMpp.value = this.en.mpp; m.uniforms.uFade.value = this.fade;
    s.uniforms.uFade.value = this.fade; s.uniforms.uSize.value = Math.max(4, Math.min(9, 60 / this.en.mpp));
  }

  /** Draw the route of one trip. Returns what was drawn, or null when the trip is not in the feed. */
  async show(tripId: string, color?: string | null): Promise<TripShape | null> {
    const s = await this.fetchOnce<TripShape>('t:' + tripId, '/api/trip?id=' + encodeURIComponent(tripId), tripId);
    if (s === undefined) return this.shape;          // selection moved on while we were fetching
    if (!s) { this.clear(); return null; }
    this.col.set(color && /^#[0-9a-f]{6}$/i.test(color) ? color : s.color && /^#[0-9a-f]{6}$/i.test(s.color) ? s.color : '#f0a63c');
    this.draw(s.lines, s.stops);
    this.trip = tripId; this.shape = s; this.ferry = null;
    return s;
  }

  /** The same, for a BC Ferries route: the crossing and its terminals, with the next sailings. */
  async showFerry(routeId: string): Promise<FerryRoute | null> {
    const r = await this.fetchOnce<FerryRoute>('f:' + routeId, '/api/ferry?route=' + encodeURIComponent(routeId), 'ferry:' + routeId);
    if (r === undefined) return this.ferry;
    if (!r) { this.clear(); return null; }
    this.col.set('#4aa0bd');
    this.draw(r.lines, r.terminals);
    this.trip = 'ferry:' + routeId; this.ferry = r; this.shape = null;
    return r;
  }

  /** The route of a ferry now drawn, if it is one. */
  ferry: FerryRoute | null = null;

  /** One fetch per key, deduplicated, and `undefined` when the selection changed under us. */
  private async fetchOnce<T>(key: string, url: string, token: string): Promise<T | null | undefined> {
    if (this.trip === token) return (this.cache.get(key) as T) ?? null;
    this.pending = token;
    let v = this.cache.get(key);
    if (v === undefined) {
      try { const r = await fetch(url); v = r.ok ? ((await r.json()) as any) : null; } catch { v = null; }
      this.cache.set(key, v as any);
      // a few dozen is every vehicle a person is likely to click in one session
      if (this.cache.size > 64) this.cache.delete(this.cache.keys().next().value!);
    }
    return this.pending === token ? ((v as T) ?? null) : undefined;
  }

  clear() { this.trip = null; this.shape = null; this.ferry = null; this.pending = ''; }

  private draw(lines: number[][], marks: { x: number; z: number; y: number }[]) {
    let n = 0;
    for (const l of lines) {
      const pts = l.length / 3;
      let run = 0;
      for (let i = 0; i + 1 < pts && n + 6 <= MAX; i++) {
        const a = i * 3, b = a + 3;
        const dx = l[b] - l[a], dz = l[b + 1] - l[a + 1], L = Math.hypot(dx, dz) || 1;
        const nx = -dz / L, nz = dx / L, s0 = run, s1 = run + L; run = s1;
        const put = (o: number, side: number, along: number) => { this.pos.setXYZ(n, l[o], l[o + 2] + 0.9, l[o + 1]); this.ext.setXYZ(n, nx * side, nz * side, along); n++; };
        put(a, 1, s0); put(a, -1, s0); put(b, 1, s1);
        put(b, 1, s1); put(a, -1, s0); put(b, -1, s1);
      }
    }
    this.n = n;
    this.pos.clearUpdateRanges(); this.pos.addUpdateRange(0, n * 3); this.pos.needsUpdate = true;
    this.ext.clearUpdateRanges(); this.ext.addUpdateRange(0, n * 3); this.ext.needsUpdate = true;
    this.ribbon.geometry.setDrawRange(0, n);
    const st = marks.slice(0, 400);
    st.forEach((p, i) => this.sPos.setXYZ(i, p.x, p.y + 1.6, p.z));
    this.sPos.clearUpdateRanges(); this.sPos.addUpdateRange(0, st.length * 3); this.sPos.needsUpdate = true;
    this.stops.geometry.setDrawRange(0, st.length);
    this.group.visible = n > 0;
  }
}
