/** Dev-only edit mode: draw round the buildings that should not be there, and write them down.
 *
 *  The automatic pass (tools/massing/shoreline.py) can say which footprints are over water. It
 *  cannot say which of those is wrong -- a float home is over water and belongs there, a canopy
 *  traced off the sea beside a wharf is over water and does not -- and no rule will tell them
 *  apart reliably enough to delete on. So the rule produces a list and a person produces the
 *  judgement, and this is where the judgement is made: fly to it, draw round it, look at what
 *  lit up, confirm. One shape is rarely the whole answer, so shift+drag adds another.
 *
 *  What a confirmation does is add the buildings' keys to removals.json, which the bake reads
 *  and respects on every rebuild (REMOVED in tools/bake/bake.py). The key is the first twelve
 *  hex digits of the building's Overture id, so it survives a rebuild, a new Overture release
 *  and a change of area.
 *
 *  Never in a public build. The mode only exists when the page is served from localhost, or
 *  when ?edit=1 is on a URL that is already localhost; `enabled()` is the whole of that test
 *  and it is checked before anything here is constructed. On vancouver.mattsname.com there is
 *  no button, no key binding and no panel.
 *
 *  To undo: take the key out of removals.json and bake again. Nothing here deletes anything on
 *  its own -- "hide" is a shader preview, and the file is the only state. There is also an
 *  Undo in the panel for the last confirmation of this session.
 */
import type { Engine } from '../engine/engine.ts';
import { toLat, toLon } from '../../../shared/geo.ts';
import { h, svg } from './dom.ts';

type Found = { key: string; name: string; x: number; z: number; box: [number, number, number, number]; base: number; top: number };
/** A painted area. The ring is lon/lat, not local metres: metres are relative to CENTER, and a
 *  ring stored that way would quietly move if the frame ever did. */
type Zone = { id: string; name: string; mode: 'generated' | 'all'; poly: [number, number][] };

/** Localhost only. A query flag cannot turn this on anywhere else. */
export function enabled(): boolean {
  const host = location.hostname;
  const local = host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]';
  if (!local) return false;
  return new URLSearchParams(location.search).get('edit') === '1' || location.port === '5173';
}

const PEN = 'M4 20l4-1 10-10-3-3L5 16zM15 5l3 3';
/** How far a drawn shape may reach from the camera, as a multiple of the focus distance.
 *  Measured across tilts 6 to 80: an ordinary shape lands at 0.3 to 1.3, and the runaway ones
 *  near the horizon at 3.8 and above. See hits(). */
const REACH = 3;
/** tools/dev/removals.mjs, which somebody has to start. Localhost by construction. */
const WRITER = 'http://127.0.0.1:8799/removals';

export class EditMode {
  private on = false;
  /** The writer's version of removals.json as it was when this page read it. Sent back on
   *  every save so a stale tab cannot overwrite a file that has moved on since. */
  private version = 'absent';
  private stale = false;
  private shape: 'lasso' | 'circle' = 'circle';
  private pts: [number, number][] = [];
  private drawing = false;
  private found: Found[] = [];
  private removals: string[] = [];
  private lastAdded: string[] = [];
  /** 'buildings' names one real building each. 'area' paints ground and says build nothing here.
   *  The second is what a shoreline wants: the mess along a berth is a ship that was moored when
   *  the aircraft flew, read off the LiDAR surface, and it has no name to remove. */
  private target: 'buildings' | 'area' = 'buildings';
  private zoneMode: 'generated' | 'all' = 'generated';
  private zones: Zone[] = [];
  private lastZone: string | null = null;
  private el = h('section', { class: 'editbox', hidden: true, 'aria-label': 'Edit mode' });
  private cv = h('canvas', { class: 'editcv' }) as HTMLCanvasElement;
  private note = h('div', { class: 'editnote' });
  private list = h('ol', { class: 'editlist' });

  constructor(private en: Engine, private canvas: HTMLCanvasElement, private toast: (s: string) => void) {
    document.body.append(this.cv, this.el);
    this.cv.hidden = true;
    this.el.append(
      h('header', {}, svg(PEN), h('strong', {}, 'Edit mode'), h('span', { class: 'dev' }, 'localhost only')),
      h('div', { class: 'editrow' },
        h('button', { class: 'tb', onclick: () => this.setTarget('buildings') }, 'Buildings'),
        h('button', { class: 'tb', onclick: () => this.setTarget('area') }, 'Area'),
        h('button', { class: 'tb', onclick: () => this.setMode(this.zoneMode === 'all' ? 'generated' : 'all') }, 'Scope')),
      h('div', { class: 'editrow' },
        h('button', { class: 'tb', onclick: () => this.setShape('circle') }, 'Circle'),
        h('button', { class: 'tb', onclick: () => this.setShape('lasso') }, 'Lasso'),
        h('button', { class: 'tb', onclick: () => this.clear() }, 'Clear')),
      this.note, this.list,
      h('div', { class: 'editrow' },
        h('button', { class: 'tb primary', onclick: () => this.confirm() }, 'Hide and save'),
        h('button', { class: 'tb', onclick: () => this.undo() }, 'Undo last'),
        h('button', { class: 'tb', onclick: () => this.download() }, 'Download')));
    addEventListener('resize', () => this.size());
    // On `window` and capturing, not on the canvas. The camera rig binds pointerdown to the
    // canvas too (engine/camera.ts), and at the event's own target listeners run in the order
    // they were registered whatever their capture flag says -- the rig is constructed first,
    // so a capturing listener on the canvas still runs second and the drag rotates the city
    // instead of drawing. Capturing on an ancestor runs before the target either way.
    addEventListener('pointerdown', (e) => this.down(e as PointerEvent), true);
    addEventListener('pointermove', (e) => this.move(e));
    addEventListener('pointerup', () => this.up());
    // And the click that follows the drag. stopPropagation on pointerdown does not prevent it
    // -- click is a separate event -- so main.ts picked the building under the cursor and
    // opened its details panel behind the editor on every single shape drawn. The camera's own
    // `wasDrag` guard does not help either: it never saw the drag to set it.
    addEventListener('click', (e) => {
      if (this.on && e.target === this.canvas) { e.stopPropagation(); e.preventDefault(); }
    }, true);
    addEventListener('keydown', (e) => {
      if (e.key === 'E' && e.shiftKey && !/input|textarea/i.test((e.target as HTMLElement)?.tagName ?? '')) { this.toggle(); e.preventDefault(); }
      else if (this.on && e.key === 'Escape') this.clear();
    });
    void this.load();
  }

  /** Whatever is already committed, so the panel can show the running total.
   *
   *  The writer first, because the dev server's publicDir is web/static and the repository
   *  root is not served from anywhere; /removals.json is the fallback for a build where it
   *  happens to be. Neither being there is fine — the panel starts at zero.
   */
  private async load() {
    for (const url of [WRITER, '/removals.json']) {
      try {
        const r = await fetch(url, { cache: 'no-cache' });
        if (!r.ok) continue;
        const j = await r.json();
        this.removals = (Array.isArray(j) ? j : j.buildings ?? []).map(String);
        this.zones = Array.isArray(j) ? [] : (j.zones ?? []);
        this.version = (Array.isArray(j) ? null : j._version) ?? 'absent';
        this.render();
        return;
      } catch { /* try the next */ }
    }
  }

  toggle() {
    this.on = !this.on;
    this.el.hidden = !this.on;
    this.cv.hidden = !this.on;
    document.body.classList.toggle('editing', this.on);
    if (this.on) { this.size(); this.render(); } else { this.clear(); }
    this.toast(this.on ? 'Edit mode on. Drag to draw, shift+drag to add, alt+drag to subtract; shift+E to leave.'
      : 'Edit mode off.');
  }

  private setShape(s: 'lasso' | 'circle') { this.shape = s; this.clear(); }

  private setTarget(t: 'buildings' | 'area') {
    this.target = t; this.clear();
    this.toast(t === 'area'
      ? 'Area mode. Draw over the mess; each area is kept and listed. Scope says what it takes.'
      : 'Building mode. Draw over buildings to remove them one by one.');
  }

  private setMode(m: 'generated' | 'all') {
    this.zoneMode = m;
    this.toast(m === 'all'
      ? 'Scope: everything. New areas take real buildings too.'
      : 'Scope: invented shapes only. Real buildings inside an area stay.');
    this.render();
  }

  private size() {
    const d = devicePixelRatio || 1;
    this.cv.width = Math.round(innerWidth * d); this.cv.height = Math.round(innerHeight * d);
    this.cv.style.width = innerWidth + 'px'; this.cv.style.height = innerHeight + 'px';
  }

  /** Which way the next released shape changes the selection. */
  private how: 'set' | 'add' | 'sub' = 'set';

  /** A left drag draws; shift adds to the selection.
   *
   *  Drawing and panning are both left drags, so one of them has to give. Taking every left
   *  drag was the first version and it trapped the mode: edit mode on meant the city could no
   *  longer be moved, and the only way to reach the next building was to leave, fly, come
   *  back. The camera keeps the right button, the middle button, ctrl and cmd, which is more
   *  than enough to turn the city; panning is the one thing that still wants shift+E first.
   *
   *  shift for add, because that is what every selection tool does and because one shape is
   *  rarely the answer: the things worth removing come in scattered clusters along a
   *  shoreline, and gathering them over several drags before confirming is the normal case.
   *
   *  alt for subtract, which the camera used to have for rotate and does not miss: it keeps the
   *  right button, the middle button, ctrl and cmd for that. This was written in December, tried
   *  once, cleared the whole selection instead of the part under the shape, and was taken back
   *  out. The filter was never wrong -- hits() was, near the horizon, and the guard there is
   *  what makes subtract safe to have. See DEV_NOTES.md.
   */
  private down(e: PointerEvent) {
    if (!this.on || e.button !== 0 || e.target !== this.canvas) return;
    if (e.metaKey || e.ctrlKey) return;   // left to the camera
    this.how = e.altKey ? 'sub' : e.shiftKey ? 'add' : 'set';
    e.stopPropagation(); e.preventDefault();      // the camera must not also take this drag
    this.drawing = true; this.pts = [[e.clientX, e.clientY]];
  }

  private move(e: PointerEvent) {
    if (!this.drawing) return;
    const last = this.pts[this.pts.length - 1];
    if (this.shape === 'circle') this.pts[1] = [e.clientX, e.clientY];
    else if (!last || Math.hypot(e.clientX - last[0], e.clientY - last[1]) > 4) this.pts.push([e.clientX, e.clientY]);
    this.render();
  }

  /** A building's identity for set arithmetic. Falls back to its position for the ones with no
   *  key -- a hand-made model, or a tile baked before keys existed -- so they can still be
   *  added and removed even though they can never be saved. */
  private static id(f: Found) { return f.key || `${Math.round(f.x)},${Math.round(f.z)}`; }

  private up() {
    if (!this.drawing) return;
    this.drawing = false;
    // In area mode the building query is not asked at all. It is the expensive part, and the
    // buildings it would light up in red are precisely the ones a 'generated' area leaves
    // standing -- so running it would be slow and would say the wrong thing.
    if (this.target === 'area') { this.render(); return; }
    const hit = this.hits();
    // A shape that does not describe ground leaves the selection exactly as it was. Refusing
    // is the whole point: the old failure was not that it selected oddly, it was that it threw
    // away work without saying anything.
    if (hit === null) {
      this.pts = [];
      this.toast('That shape reaches past the horizon, where a small circle covers kilometres of ground. Tilt down or zoom in and draw it again.');
      this.render();
      return;
    }
    if (this.how === 'add') {
      const have = new Set(this.found.map(EditMode.id));
      this.found = [...this.found, ...hit.filter((f) => !have.has(EditMode.id(f)))];
    } else if (this.how === 'sub') {
      const kill = new Set(hit.map(EditMode.id));
      this.found = this.found.filter((f) => !kill.has(EditMode.id(f)));
    } else {
      this.found = hit;
    }
    this.render();
    this.preview();
  }

  /** The drawn shape, in screen pixels, as a closed polygon. */
  private polygon(): [number, number][] {
    if (this.shape === 'lasso') return this.pts.slice();
    if (this.pts.length < 2) return [];
    const [a, b] = this.pts, r = Math.hypot(b[0] - a[0], b[1] - a[1]);
    return Array.from({ length: 48 }, (_, i) => {
      const t = (i / 48) * Math.PI * 2;
      return [a[0] + Math.cos(t) * r, a[1] + Math.sin(t) * r] as [number, number];
    });
  }

  /** Buildings under the drawn shape, or null when the shape does not describe ground.
   *
   *  The shape is drawn on screen and the city lives in world metres, so the polygon is cast
   *  down onto the ground plane a point at a time and the world-space ring that comes back is
   *  what City.within is asked about. Projecting the buildings up to the screen instead would
   *  have been the other way round and is worse: a tower leans across the shape in perspective
   *  and would be caught by a lasso drawn round the plaza beside it.
   *
   *  The catch, and the reason subtract was taken back out in December: near the horizon that
   *  projection is unbounded. Measured at tilt 6 with the focus 1,400 m out, the same 70-pixel
   *  circle covers 161 m of ground low on the screen, 791 m at mid height, and 19,773 m just
   *  under the horizon, where it catches 226 buildings and five of its points miss the ground
   *  entirely and are quietly dropped. With `set` that reads as a clumsy selection and you
   *  redraw. With `sub` it removes everything you had, which is the reported "8 selected,
   *  alt+drag, 0 left" and is work silently destroyed.
   *
   *  So a shape that reaches more than REACH times the camera's focus distance is refused
   *  rather than answered. The threshold is on distance and not on the near-to-far ratio: the
   *  ratio reads 7.0 looking straight down at a perfectly good 84 m shape, because the near
   *  edge is fourteen metres away, and it would have refused the wrong thing.
   */
  private hits(): Found[] | null {
    const poly = this.polygon();
    if (poly.length < 3) return [];        // not a shape: a click, which clears the selection
    const ring: [number, number][] = [], cam = this.en.rig.cam.position;
    const limit = this.en.rig.pose.dist * REACH;
    let missed = 0, far = 0;
    for (const [sx, sy] of poly) {
      const p = this.en.city.ground(this.en.rig.ray(sx, sy));
      if (!p) { missed++; continue; }
      ring.push([p.x, p.z]);
      far = Math.max(far, Math.hypot(p.x - cam.x, p.z - cam.z));
    }
    if (missed || far > limit || ring.length < 3) return null;
    return this.en.city.within(ring);
  }

  private preview() {
    const n = this.en.city.setHidden(this.found);
    if (n < this.found.length) this.toast(`${this.found.length} selected; the preview shows the first ${n}.`);
  }

  private clear() {
    this.pts = []; this.found = []; this.drawing = false;
    this.en.city.setHidden([]);
    this.render();
  }

  private render() {
    const g = this.cv.getContext('2d')!, d = devicePixelRatio || 1;
    g.setTransform(d, 0, 0, d, 0, 0);
    g.clearRect(0, 0, innerWidth, innerHeight);
    const poly = this.polygon();
    if (poly.length > 2) {
      g.beginPath(); g.moveTo(poly[0][0], poly[0][1]);
      for (const [x, y] of poly.slice(1)) g.lineTo(x, y);
      g.closePath();
      g.fillStyle = 'rgba(220,70,60,.12)'; g.fill();
      g.strokeStyle = 'rgba(240,120,100,.95)'; g.lineWidth = 1.5; g.setLineDash([6, 4]); g.stroke(); g.setLineDash([]);
    }
    this.note.textContent = this.target === 'area'
      ? `Area mode, scope ${this.zoneMode === 'all' ? 'everything' : 'invented shapes only'}. `
        + `Draw over the mess and press Hide and save; each area is kept and listed below. `
        + `${this.zones.length} area${this.zones.length === 1 ? '' : 's'} saved.`
      : this.found.length
        ? `${this.found.length} building${this.found.length === 1 ? '' : 's'} selected — shift+drag adds, alt+drag subtracts · ${this.removals.length} already in removals.json`
        : `Drag to draw a ${this.shape}; shift+drag adds another. Right-drag turns the city, `
          + `shift+E leaves. ${this.removals.length} already in removals.json.`;
    if (this.target === 'area') {
      // No red preview here, and that is deliberate. The browser cannot know which shapes the
      // bake invents -- that happens in Python, from the LiDAR surface -- so highlighting the
      // real buildings inside the ring would show exactly the things a 'generated' area leaves
      // standing. Better to show the ring and say what it does than to show a confident lie.
      this.list.replaceChildren(...this.zones.map((z) =>
        h('li', {}, h('b', {}, z.name),
          h('span', {},
            h('span', {}, z.mode === 'all' ? 'everything · ' : 'invented · '),
            h('button', { class: 'del', title: 'remove this area', onclick: () => void this.dropZone(z.id) }, '✕')))));
      if (!this.zones.length) this.list.replaceChildren(h('li', {}, h('span', {}, 'no areas yet')));
      return;
    }
    this.list.replaceChildren(...this.found.slice(0, 14).map((f) =>
      h('li', { class: f.key ? '' : 'nokey' }, h('b', {}, f.name || '(unnamed)'),
        h('span', {}, f.key ? `${f.key} · ${Math.round(f.top - f.base)} m` : 'no key — a hand-made model, or a tile baked before keys'))));
    if (this.found.length > 14) this.list.append(h('li', {}, h('span', {}, `and ${this.found.length - 14} more`)));
  }

  private async confirm() {
    if (this.target === 'area') return this.confirmArea();
    const keys = [...new Set(this.found.map((f) => f.key).filter(Boolean))];
    if (!keys.length) { this.toast('Nothing selected that has a key.'); return; }
    const added = keys.filter((k) => !this.removals.includes(k));
    this.removals = [...this.removals, ...added];
    this.lastAdded = added;
    const ok = await this.save();
    this.toast(ok
      ? `${added.length} added to removals.json (${this.removals.length} total). Bake to apply.`
      : `${added.length} added in this session. ${this.whyBlocked()}`);
    this.render();
  }

  /** Keep the drawn shape as an area. The ring is cast onto the ground the same way the
   *  building query casts it, so what is saved is the ground the person drew over, not a
   *  shape on glass that means something different from a different camera. */
  private async confirmArea() {
    const ring: [number, number][] = [];
    for (const [sx, sy] of this.polygon()) {
      const g = this.en.city.ground(this.en.rig.ray(sx, sy));
      if (g) ring.push([toLon(g.x), toLat(g.z)]);
    }
    if (ring.length < 3) { this.toast('Draw an area over the ground first.'); return; }
    const id = `z${Date.now().toString(36)}`;
    const z: Zone = { id, name: `area ${this.zones.length + 1}`, mode: this.zoneMode, poly: ring };
    this.zones = [...this.zones, z];
    this.lastZone = id;
    const ok = await this.save();
    this.toast(ok
      ? `Area kept (${this.zones.length} total, scope: ${z.mode === 'all' ? 'everything' : 'invented shapes'}). Draw the next one. Bake to apply.`
      : `Area kept in this session only. ${this.whyBlocked()}`);
    this.pts = []; this.found = []; this.en.city.setHidden([]);
    this.render();
  }

  /** Take one area back out by name, from the list. */
  private async dropZone(id: string) {
    this.zones = this.zones.filter((z) => z.id !== id);
    if (this.lastZone === id) this.lastZone = null;
    await this.save();
    this.toast(`Area removed. ${this.zones.length} left.`);
    this.render();
  }

  private async undo() {
    if (this.target === 'area') {
      if (!this.lastZone) { this.toast('No area drawn in this session to undo.'); return; }
      return this.dropZone(this.lastZone);
    }
    if (!this.lastAdded.length) { this.toast('Nothing to undo in this session.'); return; }
    this.removals = this.removals.filter((k) => !this.lastAdded.includes(k));
    const n = this.lastAdded.length; this.lastAdded = [];
    await this.save();
    this.toast(`${n} taken back out. To undo an older one, edit removals.json by hand.`);
    this.render();
  }

  /** Hand the file to the dev writer, if one is listening. Returns false when none is.
   *
   *  A failure here has two quite different causes and they used to produce the same sentence.
   *  The writer lives on another port, so reaching it is a cross-origin fetch, and
   *  server/src/main.ts sends `connect-src 'self'` -- which means the writer can NEVER be
   *  reached from a page that server rendered, however healthy the writer is. Vite sends no
   *  such header, which is why enabled() treats 5173 as the real editing port.
   *
   *  Saying "no dev writer running" in that case is a lie that costs an hour: the writer is
   *  running, you are simply on the wrong port. whyBlocked() tells the two apart. */
  private whyBlocked(): string {
    return location.port === '5173'
      ? 'No dev writer running — start it with: node tools/dev/removals.mjs'
      : `This page is served by the city server, whose security policy forbids talking to the `
        + `writer. Editing lives on the dev server: run \`npm run dev\` and open localhost:5173. `
        + `Download still works from here.`;
  }

  private async save(): Promise<boolean> {
    try {
      const r = await fetch(WRITER, {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ ...this.file(), _version: this.version }),
      });
      if (r.status === 409) {
        // Somebody or something else wrote the file after this page read it. Refuse rather
        // than overwrite, and say so loudly: the work is still here, in this tab, and
        // Download will save it. Reloading is what makes saving possible again.
        this.stale = true;
        this.toast('removals.json changed on disk since this page opened. NOTHING WAS SAVED. '
          + 'Press Download to keep this session, then reload the page.');
        this.render();
        return false;
      }
      if (r.ok) { try { this.version = (await r.json())._version ?? this.version; } catch { /* keep */ } }
      return r.ok;
    } catch { return false; }
  }

  /** What gets written. The note travels with it so the file explains itself wherever it ends
   *  up — in a diff, in a review, on somebody else's machine a year from now. */
  private file() {
    return {
      note: 'Buildings the bake leaves out. A key is the first 12 hex digits of an Overture '
        + 'building id, which is stable across rebuilds and Overture releases. Written by the '
        + 'dev edit mode (web/src/ui/edit.ts, shift+E on localhost) through '
        + 'tools/dev/removals.mjs, and read by tools/bake/bake.py. To restore a building, take '
        + 'its key out of this list and bake again. tools/massing/shoreline.py lists '
        + 'candidates; it never writes here. An entry in `zones` is a painted area instead: the bake builds nothing inside it. mode "generated" takes only the shapes the bake invents from the LiDAR surface -- a ship moored at a berth, rubbish under a deck -- and leaves real buildings standing; mode "all" takes those too. Rings are lon/lat.',
      buildings: this.removals,
      zones: this.zones,
    };
  }

  private download() {
    const b = new Blob([JSON.stringify(this.file(), null, 1)], { type: 'application/json' });
    const a = h('a', { href: URL.createObjectURL(b), download: 'removals.json' }) as HTMLAnchorElement;
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    this.toast('Downloaded. Move it to the repository root and bake.');
  }
}
