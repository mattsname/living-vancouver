# Known rough edges

Things that are wrong, or only half right, and were left that way on purpose. Each one says
what was observed, what is suspected, and where to start. Nothing here is a mystery nobody has
looked at — they are all places where looking stopped before the cause was found.

## The parade reconstruction may be an hour late

**Unresolved, and Matt can settle it in one word**: the crowd model runs 14:00–17:30, and the
evidence says it should probably be 13:00–16:30. The 3D crowd layer and the standalone page
both take their clock from `OBSERVATIONS` in `scripts/crowd_model.py`, so a single edit there
moves all of it; nothing else needs touching, because the renderer derives the window from the
model's own `date`, `from`, `to` and `tz`.

**What is wrong.** The capture laptop's clock was on **MST (UTC−7)** while Vancouver was on
**PST (UTC−8)**. Every time written as text into the event capture's `notes` is therefore an
hour ahead of Vancouver, and those texts are what the observation list was built from. The
`ts` column beside them is plain epoch and is not affected.

**Measured, 21 December:**

| | |
|---|---|
| `date +%Z` on this machine | `MST -0700` |
| note `ts` 1797710332 | 19:58:52 UTC = **11:58 Vancouver** |
| capture window by `ts` | 11:58 → 16:59 Vancouver, not 12:58 → 17:59 |
| note at `ts` 12:33:52 | reports corridor delays "at 13:00 → 13:10 → **13:25**" |
| own clip filename | `PXL_20261219_213119025.mp4` = 21:31:19 UTC = **13:31 Vancouver** |
| the model puts that clip at | **14:32** |

The delay note is the clean proof: a note written at 12:33 cannot report a measurement taken at
13:25, so its quoted times run an hour ahead of its own `ts`. Pixel filenames are UTC, so the
clip is independent, device-stamped evidence of when the procession passed Marinaside — and it
agrees with the `[recalled]` note at `ts` 13:30, "Crowd walks past on the Marina side". Every
recalled note lines up with the model at exactly −60 min, right through to "all closures lifted"
at `ts` 16:30 against the model's 17:30.

**What argues the other way**, and why this has not simply been changed: one observation,
14:15, is sourced to a *reference clip captioned "Plaza of Nations 2:15 pm"*. A third party's
caption would be in Vancouver time and would not have the MST problem. It is also the one
observation whose text — a crowd lining both sides, waiting, road still open to cars — could
describe either side of the procession, so it is weak against the filename. And the "scheduled
~2:00pm **local**" note has the same word "local" in it that the rest of the file gets wrong.

**Attempted and inconclusive**: looking for the closure in the measured bus data. Corridor mean
delay (buses within 160 m of the route) is noisy all afternoon, +1372 s at 15:55 and +936 s at
15:10, with no single signature. Counting buses physically on the route (within 35 m) gives two
minima, 13:00 and 14:10. Neither picks an hour. The capture is in
`events/2026-12-19-mls-cup-parade.db`; the queries are in the commit message.

## The removals edit mode misses small geometry

**Observed** (16 December, by Matt): selecting works on downtown towers and does not seem to
work on small, low buildings — the covered moorage sheds in Coal Harbour named as the case.

**Suspected**, in the order worth checking:

1. **The preview, not the selection.** The shader hides a fragment when it is inside a box *and*
   `vW.y` is within `[base - 1, top + 1]` (`uHideY` in `web/src/engine/buildings.ts`). Every
   building is extruded from 3 m *below* its base, so the bottom 3 m of every wall is outside
   that range and stays drawn. On a 140 m tower, 3 m of skirt left behind is invisible. On a
   6 m shed it is half the building, and it reads as "nothing happened". The panel would still
   be listing them correctly.
   → Check by reading the count in the panel rather than the picture. If the count is right,
   this is it, and the fix is to widen the lower bound to `base - 4`.
2. **Centre-in-polygon.** `City.within` takes a building whose footprint *centre* falls inside
   the ring. A marina shed is a few metres across, so a ring drawn to look generous on screen
   can still fall between them.
3. **The cap.** `HIDE_N = 48` boxes. Past that the panel lists everything but the preview only
   hides the first 48, and the toast says so — easy to miss.

## alt+drag to subtract from a selection

**Observed** (16 December): written, and on its first real test it cleared the whole selection
instead of the part under the shape — 8 selected, alt+drag over the second of two regions, 0
left. Cause not found. Taken back out rather than shipped, because a selection tool that
silently drops work is worse than one that cannot subtract. `Clear` and redraw does the job.

The code that was removed is three lines in `EditMode.up()`, building a `Set` of the shape's
hits and filtering `this.found` by it. It looks right, which is the point of writing this down:
start by checking what `hits()` actually returns for the subtract shape, not by rereading the
filter.

## The islands have no LiDAR, and will not look like the mainland

**Measured** (17 December, before the first island bake). HRDEM stops before the Saanich
Peninsula and the Gulf Islands. The `no data (water or outside coverage)` lines over those
tiles in the fetch log are literal — NRCan does not cover them.

| corridor | DTM from HRDEM | LiDAR surface | canopy | Overture buildings, with a height |
|---|---|---|---|---|
| `saanich` | **0.0%** | **0.0%** | 0.0% | 14,174, 82.8% |
| `gulf` | **1.0%** | 0.6% | 0.0% | 12,684, 79.9% |
| `sunshine` | 64.6% | 31.0% | 0.0% | 8,382, 42.3% |
| `mainland` | 81.3% | 68.7% | 6.4% | — |
| `phase1` | 94.9% | 82.9% | 76.5% | 7,402, 52.5% |

So what the islands get is: **ground from the Terrarium backfill** — zoom 13, about 19 m/px at
this latitude, against the mainland's 1 m, but real relief and not flat (saanich median 55 m and
max 708 m over land, Swartz Bay 0.0 m at the berth with 49.9 m within a kilometre, Langdale
18.6 m with 90 m behind it) — and **buildings from Overture's declared heights**, which are
better covered there than downtown is, because downtown leans on the measured surface instead.

What they do not get: trees, measured roof heights, and the roof tiers and colour, all of which
read the LiDAR surface and have nothing to read. Expect Salt Spring to be a green hill with
correctly-sized boxes on it, and expect the seam where `sunshine` crosses into HRDEM at 31% to
be the visible one.

This is good enough for what the widening was for — the ferries arrive somewhere, and the
somewhere has hills and houses. The fix, if it ever matters, is LidarBC: the province publishes
open LiDAR over much of the Gulf Islands that HRDEM does not carry. That is a new fetcher and
hours of downloading, not a tweak, so it has not been attempted.

## The tier clustering is density-dependent

`GAP = 6 m` on sorted roof heights finds more structure in sparse data than in dense. Measured
on Cathedral Place: the 2 m rasters' 399 samples leave gaps of 8.8 and 8.6 m between 50 and
120 m, and 1,686 class 6 points at 1 m leave nothing above 4.5 m over the same range. The
denser source is right — it is a tapered tower — but it means tier counts move when resolution
does. Making `GAP` relative to the local sample spacing is the fix; it invalidates every number
in `OVERNIGHT_REPORT.md`, so it wants its own pass.

## The bake is memory-bound on a busy machine

`BAKE_JOBS` defaults to 6. With a browser holding a city and two dev servers running, three
workers were enough to have the main process OOM-killed repeatedly — free memory at 0.6 GB,
workers then dying with `BrokenPipeError` because the parent had gone. The full phase 1
tier+colour bake has not completed in one run; six tiles is the most it has managed.

The real fix is `fork` instead of `spawn`, which would share the parent's 2 GB of Overture and
rasters copy-on-write and remove the two-minute per-worker re-import as well. It is not a small
change to make unsupervised: `fork` with threads is a known source of deadlocks and rasterio
may use them.

**The widened frame made this worse** (17 December). `hag2.npy` and `chm2.npy` are 3.27 GB each
now and are `mmap_mode='r'`, so they cost page cache rather than resident memory and are shared
between workers — that part is fine, and `phase1` baked clean on the new frame in 238 s. But
`dtm10f.npy` is loaded whole, per worker, and the frame took it from ~112 MB to 281 MB; the
height grid went from 11.9 to 28.8 MB the same way. Across seven processes that is ~2.2 GB of
fixed cost against the old ~0.9 GB, on top of mmapping 6.5 GB of raster over the whole frame
instead of one corner of it. `BAKE_JOBS=6` measured 7.8 GB before, so budget ~9 GB now, and
drop to `BAKE_JOBS=4` if the full bake starts getting killed — the resume sidecars make that
cheap, which is the point of having them.
