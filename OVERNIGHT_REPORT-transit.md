# Overnight: transit

Branch `overnight/transit`, worktree `/Users/lng32/lv-transit`. Nothing pushed, nothing deployed,
`vancouver-phase1` and `main` untouched.

Five commits, all local, on top of `6e692e1`:

```
        Test the parts that would be hard to notice were wrong, and write the night down
1301911 Plan a journey, and ask what a closure would do to it
728c159 Show a bus the route it is actually working, and name the ferries
e655831 Write down what the live view throws away
ba0710e Put the buses on the bridge deck instead of in the water   (cherry-picked c1a0d7a)
```

## How to see it

**Already running as I write this**, both detached, so you should be able to just open it:

    http://localhost:5192          API server on 8792, web on 5192

If either has gone, this brings both back — `data/` already holds every baked file, so there is
nothing to rebuild:

```sh
cd /Users/lng32/lv-transit
PORT=8792 npm run dev            # server on 8792, web on 5173; vite proxies /api to $PORT now
open http://localhost:5173
```

Check the port first — `npm run dev` will fail to start if the 8792 server is still alive, which
is the correct behaviour (a second copy must never poll every source twice) but reads like a
crash. `curl -s localhost:8792/api/health` tells you which case you are in.

| Thing | Where |
|---|---|
| A bus's own route | Click any bus. The ribbon and its stops appear; deselect clears them. |
| Lateness and bunching | Same panel, "Schedule" and "Bunching" rows. Layers → "Colour buses by lateness". |
| Bunching in the feed | City activity, bottom left, during service hours. |
| A BC Ferries ship | Click one at Horseshoe Bay or Tsawwassen: route line, next sailings. |
| Journey planner | Rail button 5 (the route glyph), or `lb.app.toggle('journey')`. |
| Disruption simulator | Rail button 6 (the burst glyph) → "What if" / "What happened". |
| The record | `curl -s localhost:8792/api/record \| python3 -m json.tool` |

Screenshots in `shots/`: `route-selected.png` (a route 4 drawn down Granville with its stops),
`ferry-selected.png` (the Queen of Capilano at Horseshoe Bay with her crossing and timetable),
`journey.png`, `disruption.png` (the hatched band across the First Narrows), and
`lateness-colours.png`.

Tests: `npm test` — 59 pass, 13 of them new, covering the protobuf sign fix, the bunching
thresholds, the de-duplication, the idempotent roll-up, the delay model's handover from
placeholder to measured, and a real journey over the baked timetable.

---

## 0. Cherry-pick

`c1a0d7a` from `port` applied clean onto this branch as `ba0710e`. `tools/bake/shapes_gtfs.py`
only — `city/shapes.json` has **not** been rebaked here, so the ambient route ribbons in this
worktree are still the old ones. The new per-trip geometry (task 2) carries the fix already.

---

## 1. Logging — the most important one

`server/src/record/log.ts` and `server/src/record/recorder.ts`, writing `data/transit-log.db`,
a second SQLite file beside `living.db`.

**It fetches nothing of its own.** Every 30 s it reads the store the adapters have already
filled, plus the trip-update state. TransLink's key has a daily quota and the position feed
only refreshes every 30 s, so a recorder that polled again would halve the budget to learn
nothing; reading the store also inherits the frame clipping, the de-duplication between AIS
feeds, and the AIS privacy salt for free.

Trip updates were not being read at all before tonight, so there was no schedule deviation to
record. `translink-trips` reads `gtfsrealtime` on the same 30 s cadence.

### What is recorded

| Table | One row per | Source |
|---|---|---|
| `veh` | distinct bus fix | `translink-vehicles` |
| `tu` | trip whose lateness, next stop or cancellation changed | `translink-trips` |
| `dock` | Mobi dock whose counts changed | `mobi` |
| `micro` | 300 m cell whose loose-vehicle count changed | `lime` and any other dockless feed |
| `ais` | vessel fix more than ~20 m from the last | the AIS adapters |
| `bunch` | pair of buses flagged as closing | derived |

Beside them, `roll_route`, `roll_dock`, `roll_micro` and `roll_sys`: one row per hour, kept for
ever, rebuilt idempotently so the hour in progress can be rolled repeatedly.

Nothing is written twice. `changed()` drops a row whose shape has not moved, with a forced
heartbeat every 10 min so a flat line is still distinguishable from a gap. Dock rows fall about
fifty-fold this way.

### Retention and size

Measured, not estimated, after 43 minutes of running on a Tuesday evening. SQLite's own
`dbstat` page accounting per table, with the daily rate scaled up from the observed span (the
API reports that scale factor so you know when it is extrapolating):

| Table | rows so far | bytes/row | rows/day | MB/day | MB/month |
|---|---:|---:|---:|---:|---:|
| `veh` | 34,536 | 98.7 | 1,093,000 | 108 | 3,236 |
| `tu` | 26,004 | 115.8 | 823,000 | 95 | 2,858 |
| `ais` | 6,206 | 126.7 | 196,000 | 25 | 747 |
| `dock` | 3,713 | 43.0 | 118,000 | 5.1 | 152 |
| `micro` | 3,466 | 39.0 | 110,000 | 4.3 | 128 |
| `bunch` | 890 | 105.9 | 28,000 | 3.0 | 89 |
| all raw | | | | **240** | **7,210** |
| `roll_*` | 1,599 | ~50 | — | 0.08 | **2.4** |

So **about 240 MB a day of raw rows**, and the roll-ups cost under 3 MB a month for ever.
At the default `RECORD_RAW_DAYS=7` the file settles at roughly **1.7 GB**. Three days is 720 MB,
fourteen is 3.4 GB. Halving the sample rate to 60 s roughly halves `veh` and `tu`, which are
85% of it.

Two caveats on those numbers: it was sampled in the evening, so a weekday afternoon will be
higher; and `veh` carries two indexes (`t`, `trip`) that are about a fifth of its bytes and
exist to make the analysis this file is for actually possible.

De-duplication is doing real work: **10,413 rows written from 26,131 offered, 40%**. Dock rows
in particular fall about fifty-fold.

Defaults, all in `.env`:

```
RECORD=1                    # 0 turns the whole thing off
RECORD_DB=transit-log.db
RECORD_INTERVAL_MS=30000
RECORD_RAW_DAYS=7           # raw tables pruned past this; roll-ups never
RECORD_HEARTBEAT_MS=600000
```

`/api/record` reports all of it live, including SQLite's own per-table page accounting rather
than an estimate, and extrapolates the daily rate from however long the run has actually been.

### Running it 24/7

It is in-process, not a separate daemon, for the quota reason above. To deploy: nothing to add
to `compose.yaml` — it starts with the server. Things worth doing before you do:

- Put `data/transit-log.db` in whatever backs up `living.db`, or exclude it deliberately.
- Pick `RECORD_RAW_DAYS` against the disk. See the measured table above.
- `VACUUM` is not run; `wal_checkpoint(TRUNCATE)` runs every 6 hours with the prune.
- A corrupt transit log cannot take the city down: the constructor is inside a try, and a
  failure logs `transit log disabled` and leaves everything else running.

---

## 2. Bus routes from the trip's own shape

`tools/bake/trip_shapes.py` → `data/trip-shapes.json.gz` (3.6 MB), served per-trip by
`/api/trip?id=`, drawn by `web/src/live/route.ts`.

1,066 shapes draped at 30 m spacing with the cherry-picked bridge logic, 63,168 trips mapped to
them, 31,929 stop placements. Route 240 over Lions Gate sits on the deck at 59–64 m.

Why per-shape and not per-route: `city/shapes.json` keeps the four busiest shapes per route and
direction, which is right for a hundred ambient ribbons at once and wrong for one selected bus.
Route 49 publishes fourteen shapes; a bus short-turning at Dunbar Loop drawn against the full
run to Metrotown looks like a bus that has left its route.

The stop list per shape is taken from one representative trip. Checked, not assumed: of the
1,072 shapes that appear in `stop_times.txt`, not one has two distinct stop sequences among its
trips.

**A real bug found on the way.** Clipping a shape to the frame nodes it at every
self-intersection, so route 14 — which doubles back through the UBC loop and is entirely in
frame — came back as three disconnected pieces with the bus's own line broken under it.
Clipping only what actually leaves the frame fixed it: 1,057 of 1,066 shapes are now one line.
**`tools/bake/shapes_gtfs.py` has the same artifact** and I did not touch it, because fixing it
means rebaking `city/shapes.json`, and that file's hash is part of the city version in
`codec.py`. It is a one-line change there when you want it.

---

## 3. Live reliability

`server/src/adapters/transit/_reliability.ts`, surfaced in the vehicle panel, in the fleet
colours, and in the activity feed.

The colour layer ("Layers → Colour buses by lateness") repaints the bus models and their dots
in the same bands. It is a quiet effect at night and most legible a little zoomed out; the
panel readout is the primary surface. At 22:30, of 458 buses in frame, 427 carried a deviation:
316 on time, 84 running early, 23 late, 4 more than ten minutes down, 29 in a flagged pair.

**Lateness.** The trip-update feed gives, per stop, the deviation from the timetable in
seconds. The deviation at a stop whose predicted time has passed is a report of something that
happened — `observed`. One still in the future is TransLink's own forecast — `estimated`. The
two are never shown as the same thing; the panel prints which, and the layer colours are the
same bands.

Two things about the feed worth knowing:

- `stop_sequence` is not always monotonic. Trip 15440379 published sequence 1 with a predicted
  time *later* than sequence 9. The stop a bus is working toward is therefore chosen by
  predicted time, not by sequence.
- A negative deviation is sign-extended to ten varint groups, and the existing protobuf reader
  accumulated that as a float that rounds to a multiple of 2048 — a bus 78 s early came back as
  `1.8446744069e19`. The low 32 bits are exact and are the number. Fixed in `_gtfs.ts`; this
  also affected nothing else, since no other field in either feed is signed.

**Bunching.** For two trips on one route and direction, the gap between their predicted
arrivals at the first stop they *both* still have ahead, against the gap the timetable asks
for. A pair is bunched when that ratio is at or under a third **and** the absolute gap is under
six minutes — the ratio alone called a ten-minute gap on a forty-minute headway "bunched",
which is not what a rider means. "Likely within 15 min" projects the gap forward at the rate it
is closing, from a least-squares fit over the last dozen samples of each trip's deviation.

Sanity check at 22:00: 13–24 pairs flagged network-wide out of ~470 trips, with real stop
names — "Two route 20 buses are 1 minute apart approaching Commercial–Broadway Station @ Bay
2". Late evening makes the ratio easy to hit because headways are long; the thresholds are two
constants in one file and the recorder is now accumulating exactly what is needed to tune them.

---

## 4. BC Ferries

### Identified in the AIS feed

`server/src/adapters/sea/_bcferries.ts`: the published fleet by transmitted name, confirmed by
a Canadian MMSI (MID 316), with aliases for the truncations that actually go out on the air
(the Queen of New Westminster transmits "QUEEN OF NEW WEST"). Matching on a name pattern would
catch *Island Princess* and *Northern Dancer*; matching on a list does not.

Eight on the water at 22:00, with the MMSIs observed:

| Vessel | MMSI | Usual route |
|---|---|---|
| Queen of Capilano | 316001247 | Horseshoe Bay – Snug Cove |
| Queen of Oak Bay | 316001257 | Horseshoe Bay – Departure Bay |
| Queen of Cowichan | 316001251 | Tsawwassen – Duke Point |
| Queen of Alberni | 316001245 | Tsawwassen – Duke Point |
| Queen of New Westminster | 316001255 | Tsawwassen – Swartz Bay |
| Salish Heron | 316047943 | Tsawwassen – Southern Gulf Islands |
| Quinitsa | 316001265 | Buckley Bay – Denman Island |
| Northern Adventure | 316194000 | Prince Rupert – Haida Gwaii |

The route shown beside a ship is her **usual assignment**, labelled as such in the panel. BC
Ferries moves vessels between routes; the position is the only observed thing.

### The two third-party sources

**mdb-690, the GTFS feed — used, with a caveat recorded.**

- Published by Trillium Solutions for BC Ferries at
  `data.trilliumtransit.com/gtfs/bcferries-bc-ca/bcferries-bc-ca.zip`, 76 kB.
- **`feed_info.txt` carries an empty `feed_license` field.** BC Ferries publishes no open-data
  terms. Nothing grants reuse and nothing forbids it.
- Mobility Database's own metadata is CC0, but that covers the catalogue, not the feed.
- Mobility Database notes the feed earned and then lost its Seal of Reliability; the latest
  validation shows no errors and 3 notices. Last fetched 27 Nov 2026; service dates run to
  31 Mar 2027. The copy I took is version "UTC: 26-Nov-2026 18:27".

**Decision I made:** used it, for route geometry, terminals and published departure times only,
taken **once per bake and never polled**, with BC Ferries named in the panel and every number
labelled `scheduled`. Your brief named "the GTFS route shapes alone" as the fallback, so I read
that as covering this. It is reversible with one `rm`: delete `data/bc-ferries.json` and the
ferry panel degrades to a plain vessel. The registry record `bc-ferries-gtfs` states the empty
licence in full so the question is visible rather than buried.

**bc-ferries-api — rejected on terms.**

- MIT-licensed Go, unofficial, no key, actively maintained, and the only public source of live
  sailing **capacity** — which is exactly what task 4 asks for.
- Its data is scraped from `bcferries.com`. That site's `robots.txt` **disallows
  `/routes-fares` and `/seasonal-schedules`** — the pages the capacity and schedule figures
  come from — and asks for `Request-rate: 1/10` with `Visit-time: 0900-1200` UTC. The service
  states it scrapes current conditions every minute.
- So consuming it means consuming data gathered against the publisher's stated crawling terms.
  I did not call it once. Registry record `bc-ferries-community-api`, status `rejected`.

**This is why no capacity figure appears beside a ferry.** If BC Ferries publishes an API, or
grants permission, this is a small adapter away.

### On selecting a ferry

Route line across the water, the next six sailings from the in-frame terminal with crossing
times, and a note saying it is a timetable and that the route is an assignment. Verified
against the Queen of Capilano, whose AIS destination field independently read "HSB To Bowen
Island".

---

## 5. Journey planner

**OpenTripPlanner vs in-house: in-house.** The reasoning is at the top of
`server/src/transit/plan.ts` and in the commit, but briefly: OTP is better at this in every way
that is not this project's problem — street routing, fares, accessibility, bicycles, years of
work. It is also a JVM holding a graph built from GTFS and an OSM extract, roughly 2 GB
resident, started and kept alive beside a server with three runtime dependencies and 169 MB
resident on a box that is also drawing Vancouver. The baked timetable already contains the
answer.

The one thing OTP would genuinely add and this does not have is **street-accurate walking**.
Here a walk is straight-line distance with a 1.35 detour factor, which is close in a grid and
wrong across a park, a rail cut or the water. The panel says so in plain words.

- `tools/bake/timetable.py` → `data/timetable.bin.gz`: a JSON header plus four Int32 columns.
  8,934 stops, 238 routes, 63,237 trips, 1,848,892 calls, 25,119 transfers (24,493 of them
  walks under 180 m that TransLink does not list). 7.7 MB on disk, 35 MB resident.
- Connection Scan over the ~760,000 connections of one service day, built once and cached until
  midnight. Three service days go in with times measured from today's midnight, so a journey
  planned at eleven at night can end at one in the morning.
- Measured: **5 ms** warm, 614 ms on the first call including the timetable load.
- The journey is drawn on the city with each ridden leg following its trip's own baked shape,
  cut between the stop boarded and the stop left — so it crosses the bridge the bus crosses.
- Live buses on it: each transit leg is matched to a live entity by `trip_id` and offers "this
  bus is running now" with its current lateness.

Two costs worth knowing before deploying it: the timetable and the day's connection list are
loaded lazily on the first plan request and then stay resident — about **53 MB on top of the
server's usual 170** — and the connection list is rebuilt once at the first request after local
midnight, which takes roughly a second. Both are the price of answering in five milliseconds
the rest of the time.

### Arrival probability

Two numbers, because a bare percentage is not useful on its own:

- the chance of arriving by the planned minute, as the product of each change holding;
- **the time nine journeys in ten beat**, which is what you would actually leave by.

A change holds when the feeding vehicle's lateness minus the caught vehicle's stays inside the
booked buffer; each is treated as normal with the model's median as centre and
`(p90 − p50) / 1.28` as spread. Where a vehicle is already running and its deviation is known,
that number replaces the distribution's centre.

**The model is a clearly-labelled placeholder right now** — a flat guess per mode, written
down in `delay-model.ts`, printed in the panel as "a flat guess by mode, not measured: nothing
has been recorded yet". The measured model is already written and reads `roll_route` from the
recorder. It takes over **per route and per hour** the moment 30 predictions exist behind one,
with nothing to switch on and no migration to run. Until then the panel says which answered and
why.

---

## 6. Disruption simulator

`server/src/transit/disruption.ts`, `/api/disruption`, drawer "What if" / "What happened".

Three closures a visitor can try: **Lions Gate Bridge**, **SeaBus**, and the **Expo Line
between Waterfront and Main Street–Science World**. Picking one draws a hatched band across the
closed segment and prints the model's answer under a SIMULATED badge, with every assumption
listed beneath it.

At the morning peak:

| | Lions Gate | SeaBus | Expo downtown |
|---|---|---|---|
| Trips a day cut | 1,786 | 434 | 3,702 |
| Displaced at the peak | 79/h | 12/h | 105/h |
| Worst corridor load | 3.3× | 1.4× | 2.3× |
| On a typical crossing | +67 min | +29 min | +39 min |
| Back to normal | 6.2 h | 4.4 h | 5.4 h |
| Bike/scooter cover near the cut | 11% | 100% | 100% |

The routes it finds cut by a Lions Gate closure are 250, 240, 257, 246, N24, 241, 253, 254,
247 and 44 — which is the North Shore bus network, correctly.

**What is modelled and what is not.** Four steps, all printed in the panel:

1. Who is cut off — read from the published timetable. Not modelled.
2. Where they go — split between the named parallel corridors in proportion to the service each
   already runs.
3. What that costs — delay grows as the overload to the power of 1.5: nothing below capacity,
   18 minutes at double, capped at 45.
4. How long to settle — 35% of displaced demand is assumed to wait rather than detour or give
   up, absorbed by the reopened corridor running 35% above normal, plus a restart.

**The weakest link, stated in the panel too:** TransLink publishes no boardings by stop or by
hour, so *service frequency stands in for demand*. The number of buses an agency runs on a
corridor at an hour is its own estimate of how many people want to travel on it. That is a
reasonable proxy and it is not a measurement.

A distinction the geometry could not make, which I had to add: the first version cut every
downtown bus when the Expo tunnel closed, because their shapes pass through the band. A closure
now declares whether it takes the road or only the routes it names.

### "What happened" — the real-disruption view

The opposite: no model at all. It reads `roll_sys` from the recorder and compares each hour of
a window against the median of the same hour on every other recorded day — network-wide median
lateness, bunching pairs, cancellations, buses in service — finds the worst hour, and reports
how many hours it took for lateness to come back inside its normal band. With fewer than four
days recorded it says "normal is barely established; treat the comparison as indicative."

Working, and currently honest about having almost nothing to say: with one evening recorded,
every hour in the window *is* the history, so "normal" is null and it says so rather than
inventing a baseline. It reads:

```
2026-12-15 20:00  p50 9s  p90 247s  bunch 389  cancel 18  buses 556  normal —  delta —
2026-12-15 21:00  p50 4s  p90 234s  bunch 305  cancel 16  buses 504  normal —  delta —
```

It becomes useful on the second day and meaningful on about the fifth.

---

## Decisions I made

1. **The recorder runs in-process, not as a separate daemon.** A standalone process would have
   to poll TransLink a second time and halve the daily quota. Separate SQLite file so retention,
   backup and corruption stay independent of the city's own history.
2. **Per-shape geometry baked to `data/`, not to `web/public/city/`.** 63,000 trips is a map the
   browser has no use for when it only asks about the one bus someone clicked, and
   `web/public/city` is a symlink to your main checkout that I will not write into.
3. **Used the BC Ferries GTFS despite an empty `feed_license`; refused the community API.**
   Reasoning in full under task 4. Both recorded in the registry; the first is one `rm` away
   from being withdrawn.
4. **In-house planner, not OpenTripPlanner.** Reasoning under task 5 and in the source.
5. **Bunching needs an absolute threshold as well as a ratio.** Six minutes. Otherwise a
   ten-minute gap on a forty-minute headway reads as bunched.
6. **The disruption simulator uses frequency as a proxy for demand** and says so wherever it
   shows a number, rather than omitting the question.
7. **Clipping shapes only when they leave the frame.** Fixes a real bug; noted above that
   `shapes_gtfs.py` still has it.
8. **`vite.config.ts` now proxies `/api` to `$PORT`** instead of a hard-coded 8787, so a second
   worktree on another port works without editing the file.
9. **`tools/dev/browser.mjs` falls back to installed Chrome** and leaves ANGLE alone on macOS.
   Playwright ships no Chromium for macOS 13, and `--use-angle=gl` makes macOS report a
   software renderer, which the engine refuses to start on. Without both, no screenshots.
10. **Cancelled trips are severity 0 events.** Two dozen stand at any moment; they would have
    flooded the activity feed. They exist so a vanished bus can be explained and so the
    recorder can count them; the intelligence layer notices an unusual number instead.

## What failed or is missing

- **`city/shapes.json` is not rebaked**, so the ambient route ribbons here still predate the
  cherry-pick. The new per-trip overlay is unaffected.
- **No live ferry capacity**, by decision, not by failure. See task 4.
- **Walking is not street-routed.** Straight line plus 1.35.
- **The delay model has no history behind it yet.** It is a labelled placeholder and will
  upgrade itself; it needs a day or two of recorder uptime before the first routes switch over.
- **The disruption simulator's three closures are hand-written**, including the corridors riders
  are assumed to divert to. Adding a fourth is a literal in one file; inferring corridors from
  the network would be a different piece of work.
- The first plan request after midnight stalls about a second rebuilding the connection list.
- Unrelated pre-existing adapter failures seen in the log and left alone: `asos` (HTTP 400 from
  aviationweather.gov, needs station ids), `peeringdb` (no facilities in bounds), `mur-sst`.
- Ports, flooding and hospitals skipped as instructed.

## What needs you

1. **Review before deploy.** `RECORD_RAW_DAYS` against the disk you have — see the measured
   table. Everything else has a working default.
2. **The BC Ferries licence call** is the one judgement here I would most like overturned if
   you disagree. Registry `bc-ferries-gtfs`, one `rm` to withdraw.
3. **`shapes_gtfs.py`'s clipping bug** — one line, but it needs a rebake of the city you own.
4. **The bunching thresholds** (ratio ≤ 1/3, gap ≤ 6 min) are my judgement from one evening.
   The recorder is now storing what is needed to set them from data.
5. The three closure scenarios are my choice of what a member of the public would find
   interesting. Say if you want different ones.
