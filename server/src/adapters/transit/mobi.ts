import { defineAdapter, ts } from '../../core/adapter.ts';
import { inBounds, type Entity } from '../../../../shared/model.ts';

const BASE = 'https://gbfs.kappa.fifteen.eu/gbfs/2.2/mobi/en';
type Info = [id: string, name: string, lat: number, lon: number, capacity: number];

/**
 * Mobi by Rogers docks (GBFS 2.2). 262 stations, all of them inside the frame: it is a
 * Vancouver system and nothing else.
 *
 * Mobi does not fill in num_ebikes_available, the field most GBFS consumers read, so a station
 * with ten electric bikes reports zero of them there. The real count is in
 * vehicle_types_available, broken down by vehicle type, and that is what this reads: 262
 * electric-assist bikes across the city that would otherwise be invisible.
 *
 * free_bike_status is not read. It lists 2,103 bikes, but 2,046 of those carry a station_id and
 * are simply the docked ones counted twice; the 43 genuinely loose and available bikes are not
 * worth the risk of double counting the rest.
 */
export default defineAdapter({
  id: 'mobi',
  intervalMs: 60e3,
  staleAfterMs: 10 * 60e3,
  async poll(ctx) {
    let info = ctx.cacheGet<Info[]>('stations');
    let electric = ctx.cacheGet<string[]>('electric');
    if (!info || !electric) {
      const [si, vt] = await Promise.all([ctx.json<any>(`${BASE}/station_information.json`), ctx.json<any>(`${BASE}/vehicle_types.json`)]);
      info = si.data.stations.map((s: any): Info => [s.station_id, s.name, s.lat, s.lon, s.capacity]);
      electric = (vt.data.vehicle_types ?? []).filter((v: any) => v.propulsion_type !== 'human').map((v: any) => String(v.vehicle_type_id));
      ctx.cacheSet('stations', info, 6 * 3600e3); ctx.cacheSet('electric', electric, 6 * 3600e3);
    }
    const s = await ctx.json<any>(`${BASE}/station_status.json`);
    const by = new Map<string, any>(s.data.stations.map((x: any) => [x.station_id, x])), feed = ts(s.last_updated) ?? Date.now();
    const out: Entity[] = [];
    for (const [id, name, lat, lon, capacity] of info!) {
      const x = by.get(id); if (!x || !x.is_installed || !lat || !inBounds(lat, lon)) continue;
      const types: { vehicle_type_id: string; count: number }[] = x.vehicle_types_available ?? [];
      const ebikes = types.filter((v) => electric!.includes(String(v.vehicle_type_id))).reduce((a, v) => a + (v.count || 0), 0);
      const t = x.last_reported > 1e9 ? ts(x.last_reported)! : feed, shut = !x.is_renting && !x.is_returning;
      out.push({
        id: 'mobi:' + id, kind: 'bikeshare', source: 'mobi', label: name, lat, lon, t, basis: 'observed', expires: Date.now() + 15 * 60e3,
        props: {
          bikes: x.num_bikes_available, ebikes, docks: x.num_docks_available, capacity,
          status: shut ? 'Out of service' : !x.is_renting ? 'Returns only' : !x.is_returning ? 'Rentals only' : undefined,
          operator: 'Mobi by Rogers', url: 'https://www.mobibikes.ca/',
        },
      });
    }
    if (!out.length) throw new Error('no Mobi stations in feed');
    ctx.setEntities(out);
  },
});
