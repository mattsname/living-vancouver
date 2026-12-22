import type { CityEvent, Entity, Observation, SourceHealth, SourceRecord } from '../../../shared/model.ts';
import { MOVING } from '../../../shared/model.ts';
import { toLat, toLon, toX, toZ } from '../../../shared/geo.ts';
import type { Engine } from '../engine/engine.ts';
import type { Live } from '../live/store.ts';
import type { Fleet, Track } from '../live/fleet.ts';
import type { World } from '../live/world.ts';
import { iconPath } from '../live/world.ts';
import { LAYERS, layer, layerOfEntity, layerOfEvent, saveLayers } from '../live/layers.ts';
import { ago, dayKey, fDay, fTime, fWhen, h, safeUrl, svg, zone } from './dom.ts';
import { vanDayLong } from '../../../shared/time.ts';
import type { Clock } from './clock.ts';
import type { Pose } from '../engine/camera.ts';
import type { SelectedRoute } from '../live/route.ts';
import { JourneyPanel } from './journey-ui.ts';
import type { Disruption } from './disruption-ui.ts';
import type { Crowd } from '../live/crowd.ts';
import { DisplayOptions } from './options.ts';

const I = { search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.500 4.500', layers: 'M12 4l8 4.500-8 4.500-8-4.500zM4 13l8 4.500 8-4.500', places: 'M12 21c-4-5-6-8-6-11a6 6 0 1 1 12 0c0 3-2 6-6 11zM12 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4', film: 'M4 6h16v12H4zM8 6v12M16 6v12M4 12h16', pulse: 'M3 12h4l3-7 4 14 3-7h4', x: 'M6 6l12 12M18 6L6 18', play: 'M8 5l11 7-11 7z', pause: 'M8 5v14M16 5v14', follow: 'M12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0M12 3v4M12 17v4M3 12h4M17 12h4', feed: 'M4 6h16M4 12h16M4 18h10', moon: 'M19 14a8 8 0 1 1-9-9 6.500 6.500 0 0 0 9 9z', bell: 'M6 16V11a6 6 0 1 1 12 0v5l1.500 2h-15zM10 20.500h4', info: 'M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 11v5M12 8v.1', cog: 'M4 7h10M18 7h2M4 17h2M10 17h10M16 9.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM8 19.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5', journey: 'M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 17h5a3 3 0 0 0 0-6h-3a3 3 0 0 1 0-6h6', burst: 'M12 4v3M12 17v3M4 12h3M17 12h3M6.5 6.5l2 2M15.5 15.5l2 2M17.5 6.5l-2 2M8.5 15.5l-2 2M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5' };
export interface Poi { n: string; k: string; x: number; z: number; w: number }
/** Three significant figures. A reconstructed crowd quoted to the person is a lie about itself. */
const sig = (n: number) => (n < 1000 ? Math.round(n) : +n.toPrecision(3));
/** A relative level in words. The legend says activity, not people, because outside four
 *  filmed minutes nobody counted anybody and a number invites you to believe one. */
const ACTIVITY = (f: number) => (f < 0.02 ? 'almost no' : f < 0.12 ? 'light' : f < 0.35 ? 'building' : f < 0.7 ? 'heavy' : 'peak');
type Sel = { t: 'entity'; id: string } | { t: 'event'; id: string } | { t: 'building'; id?: string; name: string; x: number; z: number; top: number; base: number } | { t: 'place'; name: string; kind: string; x: number; z: number } | { t: 'obs'; id: string };
const BASIS: Record<string, string> = { observed: 'Observed', estimated: 'Estimated', scheduled: 'Scheduled, not confirmed', historical: 'Historical record', simulated: 'Simulated' };
const STAT: Record<string, string> = { IN_TRANSIT_TO: 'Next stop', STOPPED_AT: 'Stopped at', INCOMING_AT: 'Arriving at' };
const OCC: Record<string, string> = { EMPTY: 'empty', MANY_SEATS_AVAILABLE: 'many seats', FEW_SEATS_AVAILABLE: 'few seats', STANDING_ROOM_ONLY: 'standing room', CRUSHED_STANDING_ROOM_ONLY: 'packed', FULL: 'full', NOT_ACCEPTING_PASSENGERS: 'not boarding' };
const COMP = (d: number) => ['north', 'northeast', 'east', 'southeast', 'south', 'southwest', 'west', 'northwest'][Math.round((((d % 360) + 360) % 360) / 45) % 8];
const get = (k: string, d: any) => { try { return JSON.parse(localStorage.getItem('lb.' + k) ?? 'null') ?? d; } catch { return d; } }, put = (k: string, v: any) => { try { localStorage.setItem('lb.' + k, JSON.stringify(v)); } catch { /* private mode */ } };

export class App {
  root = document.getElementById('ui')!; sel: Sel | null = null; private panel = h('aside', { class: 'panel', hidden: true, 'aria-label': 'Details' }); private drawer = h('section', { class: 'drawer', hidden: true }); private open = ''; private feedEl = h('ol', { class: 'feed' }); private clockEl = h('span', { class: 'clock' }); private dateEl = h('span', { class: 'date' }); private wxEl = h('span', { class: 'wx' }); private status = h('button', { class: 'status', title: 'Data sources', onclick: () => this.toggle('sources') }); private bar = h('div', { class: 'tbar' }); private toast = h('div', { class: 'toast', role: 'status' }); poi: Poi[] = []; streets: [string, number, number][] = []; hoods: { n: string; x: number; y: number; a: number; r: [number, number][] }[] = []; ambient = false; private feedOpen: boolean = get('feed', innerWidth > 760 && innerHeight > 520); private panelT = 0; private lastPanel = ''; notify: boolean = get('notify', false); hood: string | null = null;
  constructor(private en: Engine, private live: Live, private fleet: Fleet, private world: World, private clock: Clock, private hooks: { radar: () => void; drawHood: (r: [number, number][] | null) => void; plain: (on: boolean) => void; route: SelectedRoute; journey: JourneyPanel; disruption: Disruption; crowd: Crowd }) {
    this.opts = new DisplayOptions(en, this.panel);
    const btn = (id: string, icon: string, label: string, fn?: () => void) => h('button', { class: 'ib', id: 'b-' + id, title: label, 'aria-label': label, onclick: fn ?? (() => this.toggle(id)) }, svg(icon));
    this.root.append(h('header', { class: 'mast' }, h('h1', {}, 'Living Vancouver'), h('p', {}, this.clockEl, this.dateEl), h('p', {}, this.wxEl)),
      h('nav', { class: 'rail', 'aria-label': 'Tools' }, btn('search', I.search, 'Search  /'), btn('layers', I.layers, 'Layers  L'), btn('places', I.places, 'Places & saved views  P'), btn('time', I.moon, 'Time of day & playback  T'), btn('journey', I.journey, 'Plan a journey  J'), btn('disruption', I.burst, 'Disruption simulator'), btn('ambient', I.film, 'Ambient mode  M', () => this.setAmbient(!this.ambient)), btn('settings', I.cog, 'Settings'), btn('about', I.info, 'About  ?')),
      h('section', { class: 'feedbox', 'aria-label': 'City activity' }, h('button', { class: 'feedhead', 'aria-expanded': String(this.feedOpen), onclick: (e: Event) => { this.feedOpen = !this.feedOpen; put('feed', this.feedOpen); (e.currentTarget as HTMLElement).setAttribute('aria-expanded', String(this.feedOpen)); this.feedEl.hidden = !this.feedOpen; } }, 'City activity', h('i')), this.feedEl), this.drawer, this.panel, this.bar, this.recon, this.status, this.toast);
    this.feedEl.hidden = !this.feedOpen; live.onObs.push(() => this.renderFeed()); live.onEvents.push((a, snap) => { this.renderFeed(); if (!snap && this.notify) this.pushNotes(a); }); live.onState.push(() => this.renderStatus()); setInterval(() => { this.renderStatus(); this.renderFeed(); if (this.open === 'sources' || this.open === 'places') return; }, 15000); setInterval(() => this.renderMast(), 1000); clock.onChange.push(() => { this.renderMast(); this.renderBar(); if (this.open === 'time') this.renderTime(); }); live.onEnv.push(() => this.renderMast());
    en.rig.onFollowLost = () => this.refreshPanel(true); addEventListener('keydown', (e) => this.key(e)); let idle: any; const wake = () => { document.body.classList.remove('idle'); clearTimeout(idle); if (this.ambient) idle = setTimeout(() => document.body.classList.add('idle'), 3500); }; addEventListener('pointermove', wake); addEventListener('keydown', wake); addEventListener('pointerdown', wake);
    document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement && this.ambient) this.setAmbient(false); }); en.rig.onUser = () => { if (this.ambient) this.cineHold = performance.now() + 25000; }; this.renderMast(); this.renderBar(); this.renderStatus();
  }
  private cineHold = 0; private opts: DisplayOptions;
  // ------------------------------------------------------------ the parade reconstruction
  /**
   * While the crowd is on screen this says, unprompted, that it is a reconstruction. It is not
   * in the feed and not a toast: both of those go away, and a viewer who arrives at minute
   * forty of a replay would otherwise see twenty thousand people on Pacific Boulevard with
   * nothing anywhere telling them that nobody counted them.
   */
  private recon = h('aside', { class: 'recon', hidden: true, 'aria-label': 'About the crowd on screen' });
  private reconKey = '';
  private renderRecon() {
    const c = this.hooks.crowd, m = c.model, show = c.alpha > 0.02 && !!m;
    this.recon.hidden = !show; if (!show || !m) { this.reconKey = ''; return; }
    const front = c.front, where = front == null ? 'gathering, before the procession starts'
      : front >= m.total ? 'at the Plaza of Nations' : `${Math.round(front)} m along, ${Math.round(m.total - front)} m to go`;
    const key = c.minute + '|' + where + '|' + sig(c.count) + '|' + c.closed.map((x) => x.label + x.state).join();
    if (key === this.reconKey) return; this.reconKey = key;
    this.recon.replaceChildren(
      h('b', {}, m.title), h('span', { class: 'rc-t' }, c.minute),
      h('span', { class: 'rc-n' + (c.measured ? ' meas' : ''), title: c.measured
        ? 'These minutes are from Matt\u2019s own video of the head of the parade'
        : 'Relative crowd activity. Outside the filmed minutes the size of the crowd is illustrative, not counted.' },
        c.measured ? 'filmed' : 'modelled', ' \u00b7 ', ACTIVITY(c.count / Math.max(1, c.peakStanding)), ' crowd activity'),
      h('span', { class: 'rc-w' }, where),
      h('em', {}, c.measured ? 'The one stretch that was filmed' : 'Reconstruction \u2014 crowd size is illustrative'),
      h('span', { class: 'rc-shut' }, !c.closed.length ? '' :
        (c.closed.some((x) => x.state === 'closed') ? '\u25cf ' : '\u25cb ')
        + (c.closed.length === 1 ? c.closed[0].label.replace(/,.*$/, '') + ' ' + c.closed[0].state
          : `${c.closed.length} streets closed or reduced`)),
      h('button', { onclick: () => this.toggle('parade') }, 'What it is pinned to'));
  }
  /** The eleven moments the model rests on, and the three things it assumes between them. */
  private renderParade() {
    const c = this.hooks.crowd, m = c.model;
    if (!m) { this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'Parade crowd')), h('p', { class: 'quiet' }, 'The model has not loaded yet.')); return; }
    const mins = (s: string) => +s.slice(0, 2) * 60 + +s.slice(3, 5), nowM = c.minute ? mins(c.minute) : -1;
    this.drawer.replaceChildren(
      h('div', { class: 'dh' }, h('h2', {}, m.title), c.covers(this.clock.now()) ? null : h('button', { onclick: () => this.seekParade() }, 'Replay it')),
      h('p', { class: 'warn' }, h('b', {}, 'Four minutes of this were filmed. The rest is a model. '),
        `Matt's video covers ${m.measured[0]}\u2013${m.measured[1]}, the head of the parade passing his window, and that is the only stretch anybody watched. Everything else joins up the observed moments listed below. `,
        h('b', {}, 'Crowd size outside those four minutes is illustrative'), ', not counted \u2014 the figures show relative activity and where it is, not how many people were there.'),
      ...(m.closures?.length ? [
        h('div', { class: 'dh' }, h('h2', {}, 'Streets')),
        h('p', { class: 'quiet' }, 'TransLink published nothing about any of this. The 13:33 note records that the alert feed carried no closure or detour \u2014 all 24 alerts were generic trip cancellations \u2014 and that the closure was only observable from how the vehicles behaved. So every line here is somebody watching out of a window.'),
        h('ul', { class: 'shutlist' }, ...m.closures.map((cl) => {
          const now = this.hooks.crowd.closed.find((x) => x.label === cl.label);
          return h('li', { class: 'shut' + (now ? ' on ' + now.state : '') },
            h('b', {}, cl.label), h('i', {}, ' ', cl.direction),
            cl.src === 'recalled' ? h('em', { class: 'prov-tag' }, ' recalled, not in the notes') : null,
            h('span', {}, ...cl.at.map((e) => h('span', { class: 'ev s-' + e.state, title: e.why },
              e.t, ' ', e.state === 'done' ? 'superseded' : e.state))));
        }))] : []),
      h('div', { class: 'dh' }, h('h2', {}, 'What it is pinned to')),
      h('ul', { class: 'obs' }, ...m.observations.map((o) => h('li', { class: 'ob k-' + o.kind + (nowM >= 0 && Math.abs(mins(o.t) - nowM) <= 4 ? ' on' : '') },
        h('b', {}, o.t), h('span', {}, o.what), h('em', {}, `${o.kind} · ${o.src}`)))),
      h('div', { class: 'dh' }, h('h2', {}, 'What it assumes')),
      h('dl', {}, ...([
        this.row('Standing now', h('span', {}, `${sig(c.count).toLocaleString()} `, h('em', { class: 'prov-tag' }, 'the model’s number, not a count'))),
        this.row('At its fullest', `${sig(c.peakStanding).toLocaleString()}, at ${c.peakAt}, when the plaza is full and the boulevard has long emptied. One figure each — ${c.peak.toLocaleString()} are placed in all, but they never stand at once.`),
        this.row('What that rests on', h('span', {}, `${m.perM2} people per m² in the car park, ${m.areas.find((a) => a.kind !== 'parking')?.perM2 ?? m.perM2} in the square beside it. `,
          h('em', { class: 'prov-tag' }, 'reported, not counted'), ' — someone standing in it at the time describes the car park as tight but still possible to shuffle out of, and the square as less full. The only hard count is twenty people in one video frame, from a detector that cannot resolve a packed crowd, so that stays a floor.')),
        this.row('If that is wrong', `It is the density times two measured areas, so it moves in a straight line. One step looser on the car park — 1.5 per m², a crowd you could walk through — gives ${sig((c.peakStanding / m.perM2) * 1.5).toLocaleString()}; one step tighter, 3 per m², where you only move when the crowd moves, gives ${sig((c.peakStanding / m.perM2) * 3).toLocaleString()}.`),
        this.row('Where they stand', `In the ${m.walk} m behind the kerb, both sides. The kerb is not one number — it comes from the lane count on each stretch of Pacific Boulevard, ${Math.min(...m.kerb)} m out where it is two lanes and ${Math.max(...m.kerb)} m where it widens to four — so the crowd lines the kerb the city actually draws. The ${m.walk} m is the assumption: the clip shows people on the sidewalk and not in the roadway, which is the only check on it.`),
        this.row('The plaza', `${m.areas.map((a) => `${a.area.toLocaleString()} m² ${a.name || a.kind}`).join(' and ')} — the car park around the stage and the square beside it, both real polygons. The crowd stops at their edge because that is where the ground stops.`),
        this.row('Pace', `${Math.round(m.total)} m from Davie Street to the Plaza of Nations in 30 minutes, set by the observed moments rather than assumed.`),
      ].filter(Boolean) as Node[])),
      h('p', { class: 'quiet' }, 'Coat colours are stylized, like the city\'s windows and trees. The buses in the same minutes are measured positions, not part of the model.'));
  }
  /** The measured delay on the parade corridor, for drawing under the modelled crowd. */
  private corridor: { hour: number; excess: number | null; p50: number; cityP50: number | null }[] | null = null;
  private async loadCorridor(from: number, to: number) {
    try {
      const r = await fetch(`/api/corridor?key=pacific&from=${Math.round(from)}&to=${Math.round(to)}`);
      if (!r.ok) return;
      const d = await r.json();
      this.corridor = (d.hours ?? []).filter((h: any) => h.day === '2026-12-19');
    } catch { /* the overlay is optional; the crowd is not */ }
  }

  /** Put the clock where the crowd is and the camera where it can see it. */
  seekParade() {
    const c = this.hooks.crowd;
    const go = () => {
      this.clock.window = { from: c.from, to: c.to, title: c.model?.title ?? 'Event' };
      void this.clock.seek(c.from + 25 * 60e3, true); this.clock.speed = 10; this.clock.paused = false;
      this.en.rig.flyTo({ x: 260, z: 1010, dist: 2100, az: 300, tilt: 30 }, 4);
      void this.loadCorridor(c.from - 3600e3, c.to + 3600e3);
      this.say('Replaying the parade — a reconstruction');
    };
    if (c.model) go(); else void c.load().then(go).catch(() => this.say('The parade model could not be loaded.'));
  }
  /** Solo: show one layer and flatten the city behind it, so 400 buses are findable.
   *  Deliberately not persisted — a reload comes back to the layers you actually chose. */
  private solo: string | null = null; private preSolo: { on: Record<string, boolean>; xray: number } | null = null;
  private setSolo(id: string | null) {
    if (id && this.solo !== id) {
      if (!this.preSolo) this.preSolo = { on: Object.fromEntries(LAYERS.map((l) => [l.id, l.on])), xray: this.fleet.xray };
      for (const l of LAYERS) l.on = l.id === id;
      // darken the city rather than flatten it: plain turns the buildings pale, which is
      // the wrong way round when the thing you are looking for is a small bright dot
      this.solo = id; this.fleet.xray = Math.max(this.fleet.xray, 0.6);
      this.say(`Showing only ${LAYERS.find((l) => l.id === id)?.name ?? id}`);
    } else {
      if (this.preSolo) { for (const l of LAYERS) l.on = this.preSolo.on[l.id] ?? l.on; this.fleet.xray = this.preSolo.xray; this.preSolo = null; }
      this.solo = null;
    }
    this.layerChange(false); this.renderLayers();
  }
  say(s: string) { this.toast.textContent = s; this.toast.classList.add('on'); clearTimeout((this.toast as any).t); (this.toast as any).t = setTimeout(() => this.toast.classList.remove('on'), 2800); }
  private key(e: KeyboardEvent) { if ((e.target as HTMLElement).closest('input,textarea')) { if (e.key === 'Escape') this.close(); return; } if (e.metaKey || e.ctrlKey || e.altKey) return; if (e.key === 'Escape' && this.opts.back()) return; const k = e.key.toLowerCase(); if (k === '/') { e.preventDefault(); this.toggle('search'); } else if (k === '?') this.toggle('about'); else if (k === 'l') this.toggle('layers'); else if (k === 'p') this.toggle('places'); else if (k === 't') this.toggle('time'); else if (k === 'm') this.setAmbient(!this.ambient); else if (k === 'h') document.body.classList.toggle('bare'); else if (k === 'u') this.underground(!this.fleet.xray); else if (k === 'n') this.en.rig.flyTo({ az: 0 }, 0.8); else if (k === 'escape') { if (this.ambient) this.setAmbient(false); else if (this.open) this.close(); else this.select(null); } }
  underground(on: boolean) { this.fleet.xray = on ? 1 : 0; this.say(on ? 'Underground view' : 'Surface view'); }
  // ------------------------------------------------------------ masthead
  private renderMast() {
    const t = this.clock.now(); this.clockEl.textContent = fTime(t); this.clockEl.title = `${fTime(t)} ${zone(t)} · Vancouver`; this.dateEl.textContent = `${vanDayLong(t)} · ${zone(t)}`; const w = this.clock.weather(), tide = this.live.get('tide'), p: string[] = []; if (w?.tempC != null) p.push(`${Math.round(w.tempC)}°C`); if (w?.text) p.push(String(w.text)); else if (w?.wx) p.push(w.wx); if (w?.windMps > 5) p.push(`${COMP(w.windDir ?? 0)} wind ${Math.round(w.windMps * 3.6)} km/h`); if (tide?.trend && this.clock.isLive) p.push(`tide ${tide.trend}`); this.wxEl.textContent = p.join(' · ').replace(/^(-?\d+°C) · (.)/, (_m, a, b) => `${a} · ${b.toUpperCase()}`);
  }
  private renderStatus() { const hs = [...this.live.health.values()].filter((x) => x.state !== 'dormant'), bad = hs.filter((x) => x.state === 'error' || x.state === 'stale').length, s = this.status; s.className = 'status ' + (!this.live.connected ? 'off' : bad > hs.length * 0.25 ? 'warn' : 'ok'); const mv = [...this.fleet.tracks.values()].length; s.replaceChildren(h('i'), !this.live.connected ? 'Reconnecting…' : `${mv.toLocaleString()} moving · ${hs.filter((x) => x.state === 'ok').length} sources live${layer('traffic').on ? ' · street cars simulated' : ''}`); }
  // ------------------------------------------------------------ feed
  private feedItems() {
    const now = this.clock.now(), out: { t: number; id: string; text: string; sub: string; w: number; act: () => void; c: string; icon: string }[] = []; const list = this.clock.isLive ? [...this.live.obs.values()] : this.clock.pastObs;
    for (const o of list) if (!this.hood || (o.lat != null && this.inHood(o.lon!, o.lat))) out.push({ t: o.t, id: o.id, text: o.text, sub: o.certainty === 'observed' ? '' : o.certainty === 'correlation' ? 'Coincidence in the data' : 'Inferred', w: o.weight, act: () => this.select({ t: 'obs', id: o.id }, true), c: 'o-' + o.certainty, icon: o.kind });
    for (const e of this.live.events.values()) { if (e.t > now + 60e3) continue; if (e.severity < 1 && !(this.world.isLive(e, now) && (!e.end || !e.start || e.end - e.start < 5 * 3600e3) && ['sports', 'concert', 'theater', 'festival', 'fireworks', 'parade', 'market', 'satellite-pass'].includes(e.kind))) continue; if (e.basis === 'historical' || (e.start && e.start > now + 3 * 3600e3) || (e.end && e.end < now)) continue; if (now - Math.max(e.t, e.start ?? 0) > 36 * 3600e3 && e.severity < 2) continue; const l = layerOfEvent(e); if (!l || (!l.on && e.severity < 2)) continue; if (this.hood && (e.lat == null || !this.inHood(e.lon!, e.lat))) continue; out.push({ t: Math.min(now, Math.max(e.t, e.start && e.start <= now ? e.start : 0)), id: e.id, text: e.title, sub: e.place && !e.title.includes(e.place) ? e.place : '', w: 0.3 + e.severity * 0.18 + (this.world.isLive(e, now) ? 0.1 : 0), act: () => this.select({ t: 'event', id: e.id }, true), c: 'sev' + e.severity, icon: l.icon }); }
    const seen = new Set<string>(); return out.sort((a, b) => b.w * 2.4 - (now - b.t) / 7.2e6 - (a.w * 2.4 - (now - a.t) / 7.2e6)).filter((x) => { const k = x.text.slice(0, 46); if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, 24).sort((a, b) => b.t - a.t);
  }
  private feedKey = '';
  renderFeed() { if (this.feedEl.hidden) return; const items = this.feedItems(), now = this.clock.now(), key = items.map((i) => i.id + i.text).join('|') + this.hood; if (key !== this.feedKey) { const had = new Set([...this.feedEl.children].map((c) => (c as any).k)); this.feedKey = key; this.feedEl.replaceChildren(...items.map((i) => { const li = h('li', { class: i.c + (had.size && !had.has(i.id) ? ' new' : '') }, h('button', { onclick: i.act }, h('time', {}, ago(now - i.t)), h('span', {}, i.text, i.sub ? h('em', {}, i.sub) : null))); (li as any).k = i.id; (li as any).ts = i.t; return li; })); if (!items.length) this.feedEl.append(h('li', { class: 'quiet' }, 'Nothing notable right now.')); } else for (const li of this.feedEl.children) { const tm = li.querySelector('time'); if (tm) tm.textContent = ago(now - (li as any).ts); } }
  // ------------------------------------------------------------ selection
  select(s: Sel | null, fly = false) {
    this.sel = s; this.fleet.selected = s?.t === 'entity' ? s.id : null; this.world.selected = s && (s.t === 'entity' || s.t === 'event') ? s.id : null; this.world.invalidate(); this.lastPanel = ''; this.showRoute(s); if (!s) { this.panel.hidden = true; if (this.en.rig.follow) this.en.rig.follow = null; return; } const p = this.where(s), lp = this.subject(s); if (fly && p) { const d = this.en.rig.goal.dist; this.en.rig.flyTo({ x: p[0], z: p[1], dist: Math.min(d, lp || (s.t === 'entity' && MOVING.has((this.live.entities.get(s.id)?.kind ?? 'other') as any)) ? 1800 : 2600) }); if (s.t === 'entity' && this.fleet.tracks.has(s.id)) setTimeout(() => this.follow(), 60); else if (lp) setTimeout(() => this.followEntity(lp.e.id), 60); } this.refreshPanel(true);
  }
  /** Draw the route the selected vehicle is working, and take it away again on deselect. */
  private showRoute(s: Sel | null) {
    const e = s?.t === 'entity' ? this.live.entities.get(s.id) ?? this.fleet.tracks.get(s.id)?.e : null;
    const done = () => { if (this.sel === s) this.refreshPanel(true); };
    if (!e || !MOVING.has(e.kind)) { this.hooks.route.clear(); return; }
    // a BC Ferries ship has no trip to look up: she is identified by name and drawn on the
    // route she usually works, which is an assignment and labelled as one
    const fr = String(e.props.ferryRoute ?? '');
    if (fr) { void this.hooks.route.showFerry(fr).then(done); return; }
    const trip = String(e.props.trip ?? '');
    if (!trip) { this.hooks.route.clear(); return; }
    void this.hooks.route.show(trip, typeof e.props.color === 'string' ? e.props.color : null).then(done);
  }
  private where(s: Sel): [number, number] | null { if (s.t === 'entity') { const t = this.fleet.tracks.get(s.id); if (t) return [t.x, t.z]; const e = this.live.entities.get(s.id); return e ? [toX(e.lon), toZ(e.lat)] : null; } if (s.t === 'event') { const e = this.live.events.get(s.id); if (!e) return null; const v = e.props.venue ? this.world.venues.get(String(e.props.venue)) : null; return e.lat != null ? [toX(e.lon!), toZ(e.lat)] : v ? [toX(v.lon), toZ(v.lat)] : null; } if (s.t === 'obs') { const t = this.subject(s); if (t) return [t.x, t.z]; const o = this.live.obs.get(s.id) ?? this.clock.pastObs.find((x) => x.id === s.id); return o?.lat != null ? [toX(o.lon!), toZ(o.lat)] : null; } return [s.x, s.z]; }
  /** The moving thing an alert is about, while it is still moving. An alert records the lat/lon
   *  of its subject at the moment it fired, and for a plane or a bus that is where the thing
   *  *was* -- by the time anyone reads the feed and clicks, flying there lands on empty water.
   *  The ids it rests on are already in `evidence` (the "Based on" buttons are built from them),
   *  so prefer the live one: fly to where it is now, then follow it rather than stopping. */
  private subject(s: Sel): Track | null {
    if (s.t !== 'obs') return null;
    const o = this.live.obs.get(s.id) ?? this.clock.pastObs.find((x) => x.id === s.id);
    for (const id of o?.evidence ?? []) { const t = this.fleet.tracks.get(id); if (t && MOVING.has((this.live.entities.get(id)?.kind ?? 'other') as any)) return t; }
    return null;
  }
  follow() { if (this.sel?.t !== 'entity') return; this.followEntity(this.sel.id); }
  private followEntity(id: string) { this.en.rig.startFollow(() => this.fleet.pos(id)); if (this.en.rig.goal.dist > 5200) this.en.rig.goal.dist = 1900; this.refreshPanel(true); }
  tick(now: number) { if (now - this.panelT > 900) { this.panelT = now; this.refreshPanel(false); this.renderRecon(); if (this.open === 'parade') this.renderParade(); } if (this.ambient && now > this.cineHold && now > this.cineNext) this.cinematic(now); }
  private row(k: string, v: any) { return v == null || v === '' ? null : h('div', { class: 'row' }, h('dt', {}, k), h('dd', {}, v)); }
  /** A stop id means nothing to a reader; the trip's own stop list names it. */
  private stopName(rt: { stops: { id: string; name: string }[] } | null, id: string) { return rt?.stops.find((s) => s.id === id)?.name ?? id; }
  /**
   * How late this bus is, and whether that is a measurement or TransLink's own forecast.
   * The colour band is the one a rider feels: five minutes behind is where a frequent service
   * starts to be noticed, two minutes early is a bus that may have left without you.
   */
  private lateness(p: any) {
    if (p.canceled) return h('div', { class: 'row' }, h('dt', {}, 'Schedule'), h('dd', {}, h('b', { class: 'late l-cancel' }, 'Trip cancelled')));
    if (typeof p.delay !== 'number') return null;
    const s = p.delay as number, m = Math.round(Math.abs(s) / 60);
    const cls = s > 600 ? 'l-bad' : s > 300 ? 'l-late' : s < -120 ? 'l-early' : 'l-ok';
    const text = Math.abs(s) < 60 ? 'on time' : s > 0 ? `${m} min behind` : `${m} min ahead`;
    const how = p.delayBasis === 'observed' ? 'measured at the last stop it called at' : 'TransLink’s prediction for the stop ahead';
    return h('div', { class: 'row' }, h('dt', {}, 'Schedule'), h('dd', {}, h('b', { class: 'late ' + cls, title: how }, text), h('em', { class: 'prov-tag' }, p.delayBasis === 'observed' ? ' observed' : ' estimated')));
  }
  private bunch(p: any) {
    if (!p.bunching) return null;
    const gap = typeof p.headway === 'number' ? `${Math.round(p.headway / 60)} min apart, timetable ${Math.round((p.headwayScheduled ?? 0) / 60)}` : '';
    return h('div', { class: 'row' }, h('dt', {}, 'Bunching'),
      h('dd', {}, h('b', { class: 'late ' + (p.bunching === 'now' ? 'l-bad' : 'l-late') }, p.bunching === 'now' ? 'Bunched now' : 'Likely within 15 min'),
        gap ? h('em', { class: 'prov-tag' }, ' ' + gap) : null));
  }
  private refreshPanel(force: boolean) {
    const s = this.sel; if (!s) return; let body: (Node | null)[] = []; if (s.t === 'entity') { const e = this.live.entities.get(s.id) ?? this.fleet.tracks.get(s.id)?.e; if (!e) { this.panel.replaceChildren(this.xbtn(), h('p', { class: 'gone' }, 'No longer reporting.')); return; } body = this.entity(e); } else if (s.t === 'event') { const e = this.live.events.get(s.id); if (!e) { this.select(null); return; } body = this.event(e); } else if (s.t === 'obs') { const o = this.live.obs.get(s.id) ?? this.clock.pastObs.find((x) => x.id === s.id); if (!o) { this.select(null); return; } body = this.obs(o); } else body = this.place(s);
    const keep = this.panel.querySelector('.async'); const key = body.map((b) => b?.textContent ?? '').join('¦') + (this.en.rig.follow ? 1 : 0); if (!force && key === this.lastPanel) return; this.lastPanel = key; this.panel.hidden = false; const y = this.panel.scrollTop; this.panel.replaceChildren(this.xbtn(), ...(body.filter(Boolean) as Node[])); if (keep && !force) this.panel.append(keep); else if (s.t === 'entity' || s.t === 'event' || s.t === 'place' || s.t === 'building') this.extra(s); this.panel.scrollTop = force ? 0 : y;
    if (s.t === 'building') this.opts.offer(s.id, () => this.sel === s);
  }
  private xbtn() { return h('button', { class: 'x', 'aria-label': 'Close', onclick: () => this.select(null) }, svg(I.x, 14)); }
  private prov(source: string, t: number, basis: string) { const now = this.clock.now(), a = now - t, hs = this.live.health.get(source); return h('p', { class: 'prov' + (basis !== 'observed' ? ' soft' : '') }, h('b', {}, BASIS[basis] ?? basis), a > -60e3 && a < 400 * 86400e3 ? ` · ${ago(a)} ago` : '', ` · ${this.srcName(source)}`, hs?.state === 'stale' || hs?.state === 'error' ? h('em', {}, ' · source not responding') : ''); }
  private names = new Map<string, string>(); private srcName(id: string) { return this.names.get(id) ?? id; } setNames(l: SourceRecord[]) { for (const r of l) this.names.set(r.id, r.name); }
  private entity(e: Entity): (Node | null)[] {
    const p = e.props as any, air = e.kind === 'aircraft' || e.kind === 'helicopter', mv = MOVING.has(e.kind), rows: (Node | null)[] = []; let title = e.label, kick = layerOfEntity(e)?.name ?? e.kind; const tr = this.fleet.tracks.get(e.id);
    if (air) { kick = p.typeName ?? p.type ?? (e.kind === 'helicopter' ? 'Helicopter' : 'Aircraft'); rows.push(p.from || p.to ? this.row('Route', [p.from, p.to].filter(Boolean).join(' → ')) : null, this.row('Altitude', p.onGround ? 'On the ground' : e.alt != null ? `${Math.round((e.alt / 0.3048) / 100) * 100} ft${p.vr > 1.5 ? ', climbing' : p.vr < -1.5 ? ', descending' : ''}` : null), this.row('Speed', e.speed ? `${Math.round(e.speed / 0.5144)} kt` : null), this.row('Heading', e.heading != null ? COMP(e.heading) : null), this.row('Callsign', p.callsign !== title ? p.callsign : null)); }
    else if (e.kind === 'vessel') {
      kick = p.operator === 'BC Ferries' ? 'BC Ferries' : p.class ? `${p.class[0].toUpperCase()}${p.class.slice(1)} vessel` : 'Vessel';
      rows.push(p.ferryWhere ? this.row('Usually runs', h('span', {}, String(p.ferryWhere), h('em', { class: 'prov-tag' }, ' assignment, not observed'))) : null,
        this.row('Status', p.status), this.row('Destination', p.dest), this.row('Speed', e.speed != null ? `${(e.speed / 0.5144).toFixed(1)} kt` : null), this.row('Length', p.length ? `${Math.round(p.length)} m` : null));
    }
    else if (mv) {
      kick = ({ subway: 'SkyTrain', lightrail: 'Light rail', commuter: 'West Coast Express', bus: 'Bus', silverline: 'Bus rapid transit', ferry: 'SeaBus', shuttle: 'Shuttle', amtrak: 'Intercity rail' } as any)[e.kind]; title = e.label;
      const rt = this.hooks.route.trip && this.hooks.route.trip === String(p.trip ?? '') ? this.hooks.route.shape : null;
      rows.push(this.row('Toward', p.to ?? rt?.headsign), this.row(STAT[p.status] ?? 'Stop', p.stop ? this.stopName(rt, String(p.stop)) : null), this.row('Crowding', OCC[p.occupancy]), this.row('Car', p.vehicle), this.row('Train', p.train), this.row('Speed', e.speed ? `${Math.round(e.speed * 3.6)} km/h` : null), tr?.u === 1 ? this.row('Position', 'Underground') : null, this.lateness(p), this.bunch(p), rt ? this.row('Route shown', `${rt.stops.length} stops · variant ${rt.shape}`) : null);
    }
    // a dock has capacity and a name; a loose scooter has neither, only what is left in its battery
    else if (e.kind === 'bikeshare') {
      const docked = p.capacity != null || p.docks != null; kick = String(p.operator ?? (docked ? 'Bike share' : 'Scooter'));
      rows.push(...(docked
        ? [this.row('Bikes', `${p.bikes ?? 0}${p.ebikes ? `, ${p.ebikes} electric` : ''}`), this.row('Open docks', p.docks), this.row('Status', p.status)]
        : [this.row('Range left', p.rangeKm != null ? `${p.rangeKm} km` : null), this.row('Status', p.status)]));
    }
    else if (e.kind === 'station') { kick = 'Station'; rows.push(h('div', { class: 'lines' }, ...(p.names ?? p.lines ?? []).map((n: string, i: number) => h('span', { style: `--c:${/^#[0-9a-f]{3,8}$/i.test(p.colors?.[i] ?? '') ? p.colors[i] : '#777'}` }, n))), this.row('Accessible', p.accessible == null ? null : p.accessible ? 'Yes' : 'No')); }
    else { for (const r of (p.readings ?? []).slice(0, 10)) rows.push(this.row(r.name, `${r.value}${r.unit ? ' ' + r.unit : ''}`)); for (const [k, v] of Object.entries(p)) if (!['readings', 'color', 'image', 'url', 'layer', 'venue', 'colors', 'lines', 'names', 'modes', 'stopId', 'path', 'attribution', 'lat', 'lon'].includes(k) && (typeof v === 'string' || typeof v === 'number') && rows.length < 10) rows.push(this.row(k.replace(/([A-Z])/g, ' $1').replace(/^./, (c) => c.toUpperCase()), String(v))); if (e.kind === 'venue') kick = 'Venue'; }
    const img = safeUrl(p.image), url = safeUrl(p.url);
    return [h('p', { class: 'kick' }, kick), h('h2', {}, title), img ? h('figure', {}, h('img', { src: '/api/img?u=' + encodeURIComponent(img) + '&t=' + Math.floor(Date.now() / 60000), alt: e.label, loading: 'lazy' }), p.attribution ? h('figcaption', {}, p.attribution) : null) : null, h('dl', {}, ...rows.filter(Boolean) as Node[]), mv ? h('div', { class: 'acts' }, this.en.rig.follow ? h('button', { onclick: () => { this.en.rig.follow = null; this.refreshPanel(true); } }, 'Stop following') : h('button', { class: 'pri', onclick: () => this.follow() }, 'Follow'), url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, 'More') : null) : h('div', { class: 'acts' }, h('button', { onclick: () => this.fly(e.lon, e.lat) }, 'Go there'), url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, 'More') : null), this.prov(e.source, e.t, e.basis), air ? h('p', { class: 'note' }, 'Altitude is compressed in the scene above 800 ft. Routes are community schedules and can be wrong.') : null];
  }
  private event(e: CityEvent): (Node | null)[] {
    const p = e.props as any, now = this.clock.now(), url = safeUrl(e.url), when = e.start ? (p.allDay ? fDay(e.start) : fWhen(e.start, now)) + (e.end && e.end > e.start + 60e3 && e.end - e.start < 40 * 86400e3 && !p.allDay ? ` – ${dayKey(e.end) === dayKey(e.start) ? fTime(e.end) : fWhen(e.end, now)}` : '') : null; const skip = ['venue', 'path', 'polygon', 'state', 'color', 'layer', 'home', 'away', 'score', 'allDay', 'league', 'period', 'url', 'image', 'approx']; const kick = e.kind === '311' ? '311 request' : (e.kind[0].toUpperCase() + e.kind.slice(1)).replace(/-/g, ' ');
    return [h('p', { class: 'kick' }, p.league ?? kick, this.world.isLive(e, now) ? h('b', { class: 'live' }, 'now') : null), h('h2', {}, e.title), p.home && p.away && p.score ? h('p', { class: 'score' }, String(p.score), p.period ? h('em', {}, String(p.period)) : null) : null, e.detail ? h('p', { class: 'detail' }, e.detail) : null, h('dl', {}, ...([this.row('When', when), this.row('Where', e.place), ...Object.entries(p).filter(([k, v]) => !skip.includes(k) && (typeof v === 'string' || typeof v === 'number')).slice(0, 5).map(([k, v]) => this.row(k.replace(/([A-Z])/g, ' $1').replace(/^./, (c) => c.toUpperCase()), String(v))), p.approx ? this.row('Location', 'Approximate by design') : null].filter(Boolean) as Node[])), h('div', { class: 'acts' }, this.where({ t: 'event', id: e.id }) ? h('button', { onclick: () => this.select({ t: 'event', id: e.id }, true) }, 'Go there') : null, url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, 'Source') : null), this.prov(e.source, e.t, e.basis), e.kind === 'crime-report' || e.kind === 'fire-report' || e.kind === 'crash' ? h('p', { class: 'note' }, 'A published record of the past, delayed and generalized. It is not an active emergency.') : null];
  }
  private obs(o: Observation): (Node | null)[] { const C = { observed: 'Observed fact', correlation: 'Correlation: these happened together. One may not have caused the other', inferred: 'Inferred explanation: a plausible guess, not a reported fact' } as const; const ev = o.evidence.map((id) => this.live.events.get(id) ?? this.live.entities.get(id)).filter(Boolean) as (CityEvent | Entity)[]; return [h('p', { class: 'kick' }, 'City activity'), h('h2', { class: 'obs' }, o.text), h('p', { class: 'cert ' + o.certainty }, C[o.certainty]), ev.length ? h('div', { class: 'ev' }, h('h3', {}, 'Based on'), ...ev.slice(0, 8).map((e) => h('button', { onclick: () => this.select('title' in e ? { t: 'event', id: e.id } : { t: 'entity', id: e.id }, true) }, 'title' in e ? e.title : e.label))) : null, h('p', { class: 'prov' }, `${fWhen(o.t, this.clock.now())} · ${o.sources.map((s) => this.srcName(s)).join(', ')}`)]; }
  private place(s: Extract<Sel, { t: 'building' | 'place' }>): (Node | null)[] { const b = s.t === 'building'; return [h('p', { class: 'kick' }, b ? (this.hoodAt(s.x, s.z) ?? 'Building') : s.kind), h('h2', {}, s.name || 'Building'), b ? h('dl', {}, ...([this.row('Height', `${Math.round(s.top - s.base)} m`), this.row('Ground', `${Math.round(s.base)} m above sea level`)].filter(Boolean) as Node[])) : null, b ? h('p', { class: 'prov soft' }, 'Footprint: Overture and OpenStreetMap. Height measured from City of Vancouver LiDAR 2022; may predate recent construction') : null]; }
  private async extra(s: Sel) {
    const p = this.where(s); if (!p || s.t === 'obs') return; const box = h('div', { class: 'async' }); this.panel.append(box); const e = s.t === 'entity' ? this.live.entities.get(s.id) : null;
    if (e?.kind === 'station' && e.props.stopId) { const draw = async () => { if (!box.isConnected) return; try { const r = await fetch('/api/predictions?stop=' + encodeURIComponent(String(e.props.stopId))); if (r.ok) { const l = (await r.json()) as any[]; box.replaceChildren(h('h3', {}, 'Departures'), ...(l.length ? l.slice(0, 9).map((x) => h('div', { class: 'dep' }, h('i', { style: `--c:${/^#[0-9a-f]{3,8}$/i.test(x.color ?? '') ? x.color : '#888'}` }), h('span', {}, x.headsign ?? x.route), h('b', { class: x.basis === 'scheduled' ? 'sch' : '', title: x.basis === 'scheduled' ? 'Timetable only' : 'Predicted' }, x.status ? h('em', {}, x.status) : null, x.minutes == null ? '' : x.minutes <= 0 ? 'now' : x.minutes < 60 ? `${x.minutes} min` : fTime(x.t ?? Date.now() + x.minutes * 60000)))) : [h('p', { class: 'quiet' }, 'No departures predicted.')])); } } catch { /* shown on next refresh */ } setTimeout(draw, 30000); }; void draw(); return; }
    // a selected ferry gets her route's timetable: the only thing about her that is publishable
    // and not observable. Which sailing she is actually working is nowhere in any feed we read.
    if (e?.props.ferryRoute) {
      const r = this.hooks.route.ferry, now = this.clock.now();
      if (r && r.route === String(e.props.ferryRoute)) {
        box.append(h('h3', {}, 'Next sailings'), ...(r.sailings.length ? r.sailings.slice(0, 5).map((s) => h('div', { class: 'dep' }, h('i', { style: '--c:#4aa0bd' }), h('span', {}, `${s.from.replace(/ \(.*\)/, '')} → ${s.to.replace(/ \(.*\)/, '')}`), h('b', { class: 'sch', title: 'Published timetable, not a confirmed departure' }, s.minutes < 60 ? `${s.minutes} min` : fTime(s.depart)))) : [h('p', { class: 'quiet' }, 'No further sailings today.')]),
          h('p', { class: 'note' }, `Timetable only, from the GTFS feed BC Ferries publishes through ${(r.feed.publisher || 'Trillium').replace(/[.,]\s*(Inc|Ltd|LLC)\.?$/i, '')}. The route drawn is where this ship usually runs, not a sailing she has been observed on. Live capacity and sailing status are not shown; the data sources panel says why.`),
          ...(safeUrl(r.url) ? [h('div', { class: 'acts' }, h('a', { href: safeUrl(r.url)!, target: '_blank', rel: 'noopener noreferrer' }, 'Schedule at BC Ferries'))] : []));
      }
      return;
    }
    if (e && MOVING.has(e.kind)) return; const vk = e?.kind === 'venue' ? String(e.props.venue) : null, now = this.clock.now(), evs = [...this.live.events.values()].filter((x) => (vk ? x.props.venue === vk : false)).sort((a, b) => (a.start ?? a.t) - (b.start ?? b.t)).slice(0, 8); if (evs.length) box.append(h('h3', {}, 'On here'), ...evs.map((x) => h('button', { class: 'near', onclick: () => this.select({ t: 'event', id: x.id }) }, h('span', {}, x.title), h('em', {}, x.start ? (x.props.allDay ? fDay(x.start) : fWhen(x.start, now)) : ''))));
    if (!vk && this.clock.isLive) { try { const r = await (await fetch(`/api/near?lat=${toLat(p[1]).toFixed(5)}&lon=${toLon(p[0]).toFixed(5)}&r=320`)).json(), self = 'id' in s ? s.id : ''; const l = [...r.entities.filter((x: Entity) => !MOVING.has(x.kind) && x.id !== self && ['station', 'venue', 'camera', 'gauge', 'bikeshare', 'art'].includes(x.kind)).slice(0, 4), ...r.events.filter((x: CityEvent) => x.id !== self && !['311', 'permit', 'construction', 'crash'].includes(x.kind) && (!x.end || x.end > now)).slice(0, 5)]; if (l.length && box.isConnected) box.append(h('h3', {}, 'Nearby'), ...l.map((x: any) => h('button', { class: 'near', onclick: () => this.select({ t: x.title ? 'event' : 'entity', id: x.id }, true) }, h('span', {}, x.title ?? x.label), h('em', {}, `${x.d} m`)))); } catch { /* optional */ } }
  }
  fly(lon: number, lat: number, dist = 1500) { this.en.rig.flyTo({ x: toX(lon), z: toZ(lat), dist: Math.min(this.en.rig.goal.dist, dist) }); }
  // ------------------------------------------------------------ drawers
  toggle(id: string) { if (this.open === id) this.close(); else { this.close(); this.open = id; this.drawer.hidden = false; this.drawer.className = 'drawer d-' + id; document.getElementById('b-' + id)?.classList.add('on'); ({ search: () => this.renderSearch(), layers: () => this.renderLayers(), places: () => this.renderPlaces(), time: () => this.renderTime(), journey: () => this.renderJourney(), disruption: () => this.renderDisruption(), sources: () => void this.renderSources(), parade: () => this.renderParade(), settings: () => this.renderSettings(), about: () => this.renderAbout() } as any)[id]?.(); } }
  close() { this.open = ''; this.drawer.hidden = true; this.drawer.replaceChildren(); document.querySelectorAll('.ib.on').forEach((b) => b.classList.remove('on')); (document.activeElement as HTMLElement)?.blur?.(); }
  private renderLayers() { const gs = [...new Set(LAYERS.map((l) => l.group))]; const cnt = new Map<string, number>(); for (const e of this.live.entities.values()) { const l = layerOfEntity(e); if (l) cnt.set(l.id, (cnt.get(l.id) ?? 0) + 1); } for (const e of this.live.events.values()) { const l = layerOfEvent(e); if (l) cnt.set(l.id, (cnt.get(l.id) ?? 0) + 1); }
    this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'Layers'), this.solo
        ? h('button', { class: 'on', onclick: () => this.setSolo(null) }, 'Show all')
        : h('button', { onclick: () => { const any = LAYERS.some((l) => l.on); for (const l of LAYERS) l.on = !any; this.layerChange(); this.renderLayers(); } }, LAYERS.some((l) => l.on) ? 'Clear' : 'All')), ...gs.map((g) => h('fieldset', {}, h('legend', {}, g), ...LAYERS.filter((l) => l.group === g).map((l) => { const c = cnt.get(l.id) ?? 0, dis = !c && !['traffic', 'radar', 'crowd'].includes(l.id); return h('label', { class: 'ly' + (dis ? ' none' : '') }, h('input', { type: 'checkbox', checked: l.on, onchange: (e: Event) => { l.on = (e.target as HTMLInputElement).checked; this.layerChange(); } }), svg(iconPath(l.icon), 17), h('span', {}, l.name, l.note ? h('em', {}, l.note) : null), h('b', {}, c ? c.toLocaleString() : ''), h('button', { class: 'solo' + (this.solo === l.id ? ' on' : ''), title: this.solo === l.id ? 'Show all layers' : `Show only ${l.name}`, 'aria-label': this.solo === l.id ? 'Show all layers' : `Show only ${l.name}`, onclick: (e: Event) => { e.preventDefault(); e.stopPropagation(); this.setSolo(this.solo === l.id ? null : l.id); } }, this.solo === l.id ? 'all' : 'solo')); }))), h('fieldset', {}, h('legend', {}, 'View'), this.sw('Underground', !!this.fleet.xray, (v) => this.underground(v)), this.sw('Names', this.labelsOn(), (v) => this.setLabels(v)), this.sw('Trails', this.fleet.trails, (v) => (this.fleet.trails = v)), this.sw('Plain model', !!get('plain', false), (v) => { put('plain', v); this.hooks.plain(v); }))); }
  labelsOn: () => boolean = () => true; setLabels: (v: boolean) => void = () => {}; private layerChange(save = true) { if (save) saveLayers(); this.world.invalidate(); this.hooks.radar(); this.renderFeed(); }
  private sw(name: string, v: boolean, fn: (v: boolean) => void) { return h('label', { class: 'ly' }, h('input', { type: 'checkbox', checked: v, onchange: (e: Event) => fn((e.target as HTMLInputElement).checked) }), h('i'), h('span', {}, name), h('b')); }
  private renderSearch() {
    const inp = h('input', { type: 'search', placeholder: 'A place, route, flight, vessel or event', 'aria-label': 'Search', autocomplete: 'off', spellcheck: false }), out = h('ul', { class: 'res' }); let first: (() => void) | null = null; const run = () => {
      const q = inp.value.trim().toLowerCase(), hits: { n: string; s: string; w: number; f: () => void }[] = []; if (q.length < 1) { out.replaceChildren(h('li', { class: 'hint' }, 'Try “Stanley Park”, “Expo Line”, “ACA”, “Route 99” or “tide”.')); first = null; return; } const sc = (s: string) => { const t = s.toLowerCase(); return t === q ? 5 : t.startsWith(q) ? 3 : t.includes(' ' + q) ? 2 : t.includes(q) ? 1 : 0; };
      for (const e of this.live.entities.values()) { const p = e.props as any, mv = MOVING.has(e.kind), nm = mv && e.kind !== 'aircraft' && e.kind !== 'vessel' ? `${['Red', 'Orange', 'Blue'].includes(p.route) ? p.route + ' Line' : /^Green/.test(p.route ?? '') ? 'Green Line ' + p.route.slice(-1) : e.label}${p.to ? ' to ' + p.to : ''}` : e.label, w = Math.max(sc(nm), sc(String(p.callsign ?? '')), sc(String(p.typeName ?? '')) * 0.7, e.kind === 'station' ? sc(e.label) * 1.3 : 0, e.kind === 'venue' ? sc(e.label) * 1.5 : 0); if (w > 0) hits.push({ n: nm, s: p.typeName ?? (mv ? (p.stop ? `near ${p.stop}` : e.kind) : (layerOfEntity(e)?.name ?? e.kind)), w: w * (mv ? 0.95 : 1), f: () => this.select({ t: 'entity', id: e.id }, true) }); }
      for (const e of this.live.events.values()) { const w = Math.max(sc(e.title), sc(e.place ?? '') * 0.6); if (w > 0) hits.push({ n: e.title, s: [e.place, e.start ? fWhen(e.start) : ''].filter(Boolean).join(' · '), w: w * 0.85, f: () => this.select({ t: 'event', id: e.id }, true) }); }
      for (const p of this.poi) { const w = sc(p.n); if (w > 0) hits.push({ n: p.n, s: p.k, w: w * (1 + p.w * 0.4), f: () => { this.select({ t: 'place', name: p.n, kind: p.k, x: p.x, z: p.z }, true); } }); } for (const s of this.streets) { const w = sc(s[0]); if (w > 0) hits.push({ n: s[0], s: this.hoodAt(s[1], s[2]) ?? 'Street', w: w * 0.8, f: () => { this.select({ t: 'place', name: s[0], kind: 'Street', x: s[1], z: s[2] }, true); } }); } for (const d of this.hoods) { const w = sc(d.n); if (w > 0) hits.push({ n: d.n, s: 'Neighborhood', w: w * 1.8, f: () => this.explore(d.n) }); }
      const seen = new Map<string, number>(); hits.sort((a, b) => b.w - a.w); const l = hits.filter((x) => { const k = x.n + x.s, n = seen.get(x.n) ?? 0; seen.set(x.n, n + 1); return n < 2 && !seen.has('#' + k) && seen.set('#' + k, 1); }).slice(0, 14); first = l[0]?.f ?? null; out.replaceChildren(...l.map((x) => h('li', {}, h('button', { onclick: () => { this.close(); x.f(); } }, h('span', {}, x.n), h('em', {}, x.s))))); if (!l.length) out.append(h('li', { class: 'hint' }, 'No match.'));
    }; inp.addEventListener('input', run); inp.addEventListener('keydown', (e) => { if (e.key === 'Enter' && first) { const f = first; this.close(); f(); } if (e.key === 'ArrowDown') { e.preventDefault(); out.querySelector('button')?.focus(); } }); this.drawer.replaceChildren(inp, out); run(); inp.focus();
  }
  // ------------------------------------------------------------ places
  private renderPlaces() { const saved: { n: string; p: Pose }[] = get('views', []); const go = (p: Partial<Pose>) => this.en.rig.flyTo(p); this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'Views')), h('div', { class: 'chips' }, ...VIEWS.map(([n, p]) => h('button', { onclick: () => go(p) }, n))), h('div', { class: 'dh' }, h('h2', {}, 'Saved'), h('button', { onclick: () => { const n = this.nearName(); saved.push({ n, p: { ...this.en.rig.goal } }); put('views', saved.slice(-24)); this.renderPlaces(); } }, 'Save this view')), saved.length ? h('ul', { class: 'res' }, ...saved.map((s, i) => h('li', { class: 'sv' }, h('button', { onclick: () => go(s.p) }, h('span', {}, s.n)), h('button', { class: 'del', 'aria-label': 'Remove ' + s.n, onclick: () => { saved.splice(i, 1); put('views', saved); this.renderPlaces(); } }, svg(I.x, 12))))) : h('p', { class: 'quiet' }, 'None yet.'), h('div', { class: 'dh' }, h('h2', {}, 'Neighborhoods'), this.hood ? h('button', { onclick: () => this.explore(null) }, 'Leave ' + this.hood) : null), h('div', { class: 'chips' }, ...this.hoods.map((d) => d.n).sort().map((n) => h('button', { class: this.hood === n ? 'on' : '', onclick: () => this.explore(n) }, n)))); }
  explore(n: string | null) { const d = this.hoods.find((x) => x.n === n); this.hood = d ? d.n : null; this.hooks.drawHood(d ? d.r : null); if (d) { this.en.rig.flyTo({ x: d.x, z: -d.y, dist: Math.min(14000, Math.max(2200, Math.sqrt(d.a) * 2.6)), tilt: 44 }); this.say(d.n); } this.renderFeed(); if (this.open === 'places') this.renderPlaces(); this.feedKey = ''; }
  private poly(r: [number, number][], x: number, n: number) { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) if (r[i][1] > n !== r[j][1] > n && x < ((r[j][0] - r[i][0]) * (n - r[i][1])) / (r[j][1] - r[i][1]) + r[i][0]) c = !c; return c; }
  hoodAt(x: number, z: number) { return this.hoods.find((d) => this.poly(d.r, x, -z))?.n ?? null; } private inHood(lon: number, lat: number) { const d = this.hoods.find((q) => q.n === this.hood); return !!d && this.poly(d.r, toX(lon), -toZ(lat)); }
  /** The best name for a point on the map: a landmark within sight of it, or its neighbourhood. */
  nameAt(x: number, z: number) {
    let best = '', bd = 450;
    for (const q of this.poi) if (q.w) { const d = Math.hypot(q.x - x, q.z - z); if (d < bd) { bd = d; best = q.n; } }
    if (!best) { let sd = 160; for (const [n, sx, sz] of this.streets) { const d = Math.hypot(sx - x, sz - z); if (d < sd) { sd = d; best = n; } } }
    return best || this.hoodAt(x, z) || 'Point on the map';
  }
  private nearName() { const p = this.en.rig.goal; let b = 'View', bd = 1e9; for (const q of this.poi) if (q.w) { const d = Math.hypot(q.x - p.x, q.z - p.z); if (d < bd) { bd = d; b = q.n; } } return this.hoodAt(p.x, p.z) && bd > 500 ? this.hoodAt(p.x, p.z)! : b; }
  // ------------------------------------------------------------ journey
  /**
   * Places by name, from the city's own baked index -- the same POIs, streets and
   * neighbourhoods the search box uses. No third-party geocoder and no request leaving the
   * page, which is the trade: it finds streets, parks, stations and landmarks, and it does not
   * find house numbers, because nothing in the bake carries them.
   */
  findPlace(q: string) {
    // "777 dunsmuir st" has to find Dunsmuir Street. A house number is dropped, because nothing
    // in the bake carries one, and the result says so rather than pretending to have placed it
    // at the door. Street types are expanded both ways so "st", "street" and nothing at all all
    // match, which is how people actually type an address.
    const raw = q.trim().toLowerCase();
    const num = /^(\d+[a-z]?)[\s,-]+(.+)$/.exec(raw);
    const house = num ? num[1] : '';
    let s = (num ? num[2] : raw).replace(/[.,]/g, ' ').replace(/\s+/g, ' ').trim();
    const TYPE: Record<string, string> = { st: 'street', ave: 'avenue', av: 'avenue', rd: 'road', blvd: 'boulevard', dr: 'drive', cres: 'crescent', cr: 'crescent', pl: 'place', hwy: 'highway', ln: 'lane', ct: 'court', sq: 'square', mews: 'mews', way: 'way', tce: 'terrace' };
    // "w georgia" is West Georgia Street; so is "west georgia". Directions lead here.
    const DIR: Record<string, string> = { w: 'west', e: 'east', n: 'north', s: 'south', nw: 'northwest', ne: 'northeast', sw: 'southwest', se: 'southeast' };
    const words = s.split(' ');
    if (words.length > 1 && DIR[words[0]]) { words[0] = DIR[words[0]]; s = words.join(' '); }
    const last = words[words.length - 1];
    if (words.length > 1 && TYPE[last]) { words[words.length - 1] = TYPE[last]; s = words.join(' '); }
    const bare = words.length > 1 && (TYPE[last] || Object.values(TYPE).includes(last)) ? words.slice(0, -1).join(' ') : s;
    if (s.length < 2) return [];
    const sc = (n: string) => {
      const t = n.toLowerCase();
      if (t === s) return 6; if (t.startsWith(s)) return 4;
      if (t === bare || t.startsWith(bare + ' ')) return 3.5;
      return t.includes(' ' + s) ? 2 : t.includes(s) ? 1 : t.includes(bare) ? 0.8 : 0;
    };
    const out: { name: string; kind: string; lat: number; lon: number; w: number }[] = [];
    for (const p of this.poi) { const w = sc(p.n); if (w) out.push({ name: p.n, kind: p.k, lat: toLat(p.z), lon: toLon(p.x), w: w * (1 + p.w * 0.4) }); }
    // a query with a house number in it is an address, so streets outrank the bridge and the
    // park that happen to share the name
    for (const [n, x, z] of this.streets) { const w = sc(n); if (w) out.push({ name: n, kind: this.hoodAt(x, z) ?? 'Street', lat: toLat(z), lon: toLon(x), w: w * (house ? 1.6 : 0.95) }); }
    for (const d of this.hoods) { const w = sc(d.n); if (w) out.push({ name: d.n, kind: 'Neighbourhood', lat: toLat(-d.y), lon: toLon(d.x), w: w * 1.6 }); }
    for (const e of this.live.entities.values()) if (e.kind === 'station' || e.kind === 'venue') { const w = sc(e.label); if (w) out.push({ name: e.label, kind: e.kind === 'station' ? 'Station' : 'Venue', lat: e.lat, lon: e.lon, w: w * 1.8 }); }
    const seen = new Set<string>();
    const hits = out.sort((a, b) => b.w - a.w).filter((x) => !seen.has(x.name) && seen.add(x.name)).slice(0, 8);
    // say what was dropped, on the result rather than in a note nobody reads
    if (house) for (const x of hits) if (x.kind !== 'Station' && x.kind !== 'Venue') x.kind = `${x.kind} \u00b7 no number ${house}; the city data has no addresses`;
    return hits;
  }

  private renderJourney() {
    const j = this.hooks.journey;
    j.find = (q) => this.findPlace(q);
    // once both ends exist, put them on screen: that is the confirmation that the city
    // understood, and it should not wait on the planner answering
    j.onBoth = (a, b) => {
      const ax = toX(a.lon), az = toZ(a.lat), bx = toX(b.lon), bz = toZ(b.lat);
      const d = Math.hypot(bx - ax, bz - az);
      this.en.rig.flyTo({ x: (ax + bx) / 2, z: (az + bz) / 2, dist: Math.min(26000, Math.max(900, d * 1.9)), tilt: 46 }, 1.6);
    };
    j.onChange = () => { if (this.open === 'journey') j.render(this.drawer, (lon, lat) => this.fly(lon, lat), (id) => this.select({ t: 'entity', id }, true)); };
    j.onChange();
  }
  /**
   * A click on the city while the journey panel is waiting for an end. Returns true when it
   * consumed the click, so selecting a bus and choosing a destination never happen at once.
   */
  mapClick(x: number, z: number): boolean {
    const j = this.hooks.journey;
    if (!j.picking) return false;
    j.setPoint(j.picking, x, z, this.nameAt(x, z));
    if (this.open !== 'journey') this.toggle('journey');
    return true;
  }
  // ------------------------------------------------------------ disruption
  private renderDisruption() {
    const d = this.hooks.disruption;
    d.onChange = () => { if (this.open === 'disruption') d.render(this.drawer, (x, z) => this.en.rig.flyTo({ x, z, dist: 3600, tilt: 38 })); };
    d.onChange();
    if (!d.closures.length) void d.load();
  }
  // ------------------------------------------------------------ time
  private renderTime() { const c = this.clock, hr = c.lightHour(); this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'Light'), h('button', { class: c.lightOffset == null ? 'on' : '', onclick: () => { c.setLight(null); this.renderTime(); } }, 'Real time')), h('input', { type: 'range', min: 0, max: 24, step: 0.05, value: String(hr), 'aria-label': 'Time of day for lighting', oninput: (e: Event) => { c.setLight(+(e.target as HTMLInputElement).value); (this.drawer.querySelector('.lt') as HTMLElement).textContent = 'Preview: lighting only. Vehicles and events stay live.'; } }), h('p', { class: 'quiet lt' }, c.lightOffset == null ? 'Following the real sun over Vancouver.' : 'Preview: lighting only. Vehicles and events stay live.'), h('div', { class: 'dh' }, h('h2', {}, 'Season & weather preview')), h('div', { class: 'chips' }, ...([['Actual', null], ['Spring', 'spring'], ['Summer', 'summer'], ['Autumn', 'autumn'], ['Snow', 'snow'], ['Rain', 'rain'], ['Fog', 'fog']] as const).map(([n, k]) => h('button', { class: c.preview === k ? 'on' : '', onclick: () => { c.preview = k; c.fire(); this.renderTime(); } }, n))), h('div', { class: 'dh' }, h('h2', {}, 'Playback')), c.range.frames ? h('p', { class: 'quiet' }, `Recorded since ${fWhen(c.range.from)}.`) : h('p', { class: 'quiet' }, 'History is recording; check back in a few minutes.'), h('div', { class: 'chips' }, ...([['Live', 0], ['30 min ago', 30], ['2 h ago', 120], ['12 h ago', 720], ['Start', -1]] as const).filter(([, m]) => m <= 0 || Date.now() - m * 60e3 > c.range.from - 5 * 60e3).map(([n, m]) => h('button', { class: (m === 0) === c.isLive && m === 0 ? 'on' : '', disabled: !c.range.frames && m !== 0, onclick: () => (m === 0 ? c.goLive() : c.seek(m < 0 ? c.range.from : Date.now() - m * 60e3)) }, n))),
      // Not in the row above, because it is not a point in the recording: it is a day with a
      // model over it, and the crowd shows whether or not a bus was logged that minute.
      h('div', { class: 'dh' }, h('h2', {}, 'That afternoon')),
      h('div', { class: 'chips' }, h('button', { class: this.hooks.crowd.covers(c.now()) ? 'on' : '', onclick: () => this.seekParade() }, 'MLS Cup parade, 19 Dec'), h('button', { onclick: () => this.toggle('parade') }, 'What it is')),
      h('p', { class: 'quiet' }, 'The crowd is a reconstruction. The buses, trains and ships in those minutes are the real recorded positions, where the recording reaches them.')); void c.refreshRange(); }
  private renderBar() { const c = this.clock; this.bar.hidden = c.isLive && !c.preview && c.lightOffset == null; if (this.bar.hidden) return; if (c.isLive) { this.bar.className = 'tbar mini'; this.bar.replaceChildren(h('span', {}, 'Previewing ' + [c.preview, c.lightOffset != null ? 'light at ' + fTime(c.lightTime()) : ''].filter(Boolean).join(', ')), h('button', { onclick: () => { c.preview = null; c.setLight(null); c.fire(); } }, 'Back to now')); return; }
    const w = c.window, mode = w ? 'ev' : 'pb';
    if (this.bar.dataset.m !== mode || !this.bar.querySelector('input')) {
      this.bar.dataset.m = mode; this.bar.className = 'tbar';
      const rng = h('input', { type: 'range', step: '1000', 'aria-label': 'Playback position', oninput: (e: Event) => c.seek(+(e.target as HTMLInputElement).value, true) });
      this.bar.replaceChildren(h('button', { class: 'pp', 'aria-label': 'Play or pause', onclick: () => { c.paused = !c.paused; c.fire(); } }), rng, h('span', { class: 'pt' }), ...[1, 10, 60].map((s) => h('button', { class: 'sp', 'data-s': String(s), onclick: () => { c.speed = s; c.fire(); } }, s + '×')), h('button', { class: 'pri', onclick: () => c.goLive() }, 'Live'));
      if (w) this.bar.insertBefore(h('canvas', { class: 'evtl', width: 900, height: 38, 'aria-label': 'Which minutes are measured, and how late the buses were' }) as HTMLCanvasElement, this.bar.querySelector('.pt'));
    }
    const q = (s: string) => this.bar.querySelector(s) as any;
    q('.pp').replaceChildren(svg(c.paused ? I.play : I.pause, 16));
    const lo = w ? w.from : c.range.from, hi = w ? w.to : c.range.to;
    q('input').min = String(lo); q('input').max = String(hi); q('input').value = String(c.now());
    // the zone beside the time, every time: the hour here has been wrong twice and both times
    // it was because nobody had to say which clock they meant
    q('.pt').textContent = `${fWhen(c.now(), w ? w.from : Date.now())} ${zone(c.now())}`;
    this.bar.querySelectorAll('.sp').forEach((b) => b.classList.toggle('on', (b as HTMLElement).dataset.s === String(c.speed)));
    if (w) this.drawEventTimeline(q('.evtl'), lo, hi, c.now());
  }
  /**
   * The strip under the slider, which says which minutes are measured and which are a model.
   * Four hours of reconstruction with four minutes of film in the middle of it should not look
   * like one even stretch of knowledge, and a legend is easy to not read; this is in the way.
   */
  private drawEventTimeline(cv: HTMLCanvasElement | null, lo: number, hi: number, now: number) {
    const c = this.hooks.crowd, m = c.model; if (!cv || !m) return;
    const g = cv.getContext('2d'); if (!g) return;
    const W = cv.width, H = cv.height, X = (t: number) => ((t - lo) / Math.max(1, hi - lo)) * W;
    g.clearRect(0, 0, W, H);
    // modelled: a hatch, so it reads as "worked out" rather than as a solid fact
    g.fillStyle = 'rgba(242,238,229,.10)'; g.fillRect(0, 7, W, 6);
    g.strokeStyle = 'rgba(242,238,229,.16)'; g.lineWidth = 1;
    for (let x = -H; x < W; x += 6) { g.beginPath(); g.moveTo(x, 13); g.lineTo(x + 6, 7); g.stroke(); }
    // measured: solid, and wide enough to see, with its own tick marks either end
    const minute = (s: string) => lo + ((+s.slice(0, 2) * 60 + +s.slice(3, 5)) - (+m.from.slice(0, 2) * 60 + +m.from.slice(3, 5))) * 60e3;
    const a = X(minute(m.measured[0])), b = Math.max(X(minute(m.measured[1])), a + 2.5);
    g.fillStyle = '#9fdcae'; g.fillRect(a, 5, b - a, 10);
    g.fillStyle = 'rgba(242,238,229,.46)'; g.font = '9px system-ui';
    g.fillText('modelled', 4, 5); g.textAlign = 'right'; g.fillText('modelled', W - 4, 5); g.textAlign = 'left';
    g.fillStyle = '#9fdcae'; g.fillText('filmed', Math.min(W - 40, b + 4), 5);
    // Underneath, the thing that was actually measured: how many seconds later than the rest of
    // the city the buses on this corridor were, hour by hour. The crowd above it is a model; this
    // is a recording, and drawing them on one axis is the point of the whole exercise.
    const co = this.corridor;
    if (co && co.length) {
      const top = 20, hgt = 16;
      const peak = Math.max(60, ...co.map((x) => Math.abs(x.excess ?? 0)));
      g.fillStyle = 'rgba(242,238,229,.07)'; g.fillRect(0, top, W, hgt);
      for (const x of co) {
        if (x.excess == null) continue;
        const t = lo + (x.hour * 60 - (+m.from.slice(0, 2) * 60 + +m.from.slice(3, 5))) * 60e3;
        const a = X(t), b = X(t + 3600e3);
        const k = Math.min(1, Math.abs(x.excess) / peak), tall = Math.max(1, k * (hgt - 2));
        // late is warm and grows down from the top of the strip; early is cool and grows up
        g.fillStyle = x.excess >= 0 ? `rgba(224,140,74,${0.35 + 0.5 * k})` : 'rgba(110,170,200,.5)';
        g.fillRect(a + 0.5, x.excess >= 0 ? top + 1 : top + hgt - 1 - tall, Math.max(1.5, b - a - 1), tall);
      }
      g.fillStyle = 'rgba(242,238,229,.42)'; g.font = '9px system-ui';
      g.fillText('buses, seconds late vs the city', 4, top + hgt - 4);
    }
    // and where the clock is
    g.fillStyle = '#fff'; g.fillRect(Math.max(0, X(now) - 1), 0, 2, H);
  }

  // ------------------------------------------------------------ sources
  private srcQ = '';
  private async renderSources() {
    this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'Data sources'))); let l: (SourceRecord & { health: SourceHealth | null; lastSuccess: number | null; reliability: number | null })[]; try { l = await (await fetch('/api/sources')).json(); } catch { this.drawer.append(h('p', { class: 'quiet' }, 'The source registry could not be loaded.')); return; } if (this.open !== 'sources') return; const now = Date.now(), st = (r: (typeof l)[0]) => r.health?.state ?? (r.status === 'baked' ? 'baked' : 'none'), ord: Record<string, number> = { error: 0, stale: 1, starting: 2, ok: 3, dormant: 4, baked: 5, none: 6 }; l.sort((a, b) => ord[st(a)] - ord[st(b)] || a.name.localeCompare(b.name)); const c = (f: (r: (typeof l)[0]) => boolean) => l.filter(f).length;
    const list = h('div', { class: 'src' }), draw = () => list.replaceChildren(...l.filter((r) => !this.srcQ || `${r.name} ${r.provider} ${r.category} ${r.status} ${r.class}`.toLowerCase().includes(this.srcQ)).slice(0, 400).map((r) => h('details', { class: 's-' + st(r) }, h('summary', {}, h('i'), h('span', {}, r.name), h('em', {}, r.health?.lastSuccess ? ago(now - r.health.lastSuccess) : st(r) === 'dormant' ? 'needs key' : r.status === 'integrated' ? '–' : r.status)), h('dl', {}, ...([this.row('Provider', r.provider), this.row('Class', r.class), this.row('Status', r.health?.error ? `${st(r)}: ${r.health.error}` : st(r) === 'none' ? r.status : st(r)), this.row('Newest data', r.health?.newestObservation ? `${ago(now - r.health.newestObservation)} old` : null), this.row('Response', r.health?.latencyMs ? `${r.health.latencyMs} ms` : r.observedLatency), this.row('Reliability', r.reliability != null ? `${(r.reliability * 100).toFixed(0)}% of polls` : null), this.row('Updates', r.updateFrequency), this.row('Access', [r.auth, r.pricing].filter(Boolean).join('; ')), this.row('Limits', r.rateLimit), this.row('License', r.license), this.row('Tested', r.tested ? `${r.tested.at}: ${r.tested.result}` : null), this.row('Caveats', r.limitations), this.row('To activate', r.activation)].filter(Boolean) as Node[])), safeUrl(r.docs) ? h('a', { href: safeUrl(r.docs), target: '_blank', rel: 'noopener noreferrer' }, 'Documentation') : null)));
    this.drawer.append(h('p', { class: 'quiet' }, `${c((r) => st(r) === 'ok')} live, ${c((r) => st(r) === 'stale' || st(r) === 'error')} failing, ${c((r) => st(r) === 'dormant')} waiting for a key, ${c((r) => r.status === 'baked')} baked into the city. ${l.length} investigated in all.`), h('input', { type: 'search', placeholder: 'Filter sources', 'aria-label': 'Filter sources', value: this.srcQ, oninput: (e: Event) => { this.srcQ = (e.target as HTMLInputElement).value.toLowerCase(); draw(); } }), list); draw();
  }
  private renderSettings() { const q = get('quality', 'auto'); this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'Rendering')), h('div', { class: 'chips' }, ...(['auto', 'high', 'medium', 'low', 'mini'] as const).map((k) => h('button', { class: q === k ? 'on' : '', onclick: () => { put('quality', k); this.en.setQuality(k); this.renderSettings(); } }, k === 'mini' ? 'Lightest' : k[0].toUpperCase() + k.slice(1) + (k === 'auto' ? ` (${this.en.tier})` : '')))), this.sw('Miniature focus', this.en.post.dof > 0, (v) => { this.en.post.dof = v ? 1 : 0; put('dof', v); }), this.sw('Notifications', this.notify, async (v) => { if (v && 'Notification' in window && Notification.permission !== 'granted') v = (await Notification.requestPermission()) === 'granted'; this.notify = v; put('notify', v); if (this.open === 'settings') this.renderSettings(); }), h('p', { class: 'quiet diag', title: 'Graphics in use' }, this.en.diag()), h('p', { class: 'quiet' }, 'Notifications cover severe weather, emergency alerts and major disruptions while this tab is open.'), h('div', { class: 'dh' }, h('h2', {}, 'Controls')), h('dl', { class: 'keys' }, ...([['Drag', 'Pan'], ['Right-drag', 'Rotate and tilt'], ['Scroll, pinch', 'Zoom'], ['W A S D', 'Move'], ['Q E, R F', 'Turn, tilt'], ['N', 'Face north'], ['U', 'Underground'], ['M', 'Ambient mode'], ['H', 'Hide interface'], ['/', 'Search']].map(([a, b]) => this.row(a, b)) as Node[]))); }
  private legend() { return h('ul', { class: 'legend' }, ...([['observed', 'Observed', 'reported by a vehicle, sensor or agency'], ['estimated', 'Estimated', 'worked out from observations'], ['scheduled', 'Scheduled', 'published, not confirmed'], ['historical', 'Historical', 'a record of something over'], ['simulated', 'Simulated', 'street cars, lit windows, some street lamps']] as const).map(([c, n, t]) => h('li', { class: 'lg-' + c }, h('i'), h('b', {}, n), h('span', {}, t)))); }
  private renderAbout() { this.drawer.replaceChildren(h('div', { class: 'dh' }, h('h2', {}, 'About')), h('p', {}, 'A live miniature of Vancouver. The trains, buses, ships and planes are real and moving where they were last reported, a few seconds behind. The sun, tide and weather follow the real ones.'), h('div', { class: 'dh' }, h('h2', {}, 'How it knows')), this.legend(), h('p', { class: 'quiet' }, 'Click anything to see its source and age. City form is official and LiDAR survey data; colors, windows and trees are stylized.'), h('div', { class: 'dh' }, h('h2', {}, 'Getting around')), h('p', { class: 'credits' }, matchMedia('(pointer: coarse)').matches ? 'Drag to move, pinch to zoom, twist to turn, drag two fingers up or down to tilt. Tap anything. Double-tap a vehicle to ride along.' : 'Drag to move, right-drag to turn and tilt, scroll to zoom. Click anything. Double-click a vehicle to ride along. Press / to search, U for underground, M for ambient mode.'), h('div', { class: 'dh' }, h('h2', {}, 'Sources')), h('p', { class: 'credits' }, 'City form: © ', this.a('OpenStreetMap contributors', 'https://www.openstreetmap.org/copyright'), ', Overture Maps Foundation, City of Vancouver LiDAR 2022. Transit: TransLink. Aircraft: ', this.a('adsb.fi', 'https://adsb.fi/'), ' and ', this.a('adsb.lol', 'https://adsb.lol/'), ' (ODbL). Weather and water: Fisheries and Oceans Canada, ', this.a('Open-Meteo', 'https://open-meteo.com/'), ' (CC BY 4.0), ', this.a('Iowa Environmental Mesonet', 'https://mesonet.agron.iastate.edu/'), '. Bikes and scooters: Mobi by Rogers and Lime. City: City of Vancouver open data. Science: ', this.a('iNaturalist', 'https://www.inaturalist.org/'), ', CelesTrak, IODA, RIPE NCC. '), h('p', { class: 'credits' }, h('button', { class: 'lk', onclick: () => { this.close(); this.toggle('sources'); } }, 'All sources and their status')), h('div', { class: 'dh' }, h('h2', {}, 'Independent experiment')), h('p', { class: 'credits' }, 'A personal, non-commercial alpha built with AI-assisted development. Not affiliated with or endorsed by TransLink, the City of Vancouver or any data provider. Not for navigation, safety or travel decisions. No accounts, no tracking.'), h('p', { class: 'credits' }, 'The code is open: ', this.a('source on GitHub', 'https://github.com/RealMithrandir/living-boston'), '. Found something wrong? ', this.a('Report it', 'https://github.com/RealMithrandir/living-boston/issues'), '.')); }
  /** One small card, once. */
  welcome() { if (get('met', false) || this.ambient) return; const go = () => { put('met', true); c.remove(); }, c = h('section', { class: 'card', 'aria-label': 'Welcome' }, h('p', {}, 'Every train, bus, ferry and plane here is real and moving now. ' + (matchMedia('(pointer: coarse)').matches ? 'Tap' : 'Click') + ' one to ride along.'), h('p', { class: 'quiet' }, matchMedia('(pointer: coarse)').matches ? 'Drag to move, pinch to zoom, two fingers to turn and tilt.' : 'Drag to move, right-drag to turn and tilt, scroll to zoom.', ' Street cars are simulated.'), h('p', { class: 'acts' }, h('button', { class: 'pri', onclick: go }, 'Explore'), h('button', { onclick: () => { go(); this.toggle('about'); } }, 'About'))); this.root.append(c); setTimeout(() => { if (c.isConnected) { c.classList.add('bye'); setTimeout(go, 900); } }, 26000); }
  private a(t: string, u: string) { return h('a', { href: u, target: '_blank', rel: 'noopener noreferrer' }, t); }
  private pushNotes(a: CityEvent[]) { if (!('Notification' in window) || Notification.permission !== 'granted') return; for (const e of a.filter((x) => x.severity >= 3 || (x.severity === 2 && ['weather-alert', 'emergency-alert', 'transit-alert', 'flood'].includes(x.kind))).slice(0, 3)) { const n = new Notification(e.title, { body: e.detail?.slice(0, 160), tag: e.id }); n.onclick = () => { focus(); this.select({ t: 'event', id: e.id }, true); }; } }
  // ------------------------------------------------------------ ambient
  private cineNext = 0; private cineLast = '';
  setAmbient(on: boolean) { this.ambient = on; document.body.classList.toggle('ambient', on); document.body.classList.remove('idle'); this.close(); if (on) { this.select(null); document.documentElement.requestFullscreen?.().catch(() => {}); this.cineNext = 0; this.cineHold = 0; } else { this.en.rig.drift = 0; this.en.rig.follow = null; if (document.fullscreenElement) void document.exitFullscreen(); this.capt.classList.remove('on'); } }
  private capt = this.root.appendChild(h('p', { class: 'caption' }));
  private caption(s: string) { this.capt.classList.remove('on'); setTimeout(() => { this.capt.textContent = s; if (this.ambient) this.capt.classList.add('on'); }, 700); }
  private cinematic(now: number) {
    const R = Math.random, rig = this.en.rig, opts: [string, number][] = [['view', 3], ['train', 2], ['plane', 2], ['boat', 2], ['obs', 2], ['venue', this.world.activeVenues.size ? 2 : 0]]; let pick = 'view', tot = opts.reduce((s, o) => s + (o[0] === this.cineLast ? 0 : o[1]), 0), r = R() * tot; for (const [n, w] of opts) { if (n === this.cineLast) continue; r -= w; if (r <= 0) { pick = n; break; } } this.cineLast = pick; rig.follow = null; this.cineNext = now + 22000 + R() * 12000; const some = <T>(a: T[]) => a[Math.floor(R() * a.length)];
    const trk = (f: (t: Track) => boolean, dist: number, tilt: number) => { const t = some([...this.fleet.tracks.values()].filter(f)); if (!t) return false; rig.flyTo({ x: t.x, z: t.z, dist, tilt, az: t.hd + (R() < 0.5 ? 35 : -35) }, 5); setTimeout(() => { if (this.ambient && this.cineLast === pick && performance.now() > this.cineHold) { rig.startFollow(() => this.fleet.pos(t.e.id)); rig.drift = 1.2; } }, 5100); const p = t.e.props as any; this.caption(t.kind === 'aircraft' ? `${t.e.label}${p.typeName ? ', ' + p.typeName : ''}${p.from && p.to ? `, ${p.from} to ${p.to}` : ''}` : `${p.route && ['Red', 'Orange', 'Blue'].includes(p.route) ? p.route + ' Line' : t.e.label}${p.to ? ' to ' + p.to : ''}`); return true; };
    if (pick === 'train' && trk((t) => (t.kind === 'subway' || t.kind === 'lightrail' || t.kind === 'commuter') && t.u !== 1 && Math.hypot(t.x, t.z) < 11000, 900 + R() * 900, 28)) return; if (pick === 'plane' && trk((t) => t.kind === 'aircraft' && t.y > 8 && t.y < 900 && Math.hypot(t.x, t.z) < 18000, 1500 + R() * 1200, 22)) return; if (pick === 'boat' && trk((t) => (t.kind === 'ferry' || t.kind === 'vessel') && Math.hypot(t.x, t.z) < 16000, 900 + R() * 700, 24)) return;
    if (pick === 'obs') { const o = some([...this.live.obs.values()].filter((q) => q.lat != null)); if (o) { rig.flyTo({ x: toX(o.lon!), z: toZ(o.lat!), dist: 2400, tilt: 36, az: R() * 360 }, 6); this.caption(o.text); rig.drift = 1; return; } } if (pick === 'venue') { const [k, evs] = some([...this.world.activeVenues]) ?? []; const v = k ? this.world.venues.get(k) : null; if (v && evs) { rig.flyTo({ x: toX(v.lon), z: toZ(v.lat), dist: 1500, tilt: 32, az: R() * 360 }, 6); this.caption(`${evs[0].title}, ${v.label}`); rig.drift = 1.4; return; } }
    const [n, p] = some(VIEWS); rig.flyTo({ ...p, az: p.az! + (R() - 0.5) * 30 }, 7); this.caption(n); setTimeout(() => { if (this.ambient) rig.drift = R() < 0.5 ? 0.9 : -0.9; }, 7200);
  }
}
export const VIEWS: [string, Partial<Pose>][] = [['Downtown', { x: 196, z: -145, dist: 5200, az: 318, tilt: 40 }], ['Whole city', { x: -677, z: 1969, dist: 24000, az: 330, tilt: 42 }], ['Metro Vancouver', { x: 0, z: 0, dist: 82000, az: 0, tilt: 58 }], ['Stanley Park', { x: -1550, z: -2146, dist: 4200, az: 20, tilt: 34 }], ['West End', { x: -968, z: -367, dist: 3000, az: 70, tilt: 34 }], ['Coal Harbour', { x: -167, z: -867, dist: 2600, az: 345, tilt: 30 }], ['Canada Place', { x: 698, z: -678, dist: 1800, az: 300, tilt: 26 }], ['Gastown', { x: 997, z: -145, dist: 1900, az: 20, tilt: 36 }], ['Chinatown', { x: 1433, z: 300, dist: 1900, az: 340, tilt: 36 }], ['Yaletown', { x: -58, z: 912, dist: 2200, az: 40, tilt: 36 }], ['False Creek', { x: 415, z: 1190, dist: 3400, az: 300, tilt: 28 }], ['Granville Island', { x: -968, z: 1301, dist: 1900, az: 350, tilt: 32 }], ['BC Place', { x: 633, z: 656, dist: 1700, az: 330, tilt: 34 }], ['Science World', { x: 1230, z: 1045, dist: 1600, az: 300, tilt: 28 }], ['Prospect Point', { x: -1586, z: -3314, dist: 2400, az: 160, tilt: 22 }], ['Lions Gate Bridge', { x: -1331, z: -3481, dist: 2600, az: 200, tilt: 24 }], ['Kitsilano', { x: -2859, z: 1524, dist: 3600, az: 20, tilt: 34 }], ['UBC', { x: -9116, z: 2458, dist: 5200, az: 300, tilt: 34 }]];
