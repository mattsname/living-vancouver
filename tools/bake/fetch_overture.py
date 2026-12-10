"""Clip the newest Overture release (buildings, water) to the frame.

The bounding box comes from geo.py, not from a literal here. It used to be written out by hand,
which meant widening the frame to the port silently left the buildings behind: the cache still
held 248,391 footprints stopping at -122.98, so every tile in Delta, Richmond, Surrey and New
Westminster would have baked as bare ground with no buildings on it and nothing to say so.

Each output records the frame it was clipped to, and `stale()` compares that against the frame
now. bake.sh calls this every run and it returns in a second when the cache still fits.
"""
import sys, os, re, json, urllib.request, duckdb
sys.path.insert(0, __file__.rsplit('/', 1)[0])
from geo import S, W, N, E

out = sys.argv[1]
PAD = 0.01                                    # same margin osm_extract.py uses
BOX = dict(south=S - PAD, west=W - PAD, north=N + PAD, east=E + PAD)
STAMP = f'{out}/frame.json'
WANT = ('building.parquet', 'water.parquet')


def stale():
    if not all(os.path.exists(f'{out}/{f}') and os.path.getsize(f'{out}/{f}') > 0 for f in WANT):
        return 'missing'
    try:
        was = json.load(open(STAMP))
    except Exception:
        return 'no frame recorded'
    if any(abs(was.get(k, 1e9) - v) > 1e-9 for k, v in BOX.items()):
        return (f'clipped to {was.get("south")},{was.get("west")},{was.get("north")},{was.get("east")} '
                f'but the frame is now {S},{W},{N},{E}')
    return None


def main():
    why = stale()
    if not why:
        print(f'overture in {out} already covers this frame'); return
    print(f'fetching: {why}', flush=True)
    x = urllib.request.urlopen('https://overturemaps-us-west-2.s3.amazonaws.com/'
                               '?list-type=2&prefix=release/&delimiter=/', timeout=60).read().decode()
    rel = sorted(re.findall(r'<Prefix>release/([0-9][^/]+)/</Prefix>', x))[-1]
    print('release', rel, flush=True)
    c = duckdb.connect()
    c.execute("install spatial;load spatial;install httpfs;load httpfs;set s3_region='us-west-2'")
    bb = (f'bbox.xmin<{BOX["east"]} and bbox.xmax>{BOX["west"]} '
          f'and bbox.ymin<{BOX["north"]} and bbox.ymax>{BOX["south"]}')
    p = f's3://overturemaps-us-west-2/release/{rel}'
    # .part then rename, so an interrupted fetch cannot leave a clipped-short cache that the
    # next run reads as complete -- the stamp is only written once both files are in place
    c.execute(f"copy (select id,height,num_floors,min_height,roof_shape,roof_height,"
              f"ST_AsWKB(geometry) wkb,names.primary as name,subtype,class,has_parts,"
              f"sources[1].dataset as ds from read_parquet('{p}/theme=buildings/type=building/*') "
              f"where {bb}) to '{out}/building.parquet.part' (format parquet)")
    c.execute(f"copy (select id,subtype,class,names.primary as name,is_salt,ST_AsWKB(geometry) wkb "
              f"from read_parquet('{p}/theme=base/type=water/*') where {bb} "
              f"and ST_GeometryType(geometry) in ('POLYGON','MULTIPOLYGON')) "
              f"to '{out}/water.parquet.part' (format parquet)")
    for f in WANT:
        os.replace(f'{out}/{f}.part', f'{out}/{f}')
    json.dump({**BOX, 'release': rel}, open(STAMP, 'w'))
    for f in WANT:
        n = c.execute(f"select count(*) from '{out}/{f}'").fetchone()[0]
        print(f'  {f}: {n:,} rows, {os.path.getsize(f"{out}/{f}") / 1e6:.0f} MB', flush=True)


if __name__ == '__main__':
    main()
