#!/bin/sh
# Pull the irreplaceable part of the transit record off the server.
#
#   tools/backup-baseline.sh
#
# Only the roll_* tables. The raw tiers (veh, tu, bunch, ais...) are pruned at 7 days by the
# recorder anyway and are hundreds of megabytes; the roll-ups are one row per hour per route and
# are kept for ever -- about 400 kB a month -- and they are what the delay model and any
# disruption measurement actually read. That is the history that cannot be rebuilt: the city
# re-bakes from open data in 41 minutes, a lost transit-log does not come back.
#
# Writes baseline/roll-YYYY-MM-DD.sql.gz and keeps the last 12.
set -e
cd "$(dirname "$0")/.."
HOST=${HOST:-root@5.222.107.91}
# A dedicated key that can do exactly one thing. Its authorized_keys entry is
#   restrict,command="/usr/local/bin/export-rollups" ...
# so sshd discards whatever command is sent here and runs the export instead; the word below is
# a placeholder, not an instruction. -F /dev/null and IdentitiesOnly keep this independent of
# ~/.ssh/config and of any agent, which is the whole point: a launchd job has neither, and the
# everyday key is passphrase-protected and cannot be used unattended.
KEY=${KEY:-$HOME/.ssh/id_lv_backup}
SSHOPTS="-F /dev/null -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 -i $KEY"
OUT=baseline
mkdir -p "$OUT"
F="$OUT/roll-$(date +%Y-%m-%d).sql.gz"
# Everything lands in a .part and is moved into place only once whole. The first version wrote
# straight to $F, and when launchd ran it without a usable ssh key the redirection truncated the
# file, `set -e` aborted before the is-it-empty check, and a working 384 kB backup became 0 bytes.
# A backup script that can destroy the backup it is replacing is worse than no backup script.
TMP="$F.part"
rm -f "$TMP"          # a run that was killed outright never reaches the trap
trap 'rm -f "$TMP"' EXIT

ssh $SSHOPTS "$HOST" export-rollups > "$TMP" || { echo "ssh/export failed; previous backup left untouched"; exit 1; }

[ -s "$TMP" ] || { echo "backup came back empty; previous backup left untouched"; exit 1; }
gzip -t "$TMP" || { echo "backup is not valid gzip; previous backup left untouched"; exit 1; }
PREV=$(ls -1t "$OUT"/roll-*.sql.gz 2>/dev/null | head -1)
mv -f "$TMP" "$F"
# keep the last 12
ls -1t "$OUT"/roll-*.sql.gz 2>/dev/null | tail -n +13 | xargs -r rm -f
echo "$F  $(du -h "$F" | cut -f1)"
gzip -dc "$F" | grep -c '^insert' | sed 's/^/  rows: /'

# A backup that copies a frozen table is worse than a failed one: it reports success forever.
# That happened -- the roll-up died on 19 December with "database or disk is full" (a 32 MB
# tmpfs for SQLite scratch) while the raw tables kept growing, and two days of backups came
# back byte-identical with nobody the wiser. Both checks below are cheap; neither existed.
NEWEST=$(gzip -dc "$F" | grep "^insert into roll_sys" \
         | sed -E "s/.*values\('([0-9-]+)'.*/\1/" | sort | tail -1)
AGE=$(( ( $(date +%s) - $(date -j -f %Y-%m-%d "$NEWEST" +%s 2>/dev/null || echo 0) ) / 86400 ))
echo "  newest day in backup: $NEWEST (${AGE}d old)"
if [ "$AGE" -gt 1 ]; then
  echo "  !! STALE: the roll-ups have not advanced in ${AGE} days."
  echo "  !! The recorder is probably failing. Check:"
  echo "  !!   docker logs living-vancouver-app-1 --since 24h | grep -i 'recorder roll'"
fi
if [ -n "$PREV" ] && [ "$PREV" != "$F" ] && cmp -s "$PREV" "$F"; then
  echo "  !! IDENTICAL to the previous backup ($(basename "$PREV")) -- nothing new was recorded."
fi
