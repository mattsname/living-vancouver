"""The downtown massing trial: registry, tiers, look, and the two meshes to compare.

  build.py --area block            the trial block, Burrard to Hornby, West Georgia to Dunsmuir
  build.py --tile 0 0              one whole bake tile, for numbers worth comparing
  build.py --area block --out .work/out

What comes out, into --out:

  registry.csv        one row per building: id, name, address, footprint area, the height the
                      city is built with today and how that was decided, the tiers this pass
                      found, material class and colour, and every flag.
  massing/<tx>_<ty>.bin.gz   the tier mesh in the engine's own tile format, so the city can be
                      run with it. Same sections as a baked b/ tile plus `c`, the measured
                      colour, which the building shader reads when it is there.
  massing/<tx>_<ty>.glb.gz   the same geometry as quantised glTF, with _BUILDING_ID on every
                      vertex.
  compare.json        triangles and bytes, tiers against the single prism the bake draws now.

Buildings with a hand-made model in tools/bake/models/models.json are skipped outright, exactly
as bake.py skips them: the model is the better description and a box inside it would only
z-fight. They are listed in the registry with has_model set, so the registry stays a census of
the area rather than of what this tool happened to build.
"""
import argparse
import csv
import json
import os
import sys
import time

import duckdb
import numpy as np
import shapely

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import city_data          # noqa: E402
import look               # noqa: E402
import ortho              # noqa: E402
import osm_tags           # noqa: E402
from area import SEARCH, trial_polygon       # noqa: E402
from frame import TILE, fwd, inv             # noqa: E402
from glb import Glb                          # noqa: E402
from solids import (Q, check_against_bake, current_height, extrude, polys,       # noqa: E402
                    tri_count)
from surface import LasSurface, Surface, rasterize_footprint, roof_mask        # noqa: E402
from tiers import FLOOR, OVERHANG, OVERHANG_FRAC, tiers_for                     # noqa: E402

GEO = os.environ.get('MASSING_GEO', '.geo')
MODELS = 'tools/bake/models/models.json'
TAG_CACHE = '.work/src/downtown-tags.pkl'

t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.1f}]', *a, flush=True)


# ------------------------------------------------------------------ inputs

def hero_names():
    """Building names a hand-made model stands in for, as bake.py reads them."""
    try:
        man = json.load(open(MODELS))
    except OSError:
        return {}
    if isinstance(man, dict):
        man = man.get('models', [])
    return {(e.get('replaces') or '').strip(): e['file']
            for e in man if (e.get('replaces') or '').strip()}


def footprints(where):
    """Overture buildings meeting `where` (a shapely geometry), in frame metres."""
    c = duckdb.connect()
    c.execute('install spatial;load spatial')
    rows = c.execute(
        'select id, height, num_floors, min_height, roof_shape, subtype, class, '
        f"has_parts, name, wkb from '{GEO}/overture/building.parquet'").fetchall()
    g = shapely.from_wkb([bytes(r[-1]) for r in rows])
    g = shapely.transform(g, lambda cc: np.column_stack(fwd(cc[:, 0], cc[:, 1])))
    tree = shapely.STRtree(g)
    keep = sorted(tree.query(where, predicate='intersects'),
                  key=lambda i: -float(shapely.area(g[i])))
    # the whole set stays around as the neighbour context the overhang test needs
    return [(rows[i], g[i]) for i in keep], g, tree


def osm_for(areas):
    """A lookup from footprint to OSM tag dict, by overlap."""
    if not areas:
        return lambda fp: {}
    geos = [a for a, _ in areas]
    tags = [t for _, t in areas]
    tree = shapely.STRtree(geos)

    def of(fp):
        best, score = {}, 0.0
        for i in tree.query(fp, predicate='intersects'):
            inter = shapely.area(shapely.intersection(fp, geos[int(i)]))
            if inter > score:
                best, score = tags[int(i)], inter
        # half the footprint has to be the same building, or it is the neighbour's tags
        return best if score > shapely.area(fp) * 0.4 else {}
    return of


# ------------------------------------------------------------------ one building

def describe(row, fp, surf, others, osm_of, addr, perm, heroes, las=None):
    """Everything the registry and the mesh need about one footprint."""
    (bid, oh, fl, minh, roof_shape, subtype, cls, has_parts, name, _) = row
    area = float(shapely.area(fp))
    # Class 6 points where the LAS reaches, the 2 m rasters everywhere else. One tile is 1 km
    # square and an area usually spills off it, so this is per footprint rather than per run,
    # and the registry records which one answered.
    src = las if (las is not None and las.covers(fp.bounds)) else surf
    from_las = src is las
    hv, cv, T = src.patch(fp.bounds)
    mask = rasterize_footprint(fp, T, hv.shape)
    cells = hv[roof_mask(hv, cv, FLOOR) & mask]
    cells = cells[np.isfinite(cells)]
    cur_h, cur_how = current_height(cells, area, oh, fl)
    cur_how += ' (class 6)' if from_las else ''
    ts, flags = tiers_for(fp, hv, cv, T, mask=mask, others=others)
    top_from = 'lidar' if ts else ''
    if not ts:
        # Too small, or too shadowed, for the tier machinery to say anything: a 17 m2 kiosk
        # covers four cells of a 2 m grid and a tier needs five. Fall back to exactly what the
        # bake does today -- one prism at one height -- so the city stays complete and the
        # registry says which rule produced the row. Most of these are sheds and lane garages
        # where one height is the right answer anyway.
        ts = [dict(level=cur_h, area=area, parts=polys(fp))]
        top_from = f'fallback, {cur_how}'
    elif ts:
        # Overture's height, where the surface agrees with it, is the better number for the
        # top tier. The surface's own level is a percentile of the roof plane and comes in a
        # few metres low on a pitched or tapered crown -- Cathedral Place's chateau roof reads
        # 105 where its parapet is at 116 -- while Overture carries a figure somebody
        # published. Where the two disagree badly the surface wins and the row is flagged:
        # Overture says Park Place is 25 m and the LiDAR has 153 m of it.
        if oh and abs(oh - flags['max_height']) <= max(6.0, 0.12 * flags['max_height']):
            ts[-1]['level'] = float(oh)
            top_from = 'overture (agrees with the surface)'

    tags = osm_of(fp)
    street, n_addr = city_data.address_for(*addr, fp)
    rebuilt = city_data.rebuilt_since(*perm, fp)

    # the class, then the shader style it draws as. Height from the tiers, not from what the
    # city is built with now -- see look.fallback_class.
    top_h = ts[-1]['level'] if ts else cur_h
    cls_name, cls_src = look.classify(tags, cls, subtype, top_h, area)

    wall = look.wall_colour(tags)
    roofc = look.roof_colour_tag(tags)
    roof_src = 'osm' if roofc else ''
    if roofc is None and ts:
        try:
            top_part = max(polys(ts[-1]['parts'][0]) or polys(fp),
                           key=lambda q: q.area, default=None)
            roofc = None if top_part is None else ortho.roof_colour(fp.bounds, top_part)
            roof_src = 'orthophoto 2018'
        except Exception as e:                       # the service is not essential
            log(f'  orthophoto for {name or bid[:8]}: {e}')

    # Two columns, not one. `flags` is the list the report asks for: buildings where the pass
    # knows it may be wrong and declined to guess. `notes` is everything else worth recording.
    # They were one column to begin with and 273 of 278 buildings came back "flagged", because
    # 103 of them merely have Overture building parts -- true, and no reason for anyone to go
    # and look at them.
    flagged, notes = [], []
    if flags['overhang_m2'] >= max(OVERHANG, OVERHANG_FRAC * area):
        flagged.append(f'overhang {flags["overhang_m2"]:.0f} m2 outside the footprint')
    if rebuilt:
        flagged.append(f'permit {rebuilt}; the 2022 cloud may predate it')
    if ts and oh and abs(oh - ts[-1]['level']) > max(10.0, 0.15 * ts[-1]['level']):
        flagged.append(f'overture says {oh:.1f} m, the surface says {ts[-1]["level"]:.1f} m')
    if top_from.startswith('fallback'):
        flagged.append('no tierable roof surface; one prism, as the bake does now')
    if roof_shape and roof_shape not in ('flat',):
        notes.append(f'roof_shape {roof_shape}, massed as a prism')
    if has_parts:
        notes.append('overture has building parts for this; not read')

    c = shapely.get_coordinates(shapely.centroid(fp))[0]
    lon, lat = (float(v) for v in inv(float(c[0]), float(c[1])))
    return dict(
        id=bid, name=name or '', address=street, addresses=n_addr, area=area,
        lon=lon, lat=lat, surface='class 6 LAS' if from_las else 'hag2 2 m raster',
        current_height=cur_h, current_from=cur_how,
        overture_height=oh, overture_floors=fl, roof_shape=roof_shape or '',
        top_from=top_from,
        has_model=heroes.get((name or '').strip(), ''),
        tiers=ts, n_tiers=len(ts),
        top=ts[-1]['level'] if ts else 0.0,
        lidar_max=flags['max_height'], cells=flags['cells'],
        overhang_m2=flags['overhang_m2'], rebuilt=rebuilt,
        material=cls_name, material_from=cls_src,
        wall_colour=wall, roof_colour=roofc, roof_colour_from=roof_src,
        flags='; '.join(flagged), notes='; '.join(notes), fp=fp)


# ------------------------------------------------------------------ meshes

class Pile:
    """Vertices, attributes, colours and triangles, in the engine's tile layout."""

    def __init__(self, ox, on):
        self.ox, self.on = ox, on
        self.p, self.a, self.c, self.i = [], [], [], []
        self.n = 0
        self.tris = 0

    def add(self, v, base, top, sty, rnd, idx, roof_rgb, wall_rgb, tint=0):
        q = np.empty((len(v), 4), 'i2')
        q[:, 0] = np.clip(np.round((v[:, 0] - self.ox) * Q), -32767, 32767)
        q[:, 1] = np.clip(np.round(v[:, 2] * Q), -32767, 32767)
        q[:, 2] = np.clip(np.round(-(v[:, 1] - self.on) * Q), -32767, 32767)
        q[:, 3] = np.clip(np.round((v[:, 2] - base) * 8), -32767, 32767)
        at = np.tile(np.array([sty, int(rnd * 255), min(255, int(round(top - base))), tint],
                              'u1'), (len(v), 1))
        # the colour section: roof rgb, and an alpha that says how far to trust it. 0 means
        # nothing measured, which is also what an unbound attribute reads as on the GPU, so a
        # tile baked without colour keeps the palette it has now.
        rgb = roof_rgb or wall_rgb or (0, 0, 0)
        strength = 0 if (roof_rgb is None and wall_rgb is None) else (200 if roof_rgb else 140)
        col = np.tile(np.array([rgb[0], rgb[1], rgb[2], strength], 'u1'), (len(v), 1))
        self.p.append(q)
        self.a.append(at)
        self.c.append(col)
        idx = np.asarray(idx, 'i8').reshape(-1)
        self.i.append(idx + self.n)
        self.n += len(v)
        self.tris += len(idx) // 3

    def sections(self):
        if not self.n:
            return {}
        i = np.concatenate(self.i).astype('u4')
        i = i.astype('u2') if self.n < 65536 else i
        return {'p': np.concatenate(self.p), 'a': np.concatenate(self.a),
                'c': np.concatenate(self.c), 'i': i}


def tier_solids(b, ground):
    """The stacked prisms for one building, lowest first, as (vertices, indices, tier).

    Each tier starts where the one below it ends, with a metre of overlap so a simplified
    outline that has drifted a little cannot open a seam. The lowest starts below ground, the
    way the bake sinks every building, so a wall on a slope has no gap under it.
    """
    out = []
    floor = ground
    for k, t in enumerate(b['tiers']):
        top = ground + t['level']
        if top <= floor + 0.5:
            continue
        for part in t['parts']:
            for p in polys(part):
                below = 3.0 if k == 0 else 1.0
                v, idx = extrude(p, floor, top, below)
                out.append((v, idx, k))
        floor = top
    return out


def current_triangles(b, ground):
    """How many triangles the bake draws for this footprint today, for the comparison."""
    n = 0
    for p in polys(b['fp']):
        _, idx = extrude(p, ground, ground + b['current_height'], 3.0)
        n += tri_count(idx)
    return n


# ------------------------------------------------------------------ the run

def run(args):
    drift = check_against_bake()
    if drift:
        log('WARNING bake.py height rule has moved; current_height() may no longer mirror it:')
        for d in drift:
            log('   missing from bake.py: ' + d)

    if args.tile is not None:
        tx, ty = args.tile
        where = shapely.box(tx * TILE, ty * TILE, (tx + 1) * TILE, (ty + 1) * TILE)
        label = f'tile {tx}_{ty}'
    else:
        where, _ = trial_polygon()
        label = 'the trial block'
    log(f'{label}: {shapely.area(where):,.0f} m2')

    picked, allg, _ = footprints(where)
    log(f'{len(picked)} footprints')
    heroes = hero_names()
    surf = Surface()
    # MASSING_LAS=path/to/491000_5459000.las reads the tiers from classified class 6 points at
    # MASSING_LAS_RES metres instead of the 2 m rasters, for the ground that tile covers.
    las = None
    if os.environ.get('MASSING_LAS'):
        lp = os.path.expanduser(os.environ['MASSING_LAS'])
        try:
            las = LasSurface(lp, res=float(os.environ.get('MASSING_LAS_RES') or 1.0))
        except Exception as e:
            log(f'MASSING_LAS={lp} could not be read, falling back to the rasters: {e}')
    addr = city_data.addresses()
    perm = city_data.new_builds()
    log(f'{len(addr[1]):,} addresses, {len(perm[1]):,} post-2022 new-build permits')
    areas = osm_tags.load(TAG_CACHE, f'{GEO}/osm/bc.osm.pbf', SEARCH) if args.osm else []
    log(f'{len(areas)} OSM building areas with tags')
    osm_of = osm_for(areas)

    # Neighbour context for the overhang test: every footprint near the area, including the
    # ones being built. tiers_for already cuts the building's own footprint out of its collar,
    # so what has to be excluded here is everybody else -- and on a downtown block that is
    # mostly the party wall next door. Leaving the other picked buildings out of this set was
    # the first attempt and made all six of them report 200-300 m2 of overhang, which was each
    # one measuring its neighbour's roof.
    near = shapely.buffer(where, 40)
    others = shapely.union_all([g for g in allg if shapely.intersects(g, near)])

    out = []
    for row, fp in picked:
        b = describe(row, fp, surf, others, osm_of, addr, perm, heroes, las)
        out.append(b)
        log(f'  {(b["name"] or b["address"] or b["id"][:8])[:34]:36s} '
            f'{b["area"]:7.0f} m2  now {b["current_height"]:6.1f} m ({b["current_from"]})  '
            f'-> {b["n_tiers"]} tier(s) to {b["top"]:6.1f} m  {b["material"]}'
            + ('  [MODEL]' if b['has_model'] else ''))
        if b['flags']:
            log(f'      FLAG {b["flags"]}')
    return out, where, label


def write_registry(rows, path):
    cols = ['id', 'name', 'address', 'addresses', 'lon', 'lat', 'area_m2', 'has_model',
            'current_height_m', 'current_from', 'overture_height_m', 'overture_floors',
            'roof_shape', 'n_tiers', 'tier_levels_m', 'top_m', 'top_from', 'surface',
            'lidar_max_m', 'lidar_cells',
            'material', 'material_from', 'wall_colour', 'roof_colour', 'roof_colour_from',
            'overhang_m2', 'rebuilt_permit', 'flags', 'notes']
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(cols)
        for b in rows:
            w.writerow([
                b['id'], b['name'], b['address'], b['addresses'],
                f'{b["lon"]:.6f}', f'{b["lat"]:.6f}', f'{b["area"]:.0f}',
                b['has_model'], f'{b["current_height"]:.1f}', b['current_from'],
                '' if b['overture_height'] is None else f'{b["overture_height"]:.2f}',
                '' if b['overture_floors'] is None else b['overture_floors'],
                b['roof_shape'], b['n_tiers'],
                ' '.join(f'{t["level"]:.1f}' for t in b['tiers']),
                f'{b["top"]:.1f}', b['top_from'], b['surface'],
                f'{b["lidar_max"]:.1f}', b['cells'],
                b['material'], b['material_from'],
                '' if not b['wall_colour'] else '#%02x%02x%02x' % b['wall_colour'],
                '' if not b['roof_colour'] else '#%02x%02x%02x' % b['roof_colour'],
                b['roof_colour_from'], f'{b["overhang_m2"]:.0f}', b['rebuilt'],
                b['flags'], b['notes']])
    return path


def write_meshes(rows, surf, outdir):
    """One .bin.gz and one .glb.gz per bake tile, plus the comparison numbers."""
    sys.path.insert(0, 'tools/bake')
    import codec

    by_tile = {}
    for b in rows:
        if b['has_model'] or not b['tiers']:
            continue
        c = shapely.get_coordinates(shapely.centroid(b['fp']))[0]
        by_tile.setdefault((int(np.floor(c[0] / TILE)), int(np.floor(c[1] / TILE))), []).append(b)

    os.makedirs(f'{outdir}/massing', exist_ok=True)
    stats = []
    for (tx, ty), bs in sorted(by_tile.items()):
        ox, on = tx * TILE + 500, ty * TILE + 500
        pile = Pile(ox, on)
        # The same buildings as the bake draws them today, written out in the same format, so
        # the byte figures in the report are a measurement and not an estimate. Nothing loads
        # this tile; it exists to be weighed against the massing one.
        now = Pile(ox, on)
        gl = Glb(1 / Q)
        prims, names, info = [], [], []
        ids, mats = [], {}
        now_tris = 0
        for b in bs:
            cc = shapely.get_coordinates(shapely.centroid(b['fp']))[0]
            ground = surf.ground(float(cc[0]), float(cc[1]))
            sty = look.style_index(b['material'])
            rnd = (np.sin(cc[0] * 12.9898 + cc[1] * 78.233) * 43758.5453) % 1.0
            top = ground + b['top']
            bid = len(ids)
            ids.append(dict(id=b['id'], name=b['name'], address=b['address'],
                            material=b['material'], tiers=[t['level'] for t in b['tiers']]))
            gp, gi, gt = [], [], []
            base_n = 0
            for v, idx, k in tier_solids(b, ground):
                pile.add(v, ground, top, sty, rnd, idx, b['roof_colour'], b['wall_colour'])
                gp.append(v)
                gi.append(np.asarray(idx).reshape(-1) + base_n)
                gt.append(np.full(len(v), min(255, k), 'u1'))
                base_n += len(v)
            if not gp:
                continue
            V = np.concatenate(gp)
            qv = np.empty((len(V), 3), 'i2')
            qv[:, 0] = np.clip(np.round((V[:, 0] - ox) * Q), -32767, 32767)
            qv[:, 1] = np.clip(np.round(V[:, 2] * Q), -32767, 32767)
            qv[:, 2] = np.clip(np.round(-(V[:, 1] - on) * Q), -32767, 32767)
            rgb = b['roof_colour'] or b['wall_colour'] or (150, 150, 150)
            key = (b['material'], rgb)
            if key not in mats:
                mats[key] = gl.material(b['material'], rgb,
                                        metallic=0.6 if b['material'] == 'metal' else 0.0,
                                        rough=0.25 if b['material'] == 'glass' else 0.8)
            prims.append(gl.primitive(qv, np.full(len(V), bid, 'u2'),
                                      np.concatenate(gt), np.concatenate(gi), mats[key]))
            k = len(names) + 1
            names.append(b['name'] or b['address'] or b['id'][:8])
            x0, n0, x1, n1 = b['fp'].bounds
            info.append([round((x0 - ox) * 4), round((n0 - on) * 4), round((x1 - ox) * 4),
                         round((n1 - on) * 4), round(ground * 4), round(top * 4), k])
            for p_ in polys(b['fp']):
                nv, ni = extrude(p_, ground, ground + b['current_height'], 3.0)
                now.add(nv, ground, ground + b['current_height'], sty, rnd, ni, None, None)
            now_tris += current_triangles(b, ground)

        secs = pile.sections()
        if not secs:
            continue
        binp = f'{outdir}/massing/{tx}_{ty}.bin'
        codec.write(binp, {'names': [''] + names},
                    {**secs, 'info': np.clip(np.array(info), -32767, 32767).astype('i2')})
        glbp = f'{outdir}/massing/{tx}_{ty}.glb.gz'
        raw, _ = gl.write(glbp, prims, ids)
        nowp = f'{outdir}/current/{tx}_{ty}.bin'
        os.makedirs(f'{outdir}/current', exist_ok=True)
        nsec = now.sections()
        nsec.pop('c', None)                      # the bake has no colour section
        codec.write(nowp, {'names': [''] + names},
                    {**nsec, 'info': np.clip(np.array(info), -32767, 32767).astype('i2')})
        stats.append(dict(tile=f'{tx}_{ty}', buildings=len(bs),
                          tiers_triangles=pile.tris, current_triangles=now_tris,
                          bin_bytes=os.path.getsize(binp + '.gz'),
                          current_bin_bytes=os.path.getsize(nowp + '.gz'),
                          glb_bytes=os.path.getsize(glbp), glb_raw_bytes=raw))
        log(f'  tile {tx}_{ty}: {len(bs)} buildings, {pile.tris:,} triangles '
            f'(bake draws {now_tris:,}), {os.path.getsize(binp + ".gz"):,} B .bin.gz '
            f'against {os.path.getsize(nowp + ".gz"):,} B for the same buildings as they are '
            f'baked now, {os.path.getsize(glbp):,} B .glb.gz')
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--area', choices=['block'], default=None)
    ap.add_argument('--tile', nargs=2, type=int, default=None)
    ap.add_argument('--out', default='.work/out')
    ap.add_argument('--no-osm', dest='osm', action='store_false',
                    help='skip the OSM tag pass (slow first time, cached after)')
    args = ap.parse_args()
    rows, where, label = run(args)
    os.makedirs(args.out, exist_ok=True)
    p = write_registry(rows, f'{args.out}/registry.csv')
    log(f'registry: {p} ({len(rows)} rows)')
    stats = write_meshes(rows, Surface(), args.out)
    summary = dict(
        area=label, buildings=len(rows),
        with_model=sum(1 for b in rows if b['has_model']),
        multi_tier=sum(1 for b in rows if b['n_tiers'] > 1),
        flagged=sum(1 for b in rows if b['flags']),
        from_class6=sum(1 for b in rows if b['surface'] == 'class 6 LAS'),
        tiles=stats,
        tiers_triangles=sum(s['tiers_triangles'] for s in stats),
        current_triangles=sum(s['current_triangles'] for s in stats),
        bin_bytes=sum(s['bin_bytes'] for s in stats),
        current_bin_bytes=sum(s['current_bin_bytes'] for s in stats),
        glb_bytes=sum(s['glb_bytes'] for s in stats))
    json.dump(summary, open(f'{args.out}/compare.json', 'w'), indent=1)
    log('compare: ' + json.dumps({k: v for k, v in summary.items() if k != 'tiles'}))


if __name__ == '__main__':
    main()
