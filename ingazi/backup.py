"""One copy of every record and file."""
import base64
import gzip
import io
import json
from datetime import datetime

from .schema_tables import TABLES


def dump(db):
    plain = lambda v: {"b64": base64.b64encode(bytes(v)).decode()} if isinstance(v, (bytes, bytearray, memoryview)) else v
    db.run("INSERT INTO settings (key,value) VALUES ('last_backup',?) ON CONFLICT (key) DO UPDATE SET value=excluded.value", datetime.now().strftime("%Y-%m-%d %H:%M"))
    data = {t: [{k: plain(v) for k, v in row.items()} for row in db.all(f"SELECT * FROM {t}")] for t in TABLES}
    out = io.BytesIO()
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump({"made": datetime.now().isoformat(), "tables": data}, f)
    return out.getvalue(), sum(map(len, data.values()))
