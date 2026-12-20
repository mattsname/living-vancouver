#!/bin/sh
# The only thing the baseline backup key is permitted to run. Installed on the server as
# /usr/local/bin/export-rollups and named in a forced command in root's authorized_keys, so a
# client holding that key cannot ask for anything else: sshd ignores whatever command it sends.
#
# Writes a gzipped SQL dump of the roll_* tables to stdout and nothing else. No arguments are
# read, and $SSH_ORIGINAL_COMMAND is deliberately ignored -- honouring it would hand the caller
# back the arbitrary command execution the forced command exists to prevent.
set -e
DB=/var/lib/docker/volumes/living-vancouver_data/_data/transit-log.db
exec python3 - "$DB" <<'PY' | gzip -9
import sqlite3, sys
d = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True, timeout=60)
tabs = [r[0] for r in d.execute(
    "select name from sqlite_master where type='table' and name like 'roll_%'")]
out = sys.stdout
out.write('-- living-vancouver transit roll-ups\n')
for t in tabs:
    out.write(d.execute('select sql from sqlite_master where name=?', (t,)).fetchone()[0] + ';\n')
for t in tabs:
    for row in d.execute('select * from %s' % t):
        vals = ','.join('NULL' if v is None else (repr(v) if isinstance(v, str) else str(v))
                        for v in row)
        out.write('insert into %s values(%s);\n' % (t, vals))
PY
