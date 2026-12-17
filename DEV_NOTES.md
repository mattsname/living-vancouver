# Known rough edges

Things that are wrong, or only half right, and were left that way on purpose. Each one says
what was observed, what is suspected, and where to start. Nothing here is a mystery nobody has
looked at — they are all places where looking stopped before the cause was found.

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
