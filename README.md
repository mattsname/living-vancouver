# Living Vancouver

**A live, three-dimensional miniature of Vancouver, in the browser.** SkyTrain, buses, ships and planes move where they really are.
The inlet rises with the tide gauge. Dusk falls when the sun sets over the city.

![Downtown, Burrard Inlet and Canada Place under observed cloud](docs/media/skyline.jpg)

It began as a question: what would a city look like if its open data were not a dashboard but a place? Vancouver publishes its
LiDAR, its street trees down to the species, its local areas and its lamps; TransLink publishes its buses; DFO publishes the tide
and the current through the Narrows. Living Vancouver puts them in one scene you can look at for an hour. It is an independent
experiment built with AI-assisted development, ported from [Living Boston](https://github.com/RealMithrandir/living-boston).

| | |
|---|---|
| ![The city after dark](docs/media/night.jpg) | ![A ship under the Ironworkers Memorial Bridge, with the current running at 2.1 knots](docs/media/narrows.jpg) |
| ![A bus on Route 23 in Yaletown, with its source and age](docs/media/transit.jpg) | ![Solo mode: only the buses, the city dimmed behind them](docs/media/solo.jpg) |

## What it does

- **A real city.** 215,825 buildings from Overture footprints, every one raised to a height measured from the City of Vancouver's
  2022 LiDAR — 181 tiles, about nine billion points, reduced to the rasters the bake reads. Terrain, coast, streets, the seawall
  and the street lamps are in their places.
- **Real trees.** 375,325 of them. The city names the genus of all 184,190 of its street trees, so a maple turns scarlet, a katsura
  turns apricot and the 29,808 cherries flower in spring. The rest are canopy the laser found.
- **Real motion.** About 1,000 things moving on a weekday: 560 TransLink buses snapped to their routes, 475 ships, aircraft on
  approach to YVR, Mobi docks and Lime scooters. Follow any of them.
- **Real conditions.** Sun, moon, cloud, rain, wind and visibility from CYVR's own observation. The tide at the Vancouver gauge and
  the current through the First and Second Narrows, from Fisheries and Oceans Canada.
- **A city that notices things.** A rules engine reads across sources: *"YVR is landing on runway 08L, judging by tracks."* Each note
  says whether it is observed, a correlation or an inference, and what it rests on.
- **Solo any layer.** Showing it to a transit agency or a port? Solo the buses, or the ships, or the aircraft: one layer stays, the
  city dims behind it, and 560 buses become findable.

Every item shows its source, its age, and whether it is *observed, estimated, scheduled, historical* or *simulated*. A SkyTrain says
**scheduled** because TransLink publishes no train positions; a bus beside it says **observed**, because it does.

## Run it

Needs Node 20 or newer.

```sh
git clone https://github.com/mattsname/living-vancouver && cd living-vancouver
npm install
sh tools/get-city.sh     # 38 MB baked city, checksum verified
npm run build
npm start                # http://localhost:8787
```

`npm run dev` gives hot reload on port 5173. No keys are needed for most of it; TransLink's realtime feed wants a free key
(`TRANSLINK_API_KEY` in `.env`) and without it the buses are the only thing missing.

**Rebuild the city yourself** instead of downloading it: `npm run bake`. It fetches OpenStreetMap, Overture and the City's LiDAR,
and takes about four minutes once the tiles are on disk. Getting those tiles is the slow part: the city serves them from behind
Cloudflare, which turns away scripted requests, so they arrive through a browser. `.geo/fetch_overnight.sh` does that unattended.
Needs [uv](https://docs.astral.sh/uv/).

## How it works

```
 public sources ──► adapters ──► store ──► one shared stream ──► browser
                       │           ├──► rules ──► observations
                       │           └──► SQLite history
 OSM · Overture · LiDAR ──► bake ──► 43 MB of compressed tiles ──► browser
```

Three.js with hand-written shaders, one Node process, SQLite, server-sent events. No map library, no UI framework, no external
services. Each source is one small file; adding one needs no core changes. Details: [ARCHITECTURE.md](ARCHITECTURE.md),
[writing an adapter](docs/ADAPTERS.md).

Tiles stream by distance against a memory budget, so the whole city costs no more to look at than a corner of it: 60 fps and about
27 MB of tiles resident on a 2018 laptop.

## Data

430 sources were investigated and recorded, including the ones that did not work out: [DATA_SOURCES.md](DATA_SOURCES.md). The main
ones are the City of Vancouver, TransLink, Fisheries and Oceans Canada, OpenStreetMap, Overture, adsb.fi and adsb.lol, Open-Meteo,
aviationweather.gov, Open Waters AIS, Mobi by Rogers, Lime, VIA Rail and iNaturalist. Licences and attribution:
[DATA_LICENSES.md](DATA_LICENSES.md).

Privacy by design: no 311 text or photos, and no military, police, medical or privacy-flagged aircraft.

**What is not here, and why.** Evo and Modo publish no feed. CN and CP publish no freight movements. SkyTrain, the SeaBus and the
West Coast Express report no positions at all, so they run from the published timetable and say so. Harbour Air's floatplanes mostly
do not carry ADS-B, so Coal Harbour is quieter on screen than it is in life.

## Other cities

People are building this for other places. The list is at [Living World](https://github.com/RealMithrandir/living-world). To start
your own, fork the [original](https://github.com/RealMithrandir/living-boston) or this one. A place is written into the code in
three ways:

- **The place.** `CENTER` and `BOUNDS` in `shared/model.ts`, the same numbers in `tools/bake/geo.py`, and the downloads in
  `tools/bake.sh`. The bake expects building footprints and a LiDAR point cloud, so those steps need swapping for what your region
  publishes.
- **The feeds.** Each source is one file under `server/src/adapters/` with a record in `registry/`. The worldwide ones (aircraft,
  ships, weather, satellites, earthquakes) mostly need new coordinates — and watch for the ones that look generic but have a city
  buried inside them. The local ones need replacing, starting with transit.
- **The words.** Names, areas, venues, landmark materials, and the units: this one reads Celsius and kilometres per hour.

Each city keeps its own data terms: carry the OpenStreetMap attribution with the tiles and read the terms of your local feeds. The
default aircraft feed is for personal, non-commercial use.

## Using it

Drag to pan, right-drag to turn and tilt, scroll to zoom. On touch, pinch and twist. Click anything; double-click a vehicle to ride along.
`/` search · `L` layers · `P` places · `T` time and playback · `U` underground · `M` ambient · `H` hide interface · `?` about

## Known limits

- An alpha. Tuned on a desktop GPU; Safari, Firefox and integrated graphics get lighter settings but little real testing. Settings
  shows which GPU and quality tier are in use.
- Street cars, lit windows and some lamps are simulated. Small roofs are stylized.
- SkyTrain, SeaBus and West Coast Express positions are the timetable, not observations. A held train will be in the wrong place.
- Buses run a reporting interval behind reality. Flight origins come from community schedules and can be wrong.
- Ships are heard by volunteer receivers on shore, so coverage of the inlet varies and a vessel can drop out for a while.
- Air quality is a model, not a measurement: Canada's own index is the AQHI, on a different scale, and has not been converted yet.
- No precipitation radar: the NEXRAD composite stops at the border and Environment Canada's equivalent is a WMS.

More in [ROADMAP.md](ROADMAP.md).

## Development

`npm test` · `npm run typecheck` · `npm run probe -- '^translink' 20` runs adapters against the real feeds · `npm run registry`
rewrites the source report from a running server · `tools/dev/` has screenshot, load, soak and film tools (Chromium via
`npx playwright install chromium`).

Code is [MIT](LICENSE). Data keeps its own licences. Not affiliated with or endorsed by TransLink, the City of Vancouver or any data
provider. Not for navigation or safety decisions.
