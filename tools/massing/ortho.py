"""Orthophoto patches, for reading the colour of a roof.

The ask was the 2022 orthophoto. The city publishes it as `orthophoto-imagery-2022`, 470 tiles,
and serves every one of them from webtransfer.vancouver.ca -- the same host as the LiDAR, behind
the same Cloudflare, answering a scripted GET with 403 (checked tonight on 2022ecw/B12.zip).
They are MrSID and ECW besides, neither of which rasterio can open without a GDAL built against
proprietary SDKs.

What is scriptable is the city's own ArcGIS server, which publishes its imagery basemaps as
tiled map services and answers without complaint:

  https://maps.vancouver.ca/server/rest/services/Basemap/april_2018/MapServer

April 2018, four years before the point cloud. For roof colour that is a fair trade: a roof is
resurfaced on a twenty to forty year cycle and the trial area's buildings were all standing in
2018. It is the wrong source for anything about change, which is why post-2022 construction is
flagged from building permits instead of from imagery.

Everything is cached under .work/ortho by bounding box, so a second run costs nothing, and
nothing is written into .geo.
"""
import hashlib
import os
import ssl
import urllib.parse
import urllib.request

import numpy as np

from frame import inv

# python.org builds on macOS carry no CA bundle and urllib then rejects every https host it is
# pointed at. tools/bake.sh exports SSL_CERT_FILE from certifi for the same reason; this is the
# in-process version, so the tool works whether or not it was launched through the bake script.
try:
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL = None

SERVICE = os.environ.get(
    'MASSING_ORTHO',
    'https://maps.vancouver.ca/server/rest/services/Basemap/april_2018/MapServer')
CACHE = os.environ.get('MASSING_ORTHO_CACHE', '.work/ortho')
MAX_PX = 2000          # the service refuses larger, and 0.25 m/px is already past what we use


def _mercator(lon, lat):
    """EPSG:4326 to EPSG:3857, which is what the service's bbox wants."""
    R = 6378137.0
    x = np.radians(lon) * R
    y = np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)) * R
    return x, y


GRID = 500.0           # m: patches are snapped to this, so neighbours share one fetch
_MEM = {}


def patch_for(bounds, res=0.5):
    """The patch covering a footprint, snapped to a GRID-metre square.

    Per-footprint patches were the first version and meant one HTTP request per building: fine
    for a block of six, 500 requests for a tile, all of them overlapping. Snapping to a grid
    means a tile costs four fetches and the cache actually hits.
    """
    x0, n0, x1, n1 = bounds
    gx = np.floor(x0 / GRID) * GRID
    gn = np.floor(n0 / GRID) * GRID
    # a footprint can straddle the grid line; widen to whichever squares it touches
    gx1 = (np.floor(x1 / GRID) + 1) * GRID
    gn1 = (np.floor(n1 / GRID) + 1) * GRID
    key = (gx, gn, gx1, gn1, res)
    if key not in _MEM:
        _MEM[key] = patch((gx, gn, gx1, gn1), res=res, pad=0.0)
    return _MEM[key]


def patch(bounds, res=0.4, pad=4.0):
    """An RGB array over a frame bounding box, plus the metres-per-pixel it came back at.

    Returns (rgb, x0, n1, mpp) with rgb indexed [row, col, 3], row 0 at the north edge.
    """
    x0, n0, x1, n1 = bounds
    x0, n0, x1, n1 = x0 - pad, n0 - pad, x1 + pad, n1 + pad
    w_px = int(np.clip(round((x1 - x0) / res), 16, MAX_PX))
    h_px = int(np.clip(round((n1 - n0) / res), 16, MAX_PX))
    lon0, lat0 = inv(x0, n0)
    lon1, lat1 = inv(x1, n1)
    mx0, my0 = _mercator(float(lon0), float(lat0))
    mx1, my1 = _mercator(float(lon1), float(lat1))
    q = urllib.parse.urlencode(dict(
        bbox=f'{mx0},{my0},{mx1},{my1}', bboxSR=3857, imageSR=3857,
        size=f'{w_px},{h_px}', format='png24', transparent='false', f='image'))
    url = f'{SERVICE}/export?{q}'
    key = hashlib.sha1(url.encode()).hexdigest()[:16]
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f'{key}.png')
    if not os.path.exists(path):
        with urllib.request.urlopen(url, timeout=120, context=_SSL) as r:
            blob = r.read()
        # an ArcGIS error comes back as JSON with a 200, so check before caching it as an image
        if blob[:8] != b'\x89PNG\r\n\x1a\n':
            raise RuntimeError(f'{SERVICE} did not return a PNG: {blob[:200]!r}')
        with open(path + '.part', 'wb') as f:
            f.write(blob)
        os.replace(path + '.part', path)
    from PIL import Image
    with Image.open(path) as im:
        rgb = np.asarray(im.convert('RGB'))
    return rgb, x0, n1, (x1 - x0) / w_px


def sample(rgb, x0, n1, mpp, pts):
    """Colours at frame points, as an (n, 3) uint8 array."""
    c = np.clip(((pts[:, 0] - x0) / mpp).astype(int), 0, rgb.shape[1] - 1)
    r = np.clip(((n1 - pts[:, 1]) / mpp).astype(int), 0, rgb.shape[0] - 1)
    return rgb[r, c]


def roof_colour(bounds, poly, n=400, seed=0):
    """A representative roof colour for one polygon, as (r, g, b) 0-255, or None.

    The median of points scattered inside the polygon, not the mean: a roof carries plant, vents
    and the odd skylight, and a median ignores them where a mean is dragged about by them. The
    polygon is eroded first so the sample never straddles the parapet into the street.
    """
    import shapely
    p = shapely.buffer(poly, -1.5)
    if p.is_empty:
        p = poly
    x0b, n0b, x1b, n1b = p.bounds
    rng = np.random.default_rng(seed)
    pts = np.column_stack([rng.uniform(x0b, x1b, n * 4), rng.uniform(n0b, n1b, n * 4)])
    keep = shapely.contains_xy(p, pts[:, 0], pts[:, 1])
    pts = pts[keep][:n]
    if len(pts) < 8:
        pts = np.asarray(shapely.get_coordinates(shapely.centroid(p)))
        if not len(pts):
            return None
    rgb, ox, on, mpp = patch_for(bounds)
    c = sample(rgb, ox, on, mpp, pts)
    return tuple(int(v) for v in np.median(c, axis=0))
