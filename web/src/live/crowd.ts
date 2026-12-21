import * as THREE from 'three';
import { COMMON_FRAG, COMMON_VERT, U } from '../engine/env.ts';
import type { Engine } from '../engine/engine.ts';

/**
 * The parade crowd, in the city rather than beside it.
 *
 * `scripts/crowd_model.py --json` writes the model this reads, and writes the standalone page
 * from the same `build()`, so a figure standing on Pacific Boulevard here and a blob on that
 * page are the same number. Nothing is computed twice: the density curve is not reimplemented
 * in a shader, it is uploaded as a 90-texel strip and sampled.
 *
 * It is drawn twice over, because a crowd is two different things depending on how far away you
 * are standing:
 *
 *   the mass    a drape over the real ground -- the boulevard's sidewalks and the car park the
 *               crowd was actually in -- lit by density. Measured on screen: at 0.6 m/pixel the
 *               procession is an unmistakable warm band down the boulevard; at 3 m/pixel it is
 *               a thin one and the plaza is still a clear patch; past about 8 it is a hairline.
 *   the figures one instance per modelled person, 1:1, appearing as the camera comes down past
 *               about 2 m/pixel. There is no multiplier and no sampling: if you fly down to
 *               Marinaside and count, the count is the model's.
 *
 * What it does not do is pretend to be measured. The model is a reconstruction pinned to eleven
 * observed moments; `observations` travels with it so the interface can say which minutes those
 * are, and the figure density is an assumption named in the Python, not a count.
 */
export interface Observation { t: string; kind: 'note' | 'video' | 'data'; what: string; src: string; s: number | null }
export interface ParadeModel {
  title: string; date: string; tz: string; from: string; to: string; basis: string;
  /** the window as epoch ms, which is the authority — see zoneOffsetMs */
  fromMs?: number; toMs?: number; utcOffsetMin?: number;
  route: [number, number][]; cum: number[]; total: number; N: number;
  frames: { t: string; front: number | null; dens: number[]; plaza: number }[];
  observations: Observation[];
  /** each measured polygon with its own density: the car park filled, the square did not */
  areas: { kind: string; name: string; area: number; perM2: number; ring: [number, number][] }[];
  plaza: [number, number]; davie: [number, number]; marinaside_s: number;
  /** the kerb at each route point, from the lane count on that stretch of road */
  kerb: number[]; walk: number; perM2: number;
}

/**
 * The fallback, and only the fallback. A model that carries `fromMs` is believed outright,
 * because asking the platform turned out to be the wrong thing to do: Chrome 159 and node 22
 * answer GMT-07:00 for America/Vancouver in December 2026 where node 24 answers GMT-08:00, and
 * -8 is the offset the afternoon actually happened at. On the live site the -7 answer put the
 * crowd an hour ahead of the recording it is meant to sit inside, so the street was empty under
 * twenty thousand people and nothing in the interface could have told you why.
 */
function zoneOffsetMs(date: string, tz: string): number {
  try {
    const parts = new Intl.DateTimeFormat('en-US', { timeZone: tz, timeZoneName: 'longOffset' }).formatToParts(new Date(date + 'T12:00:00Z'));
    const m = /GMT([+-])(\d\d):(\d\d)/.exec(parts.find((p) => p.type === 'timeZoneName')?.value ?? '');
    if (m) return (m[1] === '-' ? -1 : 1) * (+m[2] * 60 + +m[3]) * 60000;
  } catch { /* fall through to the December offset */ }
  return -8 * 3600e3;
}

const DENS = /* glsl */ `
uniform sampler2D uDens; uniform float uN, uPlaza;
// Linear between texels by hand: the strip is R32F and sampled NEAREST, because filtering a
// float texture is an extension and this is two fetches and a mix.
float densAt(float u){
  float x = clamp(u, 0., 1.) * (uN - 1.), i = floor(x), f = x - i;
  float a = texture(uDens, vec2((i + .5) / uN, .5)).r;
  float b = texture(uDens, vec2((min(i + 1., uN - 1.) + .5) / uN, .5)).r;
  return mix(a, b, f);
}
float densOf(float u){ return u < 0. ? uPlaza : densAt(u); }
// The same split the standalone page draws with: below .45 it is people waiting, above it the
// procession is passing. One formula, so the two pictures agree about what is happening.
float hotOf(float v){ return clamp((v - .45) / .55, 0., 1.); }
// How much of the crowd is drawn as people rather than as mass, at this distance from the
// camera. Both passes call it, and that is the point: the figures giving way and the drape
// coming back must be the same number. They were not -- the figures stopped at a hard 760 m
// and the drape dimmed on zoom alone -- which cut a clean straight line across the Plaza of
// Nations where one side had figures, the other had a dimmed drape, and the seam between them
// had neither. A circle around the camera, drawn on the ground, is a very convincing slice.
uniform float uNear, uFar;
float figFade(float d){ return 1. - smoothstep(uNear, uFar, d); }
`;

export class Crowd {
  group = new THREE.Group();
  model: ParadeModel | null = null;
  /** the window the model covers, in epoch ms */
  from = 0; to = 0;
  /** 0 … 1, how much of the crowd is on screen right now */
  alpha = 0;
  /** the minute the clock is sitting in, for the interface to quote */
  minute = '';
  front: number | null = null;
  on = true;
  private loading: Promise<void> | null = null;
  private dens: Float32Array | null = null;
  private tex: THREE.DataTexture | null = null;
  private mass?: THREE.Mesh; private figs?: THREE.Mesh;
  /** where figures start giving way to the drape, and where they are gone, in metres */
  private uni = { uDens: { value: null as THREE.Texture | null }, uN: { value: 1 }, uPlaza: { value: 0 }, uAlpha: { value: 0 }, uFig: { value: 0 }, uDim: { value: 0 }, uNear: { value: 420 }, uFar: { value: 1000 } };
  /** how many people the model puts on the ground at its peak, which is what `figs` draws */
  peak = 0;
  /**
   * How many are standing this minute. Not a measurement of the crowd and not an estimate of
   * it: it is the model's own number, and it follows arithmetically from one assumption times
   * two measured areas. Every slot's threshold is uniform on [0,1], so the share of a stretch
   * that is standing at density d is exactly min(1, d) -- no need to walk 56,062 instances.
   *
   * Checked against a real count over the instance buffer, four minutes across the afternoon:
   * 20,522 against 20,578 drawn at 14:32, 34,699 against 34,546 at 15:30, 38,120 against 37,992
   * at 16:30 and at 17:00. Worst 0.44%, and the sign flips, so it is the sampling noise you
   * would expect and not a bias. Rounded to three figures on the way out, because the fourth
   * would be fiction.
   */
  count = 0;
  /**
   * The fullest minute the model ever reaches, and when. Not `peak`, which is how many slots
   * exist -- every slot standing at once would need density 1 everywhere simultaneously, and
   * the model never does that: the boulevard has emptied long before the plaza fills.
   */
  peakStanding = 0; peakAt = '';
  private nLine = 0; private nPlaza = 0;

  constructor(private en: Engine, private url = '/parade/mls-cup-2026.json') { en.scene.add(this.group); this.group.visible = false; }

  /** Fetched and built once, the first time anything asks to see it. */
  load() { return (this.loading ??= this.fetch()); }
  private async fetch() {
    // `no-cache` revalidates rather than refetching: a 304 when the model has not moved, the
    // new file the moment it has. Vite content-hashes what it bundles, but this lives in
    // web/static under a fixed name, so a browser that has seen the parade once will otherwise
    // keep showing the version it saw -- which is how a corrected window went out and changed
    // nothing for anybody who had already looked.
    const m: ParadeModel = await (await fetch(this.url, { cache: 'no-cache' })).json();
    this.model = m;
    if (m.fromMs && m.toMs) { this.from = m.fromMs; this.to = m.toMs; }
    else { const off = zoneOffsetMs(m.date, m.tz); this.from = Date.parse(`${m.date}T${m.from}:00Z`) - off; this.to = Date.parse(`${m.date}T${m.to}:00Z`) - off; }
    this.dens = new Float32Array(m.N);
    this.tex = new THREE.DataTexture(this.dens, m.N, 1, THREE.RedFormat, THREE.FloatType);
    this.tex.minFilter = this.tex.magFilter = THREE.NearestFilter; this.tex.needsUpdate = true;
    this.uni.uDens.value = this.tex; this.uni.uN.value = m.N;
    this.buildMass(m); this.buildFigures(m);
    for (const fr of m.frames) {
      let band = 0; for (const d of fr.dens) band += Math.min(1, d);
      const n = (this.nLine / m.N) * band + this.nPlaza * Math.min(1, fr.plaza);
      if (n > this.peakStanding) { this.peakStanding = n; this.peakAt = fr.t; }
    }
  }

  // ------------------------------------------------------------------ the mass
  /**
   * A ribbon down the boulevard as wide as the kerb plus the sidewalk behind it, and the two
   * measured polygons at the Plaza of Nations. Every vertex takes its height from the terrain
   * rather than the centreline's, so the drape stays on the ground where Pacific Boulevard
   * climbs away from the water.
   */
  private buildMass(m: ParadeModel) {
    const P: number[] = [], S: number[] = [], L: number[] = [], K: number[] = [], B: number[] = [], I: number[] = [];
    const h = (x: number, z: number) => this.en.city.height(x, z) + 0.25;
    for (let i = 0; i < m.route.length; i++) {
      const a = m.route[Math.max(0, i - 1)], b = m.route[Math.min(m.route.length - 1, i + 1)];
      const dx = b[0] - a[0], dz = b[1] - a[1], d = Math.hypot(dx, dz) || 1, nx = -dz / d, nz = dx / d;
      const [cx, cz] = m.route[i], W = m.kerb[i] + m.walk;
      for (const side of [-1, 1]) { const x = cx + nx * W * side, z = cz + nz * W * side; P.push(x, h(x, z), z); S.push(m.cum[i] / m.total); L.push(side); K.push(0); B.push(m.kerb[i] / W); }
      if (i) { const o = (i - 1) * 2; I.push(o, o + 1, o + 2, o + 1, o + 3, o + 2); }
    }
    const topD = Math.max(m.perM2, ...m.areas.map((a) => a.perM2 ?? m.perM2));
    for (const area of m.areas) {
      const base = P.length / 3, ring = area.ring.slice(0, -1).length === area.ring.length - 1 ? area.ring.slice(0, -1) : area.ring;
      // an area's share of the fullest density anywhere, so the square reads thinner than the
      // car park on the drape as well as in the figure count
      const share = (area.perM2 ?? m.perM2) / topD;
      let cx = 0, cz = 0; for (const [x, z] of ring) { cx += x / ring.length; cz += z / ring.length; }
      P.push(cx, h(cx, cz), cz); S.push(-1); L.push(0); K.push(1); B.push(share);
      for (const [x, z] of ring) { P.push(x, h(x, z), z); S.push(-1); L.push(1); K.push(1); B.push(share); }
      // a fan from the centroid: both polygons here are a car park and a square, convex enough
      // that a fan tiles them, and the one check that matters -- that the fill lands on the
      // ground it was measured over -- is visible in the picture
      for (let i = 0; i < ring.length; i++) I.push(base, base + 1 + i, base + 1 + ((i + 1) % ring.length));
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(P, 3));
    g.setAttribute('aS', new THREE.Float32BufferAttribute(S, 1));
    g.setAttribute('aLat', new THREE.Float32BufferAttribute(L, 1));
    g.setAttribute('aKind', new THREE.Float32BufferAttribute(K, 1));
    // two meanings, one attribute: on the boulevard it is where the kerb falls across the
    // ribbon; on a measured area it is that polygon's share of the fullest density
    g.setAttribute('aProf', new THREE.Float32BufferAttribute(B, 1));
    g.setIndex(I);
    this.mass = new THREE.Mesh(g, new THREE.ShaderMaterial({
      uniforms: { ...U, ...this.uni }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
      vertexShader: COMMON_VERT + /* glsl */ `
        attribute float aS, aLat, aKind, aProf; varying float vS, vLat, vKind, vProf; varying vec3 vW;
        void main(){ vS=aS; vLat=aLat; vKind=aKind; vProf=aProf; vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }`,
      fragmentShader: COMMON_FRAG + DENS + /* glsl */ `
        varying float vS, vLat, vKind, vProf; varying vec3 vW; uniform float uAlpha, uDim;
        void main(){
          float v = densOf(vKind > .5 ? -1. : vS); if (v < .012 || uAlpha < .004) discard;
          float hot = hotOf(v), a = abs(vLat), t = min(1., v);
          // waiting, the crowd is behind the kerb; as the procession passes it fills the road
          float walk = smoothstep(vProf - .14, vProf + .03, a);
          // an area keeps its measured edge, softened over the last fifth so a car park full of
          // people does not read as a shape somebody drew on the map, and is scaled by how full
          // that particular polygon got -- the square beside the car park did not fill
          float prof = vKind > .5 ? mix(1., .5, smoothstep(.76, 1., a)) * vProf : mix(walk, 1. - .22 * a, hot);
          // a crowd clumps: break the stripe up with the same noise the clouds and water use
          float clump = .62 + .62 * noise(vW.xz * .055) * (1. - hot * .45);
          // a shade off linear: the waiting crowd is genuinely thinner than the procession and
          // should look it, but at .42 against 1.13 it was being lost against a daylit street
          t = pow(t * prof * clump, .8); if (t < .012) discard;
          vec3 col = vKind > .5 ? vec3(.74, .40, 1.) : mix(vec3(.28, .48, 1.), vec3(1., .60, .28), hot);
          // additive, so distance has to take light away rather than mix fog in
          float d = distance(vW, cameraPosition);
          float far = exp(-max(0., d - uFocusDist * .8) * uFogDen * 1.4);
          // give way exactly where the figures are standing, and come back where they are not
          gl_FragColor = vec4(col * t * (.52 + .40 * hot) * uAlpha * far * (1. - .72 * uDim * figFade(d)), 1.);
        }`,
    }));
    this.mass.frustumCulled = false; this.mass.renderOrder = 45; this.group.add(this.mass);
  }

  // ------------------------------------------------------------------ the figures
  /**
   * One instance per person the model puts on the ground at full density, placed once. A slot
   * carries the threshold it appears at, so the crowd builds and thins in place instead of
   * shuffling about between frames, and a slot that is standing at 14:05 is the same person
   * standing at 14:06.
   */
  private buildFigures(m: ParadeModel) {
    const t0 = performance.now();
    const W = m.walk, rnd = mulberry(0x9e3779b9);
    const pos: number[] = [], inf: number[] = [];
    const push = (x: number, z: number, u: number, r: number) => {
      pos.push(x, this.en.city.height(x, z), z);
      // u along the route (or -1 at the plaza), the density this one appears at, a seed, a height
      inf.push(u, r, rnd(), 1.54 + rnd() * 0.34);
    };
    // lining the boulevard: both sides, between the kerb and the back of the sidewalk
    const nLine = Math.round(m.total * 2 * W * m.perM2);
    for (let i = 0; i < nLine; i++) {
      const s = rnd() * m.total, seg = locate(m.cum, s);
      const a = m.route[seg], b = m.route[Math.min(m.route.length - 1, seg + 1)];
      const f = (s - m.cum[seg]) / Math.max(1e-6, (m.cum[Math.min(m.cum.length - 1, seg + 1)] - m.cum[seg]));
      const dx = b[0] - a[0], dz = b[1] - a[1], d = Math.hypot(dx, dz) || 1;
      const cx = a[0] + dx * f, cz = a[1] + dz * f, side = rnd() < 0.5 ? -1 : 1;
      const off = (m.kerb[seg] + rnd() * W) * side;
      push(cx + (-dz / d) * off, cz + (dx / d) * off, s / m.total, rnd());
    }
    // the plaza: rejection sampling inside the measured polygons, so the crowd stops at their edge
    let nPlaza = 0;
    for (const area of m.areas) {
      const ring = area.ring, want = Math.round(area.area * (area.perM2 ?? m.perM2));
      let x0 = Infinity, x1 = -Infinity, z0 = Infinity, z1 = -Infinity;
      for (const [x, z] of ring) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); z0 = Math.min(z0, z); z1 = Math.max(z1, z); }
      for (let i = 0, guard = 0; i < want && guard < want * 40; guard++) {
        const x = x0 + rnd() * (x1 - x0), z = z0 + rnd() * (z1 - z0);
        if (!inside(ring, x, z)) continue;
        push(x, z, -1, rnd()); i++; nPlaza++;
      }
    }
    this.peak = nLine + nPlaza; this.nLine = nLine; this.nPlaza = nPlaza;

    const q = new THREE.PlaneGeometry(1, 1);
    const g = new THREE.InstancedBufferGeometry();
    g.index = q.index; g.setAttribute('position', q.getAttribute('position'));
    g.setAttribute('iPos', new THREE.InstancedBufferAttribute(new Float32Array(pos), 3));
    g.setAttribute('iInf', new THREE.InstancedBufferAttribute(new Float32Array(inf), 4));
    g.instanceCount = this.peak;
    this.figs = new THREE.Mesh(g, new THREE.ShaderMaterial({
      uniforms: { ...U, ...this.uni }, side: THREE.DoubleSide,
      vertexShader: COMMON_VERT + DENS + /* glsl */ `
        attribute vec3 iPos; attribute vec4 iInf; uniform float uFig;
        varying vec2 vQ; varying vec3 vW; varying float vSeed, vHot;
        void main(){
          float v = densOf(iInf.x);
          float k = uFig * figFade(distance(iPos, cameraPosition));
          // nothing to draw: collapse the quad to a point behind the camera rather than
          // branching the whole crowd out of the draw call
          if (v < iInf.y || k < .004) { gl_Position = vec4(2., 2., 2., 1.); return; }
          vHot = hotOf(v); vSeed = iInf.z; vQ = position.xy;
          // shrinking into the ground rather than vanishing, so the far edge of the crowd is a
          // gradient and not an event
          float h = iInf.w * min(1., k * 1.6);
          vec3 right = normalize(vec3(viewMatrix[0][0], 0., viewMatrix[2][0]));
          vec3 p = iPos + right * position.x * h * .76 + vec3(0., (position.y + .5) * h, 0.);
          vec4 w = modelMatrix * vec4(p, 1.); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w;
        }`,
      fragmentShader: COMMON_FRAG + /* glsl */ `
        varying vec2 vQ; varying vec3 vW; varying float vSeed, vHot;
        // The quad is 0.76 of a person's height wide, so a half-width of k here is k * 0.38 h on
        // the ground: shoulders at .34 are 0.44 m across and the head at .15 is 0.19 m, which is
        // a person rather than the half-metre skull the first pass drew.
        void main(){
          float x = vQ.x * 2., y = vQ.y + .5;
          float w = y < .47 ? .22 : y < .80 ? .34 : 0.;
          bool head = length(vec2(x / .15, (y - .90) / .072)) < 1.;
          if (abs(x) > w && !head) discard;
          float r = h11(vSeed * 97.3), r2 = h11(vSeed * 311.7 + 5.);
          // December: coats. A minority in the club's blue and white, which is styling and not
          // something anybody counted -- the About panel's line about stylized colour covers it.
          vec3 coat = r < .34 ? mix(vec3(.05, .12, .30), vec3(.72, .78, .86), step(.62, r2))
                    : mix(vec3(.10, .11, .13), vec3(.30, .26, .24), r2);
          vec3 alb = head ? mix(vec3(.62, .46, .36), vec3(.90, .76, .66), r2) : coat;
          vec3 N = normalize(vec3(x * .5, .62, -.74));
          vec3 c = lit(alb, N, vW, .74);
          c += vec3(1., .72, .42) * alb * uLamps * .12;
          gl_FragColor = vec4(fog(c, vW, cameraPosition), 1.);
        }`,
    }));
    this.figs.frustumCulled = false; this.figs.renderOrder = 46; this.group.add(this.figs);
    console.info(`crowd: ${this.peak.toLocaleString()} figures (${nLine.toLocaleString()} lining, ${nPlaza.toLocaleString()} at the plaza) in ${Math.round(performance.now() - t0)} ms`);
  }

  /** Does this moment have a crowd in it at all? Cheap enough to ask every frame. */
  covers(t: number) { return this.from > 0 && t >= this.from - 60e3 && t <= this.to + 60e3; }

  update(t: number, dt: number) {
    const want = this.on && this.covers(t) ? 1 : 0;
    if (want && !this.loading) { void this.load(); return; }
    const m = this.model; if (!m || !this.dens) return;
    this.alpha += (want - this.alpha) * Math.min(1, dt * 3.2);
    this.group.visible = this.alpha > 0.004;
    if (!this.group.visible) { this.minute = ''; this.front = null; return; }
    // between the minute the model wrote and the next one, so a 1x scrub is not a slideshow
    const x = Math.max(0, Math.min(m.frames.length - 1.0001, (t - this.from) / 60e3));
    const i = Math.floor(x), f = x - i, a = m.frames[i], b = m.frames[Math.min(m.frames.length - 1, i + 1)];
    for (let k = 0; k < m.N; k++) this.dens[k] = a.dens[k] + (b.dens[k] - a.dens[k]) * f;
    this.tex!.needsUpdate = true;
    const plaza = a.plaza + (b.plaza - a.plaza) * f;
    this.uni.uPlaza.value = plaza;
    let band = 0; for (let k = 0; k < m.N; k++) band += Math.min(1, this.dens[k]);
    this.count = Math.round((this.nLine / m.N) * band + this.nPlaza * Math.min(1, plaza));
    this.uni.uAlpha.value = this.alpha;
    // Figures come in as the camera comes down, and only then: at 3 m/pixel a person is a third
    // of a pixel and 56,000 of them are an expensive grey haze. The drape gives way on its own,
    // later threshold -- at 1 m/pixel a figure is drawn but is still only a pixel and a half, so
    // taking the mass away then would leave a stretch of zoom where the crowd is barely there.
    const mpp = this.en.mpp;
    this.uni.uFig.value = Math.max(0, Math.min(1, (2.3 - mpp) / 1.2)) * this.alpha;
    this.uni.uDim.value = Math.max(0, Math.min(1, (0.62 - mpp) / 0.38));
    this.minute = a.t;
    this.front = a.front == null || b.front == null ? a.front : a.front + (b.front - a.front) * f;
  }

  /** Where the procession is now, for the camera to be sent to. */
  frontAt(): [number, number] | null {
    const m = this.model; if (!m || this.front == null) return null;
    const s = Math.min(this.front, m.total), i = locate(m.cum, s);
    const a = m.route[i], b = m.route[Math.min(m.route.length - 1, i + 1)];
    const f = (s - m.cum[i]) / Math.max(1e-6, m.cum[Math.min(m.cum.length - 1, i + 1)] - m.cum[i]);
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  }
}

/** The segment index whose start is at or before `s`. */
function locate(cum: number[], s: number) { let lo = 0, hi = cum.length - 1; while (lo < hi - 1) { const mid = (lo + hi) >> 1; if (cum[mid] <= s) lo = mid; else hi = mid; } return lo; }
function inside(ring: [number, number][], x: number, z: number) { let c = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) if (ring[i][1] > z !== ring[j][1] > z && x < ((ring[j][0] - ring[i][0]) * (z - ring[i][1])) / (ring[j][1] - ring[i][1]) + ring[i][0]) c = !c; return c; }
/** Seeded, so the same person stands in the same place on every reload and in every screenshot. */
function mulberry(seed: number) { return () => { seed |= 0; seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
