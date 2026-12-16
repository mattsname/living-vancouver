import { csv, defineAdapter } from '../../core/adapter.ts';
import { inBounds, type Entity, type EntityKind } from '../../../../shared/model.ts';
import { unzip, vehiclePositions } from './_gtfs.ts';
import { propsForTrip } from './_reliability.ts';
import { boatKey, transitBoats } from '../sea/_ais.ts';

const RT = 'https://gtfsapi.translink.ca/v3/gtfsposition';
const STATIC = 'https://gtfs-static.translink.ca/gtfs/google_transit.zip';
/** GTFS route_type, plus 715 for the demand-responsive service (HandyDART) in the extended set. */
const KIND: Record<number, EntityKind> = { 0: 'lightrail', 1: 'subway', 2: 'commuter', 3: 'bus', 4: 'ferry', 715: 'shuttle' };
const OCC = ['EMPTY', 'MANY_SEATS_AVAILABLE', 'FEW_SEATS_AVAILABLE', 'STANDING_ROOM_ONLY', 'CRUSHED_STANDING_ROOM_ONLY', 'FULL', 'NOT_ACCEPTING_PASSENGERS'];
interface Route { name: string; short?: string; color?: string; kind: EntityKind }

/** Everything TransLink runs: the three SkyTrain lines, the SeaBus, West Coast Express and
 *  232 bus routes. Positions come from GTFS-realtime; the names, colours and what sort of
 *  vehicle each route is come from the static feed, which needs no key and changes rarely. */
export default defineAdapter({
  id: 'translink-vehicles',
  // The feed itself refreshes every 30 s, so asking faster only burns the daily quota. TransLink
  // does not publish a limit in its headers; if the key starts refusing, lengthen this first.
  intervalMs: 30e3,
  staleAfterMs: 150e3,
  requires: ['TRANSLINK_API_KEY'],
  async poll(ctx) {
    const key = ctx.secret('TRANSLINK_API_KEY')!;   // `requires` above guarantees it
    let routes = ctx.cacheGet<Record<string, Route>>('routes');
    if (!routes) {
      const zip = await ctx.buffer(STATIC, { timeoutMs: 120e3 });
      const f = unzip(zip, ['routes.txt']);
      routes = {};
      for (const r of csv(f['routes.txt'] ?? '')) {
        const type = Number(r.route_type);
        routes[r.route_id] = {
          name: r.route_long_name || r.route_short_name, short: r.route_short_name || undefined,
          color: /^[0-9a-f]{6}$/i.test(r.route_color ?? '') ? '#' + r.route_color : undefined,
          kind: KIND[type] ?? 'bus',
        };
      }
      ctx.cacheSet('routes', routes, 24 * 3600e3);
    }

    const d = vehiclePositions(await ctx.buffer(`${RT}?apikey=${encodeURIComponent(key)}`, { timeoutMs: 30e3 }));
    const now = Date.now(), out: Entity[] = [];
    for (const v of d.vehicles) {
      const t = v.t ?? d.t; if (!t || now - t > 10 * 60e3) continue;
      // half the fleet is out in Surrey, Burnaby and beyond, well outside the frame
      if (!inBounds(v.lat, v.lon)) continue;
      const r = routes[v.route ?? ''], kind = r?.kind ?? 'bus';
      // a SeaBus is also an AIS target; let the vessel layer know not to draw it twice
      if (kind === 'ferry' && v.label) transitBoats.set(boatKey(v.label), t);
      out.push({
        id: 'translink-vehicles:' + v.id, kind, source: 'translink-vehicles', basis: 'observed',
        // GTFS zero-pads the short name ("023"); nobody calls it that
        label: r ? (kind === 'bus' ? `Route ${(r.short ?? r.name).replace(/^0+(?=\d)/, '')}` : r.name) : 'TransLink',
        lat: v.lat, lon: v.lon, heading: v.bearing, speed: v.speed, t, expires: now + 5 * 60e3,
        props: {
          // the GTFS route_id, which is what shapes.json is keyed by so a vehicle can snap to its line
          route: v.route, color: r?.color, name: r?.short ?? r?.name, vehicle: v.label, trip: v.trip, stop: v.stop,
          status: v.status, occupancy: v.occupancy != null ? OCC[v.occupancy] : undefined,
          // how late it is and whether it is closing on the bus in front, from the trip-update
          // feed that `translink-trips` reads. Absent when that feed has nothing on this trip.
          ...propsForTrip(v.trip, v.label, now),
        },
      });
    }
    ctx.setEntities(out);
  },
});
