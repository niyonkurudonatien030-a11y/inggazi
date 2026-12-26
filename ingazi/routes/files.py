"""Photos and documents. Each one opens only for the people who may see the page it belongs to."""
from flask import Blueprint, abort, g, request

from .. import feed, media
from ..db import get_db
from ..people import door_open, me_id, walled
from ..security import can

bp = Blueprint("files", __name__)


@bp.get("/files/<int:file_id>")
def show(file_id):
    db, me = get_db(), me_id()
    f = db.one("SELECT * FROM files WHERE id=?", file_id) or abort(404)
    kind, row = f["context"], f["context_id"]
    token = request.args.get("t", "")
    if kind == "post" and token:  # an outside link opens the files of its own post only
        from .share import shared_post
        p = shared_post(token)
        if p and p["id"] == row:
            return media.serve(f, public=True)
    if kind == "product":
        p = db.one("SELECT user_id,status,hidden FROM products WHERE id=?", row)
        ok = p and not p["hidden"] and p["user_id"] not in walled() and (p["status"] == "approved" or p["user_id"] == me or can(g.user, "check"))
    elif kind == "service":
        s = db.one("SELECT user_id,hidden FROM services WHERE id=?", row)
        ok = s and not s["hidden"] and s["user_id"] not in walled()
    elif kind == "logo":
        ok = True
    elif kind in ("photo", "cover"):
        u = db.one(f"SELECT id,door,{kind}_id AS now_id,active FROM users WHERE id=?", row)
        ok = u and u["active"] and (row == me or u["now_id"] == f["id"] and row not in walled() and (me or u["door"] == "public"))
    elif kind == "doc":
        ok = bool(me) and f["owner_id"] == me
    elif kind == "post":
        ok = feed.one(row)
    elif kind == "item":
        u = db.one("SELECT u.id,u.door,u.active FROM items i JOIN users u ON u.id=i.user_id WHERE i.id=?", row)
        ok = u and u["active"] and u["id"] not in walled() and door_open(u["id"], u["door"])
    elif kind == "apply":
        ok = me and db.one("SELECT 1 AS x FROM applies p JOIN jobs j ON j.id=p.job_id WHERE p.id=? AND (p.user_id=? OR EXISTS (SELECT 1 FROM org_staff s WHERE s.org_id=j.org_id AND s.user_id=?))", row, me, me)
    elif kind == "message":
        ok = me and db.one("SELECT 1 AS x FROM messages m JOIN talks t ON t.id=m.talk_id WHERE m.id=? AND m.hidden=0 AND (t.a_id=? OR t.b_id=?)", row, me, me)
    elif kind == "proof":
        ok = f["owner_id"] == me and me or can(g.user, "check")
    else:
        ok = False
    if not ok:
        abort(404)
    return media.serve(f)
