# Landmarks worth modelling

Every building in this city is an Overture footprint extruded to a LiDAR height. That is right
for 615,731 of them. It is wrong for the ones whose shape is the reason anybody looks.

The test is simple: **would an extruded footprint be a lie?** A rectangular tower is a box, so a
box is correct and a model would add triangles for nothing. Scotia Tower, Bentall 5, the Royal
Bank Tower — all 140 m plus, all already right. Science World is a sphere; a box is a lie.

Measurements below are from the bake's own data: footprint from the Overture polygon's minimum
rotated rectangle, peak from the LiDAR inside it, bearing of the long axis clockwise from north.
Heights include masts and rooftop plant. Anchors are the footprint centroid.

---

## Done

Built and in the manifest. "From" says what each model's shape was settled by: LiDAR is the
bake's own surface model, archive is the local reference photographs, plan is the real Overture
outline read by `footprint.py`.

| landmark | footprint | peak | bearing | triangles | from |
|---|---|---:|---:|---:|---|
| Science World | 100 × 92 | 52.4 | 65° | 3,764 | traced aerial |
| Canada Place | 523 × 109 | 94.9 | 62° | 2,302 | archive |
| BC Place | 233 × 193 | 82.5 | 51° | 2,788 | archive |
| Lions Gate Bridge | 854 m | 116 | 31° | 2,392 | archive + LiDAR deck profile |
| Ironworkers Memorial | 556 m | 55 | 359° | 3,872 | archive |
| Marine Building | 57 × 40 | 97.2 | 23° | 218 | archive |
| Vancouver Public Library | 148 × 79 | 94.4 | 225° | 2,628 | archive + LiDAR, 3 masses |
| Hotel Europe | 46 × 18 | 24.8 | 273° | 176 | plan + archive |
| Fairmont Hotel Vancouver | 81 × 78 | 112.2 | 224° | 804 | archive + LiDAR, 3 masses |
| Second Narrows rail bridge | 184 m | 77.6 | 2° | 4,852 | archive + LiDAR |
| Vancouver House | 89 × 48 | 157.6 | 198° | 854 | archive + LiDAR roof plate |
| Convention Centre West | 203 × 141 | 36.7 | 113° | 1,080 | plan + archive |
| Burrard Street Bridge | 124 m | 47.6 | 64° | 2,624 | archive + LiDAR |

Three of these corrected a measurement rather than a shape, and those were the ones that
mattered most:

- **Marine Building** was specified at 143 m. That peak is the glass tower next door leaning
  into the Overture polygon; inset the footprint 4.8 m and it is 97.2, which matches the
  published 97.8. The model was 46% too tall.
- **Vancouver Public Library** is three buildings in one polygon — an 85 m office tower, a 41 m
  drum, a 31 m screen. The 94.4 m peak is the tower, so a single box is 94 m of library.
- **Fairmont Hotel Vancouver**'s château roof sits on a 26 × 57 m tower, not on the 80 × 78 m
  footprint. Putting it on the footprint is what made the first attempt a lumpy roof with four
  spikes through it.

And one corrected an operation: **Vancouver House** does not twist. Its plate changes shape,
triangle to quadrilateral, over the bottom 40%, then runs straight. Rotating a constant plate
produces a sheared box, which is why the batch model's "twist" was invisible — there was none.

---

## Tier 1 — the shape is the landmark

What is left of it. Everything else from this tier is in the Done table above.

| landmark | footprint | peak | bearing | anchor | what a box misses |
|---|---|---:|---:|---|---|
| **The Butterfly** | 84 × 40 | 172 | 134° | `-123.12662, 49.28201` | scalloped curved flanks, not a slab. The batch build's lobes do not read at all; a traced plan would fix it in one go |
| **Sun Tower** | 37 × 23 | 76 | 217° | `-123.10847, 49.28098` | the domed cupola on a narrow shaft. A rough version exists from the batch build and is better than a box, not better than it should be |
| **Harbour Centre** | 83 × 81 | 170 | 44° | `-123.11191, 49.28468` | the saucer. Held: the archive's contact sheet for this landmark is unreliable and is not to be built from — one of its images is Hong Kong's Wan Chai convention district, which is how the problem was spotted |

## Tier 2 — distinctive, and visible from the water

Worth doing once Tier 1 is in, because the port demo looks at these across the inlet.

| landmark | footprint | peak | bearing | anchor |
|---|---|---:|---:|---|
| Rogers Arena | 167 × 122 | 98 | 127° | `-123.10884, 49.27785` |
| Paradox Vancouver | 61 × 40 | 193 | 314° | `-123.12419, 49.28684` |
| One Wall Centre | 45 × 22 | 155 | 272° | `-123.12555, 49.28052` |
| Telus Garden | 79 × 60 | 93 | 315° | `-123.11696, 49.28119` |
| Dominion Building | 53 × 27 | 50 | 195° | `-123.10967, 49.28296` |
| Christ Church Cathedral | 51 × 25 | 19 | 225° | `-123.12036, 49.28449` |
| Pacific Central Station | 96 × 50 | 36 | 182° | `-123.09786, 49.27375` |
| Orpheum | 79 × 69 | 26 | 315° | `-123.12037, 49.28016` |
| Lonsdale Quay Market | 122 × 50 | 15 | 33° | `-123.08193, 49.31038` |

## Tier 3 — the port's own structures

Currently read off the LiDAR surface as height bands, which works but is impressionistic. Models
would make the terminals legible as machinery rather than massing. This is a port demo, so there
is an argument these matter more than the downtown towers.

| structure | where | measured |
|---|---|---|
| Deltaport gantry cranes | Roberts Bank | seven runs above 40 m, 65–118 m tall, on a 1.3 km quay |
| Westshore shiploaders | Roberts Bank | 70 m stackers, the tallest things on the terminal |
| Centerm / Vanterm cranes | inner harbour | the quay faces are mapped; the cranes are banded LiDAR |
| Grain terminals | Burrard Inlet north shore | silo rows, strongly vertical, currently extruded blocks |
| Second Narrows Rail Bridge | Burrard Inlet | vertical-lift truss; untagged in OSM, generated as a plain truss |

---

## Not worth modelling

Plain rectangular towers, which is most of downtown: Scotia Tower, TD Tower, Bentall 4 and 5,
Royal Bank Tower, Park Place, MNP Tower, The Stack, Granville Square. All above 130 m, all
already correct as extrusions. Adding models would cost triangles and change nothing.

Anything under about 25 m, unless it is isolated enough to be a silhouette on its own. The
Gastown steam clock is beloved and three metres tall; at port-viewing distance it is one pixel.

---

## How to pick the next one

Two questions, in order:

1. **Is it visible from where the demo is flown?** The port corridors look at the inner harbour,
   the Fraser and Roberts Bank. A landmark buried mid-downtown is seen rarely.
2. **Is its shape its identity?** If you can describe it without mentioning its outline, a box is
   probably fine.

Vancouver House is the clearest Tier 1 case on both counts, and the one where a traced plan at
two heights would save the most iterations — the twist is exactly what a photograph will not
tell you.
