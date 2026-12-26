"""Work outside the website. Set DATABASE_URL first (Render > your database > External Database URL).

  python tools.py backup              writes ingazi-backup-DATE.json.gz with every record and file
  python tools.py restore FILE        puts a backup into a NEW, empty network (also moves SQLite to PostgreSQL)
  python tools.py unlock USERNAME     removes the sign-in code of a person who lost the phone

A backup holds private facts about people. Keep it locked, never in GitHub, email or WhatsApp.
"""
import base64
import gzip
import json
import os
import re
import sys
from datetime import date, datetime

from ingazi.backup import dump
from ingazi.db import SCHEMA, Database, create_tables

TABLES = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA.read_text())


def backup(db, path):
    data, n = dump(db)
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, 0o600)
    return n


def restore(db, path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)["tables"]
    create_tables(db)
    if db.val("SELECT COUNT(*) FROM posts") or db.val("SELECT COUNT(*) FROM users") > 1:
        raise SystemExit("This network already has people. Restore only into a new, empty database.")
    for t in reversed(TABLES):
        db.run(f"DELETE FROM {t}")
    n = 0
    for t in TABLES:
        for row in data.get(t, []):
            db.add(t, **{k: base64.b64decode(v["b64"]) if isinstance(v, dict) else v for k, v in row.items()})
            n += 1
        if db.pg and data.get(t) and "id" in data[t][0]:  # new records continue after the old numbers
            db.one(f"SELECT setval(pg_get_serial_sequence('ingazi.{t}','id'), (SELECT MAX(id) FROM {t})) AS x")
    return n


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] not in ("backup", "restore", "unlock") or (args[0] != "backup" and len(args) < 2):
        raise SystemExit(__doc__)
    if not os.environ.get("DATABASE_URL"):
        raise SystemExit("Set DATABASE_URL first.")
    base = Database(os.environ["DATABASE_URL"])
    if args[0] == "backup":
        name = args[1] if len(args) > 1 else f"ingazi-backup-{date.today()}.json.gz"
        print(backup(base, name), "records saved in", name)
    elif args[0] == "restore":
        print(restore(base, args[1]), "records restored")
    else:
        done = base.run("UPDATE users SET totp='', totp_spare='' WHERE username=?", args[1].lower()).rowcount
        print("The sign-in code is removed." if done else "No such username.")
    base.commit()
    base.close()
