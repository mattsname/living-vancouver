import type { CityEvent, Entity } from '../../../shared/model.ts';
import { vanClock, vanDayLong } from '../../../shared/time.ts';
import { bostonDate, distM } from '../core/adapter.ts';
import type { Ctx, Rule } from './engine.ts';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { ROOT } from '../core/load.ts';
import { CENTER } from '../../../shared/model.ts';
import { M_LAT, M_LON } from '../../../shared/geo.ts';
import { bunching } from '../adapters/transit/_reliability.ts';
import { shortStop } from '../transit/shapes.ts';

const T = (t: number) => vanClock(t);
/** Rail lines by GTFS route_id, which is what a vehicle carries in props.route. Used to notice
 *  when a line is running thin against its own recent norm while an alert is open on it. */
const LINE: Record<string, string> = { '30053': 'Expo Line', '30052': 'Millennium Line', '13686': 'Canada Line', '6770': 'West Coast Express', '6771': 'SeaBus' };
const F = (c: number) => Math.round(c),   // the city is metric; this stays a function so the call sites read the same
      plural = (n: number, s: string, p = s + 's') => `${n} ${n === 1 ? s : p}`;
const MIN = 60e3, H = 3600e3;
const at = (e: CityEvent, c: Ctx) => { if (e.lat != null) return { lat: e.lat, lon: e.lon! }; const v = e.props.venue ? c.store.entities.get('venues:' + e.props.venue) : undefined; return v ? { lat: v.lat, lon: v.lon } : null; };
let hoods: { n: string; r: [number, number][] }[] | null = null;
/** The local area containing a point, from the baked city's own boundaries. */
export function hoodOf(lat: number, lon: number): string | null {
  if (!hoods) { try { hoods = JSON.parse(readFileSync(join(ROOT, 'web/public/city/meta.json'), 'utf8')).hoods; } catch { hoods = []; } }
  const x = (lon - CENTER.lon) * M_LON, n = (lat - CENTER.lat) * M_LAT;
  for (const { n: name, r } of hoods!) { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) if (r[i][1] > n !== r[j][1] > n && x < ((r[j][0] - r[i][0]) * (n - r[i][1])) / (r[j][1] - r[i][1]) + r[i][0]) c = !c; if (c) return name; }
  return null;
}
export const isOn = (e: CityEvent, now: number) => e.props.state === 'live' || (!!e.start && now > e.start && now < (e.end && e.end > e.start ? e.end : e.start + 2.75 * H) && (!e.end || e.end - e.start < 14 * H));
/** Densest ~600 m knot among located events. */
function knot(list: CityEvent[], r = 600) { let best: CityEvent[] = []; for (const a of list) { if (a.lat == null) continue; const g = list.filter((b) => b.lat != null && distM(a.lat!, a.lon!, b.lat!, b.lon!) < r); if (g.length > best.length) best = g; } return best; }
const mid = (l: { lat?: number; lon?: number }[]) => ({ lat: l.reduce((s, e) => s + e.lat!, 0) / l.length, lon: l.reduce((s, e) => s + e.lon!, 0) / l.length });
const ORDINARY = /^(A31|A32|A20N|A21N|A19N|B73|B38|B39|B3[79]M|E17|E19|E75|E90|E29|CRJ|BCS|C402|P212|DH8|AT[47]|B75|B76|A33|B77|B78|A35|C17|C20|PC12|SR2|P28|BE|C5|C6|C7|GL|CL|E5|E55|LJ|F2T|F9|FA|H25|G[1-9]|GA|EC|A109|A139|B06|B407|B429|S76|R44|PC24|HDJT|SF50|C25|C68|PA|DA|M20|TBM|AA5|C82|BD|E3)/;

export const RULES: Rule[] = [
  { id: 'event-transit', run(c) {
    // Big crowd + busy nearby transit: two observed facts side by side, never a claim of cause.
    for (const e of c.events('sports', 'concert')) {
      const p = at(e, c), v = c.store.entities.get('venues:' + e.props.venue); const cap = Number(v?.props.capacity) || 0; if (!p || cap < 4000) continue; const on = isOn(e, c.now), soon = !!e.start && e.start - c.now > 0 && e.start - c.now < 90 * MIN, out = !!e.start && c.now - e.start > 2 * H && c.now - e.start < 3.6 * H; if (!on && !soon && !out) continue;
      const near = c.store.entityIndex.near(p.lat, p.lon, 1100).map((x) => x.v).filter((x) => ['subway', 'lightrail', 'commuter', 'bus'].includes(x.kind)), full = near.filter((x) => /STANDING|FULL|CRUSHED/.test(String(x.props.occupancy)));
      c.emit({ id: `crowd:${e.id}`, kind: 'sports', text: `${e.title} at ${e.place ?? v?.label}${on ? ' is under way' : soon ? ` starts at ${T(e.start!)}` : ''}.`, certainty: 'observed', ...p, weight: on ? 0.8 : 0.7, evidence: [e] });
      if (near.length >= 5 && full.length >= 2) c.emit({ id: `crowdT:${e.id}`, kind: 'transit', text: `${plural(near.length, 'transit vehicle')} within 1.1 km of ${e.place ?? v?.label}, ${full.length} standing-room or full, while ${e.title} ${on ? 'is on' : soon ? 'is about to start' : 'lets out'}.`, certainty: 'correlation', ...p, weight: 0.85, evidence: [e, ...full] });
    } } },
  { id: 'closure-delay', run(c) {
    const cl = c.events('road-closure', 'traffic').filter((e) => e.lat != null && (!e.start || e.start < c.now) && (!e.end || e.end > c.now)), segs = c.entities('roadsegment').filter((e) => typeof e.props.ratio === 'number' && (e.props.ratio as number) < 0.5), al = c.events('transit-alert').filter((e) => e.lat != null && /traffic|detour|construction|closure/i.test(e.title) && c.now - e.t < 4 * H);
    for (const e of cl) { const s = segs.filter((x) => distM(x.lat, x.lon, e.lat!, e.lon!) < 900); if (s.length >= 2) c.emit({ id: `jam:${e.id}`, kind: 'traffic', text: `Slow traffic within 900 m of ${e.title.replace(/\.$/, '')}.`, certainty: 'correlation', lat: e.lat, lon: e.lon, weight: 0.75, evidence: [e, ...s] }); const a = al.filter((x) => distM(x.lat!, x.lon!, e.lat!, e.lon!) < 700)[0]; if (a) c.emit({ id: `det:${e.id}`, kind: 'traffic', text: `${a.title.replace(/\.$/, '')}; ${e.title.replace(/\.$/, '')} is in effect nearby.`, certainty: 'correlation', lat: e.lat, lon: e.lon, weight: 0.65, evidence: [e, a] }); }
    const bus = c.events('transit-alert').filter((e) => /due to (heavy )?traffic/i.test(e.title) && c.now - e.t < 3 * H), b = c.baseline('trafficAlerts', bus.length); if (bus.length >= 4) c.emit({ id: 'bus-traffic', kind: 'transit', text: `Traffic is delaying ${plural(bus.length, 'bus route')}${b.n > 60 && bus.length > b.mean + 2 * b.sd ? ', more than usual' : ''}.`, certainty: 'observed', weight: 0.6, evidence: bus }); } },
  { id: 'rail-trouble', run(c) {
    for (const [r, name] of Object.entries(LINE)) { const a = c.events('transit-alert').filter((e) => e.severity >= 2 && new RegExp(name.replace(/ Line( .)?$/, ''), 'i').test(e.title) && (!e.start || e.start < c.now) && c.now - Math.max(e.t, e.start ?? 0) < 8 * H)[0], tr = c.entities('subway', 'lightrail').filter((e) => e.props.route === r && c.now - e.t < 3 * MIN); const b = c.baseline('trains:' + r, tr.length); if (a && b.n > 120 && tr.length < b.mean - 2 * b.sd && tr.length > 0) c.emit({ id: 'thin:' + r, kind: 'transit', text: `Only ${plural(tr.length, 'train')} reporting on the ${name}, against a recent norm of ${Math.round(b.mean)}, during: ${a.title.replace(/\.$/, '')}.`, certainty: 'correlation', lat: a.lat, lon: a.lon, weight: 0.85, evidence: [a] }); } } },
  { id: 'storm', run(c) {
    const w = c.env('weather'); if (!w) return; const alerts = c.events('weather-alert').filter((e) => e.source === 'nws-alerts' && (!e.end || e.end > c.now)), rough = (w.gustMps ?? 0) > 17 || (w.precipMmH ?? 0) > 5 || (w.snowMmH ?? 0) > 5 || w.wx === 'thunder'; const ferry = c.events('transit-alert').filter((e) => /ferry/i.test(e.title) && /cancel|suspend/i.test(e.title + (e.detail ?? '')) && c.now - e.t < 24 * H), out = c.events('power-outage').filter((e) => !e.end || e.end > c.now), tree = c.events('311').filter((e) => /tree/i.test(e.title) && /fall|down|emerg|hazard|limb/i.test(e.title) && c.now - e.t < 12 * H), flood = c.events('311').filter((e) => /flood|catch ?basin|sewer/i.test(e.title) && c.now - e.t < 12 * H);
    const bits = [ferry.length && `${plural(ferry.length, 'ferry cancellation')}`, out.length && `${plural(out.length, 'power outage report')}`, tree.length >= 3 && `${plural(tree.length, 'fallen-tree report')}`, flood.length >= 3 && `${plural(flood.length, 'flooding or drain report')}`].filter(Boolean) as string[];
    if ((rough || alerts.length) && bits.length >= 1) c.emit({ id: 'storm', kind: 'weather', text: `${alerts[0] ? alerts[0].title.replace(/\.$/, '') : w.text ?? 'Rough weather'} coincides with ${bits.join(', ').replace(/, ([^,]*)$/, ' and $1')}.`, certainty: 'correlation', weight: 0.95, evidence: [...alerts, ...ferry, ...out, ...tree.slice(0, 4), ...flood.slice(0, 3)] });
    if ((w.gustMps ?? 0) > 13.4) { const tk = c.entities('aircraft').filter((a) => Number(a.alt) < 600 && a.props.onGround !== true && distM(a.lat, a.lon, 49.1939, -123.184) < 18000), rw = c.env('runways'), rws = rw ? [...new Set([...(rw.arrivals ?? []), ...(rw.departures ?? [])])] : []; c.emit({ id: 'wind', kind: 'weather', text: `Gusts to ${Math.round(w.gustMps * 3.6)} km/h${rws.length && tk.length ? `. YVR traffic is using runway${rws.length > 1 ? 's' : ''} ${rws.join(', ')}` : ''}.`, certainty: rws.length && tk.length ? 'correlation' : 'observed', lat: 49.1939, lon: -123.184, weight: 0.6, evidence: tk.slice(0, 4), sources: ['weather-now'] }); }
    if (w.tempC != null) { const n = c.env('normals'); if (n?.recordHighC != null && w.tempC >= n.recordHighC - 1) c.emit({ id: 'rec-hi', kind: 'weather', text: `${F(w.tempC)}° is within reach of the record high for today, ${F(n.recordHighC)}° in ${n.recordHighYear}.`, certainty: 'observed', weight: 0.85, sources: ['weather-now', 'climate-normals'] }); else if (n?.recordLowC != null && w.tempC <= n.recordLowC + 1) c.emit({ id: 'rec-lo', kind: 'weather', text: `${F(w.tempC)}° is within reach of the record low for today, ${F(n.recordLowC)}° in ${n.recordLowYear}.`, certainty: 'observed', weight: 0.85, sources: ['weather-now', 'climate-normals'] }); else if (n?.highC != null && w.tempC > n.highC + 5.5) c.emit({ id: 'warm', kind: 'weather', text: `${F(w.tempC)}°, ${Math.round(w.tempC - n.highC)}° above the normal high for ${vanDayLong(c.now).replace(/^\w+, /, '')}.`, certainty: 'observed', weight: 0.5, lat: 49.2827, lon: -123.1207, sources: ['weather-now', 'climate-normals'] }); } } },
  { id: 'tide', run(c) {
    const t = c.env('tide'); if (!t?.levelM) return; const g = c.entities('gauge').find((e) => e.source === 'dfo-tides'), p = { lat: 49.2863, lon: -123.0997 }, nx = (t.next ?? []).find((x: any) => x.t > c.now); if (t.floodStageM && t.levelM > t.floodStageM - 0.15) c.emit({ id: 'flood', kind: 'harbor', text: `Burrard Inlet is ${t.levelM >= t.floodStageM ? 'above' : 'within 15 cm of'} minor flood stage at ${t.levelM.toFixed(1)} m.`, certainty: 'observed', ...p, weight: 0.95, evidence: g ? [g] : [] }); else if (Math.abs(t.surgeM ?? 0) > 0.28) c.emit({ id: 'surge', kind: 'harbor', text: `The inlet is running ${Math.abs(t.surgeM).toFixed(1)} m ${t.surgeM > 0 ? 'above' : 'below'} the predicted tide.`, certainty: 'observed', ...p, weight: 0.55, evidence: g ? [g] : [] });
    if (nx && nx.t - c.now < 35 * MIN) c.emit({ id: 'turn:' + nx.t, kind: 'harbor', text: `${nx.type === 'H' ? 'High' : 'Low'} tide in the inlet at ${T(nx.t)}, ${nx.m.toFixed(1)} m.`, certainty: 'observed', ...p, weight: 0.45, evidence: g ? [g] : [], expires: nx.t + 5 * MIN }); } },
  { id: 'aircraft', run(c) {
    for (const a of c.entities('aircraft')) { const ty = String(a.props.type ?? ''), d = distM(a.lat, a.lon, 49.1939, -123.184), vr = Number(a.props.vr ?? 0); if (!ty || d > 60000 || a.props.onGround === true || Number(a.alt) > 3000) continue; const big = /^(A38|B74|A34|MD11|A225|A124)/.test(ty), odd = !big && !ORDINARY.test(ty); if (!(big || odd) || vr > 1.5) continue; c.emit({ id: 'rare:' + a.id, kind: 'air', text: `${/^[AEIOU]/.test(String(a.props.typeName ?? ty)) ? 'An' : 'A'} ${a.props.typeName ?? ty}${a.props.airline ? ` of ${a.props.airline}` : ''}${a.props.from ? ` from ${a.props.from}` : ''} is low near Vancouver${vr < -1.5 && d < 40000 ? ', descending' : ''}.`, certainty: 'observed', lat: a.lat, lon: a.lon, weight: big ? 0.8 : 0.55, evidence: [a] }); }
    const air = c.entities('aircraft').filter((a) => distM(a.lat, a.lon, 49.1939, -123.184) < 60000), r = c.env('runways'); if (r?.arrivals?.length) c.emit({ id: 'rwy:' + r.arrivals.join('/') + '>' + (r.departures ?? []).join('/'), kind: 'air', text: `YVR is landing on runway ${r.arrivals.join(' and ')}${r.departures?.length ? ` and departing ${r.departures.join(' and ')}` : ''}, judging by tracks.`, certainty: 'inferred', lat: 49.1939, lon: -123.184, weight: 0.42, evidence: air.slice(0, 3) }); const b = c.baseline('air', air.length); if (b.n > 240 && air.length > b.mean + 2.4 * b.sd && air.length > 25) c.emit({ id: 'airbusy', kind: 'air', text: `${air.length} aircraft within 60 km of YVR, busier than usual for the past hours.`, certainty: 'observed', lat: 49.1939, lon: -123.184, weight: 0.5, evidence: air.slice(0, 3) }); } },
  { id: 'vessels', run(c) {
    for (const v of c.entities('vessel')) { const k = String(v.props.class ?? ''); if (!['cruise', 'container', 'tanker', 'cargo', 'research', 'passenger'].includes(k) || Number(v.props.length ?? 0) < 70) continue; const inner = v.lon < -70.98 && v.lat > 42.32 && v.lat < 42.40, key = 'inner:' + v.id; if (inner && (v.speed ?? 0) > 1) { const first = !c.seenBefore(key, 5 * H); if (first) c.emit({ id: key, kind: 'harbor', text: `${/^[aeiou]/.test(k) ? 'An' : 'A'} ${k} ship, ${v.label}, is in the inner harbor${v.props.length ? `, ${Math.round(Number(v.props.length))} m long` : ''}.`, certainty: 'observed', lat: v.lat, lon: v.lon, weight: k === 'cruise' ? 0.85 : 0.65, evidence: [v], expires: c.now + 2 * H }); } } } },
  { id: 'clusters', run(c) {
    const day = c.events('311').filter((e) => e.lat != null && c.now - e.t < 6 * H); const by = new Map<string, CityEvent[]>(); for (const e of day) { const k = e.title.split(/[,:]/)[0].trim(); by.set(k, [...(by.get(k) ?? []), e]); } const wx = c.env('weather');
    for (const [k, l] of by) { if (l.length < 5 || /park(ing|ed)|litter|trash|bulk|general|needle/i.test(k)) continue; const g = knot(l); if (g.length >= 5) { const p = mid(g), rough = (wx?.gustMps ?? 0) > 15 || (wx?.precipMmH ?? 0) > 2; c.emit({ id: `k311:${k}`, kind: '311', text: `${g.length} “${k.toLowerCase()}” requests within 600 m${hoodOf(p.lat, p.lon) ? ` in ${hoodOf(p.lat, p.lon)}` : ''} over six hours.${rough && /tree|flood|water|drain|sewer|light/i.test(k) ? ' The weather may be the reason.' : ''}`, certainty: rough && /tree|flood|water|drain|sewer|light/i.test(k) ? 'inferred' : 'observed', ...p, weight: 0.5 + Math.min(0.3, g.length * 0.02), evidence: g }); } }
    const el = c.events('elevator-outage').filter((e) => e.lat != null && (!e.start || e.start < c.now) && (!e.end || e.end > c.now)); const g = knot(el, 250); if (g.length >= 3) c.emit({ id: 'lift', kind: 'transit', text: `${g.length} elevators or escalators out of service at ${g[0].place ?? 'one station'}.`, certainty: 'observed', ...mid(g), weight: 0.55, evidence: g }); } },
  { id: 'construction', run(c) {
    const s = c.events('permit', 'development').filter((e) => e.lat != null && c.now - e.t < 4 * 86400e3 && (Number(e.props.value) > 2e6 || /under construction/i.test(String(e.props.status)))).sort((a, b) => Number(b.props.value ?? 0) - Number(a.props.value ?? 0))[0]; if (s) c.emit({ id: 'build:' + s.id, kind: 'development', text: `${s.title.replace(/\.$/, '')}.`, certainty: 'observed', lat: s.lat, lon: s.lon, t: s.t, weight: 0.45, evidence: [s] }); } },
  { id: 'sky', run(c) {
    for (const e of c.events('satellite-pass')) if (e.start && e.start - c.now < 25 * MIN && (e.end ?? e.start) > c.now && /ISS|space station/i.test(e.title) && !/unseen|not visible|daylight/i.test(e.title)) { const w = c.env('weather'), clear = (w?.cloud ?? 1) < 0.5; c.emit({ id: 'iss:' + e.id, kind: 'sky', text: `${e.title.replace(/\.$/, '')}${/\d:\d\d/.test(e.title) ? '' : ` at ${T(e.start)}`}. ${clear ? 'The sky is clear enough to see it' : 'Cloud may hide it'}.`, certainty: 'inferred', lat: 49.2827, lon: -123.1207, weight: 0.75, evidence: [e], sources: ['weather-now'] }); }
    const a = c.env('aurora'); if (a?.kp >= 6) c.emit({ id: 'aurora', kind: 'sky', text: `Geomagnetic storm: Kp ${a.kp}. Aurora is possible low in the north if skies are dark and clear.`, certainty: 'inferred', weight: 0.9, sources: ['space-weather'] }); const q = c.events('earthquake').find((e) => c.now - e.t < 24 * H && /felt|New England|Massachusetts|New Hampshire|Maine/i.test(e.title + (e.place ?? ''))); if (q) c.emit({ id: 'quake:' + q.id, kind: 'earth', text: q.title, certainty: 'observed', lat: q.lat, lon: q.lon, t: q.t, weight: 0.7, evidence: [q] }); } },
  { id: 'bikes', run(c) {
    const b = c.entities('bikeshare').filter((e) => e.props.capacity != null), n = b.reduce((s, e) => s + (Number(e.props.bikes) || 0), 0); if (b.length < 100) return; const empty = b.filter((e) => !(Number(e.props.bikes) > 0) && Number(e.props.capacity) > 6), s = c.baseline('bikesOut', n); void n; const zone = knot(empty as any, 700) as unknown as Entity[]; if (zone.length >= 6) c.emit({ id: 'bikes-empty', kind: 'streets', text: `${zone.length} Mobi docks are empty around ${zone[0].label.split(/ at | - | \//)[0]}.`, certainty: 'observed', ...mid(zone), weight: 0.4, evidence: zone }); if (s.n > 200 && n < s.mean - 3 * s.sd) c.emit({ id: 'bikes-out', kind: 'streets', text: `About ${Math.round((s.mean - n) / 10) * 10} more Mobi bikes than usual are out on the streets.`, certainty: 'inferred', weight: 0.45, sources: ['mobi'], lat: 49.2827, lon: -123.1207 }); } },
  { id: 'whales', run(c) { for (const e of c.events('wildlife')) if (/right whale/i.test(e.title) && c.now - e.t < 36 * H) { const sh = c.entities('vessel').filter((v) => e.lat != null && distM(v.lat, v.lon, e.lat!, e.lon!) < 15000 && Number(v.props.length) > 60); c.emit({ id: 'whale:' + e.id, kind: 'nature', text: sh.length ? `${e.title.replace(/\.$/, '')}; ${plural(sh.length, 'large ship')} within 15 km.` : e.title, certainty: sh.length ? 'correlation' : 'observed', lat: e.lat, lon: e.lon, t: e.t, weight: 0.65, evidence: [e, ...sh] }); } } },
  { id: 'bunching', run(c) {
    // Two buses of one route closing on each other, from the stop they both still have ahead.
    // A pair is named only once -- the lead trip is the id -- and the worst four are kept, since
    // a busy afternoon produces a dozen and they all say the same thing.
    const now = c.now, buses = c.entities('bus');
    const byVehicle = new Map(buses.map((b) => [String(b.props.vehicle ?? ''), b]));
    // Two of these at a time. On a weekday afternoon the network produces twenty, and a feed
    // that is nothing but bus pairs has stopped being a feed. The nearest to the middle of the
    // city win, because a pair in Langley is true and not what this view is of.
    const flags = bunching.filter((b) => b.state === 'now' && b.eta - now < 25 * MIN)
      .map((f) => ({ f, a: byVehicle.get(f.leadVehicle ?? '') }))
      .filter((x): x is { f: typeof x.f; a: Entity } => !!x.a)
      .sort((x, y) => distM(x.a.lat, x.a.lon, CENTER.lat, CENTER.lon) - distM(y.a.lat, y.a.lon, CENTER.lat, CENTER.lon))
      .slice(0, 2);
    for (const { f, a } of flags) {
      const b = byVehicle.get(f.followVehicle ?? '');
      const where = shortStop(f.stop), gap = Math.max(1, Math.round(f.headway / 60)), book = Math.round(f.scheduled / 60);
      c.emit({
        id: 'bunch:' + f.route + '/' + f.dir + '/' + f.lead, kind: 'transit',
        text: `Two ${a.label.toLowerCase()} buses are ${plural(gap, 'minute')} apart${where ? ` approaching ${where}` : ''}, on a ${book}-minute headway.`,
        certainty: 'observed', lat: a.lat, lon: a.lon, weight: 0.44 + Math.min(0.14, (book - gap) / 90),
        evidence: b ? [a, b] : [a], expires: now + 12 * MIN,
      });
    }
    const nowN = bunching.filter((x) => x.state === 'now').length, soon = bunching.filter((x) => x.state === 'likely').length;
    const b = c.baseline('bunched', nowN);
    if (nowN >= 4 && b.n > 120 && nowN > b.mean + 2 * b.sd) c.emit({ id: 'bunch-many', kind: 'transit', text: `${plural(nowN, 'pair')} of buses are running together across the network, more than usual${soon ? `, and ${soon} more are closing` : ''}.`, certainty: 'observed', weight: 0.5, lat: CENTER.lat, lon: CENTER.lon, sources: ['translink-trips'], expires: now + 10 * MIN });
  } },
  { id: 'rhythm', run(c) { const d = bostonDate(c.now); const tr = c.entities('subway', 'lightrail', 'commuter', 'bus', 'silverline', 'ferry').filter((e) => c.now - e.t < 4 * MIN); if (tr.length > 300) { const full = tr.filter((e) => /STANDING|FULL|CRUSHED/.test(String(e.props.occupancy))).length; if (full >= 25) c.emit({ id: 'rush:' + d, kind: 'transit', text: `${tr.length} TransLink vehicles in service; ${full} report standing room only.`, certainty: 'observed', weight: 0.48, lat: 42.3523, lon: -71.0552, evidence: tr.slice(0, 2) }); } } },
];
