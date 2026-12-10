"""Was anything standing here the last time somebody flew it?

  epoch_mask.py .geo/hrdem-older .geo/ras

Writes was10.npy: uint8, 10 m, over the frame.
  0  no older look at this ground -- the structure pass must not filter on it
  1  an older flight saw this ground and found it bare
  2  an older flight saw this ground and found something standing

This is the one signal that separates a moored ship from a crane. Nothing static can: both are
solid masses over flat low ground, Overture's ocean polygon covers the Deltaport, Westshore and
Centerm wharves alike, and Centerm's wharf deck sits at -0.55 m, lower than boats floating in
Coal Harbour. But a ship moves between flights and a crane does not, so two epochs of the same
berth answer the question that one cannot.

The comparison is only meaningful where two epochs actually exist, which is the City of
Vancouver and its harbour: the city's own 2022 cloud against HRDEM's 2013 and 2016. Everywhere
else in the port HRDEM is the only look there has ever been, so was10 stays 0 there and the
structure pass runs unfiltered -- see berths.geojson for how Roberts Bank is handled instead.

10 m is deliberate. The question is "was there mass in this neighbourhood", not "to the
centimetre", and a vessel is 30 to 350 m long. It also keeps the array at 29 MB rather than the
1.5 GB a 2 m version would cost.

Open Government Licence - Canada 2.0.
"""
import sys, os, glob, numpy as np, rasterio
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.transform import Affine
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import GX0, GN0, TX1, TY1, TILE, M_LON, M_LAT, fwd, inv

SRC, RAS = sys.argv[1], sys.argv[2]
RES = 10
STANDING = 3.0        # m above ground; below this is parked cars, containers one high, noise


def grid():
    x_end, n_end = (TX1 + 1) * TILE, (TY1 + 1) * TILE
    w, h = int((x_end - GX0) / RES), int((n_end - GN0) / RES)
    lon0, lat1 = inv(GX0, n_end)
    return w, h, Affine(RES / M_LON, 0, float(lon0), 0, -RES / M_LAT, float(lat1))


def main():
    w, h, T = grid()
    p = f'{RAS}/was10.npy'
    files = sorted(glob.glob(f'{SRC}/*_hag.tif'))
    if not files:
        raise SystemExit(f'no *_hag.tif in {SRC}; run fetch_hrdem.py into it first')
    if os.path.exists(p):
        try:
            if np.load(p, mmap_mode='r').shape == (h, w):
                print(f'{p} is current for this frame'); return
        except Exception:
            pass
    out = np.zeros((h, w), 'u1')
    for i, f in enumerate(files):
        with rasterio.open(f) as r:
            b = transform_bounds(r.crs, 'EPSG:4326', *r.bounds)
            x0, n0 = fwd(b[0], b[1]); x1, n1 = fwd(b[2], b[3])
            c0 = max(0, int((float(x0) - GX0) / RES)); c1 = min(w, int((float(x1) - GX0) / RES) + 1)
            r1 = max(0, int(((TY1 + 1) * TILE - float(n1)) / RES)); r2 = min(h, int(((TY1 + 1) * TILE - float(n0)) / RES) + 1)
            if c1 <= c0 or r2 <= r1:
                continue
            buf = np.full((r2 - r1, c1 - c0), np.nan, 'f4')
            reproject(rasterio.band(r, 1), buf, src_nodata=r.nodata,
                      dst_transform=T * Affine.translation(c0, r1), dst_crs='EPSG:4326',
                      dst_nodata=np.nan, resampling=Resampling.max, num_threads=4)
            seen = np.isfinite(buf)
            sl = (slice(r1, r2), slice(c0, c1))
            cur = out[sl]
            # 2 beats 1 beats 0: an overlapping tile that saw something wins over one that
            # saw bare ground, because the skirts overlap and only one of them need be right
            out[sl] = np.where(seen & (buf > STANDING), 2, np.where(seen & (cur == 0), 1, cur))
        if (i + 1) % 50 == 0:
            print(f'  {i + 1}/{len(files)}', flush=True)
    np.save(p, out)
    tot = out.size
    print(f'was10.npy {w}x{h} @ {RES} m: {(out == 0).sum() / tot * 100:5.1f}% no older look, '
          f'{(out == 1).sum() / tot * 100:5.1f}% was bare, {(out == 2).sum() / tot * 100:5.1f}% was standing',
          flush=True)


if __name__ == '__main__':
    main()
