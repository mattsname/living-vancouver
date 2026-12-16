"""The LiDAR surface under one footprint, as a small array in the local frame.

The bake reads three mosaics out of .geo/ras, all on the frame's own grid:

  hag2.npy   2 m   height above ground, decimetres, 65535 = no return   (highest return)
  chm2.npy   2 m   canopy height, decimetres, vegetation returns only
  dtm10f.npy 10 m  ground elevation, metres, gap-filled

hag2 is the *highest* return minus ground, so inside a footprint it is the roof -- but it is
every class, not class 6. A tree leaning over a parapet, a rooftop antenna and a tower crane all
read as roof. chm2 is the vegetation-only surface from the same cloud, so subtracting it as a
mask is how a cedar is told from a cornice; that is the same gate the bake already uses to stop
Kitsilano's street trees baking as sheds (see STRUCT_* in bake.py).

Why rasters and not the point cloud. The ask was class 6 -- building -- points, which would be
better: they carry the roof at 49 points/m2 and are classified away from vegetation at source.
The City of Vancouver serves the 2022 cloud from webtransfer.vancouver.ca, which sits behind
Cloudflare and answers a scripted request with 403 (checked tonight on 491000_5459000.zip, the
one tile this trial needs). fetch_lidar.py has carried instructions for that since it was
written: fetch in a browser, then LIDAR_SRC=~/Downloads. So the rasters are what a script can
have, and they are rendered from those same classified points -- 2 m instead of 0.14 m spacing.

That resolution is enough for what the tiers need. Over Park Place's 2,831 m2 footprint hag2
gives 698 samples, which separates a 140 m tower from a 20 m podium with hundreds of cells to
spare. It is not enough to trace a parapet, which is why every tier outline is simplified
anyway.

If the LAS does turn up, `LasSurface` rasterises class 6 out of it at whatever resolution is
asked for and hands tiers.py the same shape of answer the mosaics do, so the two cannot
disagree about what a tier is. Per footprint, not per run: one tile is 1 km square, an area
usually spills off it, and the registry's `surface` column records which one answered.

  MASSING_LAS=~/Downloads/491000_5459000.las   tools/massing/build.py --area block
  MASSING_LAS_RES=0.5                          finer than the default 1 m

  python tools/massing/surface.py              self-test, against a synthetic tile
"""
import os
import numpy as np
import rasterio.features
from rasterio.transform import Affine

from frame import GX0, N_END

RAS = os.environ.get('MASSING_RAS') or '.geo/ras'
NODATA = 65535
VEG_MIN = 2.0          # m of canopy over a cell before it is called a plant, as in bake.py
CANOPY_BAD = 6000      # chm2 carries this where it has no reading; bake.py zeroes it the same way


class Surface:
    """The three mosaics, memory-mapped, with frame-metre lookups."""

    def __init__(self, ras=RAS):
        self.hag = np.load(f'{ras}/hag2.npy', mmap_mode='r')
        self.chm = np.load(f'{ras}/chm2.npy', mmap_mode='r')
        self.dtm = np.load(f'{ras}/dtm10f.npy', mmap_mode='r')

    def ground(self, x, n):
        """Ground elevation in metres above sea at one frame point, from the 10 m DTM."""
        r = int(np.clip((N_END - n) / 10, 0, self.dtm.shape[0] - 1))
        c = int(np.clip((x - GX0) / 10, 0, self.dtm.shape[1] - 1))
        return float(self.dtm[r, c])

    def patch(self, bounds, pad=3.0):
        """Height-above-ground and canopy over a bounding box, at the rasters' native 2 m.

        Returns (hag, canopy, transform) with hag in metres and NaN where the cloud had no
        return, canopy in metres with 0 for no canopy, and an affine that puts both on the
        frame. `pad` widens the box, so a footprint's edge cells are whole and an overhang
        just outside it is visible.
        """
        x0, n0, x1, n1 = bounds
        c0 = int(np.floor((x0 - pad - GX0) / 2))
        r0 = int(np.floor((N_END - (n1 + pad)) / 2))
        w = int(np.ceil((x1 + pad - GX0) / 2)) - c0 + 1
        h = int(np.ceil((N_END - (n0 - pad)) / 2)) - r0 + 1
        r0c, c0c = max(r0, 0), max(c0, 0)
        hv = np.full((h, w), np.nan, 'f4')
        cv = np.zeros((h, w), 'f4')
        rs = slice(r0c, min(r0 + h, self.hag.shape[0]))
        cs = slice(c0c, min(c0 + w, self.hag.shape[1]))
        if rs.stop > rs.start and cs.stop > cs.start:
            a = np.asarray(self.hag[rs, cs]).astype('f4')
            a[a == NODATA] = np.nan
            hv[rs.start - r0:rs.stop - r0, cs.start - c0:cs.stop - c0] = a / 10
            b = np.asarray(self.chm[rs, cs]).astype('f4')
            b[b > CANOPY_BAD] = 0
            cv[rs.start - r0:rs.stop - r0, cs.start - c0:cs.stop - c0] = b / 10
        return hv, cv, Affine(2, 0, GX0 + c0 * 2, 0, -2, N_END - r0 * 2)


def roof_mask(hag, canopy, floor=2.5):
    """Cells that are roof: a return, high enough to be built, and not a plant.

    The vegetation test is the gate, not the height: a 12 m warehouse and a 12 m maple are the
    same number in hag2 and only chm2 tells them apart.
    """
    return np.isfinite(hag) & (hag > floor) & (canopy <= VEG_MIN)


def las_points(path, cls=6):
    """Class 6 points out of a LAS/LAZ tile, in frame metres with z as height above sea.

    The tiles are in EPSG:26910, so this needs pyproj; everything else in this toolkit works in
    the frame directly. A downtown tile is around 60 million points and about a tenth of them
    are class 6, so this holds a few hundred megabytes while it runs and is read once.
    """
    import laspy
    import pyproj
    with laspy.open(path) as f:
        pts = f.read()
    keep = pts.classification == cls
    e = np.asarray(pts.x)[keep]
    n = np.asarray(pts.y)[keep]
    z = np.asarray(pts.z)[keep]
    t = pyproj.Transformer.from_crs('EPSG:26910', 'EPSG:4326', always_xy=True)
    lon, lat = t.transform(e, n)
    from frame import fwd
    fx, fn = fwd(lon, lat)
    return np.column_stack([fx, fn, z])


class LasSurface:
    """The same `patch` interface as Surface, built from class 6 points instead of the rasters.

    The points are rasterised rather than clustered directly, because the half of the job the
    rasters are good for -- tracing a tier's outline and clipping it to the footprint -- wants a
    grid either way, and reusing one code path means the LAS run and the raster run cannot
    quietly disagree about what a tier is. What the points buy is resolution and a classifier:
    `res` metres instead of 2, and class 6 is building, so nothing has to be gated against a
    canopy model to keep a cedar out of a cornice.

    A cell takes the highest point in it, which is the same thing hag2 holds. Cells with no
    point in them are NaN -- an eave overhanging its own wall leaves a hole at 0.5 m that does
    not exist at 2 m -- so the array is closed over gaps of a cell or two before it is handed
    on. Ground comes from the 10 m DTM, as it does for the rasters.
    """

    def __init__(self, las, ras=RAS, res=1.0):
        self.res = float(res)
        self.dtm = np.load(f'{ras}/dtm10f.npy', mmap_mode='r')
        self.pts = las_points(las) if isinstance(las, str) else las
        print(f'{len(self.pts):,} class 6 points from {las if isinstance(las, str) else "memory"}',
              flush=True)

    def ground(self, x, n):
        r = int(np.clip((N_END - n) / 10, 0, self.dtm.shape[0] - 1))
        c = int(np.clip((x - GX0) / 10, 0, self.dtm.shape[1] - 1))
        return float(self.dtm[r, c])

    def covers(self, bounds):
        """Does this tile hold the ground under a footprint? One LAS is 1 km square."""
        x0, n0, x1, n1 = bounds
        p = self.pts
        return bool(((p[:, 0] >= x0) & (p[:, 0] <= x1)
                     & (p[:, 1] >= n0) & (p[:, 1] <= n1)).any())

    def patch(self, bounds, pad=3.0):
        """Height above ground and a zero canopy, on a `res` metre grid. Same shape of answer
        as Surface.patch, so tiers_for cannot tell the difference."""
        x0, n0, x1, n1 = (bounds[0] - pad, bounds[1] - pad, bounds[2] + pad, bounds[3] + pad)
        w = max(int(np.ceil((x1 - x0) / self.res)), 1)
        h = max(int(np.ceil((n1 - n0) / self.res)), 1)
        T = Affine(self.res, 0, x0, 0, -self.res, n1)
        p = self.pts
        keep = (p[:, 0] >= x0) & (p[:, 0] < x0 + w * self.res) \
            & (p[:, 1] > n1 - h * self.res) & (p[:, 1] <= n1)
        out = np.full((h, w), np.nan, 'f4')
        if keep.any():
            q = p[keep]
            col = ((q[:, 0] - x0) / self.res).astype(int)
            row = ((n1 - q[:, 1]) / self.res).astype(int)
            np.clip(col, 0, w - 1, out=col)
            np.clip(row, 0, h - 1, out=row)
            flat = row * w + col
            top = np.full(h * w, -np.inf, 'f8')
            np.maximum.at(top, flat, q[:, 2])
            top = top.reshape(h, w)
            # absolute elevation to height above ground, per 10 m DTM cell
            gx = x0 + (np.arange(w) + 0.5) * self.res
            gn = n1 - (np.arange(h) + 0.5) * self.res
            gr = np.clip(((N_END - gn) / 10).astype(int), 0, self.dtm.shape[0] - 1)
            gc = np.clip(((gx - GX0) / 10).astype(int), 0, self.dtm.shape[1] - 1)
            gnd = np.asarray(self.dtm[gr[:, None], gc[None, :]], 'f4')
            out = np.where(np.isfinite(top), top - gnd, np.nan).astype('f4')
            out = _close_gaps(out)
        return out, np.zeros_like(out), T


def _close_gaps(a, iters=1):
    """Fill cells with no point from their neighbours, but only one or two wide.

    A roof at 1 m has pinholes where a return happened to miss; a courtyard does not, and must
    stay a hole. Dilating once covers the first and leaves the second.
    """
    from scipy import ndimage
    out = a.copy()
    for _ in range(iters):
        bad = ~np.isfinite(out)
        if not bad.any():
            break
        filled = ndimage.maximum_filter(np.where(bad, -np.inf, out), size=3)
        near = ndimage.binary_dilation(np.isfinite(out), iterations=1) & bad
        out = np.where(near & np.isfinite(filled), filled, out)
    return out


def rasterize_footprint(fp, transform, shape):
    """The footprint as a boolean mask on a patch grid."""
    return rasterio.features.rasterize([(fp, 1)], out_shape=shape, transform=transform,
                                       dtype='u1').astype(bool)


def selftest():
    """Check the class 6 path end to end against a synthetic tile, so a 1.5 GB download is not
    the first time it runs. Writes a small LAS in the city's own CRS, reads it back, and asks
    tiers.py what it sees.

      python tools/massing/surface.py
    """
    import sys
    import tempfile
    import laspy
    import pyproj
    import shapely
    from tiers import tiers_for
    from frame import inv

    # a 40 x 40 m podium at 20 m with a 20 x 20 m tower at 140 m on it, in the trial block
    rng = np.random.default_rng(7)
    cx, cn = 60.0, 230.0                                   # frame metres
    lon, lat = (float(v) for v in inv(cx, cn))
    t = pyproj.Transformer.from_crs('EPSG:4326', 'EPSG:26910', always_xy=True)
    e0, n0 = t.transform(lon, lat)
    # The real ground under that point, not a guess. A made-up datum was the first version and
    # it put the podium 2 m above a 23 m DTM, i.e. below FLOOR, so the podium vanished and the
    # test failed for a reason that had nothing to do with the code under test.
    gnd = Surface().ground(cx, cn)
    pod = np.column_stack([rng.uniform(e0 - 20, e0 + 20, 24000),
                           rng.uniform(n0 - 20, n0 + 20, 24000),
                           np.full(24000, gnd + 20.0)])
    tow = np.column_stack([rng.uniform(e0 - 10, e0 + 10, 12000),
                           rng.uniform(n0 - 10, n0 + 10, 12000),
                           np.full(12000, gnd + 140.0)])
    tree = np.column_stack([rng.uniform(e0 + 24, e0 + 30, 3000),
                            rng.uniform(n0 - 6, n0 + 6, 3000),
                            np.full(3000, gnd + 12.0)])     # class 5, must not become a tier
    xyz = np.vstack([pod, tow, tree])
    cls = np.concatenate([np.full(len(pod) + len(tow), 6, 'u1'), np.full(len(tree), 5, 'u1')])

    hdr = laspy.LasHeader(point_format=3, version='1.2')
    hdr.offsets = xyz.min(0)
    hdr.scales = [0.01, 0.01, 0.01]
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.classification = cls
    path = os.path.join(tempfile.mkdtemp(), 'selftest.las')
    las.write(path)

    pts = las_points(path)
    ok = len(pts) == len(pod) + len(tow)
    print(f'  {"ok  " if ok else "FAIL"} class 6 only: {len(pts):,} of {len(xyz):,} points kept')

    s = LasSurface(path, res=1.0)
    fp = shapely.box(cx - 20, cn - 20, cx + 20, cn + 20)
    hv, cv, T = s.patch(fp.bounds)
    res_ok = abs(T.a - 1.0) < 1e-9
    print(f'  {"ok  " if res_ok else "FAIL"} patch is {T.a:.2f} m cells, {hv.shape[1]}x{hv.shape[0]}')
    ts, flags = tiers_for(fp, hv, cv, T)
    got = [round(t['level']) for t in ts]
    tier_ok = len(got) == 2 and abs(got[0] - 20) <= 3 and abs(got[1] - 140) <= 4
    print(f'  {"ok  " if tier_ok else "FAIL"} tiers {got} m above ground '
          f'(wanted about [20, 140]); ground there is {gnd:.1f} m')
    print(f'  ..   the 2 m rasters give {len(tiers_for(fp, *Surface().patch(fp.bounds))[0])} '
          'tier(s) over the same footprint, from real data')
    print('selftest:', 'ok' if (ok and res_ok and tier_ok) else 'FAILED')
    sys.exit(0 if (ok and res_ok and tier_ok) else 1)


if __name__ == '__main__':
    selftest()
