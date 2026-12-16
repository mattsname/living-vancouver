"""An axonometric drawing of an area, as the bake builds it and as the tiers build it.

Not a substitute for a screenshot of the city -- that is the real test and it needs a bake.
This exists because it does not: it takes the same two meshes build.py already writes, draws
them side by side from the same viewpoint, and so can show the difference the moment the
massing has run, on any machine, with no renderer and no baked city.

  draw.py .work/out before-after.png              the trial block
  draw.py .work/tile00 downtown.png --az 215 --el 24

The projection is a plain axonometric: no perspective, no camera, so the two halves are
comparable pixel for pixel. Faces are sorted back to front and shaded by their normal against
one light, which is enough to read a massing and deliberately nothing like the city's own
shader -- a drawing that looked like a screenshot would invite being mistaken for one.
"""
import argparse
import gzip
import json
import math
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SKY = (238, 236, 230)
INK = (40, 42, 46)


def read_tile(path):
    """Vertices in metres relative to the tile centre, and triangles, out of an LBT2 tile."""
    b = gzip.open(path, 'rb').read()
    assert b[:4] == b'LBT2', path
    hl = struct.unpack_from('<I', b, 4)[0]
    head = json.loads(b[8:8 + hl])
    o = 8 + hl
    s = {}
    for k, (off, n, t, c) in head.pop('s').items():
        raw = b[o + off:]
        rows = n // c
        if t == 'i2':
            out = np.empty((rows, c), 'i4')
            for j in range(c):
                lo = np.frombuffer(raw, 'u1', rows, (j * 2) * rows)
                hi = np.frombuffer(raw, 'u1', rows, (j * 2 + 1) * rows)
                z = (lo.astype('u4') | (hi.astype('u4') << 8))
                d = ((z >> 1) ^ -(z & 1).astype('i4')).astype('i4')
                out[:, j] = np.cumsum(d.astype('i4')).astype('i2')
            s[k] = out
        elif t == 'u1':
            out = np.empty((rows, c), 'u1')
            for j in range(c):
                out[:, j] = np.cumsum(np.frombuffer(raw, 'u1', rows, j * rows).astype('i4')).astype('u1')
            s[k] = out
        elif t in ('u2', 'u4'):
            w = 2 if t == 'u2' else 4
            z = np.zeros(n, 'u8')
            for j in range(w):
                z |= np.frombuffer(raw, 'u1', n, j * n).astype('u8') << (8 * j)
            d = ((z >> 1).astype('i8') ^ -(z & 1).astype('i8'))
            s[k] = np.cumsum(d).astype('u4')
    p = s['p'].astype('f8')
    # the tile format is x east, y up, z south, at 1/16 m
    xyz = np.column_stack([p[:, 0] / 16, p[:, 2] / 16, p[:, 1] / 16])     # east, south, up
    return xyz, s['i'].reshape(-1, 3), head, s


def render(xyz, tri, w, h, az, el, box=None, title=''):
    im = Image.new('RGB', (w, h), SKY)
    d = ImageDraw.Draw(im)
    if not len(tri):
        return im
    a, e = math.radians(az), math.radians(el)
    # axonometric: rotate about up, then tilt
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(e), math.sin(e)
    X = xyz[:, 0] * ca - xyz[:, 1] * sa
    Y = xyz[:, 0] * sa + xyz[:, 1] * ca
    u = X
    v = -(xyz[:, 2] * ce - Y * se)
    depth = Y * ce + xyz[:, 2] * se
    x0, x1 = (box[0], box[1]) if box else (u.min(), u.max())
    y0, y1 = (box[2], box[3]) if box else (v.min(), v.max())
    pad = 24
    k = min((w - 2 * pad) / max(x1 - x0, 1e-6), (h - 2 * pad) / max(y1 - y0, 1e-6))
    px = (u - (x0 + x1) / 2) * k + w / 2
    py = (v - (y0 + y1) / 2) * k + h / 2

    t = tri
    order = np.argsort(depth[t].mean(1))
    A, B, C = xyz[t[:, 0]], xyz[t[:, 1]], xyz[t[:, 2]]
    n = np.cross(B - A, C - A)
    ln = np.linalg.norm(n, axis=1)
    n = n / np.where(ln[:, None] == 0, 1, ln[:, None])
    light = np.array([0.42, -0.5, 0.76])
    lam = np.abs(n @ light)
    up = np.abs(n[:, 2])
    for i in order:
        s = 0.40 + 0.52 * lam[i]
        # roofs a touch warmer than walls, so a tier reads as a terrace
        c = (int(250 * s), int(246 * s), int(238 * s)) if up[i] > 0.6 else (int(226 * s), int(228 * s), int(233 * s))
        d.polygon([(px[t[i, j]], py[t[i, j]]) for j in range(3)], fill=c, outline=(c[0] - 18, c[1] - 18, c[2] - 18))
    if title:
        try:
            f = ImageFont.truetype('/System/Library/Fonts/Supplemental/Georgia.ttf', 22)
        except OSError:
            f = ImageFont.load_default()
        d.text((pad, pad - 10), title, fill=INK, font=f)
    return im, (x0, x1, y0, y1)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('out_dir', help='what build.py --out was given')
    ap.add_argument('png')
    ap.add_argument('--tile', default=None, help='tx_ty; default: the biggest one written')
    ap.add_argument('--az', type=float, default=205.0)
    ap.add_argument('--el', type=float, default=26.0)
    ap.add_argument('--size', type=int, default=980)
    args = ap.parse_args()

    md = f'{args.out_dir}/massing'
    tiles = sorted((os.path.getsize(f'{md}/{f}'), f[:-7]) for f in os.listdir(md) if f.endswith('.bin.gz'))
    key = args.tile or tiles[-1][1]
    a_xyz, a_tri, _, _ = read_tile(f'{args.out_dir}/current/{key}.bin.gz')
    b_xyz, b_tri, _, _ = read_tile(f'{md}/{key}.bin.gz')

    w, h = args.size, int(args.size * 0.78)
    # one frame for both, from the union, so the two halves are the same view
    _, box = render(np.vstack([a_xyz, b_xyz]),
                    np.vstack([a_tri, b_tri + len(a_xyz)]), w, h, args.az, args.el)
    left, _ = render(a_xyz, a_tri, w, h, args.az, args.el, box, 'as the city is baked now')
    right, _ = render(b_xyz, b_tri, w, h, args.az, args.el, box, 'read as tiers')
    out = Image.new('RGB', (w * 2 + 6, h), (210, 208, 202))
    out.paste(left, (0, 0)); out.paste(right, (w + 6, 0))
    out.save(args.png)
    print(f'{args.png}  tile {key}  {len(a_tri):,} triangles -> {len(b_tri):,}')


if __name__ == '__main__':
    main()
