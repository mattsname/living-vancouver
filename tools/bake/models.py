"""Hand-authored OBJ models, placed in the world by an anchor and a bearing.

The bake generates most of what it draws, from footprints, from the LiDAR surface, or from OSM
tags. That is the right default -- it covers the whole port without anyone drawing anything --
but a generator works from a formula, and a formula will not match a real structure. The towers
of Lions Gate stand 111 m above its deck; the superstructure generator guesses 11% of the span
and happens to land near it. For the few landmarks where that gap matters, a model is a model.

  tools/bake/models/models.json      the manifest
  tools/bake/models/*.obj            the models

A manifest entry:

  {"file": "lions-gate.obj",
   "lon": -123.1387, "lat": 49.3147,   anchor: where the model's own origin sits
   "bearing": 155,                     compass degrees its +X axis points
   "kind": "structure",                "structure" for bridges and infrastructure,
                                       "building" for anything that should shade and light
                                       like a building
   "material": "deckside",             structure: from MAT. building: from STY --
                                       wood brick brownstone stone concrete glass
                                       industrial civic structure modern
   "z": "sea",                         where the model's z=0 sits: "sea" for absolute metres
                                       above sea level, "ground" to drop it on the terrain
                                       under its anchor, or a number
   "replaces": "Lions Gate Bridge",    suppress this bridge's generated superstructure
   "deck_z": 36.0}                     optional, bridges only: the roadway's true height above
                                       sea over this model's span

`deck_z` exists because the bake reads a bridge deck's height off the LiDAR surface along its
centreline, and for a through-truss or a through-arch that surface is the superstructure, not
the road. Burrard's deck is 36 m and its arch crowns at 46.9; sampled down the centreline the
LiDAR returns 45-47 everywhere between the galleries, because the arch fills the whole
cross-section. The bake therefore drew the roadway riding over the top of the arch instead of
passing through it.

Only the few bridges with hand-built models can know better, and they already had to measure
the deck to place the model on it. So they say. Outside the model's own extent the LiDAR
profile is used unchanged, and the two are blended so the deck stays a smooth curve.

Authoring, in Blender or anything else:

  - Z up, metres, 1 unit = 1 metre.
  - Put the origin somewhere you can point at on a map -- a tower base, the centre of the
    deck, an abutment -- and give that point's lon/lat as the anchor.
  - Lay the model out along +X, and set bearing to the compass direction that axis should
    point once placed. 0 is north, 90 is east.
  - Triangulate before export. Quads are split here anyway, n-gons are not.
  - Materials are not read from the OBJ; one material per model, named from the palette.

A tile holds int16 coordinates at 1/16 m from its centre, so a model has to fit within about
2 km of its anchor. Lions Gate is 1,547 m end to end, which fits; anything larger has to be
split into several models with their own anchors.
"""
import json, math, os
import numpy as np


def _load_obj(path):
    """Vertices and triangles. Only v and f are read; vn, vt, usemtl and groups are ignored."""
    V = []
    F = []
    with open(path) as f:
        for line in f:
            if line.startswith('v '):
                p = line.split()
                V.append([float(p[1]), float(p[2]), float(p[3])])
            elif line.startswith('f '):
                idx = []
                for tok in line.split()[1:]:
                    # f a, f a/b, f a//c, f a/b/c -- all we want is a, and it may be negative
                    n = int(tok.split('/')[0])
                    idx.append(n - 1 if n > 0 else len(V) + n)
                for k in range(1, len(idx) - 1):          # fan-triangulate the face
                    F.append([idx[0], idx[k], idx[k + 1]])
    if not V or not F:
        raise ValueError(f'{path}: {len(V)} vertices, {len(F)} triangles -- nothing to place')
    return np.array(V, 'f8'), np.array(F, 'i8')


def _cable_lamps(e, ax, an, ex_, sx_, en, sn):
    """Lamp positions along a suspension bridge's main cables, in frame metres with height.

    A suspension bridge is dark at night here and reads as a bare deck floating over the water,
    because lamps come from the city's street-lighting export and a provincial bridge is not in
    it. Lions Gate has carried lights along its cables since 1986 and they are the thing that
    makes it recognisable after dark.

    The curve is the one build_lions_gate.py draws, not an approximation of it: a parabola
    between the tower tops sagging to deck+4, then straight runs down to the anchorages. Keep
    the two in step -- if the model's span, tower height or deck changes, change it here.
    """
    spec = e.get('cable_lights')
    if not spec:
        return None
    main = float(spec['span']); top = float(spec['tower_top'])
    low = float(spec['deck_z']) + float(spec.get('sag_above_deck', 4.0))
    half_y = float(spec.get('offset_y', 5.6))
    step = float(spec.get('spacing', 14.0))
    side = float(spec.get('side_span', 0.0)); anchor_z = float(spec.get('anchor_z', low - 18.0))
    pts = []
    for sy in (-1.0, 1.0):
        y = half_y * sy
        n = max(2, int(main / step))
        for i in range(n + 1):
            t = i / n
            pts.append((-main / 2 + main * t, y, top - (top - low) * (4 * t * (1 - t))))
        if side > 0:                      # the runs down to the anchorages
            m = max(1, int(side / step))
            for sx in (-1.0, 1.0):
                for i in range(1, m + 1):
                    t = i / m
                    pts.append((sx * (main / 2 + side * t), y, top + (anchor_z - top) * t))
    return np.array([(ax + X * ex_ + Y * sx_, an + X * en + Y * sn, Z) for X, Y, Z in pts], 'f8')


def load(dirpath, fwd, mat_of, sty_of, log=print):
    """Every model in the manifest, in frame metres, ready to hand to a mesh.

    Returns a list of dicts: xyz (n,3) frame coordinates with z as height, idx (m,3), kind,
    mat (index into MAT or STY depending on kind), z_mode, anchor (x, n), replaces.
    """
    man = os.path.join(dirpath, 'models.json')
    if not os.path.exists(man):
        return []
    try:
        entries = json.load(open(man))
    except Exception as e:
        log(f'models.json unreadable, skipping all models: {e}')
        return []
    if isinstance(entries, dict):
        entries = entries.get('models', [])
    out = []
    for e in entries:
        path = os.path.join(dirpath, e['file'])
        if not os.path.exists(path):
            log(f'model {e["file"]} is in the manifest but not on disk, skipped')
            continue
        try:
            V, F = _load_obj(path)
        except Exception as ex:
            log(f'model {e["file"]} failed to read, skipped: {ex}')
            continue
        # +X onto the given compass bearing. Frame x is east and n is north, so a bearing of 0
        # sends +X to +n and 90 sends it to +x.
        b = math.radians(float(e.get('bearing', 0)))
        ex_, en = math.sin(b), math.cos(b)                 # where +X lands
        sx_, sn = math.cos(b), -math.sin(b)                # where +Y lands, +X turned right
        ax, an = (float(v) for v in fwd(e['lon'], e['lat']))
        xyz = np.column_stack([
            ax + V[:, 0] * ex_ + V[:, 1] * sx_,
            an + V[:, 0] * en + V[:, 1] * sn,
            V[:, 2],
        ])
        span = float(np.hypot(*(xyz[:, :2].max(0) - xyz[:, :2].min(0))))
        if span > 3800:
            log(f'model {e["file"]} spans {span:.0f} m, past what one tile can hold; '
                'split it into several models with their own anchors')
            continue
        kind = e.get('kind', 'structure')
        want = e.get('material', 'deckside' if kind == 'structure' else 'concrete')
        idx_ = sty_of(want) if kind == 'building' else mat_of(want)
        if idx_ is None:
            log(f'model {e["file"]}: no {"style" if kind == "building" else "material"} '
                f'called {want!r}, skipped')
            continue
        deck = e.get('deck_z')
        out.append(dict(name=e['file'], xyz=xyz, idx=F, kind=kind, mat=idx_,
                        lamps=_cable_lamps(e, ax, an, ex_, sx_, en, sn),
                        z_mode=e.get('z', 'sea'), anchor=(ax, an),
                        replaces=(e.get('replaces') or '').strip(),
                        deck_z=(None if deck is None else float(deck)),
                        xy_min=tuple(xyz[:, :2].min(0)), xy_max=tuple(xyz[:, :2].max(0)),
                        span=span, tris=len(F)))
        log(f'model {e["file"]}: {len(V):,} vertices, {len(F):,} triangles, {span:.0f} m across, '
            f'{kind} {want}' + (f', replacing {e["replaces"]}' if e.get('replaces') else ''))
        if len(F) > 120000:
            log(f'  {e["file"]} has {len(F):,} triangles; the whole downtown is about 200,000, '
                'so consider decimating')
    return out
