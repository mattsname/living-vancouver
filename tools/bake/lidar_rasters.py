"""Turn one classified City of Vancouver LiDAR 2022 tile into the rasters the bake wants.

The Boston pipeline consumed finished USGS 3DEP products. Vancouver publishes the point cloud
instead, so we render the same three surfaces ourselves, per 1 km tile, in the tile's own
EPSG:26910 grid. rasters.py mosaics them into the local frame afterwards.

  {name}_dtm.tif   10 m  ground elevation, metres          (class 2 and water)
  {name}_hag.tif    2 m  height above ground, metres       (highest return minus ground)
  {name}_chm.tif    2 m  canopy height, metres             (vegetation returns only, 0 = no canopy)

Run directly for a class histogram, which is the only way to confirm the class codes:
  lidar_rasters.py histogram path/to/481000_5456000.las
"""
import sys, os, time, numpy as np, laspy, rasterio
from rasterio.transform import Affine
from scipy import ndimage

CRS = 'EPSG:26910'
# The portal documents an ordered list of its own -- "1 unclassified, 2 bare-earth, 3 low vegetation,
# 4 high vegetation, 5 water, 6 buildings, 7 other, 8 noise" -- but the files are classified to the
# ASPRS standard instead, so 5 is high vegetation and water would be 9. Checked on 490000_5459000:
# class 5 is 81% multi-return with 63% intermediate returns and sits a median 9.2 m above ground,
# which is canopy; water is specular and sits on the ground. Reading 5 as water would have poured
# 30% of the tile, tree tops included, into the ground surface. `histogram` reprints that evidence.
GROUND, WATER, BUILDING = 2, 9, 6
VEG = (3, 4, 5)           # low, medium and high vegetation
NOISE = {7, 8, 18}        # 7 low point, 18 high noise; 8 is excluded whichever list is right
GROUND_LIKE = (GROUND, WATER)
CLASS_NAMES = {0: 'never classified', 1: 'unclassified', 2: 'ground', 3: 'low vegetation',
               4: 'medium vegetation', 5: 'high vegetation', 6: 'building', 7: 'low point (noise)',
               8: 'model key point', 9: 'water', 10: 'rail', 11: 'road surface', 12: 'overlap',
               17: 'bridge deck', 18: 'high noise'}
CHUNK = 4_000_000


def tile_origin(name):
    """Tiles are named for the UTM easting and northing of their south-west corner."""
    e, n = name.split('_')[:2]
    return int(e), int(n)


def _grid(e0, n0, res):
    k = 1000 // res
    return k, Affine(res, 0, e0, 0, -res, n0 + 1000)


def _bin(idx, z, n, how):
    """Per-cell max or min of z over flat cell indices."""
    out = np.full(n, -np.inf if how == 'max' else np.inf, 'f8')
    (np.maximum if how == 'max' else np.minimum).at(out, idx, z)
    return out


def _fill_near(a, valid, max_cells):
    """Nearest-neighbour fill, but only across gaps narrower than max_cells."""
    if valid.all() or not valid.any():
        return a
    dist, (ri, ci) = ndimage.distance_transform_edt(~valid, return_distances=True, return_indices=True)
    out = np.where(valid, a, a[ri, ci])
    return np.where(valid | (dist <= max_cells), out, np.nan)


def _write(path, a, transform, nodata=np.nan):
    with rasterio.open(path, 'w', driver='GTiff', height=a.shape[0], width=a.shape[1], count=1,
                       dtype='float32', crs=CRS, transform=transform, nodata=nodata,
                       compress='deflate', predictor=2, tiled=True) as d:
        d.write(a.astype('f4'), 1)


def _coarse_ground(las_path, e0, n0, res=5):
    """A rough ground surface, only so other classes can be measured against it."""
    k = 1000 // res
    g = np.full((k, k), np.inf)
    with laspy.open(las_path) as f:
        for pts in f.chunk_iterator(CHUNK):
            m = (np.asarray(pts.classification) & 31) == GROUND
            if not m.any():
                continue
            y, z = np.asarray(pts.y)[m], np.asarray(pts.z)[m]
            r = np.clip(((n0 + 1000 - y) // res).astype(int), 0, k - 1)
            c = np.clip(((np.asarray(pts.x)[m] - e0) // res).astype(int), 0, k - 1)
            np.minimum.at(g, (r, c), z)
    ok = np.isfinite(g)
    if not ok.any():
        return None, res
    _, (ri, ci) = ndimage.distance_transform_edt(~ok, return_distances=True, return_indices=True)
    return ndimage.uniform_filter(np.where(ok, g, g[ri, ci]), 3), res


def histogram(las_path):
    """Confirm the class codes rather than trusting the portal's list.

    Height above ground separates vegetation from water and ground; the share of multiple and
    intermediate returns separates a canopy, which the beam passes through, from a hard surface,
    which it does not. Run this on any tile that looks wrong.
    """
    name = os.path.basename(las_path).split('.')[0]
    e0, n0 = tile_origin(name)
    with laspy.open(las_path) as f:
        h = f.header
        print(f'{name}: {h.point_count:,} points, LAS {h.version}, point format {h.point_format.id}')
        print(f'  header bounds  E {h.mins[0]:.1f}..{h.maxs[0]:.1f}  N {h.mins[1]:.1f}..{h.maxs[1]:.1f}  Z {h.mins[2]:.1f}..{h.maxs[2]:.1f}')
        print(f'  tile name says E {e0}..{e0 + 1000}  N {n0}..{n0 + 1000}')
        try:
            crs = h.parse_crs()
            print(f'  declared CRS   {crs.to_string() if crs else "none in header"}')
        except ImportError:
            print(f'  declared CRS   (needs pyproj to read; we take {CRS} from the tile grid)')
    g, res = _coarse_ground(las_path, e0, n0)
    k = 1000 // res
    cnt = np.zeros(32, 'i8'); multi = np.zeros(32, 'i8'); mid = np.zeros(32, 'i8')
    hs = {c: [] for c in range(32)}
    with laspy.open(las_path) as f:
        for pts in f.chunk_iterator(CHUNK):
            c = np.asarray(pts.classification) & 31
            cnt += np.bincount(c, minlength=32)
            nr, rn = np.asarray(pts.number_of_returns), np.asarray(pts.return_number)
            multi += np.bincount(c[nr > 1], minlength=32)
            mid += np.bincount(c[rn < nr], minlength=32)
            if g is None:
                continue
            r = np.clip(((n0 + 1000 - np.asarray(pts.y)) // res).astype(int), 0, k - 1)
            q = np.clip(((np.asarray(pts.x) - e0) // res).astype(int), 0, k - 1)
            hag = np.asarray(pts.z) - g[r, q]
            for cl in np.unique(c):
                v = hag[c == cl]
                hs[int(cl)].append(v if len(v) <= 50000 else v[::max(1, len(v) // 50000)])
    tot = max(cnt.sum(), 1)
    print(f'  {"cl":>3} {"ASPRS name":<19}{"points":>12}{"share":>7}{"multi":>7}{"mid":>6}   height above ground p5/p50/p95/max')
    for c in np.nonzero(cnt)[0]:
        hv = np.concatenate(hs[c]) if hs[c] else np.array([np.nan])
        p = np.nanpercentile(hv, [5, 50, 95])
        print(f'  {c:>3} {CLASS_NAMES.get(c, "?"):<19}{cnt[c]:>12,}{cnt[c] / tot * 100:>6.1f}%'
              f'{multi[c] / max(cnt[c], 1) * 100:>6.0f}%{mid[c] / max(cnt[c], 1) * 100:>5.0f}%'
              f'   {p[0]:7.1f} {p[1]:7.1f} {p[2]:7.1f} {np.nanmax(hv):7.1f}')
    unknown = [int(c) for c in np.nonzero(cnt)[0] if c not in (1, GROUND, BUILDING, *VEG, *NOISE, WATER, 10, 11, 12, 17)]
    if unknown:
        print(f'  unhandled classes present: {unknown}')
    return cnt


def rasterize(las_path, out_dir, res_hag=2, res_dtm=10):
    name = os.path.basename(las_path).split('.')[0]
    e0, n0 = tile_origin(name)
    kh, Th = _grid(e0, n0, res_hag)
    kd, Td = _grid(e0, n0, res_dtm)
    dsm = np.full(kh * kh, -np.inf); veg = np.full(kh * kh, -np.inf); gnd_f = np.full(kh * kh, np.inf)
    gs = np.zeros(kd * kd); gc = np.zeros(kd * kd, 'i8')
    t0 = time.time(); n_pts = 0
    with laspy.open(las_path) as f:
        for pts in f.chunk_iterator(CHUNK):
            x, y, z = np.asarray(pts.x), np.asarray(pts.y), np.asarray(pts.z)
            cl = np.asarray(pts.classification) & 31
            keep = ~np.isin(cl, list(NOISE))
            # a point exactly on the north or east edge belongs to the next tile
            ch = ((n0 + 1000 - y) // res_hag).astype('i8'); cw = ((x - e0) // res_hag).astype('i8')
            keep &= (ch >= 0) & (ch < kh) & (cw >= 0) & (cw < kh)
            if not keep.any():
                continue
            x, y, z, cl = x[keep], y[keep], z[keep], cl[keep]
            ih = ch[keep] * kh + cw[keep]
            n_pts += len(z)
            np.maximum.at(dsm, ih, z)
            g = np.isin(cl, GROUND_LIKE)
            if g.any():
                np.minimum.at(gnd_f, ih[g], z[g])
                idd = ((n0 + 1000 - y[g]) // res_dtm).astype('i8') * kd + ((x[g] - e0) // res_dtm).astype('i8')
                np.add.at(gs, idd, z[g]); np.add.at(gc, idd, 1)
            v = np.isin(cl, VEG)
            if v.any():
                np.maximum.at(veg, ih[v], z[v])
    dsm = dsm.reshape(kh, kh); veg = veg.reshape(kh, kh); gnd_f = gnd_f.reshape(kh, kh)
    # 10 m ground: mean of ground returns, small holes closed, real gaps left to fill_dtm.py
    with np.errstate(invalid='ignore'):
        dtm = np.where(gc.reshape(kd, kd) > 0, gs.reshape(kd, kd) / np.maximum(gc.reshape(kd, kd), 1), np.nan)
    dtm = _fill_near(dtm, np.isfinite(dtm), 3)
    # 2 m ground to subtract: lowest ground return per cell, filled right across the tile and
    # smoothed, since ground moves slowly and every gap sits under a building or dense canopy
    g2 = np.where(np.isfinite(gnd_f), gnd_f, np.nan)
    if np.isfinite(g2).any():
        g2 = ndimage.uniform_filter(_fill_near(g2, np.isfinite(g2), kh), 3)
    else:
        g2 = np.full((kh, kh), np.nan)
    have = np.isfinite(dsm)
    hag = np.where(have, np.maximum(dsm - g2, 0), np.nan)
    chm = np.where(have, np.where(np.isfinite(veg), np.maximum(veg - g2, 0), 0), np.nan)
    os.makedirs(out_dir, exist_ok=True)
    _write(f'{out_dir}/{name}_dtm.tif', dtm, Td)
    _write(f'{out_dir}/{name}_hag.tif', hag, Th)
    _write(f'{out_dir}/{name}_chm.tif', chm, Th)
    return dict(name=name, points=n_pts, ground=float(np.isfinite(dtm).mean()), surface=float(have.mean()),
                canopy=float((np.nan_to_num(chm) > 2).mean()), zmax=float(np.nanmax(hag) if have.any() else 0),
                secs=round(time.time() - t0, 1))


if __name__ == '__main__':
    if sys.argv[1] == 'histogram':
        histogram(sys.argv[2])
    else:
        print(rasterize(sys.argv[1], sys.argv[2]))
