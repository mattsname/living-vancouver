"""Contact sheets of the footprints that stand over water, drawn on the orthophoto.

shoreline.py produces a list. A list of UUIDs and latitudes is not something anybody can make a
judgement from, and the judgement is the whole point: a float home over water belongs there and
a canopy traced off the sea does not, and the only way to tell is to look.

So this draws them. Each footprint goes on its own patch of the city's imagery basemap with its
outline over the top, kept ones in green and unexplained ones in red, captioned with the name,
the area and how much of it is over water. Clustered first, so a wharf with fourteen sheds on it
is one sheet rather than fourteen.

  shore_sheet.py .work/out/over-water.geojson docs/shoreline --max 24

Imagery is the same April 2018 basemap the massing reads roof colour from, which covers the
City of Vancouver and the inner North Shore. A footprint outside it comes out on a blank patch
with its outline still drawn, and says so.
"""
import argparse
import json
import os
import sys

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ortho                       # noqa: E402
from frame import fwd              # noqa: E402

KEPT = (120, 210, 130)
UNEXPLAINED = (240, 90, 80)
PAD = 26.0            # m of context around a footprint, so the wharf under it is visible


def font(sz):
    for p in ('/System/Library/Fonts/Supplemental/Georgia.ttf',
              '/System/Library/Fonts/Helvetica.ttc'):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def cluster(feats, gap=70.0):
    """Group footprints that stand on the same structure, so one wharf is one sheet."""
    geos = [shapely.geometry.shape(f['geometry']) for f in feats]
    geos = [shapely.transform(g, lambda c: np.column_stack(fwd(c[:, 0], c[:, 1]))) for g in geos]
    tree = shapely.STRtree(geos)
    seen, out = set(), []
    for i in range(len(geos)):
        if i in seen:
            continue
        group, stack = [], [i]
        while stack:
            k = stack.pop()
            if k in seen:
                continue
            seen.add(k)
            group.append(k)
            for j in tree.query(shapely.buffer(geos[k], gap), predicate='intersects'):
                if int(j) not in seen:
                    stack.append(int(j))
        out.append([(feats[k], geos[k]) for k in group])
    # the unexplained ones first, by how much ground they cover: those are the sheets somebody
    # actually has to look at, and a wharf of kept float homes can wait
    out.sort(key=lambda g: (-sum(q.area for f, q in g if not f['properties'].get('keep')),
                            -sum(q.area for _, q in g)))
    return out


def sheet(group, size=760):
    xs = shapely.union_all([g for _, g in group]).bounds
    x0, n0, x1, n1 = xs[0] - PAD, xs[1] - PAD, xs[2] + PAD, xs[3] + PAD
    # keep it square so a long wharf and a single shed are drawn at comparable scales
    w, h = x1 - x0, n1 - n0
    s = max(w, h)
    cx, cn = (x0 + x1) / 2, (n0 + n1) / 2
    x0, x1, n0, n1 = cx - s / 2, cx + s / 2, cn - s / 2, cn + s / 2
    try:
        rgb, ox, on, mpp = ortho.patch((x0, n0, x1, n1), res=max(s / size, 0.15), pad=0.0)
        # Outside its own extent the service answers with a white image and a 200, so an empty
        # patch has to be recognised rather than caught. The April 2018 basemap stops at about
        # 49.199 N, which is the Fraser north arm -- half the float homes are south of it.
        blank = float(np.asarray(rgb).std()) < 3.0
        im = (Image.new('RGB', (size, size), (28, 31, 35)) if blank
              else Image.fromarray(rgb).resize((size, size)))
        note = 'outside the imagery basemap' if blank else ''
    except Exception as e:
        im = Image.new('RGB', (size, size), (30, 34, 38))
        note = f'no imagery here ({str(e)[:40]})'
        ox, on, mpp = x0, n1, s / size
    im = im.convert('RGB')
    d = ImageDraw.Draw(im, 'RGBA')
    k = size / s
    for f, g in group:
        kept = bool(f['properties'].get('keep'))
        col = KEPT if kept else UNEXPLAINED
        for q in (g.geoms if hasattr(g, 'geoms') else [g]):
            pts = [((c[0] - x0) * k, (n1 - c[1]) * k) for c in shapely.get_coordinates(q.exterior)]
            d.polygon(pts, fill=col + (58,), outline=col, width=3)
    bar = Image.new('RGB', (size, 86), (22, 24, 27))
    bd = ImageDraw.Draw(bar)
    f0, f1 = font(17), font(13)
    first = group[0][0]['properties']
    title = first.get('name') or f'{len(group)} footprint{"s" if len(group) > 1 else ""}'
    bd.text((12, 8), title[:58], fill=(243, 241, 236), font=f0)
    kept = sum(1 for f, _ in group if f['properties'].get('keep'))
    area = sum(q.area for _, q in group)
    line = (f'{len(group)} footprint{"s" if len(group)>1 else ""}, {area:,.0f} m2 · '
            f'{kept} kept, {len(group)-kept} unexplained · {first["lat"]:.5f}, {first["lon"]:.5f}')
    bd.text((12, 34), line, fill=(176, 180, 186), font=f1)
    why = '; '.join(sorted({f['properties']['keep'] for f, _ in group if f['properties'].get('keep')}))
    bd.text((12, 54), (why or 'nothing keeps these over water')[:96] + ('  — ' + note if note else ''),
            fill=(150, 154, 160), font=f1)
    out = Image.new('RGB', (size, size + 86))
    out.paste(bar, (0, 0)); out.paste(im, (0, 86))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('geojson')
    ap.add_argument('out_dir')
    ap.add_argument('--max', type=int, default=20)
    ap.add_argument('--unexplained-only', action='store_true')
    args = ap.parse_args()
    feats = json.load(open(args.geojson))['features']
    if args.unexplained_only:
        feats = [f for f in feats if not f['properties'].get('keep')]
    os.makedirs(args.out_dir, exist_ok=True)
    groups = cluster(feats)[:args.max]
    print(f'{len(feats)} footprints in {len(groups)} places')
    for i, g in enumerate(groups):
        p = f'{args.out_dir}/{i:02d}.png'
        sheet(g).save(p)
        nm = g[0][0]['properties'].get('name') or '(unnamed)'
        print(f'  {p}  {len(g):3d} footprints  {nm[:40]}')


if __name__ == '__main__':
    main()
