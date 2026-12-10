"""Mosaic the per-tile LiDAR rasters into the local frame.

  rasters.py SRC [SRC ...] OUT

hag2.npy (uint16 dm, 2 m), chm2.npy (uint16 dm, 2 m, canopy), dtm10.npy (float32 m, 10 m).

Sources are given highest priority first and every surface is first-writer-wins, so where two
sources cover the same ground the earlier one keeps it. That matters now that the port is baked
from two: lidar_rasters.py renders the City of Vancouver's 2022 point cloud (EPSG:26910, 49
points per square metre, classified) and fetch_hrdem.py reads NRCan HRDEM windows for the rest
(EPSG:3979, a 2013-2023 surface with no classification). Inside the city the city wins. Each
file declares its own CRS and is reprojected on the way in.

Sources are read per tile rather than as one big mosaic on purpose: the buffer below is sized
to each file's footprint, and a single port-wide 2 m GeoTIFF would ask for 2.9 GB of it.
"""
import sys, os, glob, numpy as np, rasterio, time
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.transform import Affine
from scipy import ndimage
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import *
*srcs, out = sys.argv[1:]
X_END, N_END = (TX1 + 1) * TILE, (TY1 + 1) * TILE
def grid(res):
    w, h = int((X_END - GX0) / res), int((N_END - GN0) / res)
    lon0, lat1 = inv(GX0, N_END)
    return w, h, Affine(res / M_LON, 0, float(lon0), 0, -res / M_LAT, float(lat1))
def fresh():
    """Whether the three arrays on disk still describe this frame and these sources.

    Judged by shape and not by existence, because the frame's extent sets the shape: widening
    AREA_BOXES past the city moved GX0/GN0 and grew the grid from 2,100 to 5,600 cells across,
    and an array from the narrower frame does not fail to load -- it loads and silently
    mis-indexes everything the bake looks up in it. Mtime catches newly fetched tiles.
    """
    want = {'dtm10.npy': grid(10)[1::-1], 'hag2.npy': grid(2)[1::-1], 'chm2.npy': grid(2)[1::-1]}
    newest = max((os.path.getmtime(f) for s in srcs for f in glob.glob(f'{s}/*.tif')), default=0)
    for name, shape in want.items():
        p = f'{out}/{name}'
        if not os.path.exists(p) or os.path.getmtime(p) < newest:
            return False
        try:
            if np.load(p, mmap_mode='r').shape != shape:
                return False
        except Exception:
            return False
    return True
if fresh():
    print(f'rasters in {out} are current for this frame and these sources', flush=True)
    raise SystemExit
def mosaic(kind, res, dst, conv, resamp):
    w, h, T = grid(res)
    files = [f for s in srcs for f in sorted(glob.glob(f'{s}/*{kind}*.tif'))]
    for f in files:
        with rasterio.open(f) as r:
            b = transform_bounds(r.crs, 'EPSG:4326', *r.bounds)
            x0, n0 = fwd(b[0], b[1]); x1, n1 = fwd(b[2], b[3])
            c0, c1 = max(0, int((x0 - GX0) / res)), min(w, int((x1 - GX0) / res) + 1)
            r0, r1 = max(0, int((N_END - n1) / res)), min(h, int((N_END - n0) / res) + 1)
            if c1 <= c0 or r1 <= r0: continue
            buf = np.full((r1 - r0, c1 - c0), np.nan, 'f4')
            reproject(rasterio.band(r, 1), buf, src_nodata=r.nodata, dst_transform=T * Affine.translation(c0, r0), dst_crs='EPSG:4326', dst_nodata=np.nan, resampling=resamp, num_threads=8)
            conv(dst, (slice(r0, r1), slice(c0, c1)), buf)
    return dst
t = time.time()
w, h, _ = grid(10)
dtm = np.full((h, w), np.nan, 'f4')
def put(d, s, b):
    # The ceiling was 300 m, which was invisible while the only source was city LiDAR topping
    # out near 150 m. HRDEM brings in real terrain: the North Shore slopes at the head of the
    # city box reach 1,040 m, and 57 of the port's tiles have ground above 300 m -- four of
    # them entirely, so they would have arrived as holes for fill_dtm.py to paper over with
    # 30 m Terrarium, on the skyline right behind the inlet's north-shore terminals.
    # 2,000 m is the real limit: bake.py writes height.bin as int16 at 1/16 m and does not
    # clip, so anything past 2,047 m would wrap to negative. Nothing in the frame comes close
    # (Mount Seymour, the highest ground in it, is 1,449 m).
    cur = d[s]; v = np.isfinite(b) & (b > -15) & (b < 2000)
    d[s] = np.where(v & ~np.isfinite(cur), b, cur)
mosaic('dtm', 10, dtm, put, Resampling.average)
print('dtm', dtm.shape, np.isfinite(dtm).mean(), np.nanpercentile(dtm, [0, 1, 50, 99, 100]), time.time() - t, flush=True)
np.save(out + '/dtm10.npy', dtm)
w, h, _ = grid(2)
hag = np.lib.format.open_memmap(out + '/hag2.npy', mode='w+', dtype='u2', shape=(h, w)); hag[:] = 65535
def puth(d, s, b):
    v = np.isfinite(b) & (b > -3) & (b < 260)
    cur = d[s]; new = (np.clip(np.where(v, b, 0), 0, 6000) * 10).astype('u2'); d[s] = np.where(v & (cur == 65535), new, cur)
mosaic('hag', 2, hag, puth, Resampling.nearest)
hag.flush()
print('hag', hag.shape, (hag[::10, ::10] != 65535).mean(), time.time() - t, flush=True)
chm = np.lib.format.open_memmap(out + '/chm2.npy', mode='w+', dtype='u2', shape=(h, w)); chm[:] = 65535
mosaic('chm', 2, chm, puth, Resampling.nearest)
chm.flush()
c = chm[::10, ::10]
print('chm', chm.shape, (c != 65535).mean(), 'canopy over 2 m:', ((c != 65535) & (c > 20)).mean(), time.time() - t)
