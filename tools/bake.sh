#!/bin/sh
# Rebuild the city from public sources. Needs: uv (or python3.12 + pip), curl, ~6 GB disk, ~10 GB RAM.
# AREA picks how much to bake: phase1 (downtown and Stanley Park) or all.
set -e
cd "$(dirname "$0")/.."; ROOT=$(pwd); G=$ROOT/.geo; OUT=$ROOT/web/public/city
AREA=${AREA:-phase1}
mkdir -p "$G/osm" "$G/overture" "$G/lidar" "$G/ras" "$G/misc" "$OUT" "$ROOT/data"
if [ ! -x "$G/venv/bin/python" ]; then
  if command -v uv >/dev/null 2>&1; then uv venv -q --python 3.12 "$G/venv"; uv pip install -q --python "$G/venv/bin/python" -r tools/bake/requirements.txt
  else python3.12 -m venv "$G/venv"; "$G/venv/bin/pip" install -q --only-binary=:all: -r tools/bake/requirements.txt; fi
fi
PY=$G/venv/bin/python
# python.org builds on macOS carry no CA bundle; urllib and requests both need one
SSL_CERT_FILE=$("$PY" -c 'import certifi;print(certifi.where())'); export SSL_CERT_FILE
get() { [ -s "$2" ] || curl -fsSL --retry 3 -o "$2" "$1"; }
OD=https://opendata.vancouver.ca/api/explore/v2.1/catalog/datasets
get https://download.geofabrik.de/north-america/canada/british-columbia/british-columbia-latest.osm.pbf "$G/osm/bc.osm.pbf"
get "$OD/local-area-boundary/exports/geojson" "$G/misc/hoods.geojson"
get "$OD/street-lighting-poles/exports/csv?delimiter=%2C" "$G/misc/streetlights.csv"
[ -s "$G/overture/water.parquet" ] || "$PY" tools/bake/fetch_overture.py "$G/overture"
"$PY" tools/bake/fetch_lidar.py "$G/lidar" "$AREA"
[ -s "$G/osm/layers.pkl" ] || "$PY" tools/bake/osm_extract.py "$G/osm/bc.osm.pbf" "$G/osm/layers.pkl"
[ -s "$G/ras/dtm10f.npy" ] || { "$PY" tools/bake/rasters.py "$G/lidar/ras" "$G/ras"; "$PY" tools/bake/fill_dtm.py "$G/ras"; }
"$PY" tools/bake/bake.py "$G" "$OUT" "$AREA"
"$PY" tools/bake/shore.py "$G" "$OUT"
# TransLink rail and bus shapes are Phase 2; the client needs the file to exist
[ -s "$OUT/shapes.json" ] || echo '{"rail":{},"bus":{}}' > "$OUT/shapes.json"
"$PY" tools/bake/codec.py "$OUT"
echo "City baked into $OUT"
