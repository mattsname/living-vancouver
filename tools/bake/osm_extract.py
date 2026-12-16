"""OSM PBF -> pickled layers in local metres.

Everything here is clipped to the frame from geo.py, so the pickle is only good for the frame
that made it. It records that frame under the 'frame' key and skips the 17-minute re-read when
it still matches; widening the frame to the port and keeping a city pickle would have meant no
roads, no land use and no piers anywhere in Delta, Richmond, Surrey or New Westminster, with
the bake running to completion and saying nothing.
"""
import sys, os, pickle, osmium, shapely, numpy as np, time
from shapely import wkb
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *
pbf, out = sys.argv[1], sys.argv[2]
fab = osmium.geom.WKBFactory()
PAD = 0.01
FRAME = (S - PAD, W - PAD, N + PAD, E + PAD)
# How wide a road and a rail tuple are here. The frame stamp answers "does this pickle cover the
# ground we are baking"; this answers "was it written by this version of the file", which is a
# different question and used to go unasked. When the bridge work added bridge:structure as a
# 16th road field, a 15-field pickle passed the frame test and the bake died on it at tile time,
# an hour in and pointing at an index error. Bump by construction: the widths are counted off the
# append calls below, so adding a field updates this without anybody remembering to.
SCHEMA = {'road': 16, 'rail': 9}
if os.path.exists(out) and os.path.getsize(out) > 0:
    try:
        _was = pickle.load(open(out, 'rb'))
        was, schema = _was.get('frame'), _was.get('schema')
    except Exception:
        was, schema = None, None
    if was is not None and max(abs(a - b) for a, b in zip(was, FRAME)) < 1e-9:
        if schema == SCHEMA:
            print(f'{out} already covers {FRAME}'); raise SystemExit(0)
        print(f'{out} covers the frame but its layers are {schema or "unstamped"} against '
              f'{SCHEMA}; re-reading', flush=True)
    else:
        print(f'{out} was clipped to {was}, the frame is now {FRAME}; re-reading', flush=True)

# `--check` answers one question for bake.sh -- does the extract need to run again? -- and
# exits 0 for no, 1 for yes, without looking at the PBF. That lets the PBF download be skipped
# entirely when the pickle already fits the frame, which matters because the URL it comes from
# is a "-latest" that changes daily: comparing our copy's length against it would re-fetch
# 1.25 GB on every bake to replace a whole, md5-verified extract with a differently whole one.
if '--check' in sys.argv:
    raise SystemExit(1)


def check_pbf(path):
    """Walk the blob headers before handing the file to osmium.

    A PBF truncated in transit keeps a valid header, so it opens fine and then dies inside the
    iterator with 'invalid BlobHeader size', hundreds of seconds in and pointing at nothing you
    can act on. This reads only the framing -- a couple of seconds -- and says where it ends.
    """
    import struct
    n = os.path.getsize(path); off = 0; blobs = 0
    with open(path, 'rb') as f:
        while off < n:
            b = f.read(4)
            if len(b) < 4:
                return f'ends mid-header after {blobs:,} blobs'
            size, = struct.unpack('>I', b)
            if not 0 < size <= 64 * 1024:
                return (f'blob {blobs:,} at byte {off:,} ({off / n * 100:.2f}% of the file) claims a '
                        f'{size:,}-byte header, which is not a size a PBF can hold')
            raw = f.read(size)
            if len(raw) < size:
                return f'ends inside blob header {blobs:,}'
            ds, i = None, 0
            while i < len(raw):                       # protobuf: find field 3, the datasize
                key = raw[i]; i += 1
                fn, wt = key >> 3, key & 7
                if wt == 2:
                    ln = sh = 0
                    while True:
                        byt = raw[i]; i += 1; ln |= (byt & 0x7f) << sh; sh += 7
                        if not byt & 0x80: break
                    i += ln
                elif wt == 0:
                    v = sh = 0
                    while True:
                        byt = raw[i]; i += 1; v |= (byt & 0x7f) << sh; sh += 7
                        if not byt & 0x80: break
                    if fn == 3: ds = v
                else:
                    break
            if ds is None:
                return f'blob header {blobs:,} carries no datasize'
            off = f.tell() + ds
            if off > n:
                return f'blob {blobs:,} runs {off - n:,} bytes past the end of the file'
            f.seek(off); blobs += 1
    return None


bad = check_pbf(pbf)
if bad:
    raise SystemExit(
        f'\n{pbf}\nis not a whole PBF: {bad}.\n\n'
        'This is what a download cut short looks like. The file opens, the header reads, and\n'
        'osmium then fails deep in the first pass with nothing useful to say. Fetch it again --\n'
        'the `get` helper in tools/bake.sh checks the length it was given against the length it\n'
        'received, so a short file will not survive a second attempt:\n\n'
        '  curl -fL --retry 5 -o .geo/osm/bc.osm.pbf \\\n'
        '    https://download.geofabrik.de/north-america/canada/british-columbia-latest.osm.pbf\n\n'
        'Geofabrik publishes an md5 beside it; compare before trusting it.')
L = {k: [] for k in ('road', 'rail', 'area', 'water', 'waterway', 'pier', 'tree', 'place', 'poi', 'runway', 'barrier', 'named_building', 'part')}
ROAD = {'motorway':0,'motorway_link':0,'trunk':1,'trunk_link':1,'primary':2,'primary_link':2,'secondary':3,'secondary_link':3,'tertiary':4,'tertiary_link':4,
        'residential':5,'unclassified':5,'living_street':5,'service':6,'pedestrian':7,'footway':8,'cycleway':8,'path':8,'steps':8,'busway':4,'track':9}
AREA = {('leisure','park'):'park',('leisure','garden'):'park',('leisure','golf_course'):'golf',('leisure','pitch'):'pitch',('leisure','track'):'track',('leisure','playground'):'playground',
 ('leisure','nature_reserve'):'reserve',('leisure','dog_park'):'park',('leisure','swimming_pool'):'pool',('leisure','marina'):None,('leisure','stadium'):'campus',
 ('landuse','grass'):'grass',('landuse','recreation_ground'):'park',('landuse','village_green'):'park',('landuse','meadow'):'grass',('landuse','forest'):'wood',('landuse','cemetery'):'cemetery',
 ('landuse','residential'):'residential',('landuse','commercial'):'commercial',('landuse','retail'):'commercial',('landuse','industrial'):'industrial',('landuse','railway'):'railyard',('landuse','construction'):'construction',('landuse','brownfield'):'construction',
 ('landuse','farmland'):'grass',('landuse','religious'):'campus',('landuse','education'):'campus',
 ('natural','wood'):'wood',('natural','scrub'):'scrub',('natural','grassland'):'grass',('natural','heath'):'scrub',('natural','wetland'):'wetland',('natural','beach'):'beach',('natural','sand'):'beach',('natural','bare_rock'):'rock',('natural','shingle'):'beach',
 ('amenity','parking'):'parking',('amenity','university'):'campus',('amenity','college'):'campus',('amenity','school'):'campus',('amenity','hospital'):'campus',('amenity','grave_yard'):'cemetery',
 ('aeroway','aerodrome'):'aerodrome',('aeroway','apron'):'apron',('place','square'):'plaza',('highway','pedestrian'):'plaza',('highway','footway'):'plaza',('area:highway','*'):None}
POI = {'tourism':{'museum','attraction','gallery','viewpoint','hotel','artwork','zoo','aquarium','theme_park'},'amenity':{'theatre','library','university','college','hospital','place_of_worship','townhall','courthouse','concert_hall','arts_centre','cinema','marketplace','ferry_terminal','bus_station','school','fire_station','police','fountain','music_venue','stadium'},
 'leisure':{'stadium','park','marina','nature_reserve','garden','golf_course','sports_centre'},'historic':{'monument','memorial','castle','fort','ship','building','battlefield'},'railway':{'station'},'man_made':{'lighthouse','bridge','tower','obelisk'},'aeroway':{'terminal','aerodrome'},'office':{'government'},'natural':{'peak','bay','cape'}}
def inb(lon, lat): return W - PAD < lon < E + PAD and S - PAD < lat < N + PAD
t0 = time.time(); n = 0
fp = osmium.FileProcessor(pbf).with_locations().with_areas()
for o in fp:
    n += 1
    if n % 5000000 == 0: print(n, round(time.time() - t0), {k: len(v) for k, v in L.items()}, flush=True)
    t = o.tags
    if not t: continue
    if o.is_node():
        if not inb(o.location.lon, o.location.lat): continue
        x, y = fwd(o.location.lon, o.location.lat); x, y = float(x), float(y)
        if t.get('natural') == 'tree': L['tree'].append((x, y, t.get('leaf_type', ''), t.get('height', '')))
        if 'place' in t and 'name' in t: L['place'].append((x, y, t['place'], t['name'], t.get('population', '')))
        if 'name' in t:
            for k, vs in POI.items():
                if t.get(k) in vs: L['poi'].append((x, y, k, t[k], t['name'], '', 0.0, 'n%d' % o.id)); break
        if t.get('man_made') == 'lighthouse' and 'name' not in t: L['poi'].append((x, y, 'man_made', 'lighthouse', 'Light', '', 0.0, 'n%d' % o.id))
        continue
    if o.is_way():
        hw, rw, ww = t.get('highway'), t.get('railway'), t.get('waterway')
        ae, mm = t.get('aeroway'), t.get('man_made')
        if not (hw or rw or ww or ae or mm == 'breakwater' or t.get('barrier') in ('city_wall', 'wall')): continue
        if o.is_closed() and (t.get('area') == 'yes'): continue
        try: g = wkb.loads(fab.create_linestring(o), hex=True)
        except Exception: continue
        c = shapely.get_coordinates(g)
        if not (inb(*c[0]) or inb(*c[-1])): continue
        g = to_local(g)
        br = t.get('bridge') not in (None, 'no'); tn = t.get('tunnel') not in (None, 'no') ; ly = t.get('layer', '0')
        # bridge:structure is what a superstructure can be generated from. Plain bridge=yes
        # gives a deck and nothing above it; this says suspension, truss, cable-stayed or arch.
        # Tagged on every crossing that matters here: Lions Gate suspension, the Ironworkers
        # truss, Port Mann and Golden Ears cable-stayed, Pattullo arch.
        bs = t.get('bridge:structure', '') if br else ''
        if hw in ROAD:
            L['road'].append((g, ROAD[hw], hw.endswith('_link'), br, tn, ly, t.get('name', ''), t.get('lanes', ''), t.get('oneway', ''), t.get('service', ''), t.get('ref', ''), t.get('sidewalk', ''), hw, t.get('maxspeed', ''), t.get('turn:lanes',''), bs ))
        elif rw in ('rail', 'subway', 'light_rail', 'tram', 'narrow_gauge'):
            L['rail'].append((g, rw, br, tn, ly, t.get('name', ''), t.get('service', ''), t.get('usage', ''), bs))
        elif ww in ('river', 'stream', 'canal'): L['waterway'].append((g, ww, t.get('name', ''), tn))
        elif ae in ('runway', 'taxiway'): L['runway'].append((g, ae, t.get('ref', ''), t.get('width', '')))
        elif t.get('barrier') or mm: L['barrier'].append((g, t.get('barrier') or mm))
        continue
    if o.is_area():
        nat, mm, lu, b = t.get('natural'), t.get('man_made'), t.get('landuse'), t.get('building')
        want = nat == 'water' or t.get('waterway') in ('riverbank', 'dock') or lu in ('reservoir', 'basin') or mm in ('pier', 'breakwater', 'quay') or (b and 'name' in t) or 'building:part' in t
        cls = None
        for (k, v), c in AREA.items():
            if t.get(k) == v: cls = c; break
        if t.get('highway') in ('pedestrian', 'footway') and t.get('area') != 'yes' and o.from_way(): cls = None if cls == 'plaza' else cls
        poi = None
        if 'name' in t:
            for k, vs in POI.items():
                if t.get(k) in vs: poi = (k, t[k]); break
        if not (want or cls or poi): continue
        try: g = wkb.loads(fab.create_multipolygon(o), hex=True)
        except Exception: continue
        c = g.bounds
        if c[2] < W - PAD or c[0] > E + PAD or c[3] < S - PAD or c[1] > N + PAD: continue
        g = to_local(g)
        if not g.is_valid: g = g.buffer(0)
        if g.is_empty: continue
        if nat == 'water' or t.get('waterway') in ('riverbank', 'dock') or lu in ('reservoir', 'basin'):
            if t.get('intermittent') != 'yes': L['water'].append((g, t.get('water', ''), t.get('name', ''), t.get('salt', ''), t.get('tidal', '')))
        elif mm in ('pier', 'breakwater', 'quay'): L['pier'].append((g, mm, t.get('floating', '')))
        elif cls: L['area'].append((g, cls, t.get('name', ''), t.get('sport', '')))
        if 'building:part' in t: L['part'].append((g, dict((x.k, x.v) for x in t)))
        elif b and 'name' in t: L['named_building'].append((g, t['name'], b, t.get('height', ''), t.get('wikidata', '')))
        if poi:
            r = g.representative_point(); L['poi'].append((r.x, r.y, poi[0], poi[1], t['name'], t.get('wikidata', ''), g.area, 'a%d' % o.id))
print({k: len(v) for k, v in L.items()}, round(time.time() - t0))
L['frame'] = FRAME
# Stamped from what was actually written, not from the constant, so the two cannot drift.
L['schema'] = {k: len(L[k][0]) for k in SCHEMA if L.get(k)} or SCHEMA
if L['schema'] != SCHEMA:
    print(f'warning: wrote layers {L["schema"]} but SCHEMA says {SCHEMA}; update SCHEMA', flush=True)
pickle.dump(L, open(out + '.part', 'wb'), protocol=5)
os.replace(out + '.part', out)
