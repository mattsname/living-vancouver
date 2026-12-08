import { defineAdapter, type AdapterContext } from '../../core/adapter.ts';
import type { CityEvent, Entity } from '../../../../shared/model.ts';
import { readings } from './_readings.ts';

/** Fisheries and Oceans Canada, Integrated Water Level System. Open, no key. */
const IWLS = 'https://api-iwls.dfo-mpo.gc.ca/api/v1/stations';
const r = (v: number, n = 2) => Math.round(v * 10 ** n) / 10 ** n;
const iso = (t: number) => new Date(t).toISOString().slice(0, 19) + 'Z';
const KN = 1.943844; // m/s to knots, which is how a current is read at sea

interface Point { eventDate: string; value: number }
const series = (ctx: AdapterContext, id: string, code: string, from: number, to: number) =>
  ctx.json<Point[]>(`${IWLS}/${id}/data?time-series-code=${code}&from=${iso(from)}&to=${iso(to)}`, { timeoutMs: 45e3 });
const at = (p: Point[] | undefined, t: number) => {
  if (!p?.length) return undefined;
  let best: Point | undefined;
  for (const x of p) { const d = Date.parse(x.eventDate); if (d <= t && (!best || d > Date.parse(best.eventDate))) best = x; }
  return best;
};

/**
 * The tide at Vancouver (DFO station 07735, on the downtown waterfront).
 *
 * Levels are metres above chart datum, which here is the lowest normal tide, so the number is
 * always positive and runs about 0 to 5 m over a cycle. That is not the same zero as the NOAA
 * stations this replaced, which used mean lower low water.
 */
const tide = defineAdapter({
  id: 'dfo-tides',
  intervalMs: 6 * 60e3,
  staleAfterMs: 60 * 60e3,
  async poll(ctx) {
    const STATION = '5cebf1de3d0f4a073c4bb943', now = Date.now();
    const [obs, pred, hilo] = await Promise.all([
      series(ctx, STATION, 'wlo', now - 3 * 3600e3, now),
      series(ctx, STATION, 'wlp', now - 6 * 3600e3, now + 42 * 3600e3),
      series(ctx, STATION, 'wlp-hilo', now - 6 * 3600e3, now + 42 * 3600e3),
    ]);
    const last = obs.at(-1); if (!last) throw new Error('DFO: no observed water level at Vancouver');
    const t = Date.parse(last.eventDate), level = last.value, p = at(pred, t)?.value;

    // hilo gives the turning points but not which is which; a high is higher than its neighbours
    const turns = hilo.map((x, i) => {
      const prev = hilo[i - 1]?.value, next = hilo[i + 1]?.value, ref = prev ?? next;
      return { t: Date.parse(x.eventDate), type: (ref === undefined || x.value >= ref ? 'H' : 'L') as 'H' | 'L', m: r(x.value) };
    });
    const next = turns.filter((x) => x.t > now).slice(0, 5);
    const curve: { t: number; m: number }[] = [];
    for (let x = now - 6 * 3600e3; x <= now + 42 * 3600e3; x += 1800e3) {
      const v = at(pred, x); if (v) curve.push({ t: Math.round(x / 1000) * 1000, m: r(v.value) });
    }
    const highest = Math.max(...turns.filter((x) => x.type === 'H').map((x) => x.m), 0);
    ctx.env('tide', {
      levelM: r(level, 3), predictedM: p === undefined ? undefined : r(p, 3), surgeM: p === undefined ? undefined : r(level - p, 3),
      trend: next[0]?.type === 'H' ? 'rising' : 'falling', next, curve,
      datum: 'chart datum (lowest normal tide)', station: 'DFO 07735 Vancouver',
    }, t, 'observed');
    ctx.setEntities([{
      id: 'dfo-tides:07735', kind: 'gauge', source: 'dfo-tides', basis: 'observed', label: 'Vancouver tide gauge',
      lat: 49.2863, lon: -123.0997, t,
      props: {
        readings: readings([['Water level', level, 'm'], ['Predicted', p, 'm'], ['Difference', p === undefined ? undefined : level - p, 'm']]),
        status: next[0] ? `${next[0].type === 'H' ? 'rising' : 'falling'}, ${next[0].type === 'H' ? 'high' : 'low'} ${r(next[0].m, 1)} m` : undefined,
        url: 'https://tides.gc.ca/en/stations/07735',
      },
    }]);
    // a tide near the top of the fortnightly range is worth saying out loud
    const ev: CityEvent[] = [];
    for (const h of turns) {
      if (h.type !== 'H' || h.t < now || h.t > now + 36 * 3600e3 || h.m < highest - 0.05 || h.m < 4.8) continue;
      ev.push({
        id: `dfo-tides:high-${h.t}`, kind: 'flood', source: 'dfo-tides', basis: 'scheduled',
        title: `High tide of ${r(h.m, 1)} m at Vancouver`, detail: 'Near the top of the range; the seawall and low quays run close to the water.',
        lat: 49.2863, lon: -123.0997, t: now, start: h.t, severity: 0, expires: h.t + 3 * 3600e3, props: { metres: r(h.m, 2) },
      });
    }
    ctx.setEvents(ev);
  },
});

/**
 * The tide running through the Narrows, where Burrard Inlet empties through a gap a few hundred
 * metres wide. DFO measures it at Calamity Point under the Lions Gate and again at the Second
 * Narrows, and predicts both; the predictions carry on when the meters go quiet, which they do.
 */
const currents = defineAdapter({
  id: 'dfo-currents',
  intervalMs: 6 * 60e3,
  staleAfterMs: 60 * 60e3,
  async poll(ctx) {
    const STN = [
      { id: '5cebf1e43d0f4a073c4bc434', name: 'First Narrows', code: '07724', lat: 49.31257, lon: -123.127678 },
      { id: '5dd30650e0fdc4b9b4be6c2d', name: 'Second Narrows', code: '07745', lat: 49.294667, lon: -123.0245 },
    ];
    const now = Date.now(), out: Entity[] = [];
    let strongest: { name: string; mps: number; toward: number } | undefined;
    for (const s of STN) {
      const [os, od, ps, pd] = await Promise.all([
        series(ctx, s.id, 'wcs1', now - 2 * 3600e3, now).catch(() => [] as Point[]),
        series(ctx, s.id, 'wcd1', now - 2 * 3600e3, now).catch(() => [] as Point[]),
        series(ctx, s.id, 'wcsp1', now - 3600e3, now + 12 * 3600e3).catch(() => [] as Point[]),
        series(ctx, s.id, 'wcdp1', now - 3600e3, now + 12 * 3600e3).catch(() => [] as Point[]),
      ]);
      const o = at(os, now), d = at(od, now), pS = at(ps, now), pD = at(pd, now);
      const mps = o?.value ?? pS?.value, toward = d?.value ?? pD?.value;
      if (mps === undefined) continue;
      const t = Date.parse((o ?? pS)!.eventDate), observed = !!o;
      if (!strongest || mps > strongest.mps) strongest = { name: s.name, mps, toward: toward ?? 0 };
      out.push({
        id: 'dfo-currents:' + s.code, kind: 'buoy', source: 'dfo-currents', basis: observed ? 'observed' : 'scheduled',
        label: `${s.name} current`, lat: s.lat, lon: s.lon, t, heading: toward,
        props: {
          readings: readings([['Current', mps, 'm/s'], ['Current', mps * KN, 'kn'], ['Toward', toward, '°'], ['Predicted', pS?.value, 'm/s']]),
          status: `${r(mps * KN, 1)} kn ${toward !== undefined ? (toward > 180 ? 'ebbing' : 'flooding') : ''}`.trim(),
          url: `https://tides.gc.ca/en/stations/${s.code}`,
        },
      });
    }
    if (!out.length) throw new Error('DFO: no current data at either Narrows');
    ctx.setEntities(out);
    if (strongest) ctx.env('harbourCurrent', { mps: r(strongest.mps), knots: r(strongest.mps * KN, 1), towardDeg: strongest.toward, station: strongest.name }, now);
  },
});

export default [tide, currents];
