import type { Entity, Observation } from '../../../shared/model.ts';
import type { Live } from '../live/store.ts';
import type { Fleet } from '../live/fleet.ts';
import type { World } from '../live/world.ts';
import { hourIn } from './dom.ts';

type Frame = { t: number; rows: [string, string, number, number, number, number, number, string, string, string?][] };
/** One notion of "now": live, a lighting preview, or playback of recorded frames. */
export class Clock {
  onChange: (() => void)[] = []; isLive = true; paused = false; speed = 10; private pt = 0; private frames: Frame[] = []; private loading = false; private loadedTo = 0; private idx = 0; range: { from: number; to: number; frames: number; events?: number } = { from: 0, to: 0, frames: 0 }; lightOffset: number | null = null; preview: null | 'spring' | 'summer' | 'autumn' | 'snow' | 'rain' | 'fog' = null; pastEnv = new Map<string, any>(); pastObs: Observation[] = []; private ctxT = 0; private fired = 0;
  constructor(private live: Live, private fleet: Fleet, private world: World) { void this.refreshRange(); }
  fire() { this.onChange.forEach((f) => f()); }
  now() { return this.isLive ? this.live.now() : this.pt; }
  env<T = any>(k: string): T | undefined { return this.isLive ? this.live.get(k) : (this.pastEnv.get(k) ?? undefined); }
  weather(): any { return this.env('weather'); }
  lightTime() { const n = this.now(); return this.lightOffset == null ? n : n + (this.lightOffset - hourIn(n)) * 3600e3; }
  lightHour() { return this.lightOffset ?? hourIn(this.now()); }
  setLight(h: number | null) { this.lightOffset = h; this.fire(); }
  private rangeAt = 0;
  /**
   * The recording's extent. Two guards, both learned from the Playback section going blank:
   *
   * A 429 from the rate limiter is valid JSON -- `{"error":"slow down"}` -- so assigning the
   * body unconditionally replaced a good range with an object that has no `from`, `to` or
   * `frames`. Every chip in the menu then filtered itself out against `undefined`, `Start`
   * disabled itself, and the panel settled on "History is recording; check back in a few
   * minutes" while the server was sitting on eleven thousand frames. Nothing ever restored it,
   * because the only thing that refetches is the render that is already showing the wrong
   * thing. So: check the status, check the shape, and keep the last good answer otherwise.
   *
   * And it was being asked four times a second. `renderTime` ended with a refresh, and the
   * clock fires `onChange` every 250 ms while a replay runs, so opening the Time drawer during
   * the parade hammered the endpoint until the limiter tripped -- the bug created the traffic
   * that caused the bug. Once every twenty seconds is plenty for a value that moves when a
   * frame is recorded.
   */
  async refreshRange(force = false) {
    const now = Date.now();
    if (!force && now - this.rangeAt < 20e3) return;
    this.rangeAt = now;
    try {
      const r = await fetch('/api/history/range');
      if (!r.ok) return;
      const j = await r.json();
      if (typeof j?.from === 'number' && typeof j?.to === 'number' && j.to > 0) this.range = j;
    } catch { /* keep the last */ }
  }
  /**
   * `force` puts the clock somewhere the transit recording does not reach. Everything the slider
   * offers is inside the recording and stays clamped to it; a reconstruction is the exception,
   * because the crowd on Pacific Boulevard exists whether or not a bus was logged that minute,
   * and clamping the parade back to the edge of the recording would show an empty street.
   */
  async seek(t: number, force = false) { if (this.isLive) { this.isLive = false; this.world.playback = true; await this.refreshRange(true); } this.free = force;
    this.pt = this.window ? Math.min(Math.max(t, this.window.from), this.window.to)
      : force ? t : Math.min(Math.max(t, this.range.from), this.range.to - 30e3); this.frames = []; this.idx = 0; this.loadedTo = this.pt - 40e3; this.ctxT = 0; this.fleet.clear(); this.fleet.playback = this.speed; await this.more(); if (this.loadedTo < this.pt + 60e3) await this.more(); this.fire(); }
  /** set by a forced seek: do not come back to live on reaching the end of the recording */
  private free = false;
  /**
   * While an event is being replayed, the slider is that event and nothing else. Matt asked for
   * this in as many words -- "I only want to scrub through the event itself" -- and it is also
   * the only honest shape for the control: the recording behind the parade is four hours long,
   * and a slider spanning four days of mostly-nothing invites you to scrub into a window where
   * the crowd is a model with no data under it at all.
   *
   * Live playback is untouched. `goLive` clears it, and so does any of the ordinary Playback
   * chips, because those are positions in the rolling recording rather than in an event.
   */
  window: { from: number; to: number; title: string } | null = null;
  goLive() { this.isLive = true; this.paused = false; this.free = false; this.window = null; this.world.playback = false; this.fleet.playback = 1; this.frames = []; this.fleet.clear(); for (const e of this.live.entities.values()) this.fleet.set(e); this.world.invalidate(); this.fire(); }
  private async more() { if (this.loading || this.loadedTo >= this.range.to) return; this.loading = true; const b = Math.floor(this.loadedTo / 300e3), end = (b + 1) * 300e3; try { // `v` is the kept-event file's version: a rebuilt events.db changes the URL, so a
      // browser that cached yesterday's blocks for a day does not keep serving them
      const r = await fetch(`/api/history/block?b=${b}&v=${this.range.events ?? 0}`); if (!r.ok) throw new Error(String(r.status)); const f: Frame[] = await r.json(); if (!this.isLive) { const last = this.frames.at(-1)?.t ?? this.pt - 40e3; this.frames.push(...f.filter((x) => x.t > last)); this.loadedTo = end; } } catch { await new Promise((r) => setTimeout(r, 1500)); } this.loading = false; }
  tick(dt: number) {
    if (this.isLive) return; if (!this.paused) this.pt += dt * 1000 * this.speed; this.fleet.playback = this.speed; // an event ends where it ends: hold on the last minute rather than running out into
    // whatever the rolling recording happens to hold next
    if (this.window) { if (this.pt >= this.window.to) { this.pt = this.window.to; this.paused = true; } }
    else if (!this.free && this.range.to && this.pt > this.range.to - 20e3) { this.goLive(); return; } if (this.loadedTo - this.pt < Math.max(120e3, this.speed * 20e3)) void this.more();
    while (this.idx < this.frames.length && this.frames[this.idx].t <= this.pt + 1000 * this.speed * 0.2) { const f = this.frames[this.idx], nx = this.frames[this.idx + 1], g = nx ? nx : f, dur = Math.max(120, (nx ? nx.t - f.t : 15000) / this.speed); const seen = new Set<string>(); for (const [id, kind, lat, lon, alt, hd, sp, label, color, rt] of g.rows) { seen.add(id); const liveE = this.live.entities.get(id); this.fleet.set({ id, kind: kind as any, source: id.split(':')[0], label, lat, lon, alt, heading: hd < 0 ? undefined : hd, speed: sp, t: g.t, basis: 'historical', props: { ...(liveE?.props ?? {}), color, // the recorded GTFS route_id when the frame carries one. Guessing it from the label
            // gives "8" where the shapes are keyed "6618", so nothing matches, so the vehicle
            // gets no path and falls to the terrain -- under the bridge, over the tunnel.
            route: rt || (kind === 'bus' ? /Route (\S+)/.exec(label)?.[1] : (liveE?.props.route ?? this.routeOf(kind, label))), onGround: alt <= 8 && (kind === 'aircraft') && sp < 60 ? true : undefined, vr: 0 } } as Entity, dur); } for (const id of [...this.fleet.tracks.keys()]) if (!seen.has(id)) this.fleet.drop(id); this.idx++; }
    if (this.idx > 200) { this.frames.splice(0, this.idx - 2); this.idx = 2; } if (Math.abs(this.pt - this.ctxT) > 5 * 60e3) { this.ctxT = this.pt; void this.context(this.pt); } const n = performance.now(); if (n - this.fired > 250) { this.fired = n; this.fire(); }
  }
  private routeOf(kind: string, label: string) { return kind === 'lightrail' ? (/^[BCDE]$/.test(label) ? 'Green-' + label : 'Mattapan') : label.replace(/ Line$/, ''); }
  private async context(t: number) { try { const d = await (await fetch('/api/history/context?t=' + Math.round(t))).json(); this.pastEnv = new Map(d.env.map((e: any) => [e.key, e.value])); this.pastObs = d.obs; this.world.invalidate(); } catch { /* optional */ } }
}
