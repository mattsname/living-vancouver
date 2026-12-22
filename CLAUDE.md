# Living Vancouver

A live 3D miniature of Vancouver in the browser. Geometry is **baked once** from open data into
`web/public/city`; the moving parts — buses, ferries, ships, aircraft, trains, tide, weather —
are polled continuously by one Node process and streamed to the client. It is a Three.js scene
with hand-written shaders, not a map library over a basemap.

A port of [Living Boston](https://github.com/RealMithrandir/living-boston) by another author.
The renderer, adapter framework and architecture are theirs.

## The three parts

| | | |
|---|---|---|
| `tools/bake/` | Python, run by hand | open data → `web/public/city` |
| `server/` | Node, always on | polls feeds, serves `/api/*` |
| `web/` | Three.js | draws the city and everyone moving in it |

`shared/` is the only code both server and web import. `registry/` declares every data source.

## The frame, and the one invariant

Everything is metres from `CENTER` (49.2827, -123.1207). x is east, **z is negative north**
(`shared/geo.ts`), and the bake's Python calls that same axis `n`, positive north — so `z = -n`
when reading between them.

The frame is stated **twice** and the two must agree:

- `tools/bake/geo.py` — `S, W, N, E` for the bake
- `shared/model.ts` — `BOUNDS` for the live feeds

Anything else that needs the frame **derives it** rather than restating it. The camera's reach
in `web/src/engine/camera.ts` was four hand-fitted literals, and when the frame widened to the
islands the city went somewhere the UI would not follow. An assertion in `geo.py` now refuses an
`AREA_BOXES` entry that leaves the frame, because a box outside it does not fail — the height
grid is only built across the frame and `bake.py` clamps to its edge, so the tile quietly gets
the edge's height with no ground under it.

## Running it

```sh
npm run dev                       # server + web, localhost:5173
AREA=phase1 sh tools/bake.sh      # 42 tiles, minutes — use this to check a bake change
sh .geo/bake-all.sh               # the whole city, 4,545 tiles, ~41 min, retried and resumable
```

`AREA` is defined by `AREA_BOXES` in `tools/bake/geo.py`. `all` is the mainland plus the three
island corridors — not the full rectangle, which is mostly open Strait.

Baking is memory-bound: `BAKE_JOBS` defaults to 6 and wants ~9 GB. A killed bake resumes from
its `.resume` sidecars, so dropping to `BAKE_JOBS=4` costs only the tiles still to go.

Edit mode (draw round buildings that should not exist, write them to `removals.json`) is
dev-only: **shift+E** on localhost.

## The parade

One afternoon is replayable inside the city: 19 December, the MLS Cup parade. Two halves, and
they must not be confused — the **crowd is a reconstruction**, the **vehicles are measured**.

```sh
.geo/venv/bin/python tools/parade_areas.py              # OSM -> car park, plaza, kerb widths
python3 scripts/crowd_model.py --json web/static/parade/mls-cup-2026.json
python3 scripts/crowd_model.py                          # the same model as a standalone page
# the replay's vehicles. No --shift: the capture's clock was right. Give times as UTC.
node tools/event-frames.mjs events/2026-12-19-mls-cup-parade.db --db /tmp/cap.db
node tools/event-from-history.mjs /tmp/cap.db --from 2026-12-19T20:30Z --to 2026-12-20T00:30Z
```

The capture is a box around the route at 30 s and does not expire; the server's own rolling
recording is the whole frame at 15 s but prunes after `FRAME_HOURS` and only reaches back to
14:45. The parade uses the capture, which covers all four hours. **Pass times as UTC (`Z`)**,
and read `shared/time.ts` before touching any clock here — Vancouver is UTC−7 year-round now
and the runtimes disagree about it. `DEV_NOTES.md` has the whole story, including the
measurement I got backwards.

`scripts/crowd_model.py` has one `build()` and two consumers, so the page and the city cannot
drift apart. Its inputs live in the gitignored `work/crowd/`; the model it writes is committed,
because `work/` never reaches the deploy. The crowd layer derives its window from the model's
own `date`/`from`/`to`/`tz`.

Kept events go in `data/events.db`, **never `living.db`** — that one is pruned to `FRAME_HOURS`
(48) and will quietly eat a two-day-old parade fifteen minutes after you import it. The server
falls through to `events.db` for any block the rolling window lacks. `event-frames.mjs` is
idempotent and prints its own undo. `push.sh` ships `events.db` into the container's volume
along with the other build output. Both the `--shift` and the prune are written up in
`DEV_NOTES.md`.

## Deploying

```sh
sh tools/pack-city.sh             # only after a bake; re-pins deploy/city.env
git commit -am "..."              # push.sh ships `git archive HEAD` — uncommitted is not deployed
deploy/push.sh root@5.222.107.91
```

The city travels as a versioned tarball pinned in `deploy/city.env`; `push.sh` sends it only when
the server's `meta.json` lacks that version. A re-pin without a commit means the city is skipped.
`data/*.json*` are build output, gitignored, and copied **into the container's volume** — not
beside the compose file, which is where they landed the first time and looked fine.

## The documents

- `DEV_NOTES.md` — **known rough edges**, each with what was measured and where to start. Read
  this before being surprised by something.
- `BAKE_REPORT.md` — what the bake does and what was measured proving it
- `DATA_SOURCES.md` / `DATA_LICENSES.md` — every feed, its terms, and the queue of unintegrated ones
- `ARCHITECTURE.md`, `docs/DEPLOY.md`, `docs/ADAPTERS.md`
- `HANDOFF.md` — picking the project up cold. **Its commit count and city pin go stale; trust
  `git log` and `deploy/city.env` over it.**
- `ROADMAP.md` — **still Boston's**, inherited from upstream. Not a guide for Vancouver work.

## Conventions

Commits are prose: say what was observed, what changed, and what was measured — including the
attempts that did not survive. `BAKE_REPORT.md` and `DEV_NOTES.md` carry the same habit; a
number that was measured gets written down with the thing it was measured on.

There is a separate permanent fork at `/Users/lng32/living-vancouver-port` for port-specific
work. Geometry improvements flow from it into this repo; its identity and framing do not.
