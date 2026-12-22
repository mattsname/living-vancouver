import * as THREE from 'three';
import { toX, toZ } from '../../../shared/geo.ts';
import { U } from '../engine/env.ts';
import type { Engine } from '../engine/engine.ts';
import type { TripShape } from './route.ts';

export interface JourneyLeg {
  mode: 'walk' | 'transit';
  dep: number; arr: number;
  from: { name: string; lat: number; lon: number; stop?: string };
  to: { name: string; lat: number; lon: number; stop?: string };
  metres?: number;
  route?: string; routeShort?: string; routeName?: string; color?: string; kind?: string;
  trip?: string; headsign?: string; shape?: string; calls?: number;
  vehicle?: string; delay?: number; delayBasis?: string;
}
export interface Chance {
  p: number; source: 'measured' | 'placeholder' | 'mixed'; note: string;
  tightestS: number | null; p90ArriveS: number;
  links: { at: string; bufferS: number; p: number; from: string; to: string }[];
}
export interface JourneyDoc {
  /** set when the planner was asked to arrive by a time rather than leave at one */
  by?: number; slackS?: number;
  depart: number; arrive: number; minutes: number; transfers: number; walkMetres: number;
  legs: JourneyLeg[]; chance: Chance; ms: number; error?: string;
}

const MAX = 120000;
const WALK = new THREE.Color('#cfc6b4');

/**
 * A planned journey drawn on the city: each ridden leg along the route the vehicle will take,
 * each walk as a dotted line, and the ends marked.
 *
 * The ridden legs are not straight lines between stops. Each one asks the server for the shape
 * its trip runs -- the same answer a selected bus gets -- and is cut to the part between the
 * stop boarded and the stop left, so the journey follows the street the bus follows and crosses
 * the bridge the bus crosses.
 */
export class JourneyLine {
  group = new THREE.Group();
  doc: JourneyDoc | null = null;
  private mesh: THREE.Mesh;
  private pos: THREE.BufferAttribute;
  private ext: THREE.BufferAttribute;
  private col: THREE.BufferAttribute;
  private ends: THREE.Points;
  private endPos: THREE.BufferAttribute;
  private cache = new Map<string, TripShape | null>();
  private fade = 0;

  constructor(private en: Engine) {
    en.scene.add(this.group);
    const g = new THREE.BufferGeometry();
    this.pos = dyn(MAX, 3); this.ext = dyn(MAX, 4); this.col = dyn(MAX, 3);
    g.setAttribute('position', this.pos); g.setAttribute('ex', this.ext); g.setAttribute('col', this.col);
    this.mesh = new THREE.Mesh(g, new THREE.ShaderMaterial({
      side: THREE.DoubleSide, transparent: true, depthWrite: false, depthTest: false,
      uniforms: { ...U, uMpp: { value: 1 }, uFade: { value: 0 } },
      // ex.xy sideways offset, ex.z distance along, ex.w 1 for a walk (dashed) 0 for a ride
      vertexShader: 'attribute vec4 ex; attribute vec3 col; uniform float uMpp; varying float vS,vW; varying vec3 vC; void main(){ vS=ex.z; vW=ex.w; vC=col; vec3 p=position; p.xz+=ex.xy*max(2.6,uMpp*(ex.w>.5?1.4:2.4)); gl_Position=projectionMatrix*viewMatrix*vec4(p,1.); gl_Position.z-=.0017*gl_Position.w; }',
      fragmentShader: 'precision highp float; uniform float uMpp,uTime,uLamps,uFade; varying float vS,vW; varying vec3 vC; void main(){ float a=1.; if(vW>.5){ a=step(.45,fract(vS/(uMpp*7.))); } else { float d=fract(vS/(uMpp*30.)-uTime*.18); a=.6+.4*smoothstep(0.,.1,d)*smoothstep(.7,.55,d); } if(a<.05) discard; gl_FragColor=vec4(vC*(1.+uLamps*.6),a*uFade*.92); }',
    }));
    this.mesh.frustumCulled = false; this.mesh.renderOrder = 44; this.group.add(this.mesh);

    const eg = new THREE.BufferGeometry();
    this.endPos = dyn(64, 3); eg.setAttribute('position', this.endPos);
    this.ends = new THREE.Points(eg, new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, depthTest: false,
      uniforms: { ...U, uFade: { value: 0 } },
      vertexShader: 'void main(){ gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_Position.z-=.002*gl_Position.w; gl_PointSize=13.; }',
      fragmentShader: 'precision highp float; uniform float uFade,uLamps,uTime; void main(){ vec2 p=gl_PointCoord*2.-1.; float d=length(p); if(d>1.) discard; float pulse=.85+.15*sin(uTime*2.2); float ring=smoothstep(1.,.78,d)*pulse, core=smoothstep(.5,.34,d); vec3 c=mix(vec3(.96,.72,.32),vec3(1.,.97,.9),core); gl_FragColor=vec4(c*(1.+uLamps),ring*uFade); }',
    }));
    this.ends.frustumCulled = false; this.ends.renderOrder = 45; this.group.add(this.ends);

    // the chosen ends, which live outside `group` because they are shown whether or not there
    // is a journey to draw
    const pg = new THREE.BufferGeometry();
    this.pinPos = dyn(2, 3); pg.setAttribute('position', this.pinPos);
    this.pinKind = new THREE.BufferAttribute(new Float32Array(2), 1); this.pinKind.setUsage(THREE.DynamicDrawUsage);
    pg.setAttribute('kind', this.pinKind);
    this.pinMesh = new THREE.Points(pg, new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, depthTest: false,
      uniforms: { ...U },
      vertexShader: 'attribute float kind; varying float vK; void main(){ vK=kind; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_Position.z-=.0025*gl_Position.w; gl_PointSize=22.; }',
      fragmentShader: 'precision highp float; uniform float uTime,uLamps; varying float vK; void main(){ vec2 p=gl_PointCoord*2.-1.; float d=length(p); if(d>1.) discard; float pulse=.8+.2*sin(uTime*2.6 - vK*1.6); float ring=smoothstep(1.,.74,d)*pulse, core=smoothstep(.46,.3,d); vec3 start=vec3(.44,.86,.56), finish=vec3(1.,.74,.34); vec3 c=mix(start,finish,vK); gl_FragColor=vec4(mix(c,vec3(1.),core)*(1.+uLamps), max(ring*.85, core)); }',
    }));
    this.pinMesh.frustumCulled = false; this.pinMesh.renderOrder = 46; this.pinMesh.visible = false;
    en.scene.add(this.pinMesh);
    this.group.visible = false;
    en.onFrame.push((dt) => this.tick(dt));
  }

  private tick(dt: number) {
    const want = this.doc ? 1 : 0;
    this.fade += (want - this.fade) * Math.min(1, dt * 5);
    if (this.fade < 0.01 && !want) { this.group.visible = false; return; }
    this.group.visible = true;
    (this.mesh.material as THREE.ShaderMaterial).uniforms.uMpp.value = this.en.mpp;
    (this.mesh.material as THREE.ShaderMaterial).uniforms.uFade.value = this.fade;
    (this.ends.material as THREE.ShaderMaterial).uniforms.uFade.value = this.fade;
  }

  private pinPos!: THREE.BufferAttribute; private pinKind!: THREE.BufferAttribute;
  private pinMesh!: THREE.Points; private pinN = 0;
  clear() { this.doc = null; this.pins(null, null); }

  /**
   * The two ends, marked as soon as they are chosen rather than once a journey is found.
   *
   * The route line only exists after the planner answers, which meant that setting a start and
   * an end -- the moment you most want confirmation that the city understood you -- drew
   * nothing at all. These are drawn on their own, stay up while the planner thinks, and stay up
   * when it fails, because "no journey found" is a useful answer about two points you can see.
   */
  pins(from: { lat: number; lon: number } | null, to: { lat: number; lon: number } | null) {
    const pts = [from, to].filter(Boolean) as { lat: number; lon: number }[];
    for (let i = 0; i < 2; i++) {
      const p = pts[i];
      if (p) { const x = toX(p.lon), z = toZ(p.lat); this.pinPos.setXYZ(i, x, this.en.city.height(x, z) + 3, z); this.pinKind.setX(i, i === 0 && from ? 0 : 1); }
      else this.pinPos.setXYZ(i, 0, -9999, 0);
    }
    this.pinPos.needsUpdate = true; this.pinKind.needsUpdate = true;
    this.pinMesh.visible = pts.length > 0;
    this.pinN = pts.length;
  }

  /** Draw a journey, fetching each ridden leg's own shape. */
  async show(j: JourneyDoc) {
    this.doc = j;
    const shapes = await Promise.all(j.legs.map((l) => (l.mode === 'transit' && l.trip ? this.shape(l.trip) : Promise.resolve(null))));
    if (this.doc !== j) return;                       // a newer journey arrived while we fetched
    let n = 0;
    const put = (x0: number, y0: number, z0: number, x1: number, y1: number, z1: number, s: number, walk: number, c: THREE.Color) => {
      const dx = x1 - x0, dz = z1 - z0, L = Math.hypot(dx, dz) || 1, nx = -dz / L, nz = dx / L;
      if (n + 6 > MAX) return;
      const v = (x: number, y: number, z: number, side: number, along: number) => { this.pos.setXYZ(n, x, y, z); this.ext.setXYZW(n, nx * side, nz * side, along, walk); this.col.setXYZ(n, c.r, c.g, c.b); n++; };
      v(x0, y0, z0, 1, s); v(x0, y0, z0, -1, s); v(x1, y1, z1, 1, s + L);
      v(x1, y1, z1, 1, s + L); v(x0, y0, z0, -1, s); v(x1, y1, z1, -1, s + L);
    };
    const height = (x: number, z: number) => Math.max(this.en.city.height(x, z), 0) + 1.2;

    j.legs.forEach((l, i) => {
      const c = l.mode === 'walk' ? WALK : new THREE.Color(/^#[0-9a-f]{6}$/i.test(l.color ?? '') ? l.color! : KIND_COLOR[l.kind ?? 'bus'] ?? '#e0a526');
      const pts = l.mode === 'transit' ? cut(shapes[i], l) : null;
      if (pts && pts.length >= 6) {
        let run = 0;
        for (let k = 0; k + 5 < pts.length; k += 3) {
          const L = Math.hypot(pts[k + 3] - pts[k], pts[k + 4] - pts[k + 1]);
          put(pts[k], pts[k + 2] + 1.2, pts[k + 1], pts[k + 3], pts[k + 5] + 1.2, pts[k + 4], run, 0, c);
          run += L;
        }
        return;
      }
      // a walk, or a ride whose shape we could not get: the straight line between its ends,
      // broken into pieces so it follows the ground rather than cutting through a hill
      const x0 = toX(l.from.lon), z0 = toZ(l.from.lat), x1 = toX(l.to.lon), z1 = toZ(l.to.lat);
      const d = Math.hypot(x1 - x0, z1 - z0), steps = Math.max(1, Math.min(120, Math.ceil(d / 40)));
      let run = 0;
      for (let k = 0; k < steps; k++) {
        const a = k / steps, b = (k + 1) / steps;
        const ax = x0 + (x1 - x0) * a, az = z0 + (z1 - z0) * a, bx = x0 + (x1 - x0) * b, bz = z0 + (z1 - z0) * b;
        put(ax, height(ax, az), az, bx, height(bx, bz), bz, run, l.mode === 'walk' ? 1 : 0, c);
        run += Math.hypot(bx - ax, bz - az);
      }
    });

    for (const a of [this.pos, this.ext, this.col]) { a.clearUpdateRanges(); a.addUpdateRange(0, n * a.itemSize); a.needsUpdate = true; }
    this.mesh.geometry.setDrawRange(0, n);
    const ends = [j.legs[0]?.from, j.legs[j.legs.length - 1]?.to].filter(Boolean) as { lat: number; lon: number }[];
    ends.forEach((p, i) => { const x = toX(p.lon), z = toZ(p.lat); this.endPos.setXYZ(i, x, height(x, z) + 6, z); });
    this.endPos.clearUpdateRanges(); this.endPos.addUpdateRange(0, ends.length * 3); this.endPos.needsUpdate = true;
    this.ends.geometry.setDrawRange(0, ends.length);
  }

  private async shape(trip: string): Promise<TripShape | null> {
    let s = this.cache.get(trip);
    if (s === undefined) {
      try { const r = await fetch('/api/trip?id=' + encodeURIComponent(trip)); s = r.ok ? ((await r.json()) as TripShape) : null; } catch { s = null; }
      this.cache.set(trip, s);
      if (this.cache.size > 80) this.cache.delete(this.cache.keys().next().value!);
    }
    return s;
  }
}

const KIND_COLOR: Record<string, string> = { bus: '#e0a526', shuttle: '#b5653a', subway: '#1b6fb3', lightrail: '#1b6fb3', commuter: '#80276c', ferry: '#2f86a6' };
function dyn(n: number, size: number) { const a = new THREE.BufferAttribute(new Float32Array(n * size), size); a.setUsage(THREE.DynamicDrawUsage); return a; }

/** The part of a trip's shape between the stop boarded and the stop left. */
function cut(s: TripShape | null, l: JourneyLeg): number[] | null {
  if (!s || !s.lines.length) return null;
  const line = s.lines.reduce((a, b) => (b.length > a.length ? b : a));
  const near = (lat: number, lon: number) => {
    const x = toX(lon), z = toZ(lat);
    let bi = 0, bd = Infinity;
    for (let i = 0; i + 2 < line.length; i += 3) { const d = (line[i] - x) ** 2 + (line[i + 1] - z) ** 2; if (d < bd) { bd = d; bi = i; } }
    return bd < 160 * 160 ? bi : -1;
  };
  const a = near(l.from.lat, l.from.lon), b = near(l.to.lat, l.to.lon);
  if (a < 0 || b < 0 || a === b) return null;
  // the shape runs in the trip's own direction, which may be either way round for this leg
  const out: number[] = [];
  if (a < b) for (let i = a; i <= b; i += 3) out.push(line[i], line[i + 1], line[i + 2]);
  else for (let i = a; i >= b; i -= 3) out.push(line[i], line[i + 1], line[i + 2]);
  return out;
}
