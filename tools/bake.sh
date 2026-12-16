#!/bin/sh
# Rebuild the city from public sources. Needs: uv (or python3.12 + pip), curl, ~6 GB disk, ~10 GB RAM.
# AREA picks how much to bake: phase1 (downtown and Stanley Park), city, port, or all.
# `port` is the city plus the three arms the port works -- Burrard Inlet east of the Second
# Narrows, Roberts Bank and Delta, the Fraser out to South Surrey -- and wants ~12 GB disk and
# a couple of hours. See AREA_BOXES in tools/bake/geo.py.
set -e
cd "$(dirname "$0")/.."; ROOT=$(pwd); G=$ROOT/.geo; OUT=$ROOT/web/public/city
AREA=${AREA:-phase1}
mkdir -p "$G/osm" "$G/overture" "$G/lidar" "$G/hrdem" "$G/ras" "$G/misc" "$OUT" "$ROOT/data"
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
  # Everything lands in a .part and is moved into place only once whole, so an interrupted run
  # leaves nothing a later one mistakes for done, and the file already here is never appended
  # to. That last part matters: resuming into the finished file assumes the thing at the other
  # end is still the thing we have part of. For a "-latest" URL it is not -- Geofabrik rebuilds
  # the BC extract daily, so a length mismatch means "a different file", not "more of ours",
  # and -C - against it splices the head of one extract onto the tail of another. That produces
  # a PBF which opens, reads its header, and dies 1.2 GB in.
  #
  # Resume is still worth having for a 1.25 GB download, so it is allowed against our own .part
  # -- but only when the .part is shorter than what the server is offering now. A .part at or
  # past that length is from some older, longer object and has to go.
  if [ -s "$2.part" ] && [ "$n" -gt 0 ] && [ "$(wc -c <"$2.part" | tr -d ' ')" -ge "$n" ]; then
    rm -f "$2.part"
  fi
  if [ -s "$2.part" ] && [ "$n" -gt 0 ] && printf '%s\n' "$h" | grep -qi '^accept-ranges: *bytes'; then
    curl -fL --retry 5 --retry-all-errors --retry-delay 2 -C - -o "$2.part" "$1" && mv -f "$2.part" "$2"
  else
    curl -fL --retry 5 --retry-all-errors --retry-delay 2 -o "$2.part" "$1" && mv -f "$2.part" "$2"
  fi
}
OD=https://opendata.vancouver.ca/api/explore/v2.1/catalog/datasets
# Only fetch the 1.25 GB PBF when the extract has to run again. Any whole, recent extract does;
# the newest one is not required, and Geofabrik publishes a new one daily.
if ! "$PY" tools/bake/osm_extract.py "$G/osm/bc.osm.pbf" "$G/osm/layers.pkl" --check >/dev/null 2>&1; then
  get https://download.geofabrik.de/north-america/canada/british-columbia/british-columbia-latest.osm.pbf "$G/osm/bc.osm.pbf"
fi
get "$OD/local-area-boundary/exports/geojson" "$G/misc/hoods.geojson"
get "$OD/street-lighting-poles/exports/csv?delimiter=%2C" "$G/misc/streetlights.csv"
# 184,190 street trees, each with genus, species, measured height and trunk diameter
get "$OD/public-trees/exports/csv?delimiter=%2C" "$G/misc/trees.csv"
# Overture and the OSM extract are both clipped to the frame, so they are only valid for the
# frame that built them. Both check their own stamp and return in a second when it still fits;
# "the file exists" would have let a city-sized cache through a port-sized bake in silence.
"$PY" tools/bake/fetch_overture.py "$G/overture"
"$PY" tools/bake/fetch_lidar.py "$G/lidar" "$AREA"   # LIDAR_SRC=~/Downloads if the host turns the script away
# Everything the city's own point cloud does not reach, as finished HRDEM surfaces. Skips the
# frame tiles fetch_lidar.py has already rendered, so the city keeps its denser classified data.
HRDEM_COV="$G/lidar/ras" "$PY" tools/bake/fetch_hrdem.py "$G/hrdem" "$AREA"
"$PY" tools/bake/osm_extract.py "$G/osm/bc.osm.pbf" "$G/osm/layers.pkl"
# Sources highest priority first: the city's 2022 LiDAR, then HRDEM for the rest of the port.
# Both steps decide for themselves whether the cache is current -- the frame's extent sets
# these arrays' shape, so "the file exists" is not the same question as "the file still fits".
"$PY" tools/bake/rasters.py "$G/lidar/ras" "$G/hrdem" "$G/ras"
"$PY" tools/bake/fill_dtm.py "$G/ras"
# Which tall things in the LiDAR surface are plants. Only a gate, nothing renders from it, but
# without it the port's unmapped industry cannot be told from Delta's windbreaks and so none of
# it gets built -- see STRUCT_* in bake.py.
"$PY" tools/bake/fetch_landcover.py "$G/misc" "$G/ras"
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
# Everything below writes into data/, not into the city, and is read by the server rather than
# the browser. None of it is on the client's critical path, so each is allowed to fail without
# taking the city with it -- the features that read these files check for them and go quiet.
#
# Every shape in the feed, keyed by shape_id, so a selected bus can be shown the line it is
# actually working rather than its route's representative one. Needs $OUT for the height grid,
# so it runs after bake.py.
"$PY" tools/bake/trip_shapes.py "$G" "$G/misc/gtfs.zip" "$OUT" "$ROOT/data" "$AREA" || true
# stop_times.txt packed into parallel Int32 columns for the journey planner: 92 MB of text as a
# few MB the server loads into typed arrays with no parsing.
"$PY" tools/bake/timetable.py "$G/misc/gtfs.zip" "$ROOT/data" || true
# BC Ferries route geometry and departure times for Horseshoe Bay and Tsawwassen. A separate
# feed, and a separate licence question -- read registry/sea.json:bc-ferries-gtfs before
# changing this. Taken once per bake, never polled, always labelled scheduled.
"$PY" tools/bake/bc_ferries.py http://data.trilliumtransit.com/gtfs/bcferries-bc-ca/bcferries-bc-ca.zip "$ROOT/data" "$AREA" || true
"$PY" tools/bake/codec.py "$OUT"
echo "City baked into $OUT"
