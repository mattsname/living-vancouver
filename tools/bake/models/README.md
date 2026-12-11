# Hand-authored models

Most of this city is generated. That is right for a port the size of Vancouver's — nobody is
going to draw 615,731 buildings — but a generator works from a formula, and a formula will not
match a real structure. The towers of Lions Gate stand 111 m above its deck; the superstructure
generator guesses 11% of the span. For the handful of landmarks where that gap is the whole
point, a model is a model.

Drop an `.obj` here, list it in `models.json`, and the bake places it. A model that names a
bridge in `replaces` suppresses that bridge's generated superstructure.

## The contract

| | |
|---|---|
| units | metres, 1 Blender unit = 1 m |
| axes | Z up, model laid out along **+X** |
| origin | base centre — the export script moves it there |
| faces | triangles (the exporter triangulates) |
| size limit | 2 km longest side; a tile cannot hold more |
| triangles | under 40,000 is comfortable, 150,000 is refused |
| materials | one per model, named in the manifest, not read from the OBJ |

`kind: "building"` goes into the building mesh and takes the same shading, windows and night
lighting as every other building. `kind: "structure"` goes into the ground mesh, which is what
bridges and infrastructure want.

Building styles: `wood brick brownstone stone concrete glass industrial civic structure modern`
Structure materials: `deckside concrete pier seawall rail breakwater` and the rest of MAT.

## Anchoring

`lon`/`lat` is where the model's origin lands. `bearing` is the compass direction its +X axis
points once placed — 0 is north, 90 is east. `z` says where its z=0 sits: `"ground"` drops it
on the terrain under the anchor, `"sea"` means the model carries absolute heights, or give a
number in metres.

## Exporting

`export.py` does the fiddly parts: applies modifiers and transforms, triangulates, checks the
scale against the size this bake measured from LiDAR, writes the OBJ and updates the manifest.

    /Applications/Blender.app/Contents/MacOS/Blender yourfile.blend \
        --background --python tools/bake/models/export.py -- lions-gate

It refuses to export something more than 40% off the measured size, because at that point the
model is not the building. `--force` overrides, for when the measurement is the thing that is
wrong — LiDAR heights include masts and rooftop plant.

`SPEC` at the top of `export.py` holds the measured dimensions and anchors for every landmark
worth modelling. Add to it rather than inventing numbers.
