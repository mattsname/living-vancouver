"""Read NRCan HRDEM 1 m DSM and DTM windows into the rasters the bake wants.

The City of Vancouver publishes a point cloud, so inside the city lidar_rasters.py renders the
surfaces itself. Nobody publishes a classified point cloud for the rest of the port, so out
there we take finished rasters instead: the HRDEM 1 m mosaic, which is a pair of 500,000 px
square COGs on S3. Reading a 1 km window out of one costs about a megabyte, so the whole port
is ~1.6 GB of range requests rather than the 124 GB of LAS the same ground would cost.

  fetch_hrdem.py .geo/hrdem port            every frame tile the area touches
  fetch_hrdem.py .geo/hrdem port 15_0 ...   only these

  HRDEM_COV=dir   skip frame tiles already covered by City of Vancouver rasters in dir
                  (bake.sh passes .geo/lidar/ras; the city's own 2022 data is denser,
                  newer and actually classified, so it wins wherever it reaches)
  HRDEM_MAX=n     stop after n tiles
  HRDEM_RES=2     mosaic resolution to read, 1 or 2 (default 1)
  HRDEM_JOBS=n    tiles in flight at once (default 4; this saturates a home connection
                  long before it saturates S3, so it is set to share rather than to finish)

Writes, per frame tile, in the mosaic's own EPSG:3979 -- rasters.py reprojects on the way in,
so there is no point resampling twice:

  {tx}_{ty}_dtm.tif   10 m  ground elevation, metres
  {tx}_{ty}_hag.tif    2 m  height above ground, metres (DSM minus DTM)
  {tx}_{ty}_none       an empty marker: this tile is all water or outside the acquisition

That marker is what makes a re-run cheap. 147 of the port's 1,074 tiles are open water in the
Strait or the inlet and hold no ground at all; without a marker they look exactly like tiles
still to do, so every re-run spent half an hour reading them from S3 again to rediscover that
they are empty. Delete the markers to force a genuine re-read.

No {tx}_{ty}_chm.tif. HRDEM is a surface, not a classification: it cannot tell a tree from a
warehouse, and bake.py reads a missing canopy as no canopy (the 65535 nodata trips its
`H[H > 6000] = 0`), which is what we want outside the city.

Heights are CGVD2013. The city's 2022 LiDAR is CGVD28GVRD, and measured against HRDEM over
Burnaby and Vancouver the two differ by +0.14 m, median, with HRDEM the higher. That is a
tenth of the 2 m HAG quantisation and is left uncorrected; see DATA_SOURCES.md.

Open Government Licence - Canada 2.0.
"""
import sys, os, time, math, warnings, threading, numpy as np, rasterio
import concurrent.futures as cf
from rasterio.warp import transform_bounds
from rasterio.transform import Affine
from rasterio.windows import from_bounds
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import TILE, TX0, TY0, TX1, TY1, fwd, inv, area_box

BUCKET = 'https://canelevation-dem.s3.ca-central-1.amazonaws.com/hrdem-mosaic-{r}m'
CRS = 'EPSG:3979'
OUT = sys.argv[1]
AREA = sys.argv[2] if len(sys.argv) > 2 else 'all'
ONLY = set(sys.argv[3:])
RES = int(os.environ.get('HRDEM_RES') or 1)
# ~60 m, so a tile carries enough skirt for the bilinear lookups rasters.py does at its edges
PAD = 0.0008
os.makedirs(OUT, exist_ok=True)


def sources():
    """The DSM and DTM of the mosaic covering the port.

    The catalogue splits the mosaic into 500 km blocks of EPSG:3979. The port box straddles the
    seam at x = -2,000,000, but only by 3.6 km at the south-west corner, and that corner is
    open water in the Strait of Georgia. So block 2_3 alone covers every tile with land in it.
    """
    b = BUCKET.format(r=RES)
    return f'{b}/2_3-mosaic-{RES}m-dsm.tif', f'{b}/2_3-mosaic-{RES}m-dtm.tif'


def covered_by_city(cov_dir):
    """Frame tiles the city's own LiDAR already reaches, as a set of (tx, ty).

    Read off what lidar_rasters.py has actually written rather than asking the city's catalogue
    again: the question is which tiles have better data on disk, and the files are the answer.
    The city's grid is 1 km in UTM 10, named for its south-west corner.
    """
    out = set()
    if not cov_dir or not os.path.isdir(cov_dir):
        return out
    for f in os.listdir(cov_dir):
        if not f.endswith('_dtm.tif'):
            continue
        try:
            e, n = (int(v) for v in f.split('_')[:2])
        except ValueError:
            continue
        w, s, ee, nn = transform_bounds('EPSG:26910', 'EPSG:4326', e, n, e + 1000, n + 1000)
        # every frame tile that UTM tile touches, by corner lookup
        for lon, lat in ((w, s), (ee, s), (w, nn), (ee, nn)):
            x, m = fwd(lon, lat)
            out.add((math.floor(float(x) / TILE), math.floor(float(m) / TILE)))
    return out


def tiles():
    """Frame tiles in the area, nearest the centre first, so a capped run is contiguous."""
    import shapely
    limit = area_box(AREA)
    out = [(tx, ty) for tx in range(TX0, TX1 + 1) for ty in range(TY0, TY1 + 1)
           if shapely.box(tx * TILE, ty * TILE, (tx + 1) * TILE, (ty + 1) * TILE).intersects(limit)]
    if ONLY:
        out = [t for t in out if f'{t[0]}_{t[1]}' in ONLY]
    return sorted(out, key=lambda t: abs(t[0]) + abs(t[1]))


def window(src, tx, ty):
    """The tile's ground, read at the mosaic's native resolution in its own grid."""
    lo0, la0 = inv(tx * TILE, ty * TILE)
    lo1, la1 = inv((tx + 1) * TILE, (ty + 1) * TILE)
    bb = transform_bounds('EPSG:4326', CRS, float(lo0) - PAD, float(la0) - PAD,
                          float(lo1) + PAD, float(la1) + PAD)
    win = from_bounds(*bb, transform=src.transform).round_offsets().round_lengths()
    a = src.read(1, window=win, masked=True).astype('f4').filled(np.nan)
    return a, src.window_transform(win)


def coarsen(a, transform, res):
    """Block-mean to res metres. The mosaic is 1 m and nothing here wants that."""
    k = max(1, int(round(res / RES)))
    if k == 1:
        return a, transform
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    if h == 0 or w == 0:
        return a, transform
    b = a[:h, :w].reshape(h // k, k, w // k, k)
    with warnings.catch_warnings():               # a block of all water is nodata, not a problem
        warnings.simplefilter('ignore', RuntimeWarning)
        out = np.nanmean(b, axis=(1, 3))
    return out, transform * Affine.scale(k, k)


def write(path, a, transform):
    with rasterio.open(path, 'w', driver='GTiff', height=a.shape[0], width=a.shape[1], count=1,
                       dtype='float32', crs=CRS, transform=transform, nodata=np.nan,
                       compress='deflate', predictor=2, tiled=True) as d:
        d.write(a.astype('f4'), 1)


def main():
    todo = tiles()
    skip = covered_by_city(os.environ.get('HRDEM_COV'))
    left = 0
    if skip and not ONLY:
        keep = [t for t in todo if t not in skip]
        left = len(todo) - len(keep)
        todo = keep
    cap = int(os.environ.get('HRDEM_MAX') or 0)
    capped = len(todo)
    if cap:
        todo = todo[:cap]
    print(f'{AREA}: {len(todo)} frame tiles from HRDEM {RES} m'
          f'{f" of {capped}" if cap and capped > len(todo) else ""}'
          f'{f", {left} left to the city" if left else ""}', flush=True)
    dsm_u, dtm_u = sources()
    # One pair of dataset handles per worker. A rasterio dataset is not safe for concurrent
    # reads, and re-opening per tile would spend a round trip on the COG header 851 times.
    local = threading.local()
    def handles():
        if not hasattr(local, 'h'):
            local.h = (rasterio.open(dsm_u), rasterio.open(dtm_u))
        return local.h
    def drop():
        """Let go of this thread's handles. A read that fails mid-COG can leave GDAL's cached
        tile-offset array for the dataset in a state the next read trips over too."""
        for d in getattr(local, 'h', ()):
            try: d.close()
            except Exception: pass
        if hasattr(local, 'h'):
            del local.h

    def read_pair(tx, ty, tries=4):
        """Both windows, retried. 1,074 tiles times two 500,000 px COGs over HTTP is enough
        range requests that S3 will drop one; 'Cannot read offset/size for strile' is what
        that looks like, and it succeeds on the next attempt."""
        for k in range(tries):
            try:
                dsm_s, dtm_s = handles()
                dsm, T = window(dsm_s, tx, ty)
                dtm, _ = window(dtm_s, tx, ty)
                return dsm, dtm, T
            except Exception as e:
                drop()
                if k == tries - 1:
                    raise
                print(f'  {tx}_{ty}: {type(e).__name__}, retrying ({k + 1}/{tries - 1})', flush=True)
                time.sleep(2 * (k + 1))

    def one(t):
        tx, ty = t
        name = f'{tx}_{ty}'
        dtm_p, hag_p = f'{OUT}/{name}_dtm.tif', f'{OUT}/{name}_hag.tif'
        none_p = f'{OUT}/{name}_none'
        if (os.path.exists(dtm_p) and os.path.exists(hag_p)) or os.path.exists(none_p):
            return name, 'done', None
        t1 = time.time()
        try:
            dsm, dtm, T = read_pair(tx, ty)
        except Exception as e:
            # one bad tile should not lose the other thousand; fill_dtm.py covers the hole
            # and re-running picks it up, because a tile with no files is a tile still to do
            return name, 'skip', f'{type(e).__name__}: {e}'
        if dsm.shape != dtm.shape:
            return name, 'skip', f'DSM {dsm.shape} and DTM {dtm.shape} disagree'
        have = np.isfinite(dsm) & np.isfinite(dtm)
        if not have.any():
            # All water, or off the end of the acquisition. fill_dtm.py covers it. Leave a
            # marker so the next run does not pay to learn this again.
            open(none_p, 'w').close()
            return name, 'skip', 'no data (water or outside coverage)'
        hag = np.where(have, np.maximum(dsm - dtm, 0), np.nan)
        d10, T10 = coarsen(dtm, T, 10)
        h2, T2 = coarsen(hag, T, 2)
        # write to a temporary name and move it into place, so an interrupted run never
        # leaves a half-written GeoTIFF that the next one mistakes for a finished tile
        write(dtm_p + '.part', d10, T10); os.replace(dtm_p + '.part', dtm_p)
        write(hag_p + '.part', h2, T2); os.replace(hag_p + '.part', hag_p)
        kb = (os.path.getsize(dtm_p) + os.path.getsize(hag_p)) / 1024
        return name, 'read', (f'{dsm.shape[1]}x{dsm.shape[0]} px, ground {np.isfinite(dtm).mean():.0%} '
                              f'surface {have.mean():.0%}, ground {np.nanmedian(d10):6.1f} m, tallest '
                              f'{np.nanmax(h2):5.1f} m [{kb:5.0f} KB, {time.time() - t1:.1f}s]', kb)

    jobs = int(os.environ.get('HRDEM_JOBS') or 4)
    done = n = 0; bytes_out = 0; t0 = time.time()
    with cf.ThreadPoolExecutor(jobs) as ex:
        for name, kind, info in ex.map(one, todo):
            if kind == 'done':
                done += 1
            elif kind == 'skip':
                print(f'  {name}: {info}', flush=True)
            else:
                msg, kb = info; bytes_out += kb * 1024; n += 1
                print(f'  {name}: {msg}', flush=True)
    print(f'rasters in {OUT}: {n} read, {done} already there, {bytes_out / 1e6:.0f} MB written '
          f'in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    # Reading a window out of a 500,000 px COG over HTTP is all GDAL /vsicurl, and it wants
    # telling: do not list the bucket, keep the header and tile-offset reads cached, and retry
    # a dropped range itself before the loop above has to.
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',
                      CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',
                      GDAL_HTTP_MAX_RETRY=5, GDAL_HTTP_RETRY_DELAY=1,
                      GDAL_HTTP_MULTIPLEX='YES', GDAL_HTTP_VERSION='2',
                      VSI_CACHE=True, VSI_CACHE_SIZE=33554432, GDAL_CACHEMAX=512):
        main()
