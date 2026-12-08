import { defineAdapter, ts } from '../../core/adapter.ts';
import { inBounds, type Entity } from '../../../../shared/model.ts';

const BASE = 'https://data.lime.bike/api/partners/v2/gbfs/vancouver_bc';

/**
 * Lime's loose fleet (GBFS 2.2): about 1,500 of them, all inside the frame, and at the moment
 * all scooters. The feed declares bicycle types as well, so if Lime puts bikes back on the
 * street they will appear here without anything changing; there simply are none today.
 *
 * Dockless, so there is nothing to show but the vehicles themselves. They are drawn only when
 * the camera is close, or fifteen hundred dots bury the city.
 */
export default defineAdapter({
  id: 'lime',
  intervalMs: 90e3,
  staleAfterMs: 15 * 60e3,
  async poll(ctx) {
    let types = ctx.cacheGet<Record<string, { form: string; name?: string }>>('types');
    if (!types) {
      const vt = await ctx.json<any>(`${BASE}/vehicle_types`);
      types = {};
      for (const v of vt.data?.vehicle_types ?? []) types[String(v.vehicle_type_id)] = { form: v.form_factor, name: v.name };
      ctx.cacheSet('types', types, 12 * 3600e3);
    }
    const d = await ctx.json<any>(`${BASE}/free_bike_status`), feed = ts(d.last_updated) ?? Date.now();
    const out: Entity[] = [];
    for (const v of d.data?.bikes ?? []) {
      if (v.is_disabled || v.is_reserved || v.lat == null || !inBounds(v.lat, v.lon)) continue;
      const kind = types![String(v.vehicle_type_id)]?.form ?? 'scooter';
      const range = typeof v.current_range_meters === 'number' ? v.current_range_meters : undefined;
      out.push({
        id: 'lime:' + v.bike_id, kind: 'bikeshare', source: 'lime', basis: 'observed',
        label: kind === 'scooter' ? 'Lime scooter' : kind === 'bicycle' ? 'Lime bike' : 'Lime ' + kind,
        lat: v.lat, lon: v.lon, t: v.last_reported > 1e9 ? ts(v.last_reported)! : feed, expires: Date.now() + 20 * 60e3,
        props: {
          form: kind, operator: 'Lime', url: 'https://www.li.me/',
          // the feed gives range left in metres; kilometres is what a rider thinks in
          rangeKm: range !== undefined ? Math.round(range / 100) / 10 : undefined,
        },
      });
    }
    if (!out.length) throw new Error('no Lime vehicles in feed');
    ctx.setEntities(out);
  },
});
