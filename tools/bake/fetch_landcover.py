"""Metro Vancouver Land Cover 2020 -> a vegetation mask over the frame.

  fetch_landcover.py .geo/misc .geo/ras

Writes veg5.npy: uint8, 5 m, 1 where the land cover says the tall thing standing here is a
plant. Nothing renders from this file; it only decides what the LiDAR surface is allowed to be
read as a structure.

The port needs it because the two problems cancel. Outside the City of Vancouver there is no
classified point cloud, so height-above-ground cannot tell a gantry crane from a cottonwood --
and Deltaport and Westshore have no building footprint in Overture or OSM, so the only record
that anything stands there at all is that same height raster. Measured over the HRDEM surface:

  Westshore            0.0% of its tall cells are vegetation
  Deltaport            0.4%
  Annacis Island      10.9%
  Tilbury             11.7%
  Fraser Surrey Docks 53.9%   <- mixed, which is why the mask is applied per cell
  Delta farmland      67.2%
  Port Moody          92.0%

So this is a negative filter, not a positive one. Asking it "is this a building?" does not work
-- it calls the reclaimed land under both terminals Water, 73% of their tall cells -- but asking
"is this a tree?" works well, and that is the only question being asked.

5 m because the source is 5 m; the classes come from a random forest over PlanetScope imagery
of August 2020 and LiDAR of 2016-2020, so it is a few years older than the HRDEM it gates and
will not know about anything built since.

Open Government Licence - Metro Vancouver.
"""
import sys, os, io, zipfile, urllib.request, numpy as np, rasterio
from rasterio.warp import reproject, Resampling
from rasterio.transform import Affine
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import GX0, GN0, TX1, TY1, TILE, M_LON, M_LAT, inv

ITEM = '6ac28c93c17e4101b17fb67cedab8e82'      # "Land Cover Classification 2020 (tif)"
URL = f'https://www.arcgis.com/sharing/rest/content/items/{ITEM}/data'
MISC, RAS = sys.argv[1], sys.argv[2]
RES = 5
# 6 conifer, 7 deciduous, 8 shrub, 15 conifer over paved, 16 deciduous over paved. Not 11,
# non-photosynthetic vegetation: that is dead grass, cutblock slash and log booms, and a log
# boom is a thing floating in the water rather than a thing growing out of the ground.
VEG = (6, 7, 8, 15, 16)


def grid():
    x_end, n_end = (TX1 + 1) * TILE, (TY1 + 1) * TILE
    w, h = int((x_end - GX0) / RES), int((n_end - GN0) / RES)
    lon0, lat1 = inv(GX0, n_end)
    return w, h, Affine(RES / M_LON, 0, float(lon0), 0, -RES / M_LAT, float(lat1))


def source():
    """The GeoTIFF, from the cached zip or freshly downloaded (23 MB)."""
    z = f'{MISC}/lcc2020.zip'
    if not os.path.exists(z) or os.path.getsize(z) < 1 << 20:
        os.makedirs(MISC, exist_ok=True)
        print(f'fetching {URL}', flush=True)
        with urllib.request.urlopen(URL, timeout=300) as r, open(z + '.part', 'wb') as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b)
        os.replace(z + '.part', z)
    with zipfile.ZipFile(z) as zf:
        inner = [n for n in zf.namelist() if n.lower().endswith('.tif')]
        if not inner:
            raise SystemExit(f'{z} holds no .tif: {zf.namelist()[:6]}')
        out = f'{MISC}/LCC2020.tif'
        if not os.path.exists(out) or os.path.getsize(out) < 1 << 20:
            with zf.open(inner[0]) as src, open(out + '.part', 'wb') as dst:
                while True:
                    b = src.read(1 << 20)
                    if not b: break
                    dst.write(b)
            os.replace(out + '.part', out)
        return out


def main():
    w, h, T = grid()
    p = f'{RAS}/veg5.npy'
    if os.path.exists(p):
        try:
            if np.load(p, mmap_mode='r').shape == (h, w):
                print(f'{p} is current for this frame'); return
        except Exception:
            pass
        print(f'{p} does not fit this frame; rebuilding', flush=True)
    tif = source()
    with rasterio.open(tif) as r:
        print(f'  source {r.width}x{r.height} @ {r.res[0]:.2f} m {r.crs}', flush=True)
        cls = np.zeros((h, w), 'u1')
        reproject(rasterio.band(r, 1), cls, src_nodata=0, dst_transform=T,
                  dst_crs='EPSG:4326', dst_nodata=0, resampling=Resampling.nearest,
                  num_threads=4)
    veg = np.isin(cls, VEG).astype('u1')
    np.save(p, veg)
    seen = cls > 0
    print(f'  veg5.npy {w}x{h} @ {RES} m -> {veg.mean() * 100:.1f}% vegetation, '
          f'{seen.mean() * 100:.1f}% of the frame classified', flush=True)


if __name__ == '__main__':
    main()
