"""Download City of Vancouver LiDAR 2022 tiles and render them into rasters.

Replaces fetch_hag.py (USGS 3DEP via Planetary Computer). The city publishes 181 classified
1 km tiles as zipped LAS, 16 MB to 2.7 GB each. A tile is ~1.5 GB of points unzipped and we
only want three small rasters out of it, so each one is downloaded, rendered and thrown away
before the next starts. The rasters in lidar/ras are the cache; re-running costs nothing.

  fetch_lidar.py .geo/lidar phase1            every tile the area touches
  fetch_lidar.py .geo/lidar phase1 490000_5459000 ...   only these

  LIDAR_KEEP=1   keep the unzipped LAS (one tile is ~1.5 GB)
  LIDAR_MAX=n    stop after n tiles

Open Government Licence - Vancouver.
"""
import sys, os, json, time, zipfile, urllib.request, urllib.parse, shutil
import shapely
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import AREAS
import lidar_rasters

API = 'https://opendata.vancouver.ca/api/explore/v2.1/catalog/datasets/lidar-2022/records'
OUT = sys.argv[1]
AREA = sys.argv[2] if len(sys.argv) > 2 else 'all'
ONLY = set(sys.argv[3:])
RAS = f'{OUT}/ras'
os.makedirs(RAS, exist_ok=True)


def catalogue():
    out = []
    while True:
        q = urllib.parse.urlencode(dict(limit=100, offset=len(out), select='name,lidar_url,geom'))
        with urllib.request.urlopen(f'{API}?{q}', timeout=120) as r:
            page = json.load(r)
        out += page['results']
        if len(out) >= page['total_count'] or not page['results']:
            return out


def wanted():
    s, w, n, e = AREAS[AREA if AREA in AREAS else 'all']
    # a tile is in if its published footprint meets the area, with a tile of slack so the
    # rasters cover every cell the bake reads, including bilinear lookups at the edges
    box = shapely.box(w, s, e, n).buffer(0.013)
    out = []
    for r in catalogue():
        if ONLY and r['name'] not in ONLY:
            continue
        g = shapely.geometry.shape(r['geom']['geometry'])
        if ONLY or g.intersects(box):
            out.append((r['name'], r['lidar_url']))
    return sorted(out)


def fetch(url, path):
    with urllib.request.urlopen(url, timeout=1800) as r, open(path, 'wb') as f:
        shutil.copyfileobj(r, f, 1 << 20)
    return os.path.getsize(path)


def main():
    tiles = wanted()
    cap = int(os.environ.get('LIDAR_MAX') or 0)
    if cap:
        tiles = tiles[:cap]
    print(f'{AREA}: {len(tiles)} LiDAR tiles', flush=True)
    done = n = 0
    for name, url in tiles:
        if os.path.exists(f'{RAS}/{name}_hag.tif') and os.path.exists(f'{RAS}/{name}_chm.tif'):
            done += 1
            continue
        n += 1
        zp, las = f'{OUT}/{name}.zip', None
        t0 = time.time()
        try:
            mb = fetch(url, zp) / 1e6 if not os.path.exists(zp) else os.path.getsize(zp) / 1e6
            with zipfile.ZipFile(zp) as z:
                src = [m for m in z.namelist() if m.lower().endswith(('.las', '.laz'))]
                if not src:
                    print(f'  {name}: no LAS in the zip, skipped', flush=True)
                    continue
                las = z.extract(src[0], OUT)
            got = time.time() - t0
            r = lidar_rasters.rasterize(las, RAS)
            print(f'  {name}: {mb:7.0f} MB zip, {r["points"]:>11,} pts, ground {r["ground"]:.0%} '
                  f'surface {r["surface"]:.0%} canopy {r["canopy"]:.0%} tallest {r["zmax"]:5.1f} m '
                  f'[{got:.0f}s down, {r["secs"]:.0f}s render]', flush=True)
        finally:
            if las and os.path.exists(las) and not os.environ.get('LIDAR_KEEP'):
                os.remove(las)
            if os.path.exists(zp) and not os.environ.get('LIDAR_KEEP'):
                os.remove(zp)
    print(f'rasters in {RAS}: {n} rendered, {done} already there', flush=True)


if __name__ == '__main__':
    main()
