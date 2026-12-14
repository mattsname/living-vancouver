# References wanted

What to find, and the question each one answers. Drop them in
`tools/bake/models/reference/<name>/` — any format, any filename.

The measurements are already done: footprint, height and bearing come from the LiDAR and are
usually better than a photograph. What a photograph settles is **shape** — and the single most
useful thing is a plan outline traced over an aerial, which is what fixed Science World after
three failed attempts.

Priority order. Stop whenever you get bored; everything below the line still works as it is.

---

## 1. Vancouver House — the highest payoff

`reference/vancouver-house/`

The batch build failed here. It flares the right way but the twist is invisible, which is the
entire building.

| want | why |
|---|---|
| **an aerial, ideally traced** — outline the base footprint in one colour and the roof outline in another | the plate rotates as it rises; I need to know how far. Two outlines on one image answers it completely |
| an elevation from the north or west | how fast it widens, and whether the flare is even or sudden |

If you only do one thing on this list, do the traced aerial.

## 2. Lions Gate Bridge

`reference/lions-gate/`

Currently generated from a formula: tower height is 11% of span, cables are a parabola. It
reads approximately right and is approximately wrong.

| want | why |
|---|---|
| an elevation of one tower, side on | the towers are portal frames with a distinctive stepped taper, not plain posts |
| the whole bridge from Stanley Park or Prospect Point | where the cable low point sits relative to the deck, and how the side spans run down |

## 3. Ironworkers Memorial

`reference/ironworkers/`

A cantilever through-truss. The generator draws a generic zigzag web, which is the right family
and the wrong bridge.

| want | why |
|---|---|
| a side elevation of the main span | cantilever trusses step down in a particular way from the piers to mid-span; the profile is the identity |

## 4. Harbour Centre

`reference/harbour-centre/`

Kept from the batch, but my saucer is doubled — a disc and a cone stacked, which is not what
is up there.

| want | why |
|---|---|
| a close elevation of the top | the saucer's profile: how deep, how far it oversails the shaft, whether the underside is conical |

## 5. The Butterfly

`reference/the-butterfly/`

The scallops do not read at all in my version.

| want | why |
|---|---|
| **a traced plan** — the lobed outline from above | how many lobes, how deep. A photograph alone leaves me guessing at both |

## 6. Hotel Vancouver

`reference/hotel-vancouver/`

My turrets came out as spikes through a lumpy roof. Worse than leaving it a box.

| want | why |
|---|---|
| an elevation showing the full roof | pitch, where the turrets actually sit, how much of the height the roof takes |

---

## Below the line — nice, not needed

**Marine Building** (`reference/marine-building/`) — an elevation would tell me where the
setbacks actually fall. Mine are evenly spaced, which is a guess; the real ones are not.

**Second Narrows Rail Bridge** (`reference/second-narrows-rail/`) — a vertical-lift truss,
untagged in OSM and drawn as a plain truss. One elevation showing the lift towers would fix it.

**Deltaport cranes** (`reference/deltaport/`) — a side elevation of one gantry crane. The
terminal currently reads as banded LiDAR, which is honest but impressionistic. For a port demo
there is a case this matters more than any downtown tower.

**Westshore stackers** (`reference/westshore/`) — the 70 m shiploaders, side on.

---

---

## Also on your list, measured and waiting

These were named earlier and are not in the priority list above, with a reason each.

| landmark | measured | what I would want | why it is lower |
|---|---|---|---|
| **Pacific Centre** | 492 × 79 m, 147 m, 225° | an aerial showing which part is tower and which is the block | the footprint is a whole city block including the Art Gallery; it needs splitting into pieces before any model makes sense |
| **Museum of Vancouver / Space Centre** | 89 × 89 m, 26 m, Vanier Park | an elevation of the crab-and-cone roof | low enough that it reads as a shape only from close in, and the demo rarely flies there |
| **Vancouver Aquarium** | not separately named in either source | an aerial outline | Stanley Park's buildings are mostly unnamed in Overture and OSM; without a footprint there is nothing to anchor a model to |
| **777 Hornby** (the one tagged for 777 Dunsmuir) | 75 × 36 m, 76 m | — | a plain rectangular tower; a box is the correct answer |
| **Alberni by Kengo Kuma** | 37 × 37 m, 139 m, 315° | an elevation showing the scooped corners | the batch build produced a plain column; the scoops are subtle and may not survive at 600 m |
| **Bentall 1–5** | 38–76 m wide, 74–144 m | — | five rectangular towers; boxes are right |
| **Cathedral Place** | 53 × 33 m, 121 m | an elevation of the crown | it has a chateau-ish copper top that a box misses, but it is hemmed in by taller neighbours |

## The other bridges

Lions Gate, the Ironworkers and the Second Narrows rail bridge are above the line. The rest
carry a generated superstructure already, or correctly carry none:

| bridge | length | what it has now |
|---|---:|---|
| Alex Fraser | 4,302 m | cable-stayed, generated. OSM mistags it as suspension; corrected in STRUCTURE_FIX |
| Port Mann | 4,108 m | cable-stayed, generated |
| Golden Ears | 4,759 m | cable-stayed, generated |
| Pattullo | — | tagged arch, generated |
| Granville | 2,928 m | tagged beam: a deck is a beam bridge, so nothing is missing |
| Burrard | — | tagged beam. Its art deco galleries and piers are not modelled, and it is the one beam bridge where that is a real loss |
| Cambie, Oak St, Knight St, Queensborough | — | beam, correctly plain |
| Dunsmuir and Georgia Viaducts | 1,944 m | beam, correctly plain |

**Burrard Bridge** is the one worth adding to the list if you want another: it is tagged `beam`,
so the generator leaves it as a bare deck, but it has concrete galleries at the piers and a
pair of towers that are genuinely part of the skyline from False Creek. An elevation of one
pier would be enough.

---

## What makes a reference useful

- **Several angles beat one perfect shot.** A silhouette from distance plus something closer
  showing how the parts meet.
- **A trace beats a description.** Scribbling an outline over a screenshot takes ten seconds and
  removes all ambiguity. Plan shape is the thing I cannot infer.
- **Don't worry about quality.** A phone photo or a screenshot off a map is fine. These inform a
  model that will be looked at from 600 m.
- **Don't bother with:** anything under about 25 m, or any plain rectangular tower. A box is the
  correct answer for most of downtown and a reference will not change that.

These stay out of git — photographs are somebody's copyright and this repository ships open.
