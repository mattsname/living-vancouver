"""Download City of Vancouver LiDAR 2022 tiles and render them into rasters.

Replaces fetch_hag.py (USGS 3DEP via Planetary Computer). The city publishes 181 classified
1 km tiles as zipped LAS, 16 MB to 2.7 GB each. A tile is ~1.5 GB of points unzipped and we
only want three small rasters out of it, so each one is downloaded, rendered and thrown away
before the next starts. The rasters in lidar/ras are the cache; re-running costs nothing.

  fetch_lidar.py .geo/lidar phase1            every tile the area touches
  fetch_lidar.py .geo/lidar phase1 490000_5459000 ...   only these

  LIDAR_KEEP=1      keep the unzipped LAS (one tile is ~1.5 GB)
  LIDAR_MAX=n       stop after n tiles
  LIDAR_SRC=dir     take tiles already downloaded there instead of fetching them
  LIDAR_CONSUME=1   with LIDAR_SRC, delete each source zip once its rasters are written

The city's own host sits behind Cloudflare and refuses scripted downloads, so in practice the
zips arrive through a browser and LIDAR_SRC points at the download folder.

Open Government Licence - Vancouver.
"""
import sys, os, json, time, zipfile, urllib.request, urllib.parse, shutil
import shapely, laspy
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import area_boxes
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
    # a tile is in if its published footprint meets the area, with enough slack to cover
    # bilinear lookups at the edges. The grid is 1 km, so anything under ~600 m of margin
    # selects the same 38 tiles for phase1; past that each step costs whole tiles of download.
    #
    # The area's own shape, not its envelope: 'port' is three arms around the city, and the
    # rectangle around them reaches Langley, where the city has never flown a tile anyway.
    box = shapely.union_all([shapely.box(w, s, e, n) for s, w, n, e in area_boxes(AREA)]).buffer(0.004)
    out = []
    for r in catalogue():
        if ONLY and r['name'] not in ONLY:
            continue
        g = shapely.geometry.shape(r['geom']['geometry'])
        if ONLY or g.intersects(box):
            out.append((r['name'], r['lidar_url']))
    return sorted(out)


class Blocked(Exception):
    pass


def fetch(url, path):
    try:
        with urllib.request.urlopen(url, timeout=1800) as r, open(path, 'wb') as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Blocked(url) from e
        raise
    return os.path.getsize(path)


def whole(path):
    """A LAS left half-written by an interrupted run still carries a readable header, so it
    looks like a tile and then fails deep in the point loop. Judge it by the length its own
    header implies. A zip carries its own integrity check and a LAZ is compressed, so neither
    can be measured this way and both are taken at face value."""
    if not path.lower().endswith('.las'):
        return True
    try:
        with laspy.open(path) as f:
            h = f.header
            want = h.offset_to_point_data + h.point_count * h.point_format.size
    except Exception:
        return False   # too short or too mangled to even read a header
    return os.path.getsize(path) >= want


def local(name):
    """A tile already on disk: in the work directory, or wherever LIDAR_SRC points."""
    for d in (OUT, os.environ.get('LIDAR_SRC') or ''):
        for ext in ('.zip', '.las', '.laz'):
            p = os.path.join(os.path.expanduser(d), name + ext)
            if d and os.path.exists(p) and os.path.getsize(p) > 1 << 20 and whole(p):
                return p
    return None


def main():
    tiles = wanted()
    cap = int(os.environ.get('LIDAR_MAX') or 0)
    if cap:
        tiles = tiles[:cap]
    print(f'{AREA}: {len(tiles)} LiDAR tiles', flush=True)
    done = n = 0; missing = []
    for name, url in tiles:
        if os.path.exists(f'{RAS}/{name}_hag.tif') and os.path.exists(f'{RAS}/{name}_chm.tif'):
            done += 1
            continue
        src = local(name)
        if src is None and os.environ.get('LIDAR_SRC'):
            missing.append(name)
            continue
        n += 1
        zp, las, mine = src or f'{OUT}/{name}.zip', None, src is None
        t0 = time.time()
        try:
            try:
                mb = (fetch(url, zp) if mine else os.path.getsize(zp)) / 1e6
            except Blocked:
                raise SystemExit(
                    f'\n{url}\nwas refused: the city serves the LiDAR from behind Cloudflare, which turns away\n'
                    'scripted requests. The data is open, the host just will not hand it to a script.\n\n'
                    'Fetch the tiles in a browser instead, then point this at them:\n'
                    f'  LIDAR_SRC=~/Downloads sh tools/bake.sh\n\n'
                    f'{len(tiles) - done} still needed, starting with:\n  ' +
                    '\n  '.join(f'https://webtransfer.vancouver.ca/opendata/2022LiDAR/{t}.zip'
                                for t, _ in tiles[:6]) + ('\n  ...' if len(tiles) > 6 else ''))
            got = time.time() - t0
            if zp.lower().endswith('.zip'):
                with zipfile.ZipFile(zp) as z:
                    inner = [m for m in z.namelist() if m.lower().endswith(('.las', '.laz'))]
                    if not inner:
                        print(f'  {name}: no LAS inside the zip, skipped', flush=True)
                        continue
                    las = z.extract(inner[0], OUT)
            r = lidar_rasters.rasterize(las or zp, RAS)
            print(f'  {name}: {mb:7.0f} MB, {r["points"]:>11,} pts, ground {r["ground"]:.0%} '
                  f'surface {r["surface"]:.0%} canopy {r["canopy"]:.0%} tallest {r["zmax"]:5.1f} m '
                  f'[{got:.0f}s read, {r["secs"]:.0f}s render]', flush=True)
        finally:
            keep = os.environ.get('LIDAR_KEEP')
            if las and os.path.exists(las) and not keep:
                os.remove(las)
            # only ever delete a download of our own, or a source we were told to consume
            if os.path.exists(zp) and not keep and (mine or os.environ.get('LIDAR_CONSUME')):
                os.remove(zp)
    print(f'rasters in {RAS}: {n} rendered, {done} already there', flush=True)
    if missing:
        print(f'{len(missing)} not in LIDAR_SRC yet:\n  ' + '\n  '.join(missing), flush=True)


if __name__ == '__main__':
    main()
