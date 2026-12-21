# Known rough edges

Things that are wrong, or only half right, and were left that way on purpose. Each one says
what was observed, what is suspected, and where to start. Nothing here is a mystery nobody has
looked at — they are all places where looking stopped before the cause was found.

## The parade capture's epochs are an hour behind the clock it was kept by

**Settled, 21 December, by Matt**: the wall clock is right — the procession passed Marinaside at
**14:32 Vancouver** — and it is the timezone that is wrong. So `scripts/crowd_model.py` is
correct as written, 14:00–17:30, and nothing in the model changed. What moved is the capture:
`tools/event-frames.mjs --shift 3600` puts the recording back under the clock it was kept by
before writing it out.

The check that this is a correction and not a fudge to make a picture line up: unshifted, the
capture reads 11:58–16:59 and stops **31 minutes short of the parade's own end**; shifted, it
reads 12:58–17:59 and contains the whole of 14:00–17:30 with an hour to spare at the front. A
recording made to cover an event covers it. Verified in the city afterwards — 118 buses at
14:32, 125 at 17:20, where 17:20 had been empty.

### What follows, kept here because it is the evidence the shift rests on

The capture machine was on **MST (UTC−7)** while Vancouver was on **PST (UTC−8)**, so every time
it *displayed* — and wrote as text into the notes — is an hour ahead of what its epochs decode
to in Vancouver.

| | |
|---|---|
| `date +%Z` on this machine | `MST -0700` |
| note `ts` 1797710332 | 19:58:52 UTC = 11:58 Vancouver, but was logged as 12:58 |
| note at `ts` 12:33:52 | reports corridor delays "at 13:00 → 13:10 → **13:25**" |
| own clip filename | `PXL_20261219_213119025.mp4` = 21:31:19 UTC |
| the note derived from it | 14:31:19 "local", i.e. UTC−7 |

The delay note is the thing that makes it unambiguous that two clocks are in play: a note
written at `ts` 12:33 cannot report a measurement taken at 13:25, so its quoted times run an
hour ahead of its own epoch column.

### Measured against ground truth, and the shift is exactly right

The Helsinki box has been recording continuously on correct NTP time, and its own `living.db`
still held 19 December when this was looked at. That is an **independent recording of the same
afternoon, by a correctly-clocked machine** — so the capture can simply be laid over it and the
offset read off. Done on the server, over bus positions only, at five candidate offsets:

| offset | bus pairs | median error | mean |
|---|---|---|---|
| −2 h | 421 | 2,789 m | 3,589 m |
| −1 h | 873 | 2,065 m | 3,046 m |
| 0 | 1,369 | 4,606 m | 4,787 m |
| **+1 h** | **1,466** | **0 m** | **25 m** |
| +2 h | 1,443 | 4,576 m | 4,803 m |

Median zero across 1,466 comparisons: at +1 h the imported positions are the recorded positions,
to the five decimal places both store. Every other offset is kilometres out. So the capture's
epochs were **an hour behind absolute time** — the laptop's clock was slow, not merely mis-zoned.

That also explains why the display was right while the epochs were wrong, which had looked like
a contradiction: a clock an hour slow, in a zone an hour ahead, shows the correct Vancouver wall
time. The two errors cancel on screen and compound in the epoch. Matt's "the timezone is messed
up but 14:32 is correct" is exactly that, and it is now measured rather than recalled.

The Pixel filename falls out of the same arithmetic: `PXL_20261219_213119025` is an hour behind
the true 22:31 UTC, so the phone carried the same slow clock. The earlier worry that `PXL_` names
being UTC put the clip at 13:31 is answered — it would, if the phone had been right.

**The server's own recording is gone by now**: 48-hour window. A snapshot of it was taken to
`parade-truth.db` on the box before it rolled off. The import does not depend on it any more —
the number above is the result — but it is the only other copy of that afternoon.

**Attempted and inconclusive**: looking for the closure in the measured bus data. Corridor mean
delay (buses within 160 m of the route) is noisy all afternoon, +1372 s at 15:55 and +936 s at
15:10, with no single signature. Counting buses physically on the route (within 35 m) gives two
minima. Neither picks an hour.

## A rolling window will eat a kept event

`living.db` is pruned to `FRAME_HOURS` (48) every fifteen minutes, which is right for "what
happened recently" and fatal for "the afternoon of the nineteenth". The parade's frames went
into it first, worked, were verified in the browser, and were **silently gone on the next prune
tick** — 7,348 frames down to 163, which is what sent me looking.

Kept events now live in `data/events.db`, which nothing prunes and nothing writes to at runtime;
`/api/history/block` falls through to it for any block the rolling window does not have. The
slider's range is still the rolling window's on purpose — an event is reached by name, from the
Playback section, not by scrubbing back through days of nothing.

It deploys as of 21 December. `push.sh` stages a **named list** of build-output files and copies
them into the container's volume, and `events.db` is now on it. That list is named and not a
wildcard for a reason the file spells out: `living.db` and `transit-log.db` accumulate *on the
server* and are the record the deployment exists to collect, so pushing a local copy over them
would destroy months of history. `events.db` is the exception — authored here, read-only there,
never written to at runtime — so sending ours over theirs is right.

## The deployed container thinks Vancouver is UTC−7

**Measured, 21 December.** Inside the running container on the Helsinki box:

```
container: 21:00Z on 19 Dec 2026 -> 14:00 America/Vancouver, offset GMT-07:00   node v22, full ICU
this Mac:  21:00Z on 19 Dec 2026 -> 13:00 America/Vancouver, offset GMT-08:00
```

Its tzdata has Vancouver on permanent daylight time. **−8 is the right one**, and the parade
settles it independently: the clip's true epoch is 22:31Z — its filename plus the measured hour
— and Matt puts the procession at Marinaside at 14:32. At −8 that is 14:31. At −7 it would be
15:31.

It bit immediately. `tools/event-from-history.mjs`, run in the container, converted a window
asked for in local time an hour early and stopped at 17:00 — **half an hour before the parade
ended** — while reporting times that looked right, because the same wrong zone formatted the
output. The tool takes a trailing `Z` now and the parade window is extracted in UTC.

Worth knowing beyond that tool: anything server-side that formats a Vancouver wall clock is an
hour out in that container. The browser is unaffected, and the crowd layer derives its window
in the browser, so the live parade is correct. A viewer whose own browser carried that tzdata
would see the crowd an hour off — the model file carries `tz` and derives the offset, so this
is worth replacing with an explicit offset if it ever comes up.

## A stale -wal will corrupt a database you replace under it

`events.db-wal` and `-shm` describe the bytes that were in `events.db` a moment ago. Replace
the database and leave them, and the next open replays one file's journal onto another:
`SQLITE_CORRUPT: database disk image is malformed`, on a file whose sha256 matches the known
good copy **exactly**. That is what makes it confusing — the bytes are right, the sidecars are
not. It happened on both ends of the same deploy, 21 December.

`deploy/push.sh` removes the sidecars of any `.db` it installs now. It does this only for the
files it is replacing: `living.db`'s sidecars belong to the live recording and are never
touched. Locally, delete `data/events.db-wal` and `-shm` after replacing `data/events.db` by
hand, and stop any dev server first — a server holding the old database open will write them
straight back.

## The removals edit mode missed small geometry — fixed

**Observed** (16 December, by Matt): selecting works on downtown towers and does not seem to
work on small, low buildings — the covered moorage sheds in Coal Harbour named as the case.

**It was suspicion 1, the preview rather than the selection**, and the note that recorded that
suspicion had the number wrong. The shader hid a fragment inside the box whose `vW.y` fell in
`[base - 1, top + 1]`, and buildings are extruded from **`below=4.0`** metres under their base
(`extrude()` in `tools/bake/bake.py`, the default path) — not the 3 m this note claimed. So
3 m of skirt stayed drawn, and the fix this note proposed, `base - 4`, would have left a
hairline. It is `base - 5` now, erring a metre deeper to match the `+1` at the top.

**Why it showed on sheds and not towers**, which took a picture to see: the skirt is below the
footprint, so on land it is underground and nobody ever sees it. The Coal Harbour sheds stand
over *water*. Their skirt is the bit in the water under the shed, and hiding the shed left a
hollow open-topped box floating there — unmistakably "nothing happened".

**Measured** on the shed at (-406.6, -907.8), base 3.25 m, top 6.5 m, 3.3 m tall. The old bound
is reproducible without reverting anything: pass `base + 4` to `setHidden` and `base - 5`
behaves exactly as `base - 1` did. Old bound, the box in the water; new bound, clean water, with
the six-storey block beside it untouched. Then 21 downtown buildings at once, 155 m and 140 m
towers among them, hidden to bare ground with streets, trees and traffic intact and no
neighbours clipped.

**A second bug found beside it**, in `City.within` (`web/src/engine/tiles.ts`). One Overture
footprint can be several info rows, and the merge grew the union's box and its `top` but kept
the **first** part's `base`. A part sitting lower than the first one read therefore started
below the hide range and stayed drawn. It takes `Math.min` of the bases now.

**Still true, and still worth knowing** if this ever looks wrong again:

- **Centre-in-polygon.** `City.within` takes a building whose footprint *centre* falls inside
  the ring. A marina shed is a few metres across, so a ring drawn to look generous on screen
  can still fall between them. Read the count in the panel, not the picture.
- **The cap.** `HIDE_N = 48` boxes. Past that the panel lists everything but the preview only
  hides the first 48, and the toast says so — easy to miss.
- **Over-hiding is possible now and is the cheaper mistake.** The bound is a box, so a neighbour
  sunk up to 5 m below this one inside the same XZ footprint is clipped in the preview too.
  Nothing was seen doing it downtown. It is cosmetic and dev-only: the real removal happens at
  bake time from `removals.json`, keyed by building and not by box.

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
