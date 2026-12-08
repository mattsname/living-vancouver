#!/bin/sh
# Publish the baked city as a GitHub release asset:
#
#   GITHUB_TOKEN=github_pat_... sh tools/publish-city.sh
#
# The browser uploader on the release page has two drop zones and the obvious one belongs to
# the markdown editor, which caps at 25 MB. This goes through the API, where an asset may be
# 2 GB. Needs a token with Contents: read and write, which is the same one that pushes.
#
# The tag is 'city' and it is reused: get-city.sh builds its URL from deploy/city.env, so the
# release only ever has to hold whichever city that file currently pins.
set -e
cd "$(dirname "$0")/.."
. deploy/city.env
REPO=${REPO:-mattsname/living-vancouver}
TAG=${TAG:-city}
TARGET=${TARGET:-vancouver-phase1}
F=release/$CITY_FILE
[ -n "$GITHUB_TOKEN" ] || { echo "set GITHUB_TOKEN first: GITHUB_TOKEN=... sh tools/publish-city.sh"; exit 1; }
[ -s "$F" ] || { echo "no $F; run tools/pack-city.sh"; exit 1; }
A="Authorization: Bearer $GITHUB_TOKEN"

echo "looking for a '$TAG' release on $REPO"
ID=$(curl -fsS -H "$A" "https://api.github.com/repos/$REPO/releases/tags/$TAG" 2>/dev/null | sed -n 's/^  "id": \([0-9]*\),/\1/p' | head -1 || true)
if [ -z "$ID" ]; then
  echo "creating it"
  ID=$(curl -fsS -X POST -H "$A" "https://api.github.com/repos/$REPO/releases" \
    -d "{\"tag_name\":\"$TAG\",\"target_commitish\":\"$TARGET\",\"name\":\"Baked city\",\"body\":\"The baked city for tools/get-city.sh. Pinned in deploy/city.env.\"}" \
    | sed -n 's/^  "id": \([0-9]*\),/\1/p' | head -1)
  [ -n "$ID" ] || { echo "could not create the release"; exit 1; }
fi
echo "release id $ID"

# an asset of the same name already there would make the upload fail, so clear it first
OLD=$(curl -fsS -H "$A" "https://api.github.com/repos/$REPO/releases/$ID/assets" \
  | tr '{' '\n' | grep -F "\"name\": \"$CITY_FILE\"" -B5 | sed -n 's/^  *"id": \([0-9]*\),/\1/p' | head -1 || true)
[ -z "$OLD" ] || { echo "replacing the asset already there"; curl -fsS -X DELETE -H "$A" "https://api.github.com/repos/$REPO/releases/assets/$OLD"; }

echo "uploading $CITY_FILE ($(du -h "$F" | cut -f1))"
curl -f --progress-bar -X POST -H "$A" -H "Content-Type: application/gzip" \
  --data-binary @"$F" \
  "https://uploads.github.com/repos/$REPO/releases/$ID/assets?name=$CITY_FILE" > /dev/null
echo "done: https://github.com/$REPO/releases/download/$TAG/$CITY_FILE"
