"""Which buildings in a registry have a usable photograph on Wikimedia Commons. List only.

Adapted from ~/Downloads/"Python Script for Blender"/download_references.py, which builds a
reference archive for 32 named landmarks somebody chose by hand. Three things change:

  the input      a registry.csv from build.py, not a hard-coded list. Any area, any number of
                 buildings, named or not.
  the search     name and address, plus a geosearch around the footprint's own centre. The
                 landmark script could lean on names because every one of its 32 subjects has a
                 famous one; a registry row is as likely to be "1177 West Hastings Street".
                 Commons geosearch finds what is geotagged there whatever it is called.
  the output     a list, and nothing else. No downloads, no archive, no zip. Deciding which
                 buildings are worth modelling by hand is the question; fetching 12 JPEGs each
                 for 278 of them is not the way to answer it.

The licence and resolution filters are the original's, because they are the right ones: a free
licence, a real photograph rather than a map or a diagram, and a long edge big enough to read
a facade off.

  photos.py .work/tile00/registry.csv --contact you@example.com
  photos.py .work/out/registry.csv --contact you@example.com --min-area 400 --limit 40

Needs a contact address in the User-Agent: that is Wikimedia's condition for using the API, and
they will rate-limit or block a client that does not give one.
"""
import argparse
import csv
import html
import os
import re
import sys
import time
from collections import defaultdict
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    sys.exit('needs requests:  .geo/venv/bin/pip install requests')

API = 'https://commons.wikimedia.org/w/api.php'
GOOD_EXT = ('.jpg', '.jpeg', '.png', '.tif', '.tiff')
# the original's reject list: these are maps, plans, logos and signs, not photographs
BAD_TITLE = re.compile(r'\b(map|plan|logo|icon|diagram|chart|coat of arms|flag|sign|seal)\b', re.I)
MIN_EDGE = 900             # below this is thumbnail-grade and shows nothing about a facade
GOOD_EDGE = 1600           # at or above this is worth modelling from
HOST_DELAY = {'commons.wikimedia.org': 1.0}
DEFAULT_DELAY = 1.5
GEO_RADIUS = 50            # m around the footprint centre

IIPROPS = dict(prop='imageinfo', iiprop='url|size|mime|timestamp|extmetadata',
               iiextmetadatafilter='Artist|DateTimeOriginal|LicenseShortName|ImageDescription',
               iiurlwidth='2000')


class Http:
    """Rate-limited, retrying HTTP, as in the original."""

    def __init__(self, contact):
        self.s = requests.Session()
        self.s.headers['User-Agent'] = (
            f'LivingVancouverMassing/1.0 ({contact}) python-requests')
        self.last = defaultdict(float)

    def api(self, params, tries=4):
        h = urlparse(API).netloc
        err = None
        for i in range(tries):
            dt = time.time() - self.last[h]
            if dt < HOST_DELAY.get(h, DEFAULT_DELAY):
                time.sleep(HOST_DELAY.get(h, DEFAULT_DELAY) - dt)
            self.last[h] = time.time()
            try:
                r = self.s.get(API, params=dict(params, format='json', formatversion='2'),
                               timeout=(10, 60))
                if r.status_code in (429, 500, 502, 503, 504):
                    time.sleep(min(60, 4 * 2 ** i))
                    err = f'HTTP {r.status_code}'
                    continue
                r.raise_for_status()
                return r.json()
            except requests.RequestException as e:
                err = str(e)
                time.sleep(2 * 2 ** i)
        raise RuntimeError(f'gave up: {err}')


def _strip(s):
    return html.unescape(re.sub(r'<[^>]+>', '', s or '')).strip()


def parse_pages(data, origin):
    """Free-licensed photographs out of an API response. The original's filter, verbatim in
    effect: a licence that reads as free, an image extension, and not a map or a logo."""
    out = []
    for p in (data.get('query') or {}).get('pages') or []:
        ii = (p.get('imageinfo') or [None])[0]
        if not ii:
            continue
        title = p.get('title', '')
        if not title.lower().endswith(GOOD_EXT) or BAD_TITLE.search(title):
            continue
        md = ii.get('extmetadata') or {}

        def g(k):
            return _strip((md.get(k) or {}).get('value', ''))
        lic = g('LicenseShortName')
        if not lic or not re.search(r'cc|public domain|pd|free|gfdl|attribution', lic, re.I):
            continue
        w, h = ii.get('width', 0), ii.get('height', 0)
        if max(w, h) < MIN_EDGE:
            continue
        out.append(dict(
            title=title, page=ii.get('descriptionurl') or
            'https://commons.wikimedia.org/wiki/' + title.replace(' ', '_'),
            w=w, h=h, licence=lic, origin=origin,
            artist=g('Artist'), date=g('DateTimeOriginal') or (ii.get('timestamp', '')[:10]),
            desc=g('ImageDescription')))
    return out


def candidates(http, name, address, lon, lat):
    """Everything Commons offers for one building, deduplicated by file title."""
    got = {}
    # Geotagged first. This is the part the landmark script had no need of and the registry
    # cannot do without: it answers "what photographs were taken here", which works for a
    # building whose name nobody outside its strata council knows.
    try:
        d = http.api(dict(action='query', generator='geosearch',
                          ggscoord=f'{lat}|{lon}', ggsradius=str(GEO_RADIUS),
                          ggsnamespace='6', ggslimit='50', **IIPROPS))
        for c in parse_pages(d, 'geosearch'):
            got.setdefault(c['title'], c)
    except Exception as e:
        print(f'    geosearch failed: {e}', file=sys.stderr)
    for q, tag in [(name, 'name'), (f'{address} Vancouver' if address else '', 'address')]:
        if not q.strip():
            continue
        try:
            d = http.api(dict(action='query', generator='search', gsrnamespace='6',
                              gsrsearch=f'{q} Vancouver', gsrlimit='30', **IIPROPS))
            for c in parse_pages(d, tag):
                got.setdefault(c['title'], c)
        except Exception as e:
            print(f'    search {q!r} failed: {e}', file=sys.stderr)
    # A named hit is only kept if the name actually appears somewhere in it; a geotagged hit is
    # kept on its coordinates alone, which is the stronger evidence of the two.
    out = []
    key = re.escape(name.strip()) if name.strip() else None
    for c in got.values():
        if c['origin'] == 'geosearch' or not key:
            out.append(c)
        elif re.search(key, c['title'] + ' ' + c['desc'], re.I):
            out.append(c)
    return sorted(out, key=lambda c: (0 if c['origin'] == 'geosearch' else 1,
                                      -min(max(c['w'], c['h']), 6000)))


def verdict(cands):
    """Whether this building has enough to model from, in one word.

    A geotagged photograph taken within 50 m of a downtown footprint is evidence that something
    was photographed here, not that this building was. The first version counted those the same
    as a named match and called all six buildings in the trial block "good", including a 143 m2
    unnamed one -- it was being handed the block's photographs, several of which are of the
    cathedral across the lot line. So a named match is what earns 'good'; the geotagged ones
    are still listed, and reported as what they are.
    """
    big = [c for c in cands if max(c['w'], c['h']) >= GOOD_EDGE]
    named = [c for c in big if c['origin'] != 'geosearch']
    if len(named) >= 3:
        return 'good'
    if named:
        return 'thin'
    if big:
        return 'nearby only'
    if cands:
        return 'low-resolution only'
    return 'none'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('registry')
    ap.add_argument('--contact', required=True, help='an email address, for the User-Agent')
    ap.add_argument('--out', default=None, help='default: photo-candidates.csv beside the registry')
    ap.add_argument('--min-area', type=float, default=0.0, help='skip footprints under this')
    ap.add_argument('--limit', type=int, default=0, help='stop after this many buildings')
    ap.add_argument('--max-per', type=int, default=8, help='candidates to list per building')
    args = ap.parse_args()

    rows = [r for r in csv.DictReader(open(args.registry))
            if float(r['area_m2'] or 0) >= args.min_area]
    rows.sort(key=lambda r: -float(r['area_m2'] or 0))
    if args.limit:
        rows = rows[:args.limit]
    out = args.out or os.path.join(os.path.dirname(args.registry) or '.',
                                   'photo-candidates.csv')
    http = Http(args.contact)

    print(f'{len(rows)} buildings, listing up to {args.max_per} candidates each', flush=True)
    summary = defaultdict(int)
    with open(out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['building_id', 'name', 'address', 'area_m2', 'verdict', 'n_candidates',
                    'file', 'page', 'width', 'height', 'licence', 'photographer', 'date',
                    'found_by'])
        for r in rows:
            lon, lat = float(r['lon']), float(r['lat'])
            cs = candidates(http, r['name'], r['address'], lon, lat)
            v = verdict(cs)
            summary[v] += 1
            print(f'  {(r["name"] or r["address"] or r["id"][:8])[:38]:40s} '
                  f'{len(cs):3d} candidates  {v}', flush=True)
            if not cs:
                w.writerow([r['id'], r['name'], r['address'], r['area_m2'], v, 0,
                            '', '', '', '', '', '', '', ''])
                continue
            for c in cs[:args.max_per]:
                w.writerow([r['id'], r['name'], r['address'], r['area_m2'], v, len(cs),
                            c['title'], c['page'], c['w'], c['h'], c['licence'],
                            c['artist'], c['date'], c['origin']])
    print(f'\n{out}')
    for k in ('good', 'thin', 'nearby only', 'low-resolution only', 'none'):
        print(f'  {summary[k]:4d}  {k}')


if __name__ == '__main__':
    main()
