# Living Vancouver — project handoff

Context for picking this up cold, or forking it into something derivative.

## What it is

A live, three-dimensional miniature of Vancouver that runs in a browser. The city geometry is
baked once from open data; the moving parts — buses, ships, aircraft, trains, tide, weather —
are polled continuously from public feeds and streamed to the client. It is not a map library
on top of a basemap: it is a Three.js scene with hand-written shaders, fed by one Node process.

It is a **port of [Living Boston](https://github.com/RealMithrandir/living-boston)** by another
author. The architecture, renderer and adapter framework are theirs; the Vancouver data, feeds
and corrections are the work described below.

- **Repo:** https://github.com/mattsname/living-vancouver
- **Branch:** `vancouver-phase1` (34 commits ahead of `main`, which is still the fork point)
- **Baked city:** published as release tag `city`, asset `living-vancouver-city-5f4bab0820.tar.gz`,
  38.5 MB, SHA-256 pinned in `deploy/city.env`

## Running it

```sh
git clone -b vancouver-phase1 https://github.com/mattsname/living-vancouver
cd living-vancouver && npm install
sh tools/get-city.sh        # downloads + checksums the 38.5 MB baked city
npm run build && npm start  # http://localhost:8787
# or: npm run dev           # hot reload on :5173
```

Verified end to end from a clean download. No keys needed for most of it. **TransLink's realtime
feed needs a free key** (`TRANSLINK_API_KEY` in `.env`, from developer.translink.ca) — without it
everything works except the buses.

Node 20+. The bake additionally needs Python via [uv](https://docs.astral.sh/uv/).

## Architecture

```
 public sources ──► adapters ──► store ──► one SSE stream ──► browser
                       │           ├──► rules engine ──► "observations" (the activity feed)
                       │           └──► SQLite history
 OSM · Overture · LiDAR ──► bake (Python) ──► 43 MB of compressed tiles ──► browser
```

- **Adapters** (`server/src/adapters/**.ts`): one file per source, auto-discovered by directory
  scan, each with a matching record in `registry/*.json`. A test enforces that every adapter has
  a registry record. 50 load, 35 enabled; the rest are Boston's, switched off via regex in
  `DISABLE_ADAPTERS` rather than deleted, so they remain worked examples.
- **Bake** (`tools/bake/*.py`, driven by `tools/bake.sh`): turns OSM + Overture + LiDAR into
  binary tiles. ~4 minutes once LiDAR rasters are on disk.
- **Client** (`web/src/`): Three.js, no UI framework. Tiles stream by distance against a memory
  budget, so the whole city costs no more to view than a corner of it — 60 fps, ~27 MB resident
  on a 2018 MacBook Pro.
- **Provenance is first-class.** Every entity carries a basis: `observed`, `estimated`,
  `scheduled`, `historical` or `simulated`, shown in the UI. This matters — see SkyTrain below.

## The city

| | |
|---|---|
| Buildings | **215,825** — Overture footprints, heights measured from LiDAR |
| Trees | **375,325**, 57.6% with a real genus |
| LiDAR | **181 tiles**, City of Vancouver 2022 (~9 billion points) |
| Area | Whole city, 49.17–49.35 N, −123.28 to −123.00 W |
| Baked size | 43 MB on disk, 1,255 tiles |

The LiDAR is the expensive part: the city serves it from behind Cloudflare, which refuses
scripted requests, so tiles arrive through a real browser. `.geo/fetch_overnight.sh` drives
Chrome unattended (6 concurrent, renders and deletes each zip as it lands). ~110 GB of download
for 211 MB of retained rasters. Took about 12 hours.

Street trees come from the city's `public-trees` dataset (184,190 rows with genus, species,
height). Species is packed into spare high bits of the existing int16 height field, so the tile
format did not change. 26 genus groups drive autumn colour and spring blossom — Vancouver is
16% Prunus, so April matters.

## Live data

**Observed:** TransLink buses (~560 in frame, snapped to routes), AIS vessels (~475), aircraft
via adsb.fi/adsb.lol with YVR runway inference from tracks, Mobi bike docks (262), Lime scooters
(~1,480), weather from CYVR's METAR + Open-Meteo, tide and Narrows currents from Fisheries and
Oceans Canada, VIA Rail, iNaturalist, NDBC buoys, seismographs, 13 airport weather stations.

**Scheduled, not observed:** SkyTrain (Expo/Millennium/Canada), SeaBus, West Coast Express.
**TransLink publishes no positions for any of them** — verified zero vehicles and zero trip
updates against all five route IDs in both realtime feeds. They are interpolated from the
published timetable using `shape_dist_traveled` in `stop_times.txt`, and labelled `scheduled`.

**Deliberately absent, with reasons:** Evo and Modo publish no feed at all. CN/CP publish no
freight movements. Harbour Air's floatplanes mostly carry no ADS-B, so Coal Harbour is quieter
on screen than in life. Amtrak is gated behind `AMTRAKER_PERMISSION` because Amtraker's usage
note asks map displays to link back to them — an ethical gate the original author set, left
intact.

## Known gaps

- **No precipitation radar.** The NEXRAD composite stops at the border; Environment Canada's
  equivalent is a WMS, which is a different shape of job.
- **Air quality is modelled, not measured.** EPA AirNow is US-only; Canada's AQHI is a 1–10
  scale rather than 0–500, so it needs a conversion, not a swap. Currently CAMS via Open-Meteo,
  labelled `estimated`.
- **`ROADMAP.md` is still Boston's** — never rewritten.
- **Helper scripts live in gitignored `.geo/`** (`fetch_overnight.sh`, `watch_lidar.sh`) and
  would be lost if that directory were cleaned. Worth promoting to `tools/`.
- Boston naming survives in disabled adapters and in internal helper names (`bostonTime`,
  `bostonDate` — correct behaviour, misleading names, 112 call sites).

## Traps worth knowing (each cost real time)

1. **`tsx watch` reloads source but not `.env`.** A new API key needs a full server restart.
2. **Mobi doesn't populate `num_ebikes_available`** — the field most GBFS consumers read. 264
   e-bikes report as zero. The real counts are in `vehicle_types_available`.
3. **Mobi's `free_bike_status` double-counts**: 2,046 of 2,103 bikes carry a `station_id` and
   are the docked ones again.
4. **Generic-looking adapters had Boston coordinates inside.** Wildlife, buoys, ocean, sensors,
   seismographs, RIPE probes, Wikipedia geosearch. All now derive from `BOUNDS`/`CENTER`.
5. **GitHub's release page has two upload zones.** The obvious one belongs to the markdown
   editor and caps at 25 MB. `tools/publish-city.sh` bypasses it via the API.
6. **git push over HTTP/2 can fail with a 400** after uploading fine. `http.version HTTP/1.1`.

## Forking this into a derivative

A place is written into the code in three ways:

- **Geography.** `CENTER` and `BOUNDS` in `shared/model.ts`, the same numbers in
  `tools/bake/geo.py`, and the source downloads in `tools/bake.sh`. `AREA_BOXES` in `geo.py`
  controls how much gets baked — widening only adds tiles, so saved views stay valid.
- **Feeds.** One file per source under `server/src/adapters/`, plus a `registry/` record.
  Worldwide feeds (aircraft, AIS, weather, satellites, earthquakes) usually need only new
  coordinates — but check for ones with a city buried inside them. Local feeds need replacing,
  transit first.
- **Words and units.** Names, areas, landmark materials, and the measurement system. This build
  reads Celsius and km/h; aircraft and vessels keep feet and knots, which is correct worldwide.

If the derivative is a *different city*, fork and follow the above. If it is a *different kind of
thing* on the same city — a planning tool, a port dashboard, an agency demo — the useful seams
are: the adapter framework (trivially extensible), the `basis` provenance model, the layer system
in `web/src/live/layers.ts` (including solo, which isolates one layer and dims the city), and the
rules engine in `server/src/intel/rules.ts` which correlates across sources.

Licence: code MIT. Data keeps its own terms — carry the OpenStreetMap attribution, and note the
default aircraft feed is personal/non-commercial only.
