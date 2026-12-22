#!/bin/sh
# Deploy or update from your machine:  deploy/push.sh user@server [tunnel|caddy|none]
# Sends the committed code, sends the city if the server lacks this version, builds, restarts, checks health.
set -e
cd "$(dirname "$0")/.."; H=$1; P=${2:-tunnel}; D=${DIR:-/opt/living-vancouver}; [ -n "$H" ] || { sed -n '2,3p' "$0"; exit 1; }
. deploy/city.env; PROFILE=$([ "$P" = none ] || echo "--profile $P")
[ -z "$(git status --porcelain)" ] || echo "note: uncommitted changes are not deployed"
git archive HEAD | ssh "$H" "mkdir -p $D && tar -xf - -C $D"
for f in .env .env.tunnel; do [ ! -f "$f" ] || scp -q "$f" "$H:$D/$f"; done; ssh "$H" "cd $D && chmod 600 .env .env.tunnel 2>/dev/null || true"
# The baked files the server reads out of data/: per-trip route geometry, the packed timetable,
# the ferry schedule, the rail schedule. They are build output, so they are gitignored, so
# `git archive` above does not carry them -- and without them a selected bus has no route to
# draw and the journey planner answers "no journey found" in two milliseconds because it has
# nothing to search. That is exactly how the first deploy of them went out.
#
# A named list, never a wildcard. data/ is also where living.db and transit-log.db accumulate on
# the server, and those are the record this deployment exists to collect. Copying ours over them
# would destroy months of history to save typing four filenames.
#
# events.db is the exception that proves the rule, and it is here deliberately. It is a *kept*
# recording -- the parade's 603 frames, re-shaped from the event capture -- authored on this
# machine, read-only on the server, and never written to at runtime. So sending ours over the
# server's is right, where doing the same to living.db would be vandalism. Without it the live
# site draws the crowd, which rides in web/static, over an empty street.
#
# They are staged on the host here and copied INTO the container further down, after it is up.
# compose.yaml mounts data/ as `data:/app/data` -- a Docker named volume, not a bind mount of
# this directory -- so a file placed beside the compose file is somewhere the app cannot see.
# The first version of this did exactly that and looked like it had worked.
ssh "$H" "mkdir -p $D/stage"
STAGED=''
for f in trip-shapes.json.gz timetable.bin.gz bc-ferries.json rail-schedule.json events.db corridors.json; do
  [ ! -f "data/$f" ] || { echo "sending data/$f"; rsync -q "data/$f" "$H:$D/stage/$f"; STAGED="$STAGED $f"; }
done
if ! ssh "$H" "cd $D && [ -f web/public/city/meta.json ] && grep -q '\"v\":\"$(echo "$CITY_FILE" | sed 's/.*-\([0-9a-f]*\)\.tar.*/\1/')\"' web/public/city/meta.json"; then
  echo "sending the city ($CITY_FILE)"; ssh "$H" "mkdir -p $D/release"; rsync -P "release/$CITY_FILE" "$H:$D/release/"; ssh "$H" "cd $D && sh tools/get-city.sh release/$CITY_FILE && rm -f release/$CITY_FILE"
fi
ssh "$H" "cd $D && docker compose $PROFILE up -d --build --remove-orphans && docker image prune -f >/dev/null"
# Into the volume, through the container, now that there is a container to copy into. Then a
# restart, because the server reads these once and keeps them: shapes.ts and timetable.ts both
# load on first use and cache the result, so a file that lands after the first request is a file
# nobody asks for again.
if [ -n "$STAGED" ]; then
  echo "installing$STAGED into the data volume"
  # The -wal and -shm beside a SQLite file belong to the bytes that were there a moment ago.
  # Replace the database and leave them, and the next open replays a journal from a different
  # file onto this one: "database disk image is malformed", on a file whose checksum matches the
  # good copy exactly. That happened to events.db on both ends of this deploy. Sidecars go with
  # the database they describe, and only for the files being replaced -- living.db's are the
  # live recording's and are never touched here.
  ssh "$H" "cd $D && for f in$STAGED; do docker compose cp stage/\$f app:/app/data/\$f; case \$f in *.db) docker compose exec -T app sh -c \"rm -f /app/data/\$f-wal /app/data/\$f-shm\" >/dev/null 2>&1 || true;; esac; done && rm -rf stage && docker compose restart app"
fi
echo "waiting for health"; ssh "$H" "cd $D && for i in \$(seq 1 24); do s=\$(docker inspect -f '{{.State.Health.Status}}' \$(docker compose ps -q app)); [ \"\$s\" = healthy ] && break; sleep 5; done; curl -fsS localhost:8787/api/health && echo"
