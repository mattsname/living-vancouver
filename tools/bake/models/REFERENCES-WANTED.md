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
