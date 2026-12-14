"""Build every landmark in the table, render one contact sheet, write the OBJs.

  /Applications/Blender.app/Contents/MacOS/Blender --background \
      --python tools/bake/models/build_batch.py -- /tmp/sheet

Reviewing a sheet of twelve is faster than approving twelve models one at a time, and the ones
that are wrong are obvious next to the ones that are right. Nothing here touches the city: the
OBJs are written and the manifest updated, but the bake is a separate, deliberate step.

Each entry is measured from the bake's own data -- footprint from the Overture polygon, height
from the LiDAR inside it, bearing of the long axis -- plus a form from forms.py and whatever
that form needs. Where a photograph has corrected something, the note says so.
"""
import bpy, bmesh, json, math, os, sys
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import forms

# name, form, L, W, H, bearing, lon, lat, style, kwargs
LANDMARKS = [
    ('harbour-centre', 'saucer', 83, 81, 170, 44, -123.11191, 49.28468, 'concrete',
     dict(disc_at=0.78, disc_r=2.1)),
    ('marine-building', 'setback', 52, 50, 143, 23, -123.11710, 49.28751, 'stone',
     dict(steps=5, shrink=0.80, podium=0.22)),
    ('vancouver-house', 'twist', 132, 52, 158, 198, -123.13090, 49.27490, 'glass',
     dict(turn=40, flare=1.4)),
    ('the-butterfly', 'scalloped', 84, 40, 172, 134, -123.12662, 49.28201, 'glass',
     dict(lobes=3, depth=0.34)),
    ('hotel-vancouver', 'chateau', 81, 78, 112, 224, -123.12109, 49.28375, 'stone',
     dict(roof=0.32)),
    ('sun-tower', 'domed', 37, 23, 76, 217, -123.10847, 49.28098, 'stone',
     dict(dome=0.18)),
    ('dominion-building', 'domed', 53, 27, 50, 195, -123.10967, 49.28296, 'brick',
     dict(dome=0.12)),
    ('paradox', 'setback', 61, 40, 193, 314, -123.12419, 49.28684, 'glass',
     dict(steps=3, shrink=0.88, podium=0.12)),
    ('one-wall-centre', 'setback', 45, 22, 155, 272, -123.12555, 49.28052, 'glass',
     dict(steps=2, shrink=0.92, podium=0.08)),
    ('convention-centre-west', 'wedge', 203, 141, 37, 113, -123.11597, 49.28908, 'glass', {}),
    ('alberni-kengo-kuma', 'scalloped', 37, 37, 139, 315, -123.13126, 49.28976, 'glass',
     dict(lobes=2, depth=0.42)),
    ('hyatt-alberni', 'setback', 50, 38, 204, 315, -123.12377, 49.28572, 'glass',
     dict(steps=2, shrink=0.9, podium=0.1)),
    ('macmillan-bloedel', 'setback', 72, 62, 105, 44, -123.12212, 49.28595, 'concrete',
     dict(steps=2, shrink=0.86, podium=0.1)),
    ('pacific-central', 'wedge', 96, 50, 36, 182, -123.09786, 49.27375, 'stone', {}),
    ('rogers-arena', 'wedge', 167, 122, 98, 127, -123.10884, 49.27785, 'concrete', {}),
]


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)


def build(entry):
    name, form, L, W, H, brg, lon, lat, style, kw = entry
    clear()
    obs = forms.FORMS[form](float(L), float(W), float(H), **kw)
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(obs) > 1:
        bpy.ops.object.join()
    ob = bpy.context.active_object
    ob.name = name
    lo = min(v.co.z for v in ob.data.vertices)
    for v in ob.data.vertices:
        v.co.z -= lo
    return ob


def write_obj(ob, name):
    dg = bpy.context.evaluated_depsgraph_get()
    bm = bmesh.new()
    me = ob.evaluated_get(dg).to_mesh()
    me.transform(ob.matrix_world)
    bm.from_mesh(me)
    ob.evaluated_get(dg).to_mesh_clear()
    bmesh.ops.triangulate(bm, faces=bm.faces)
    co = [v.co for v in bm.verts]
    lo = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
    hi = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
    ctr = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))
    path = os.path.join(HERE, f'{name}.obj')
    with open(path, 'w') as f:
        f.write(f'# {name}, built by build_batch.py\n')
        for v in bm.verts:
            p = v.co - ctr
            f.write(f'v {p.x:.4f} {p.y:.4f} {p.z:.4f}\n')
        for fc in bm.faces:
            f.write('f ' + ' '.join(str(v.index + 1) for v in fc.verts) + '\n')
    n = len(bm.faces)
    d = hi - lo
    bm.free()
    return n, (d.x, d.y, d.z)


def scene(ob, label):
    scn = bpy.context.scene
    scn.render.engine = 'BLENDER_EEVEE_NEXT'
    scn.render.resolution_x, scn.render.resolution_y = 420, 520
    if scn.world is None:
        scn.world = bpy.data.worlds.new('w')
    scn.world.use_nodes = True
    scn.world.node_tree.nodes['Background'].inputs[0].default_value = (0.27, 0.30, 0.35, 1)
    mat = bpy.data.materials.get('clay') or bpy.data.materials.new('clay')
    mat.use_nodes = True
    b = mat.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.80, 0.78, 0.74, 1)
    b.inputs['Roughness'].default_value = 0.5
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    if 'sun' not in bpy.data.objects:
        s = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
        scn.collection.objects.link(s)
        s.data.energy = 4.2
        s.rotation_euler = (math.radians(50), 0, math.radians(205))
    if 'cam' not in bpy.data.objects:
        c = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
        scn.collection.objects.link(c)
        scn.camera = c
        c.data.lens = 50
    cam = bpy.data.objects['cam']
    H = ob.dimensions.z
    R = max(ob.dimensions.x, ob.dimensions.y)
    dist = max(H * 1.5, R * 2.4) + 40
    a, e = math.radians(215), math.radians(16)
    cam.location = (dist * math.cos(e) * math.sin(a), -dist * math.cos(e) * math.cos(a),
                    dist * math.sin(e) + H * 0.55)
    cam.rotation_euler = (Vector((0, 0, H * 0.48)) - cam.location).to_track_quat('-Z', 'Y').to_euler()


def main():
    out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/sheet'
    os.makedirs(out, exist_ok=True)
    man_path = os.path.join(HERE, 'models.json')
    try:
        man = json.load(open(man_path))
    except Exception:
        man = []
    if isinstance(man, dict):
        man = man.get('models', [])
    built = []
    for e in LANDMARKS:
        name, form, L, W, H, brg, lon, lat, style, kw = e
        ob = build(e)
        tris, dim = write_obj(ob, name)
        scene(ob, name)
        bpy.context.scene.render.filepath = os.path.join(out, f'{name}.png')
        bpy.ops.render.render(write_still=True)
        man = [m for m in man if m.get('file') != f'{name}.obj']
        man.append({'file': f'{name}.obj', 'lon': lon, 'lat': lat, 'bearing': brg,
                    'kind': 'building', 'material': style, 'z': 'ground',
                    'replaces': ''})
        built.append((name, form, tris, dim, (L, W, H)))
        print(f'  {name:26} {form:10} {tris:6,} tris  '
              f'{dim[0]:6.1f} x {dim[1]:5.1f} x {dim[2]:5.1f} m  (target {L} x {W} x {H})',
              flush=True)
    man.sort(key=lambda m: m['file'])
    with open(man_path, 'w') as f:
        json.dump(man, f, indent=1)
        f.write('\n')
    print(f'\n  {len(built)} models written, manifest lists {len(man)}')
    print(f'  contact sheet in {out}')


if __name__ == '__main__':
    main()
