"""Province, district, sector and cell filters."""
from flask import request

from .words import DISTRICTS, PROVINCES


def chosen():
    return {k: request.args.get(k, "").strip()[:60] for k in ("province", "district", "sector", "cell")}


def clauses(v, text_column=None, prefix=""):
    """(SQL parts, values). With text_column the place is free text; otherwise the table has its own columns."""
    where, params = [], []
    wanted = [v["district"]] if v["district"] in DISTRICTS else list(PROVINCES.get(v["province"], ()))
    if wanted:
        if text_column:
            where.append("(" + " OR ".join([f"LOWER({text_column}) LIKE ?"] * len(wanted)) + ")")
            params += [f"%{d.lower()}%" for d in wanted]
        else:
            where.append(f"{prefix}district IN ({','.join('?' * len(wanted))})")
            params += wanted
    for name in ("sector", "cell"):
        if v[name]:
            where.append(f"LOWER({text_column}) LIKE ?" if text_column else f"LOWER({prefix}{name})=?")
            params.append(f"%{v[name].lower()}%" if text_column else v[name].lower())
    return where, params


def block(v, q=""):
    return dict(block="places", q=q, v=v, provinces=list(PROVINCES), districts=DISTRICTS)
