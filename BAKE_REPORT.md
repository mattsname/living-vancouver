# Integration and bake, 16 December 2026

`integrate/dec16`, cut from `vancouver-phase1` at `6e692e1`. Nothing pushed, nothing deployed,
nothing done over ssh.

The night's instruction was to decide rather than ask, and to write down what was decided. The
decisions are in [What I decided](#what-i-decided); the ones I would most like overturned are at
the top of it.

---

## Part A — the merge

**Build clean, 63 tests passing, 0 failing, 5 skipped.** Part B was cleared to start.

### What conflicted, and how it was resolved

Two branches, 33 commits and 5 commits, both touching the viewer. Git reported two conflicts.

**`web/src/main.ts`** — both sides added to the same block after the neighbourhood outline.
Transit constructs `SelectedRoute`, `JourneyLine`, `JourneyPanel` and `Disruption` and passes
them into `App`'s options; geometry constructs `EditMode` from the `App` it has just built. Kept
both, transit's first, because `EditMode` takes `app.say` and so has to come after `app`.

**`OVERNIGHT_REPORT.md`** — an add/add: each branch wrote a whole report to the same filename,
936 lines and 455 lines. Splicing them would have collided their headings and anchors, so they
are kept whole as `OVERNIGHT_REPORT-geometry.md` and `OVERNIGHT_REPORT-transit.md`, with a
two-line index left at the original name. Both reports' relative image paths still resolve,
because they were always relative to the repository root.

Three files both branches touched merged without a conflict and were checked by hand rather than
trusted:

- **`tools/bake/shapes_gtfs.py`** — both had cherry-picked the same bridge-deck fix from the
  `port` fork, so the two sides were byte-identical and git took it as one change.
- **`web/vite.config.ts`** — geometry added `CITY_DIR`, transit made the `/api` proxy follow
  `$PORT`. Independent, both wanted, both present.
- **`web/src/style.css`** — one long line each, on different rules. Both present.

### Beyond the conflicts

**`BAKE_TIERS=1` is now the default**, as asked. `tools/bake/bake.py` reads
`os.environ.get('BAKE_TIERS', '1')`, and `tools/massing/README.md` now documents `BAKE_TIERS=0`
as the way back. The two caveats the geometry report listed against making it the default have
both since been closed by later commits on that same branch — `bake.py` does now emit the `c`
colour section (`57e66fa`, `30c1a12`), which was the blocking one.

**One consequence worth knowing**, because it is not what was literally asked for: `BAKE_COLOUR`
has always defaulted to following `BAKE_TIERS`, so turning the tiers on by default also turns on
measuring roof colour off the city's 2018 imagery basemap — the one part of the bake that talks
to a network. I kept the coupling rather than breaking it, because the two were judged together
and the screenshots anyone will compare against are tier-and-colour. `BAKE_COLOUR=0` turns it
off on its own, and is the lever if a bake is network-bound rather than CPU-bound.

**The `shapes_gtfs.py` clipping bug is fixed.** The transit branch found it in its own
`trip_shapes.py`, fixed it there, and wrote down that `shapes_gtfs.py` still had it. Intersecting
a line with the frame box nodes it at every self-intersection, so route 14 — which doubles back
through the UBC loop and never leaves the frame at all — came back as three disconnected pieces
with the bus's own line broken under it. It now asks whether the shape's bounds are inside the
frame's first, which is a cheap test, and only clips when the answer is no.

While there, one more of the same kind in both files: a clip against a box can return a
`GeometryCollection` — a `LineString` plus the `Point` where the route merely grazes the boundary
— and the code read only `MultiLineString`, so that route was dropped whole rather than drawn.
Both now read anything with parts.

**`tools/bake.sh` now runs the transit branch's three new bake scripts.** `trip_shapes.py`,
`timetable.py` and `bc_ferries.py` were added but never wired in, so nothing in a fresh checkout
built the files that branch's new features read — the two skipped tests in `tests/transit.test.ts`
are exactly that gap. They write into `data/`, not into the city, and are read by the server
rather than the browser, so each is allowed to fail without taking the city down with it. The
BC Ferries URL comes from its registry record; read `registry/sea.json:bc-ferries-gtfs` before
touching it, because the licence question there is a real one.

**`osm_extract.py` now stamps its own schema** — see [The stale pickle](#the-stale-pickle-trap).

### The skipped tests

Five, all of them data-dependent rather than broken:

| Skipped | Needs |
|---|---|
| `transit > maps a trip to a draped shape` | `data/trip-shapes.json.gz` |
| `transit > plans a journey across the city in milliseconds` | `data/timetable.bin.gz` |
| `city > massing tiles` ×3 | the massing trial's output under `.work/` |

The first two should light up after this bake, now that `bake.sh` builds those files. The other
three belong to the trial tool and are not produced by a bake at all.

---

## Part B — the bake

### The backup, and what the bake would have done without it

**`~/city-backup-2026-12-16/city-f2343950f4/`** — 6,972 files, 171 MB, verified byte-identical
to the original by comparing a digest of the whole tree, not just the file count.

That city is version **`f2343950f4`**, which is the same version `deploy/city.env` pins, so **the
city in this checkout was the live city**. There was no other copy of it on this machine.

**The bake does overwrite it, in place, with nothing of its own to fall back on.** `tools/bake.sh`
sets `OUT=$ROOT/web/public/city` and `bake.py` writes tiles, `meta.json`, `height.bin.gz` and
`places.json` straight into it. It takes no backup, asks nothing, and does not clear the
directory first — which is its own small hazard: `codec.py` computes the city version by hashing
*every* `.gz` under `g/ f/ b/ m/ l/ t/`, not just the ones this run's manifest lists, so a tile
left behind by a previous bake both lingers on disk and changes the version of the city that
replaced it. So the old city was copied out first and `web/public/city` emptied, and the new
city is baked into a clean directory.

### The stale pickle trap

`.geo/osm/layers.pkl` was stale against this branch, exactly as the geometry report warned: the
bridge work added `bridge:structure` as a 16th road field and a 9th rail field, and the cached
pickle was written by the 15-and-8 version. The bake does not die on that until it reaches a
tile, an hour in, with an index error pointing at nothing you can act on.

**`--check` passed it anyway**, because it only ever compared the frame. So the extract now
stamps the tuple widths it wrote under a `schema` key and the early-exit compares those too —
counted off the layers it actually built, so adding a field updates the stamp without anybody
having to remember. The re-extract was triggered by that new test rather than by me deleting
anything:

```
.geo/osm/layers.pkl covers the frame but its layers are unstamped against {'road': 16, 'rail': 9}; re-reading
```

**14 min 54 s**, 332,679 roads and 2,947 rail ways — the same road count the comment in `bake.py`
quotes, so the extract is reading the frame it thinks it is.

### What else was using the machine

16 GB, 8 cores. Nothing was hogging it: ~4.3 GB free with ~5.7 GB more reclaimable, **no Chrome
running at all**, and the largest consumers were Safari at ~1.6 GB across its WebKit processes
and this session at ~0.6 GB.

What there was, was four dev servers left running by last night's worktree agents — two Vite
servers in `lv-geometry` on `:5180` and `:5181`, one in `lv-transit` on `:5192`, and the
`removals.mjs` dev tool on `:8799` — plus this checkout's own `npm run dev` from seven days ago,
whose Vite had stopped listening. I left them alone at first, because ~290 MB against 9 GB does
not justify killing something somebody might be looking at. Once the bake's two workers settled
at ~2.6 GB each and free pages hit 10 MB with swap at 1.6 of 2 GB, I stopped all five. Every one
is a dev server its own report describes how to restart, and the week-old `tsx watch` was the
one I wanted gone regardless: it watches `server/src`, which has just changed under it on a
branch switch, and it would have started polling the live feeds again.

The port fork's server on `:8788` is still running and was deliberately left alone.

### One downtown tile

Tile `0,0` — Coal Harbour and the West End, the densest in the frame and the one
`tools/massing/build.py --tile 0 0` was measured on — timed by importing `bake.py` the way a
spawned worker does and calling the three jobs for that tile:

| | plain | tiers, cold imagery | tiers, warm imagery |
|---|---|---|---|
| ground `g` | 0.9 s | 0.9 s | 0.9 s |
| far `f` | 0.6 s | 0.6 s | 0.6 s |
| building `b` | 0.6 s | 21.2 s | 3.8 s |
| **all three** | **2.1 s** | **22.7 s** | **5.3 s** |
| per-worker setup | 40.6 s | 50.2 s | 40.8 s |

So the tiers-and-colour default costs **6.3× on a dense building tile with the imagery cached,
and 35× without** — about 17 of those 21.2 seconds is fetching orthophoto patches. One tile's
patches are 5 files and 11 MB.

That 40–50 s of setup is per worker and is why the worker count is not a free dial: macOS spawns
rather than forks, so each worker re-imports the module and builds its own copy of the 615,731
Overture footprints and 332,679 roads.

### The run

```
AREA=all BAKE_TIERS=1 BAKE_JOBS=2 LIDAR_SRC=~/Downloads nohup sh tools/bake.sh > .geo/bake-dec16.log 2>&1 &
```

**1 h 35 m 50 s**, 13:31:13 to 15:07:02. No failures, no tracebacks, nothing OOM-killed, and
`grep -cE 'ERR |Traceback'` over the log is **0**.

| | |
|---|---|
| `bake.py` tile pool | 6,034 jobs in 5,588.7 s (93 min) at two workers |
| Source checks before it | ~40 s — everything was cached and said so |
| `shore.py` to `codec.py` after it | ~3 min, including all five transit steps |
| Estimate I gave beforehand | 1.5–3 h, most likely ~1 h 50 m |

The rate curve is the whole story of where the time went: **0.18 jobs/s** through the downtown
core, climbing to **2.7 jobs/s** out in the water and mountain. The first 400 jobs cost 3.2× the
worker-seconds the plain 10 December run spent on the same 400, and by the end the multiplier was
near 1. That is the imagery: the 2018 basemap only covers the City of Vancouver, a square outside
it costs one failed request and is then blacklisted, and the cache filled to **1.4 GB across
~1,000 patches** in the first half hour and then stopped growing.

`LIDAR_SRC=~/Downloads` turned out to be doing something more useful than pointing at tiles —
there are no LiDAR zips in that folder. With it set, a tile that is not already rendered goes on
a "missing" list and is skipped; **without** it, `fetch_lidar.py` would have tried the city's
host, been refused by Cloudflare, and raised `SystemExit` under `set -e`, killing the bake at the
first step. The 181 city tiles were already rendered in `.geo/lidar/ras` and were reused.

### Memory

Peak was **two workers at ~2.7 GB each plus a 2.2 GB parent**. macOS reported system-wide free
memory between **54% and 78%** throughout and never went below that; swap grew its file from 2 GB
to 3 GB and settled at 1.9 GB used, which is expansion rather than thrashing. Nothing was killed,
so the resume was never needed in anger — only in the test that proved it works.

Two numbers worth keeping for the next time somebody picks `BAKE_JOBS`:

- `bake.py`'s own comment says six workers measured 7.8 GB at the port frame. At the **full**
  frame, two workers measured 7.6 GB. Six here would want something like 18 GB on a 16 GB
  machine. **`BAKE_JOBS=2` was the right call and `BAKE_JOBS=4` would probably have been the
  wrong one.**
- Summing RSS across the workers overstates it badly, because `hag2.npy` and `chm2.npy` are
  memmapped and shared. A sum said 12.7 GB at a moment when the system reported 67% free.

### Resume

Verified before the run rather than discovered during it — see the commit message on `1e2bbb9`
for the mechanism. The test was a `SIGKILL` of a phase1 bake, parent and workers, no cleanup:

```
87 of 88 sidecars written, no half-written ones, no meta.json
[  40.2] resume: 87 tiles already done, 1 to go
```

and the resumed city came out with identical counters, an identical manifest, and all 143 tiles
byte-identical once decompressed.

**The three commands.**

```sh
# progress
tail -f /Users/lng32/living-vancouver/.geo/bake-dec16.log
grep -E '/ 6034|done' /Users/lng32/living-vancouver/.geo/bake-dec16.log | tail -5

# stop
pkill -f 'tools/bake/bake.py'; pkill -f 'tools/bake.sh'

# resume: the same command again, unchanged. It says what it skipped.
cd /Users/lng32/living-vancouver && \
  AREA=all BAKE_TIERS=1 BAKE_JOBS=1 LIDAR_SRC=~/Downloads \
  nohup sh tools/bake.sh >> .geo/bake-dec16.log 2>&1 &
```

`BAKE_JOBS=1` is the OOM fallback; `2` otherwise. `BAKE_RESUME=0` forces a clean start. Resuming
through `bake.sh` rather than `bake.py` is safe: every step between re-checks its own cache and
none of them rewrites a file the resume stamp is keyed on.

---

## The city, against the live one

**`edf7d52ae8`**, built 2026-12-16, **158.22 MB** of gzipped tiles (180 MB on disk counting the
uncompressed twins `codec.py` leaves beside them), 6,964 tile files.

The live city — `f2343950f4`, pinned in `deploy/city.env` and byte-identical to what was in this
checkout — was **150.14 MB** and **the same 6,964 files**.

So this is not a wider city. `HANDOFF.md`'s "1,255 tiles, 43 MB" is simply out of date: the 10
December run in `.geo/bake-all.log` was already `AREA=all`. **The extent is identical and every
difference is in what the tiles contain.**

| | new | live | |
|---|---|---|---|
| `g/` ground | 2,447 files, 78.74 MB | 2,447, 78.72 MB | unchanged |
| `f/` far ground | 178, 8.47 MB | 178, 8.47 MB | unchanged |
| `b/` buildings | 2,001, **40.57 MB** | 2,001, 34.17 MB | **+18.7%** |
| `m/` mid LOD | 2,001, **18.70 MB** | 2,001, 17.60 MB | +6.3% |
| `l/` far LOD | 162, **4.55 MB** | 162, 4.30 MB | +5.8% |
| `t/` trees, lights | 175, 2.84 MB | 175, 2.84 MB | unchanged |
| `shapes.json` | **1.88 MB** gz | 1.56 MB gz | **+20.5%** |
| total | **158.22 MB** | 150.14 MB | +5.4% |

And the geometry counters the bake prints at the end:

| | new (tiers) | live (plain) | |
|---|---|---|---|
| `gbase` | 9,738,934 | 9,738,934 | **identical** |
| `gover` | 25,761,337 | 25,761,337 | **identical** |
| `fover` | 1,837,521 | 1,837,521 | **identical** |
| `bv` building verts | **16,291,846** | 13,624,454 | **+19.6%** |
| `mv` mid | 9,297,677 | 9,287,853 | +0.1% |
| `lv` far | 2,356,673 | 2,317,491 | +1.7% |
| `trees` | 375,455 | 375,327 | +128 |

Ground, far ground and the tile manifest came out to the digit. The whole difference is 19.6%
more building geometry in the near mesh, with mid and far barely moving — which is exactly the
shape `BAKE_TIERS` should make, and the reason the geometry report measured only 0.9–1.8% more
triangles on screen: a distant view is mostly ground, water and trees.

The 128 extra trees are the city's `public-trees` dataset having gained rows since 10 December;
`bake.sh` re-downloads it every run.

### The clipping fix, in numbers

`shapes_gtfs.py` reported the same **5 rail and 229 bus routes** as before, and then:

| | new | live |
|---|---|---|
| numbers written | **1,176,209** | 967,103 |
| bus lines | **874** | 1,108 |

**Fewer lines carrying 21.6% more geometry.** That is the bug and its fix stated as plainly as it
can be: a self-touching route used to come back noded into several fragments, each one counted as
a line and each one spending from that route and direction's budget of four, with any piece under
150 m thrown away entirely. They now come back whole, so 874 complete lines replace 1,108 pieces,
the budget buys four genuinely distinct shapes, and a fifth of the geometry that was being
discarded is back.

### What is newly in `data/`

None of this existed in this checkout before tonight, because `bake.sh` never ran the scripts
that make it:

| | | |
|---|---|---|
| `trip-shapes.json.gz` | 3.5 MB | 1,066 shapes, 63,168 trips, 31,936 stop placements |
| `timetable.bin.gz` | 7.3 MB | 8,940 stops, 63,237 trips, 1,849,968 calls, **0 rows skipped** |
| `bc-ferries.json` | 73 kB | 6 routes, 391 sailings, 3 terminals in frame |

---

## Tests

**65 passed, 0 failed, 3 skipped**, against 63 passed and 5 skipped before the bake. The two that
changed are the proof the `bake.sh` wiring works:

```
✓ tests/transit.test.ts > baked transit data > maps a trip to a draped shape
✓ tests/transit.test.ts > baked transit data > plans a journey across the city in milliseconds
```

The remaining three skips are `tests/city.test.ts > massing tiles`, which need the massing
trial's output under `.work/`. A bake does not produce that, and `tools/massing/build.py` does.

---

## Screenshots

Served from `PORT=8793 npm start`, city `edf7d52ae8`, 3,679 live entities and 33 of 51 sources
up. Interface hidden, light set to 13:00. **The weather is real and it is raining** — 6°C, rain,
northeast wind 18 km/h — which is honest for Vancouver in December but does flatten the light.
Full azimuth sweeps are in `shots/`; these are the keepers.

### Downtown — Georgia, Granville, Howe, Hornby

![downtown](docs/bake-dec16/downtown.jpg)

The tiers are the thing to look at: stepped and chamfered crowns across the frame where the old
city had flat lids. Canada Place's sails are top right.

### The skyline

![skyline](docs/bake-dec16/skyline.jpg)

The same pose as the geometry report's before/after pair (`260,-400,4300,58,24`), so it can be
put beside `docs/city/skyline.jpg` directly. Downtown reads as a skyline rather than a plateau.

### Burrard and Granville bridges

![bridges](docs/bake-dec16/bridges.jpg)

Both decks with their traffic, Granville Island below.

### A bus on a deck

![a bus on the Granville Bridge deck](docs/bake-dec16/bus-deck.jpg)

Rather than take a bridge photograph and assert the buses were on it, this one was found: a
script watched the fleet until a bus stood inside the bridge's footprint, then put the camera on
it and measured underneath.

> **Route 50, bus y = 41.1 m, terrain under it 3.5 m, lifted 37.6 m.**

That 3.5 m is False Creek. Without the bridge-deck fix that bus is at 3.5 m, in the water. No bus
was crossing Burrard, Cambie or Lions Gate during the minute each was watched.

### Science World, Canada Place, BC Place

![Science World](docs/bake-dec16/science-world.jpg)

![Canada Place](docs/bake-dec16/canada-place.jpg)

![BC Place](docs/bake-dec16/bc-place.jpg)

The geodesic frame, the five sails and the crown of raked masts — all three hand-made models
standing in the baked city rather than in the trial tool, which is the thing that had not been
shown before.

---

## What I decided

Roughly in the order I would want them argued with.

1. **I wired three bake scripts into `tools/bake.sh` that you did not ask me to touch.**
   `trip_shapes.py`, `timetable.py` and `bc_ferries.py` were added by the transit branch and
   never called, so a fresh checkout built none of the files its new features read. I judged
   that part of integrating the branch rather than a new feature. Each is `|| true` and writes
   to `data/`, so none of them can take the city down. **If you disagree, three lines come out
   of `bake.sh` and nothing else changes.**
2. **I implemented resume rather than reporting that it did not exist.** Your step 4 OOM
   fallback and step 5 both assume one. It is ~45 lines in `bake.py` and the tile-generation
   code is untouched. The alternative was to answer step 5 with "it doesn't" and leave the long
   run with no recovery, which seemed worse than the risk of the change — a risk I covered by
   testing it on phase1 before starting the real bake.
3. **I kept `BAKE_COLOUR` following `BAKE_TIERS`.** Turning the tiers on by default therefore
   also turned on measuring roof colour, which is the only part of the bake that uses a network
   and which accounts for most of the 3.2× slowdown through downtown. The two were judged
   together and the screenshots you will compare against are tier-and-colour. `BAKE_COLOUR=0`
   separates them.
4. **I emptied `web/public/city` before baking** instead of letting the bake overwrite into it.
   The backup was verified byte-identical first. The reason is in the backup section: `codec.py`
   hashes every `.gz` on disk into the city version, so a tile left behind by an older bake
   changes the identity of the city that replaced it.
5. **I stopped five dev servers** — three Vite servers and `removals.mjs` left by last night's
   worktree agents, and this checkout's week-old `npm run dev`. I left them alone until free
   pages hit 10 MB with swap at 1.6 of 2 GB. All are restartable from their own reports. The
   port fork's server on `:8788` was deliberately not touched.
6. **I sorted the manifest lists and put `mtime=0` on `height.bin.gz`.** Found while checking
   the resume: two identical cities were coming out with different versions, because the pool
   returns tiles in completion order and `codec.py` hashes `meta.json`. The client reads those
   lists into a `Set`, so the order was never load-bearing. Two clean phase1 bakes are now
   byte-identical through to the version.
7. **I made `osm_extract.py --check` test the schema, not just the frame.** The trap cost the
   geometry branch a worktree's worth of work last night and would have cost this bake an hour.
8. **I split `OVERNIGHT_REPORT.md` into two files** rather than splicing two 936- and 455-line
   reports with colliding anchors.
9. **I also fixed the `GeometryCollection` case** in `shapes_gtfs.py` and `trip_shapes.py`, which
   you did not ask for. Same bug class, one expression each: a clip that grazes the frame
   boundary returns a collection, and reading only `MultiLineString` dropped that route whole.
10. **Screenshots are in real weather.** I could have previewed a clear sky and did not — it
    would have been a prettier and less true picture of what the bake produced. The cost is that
    rain flattens the light in all seven.

## What I did not do

- **Nothing was pushed, deployed, or done over ssh.** `integrate/dec16` is local, two commits
  ahead of the merge base, and `deploy/city.env` still pins `f2343950f4`. The new city is not
  packed, not published and not pinned.
- **I did not confirm what the live server is actually serving.**
  `https://vancouver.mattsname.com/city/meta.json` answers with a self-signed certificate in the
  chain, and I was not willing to pass `-k` to someone's own site to satisfy a report. The
  comparison above rests on `deploy/city.env`'s pin plus the fact that the copy in this checkout
  matched that version byte for byte.
- **The 211 over-water footprints are still untouched** and `removals.json` is still empty, per
  the geometry branch's instruction.
- **No bus was photographed on Burrard, Cambie or Lions Gate.** None was crossing while the
  script watched. Re-running
  `node tools/dev/bus-on-bridge.mjs shots` at a busier hour would likely get all four.

## What needs you

1. **Whether `BAKE_COLOUR` should keep following `BAKE_TIERS`** — decision 3 above, and the one
   with a real cost attached.
2. **Whether the three transit steps belong in `bake.sh`** — decision 1.
3. **`HANDOFF.md` is wrong about the city**: "1,255 tiles, 43 MB" and "Area: whole city,
   49.17–49.35 N" describe something smaller than what has been baked since 10 December. It also
   still points at the `city` release asset. Worth correcting before anybody reads it cold.
4. **The city is not published.** `tools/pack-city.sh` writes the tarball and rewrites
   `deploy/city.env`; I did not run it, because pinning a new city is a deployment decision.

---

# Bridges, 17 December

Four reported faults. **Three fixed, one measured and left for a decision.**

## Fixed

**Golden Ears had no towers** because the rule that keeps one carriageway per crossing kept the
*widest* piece — a 99 m ramp stub, 20.7 m across where six lanes fan out — and discarded the
2,018 m deck beside it at 13.3 m. 99 m is too short to build a span from, so it was dropped in
silence. The reference is now the width of the **longest** piece. Golden Ears measures 544
samples, 2,334 m, 26.4 m of clearance, and draws.

**The Pattullo was missing a name, not a structure.** Its replacement opened as the
*stal̕əw̓asəm (Riverview) Bridge*; OSM carries the new name and nothing tagged
`bridge:structure` on it. Added to `STRUCTURE_FIX`.

**Rail lines now ride their bridges.** The road ribbon asks `PROF` for the deck profile and
lifts onto it; the rail ribbon, two loops down the same function, did not — it was laid on the
terrain, and under a bridge the terrain is the water. 209 rail bridge ways pick up a deck. The
Second Narrows was the reported one; the two largest were not:

| | |
|---|---|
| SkyTrain Expo Line over the Fraser | **47.5 m** |
| SkyTrain Canada Line over the Fraser | **24.8 m** |
| North Shore Industrial Line, Second Narrows | **25.6 m** |

The SkyTrain had been running along the riverbed at both crossings.

## Measured, not fixed — the deck heights

`burrard.obj` and `second-narrows-rail.obj` declare a `deck_z`, which forces the road onto the
model's roadway. **`lions-gate.obj` and `ironworkers.obj` declare none**, which is very likely
why those two are the pair that look wrong.

Deck height read off each model's own geometry — the densest band of deck-edge vertices — with
Burrard as the control, because its answer is already known:

| model | derived from the model | declared | road is drawn at | gap |
|---|---|---|---|---|
| `burrard.obj` | 37.0 m | **36.0 m** ✅ control | — | method good to ~1 m |
| `lions-gate.obj` | **42.4 m** | none | **57.6 m** | road ~15 m **above** the bridge |
| `ironworkers.obj` | **54.0 m** | none | **45.9 m** | road ~8 m **below** the deck |

**Two things follow, and they need a person.**

1. Setting `deck_z` would pin each road to its model and close the gap. The numbers above come
   from your models, not from me.
2. **But Lions Gate's real deck is about 61 m above the water, and the model says 42 m.** So
   pinning the road to the model would make them agree with each other and still disagree with
   Vancouver. That is a question about the model, not about the bake.

## A failed attempt, recorded

I tried to fix the Pattullo's deck from the data instead of by declaration: its approach
viaducts stand at ~40 m and are in the elevation survey, the 1,026 m river span is not in it at
all, and the existing node reconciliation only carries a deck 90 m in from each end before it
decays to the water.

Carrying it the whole way across did not work, because **only one end is high**. The chain runs
36 m → 47 m → 5 m → 5 m: one approach is measured and the other collapses. There is nothing to
interpolate between. Reverted, and the bridge still needs a declared deck height.
