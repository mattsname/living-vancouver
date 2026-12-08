import { defineAdapter, ts } from '../../core/adapter.ts';
import { inBounds, type Entity } from '../../../../shared/model.ts';

interface Stop { station?: string; code?: string; estimated?: string; scheduled?: string; diffMin?: number }
interface Train {
  lat?: number; lng?: number; speed?: number; direction?: number; poll?: string;
  departed?: boolean; arrived?: boolean; from?: string; to?: string; instance?: string; times?: Stop[];
}

const TITLE = (s: string) => s.replace(/\w\S*/g, (w) => w[0] + w.slice(1).toLowerCase());

/**
 * VIA Rail trains, from the tracker that feeds viarail.ca. Open, no key, positions updated
 * every couple of minutes from a cellular link on the train, which VIA's own advisory warns
 * is not always available.
 *
 * Only one VIA service reaches here: the Canadian, trains 1 and 2, Toronto to Vancouver three
 * times a week each way, in and out of Pacific Central. So this is usually empty, and
 * occasionally has the longest passenger train in the country arriving two days late.
 */
export default defineAdapter({
  id: 'via-rail',
  intervalMs: 60e3,
  staleAfterMs: 15 * 60e3,
  async poll(ctx) {
    const d = await ctx.json<Record<string, Train>>('https://tsimobile.viarail.ca/data/allData.json', { timeoutMs: 30e3 });
    const now = Date.now(), out: Entity[] = [];
    for (const [key, x] of Object.entries(d)) {
      if (x.lat == null || x.lng == null || x.arrived || !x.departed) continue;
      // a pad, so it exists on approach rather than appearing at the city line
      if (!inBounds(x.lat, x.lng, 0.3)) continue;
      const t = ts(x.poll) ?? now; if (now - t > 60 * 60e3) continue;
      const num = key.split(' ')[0];
      // the next station it has not reached, and how late it is getting there
      const next = (x.times ?? []).find((s) => (ts(s.estimated) ?? 0) > now);
      out.push({
        id: 'via-rail:' + key, kind: 'amtrak', source: 'via-rail', basis: 'observed',
        label: `VIA ${num}${/^[12]$/.test(num) ? ' the Canadian' : ''}`,
        lat: x.lat, lon: x.lng, heading: x.direction,
        speed: x.speed != null ? x.speed / 3.6 : undefined,   // the feed is km/h, entities are m/s
        t, expires: now + 20 * 60e3,
        props: {
          color: '#ffcd00', operator: 'VIA Rail', train: num,
          from: x.from ? TITLE(x.from) : undefined, to: x.to ? TITLE(x.to) : undefined,
          next: next?.station, late: next?.diffMin || undefined, departedOn: x.instance,
        },
      });
    }
    ctx.setEntities(out);
  },
});
