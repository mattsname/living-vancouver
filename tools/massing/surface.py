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

If the LAS does turn up, `las_points` reads class 6 out of it and the rest of the pipeline takes
those instead, at whatever resolution asks for. Point it at the tile with:

  MASSING_LAS=~/Downloads/491000_5459000.las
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

    Only used when MASSING_LAS names a tile. The tiles are in EPSG:26910, so this needs pyproj;
    everything else in this toolkit works in the frame directly.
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


def rasterize_footprint(fp, transform, shape):
    """The footprint as a boolean mask on a patch grid."""
    return rasterio.features.rasterize([(fp, 1)], out_shape=shape, transform=transform,
                                       dtype='u1').astype(bool)
