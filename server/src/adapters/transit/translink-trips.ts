import { defineAdapter } from '../../core/adapter.ts';
import type { CityEvent } from '../../../../shared/model.ts';
import { tripUpdates } from './_gtfs.ts';
import { feed, ingest, trips } from './_reliability.ts';

const RT = 'https://gtfsapi.translink.ca/v3/gtfsrealtime';

/**
 * TransLink's trip updates: for every bus working a trip, the predicted time and the deviation
 * from the timetable at each stop it has left to call at. About 500 trips and 10,000 stop
 * predictions a read, 430 kB of protobuf.
 *
 * It draws nothing by itself. `_reliability.ts` keeps the state, `translink-vehicles` hangs the
 * lateness on each bus, and the recorder writes it down. The one thing it does publish is a
 * cancelled trip, which the position feed cannot tell you about: a bus that is not running has
 * no position, so an absence is all you would otherwise see.
 */
export default defineAdapter({
  id: 'translink-trips',
  intervalMs: 30e3,
  staleAfterMs: 150e3,
  requires: ['TRANSLINK_API_KEY'],
  async poll(ctx) {
    const key = ctx.secret('TRANSLINK_API_KEY')!;
    const d = tripUpdates(await ctx.buffer(`${RT}?apikey=${encodeURIComponent(key)}`, { timeoutMs: 30e3 }));
    ingest(d);
    ctx.log(`${d.trips.length} trips, ${feed.canceled} cancelled, ${trips.size} tracked`);

    const now = Date.now(), out: CityEvent[] = [];
    for (const s of trips.values()) {
      if (!s.canceled || now - s.t > 10 * 60e3) continue;
      out.push({
        id: 'translink-trips:cancel:' + s.trip, kind: 'transit-alert', source: 'translink-trips',
        title: `Trip cancelled on route ${s.route ?? '?'}`,
        detail: 'TransLink has marked this trip as not running today.',
        // severity 0: a couple of dozen of these stand at any moment and they are not news on
        // their own. They exist so a bus that vanished can be explained, and so the recorder
        // can count them; the intelligence layer is what notices an unusual number.
        t: s.t, severity: 0, basis: 'observed', expires: now + 20 * 60e3,
        props: { route: s.route, trip: s.trip, dir: s.dir },
      });
    }
    ctx.setEvents(out);
  },
});
