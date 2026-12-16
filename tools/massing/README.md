# tools/massing

Reads a downtown roof as a stack of tiers instead of as one number, and says what the buildings
under it are made of, what colour they are and where they are.

This is a trial, run beside the bake rather than inside it. `tools/bake/bake.py` still draws
every building as a single prism; everything here writes into `.work/` and is compared against
that. Wiring it in is a separate decision — see the bottom of this file.

## Why

`bake.py` gives a footprint one height: the 80th percentile of the height-above-ground cells
inside it, unless Overture states a `height`, in which case Overture wins outright. For the
house stock that is the right answer. Downtown it is not, and it fails in a way that is easy to
miss because the buildings are still *there*:

| | Overture says | the LiDAR surface says |
|---|---|---|
| Park Place, 666 Burrard | 25.0 m | 140 m over a 20 m podium |
| Granville Square | 15.0 m | 133 m |
| Jameson House | 10.0 m | 117 m |
| Quadra Club | 17.3 m | 142 m |

Seventeen buildings on the downtown tile are at least 40 m taller than the city draws them.
Thirteen of those have Overture **building parts** — Overture splits the building into a low
parent footprint plus separate `building_part` records carrying the tower, and
`fetch_overture.py` fetches only the parent. So the `height` on those rows is the podium's.

Reading the surface fixes all seventeen, including the four with no parts and no height at all.

![before and after](../../docs/massing/block.png)

```sh
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/draw.py .work/out docs/massing/block.png
```

## The modules

| | |
|---|---|
| `frame.py` | re-exports `tools/bake/geo.py` so nothing here can drift out of the frame the city is baked in |
| `area.py` | the trial area, as the quadrilateral through four named street centrelines |
| `surface.py` | the `hag2` / `chm2` / `dtm10f` mosaics, patched per footprint — and `LasSurface`, which does the same from class 6 LAS points when `MASSING_LAS` names a tile. `python surface.py` runs its self-test |
| `tiers.py` | the clustering, at whatever resolution the patch's transform says. `python tiers.py` runs its self-test |
| `solids.py` | extrusion, and a mirror of `bake.py`'s own height rule so the comparison is honest |
| `look.py` | material class and colour |
| `ortho.py` | orthophoto patches from the city's ArcGIS imagery basemap |
| `osm_tags.py` | the building tags `osm_extract.py` throws away: `building:material`, `addr:*`, `roof:*` |
| `city_data.py` | `property-addresses` and `issued-building-permits` |
| `glb.py` | a small quantised-glTF writer, with `_BUILDING_ID` on every vertex |
| `build.py` | the run: registry, meshes, comparison |
| `draw.py` | an axonometric of both meshes side by side, for when there is no baked city to screenshot |
| `photos.py` | which buildings have usable Wikimedia Commons photography. Lists only |
| `shoreline.py` | footprints over water. Lists only |

## Running it

```sh
# one downtown block
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/build.py --area block --out .work/out

# a whole bake tile, which is where numbers worth quoting come from
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/build.py --tile 0 0 --out .work/tile00
```

First run of `--tile` builds an OSM tag cache, which streams the whole 1.25 GB BC extract and
takes about nine minutes. `--no-osm` skips it. Everything else is cached and a repeat run is
about ten seconds.

Out of `--out`:

| | |
|---|---|
| `registry.csv` | one row per building, 24 columns, including the height the city is built with **today** and which rule decided it |
| `massing/<tx>_<ty>.bin.gz` | the tier mesh in the engine's own tile format, plus a `c` section carrying the measured colour |
| `massing/<tx>_<ty>.glb.gz` | the same geometry as quantised glTF |
| `current/<tx>_<ty>.bin.gz` | the same buildings as the bake draws them, written out so the byte figures are measured and not estimated |
| `compare.json` | triangles and bytes, tiers against the current prism |

## What it costs

Tile `0_0` and neighbours, 278 buildings, 62 of them multi-tier:

| | Tiers | As baked today |
|---|---|---|
| Triangles | 10,878 | 7,449 |
| `.bin.gz` | 32,983 B | 24,411 B |

The worst case. Downtown is where multi-tier buildings are; a street of houses is one prism
either way and costs the same.

## Things that took more than one try

Written up in full where they live, because the wrong version of each looks reasonable:

- **A tier needs two numbers** (`tiers.cluster`). Where to extrude to must ignore what stands on
  a roof; where the tier's ground starts must ignore what hangs below it. One percentile cannot
  do both.
- **A sloping wall is not a staircase** (`tiers._drop_slopes`). A chamfered crown clusters into
  a group per cell of slope. A tier only survives if the terrace it leaves still has something
  in the middle after eroding 3 m.
- **The overhang test fired on 97% of buildings** at first. Downtown blocks are party wall to
  party wall, and a 2 m grid gives every building a one-cell halo of its own wall.
- **A geotagged photograph is not a photograph of this building** (`photos.verdict`). Within
  50 m of a downtown footprint, most of them are of something else.
- **The outline tolerance has to beat the grid** (`tiers.SIMPLIFY`). A traced outline comes off
  a 2 m grid as a staircase, and 1.2 m of Douglas-Peucker keeps every step: the towers came out
  corrugated and the tile cost 3.5x the triangles instead of 1.46x. Looking at `draw.py` is what
  found it; no number in `compare.json` said anything was wrong.

## Reading it from the point cloud instead

The 2 m mosaics are what a script can have: the City serves the 2022 cloud from a host that
answers scripted requests with 403. Given the tile in a browser, the class 6 points are better
— 1 m or finer, and classified as building at source, so nothing has to be gated against a
canopy model.

```sh
# the one tile the trial area needs, fetched in a browser, then:
unzip -d ~/Downloads ~/Downloads/491000_5459000.zip
MASSING_LAS=~/Downloads/491000_5459000.las \
  PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/build.py --area block --out .work/out
```

The registry's `surface` column says which source answered for each building, and `compare.json`
counts them. A footprint off the tile falls back to the rasters, so a mixed answer is normal.

## Looking at both cities at once

Two dev servers over the same code, each pointed at a different bake:

```sh
BAKE_JOBS=2 .geo/venv/bin/python tools/bake/bake.py .work/geo web/public/city phase1
BAKE_TIERS=1 BAKE_JOBS=2 .geo/venv/bin/python tools/bake/bake.py .work/geo .work/city-tiers phase1
for d in web/public/city .work/city-tiers; do
  .geo/venv/bin/python tools/bake/shore.py .work/geo $d
  .geo/venv/bin/python tools/bake/codec.py $d
done

npx vite --config web/vite.config.ts --port 5180 &                      # as baked now
CITY_DIR=.work/city-tiers npx vite --config web/vite.config.ts --port 5181 &   # tiers
```

`CITY_DIR` is the only thing that differs; it resolves against the repository root and the
server prints which city it is serving on startup. The URL hash is `#x,z,dist,az,tilt`, so the
same hash on both ports is the same camera.

## In the bake

Both on by default since the 16 December integration, so a plain `sh tools/bake.sh` reads roofs
as tiers and measures their colour. The side-by-side that decided it is above, and in
`OVERNIGHT_REPORT-geometry.md`.

| | |
|---|---|
| `BAKE_TIERS=0` | back to one prism per footprint, which is what the city was before |
| `BAKE_COLOUR=0` | no measured colour; every roof falls back to the palette. Follows `BAKE_TIERS` unless set, so this is also the lever when the bake is network-bound rather than CPU-bound |

What each gives a building, generated or hand-made alike:

| | palette material | facade window bands | measured colour |
|---|---|---|---|
| generated footprint | yes | yes | with `BAKE_COLOUR` |
| hand-made model | yes, from `models.json` | yes — except the four that declare `structure` | with `BAKE_COLOUR` |

The four are `bc-place`, `canada-place`, `convention-centre-west` and `science-world`. Style 8
sets `wf = 0.` in the shader, so no window grid is drawn — correct for masts, sails, a geodesic
dome and a green roof, none of which have one.

Window bands stay continuous across a tier boundary because every tier of a building is added
with the same `base`, so `pos4.w` keeps counting from the ground rather than restarting at each
step, and `attr.z` carries the whole building's height.

Colour is the one part of the bake that talks to a network. It degrades rather than fails: a
patch that will not fetch leaves those buildings on the palette. Patches are cached under
`.work/ortho` by bounding box, so a second bake over the same ground costs nothing.

### What it would still take to be the default

1. A decision on the flagged buildings. 116 of 278 downtown carry one, and the ones worth
   acting on are the 17 height disagreements.
2. A full-city bake, which is about four hours.
3. Probably `GAP` made relative to the sample spacing rather than an absolute 6 m — see the
   resolution note in the overnight report.

The alternative route to the heights alone is reading Overture's `building_part` theme, which
would fix 13 of the 17 and none of the rest.
