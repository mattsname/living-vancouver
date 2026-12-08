#!/bin/sh
# Package the baked city for a release or for copying to a server:  tools/pack-city.sh
#
# Gzipped, because GitHub's release uploader refuses a bare .tar; tar -xf reads either.
# The archive is reproducible where the tar supports it: same bytes from the same city, so a
# server already holding this version can be left alone. GNU tar does that with --sort and
# friends; BSD tar, which is what macOS ships, spells none of them the same way and is used
# plainly instead. The checksum is of whichever archive was actually written, so either works.
set -e
cd "$(dirname "$0")/.."
V=$(sed -n 's/.*"v":"\([0-9a-f]*\)".*/\1/p' web/public/city/meta.json); [ -n "$V" ] || { echo "no baked city; run npm run bake"; exit 1; }
mkdir -p release; F=living-vancouver-city-$V.tar.gz

TAR=$(command -v gtar || command -v gnutar || echo tar)
if "$TAR" --sort=name --version >/dev/null 2>&1; then
  "$TAR" --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -czf "release/$F" -C web/public city
else
  echo "note: $TAR has no --sort, so this archive is not byte-reproducible (brew install gnu-tar for that)"
  "$TAR" -czf "release/$F" -C web/public city
fi

if command -v sha256sum >/dev/null; then S=$(sha256sum "release/$F" | cut -d' ' -f1)
else S=$(shasum -a 256 "release/$F" | cut -d' ' -f1); fi
printf 'CITY_FILE=%s\nCITY_SHA256=%s\n' "$F" "$S" > deploy/city.env
ls -lh "release/$F"; echo "pinned in deploy/city.env"
