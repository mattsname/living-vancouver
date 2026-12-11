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
    'lions-gate':      dict(kind='structure', mat='deckside', size=(1547, 13.0, 111),
                            lon=-123.14190, lat=49.31181, bearing=31,
                            replaces='Lions Gate Bridge',
                            note='anchor at the south abutment; deck rises 16->66 m, towers 111 m above deck'),
    'ironworkers':     dict(kind='structure', mat='deckside', size=(2449, 13.3, 60),
                            lon=-123.02613, lat=49.29161, bearing=359,
                            replaces='Ironworkers Memorial Second Narrows Crossing',
                            note='cantilever through-truss, main span 335 m, deck 13->65 m'),
    'second-narrows-rail': dict(kind='structure', mat='deckside', size=(650, 9.0, 45),
                            lon=-123.02400, lat=49.29400, bearing=359,
                            replaces='Second Narrows Rail Bridge',
                            note='vertical-lift through-truss; the lift span towers are the point'),
    'alex-fraser':     dict(kind='structure', mat='deckside', size=(2515, 17.0, 154),
                            lon=-122.94969, lat=49.16973, bearing=161,
                            replaces='Alex Fraser Bridge',
                            note='cable-stayed, towers 154 m, main span 465 m'),
    # buildings: footprint long side, short side, height
    'vancouver-house': dict(kind='building', mat='glass', size=(132, 52, 149),
                            lon=-123.13090, lat=49.27490, bearing=18,
                            note='the twist is the whole point; 149 m architectural, 157 to the mast'),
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
    'rogers-arena':    dict(kind='building', mat='concrete', size=(167, 122, 98),
                            lon=-123.10884, lat=49.27785, bearing=127),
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

    # origin to the anchor: x and y centred, z to the base, so z=0 is the bottom of the model
    ctr = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    path = os.path.join(HERE, f'{name}.obj')
    with open(path, 'w') as f:
        f.write(f'# {name}, exported for living-vancouver-port\n')
        f.write(f'# {got[0]:.1f} x {got[1]:.1f} x {got[2]:.1f} m, origin at the base centre\n')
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
