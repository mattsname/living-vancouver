"""Export the selected Blender object as a model this bake can place.

Run it from inside Blender: Scripting tab, Open, pick this file, Run. Or from a terminal:

  /Applications/Blender.app/Contents/MacOS/Blender yourfile.blend \
      --background --python tools/bake/models/export.py -- lions-gate

It does the fiddly parts for you: applies modifiers and transforms, triangulates, checks the
scale against the real-world size this bake measured, writes the OBJ, and adds or updates the
manifest entry. The name you pass must match a key in SPEC below.

What it will refuse to do, because the result would be wrong rather than ugly:
  - export an object whose longest side is more than 2 km (a tile cannot hold it)
  - export something more than 40% off the measured real-world size, without --force
"""
import bpy, bmesh, json, math, os, sys
from mathutils import Vector

# Measured from the bake's own data: footprint and height in metres, where the model's origin
# should sit, and which way its +X axis should point once placed. Heights are the LiDAR peak
# inside the footprint, so they include masts and plant rooms.
SPEC = {
    # bridges: length along the deck, deck width, deck height above sea at the anchor
    'lions-gate':      dict(kind='structure', mat='deckside', size=(854, 21, 116),
                            lon=-123.13783, lat=49.31623, bearing=31,
                            replaces='Lions Gate Bridge',
                            note='towers and cables only; the deck is drawn by the bake. Anchor '
                                 'is the main-span midpoint, z is absolute metres above sea. '
                                 'Towers reach 111 m, about 48-54 m above the deck -- NOT the '
                                 '115 m the old generator assumed'),
    'ironworkers':     dict(kind='structure', mat='deckside', size=(556, 16, 55),
                            lon=-123.02624, lat=49.29729, bearing=359,
                            replaces='Ironworkers Memorial Second Narrows Crossing',
                            note='a DECK cantilever truss: the roadway rides on top and the '
                                 'steel hangs below, 32 m deep over the piers and 8.5 m at '
                                 'mid-span. The generator drew a through-truss with the chord '
                                 'above the deck, which is the wrong member of the family'),
    'second-narrows-rail': dict(kind='structure', mat='deckside', size=(184, 14, 77.6),
                            lon=-123.02452, lat=49.29470, bearing=2, deck_z=27.8,
                            replaces='North Shore Industrial Line',
                            note='the lift span only, anchored at its midpoint -- the 662 m of '
                                 'approach either side is the bake\'s own deck and is correct. '
                                 'Towers 75.6 m, 170 m apart. The scan caught the span RAISED '
                                 '(deck ~58 m against 27.5 on the approaches) and the first '
                                 'build matched that; it is modelled LOWERED now, because the '
                                 'bake draws one continuous deck per bridge and cannot draw the '
                                 'gap a raised span leaves under it'),
    'burrard':         dict(kind='structure', mat='deckside', size=(124, 33.6, 47.6),
                            lon=-123.13684, lat=49.27551, bearing=64, deck_z=36.0,
                            replaces='Burrard Street Bridge',
                            note='the main span only. OSM tags it `beam`, so the generator adds '
                                 'nothing and the bake draws 866 m of bare deck; this puts the '
                                 'two 47.3 m galleries and the 46.9 m through-arch back. The '
                                 'approach viaduct either side is the bake\'s deck and is right. '
                                 'deck_z 36.0 is measured outboard of the arch ribs, where the '
                                 'roadway is actually visible; down the centreline the LiDAR '
                                 'returns the arch at 45-47 and the bake drew the road on it'),
    'alex-fraser':     dict(kind='structure', mat='deckside', size=(2515, 17.0, 154),
                            lon=-122.94969, lat=49.16973, bearing=161,
                            replaces='Alex Fraser Bridge',
                            note='cable-stayed, towers 154 m, main span 465 m'),
    # buildings: footprint long side, short side, height
    'marine-building': dict(kind='building', mat='stone', size=(57, 40, 97.2),
                            lon=-123.11710, lat=49.28751, bearing=23,
                            replaces='Marine Building',
                            note='97.2 m, not the 143.3 m the LiDAR reports: that peak is the '
                                 'glass tower next door leaning into the Overture polygon. The '
                                 'shaft runs uncut to 72%% and all the setbacks are above it'),
    'vpl':             dict(kind='building', mat='stone', size=(148, 79, 94.4),
                            lon=-123.11552, lat=49.27969, bearing=225,
                            replaces='VPL: Central Library',
                            note='three masses in one polygon: the office tower (85 m) fills the '
                                 'NE third, the drum is 41 m and the detached screen 31. The '
                                 '94.4 m peak is the tower, so a single box here would be 94 m '
                                 'of library'),
    'hotel-europe':    dict(kind='building', mat='brick', size=(46.1, 18.4, 24.8),
                            lon=-123.10341, lat=49.28340, bearing=273,
                            replaces='Hotel Europe',
                            note='the flatiron wedge, extruded from its real outline: 18.4 m '
                                 'across the back tapering 46 m to the prow. The cornice is the '
                                 'other half of the recognition'),
    'hotel-vancouver': dict(kind='building', mat='stone', size=(80.6, 78.3, 112.2),
                            lon=-123.12109, lat=49.28375, bearing=224,
                            replaces='Fairmont Hotel Vancouver',
                            note='the chateau roof sits on a 26 x 57 m tower, not on the 80 x 78 '
                                 'footprint. Getting that wrong is what made the first attempt '
                                 'a lumpy roof with four spikes through it'),
    'sun-tower':       dict(kind='building', mat='stone', size=(37, 23, 76),
                            lon=-123.10847, lat=49.28098, bearing=217,
                            replaces='Sun Tower'),
    'dominion-building': dict(kind='building', mat='brick', size=(53, 27, 50),
                            lon=-123.10967, lat=49.28296, bearing=195,
                            replaces='Dominion Building'),
    'vancouver-house': dict(kind='building', mat='glass', size=(89, 48, 157.6),
                            lon=-123.13090, lat=49.27490, bearing=198,
                            replaces='Vancouver House',
                            note='NOT a twist -- the plate changes shape, triangle to '
                                 'quadrilateral, over the bottom 40 per cent, then runs straight. 149 m '
                                 'architectural, 157.6 to the mast. The Overture polygon is '
                                 '132 m long because it swallows the Granville ramp structure; '
                                 'the model draws the tower and its podium, 89 m'),
    'science-world':   dict(kind='building', mat='structure', size=(100, 92, 52.4),
                            lon=-123.10364, lat=49.27341, bearing=65,
                            replaces='Science World',
                            note='a sphere truncated a fifth up, not a dome; it sits at the '
                                 'north end of a low polygonal base, overhanging the water'),
    'bc-place':        dict(kind='building', mat='structure', size=(233, 193, 83),
                            lon=-123.11201, lat=49.27670, bearing=51,
                            replaces='BC Place',
                            note='36 masts raked outward round a domed membrane; bowl to 42 m, '
                                 'roof 50-71 m, mast tips 82.5 m. The splay is the silhouette'),
    'canada-place':    dict(kind='building', mat='structure', size=(523, 109, 95),
                            lon=-123.11135, lat=49.28862, bearing=62,
                            replaces='Canada Place',
                            note='five fabric sails on a 24 m terminal roof, peaking at 56 m; '
                                 'the Pan Pacific at the landward end reaches 95 m, the prow 22'),
    'convention-centre-west': dict(kind='building', mat='structure', size=(202.8, 141, 36.7),
                            lon=-123.11597, lat=49.28908, bearing=113,
                            replaces='Vancouver Convention Centre West',
                            note='the roof is the building: a thin warped plane oversailing the '
                                 'glass on every side, 28-29 m over most of its area and lifting '
                                 'to 36.7 at the NE corner. The batch build used a flat-topped '
                                 'wedge, which loses the only thing anyone recognises'),
    'pacific-centre':  dict(kind='building', mat='glass', size=(492, 79, 147),
                            lon=-123.11789, lat=49.28334, bearing=45,
                            note='block-wide footprint, includes the Art Gallery block'),
    'harbour-centre':  dict(kind='building', mat='concrete', size=(83, 81, 170),
                            lon=-123.11191, lat=49.28468, bearing=44,
                            note='the tower and its saucer, 170 m'),
    'the-butterfly':   dict(kind='building', mat='glass', size=(84, 40, 183),
                            lon=-123.12662, lat=49.28201, bearing=134),
    'paradox':         dict(kind='building', mat='glass', size=(61, 40, 193),
                            lon=-123.12419, lat=49.28684, bearing=134),
    'rogers-arena':    dict(kind='building', mat='concrete', size=(167, 122, 98.3),
                            lon=-123.10884, lat=49.27785, bearing=127,
                            replaces='Rogers Arena',
                            note='the arena is 40.5 m, not 98. The 98 is a residential tower on '
                                 'its podium sharing the polygon -- 405 cells in one corner '
                                 'against 3,022 for the arena. The tower is modelled too, as a '
                                 'box, because replacing the polygon would otherwise delete it'),
    'museum-of-vancouver': dict(kind='building', mat='concrete', size=(89, 88.8, 26.4),
                            lon=-123.14442, lat=49.27633, bearing=155,
                            replaces='Museum of Vancouver',
                            note='the Space Centre\'s conical hat, its overhanging eave and the '
                                 'reverse flare into the oculus. The wing is clipped back off '
                                 'the pavilion, so the model is 70 m long against the polygon\'s '
                                 '89; extruding the whole block buries the cone'),
    '777-hornby':      dict(kind='building', mat='glass', size=(74.6, 35.8, 76.4),
                            lon=-123.12163, lat=49.28312, bearing=224,
                            replaces='777 Hornby Street',
                            note='a 36 x 34 m tower on half a 75 x 36 m podium, not a 75 m slab. '
                                 'The height histogram is two clean peaks, 316 cells at 10-20 m '
                                 'and 282 at 60-80, with nothing between them'),
}

HERE = os.path.dirname(os.path.abspath(__file__))
TRI_SOFT, TRI_HARD = 40000, 150000
TOL = 0.40


def die(msg):
    print(f'\n  EXPORT STOPPED: {msg}\n')
    raise SystemExit(1)


def pick_name(argv):
    if '--' in argv:
        rest = argv[argv.index('--') + 1:]
        if rest:
            return rest[0]
    o = bpy.context.active_object
    if o and o.name.lower() in SPEC:
        return o.name.lower()
    die('no name given. Pass one after -- , or name your object after a SPEC key.\n'
        f'    known: {", ".join(sorted(SPEC))}')


def export(name, force=False):
    if name not in SPEC:
        die(f'{name!r} is not in SPEC. Known: {", ".join(sorted(SPEC))}')
    spec = SPEC[name]
    objs = [o for o in bpy.context.selected_objects if o.type == 'MESH'] or \
           [o for o in bpy.context.scene.objects if o.type == 'MESH']
    if not objs:
        die('no mesh objects to export')

    dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    for o in objs:
        me = o.evaluated_get(dg).to_mesh()
        me.transform(o.matrix_world)            # bake position, rotation and scale in
        bm.from_mesh(me)
        o.evaluated_get(dg).to_mesh_clear()
    bmesh.ops.triangulate(bm, faces=bm.faces)

    co = [v.co.copy() for v in bm.verts]
    if not co:
        die('the mesh has no vertices')
    lo = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
    hi = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
    dim = hi - lo
    want = spec['size']
    got = (max(dim.x, dim.y), min(dim.x, dim.y), dim.z)
    print(f'\n  {name}')
    print(f'    {len(bm.verts):,} vertices, {len(bm.faces):,} triangles')
    print(f'    built  {got[0]:7.1f} x {got[1]:6.1f} x {got[2]:6.1f} m')
    print(f'    should {want[0]:7.1f} x {want[1]:6.1f} x {want[2]:6.1f} m   (measured from the bake)')
    if spec.get('note'):
        print(f'    note   {spec["note"]}')

    off = [abs(g - w) / max(w, 1e-6) for g, w in zip(got, want)]
    if max(off) > TOL and not force:
        die(f'{max(off) * 100:.0f}% off the measured size on one axis.\n'
            '    Scale it to match, or pass --force after the name if the measurement is the\n'
            '    thing that is wrong. Heights include masts and rooftop plant.')
    if max(dim.x, dim.y) > 2000:
        die(f'{max(dim.x, dim.y):.0f} m across. A tile holds about 2 km; split it into several '
            'models with their own anchors.')
    if len(bm.faces) > TRI_HARD:
        die(f'{len(bm.faces):,} triangles is past what this format should carry. '
            'Add a Decimate modifier and try again.')
    if len(bm.faces) > TRI_SOFT:
        print(f'    heads up: {len(bm.faces):,} triangles. The whole of downtown is about '
              '200,000, so this one model is a big share of the scene.')

    # Origin to the anchor: x and y centred always. z depends on what the manifest will say.
    # A model placed with z:"ground" is dropped onto the terrain, so its own z=0 must be its
    # base. A model placed with z:"sea" carries absolute heights -- a bridge tower has to meet
    # a deck the bake draws from LiDAR -- so re-zeroing it would quietly sink it by however
    # far its base sits above the water. Lions Gate was built 2..117.6 m and would have been
    # exported 0..115.6, landing 2 m low against its own deck.
    keep_z = spec.get('kind') == 'structure'
    ctr = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, 0.0 if keep_z else lo.z))
    path = os.path.join(HERE, f'{name}.obj')
    with open(path, 'w') as f:
        f.write(f'# {name}, exported for living-vancouver-port\n')
        f.write(f'# {got[0]:.1f} x {got[1]:.1f} x {got[2]:.1f} m, origin '
                f'{"at sea level, absolute heights kept" if keep_z else "at the base centre"}\n')
        for v in bm.verts:
            p = v.co - ctr
            f.write(f'v {p.x:.4f} {p.y:.4f} {p.z:.4f}\n')
        for fc in bm.faces:
            f.write('f ' + ' '.join(str(v.index + 1) for v in fc.verts) + '\n')
    bm.free()
    print(f'    wrote  {path}  ({os.path.getsize(path) / 1024:.0f} KB)')

    man = os.path.join(HERE, 'models.json')
    try:
        entries = json.load(open(man)) if os.path.exists(man) else []
    except Exception:
        entries = []
    if isinstance(entries, dict):
        entries = entries.get('models', [])
    entries = [e for e in entries if e.get('file') != f'{name}.obj']
    entry = {'file': f'{name}.obj', 'lon': spec['lon'], 'lat': spec['lat'],
             'bearing': spec['bearing'], 'kind': spec['kind'], 'material': spec['mat'],
             'z': 'ground' if spec['kind'] == 'building' else 'sea'}
    if spec.get('replaces'):
        entry['replaces'] = spec['replaces']
    if spec.get('deck_z') is not None:
        entry['deck_z'] = spec['deck_z']
    entries.append(entry)
    entries.sort(key=lambda e: e['file'])
    with open(man, 'w') as f:
        json.dump(entries, f, indent=1)
        f.write('\n')
    print(f'    manifest now lists {len(entries)} model(s)')
    print('\n    Next: AREA=port sh tools/bake.sh, then reload localhost:8788\n')


if __name__ == '__main__':
    argv = sys.argv
    export(pick_name(argv), force='--force' in argv)
