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

| landmark | footprint | peak | bearing | triangles |
|---|---|---:|---:|---:|
| Science World | 100 × 92 | 52.4 | 65° | 3,764 |
| Canada Place | 523 × 109 | 94.9 | 62° | 2,302 |
| BC Place | 233 × 193 | 82.5 | 51° | 2,788 |

---

## Tier 1 — the shape is the landmark

These read wrong today. A box tells you nothing about any of them.

| landmark | footprint | peak | bearing | anchor | what a box misses |
|---|---|---:|---:|---|---|
| **Vancouver House** | 132 × 52 | 158 | 198° | `-123.13090, 49.27490` | the twist: the floor plate rotates and flares as it rises, from a triangular base to a rectangular top |
| **Harbour Centre** | 83 × 81 | 170 | 44° | `-123.11191, 49.28468` | the saucer — a disc on a slender stem, nothing like its footprint |
| **Marine Building** | 52 × 50 | 143 | 23° | `-123.11710, 49.28751` | art deco setbacks stepping to a crown; the silhouette is all shoulders |
| **The Butterfly** | 84 × 40 | 172 | 134° | `-123.12662, 49.28201` | scalloped curved flanks, not a slab |
| **Fairmont Hotel Vancouver** | 81 × 78 | 112 | 224° | `-123.12109, 49.28375` | the green copper château roof, steeply pitched with dormers |
| **Sun Tower** | 37 × 23 | 76 | 217° | `-123.10847, 49.28098` | the domed cupola on a narrow shaft |
| **Lions Gate Bridge** | 1,547 m span | 111 above deck | 31° | `-123.14190, 49.31181` | generated now; towers and catenary are approximated from span length |
| **Ironworkers Memorial** | 2,449 m | 60 | 359° | `-123.02613, 49.29161` | generated now; the cantilever truss is a formula, not the bridge |

## Tier 2 — distinctive, and visible from the water

Worth doing once Tier 1 is in, because the port demo looks at these across the inlet.

| landmark | footprint | peak | bearing | anchor |
|---|---|---:|---:|---|
| Vancouver Convention Centre West | 203 × 141 | 37 | 113° | `-123.11597, 49.28908` |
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
