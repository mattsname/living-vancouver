# Overnight, 15–16 December 2026

Worktree `/Users/lng32/lv-geometry`, branch `overnight/geometry`. Nothing pushed, nothing
deployed, nothing written into `~/living-vancouver` or `.geo`. Twelve commits cherry-picked
from the port repo and twelve of my own on top of `vancouver-phase1`.

```
16b008d  Put the towers, cables and trusses back on the bridges        ) the twelve
15c1688  Put the buses on the bridge deck instead of in the water      ) brought across
38a65cc  Let a hand-made model stand in for a generated one            ) from the port
a214522  Model Science World and Canada Place by hand                  ) repo, in order
1f94a89  Model BC Place: a crown of raked masts, not a box             )
b63f764  List the landmarks a box gets wrong                           )
c181b63  Build landmarks in batches, and keep only the ones that earn it
3781425  Say which references are actually wanted, and what each answers
b39d440  Account for the rest of the landmarks, including the ones to skip
9715588  Stop a model's base height from eating the ground under it
028c5ed  Build thirteen landmarks, and a way to read a real plan
27721ab  Write down which landmarks are done and what is still wanted

503cd87  Read a downtown roof as tiers, not as one number              ) mine
cf6198d  Do not track the .geo symlink
ccdcc2d  List the buildings standing in the water, and a way to say which are wrong
8fc90d9  Hold the new pieces to a test, including the one that stays on localhost
6abc726  Write down the new sources and how the toolkit is run
18b9495  Check the massing tiles decode with the city's own decoder
017fefc  Draw the two massings side by side, and fix what the drawing showed
4fe51a5  Draw the over-water footprints on the orthophoto, so somebody can judge them
98327cc  Read a roof as tiers inside the bake, behind BAKE_TIERS=1
e05e3c3  Show the two cities side by side
f7db55b  Make the edit-mode drag reach the edit mode
```

Everything was measured on this machine tonight; where a number is in this report it came out
of a file in `.work/`, not out of my head. `npm test` is 54 passing, `npm run build` is clean,
and the city has been baked twice and flown through both ways.

---

## The short version

| | |
|---|---|
| **Port commits brought across** | 12 of 13. Skipped `6670ee4` (port UX) and the `deploy/city.env` hunk of `0344e72`. |
| **Massing trial** | Built, and wired into the bake behind `BAKE_TIERS=1` so the city can actually be looked at both ways. 1.46× the triangles, 1.35× the bytes. |
| **Biggest finding** | The city draws most of downtown's towers as their own podiums. Overture gives Granville Square 15 m, Jameson House 10 m, the Fairmont Hotel Vancouver 15 m, Park Place 25 m — and Overture wins over the LiDAR in `bake.py`. 17 buildings on tile `0_0` are at least 40 m taller than the city draws them; 13 of those have Overture *building parts* the bake has never read. |
| **Shoreline** | 211 footprints over water listed, 126 kept, 85 unexplained. **Nothing removed.** `removals.json` ships empty. |
| **Gulf Islands** | Plan written. HRDEM block `1_3` covers the islands; the bake currently reads only `2_3`, which stops at −123.54. |
| **Shoreline tool** | Dev-only edit mode, tested end to end: five keys written to `removals.json`, Undo last, file back to empty. |
| **Needs you** | The LiDAR point cloud and the 2022 orthophotos are both behind Cloudflare and refuse scripts — see [What needs you](#what-needs-you). |

---

## 0. The port repo's model work

`git fetch port`, then cherry-picked in order. All but one applied clean.

| Commit | What | Result |
|---|---|---|
| `59822aa` | towers, cables and trusses back on the bridges | clean |
| `c1a0d7a` | buses on the bridge deck, not in the water | clean |
| `fa6406c` | a hand-made model can stand in for a generated one | clean |
| `30d8549` | Science World and Canada Place | clean |
| `172cca3` | BC Place | clean |
| `5653df5` | the landmarks a box gets wrong | clean |
| `89f89d7` | the batch model toolkit | clean |
| `a23be2b` | which references are wanted | clean |
| `38ba465` | the rest of the landmarks | clean |
| `d546d80` | a model's base height no longer eats the ground | clean |
| `0344e72` | thirteen landmarks and the plan reader | **conflict in `deploy/city.env` only** |
| `b87a493` | landmark status docs | clean |

**Skipped on purpose:** `6670ee4` ("Name it the port, and let the camera reach the port") — it
is `web/index.html`, `camera.ts`, `main.ts` and `app.ts` renaming the city and extending the
camera's reach, which is port UX. `bfe2c14`, `37876fe`, `6230916`, `5d496f3` and `4370af7` were
already in this branch as equivalent commits.

**The one conflict.** `0344e72` touches `deploy/city.env` to point the city download at the port
build. Resolved by keeping ours — the commit message records it. Everything else in that commit
(39 files, thirteen landmark models, `planlib.py`, `footprint.py`, the `plan/*.json` reader)
came across whole.

`models.json` now carries 19 models. `tools/bake/models/LANDMARKS.md` and
`REFERENCES-WANTED.md` came with them and are the current status of that work.

### A bake fix that came out of this

Three things a hand-made model missed that a generated building got, now fixed in `bake.py`:

- **the tint.** `LANDMARKS` gives Canada Place and BC Place tint 9 (white structure) and the
  mirror-glass towers tint 2. The model path called `B.add` without a tint, so every model drew
  in its flat palette colour — `canada-place.obj` came out the same grey as a warehouse.
- **the name.** `rec()` was passed `md['name']`, the *file* name, so clicking Science World in
  the city said `science-world.obj`. The manifest already knows the real name: it is in
  `replaces`. Models with no `replaces` now get a name derived from the file (`sun-tower.obj` →
  "Sun Tower").
- **the mid LOD.** Generated buildings call `emit_mid()` and so exist in the `m/` mesh the city
  swaps to at middle distance. Models did not, so the thirteen landmarks dropped out of the
  scene at the LOD line and came back on the way in.

The model's declared `material` is still the authority — only the tint is taken from
`LANDMARKS`, because whoever authored the model was looking at the building.

The mid-LOD fix took two goes, and the first one was worse than the bug. Putting the model's
*convex hull* through `emit_mid()` drew Canada Place as a featureless white wall, 567 m long
and 60 m high, across the whole of Coal Harbour — which is what the city showed the moment the
camera stepped past `FULL` and the `m/` mesh took over. There is no cheap shape that stands in
for a landmark: the reason a model exists at all is that no generated form matches it, and that
is as true at 2 km as at 200 m. The model's own geometry goes into both meshes now, which cost
10,724 vertices in the mid mesh and 10,538 in the far one across the whole of phase 1.

---

## 1. How the bake works today — the three questions

### How does the bake turn LiDAR into building geometry?

**One height per footprint. No tiers.** `tools/bake/bake.py`, `building_tile()`, around line
880:

1. Overture's footprint is rasterised onto a 2 m grid and the `hag2` cells inside it are
   collected (`hag2.npy` is height-above-ground, the highest return minus ground, from the
   City's classified 2022 cloud).
2. `h` = the **80th percentile** of those cells, or the **92nd** if the footprint is under
   350 m².
3. **If Overture states a `height`, it wins outright** — `if hgt and hgt > 2: h = float(hgt)`.
   Otherwise `num_floors × 3.3 + 1` if that is taller than what the LiDAR said.
4. Clamp to 2.4–260 m, extrude the footprint as one prism from the ground to `h`, sunk 3 m
   below grade so a wall on a slope has no gap under it.
5. Two extras: anything over 18 m and 250 m² gets a 3.2 m "plant room" box inset on the roof,
   and small wood-frame houses (`sty == 0`, under 420 m², 4–14 m) get a gabled roof instead of
   a flat one, with the LiDAR height read as the ridge.

So: a flat-topped box per footprint, at one number, whatever shape the building is.

Separately, the port's unmapped industry is read straight off the surface in 4 m height bands
(`STRUCT_*`), which is a tiering of a sort — but it is for ground nobody has a footprint for,
and it never touches a mapped building.

### Where do building names and addresses come from?

**Names: Overture's `names.primary`, and nothing else. Addresses: there are none.**

`bake.py` writes a per-tile `names` list into the tile header and an `info` array of
`[x0, n0, x1, n1, z0, top, name_index]` per pickable record. `City.pick()` in
`web/src/engine/tiles.ts` marches a ray through those boxes and returns
`t.names[I[k+6]]`. That is the whole of a building's identity.

The consequences are worth stating plainly:

- An unnamed building — most of them — is unidentifiable. Clicking it shows an empty name.
- `fetch_overture.py` does not fetch the Overture **addresses** theme, and `osm_extract.py`
  keeps only `t['name']` off a building, dropping `addr:housenumber` and `addr:street`.
- The id in `pick()` was `${tile}:${index}` — the record's position in the tile. That changes
  with the next Overture release, so there was nothing stable to write a removal against.
  (Fixed: tiles now carry `keys`, see §2.)

The trial fills this in from the City's own `property-addresses` open data: **227 of the 278
buildings on tile `0_0` get a civic address.**

### How are the hero OBJs brought in, and why no material/facade treatment?

They *are* brought into the building mesh and they *do* get the facade shader. The pipeline is
`tools/bake/models.py` → `models.json` manifest → `_load_obj` → placed by lon/lat anchor and
compass bearing → `B.add(V, base, md['mat'], …)` in `building_tile()`. `md['mat']` is an index
into the same `STY` palette a generated building uses, and the shader derives its window grid
from the derivative normal and the height-above-base packed into `pos4.w` — neither of which
cares where the geometry came from.

So the honest answer to "why don't they get the same treatment" is **three specific omissions,
not a missing system** — the tint, the name and the mid LOD, all listed in §0 above and all now
fixed. Plus one that is by design: nine of the nineteen models declare `material: "structure"`
or `"deckside"`, and style 8 (`structure`) sets `wf = 0.` — no windows at all. That is right for
Canada Place's sails and BC Place's masts and wrong for nothing currently in the manifest.

---

## 2. The massing trial

**Area:** the block bounded by Burrard Street, Hornby Street, West Georgia Street and
Dunsmuir Street — 18,735 m², six Overture footprints.

The area is derived from the four named street centrelines in the OSM extract and the
quadrilateral through their intersections (`tools/massing/area.py`), not from a typed
rectangle: the downtown grid is about 31° off north and a north-aligned box either clips the
corner buildings or swallows the next block. Changing the four names moves the trial.

![The trial block: a 25 m box where a 140 m tower stands, and the same block read as tiers](docs/massing/block.png)

![The downtown tile, 278 buildings](docs/massing/downtown.png)

Both drawn by `tools/massing/draw.py` from the two meshes `build.py` writes, from one
viewpoint, with no renderer and no baked city. The same thing inside the running city is in
[Screenshots](#screenshots).

### The registry

`.work/out/registry.csv` (block) and `.work/tile00/registry.csv` (the whole of tile `0_0`,
278 buildings). 24 columns: id, name, address, lon/lat, footprint area, whether a hand-made OBJ
replaces it, the height the city is built with **today** and which rule decided it, Overture's
height and floors, the tiers this pass found and where the top came from, material class and
its source, wall and roof colour, overhang, permit, flags, notes.

The block:

| Building | Address | Area | City draws it at | Tiers found | Class | Roof |
|---|---|---|---|---|---|---|
| Park Place | 666 Burrard St | 2,831 m² | **25.0 m** (Overture) | 17.6 / 109.0 / **140.4** | glass | `#464c5d` |
| Cathedral Place | 639 Hornby St | 1,749 m² | 116.4 m (Overture) | 59.9 / **116.4** | glass | `#bcb9b4` |
| Christ Church Cathedral | 690 Burrard St | 926 m² | 12.7 m (Overture) | **16.5** | other | `#92979d` |
| Bill Reid Gallery | — | 446 m² | 22.6 m (LiDAR p80) | 22.6 | concrete | `#aaa399` |
| HY's Steakhouse | 637 Hornby St | 349 m² | 16.2 m (LiDAR p92) | 15.5 | concrete | `#887a74` |
| *(unnamed)* | — | 143 m² | 19.5 m (LiDAR p92) | 16.5 | concrete | `#1e1323` |

Park Place is the case the trial exists for. Overture says 25.045 m; the LiDAR has 187 cells of
podium around 20 m and 423 cells of tower plateau at 135–153 m. Overture wins in `bake.py`, so
**the city currently draws a 2,831 m² box, 25 m tall, where a 35-storey tower stands.**

### This is not one building

Over the whole of tile `0_0` — the downtown core, 278 buildings — **17 are at least 40 m taller
than the city draws them**:

| Building | City draws | Surface says |
|---|---|---|
| Quadra Club | 17.3 m | 142.1 m |
| Granville Square / PwC Place | 15.0 m | 132.9 m |
| Park Place | 25.0 m | 140.4 m |
| The Private Residences at Hotel Georgia | 48.0 m | 155.2 m |
| Jameson House | 10.0 m | 116.9 m |
| 838 W Hastings St | 10.0 m | 115.8 m |
| Three Harbour Green | 15.0 m | 114.4 m |
| Marriott Pinnacle Downtown | 19.7 m | 113.6 m |
| Two Harbour Green | 12.0 m | 101.7 m |
| CF Pacific Centre | 78.6 m | 127.4 m |
| Fairmont Hotel Vancouver | 15.0 m | 91.2 m — *the one of the 17 tonight's cherry-picks already fix: `hotel-vancouver.obj` now stands in for it* |

Sixteen of the seventeen have no hand-made model and are still drawn as their podiums.

**Why.** 13 of those 17 have `has_parts` set in Overture. Overture splits those buildings into a
low parent footprint plus separate `building_part` records carrying the tower, and
`fetch_overture.py` fetches only the parent. So Overture's `height` on those rows is the
podium's height — 10.00, 15.00, 12.00, round numbers — and `bake.py` takes it over the LiDAR.
Across the tile, **103 of 278 footprints have building parts the bake has never read.**

That means there are two possible fixes, and reading the surface is the better one: it also
covers the 4 buildings with no parts, and the ones with no Overture height at all.

### From the point cloud, once the tile was in hand

`MASSING_LAS=~/Downloads/491000_5459000/491000_5459000.las` — 14,686,882 class 6 points out of
that tile, rasterised at 1 m. All six buildings in the block are read from it; the registry's
`surface` column says so per row, and a footprint off the tile's edge would fall back to the
rasters.

| | 2 m rasters | class 6 at 1 m |
|---|---|---|
| Park Place | 3 tiers, 17.6 / 109.0 / **140.4** | 3 tiers, 16.9 / 108.5 / **140.1** |
| Cathedral Place | 2 tiers, 59.9 / 116.4 | **1 tier**, 116.4 |
| Christ Church Cathedral | 16.5 | 15.3 |
| Bill Reid Gallery | 22.6 | 19.6 |
| HY's Steakhouse | 15.5 | 10.0 |
| *(unnamed)* | 16.5 | 15.3 |

![the two readings](docs/massing/block-raster-vs-class6.png)

Every top comes in a little lower, which is right: `hag2` is the highest return of *any* class,
so it sits on the antenna and the vent; class 6 is the building. Park Place, the case the trial
exists for, is unchanged at three tiers and 140 m.

**Cathedral Place losing its shoulder is the interesting one**, and it exposes a real property
of the clustering. `GAP = 6 m` on sorted heights is **density-dependent**: more samples means
smaller gaps between them. Measured on that footprint —

```
2 m rasters,   399 samples: largest gaps 22.4 m at 35 m, 12.5 at 23, 8.8 at 60, 8.6 at 73
class 6 @1 m, 1686 samples: largest gaps 36.0 m at 18 m,  4.5 at 76,  4.1 at 65,  3.9 at 54
```

Both agree on the one real gap — the podium/tower break. But the 2 m reading has two more gaps
above 6 m between 50 and 120, and the 1 m reading's largest in that whole range is 4.5. The
shoulder at 59.9 was a sampling artefact of the sparser grid; with four times the samples the
tower is continuous, which is what a tapered tower with a chateau roof should be.

So the denser source gives the better answer here. It also means **tier counts move when the
resolution does**, which is worth knowing before this is turned on everywhere. The fix, if it
is wanted, is to make GAP relative to the local sample spacing rather than an absolute 6 m —
not done, because it would invalidate every number in this report and needs its own pass.

### How the tiers are found

`tools/massing/tiers.py`. Per footprint:

1. Take the `hag2` cells inside it, dropping anything the canopy raster `chm2` calls a plant —
   that gate is how a 12 m maple is told from a 12 m warehouse, and it is the same gate
   `bake.py` already uses to stop Kitsilano's street trees baking as sheds.
2. Sort the heights and split at every gap wider than 6 m. Keep a group if it covers 20 m² of
   ground (as asked) and at least 5 cells.
3. Each tier gets **two** numbers: a `level` (the 80th percentile of the group — where its roof
   plane is, robust to the lift overrun and the mast standing on it) and a `cut` (the middle of
   the empty band below the group — where the tier's ground starts, robust to the parapet and
   the edge cells that read low).
4. Trace the region at or above `cut` with `rasterio.features.shapes`, simplify by 2.5 m,
   **then** clip to the footprint — in that order, so the building's own wall survives as the
   outline instead of having its corners rounded off.
5. Extrude each tier from the top of the one below. The regions nest by construction (everything
   at or above 140 m is also at or above 20), so the stack is closed.

Two things took several passes and are written up in the file where they live:

- **A tier needs two numbers, not one.** The first version derived both from one percentile and
  failed on a flat roof with noise over it: Park Place's plateau reads 135–153, the 95th
  percentile gives 143, and asking for everything at or above 143 keeps a third of the plateau.
  The tower came out 280 m² at the top instead of 1,692.
- **A sloping wall is not a staircase.** A chamfered crown clusters into a group per 2 m cell of
  slope, and drawn as prisms that is a wedding cake where the building has one slope. A tier now
  only survives if the terrace it leaves — its ground minus the tier above's — still has
  something in the middle after eroding 3 m. That turns Park Place's five spurious crown steps
  into what it is: a tower on a podium.
- **The outline tolerance has to beat the grid.** 1.2 m of Douglas-Peucker on a staircase of
  2 m treads keeps every step, because a step departs from its own diagonal by 1.41 m. The
  towers came out corrugated and the tile cost 3.5× the triangles instead of 1.46×. Nothing in
  `compare.json` said so; the drawing did.

**Overture is not thrown away.** Where its stated height agrees with the surface (within 6 m or
12%), it is used for the top tier, because the surface's percentile comes in a few metres low on
a pitched crown — Cathedral Place's chateau roof reads 105 where its parapet is at 116. Where
the two disagree badly, the surface wins and the row is flagged. 36 of 278 buildings on tile
`0_0` take Overture's number this way.

### What is flagged instead of guessed

116 of 278 buildings on tile `0_0` carry a flag. The four kinds:

- **overhang** — surface standing clear of the wall, over ground nobody has a footprint for.
  Measured in a ring 3–9 m outside the footprint with every other footprint cut out of it.
  Threshold `max(40 m², 12% of the footprint)`.
- **post-2022 construction** — a 'New Building' or demolition permit issued 2022 or later, from
  the City's `issued-building-permits`. 9,397 such permits across the city; the cloud was flown
  in 2022, so the surface may predate what is there now.
- **height disagreement** — Overture and the surface differ by more than 10 m or 15%.
- **no tierable surface** — 8 footprints, all tiny. Falls back to exactly what the bake does
  today, one prism at one height, and says so.

Getting this list down to something a person would read took two corrections, both worth
knowing:

- The overhang test fired on **97% of buildings** at first (median 142 m²). Two causes: downtown
  blocks are built party wall to party wall so a plain collar is mostly the neighbour's roof;
  and a 2 m grid puts a wall's own return in the cell straddling it, so every building has a
  one-cell halo — 180 m² of pure rasterisation slop on a 500 m² building. Cutting out the
  neighbours and starting the ring 3 m out fixed both.
- `Addition / Alteration` was in the permit filter and is useless as a flag: it covers a tenant
  fit-out and a window replacement, and every building in the trial block had one.

### The look

`tools/massing/look.py`. Material class is one of **glass / concrete / brick / metal / other**,
mapped onto the shader's existing `STY` palette so the renderer learns nothing new. Order of
evidence, and the counts over tile `0_0`:

| Source | Count |
|---|---|
| OSM `building:material` | 30 |
| Overture `class` (hangar → metal, church → masonry, parking → concrete) | 13 |
| the bake's own guess from height and area | 235 |

Getting OSM's material tags needed a second extraction pass — `osm_extract.py` keeps only
`t['name']` off a building. `tools/massing/osm_tags.py` runs osmium over the BC extract for a
bounding box and caches the full tag dicts. Downtown has 611 `building:material`, 31
`building:colour`, 1,464 `roof:shape`, and almost no `addr:*` — which is why addresses come from
the City instead.

**Colour is measured, not guessed.** All 278 buildings on tile `0_0` get a roof colour: the
median of the orthophoto inside the eroded footprint. It travels to the shader as four bytes a
vertex in a new `c` tile section — rgb plus how far to trust it — and the roof takes most of it
while the wall takes 42%, because the wall still has to carry the window bands and floor lines
that a flat colour would wash out. **No photo textures.** Tiles baked before this carry no `c`
section and are unchanged: `defaultAttributeValues` reads the attribute as zero, which the
shader takes as "nothing measured".

The shader reads `c` wherever it finds it, but **`bake.py` does not write one yet** — only
`tools/massing/build.py` does. See [What needs you](#what-needs-you).

### Material, windows and colour in `BAKE_TIERS=1`

| | palette material | facade window bands | measured roof colour |
|---|---|---|---|
| generated footprint | yes | yes | yes, with `BAKE_COLOUR` |
| hand-made model | yes, from `models.json` | yes, except four | yes, with `BAKE_COLOUR` |

The first two were already true and are not new: the tier path passes `sty` and `tint` to
`B.add` exactly as the single-prism path does, and the shader derives its window grid from the
quantised facade bearing and from `pos4.w`, the height above the building's base. Every tier of
a building is added with the same base, so the bands keep counting from the ground instead of
restarting at each step. Verified on the baked tiles: both bakes carry nine styles, tints 0, 2
and 9, `attr.z` to 172 m and **no vertex with a zero height**, which is the only thing that
would make bands impossible.

The four models with no window grid are `bc-place`, `canada-place`, `convention-centre-west`
and `science-world`. They declare `material: structure`, which is style 8, which sets `wf = 0.`
That is correct for masts, sails, a geodesic dome and a green roof.

**The measured colour was the one that was missing.** `bake.py` never wrote the `c` section —
it existed only in `tools/massing/build.py`, so the city never showed it whatever the flag said.
Fixed: the bake writes it now, for generated buildings and hand-made models alike, under
`BAKE_COLOUR` (which follows `BAKE_TIERS` unless set).

![measured roof colour](docs/city/colour.jpg)

13,128 of 18,393 vertices on the downtown tile carry a colour, in 257 distinct values. The
29% without are the structures read off the LiDAR surface, which get none on purpose — a crane
is mostly sky, and a median over one returns the asphalt underneath.

Three things had to be measured to make it affordable, and one of them changed the look:

- **patch resolution.** 0.5 m/px had fetched 288 MB of PNG before the bake was a fifth done.
  Against that baseline over seven downtown buildings, 1 m/px moves the worst single channel by
  9 of 255 and 2 m by 25. 1 m, for a quarter of the pixels.
- **patch keying.** Snapping the footprint's box to a 500 m grid keyed on which squares it
  *touched*, so a building lying across a line asked for a 1000 m patch of its own and the
  downtown tile wanted eighteen fetches. Keying on the centre with a 300 m margin makes it
  nine: 278 buildings coloured in 42 s including the fetching, 21 MB cached.
- **how much of it reaches the walls.** The first version mixed 33% of the roof colour into the
  facade and the glass visibly lost its blue — which is the thing that makes Vancouver's
  skyline read. 18% keeps the correlation without overriding the material. The orthophoto
  cannot see walls at all, so this is a hint, not a measurement.

### In the bake, behind a flag

`BAKE_TIERS=1` makes `bake.py` read roofs as tiers. Off by default, so a plain `sh tools/bake.sh`
is byte for byte what it was; on, the whole city is built this way and can be flown through.
That is how the screenshots below were taken — two phase-1 bakes from the same sources, three
minutes each, differing only in the flag.

Opt-in because it changes what the city *looks like*, not just how it is built. That is a
decision, not a flag.

The orthophoto is **April 2018, not 2022** — see [What needs you](#what-needs-you).

### Why Python and not headless Blender

Asked for either, with a reason. Python, because:

- Every input already has a reader in this repo: the Overture parquet (duckdb), the `hag2`/`chm2`
  mosaics (numpy memmap), the OSM pickle, the frame in `tools/bake/geo.py`. Blender would mean
  a third coordinate conversion and a `.blend` round trip for data that is already in the right
  frame.
- The building id has to survive into the engine's own tile format, and that format is written
  by Python (`codec.py`). Going out through glTF and back in would be a lossy detour.
- Blender's role in this repo is **authoring the hero models** — `tools/bake/models/build_*.py`
  are headless Blender scripts and they are untouched. The massing is a bake, not authoring.

Both outputs are written, so the choice costs nothing either way:

- `massing/<tx>_<ty>.bin.gz` — the engine's own tile format, the same sections as a baked `b/`
  tile plus `c`. The city can be run from it.
- `massing/<tx>_<ty>.glb.gz` — quantised glTF, positions as normalised int16 relative to the
  tile centre under `KHR_mesh_quantization` (exactly how the engine stores them, so the glTF is
  a faithful copy rather than a float rounding), gzipped. **`_BUILDING_ID` and `_TIER` are
  vertex attributes**; `asset.extras.buildings` maps the id back to the Overture UUID, name,
  address, material and tier levels. Not Draco: that needs a native encoder this repo does not
  have, to shave a file nobody streams.

### Cost

Tile `0_0` and its three neighbours, 278 buildings, measured both ways from the same arrays:

| | Tiers | As baked today | Ratio |
|---|---|---|---|
| Triangles | 10,878 | 7,449 | **1.46×** |
| `.bin.gz` bytes | 32,983 | 24,411 | **1.35×** |
| glTF `.glb.gz` | 96,883 | — | — |

This is the **worst case**. Downtown is where multi-tier buildings are: 62 of 278 here (22%),
against a house stock where one prism is the right answer and the cost is identical.

**It was 3.5× until the drawing was looked at.** The first version simplified a traced tier
outline by 1.2 m, and the outline comes off a 2 m grid as a staircase whose steps depart from
their own diagonal by up to 1.41 m — so every step survived and the towers came out corrugated.
Raising the tolerance to 2.5 m, which is what `bake.py` already uses for its mid LOD, takes Park
Place's tower tier from 91 traced vertices to 8 for a 0.5% area error, and takes the whole tile
from 25,952 triangles to 10,878. The measurements are in the comment above `SIMPLIFY` in
`tiers.py`.

### Photo candidates

`tools/massing/photos.py`, adapted from `~/Downloads/Python Script for Blender/download_references.py`.
Three changes: it takes a registry CSV instead of 32 hand-chosen landmarks; it adds a Commons
**geosearch** around each footprint (a registry row is as likely to be "1177 West Hastings
Street" as to have a famous name); and it **lists only** — no downloads, no archive, no zip.
The licence and resolution filters are the original's.

Run over all 278 buildings on tile `0_0` → `.work/tile00/photo-candidates.csv`:

| Verdict | Count |
|---|---|
| **good** — 3+ free photos ≥1600 px that match by name | 19 |
| **thin** — 1–2 such | 23 |
| **nearby only** — geotagged within 50 m, but nothing matches by name | 214 |
| low-resolution only | 2 |
| none | 20 |

The verdict had to be tightened once: counting geotagged hits the same as named matches called
all six buildings in the trial block "good", including the 143 m² unnamed one — it was being
handed the block's photographs, several of them of the cathedral across the lot line.

**19 good + 23 thin = 42 buildings on one downtown tile with enough free photography to model
by hand.** That is the list worth working from.

---

## 3. Shoreline

### The automatic pass — a list, and nothing else

`tools/massing/shoreline.py --area city` → `.work/out/over-water.csv` and `.geojson`.

Every Overture footprint at least 60% over water, against Overture's ocean and inland water and
OSM's water areas, with the ones that belong there taken out: on an OSM pier or quay, inside a
marina, `floating=yes`, houseboat, boathouse, or named for one.

```
215,867 footprints in the city area
    704 water polygons, 312 piers and quays
    211 footprints at least 60% over water
    126 kept — piers, floats, marinas
     85 with nothing to keep them
```

**Nothing was removed, and the 85 should not be removed as a batch.** Reading down them:

| | |
|---|---|
| ~49.306, −123.078 and ~49.312, −123.092 | Lonsdale Quay and the Burrard Dry Dock sheds. Real buildings on wharves OSM has not tagged as piers. |
| ~49.295, −123.126 | Coal Harbour: the marina buildings and the seaplane terminal, 1,000–3,600 m² each. |
| River Rock Conference Center, 49.197, −123.128 | Real, on the Fraser. |
| Jade Water Pavilion, 49.280, −123.104 | A pavilion over the pond in Dr. Sun Yat-Sen Garden. Exactly where it should be. |
| ~49.275, −123.136 and ~49.271, −123.131 | Vanier Park / Kits Point foreshore. |

The genuinely wrong ones are in there, but so is a working port, and a rule that deleted the
list would be wrong more often than right. Hence the second half.

`tools/massing/shore_sheet.py` draws them on the city's imagery basemap so they can be judged
by eye — kept in green, unexplained in red, clustered at 70 m so a wharf is one sheet, sorted
by unexplained area. Ten sheets in `docs/shoreline/`.

![The fourteen biggest unexplained footprints: the covered moorage in Coal Harbour](docs/shoreline/00.png)

21,713 m² of real, roofed structures standing over water, every one of them "unexplained"
because OSM has not tagged the moorage as a marina. This is the sheet that settles the question
of whether the list could have been deleted as a batch.

Two of the ten sheets come out on a blank ground: the April 2018 basemap stops before the
Fraser north arm, where half the float homes are, and does not cross Burrard Inlet to the North
Shore. The outlines are still drawn and the sheet says so.

### The manual tool — dev-only edit mode

**How to use it**

1. `node tools/dev/removals.mjs` — the writer. Binds `127.0.0.1:8799` only.
2. Serve the city on localhost (`npm run dev`, or `PORT=8791 npm start`).
3. **shift+E** turns edit mode on. A panel appears top-left with a red "localhost only" tag.
4. Pick **Circle** or **Lasso**. Drag on the city. The shape is cast down onto the ground plane
   and the buildings whose footprint centres fall inside light up — they are listed in the
   panel with their key and height, and they disappear from the render as a preview.
5. **Hide and save** writes their keys to `removals.json` at the repo root. **Undo last** takes
   the current session's last confirmation back out. **Download** gives you the file if no
   writer is running. **Esc** clears the selection; shift+E leaves.
6. `git add removals.json && git commit`, then bake. The bake skips them.

![edit mode over the Coal Harbour moorage](docs/city/edit-mode.jpg)

Five of the moorage sheds inside the circle, listed with their keys and heights, and already
gone from the render — that is the shader preview, not a removal. Confirming writes those five
keys to `removals.json`; the writer logged it and `Undo last` took them straight back out,
which is the round trip I ran before leaving the file empty.

**How to undo**

Take the key out of `removals.json` and bake again. The file is the only state — "hide" in the
browser is a shader preview that survives nothing, not a reload and not a tile eviction. The
writer also keeps the previous file as `removals.json.bak` on every save, so an accidental
confirmation is one `mv` away.

**Why it is safe in a public build**

`enabled()` in `web/src/ui/edit.ts` requires `location.hostname` to be `localhost`, `127.0.0.1`
or `::1`. `?edit=1` cannot turn it on anywhere else. `main.ts` checks that *before constructing
anything*, so on `vancouver.mattsname.com` there is no panel, no key binding and no canvas. The
writer is a separate process someone has to start — deliberately not a route on
`server/src/main.ts`, which answers the public site, is GET-only by design, and is the one thing
that must never grow a way to write to disk.

**The stable key.** This needed a change to the tile format. A building's identity used to be
its index within its tile, which means a different building after the next Overture release.
Tiles now carry a `keys` list in the header, one entry per pickable record: the first 12 hex
digits of the Overture id. 48 bits over 250,000 footprints risks a collision about one time in
four thousand, against 36 bytes a building for the whole UUID in every tile header. Hand-made
models get `model:<file>.obj` instead.

`removals.json` is committed and **empty**.

---

## 4. Gulf Islands and Saanich — plan only

Target frame: south **48.6**, west **−123.6**, keeping north 49.45 and east −122.55.
Nothing in `~/living-vancouver-port` was changed; it was read for `fetch_hrdem.py` and the
`bfe2c14` extent commit.

### Terrain

**The bake reads the wrong HRDEM block for this ground, and that is the first thing to fix.**

`fetch_hrdem.py`'s `sources()` hard-codes mosaic block `2_3` of EPSG:3979, with a comment that
the port box straddles the x = −2,000,000 seam "only by 3.6 km at the south-west corner, and
that corner is open water". The extended frame crosses that seam properly. Measured tonight by
reading a ~1 km window out of each block's 2 m DTM at a dozen places and counting cells that
carry ground:

| Probe | block `2_3` | block `1_3` |
|---|---|---|
| Downtown Vancouver | 100% | — |
| Tsawwassen | 86% | 0% |
| Sidney | **0%** | 79% |
| Swartz Bay | — | 60% |
| Brentwood Bay | — | 100% |
| Salt Spring (Ganges / Mt Tuam) | **0%** | 87% / 100% |
| Galiano S (Sturdies Bay) | **0%** | 100% |
| Galiano N (Spotlight Cove) | 0% | **0%** |
| Mayne, Pender, Saturna | **0%** | 100% / 100% / 72% |
| Gabriola, Valdes | — | 100% |
| Victoria / Gordon Head | **0%** | 100% |

Block `2_3` covers lon −123.54..−114.83 and simply stops before the islands. Block `1_3` covers
−129.46..−120.82, lat 43.41..49.39, and has them. **Both are needed** and they are
complementary: `1_3` has no Tsawwassen, `2_3` has no Sidney.

So:

- `sources()` becomes a list, and each tile reads from whichever block covers it (or tries `1_3`
  then `2_3`). The 1 m mosaic has the same block layout; the probes above are the 2 m one.
- The percentages under 100% are coastline — part of each probe box is sea — except **north
  Galiano, which is a genuine hole in both blocks.**
- **LidarBC** (`catalogue.data.gov.bc.ca`, OGL-BC) is the fill for that hole and any others. It
  is served through an ArcGIS portal rather than as a plain S3 mosaic, so it needs its index
  queried for tile URLs — a new fetcher, not a parameter change. Worth doing only for the gaps.
- Costs follow the port's own figures: a 1 km window out of the 1 m mosaic is about a megabyte,
  so the new ground is **~1.1 GB of range requests**, not the ~124 GB the same area would cost
  as LAS.
- No `chm`. HRDEM is a surface and cannot tell a tree from a warehouse. `bake.py` reads a
  missing canopy as no canopy, which is right outside the city — but it means the structures
  pass (`STRUCT_*`) has only the 5 m land cover as its vegetation gate out there, and the
  islands are almost entirely forest. **Leave `STRUCT_*` off for the islands** or they will
  extrude as a continuous 20 m wall of Douglas fir.
- Vertical datum: HRDEM is CGVD2013, the city's cloud is CGVD28GVRD, and the port measured the
  difference at +0.14 m median. Unchanged by going south.

### Buildings

Overture, as now. Measured against the current release (2026-11-18.0):

| | Buildings |
|---|---|
| Port frame as it stands | 610,052 |
| Extended to 48.6 / −123.6 | 693,305 |
| **New** | **83,253** (+13.6%) |

`fetch_overture.py` already stamps `frame.json` with the box it clipped to and refuses a cache
that no longer fits, so widening `S, W` in `geo.py` makes it refetch by itself. The same is true
of `osm_extract.py`.

What does **not** come for free, because it is City of Vancouver open data and the islands are
in the Capital Regional District and the Islands Trust:

- **addresses** — `property-addresses` stops at the city line. The trial's address join would
  return nothing south of the Fraser. BC's `DataBC` civic address file is the equivalent and is
  a different schema.
- **street trees** — `trees.csv` likewise. The islands would fall back to canopy maxima, which
  is what the rest of the frame already does.
- **the 2022 orthophoto and the classified point cloud** — city only, and both blocked anyway.

### Tile count and size

Measured, not estimated: a decimated read of both HRDEM blocks over the extended box, mapped
back to 1 km frame tiles.

| | |
|---|---|
| Full rectangle of the extended frame | 77 × 95 = **7,315 tiles** |
| Tiles with measured ground in it | **3,362** |
| …of which are new ground (south of 48.99 or west of −123.30) | **1,140** |
| Port's current corridor areas | 1,292 |

So the islands add roughly **+88% tiles** on the port's current workload if the corridor
approach is kept — which it should be. Follow the `bfe2c14` precedent exactly: add an
`AREA_BOXES['islands']` list of boxes hugging the Saanich Peninsula, the southern Gulf Islands
and Gabriola/Valdes, rather than the rectangle, which is 7,315 tiles against ~1,140 of land and
the difference is the Strait of Georgia.

Byte estimate from the current city's own figures: a downtown `b/` tile is ~39 KB and a rural
one far less; the islands are mostly `g/` ground and `f/` far tiles. Call it **150–250 MB added
to the city download** at full detail, which is the reason for the next section.

### Keeping downtown's performance unchanged

The mechanism already exists and needs no engine change. `meta.json` lists which tiles exist
*per kind* (`g`, `f`, `b`, `m`, `l`, `t`), and `City.have[k]` is consulted before a request —
the client simply never asks for a tile that is not listed. So:

**Bake the islands as far tiles only.** `f/` (4 km ground) and `l/` (4 km far buildings), with
no `b/`, no `m/`, no `t/`. In `bake.py`'s job builder, `rng` drives the `b` and `g` jobs and
`fr` drives `f`; build `rng` from the detailed areas only and `fr` from detailed ∪ coarse. At
30 km from downtown the islands are a silhouette, which is all `f`/`l` draw anyway.

That keeps the per-frame cost flat: the far tiles are already in the budget's cheapest class,
the LOD selection is by distance and does not change, and the tile cache (`budget = 260e6`)
evicts by last-used, so islands nobody is looking at cost nothing.

### Precision in the larger frame

Four things, in order of how much they matter:

1. **The frame is a local equirectangular projection about 49.2827 N, and the error grows
   southward.** `x = (lon − LON0) × M_LON` with `M_LON` fixed at 72,700 m/°. At 48.6 N the true
   figure is 73,640 — the model compresses east–west by **1.35%** at the southern edge. An
   island 10 km across is drawn 135 m too narrow. Everything stays self-consistent because
   every source goes through the same `fwd()`, so nothing misaligns against anything else; what
   is wrong is the shape against the real world, and north–south against east–west. Tolerable,
   but it is a real quality floor and it should be written down rather than discovered later.
   The fix, if it is ever wanted, is a proper projection (UTM 10N) in `geo.py` and
   `shared/geo.ts` together — and that invalidates every baked tile and every saved view.

2. **The far tiles are already at 98% of the coordinate budget.** Tile coordinates are int16 at
   1/16 m, so ±2,047.9 m from the tile centre. A 4 km far tile reaches ±2,000 m. There is 48 m
   of headroom. Nothing about the islands changes that, but **do not increase the far tile
   size** to cover more ground with fewer tiles — that is the obvious optimisation for an area
   this large and it would silently clip geometry. This bit tonight, in fact: putting the
   hand-made models into the far mesh put Lions Gate, 864 m end to end, 1,559 m from its far
   tile's centre, which clears the budget by about 50 m. `bake.py` now drops and logs anything
   that would clip rather than smearing it into a wall.

3. **The height grid trebles.** `height.bin` is the whole frame at 31.25 m cells: 1,793 × 1,665
   today, **2,465 × 3,041** extended — 7.5 M cells, 15 MB as int16, and the same again as a
   half-float R texture in VRAM. It is one file fetched before the city draws, so it is on the
   critical path for *every* viewer including phones. 2,465 × 3,041 is inside the common 4,096
   texture limit, but not by much. If this becomes a problem the answer is to drop the far
   half of the frame to 62.5 m cells, which needs a two-level height grid.

4. **The `hag2`/`chm2` mosaics go from 1.4 GB to 3.6 GB each** at 2 m. Disk only — they are
   memmapped — but `rasters.py` builds them in memory in strips and the working set grows with
   frame width. Worth checking before the first full run.

---

## Screenshots

Two phase-1 bakes from the same sources, three minutes each, differing only in `BAKE_TIERS`.
Same four camera poses, same hour (13:00, so the sun is up), interface hidden, labels off.
Plain city `95b912b95c`, tier city `c013f0e0b7`.

### Downtown from the south-east

![skyline](docs/city/skyline.jpg)

The whole point, in one pair. The city as baked now is a plateau with a few towers on it; read
as tiers it has a skyline. Canada Place's white sails are on the right of both — those come
from tonight's cherry-picks, not from the tiers.

### Over the trial block

![the trial block](docs/city/block.jpg)

Burrard and Hornby. The crowns are the thing to look at: the chamfered and stepped tops that
were flat lids now step, because a tier is only kept when the terrace it leaves survives a 3 m
erosion. Frame rate 60 against 54 — the only view where it moved at all, and that is 775,769
triangles against 762,259.

### Coal Harbour from Stanley Park

![Coal Harbour](docs/city/harbour.jpg)

The waterfront towers. Also the clearest look at the over-water footprints from §3: the sheds
on the piers at bottom right are in that list of 211.

### Burrard and Granville bridges

![the bridges](docs/city/bridge.jpg)

Mostly here to check the bridge commits. Burrard's arch and its galleries are drawn from
`burrard.obj` with the deck forced to 36 m — without that the bake reads the arch crown off the
LiDAR and runs the roadway over the top of the steel at 46 m. The buses are on the deck rather
than in the water.

### What it costs on screen

| View | Triangles now | With tiers | FPS |
|---|---|---|---|
| Downtown from the south-east | 824,269 | 833,760 | 60 → 60 |
| Over the trial block | 762,259 | 775,769 | 58 → 54 |
| Coal Harbour | 628,071 | 633,430 | 60 → 60 |
| The bridges | 975,204 | 987,380 | 60 → 60 |

Between 0.9% and 1.8% more triangles on screen, which is much less than the 46% more in the
`b/` meshes, because what is on screen at these distances is mostly ground, water, trees and
the mid LOD. Frame rate is unchanged except in the one close view, where it is 54 instead of 58
on a machine that was also running a dev server and a browser.

## Decisions I made

1. **Used the 2 m LiDAR rasters, not class-6 points.** Asked for "classified LiDAR 2022 building
   points". The City serves the cloud from `webtransfer.vancouver.ca`, behind Cloudflare, which
   answered tonight's scripted `HEAD` for `491000_5459000.zip` — the one tile the trial needs —
   with **403**. `fetch_lidar.py` has carried instructions for this since it was written. The
   `hag2`/`chm2` mosaics are rendered from those same classified points at 2 m, which gives 698
   samples over Park Place's footprint; enough to separate a 140 m tower from a 20 m podium with
   hundreds to spare. `surface.py` reads class 6 out of a LAS when `MASSING_LAS` names one, so
   the moment the file exists the pipeline uses it.
2. **Used the April 2018 imagery basemap for roof colour, not the 2022 orthophoto.** Same host,
   same 403, and the 2022 tiles are MrSID/ECW which rasterio cannot open without a GDAL built
   against proprietary SDKs. `maps.vancouver.ca`'s ArcGIS `Basemap/april_2018` service answers
   without complaint and is ~0.4 m/px. Four years older than the cloud; a roof is resurfaced on
   a twenty-to-forty year cycle and everything in the trial block was standing in 2018. It is
   the wrong source for anything about *change*, which is why post-2022 construction is flagged
   from building permits instead.
3. **Python, not headless Blender, for the massing.** Reasoned in §2 above. Blender still builds
   the hero models and those scripts are untouched.
4. **Both a `.bin` and a `.glb` are written.** The ask said compressed glTF; the engine reads
   its own format. Writing both from the same arrays costs one function and makes the triangle
   counts in this report provably the same geometry the city would draw.
5. **Quantised glTF rather than Draco.** `KHR_mesh_quantization` + gzip. Draco needs a native
   encoder this repo does not have, and the `.glb` is an interchange copy nobody streams.
6. **Skipped `6670ee4` and the `deploy/city.env` hunk of `0344e72`** as port-only, per the
   instructions. Recorded in the cherry-pick commit message.
7. **Did not run a full-city bake.** Only `phase1`, twice — once plain and once with
    `BAKE_TIERS=1` — which is what the screenshots are. Three minutes each at two workers.
8. **Ran `osm_extract.py` into the worktree, not into `.geo`.** The cherry-picked `59822aa`
   added a 16th field (`bridge:structure`) to the road tuple, and the cached
   `.geo/osm/layers.pkl` was built by the 15-field version — the bake dies at line 103 on it.
   `.geo` is read-only by your rules, so the new pickle went to `.work/geo/osm/layers.pkl` and
   the bake was pointed at `.work/geo`, which symlinks everything else from `.geo`. **This also
   means your `~/living-vancouver` cache is now stale against this branch's `osm_extract.py`** —
   see [What needs you](#what-needs-you).
9. **Used your git email (`mattsname@gmail.com`) as the Commons API contact.** Wikimedia's
   terms require a contact in the User-Agent, and the script this was adapted from takes one as
   `--contact`. It goes to Wikimedia in a request header, nowhere else. Change it with
   `--contact`.
10. **Split the registry's single `notes` column into `flags` and `notes`.** With one column, 273
    of 278 buildings came back "flagged", 103 of them merely because Overture has building parts
    — true, and no reason for anyone to go and look.
11. **Did not touch the 211 over-water footprints.** Instructed, and correct: the list contains a
    working port.
12. **Baked with `BAKE_JOBS=2`, not the default 6.** Four workers were being killed on this
    machine with Chrome holding a loaded city and the dev server running. Two is slower and
    finishes. `bake.py`'s own comment already says memory binds before cores do; it is sized
    for a machine doing nothing else.

---

## What needs you

1. **The LiDAR point cloud.** `https://webtransfer.vancouver.ca/opendata/2022LiDAR/491000_5459000.zip`
   in a browser, into `~/Downloads`, then `unzip` it. That one tile covers the whole trial area.
   `MASSING_LAS=~/Downloads/491000_5459000.las` then reads the tiers from class 6 points at 1 m
   instead of the 2 m surface, per footprint, falling back to the rasters off the tile's edge.
   The bake's own `LIDAR_SRC=~/Downloads` takes the `.zip` directly and does not need unzipping.

   *Corrected the morning after:* when this was first written the `MASSING_LAS` hook did not
   exist — `las_points()` was in `surface.py` and nothing called it, so the sentence above
   described something that would have done nothing. `LasSurface` is the hook, and
   `python tools/massing/surface.py` checks the whole path against a synthetic tile so the
   1.5 GB download is not the first time it runs.
2. **The 2022 orthophoto, if you want the roofs read from 2022 rather than 2018.** Same host,
   same browser workaround, and it needs a MrSID or ECW reader — a GDAL built with those drivers,
   or a one-off conversion to GeoTIFF. Not worth it unless the four-year gap bothers you.
3. **Your `~/living-vancouver/.geo/osm/layers.pkl` is stale against this branch.** The bridge
   commit changed the road tuple's shape. Before baking in the main worktree, re-run
   `tools/bake/osm_extract.py` there — or copy `.work/geo/osm/layers.pkl` across, which is the
   same thing and nine minutes faster.
4. **A judgement call on the 85 over-water buildings.** The tool is built and
   `removals.json` is empty by design. `.work/out/over-water.geojson` drops into any map viewer
   if you would rather look at them on a map than in the city.
5. **Whether `BAKE_TIERS=1` should become the default.** It is opt-in: a plain `sh tools/bake.sh`
   is exactly what it was. Turning it on changes what the city looks like, and that is your
   call, not a flag's. What is still missing before it could be the default: `bake.py` does not
   emit the `c` colour section (only `tools/massing/build.py` does), and the 116 flagged
   buildings on the downtown tile have not been looked at.

---

## How to see it

```sh
cd /Users/lng32/lv-geometry

# the city, both ways. BAKE_JOBS=2 if anything else is running.
BAKE_JOBS=2 .geo/venv/bin/python tools/bake/bake.py .work/geo web/public/city phase1
BAKE_TIERS=1 BAKE_JOBS=2 .geo/venv/bin/python tools/bake/bake.py .work/geo .work/city-tiers phase1
#   .work/geo is this worktree's view of .geo: symlinks to everything except osm/, which holds
#   the layers.pkl the bridge commit's 16-field road tuple needs. Nothing is written into .geo.

# the massing trial, the block
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/build.py --area block --out .work/out

# the whole downtown tile, which is where the numbers in this report come from
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/build.py --tile 0 0 --out .work/tile00

# buildings over water
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/shoreline.py --area city --out .work/out

# which buildings have usable Commons photography
PYTHONPATH=tools/massing .geo/venv/bin/python tools/massing/photos.py \
  .work/tile00/registry.csv --contact mattsname@gmail.com

# the dev edit mode
node tools/dev/removals.mjs &          # the writer, 127.0.0.1:8799
npm run dev                            # then shift+E on localhost
```

Outputs, all under `.work/` (gitignored, rebuilt by the commands above):

| Path | What |
|---|---|
| `.work/out/registry.csv` | the trial block, 6 rows |
| `.work/tile00/registry.csv` | the downtown tile, 278 rows |
| `.work/tile00/compare.json` | triangles and bytes, tiers against the current bake |
| `.work/tile00/massing/*.bin.gz` | the tier mesh in the engine's tile format |
| `.work/tile00/massing/*.glb.gz` | the same geometry as quantised glTF |
| `.work/tile00/current/*.bin.gz` | the same buildings as the bake draws them, for weighing |
| `.work/tile00/photo-candidates.csv` | 278 buildings × up to 8 Commons candidates |
| `.work/out/over-water.csv` / `.geojson` | the 211 footprints over water |

Committed: `tools/massing/` (11 modules), `tools/dev/removals.mjs`, `web/src/ui/edit.ts`,
`removals.json`, and the `bake.py` / `buildings.ts` / `tiles.ts` changes.
