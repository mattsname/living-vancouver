import { toLat, toLon } from '../../../shared/geo.ts';
import type { Engine } from '../engine/engine.ts';
import type { Live } from '../live/store.ts';
import type { JourneyDoc, JourneyLeg, JourneyLine } from '../live/journey.ts';
import { fTime, h, zone } from './dom.ts';
import { vanParts, vanTime } from '../../../shared/time.ts';

export interface Point { name: string; lat: number; lon: number }

/**
 * The journey drawer: two points, a time, and what the timetable says you can do about it.
 *
 * The answer is a planned journey, the real buses on it where the feeds have them, and a
 * chance of arriving. The chance is only as good as the history behind it, so the panel says
 * which model answered: a flat guess by mode until the recorder has enough, the measured
 * distribution for that route and hour after.
 */
export class JourneyPanel {
  from: Point | null = null;
  to: Point | null = null;
  /** which end the next map click sets, if any */
  picking: 'from' | 'to' | null = null;
  /** minutes from now to leave */
  offset = 0;
  /** when this is set the planner is asked the other question: the latest journey that still
   *  lands by then. Minutes since Vancouver midnight, or null for "leave at". */
  arriveBy: number | null = null;
  /** place lookup, supplied by the app, over the city's own baked places and streets */
  find: (q: string) => { name: string; kind: string; lat: number; lon: number }[] = () => [];
  /** called once both ends exist, so the map can frame them */
  onBoth: (a: Point, b: Point) => void = () => {};
  private q = { from: '', to: '' };
  doc: JourneyDoc | null = null;
  private busy = false;
  private err = '';
  /** called when anything changes so the drawer can redraw */
  onChange: () => void = () => {};

  constructor(private en: Engine, private live: Live, private line: JourneyLine) {}

  /** Set an end from a world position, naming it from whatever is nearby. */
  setPoint(which: 'from' | 'to', x: number, z: number, name: string) {
    this.place(which, { name, lat: toLat(z), lon: toLon(x) });
  }
  /** Set an end from anywhere -- a map click, or a place chosen by name. */
  place(which: 'from' | 'to', p: Point) {
    if (which === 'from') this.from = p; else this.to = p;
    this.picking = null; this.q[which] = '';
    // mark it immediately: the planner takes a moment and may fail, and either way the point
    // the city understood should be on screen before any of that happens
    this.line.pins(this.from, this.to);
    if (this.from && this.to) this.onBoth(this.from, this.to);
    void this.run();
  }
  swap() { const a = this.from; this.from = this.to; this.to = a; this.line.pins(this.from, this.to); void this.run(); }
  clear() { this.from = this.to = null; this.doc = null; this.err = ''; this.q = { from: '', to: '' }; this.line.clear(); this.onChange(); }
  /** The arrive-by target as an instant: today if it is still ahead, tomorrow if it has gone. */
  byMs() {
    const now = Date.now(), v = vanParts(now);
    let t = vanTime(v.y, v.mo, v.day, Math.floor(this.arriveBy! / 60), this.arriveBy! % 60);
    if (t < now - 60e3) t += 86400e3;
    return t;
  }

  async run() {
    this.onChange();
    if (!this.from || !this.to) return;
    this.busy = true; this.err = ''; this.onChange();
    try {
      const q = `from=${this.from.lat.toFixed(5)},${this.from.lon.toFixed(5)}&to=${this.to.lat.toFixed(5)},${this.to.lon.toFixed(5)}&`
        + (this.arriveBy == null ? `at=${Date.now() + this.offset * 60e3}` : `by=${this.byMs()}`);
      const r = await fetch('/api/plan?' + q);
      const d = (await r.json()) as JourneyDoc;
      if (!r.ok || d.error) { this.err = d.error ?? 'The planner could not answer.'; this.doc = null; this.line.clear(); }
      else { this.doc = d; await this.line.show(d); }
    } catch { this.err = 'The planner could not be reached.'; this.doc = null; this.line.clear(); }
    this.busy = false; this.onChange();
  }

  /** The live vehicle working one leg of the journey, if the feeds have it. */
  private liveOn(l: JourneyLeg) {
    if (!l.trip) return null;
    for (const e of this.live.entities.values()) if (e.props.trip === l.trip) return e;
    return null;
  }

  render(el: HTMLElement, fly: (lon: number, lat: number) => void, select: (id: string) => void) {
    // Two ways to name a place, because they suit different things: a point on the water or a
    // corner with no name wants a map click, and somewhere you already know the name of wants
    // typing. The search is over the city's own baked places and streets -- no third-party
    // geocoder, no request leaving the page -- so it finds streets, parks, stations and
    // landmarks but not house numbers.
    const end = (which: 'from' | 'to', label: string) => {
      const p = which === 'from' ? this.from : this.to;
      const typed = this.q[which];
      const hits = typed.length > 1 ? this.find(typed).slice(0, 6) : [];
      return h('div', { class: 'jend' + (this.picking === which ? ' pick' : '') },
        h('span', { class: 'jlab' }, label),
        h('div', { class: 'jfield' },
          p
            ? h('button', { class: 'jpick', onclick: () => { if (which === 'from') this.from = null; else this.to = null; this.line.pins(this.from, this.to); this.doc = null; this.line.clear(); this.onChange(); } }, p.name)
            : h('input', { class: 'jsearch', type: 'search', value: typed, placeholder: this.picking === which ? 'or click the map\u2026' : 'Type a place, or click the map',
                'aria-label': label, autocomplete: 'off', spellcheck: false, 'data-jfocus': which,
                oninput: (e: Event) => { this.q[which] = (e.target as HTMLInputElement).value; this.onChange(); } }),
          hits.length ? h('ul', { class: 'jhits' }, ...hits.map((x) => h('li', {}, h('button', {
            onclick: () => this.place(which, { name: x.name, lat: x.lat, lon: x.lon }) },
            h('span', {}, x.name), h('em', {}, x.kind))))) : null),
        p ? h('button', { class: 'del', 'aria-label': 'Go to ' + p.name, title: 'Go there', onclick: () => fly(p.lon, p.lat) }, '\u25ce')
          : h('button', { class: 'del' + (this.picking === which ? ' on' : ''), title: 'Pick on the map', 'aria-label': 'Pick ' + label + ' on the map',
              onclick: () => { this.picking = this.picking === which ? null : which; this.onChange(); } }, '\u2316'));
    };
    const hhmm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
    const kids: (Node | null)[] = [
      h('div', { class: 'dh' }, h('h2', {}, 'Journey'), this.from || this.to ? h('button', { onclick: () => this.clear() }, 'Clear') : null),
      end('from', 'From'), end('to', 'To'),
      h('div', { class: 'chips' },
        h('button', { onclick: () => this.swap(), disabled: !this.from && !this.to }, 'Swap'),
        // In arrive-by these shift the arrival, not the departure. They used to reset the mode
        // and plan a "leave now" instead, which threw away the time you had just set -- and the
        // whole point of the mode is that the arrival is the fixed end.
        ...[0, 15, 30, 60].map((m) => h('button', {
          class: (this.arriveBy == null ? this.offset === m : m === 0) ? 'on' : '',
          onclick: () => {
            if (this.arriveBy == null) { this.offset = m; } else if (m) { this.arriveBy = (this.arriveBy + m) % 1440; } else return;
            void this.run();
          },
        }, m ? `+${m} min` : this.arriveBy == null ? 'Leave now' : 'Arrival')),
        h('button', { class: this.arriveBy != null ? 'on' : '', onclick: () => { const v = vanParts(Date.now() + 90 * 60e3); this.arriveBy = this.arriveBy == null ? v.h * 60 + v.mi : null; void this.run(); } }, 'Arrive by')),
      this.arriveBy != null ? h('div', { class: 'jarrive' },
        h('span', { class: 'jlab' }, 'By'),
        h('input', { type: 'time', value: hhmm(this.arriveBy), 'aria-label': 'Arrive by', 'data-jfocus': 'by',
          oninput: (e: Event) => { const [a, b] = (e.target as HTMLInputElement).value.split(':').map(Number); if (Number.isFinite(a)) { this.arriveBy = a * 60 + (b || 0); void this.run(); } } }),
        h('em', {}, zone(Date.now()))) : null,
      h('p', { class: 'quiet' }, this.picking ? 'Click anywhere on the city to set that end.'
        : this.arriveBy != null ? 'The latest journey that still gets you there by then. Walking is straight-line distance with a detour allowance, not street routing.'
        : 'Type a place or click the map. Walking is straight-line distance with a detour allowance, not street routing.'),
    ];
    if (this.busy) kids.push(h('p', { class: 'quiet' }, 'Planning…'));
    else if (this.err) kids.push(h('p', { class: 'quiet' }, this.err));
    else if (this.doc) {
      const d = this.doc, c = d.chance;
      kids.push(h('div', { class: 'dh' }, h('h2', {}, `${d.minutes} min`), h('span', { class: 'quiet' }, `${fTime(d.depart)} \u2192 ${fTime(d.arrive)} ${zone(d.depart)}`)),
        d.by != null ? h('p', { class: 'quiet' }, `Leave by ${fTime(d.depart)} to be there at ${fTime(d.by)}`
          + (d.slackS != null ? ` \u2014 ${Math.max(0, Math.round(d.slackS / 60))} min to spare.` : '.')) : null,
        h('p', { class: 'quiet' }, `${d.transfers} change${d.transfers === 1 ? '' : 's'} · ${(d.walkMetres / 1000).toFixed(1)} km walking · planned in ${d.ms} ms`),
        h('ol', { class: 'jlegs' }, ...d.legs.map((l) => this.legRow(l, select))),
        h('div', { class: 'dh' }, h('h2', {}, 'Arriving on time')),
        h('div', { class: 'jprob' },
          h('b', { class: pClass(c.p) }, `${Math.round(c.p * 100)}%`),
          h('span', {}, ` chance of being there by ${fTime(d.arrive)}`)),
        h('p', { class: 'quiet' }, `Nine journeys in ten arrive by ${fTime(d.arrive + c.p90ArriveS * 1000)}.`),
        ...c.links.map((k) => h('p', { class: 'quiet jlink' }, `Change at ${k.at}: ${Math.round(k.bufferS / 60)} min to spare, ${Math.round(k.p * 100)}% it holds.`)),
        h('p', { class: 'note' + (c.source === 'measured' ? '' : ' soft') },
          c.source === 'measured' ? 'Measured: ' : 'Placeholder model: ', c.note, '.',
          c.source === 'measured' ? '' : ' It will become a measured one on its own as the recorder fills up.'));
    }
    // The whole panel is rebuilt on every change, including every keystroke, and
    // replaceChildren detaches the input being typed into -- which blurs it, so the next letter
    // reaches the window and is read as a shortcut. Typing "Dunsmuir" toggled the underground
    // view on the u and swung the camera north on the n. Note who had focus and where the caret
    // was, and put it back.
    const live = document.activeElement as HTMLInputElement | null;
    const key = live?.dataset?.jfocus;
    const caret = key ? live!.selectionStart : null;
    el.replaceChildren(...(kids.filter(Boolean) as Node[]));
    if (key) {
      const back = el.querySelector(`[data-jfocus="${key}"]`) as HTMLInputElement | null;
      if (back) { back.focus(); if (caret != null) try { back.setSelectionRange(caret, caret); } catch { /* not a text input */ } }
    }
  }

  private legRow(l: JourneyLeg, select: (id: string) => void) {
    if (l.mode === 'walk') {
      return h('li', { class: 'jleg walk' }, h('i', {}), h('div', {},
        h('b', {}, `Walk ${l.metres && l.metres >= 1000 ? (l.metres / 1000).toFixed(1) + ' km' : Math.round(l.metres ?? 0) + ' m'}`),
        h('span', { class: 'quiet' }, ` to ${l.to.name}`)));
    }
    const e = this.liveOn(l);
    const late = typeof l.delay === 'number' ? l.delay : e && typeof e.props.delay === 'number' ? (e.props.delay as number) : null;
    return h('li', { class: 'jleg ride' },
      h('i', { style: `--c:${/^#[0-9a-f]{6}$/i.test(l.color ?? '') ? l.color : '#e0a526'}` }),
      h('div', {},
        h('b', {}, `${l.routeShort || l.routeName} ${l.headsign ? '· ' + l.headsign : ''}`),
        h('span', { class: 'quiet' }, ` ${fTime(l.dep)} ${l.from.name} → ${fTime(l.arr)} ${l.to.name}${l.calls ? ` (${l.calls} stops)` : ''}`),
        e ? h('p', { class: 'jlive' },
          h('button', { class: 'lk', onclick: () => select(e.id) }, 'This bus is running now'),
          late != null ? h('em', { class: late > 300 ? 'l-bad' : late > 120 ? 'l-late' : late < -120 ? 'l-early' : 'l-ok' },
            Math.abs(late) < 60 ? ' · on time' : late > 0 ? ` · ${Math.round(late / 60)} min behind` : ` · ${Math.round(-late / 60)} min ahead`) : null)
          : h('p', { class: 'quiet jlive' }, l.dep > Date.now() + 60e3 ? 'Has not started this trip yet.' : 'Not reporting a position.')));
  }
}

const pClass = (p: number) => (p >= 0.85 ? 'l-ok' : p >= 0.6 ? 'l-late' : 'l-bad');
