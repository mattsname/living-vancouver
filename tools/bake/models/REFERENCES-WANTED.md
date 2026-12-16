# References wanted

What to find, and the question each one answers. Drop them in
`tools/bake/models/reference/<name>/` — any format, any filename.

The measurements are already done: footprint, height and bearing come from the LiDAR and are
usually better than a photograph. What a photograph settles is **shape** — and the single most
useful thing is a plan outline traced over an aerial, which is what fixed Science World after
three failed attempts.

Priority order. Stop whenever you get bored; everything below the line still works as it is.

---

## What the reference archive already answered

Thirteen landmarks are built and in the manifest — see the Done table in `LANDMARKS.md`. Of the
six that led this list, five are done: Vancouver House, Lions Gate, the Ironworkers, the Marine
Building and the Fairmont. Harbour Centre is held, below.

Three lessons from working through it, because they change what is worth asking for next.

**A photograph settles shape; the LiDAR settles size; neither settles plan.** The Marine
Building's height was out by 46% and no photograph would have caught it — the LiDAR did, once
the footprint was inset by 5 m to shake off the neighbouring tower. Conversely the Fairmont's
roof is on a tower a third the area of its footprint, which the LiDAR says plainly and no
elevation ever would.

**The LiDAR cannot see an overhang.** It is a surface model: one height per ground cell, the
top one. Masking it at a series of heights to find how a tower changes shape as it rises gives
the roof outline every time, because the roof is what the aircraft saw. This is why Vancouver
House needed a photograph for its base triangle: the plate overhangs it, so the base is
invisible from above by construction.

**The plan is often already in the repo.** `footprint.py` dumps a named building's real
Overture outline, rotated and centred to the OBJ contract, for a build script to extrude. That
is strictly better than approximating a wedge or an L by hand, and it is why Hotel Europe took
twenty minutes. Where the plan *is* the building, ask for the dump before asking for a photo.

---

## 1. The Butterfly

`reference/the-butterfly/`

The scallops do not read at all in my version, and the archive's images did not settle them.

| want | why |
|---|---|
| **a traced plan** — the lobed outline from above | how many lobes, how deep. A photograph alone leaves me guessing at both, and this is exactly the case `footprint.py` cannot help with, because the lobes are in the tower and the Overture polygon is the podium |

If you only do one thing on this list, do this one.

## 2. Harbour Centre — held, not wanted

`reference/harbour-centre/`

My saucer is doubled: a disc and a cone stacked, which is not what is up there. It stays that
way for now.

The archive's contact sheet for this landmark is not reliable and is not to be built from. One
of its images, `04_Harbour_Centre_08_night_HK_WCD_Wan_Chai_North_Convention_Avenue_.jpg`, is
Hong Kong. A close elevation of the top — how deep the saucer is, how far it oversails the
shaft, whether the underside is conical — would still fix it, from any source but that one.

## 3. Sun Tower and the Dominion Building

`reference/sun-tower/`, `reference/dominion-building/`

Both exist as batch builds with a dome stuck on top. Both are better than a box and worse than
they should be: the domes are hemispheres, and the Sun Tower's is a ribbed cupola on a drum.

| want | why |
|---|---|
| a close elevation of either crown | the drum under the dome, and how far the cornice below it oversails |

Low priority. They are 76 m and 50 m in a city of 200 m towers.

---

## Below the line — nice, not needed

**Deltaport cranes** (`reference/deltaport/`) — a side elevation of one gantry crane. The
terminal currently reads as banded LiDAR, which is honest but impressionistic. For a port demo
there is a case this matters more than any downtown tower, and it is the strongest remaining
item on this page by that measure.

**Westshore stackers** (`reference/westshore/`) — the 70 m shiploaders, side on.

**Alberni by Kengo Kuma** — an elevation showing the scooped corners. The batch build produced
a plain column. The scoops may not survive at 600 m.

**Cathedral Place** — an elevation of the crown. It has a château-ish copper top that a box
misses, but it is hemmed in by taller neighbours.

**Pacific Centre** — an aerial showing which part is tower and which is block. The footprint is
a whole city block including the Art Gallery; it needs splitting into pieces with their own
anchors before any model makes sense. Same problem as the Fairmont, one size up.

---

## The bridges

| bridge | what it has now |
|---|---|
| Lions Gate | **modelled** — towers and cables, deck from the bake |
| Ironworkers Memorial | **modelled** — a deck cantilever truss, steel below the roadway |
| Second Narrows rail | **modelled** — lift towers and a camelback truss, span raised |
| Burrard | **modelled** — galleries and through-arch over the main span |
| Alex Fraser | cable-stayed, generated. OSM mistags it as suspension; corrected in `STRUCTURE_FIX` |
| Port Mann, Golden Ears | cable-stayed, generated |
| Pattullo | tagged arch, generated |
| Granville, Cambie, Oak St, Knight St, Queensborough | beam, correctly plain — a deck is a beam |
| Dunsmuir and Georgia Viaducts | beam, correctly plain |

Two left, and neither is a reference problem:

- **SkyBridge** gets no superstructure because `SPANS` keys on name, and its name is "SkyTrain
  Expo Line", which covers 54 km of track. It needs a code fix, not a photograph.
- **Pattullo** is absent from the OSM extract entirely.

---

## What makes a reference useful

- **Several angles beat one perfect shot.** A silhouette from distance plus something closer
  showing how the parts meet.
- **A trace beats a description.** Scribbling an outline over a screenshot takes ten seconds and
  removes all ambiguity. Plan shape is the thing I cannot infer — unless `footprint.py` can read
  it, which it can for anything whose Overture polygon is the building rather than the block.
- **Elevations of one part beat general views of the whole.** Of the 28 landmarks in the
  archive, the images that settled anything were almost all either a single clean elevation or a
  view with a known dimension in it to scale against.
- **Don't worry about quality.** A phone photo or a screenshot off a map is fine. These inform a
  model that will be looked at from 600 m.
- **Don't bother with:** anything under about 25 m, any plain rectangular tower, or any
  interior. Of the archive's rejected images, interiors were the largest single category and not
  one of them carried massing information. A box is the correct answer for most of downtown and
  a reference will not change that.

These stay out of git — photographs are somebody's copyright and this repository ships open.
