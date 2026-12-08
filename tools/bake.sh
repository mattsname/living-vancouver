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
# resume rather than restart, and judge "already here" by the full size: a download cut short
# leaves a non-empty file, and a truncated PBF fails much later with an unexplained EOF
get() {
  h=$(curl -fsSLI "$1")
  n=$(printf '%s\n' "$h" | awk 'tolower($1)=="content-length:"{v=$2} END{printf "%d", v}')
  [ -s "$2" ] && [ "$n" -gt 0 ] && [ "$(wc -c <"$2" | tr -d ' ')" = "$n" ] && return 0
  # Ask to continue only where the host offers byte ranges. The open data exports are built per
  # request and arrive with neither a length nor ranges, so "already here" can never be proven
  # and a second run would ask to carry on from the end of a file that is in fact whole, which
  # curl refuses outright. Fetch those afresh into a .part that is moved into place only once
  # complete, so an interrupted run leaves nothing behind that a later one mistakes for done.
  if [ -s "$2" ] && [ "$n" -gt 0 ] && printf '%s\n' "$h" | grep -qi '^accept-ranges: *bytes'; then
    curl -fL --retry 5 --retry-all-errors --retry-delay 2 -C - -o "$2" "$1"
  else
    curl -fL --retry 5 --retry-all-errors --retry-delay 2 -o "$2.part" "$1" && mv -f "$2.part" "$2"
  fi
}
OD=https://opendata.vancouver.ca/api/explore/v2.1/catalog/datasets
get https://download.geofabrik.de/north-america/canada/british-columbia/british-columbia-latest.osm.pbf "$G/osm/bc.osm.pbf"
get "$OD/local-area-boundary/exports/geojson" "$G/misc/hoods.geojson"
get "$OD/street-lighting-poles/exports/csv?delimiter=%2C" "$G/misc/streetlights.csv"
# 184,190 street trees, each with genus, species, measured height and trunk diameter
get "$OD/public-trees/exports/csv?delimiter=%2C" "$G/misc/trees.csv"
[ -s "$G/overture/water.parquet" ] || "$PY" tools/bake/fetch_overture.py "$G/overture"
"$PY" tools/bake/fetch_lidar.py "$G/lidar" "$AREA"   # LIDAR_SRC=~/Downloads if the host turns the script away
[ -s "$G/osm/layers.pkl" ] || "$PY" tools/bake/osm_extract.py "$G/osm/bc.osm.pbf" "$G/osm/layers.pkl"
[ -s "$G/ras/dtm10f.npy" ] || { "$PY" tools/bake/rasters.py "$G/lidar/ras" "$G/ras"; "$PY" tools/bake/fill_dtm.py "$G/ras"; }
"$PY" tools/bake/bake.py "$G" "$OUT" "$AREA"
"$PY" tools/bake/shore.py "$G" "$OUT"
# SkyTrain, SeaBus, West Coast Express and the bus network, from TransLink's static GTFS. No key
# for this one, unlike the realtime feed. Clipped to the area: shapes.json is read whole before
# the city draws, and a route out to Langley is mostly geometry nobody will see.
get https://gtfs-static.translink.ca/gtfs/google_transit.zip "$G/misc/gtfs.zip"
"$PY" tools/bake/shapes_gtfs.py "$G" "$G/misc/gtfs.zip" "$OUT" "$AREA" \
  || { echo "transit shapes failed; writing an empty set so the client still loads"; echo '{"rail":{},"bus":{}}' > "$OUT/shapes.json"; }
# The timetable for the things TransLink does not report live: SkyTrain, SeaBus, West Coast
# Express. Read by the translink-rail adapter, which has no other way to know where a train is.
"$PY" tools/bake/rail_schedule.py "$G/misc/gtfs.zip" "$ROOT/data/rail-schedule.json" || true
"$PY" tools/bake/codec.py "$OUT"
echo "City baked into $OUT"
