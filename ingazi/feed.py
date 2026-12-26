"""Loads posts with everything a post card shows. The order is always time: nothing is ranked by a machine."""
import re

from flask import g, redirect, request, url_for

from .db import get_db
from .people import ids, linked, me_id, walled
from .security import is_new
from .words import DISCLOSE, LIKES, POSTS, REACTS


def visible():
    """SQL for 'this person may see the post p by u'. Uses only numbers made by our own code."""
    me, w = me_id(), ids(walled())
    base = f"p.hidden=0 AND u.active=1 AND u.state<>'closed' AND p.by_id NOT IN ({w})"
    if not me:
        return base + " AND p.door='public' AND p.circle_id IS NULL"
    return base + f" AND (p.by_id={me} OR p.circle_id IS NULL AND (p.door IN ('public','members') OR p.door='links' AND p.by_id IN ({ids(linked())})) OR p.circle_id IN (SELECT circle_id FROM circle_people WHERE user_id={me} AND role IN ('member','moderator')))"


SELECT = "SELECT p.*,u.username,u.names,u.headline,u.photo_id,u.joined_at,o.name AS org,o.status AS org_status,c.name AS circle FROM posts p JOIN users u ON u.id=p.by_id LEFT JOIN orgs o ON o.id=p.org_id LEFT JOIN circles c ON c.id=p.circle_id WHERE "


def shelves():
    """The person's own collections. Read once for each page."""
    if "shelves" not in g:
        g.shelves = get_db().all("SELECT id,name FROM shelves WHERE user_id=? ORDER BY LOWER(name)", me_id()) if me_id() else []
    return g.shelves


def back(post_id):
    """Returns to the list where the button was pressed. Only our own lists are accepted."""
    where = request.form.get("back", "")
    return redirect(where + f"#post-{post_id}") if re.fullmatch(r"/(home|read|shorts|me/posts|saved)(\?[\w=&]*)?", where) else None


def load(where="1=1", *params, limit=15, page=1):
    db = get_db()
    rows = db.all(SELECT + visible() + f" AND ({where}) ORDER BY p.at DESC,p.id DESC LIMIT {int(limit)} OFFSET {int(limit) * (int(page) - 1)}", *params)
    return [dress(r) for r in rows]


def one(post_id):
    r = get_db().one(SELECT + visible() + " AND p.id=?", post_id)
    return dress(r) if r else None


def dress(p, inner=False):
    db, me = get_db(), me_id()
    p["person"] = {"id": p["by_id"], "username": p["username"], "names": p["names"], "photo_id": p["photo_id"]}
    p["kind_name"] = POSTS[p["kind"]]
    p["files"] = db.all("SELECT id,name,mime FROM files WHERE context='post' AND context_id=? ORDER BY id", p["id"])
    p["disclosed"] = DISCLOSE[p["disclose"]] if p["disclose"] != "none" else ""
    p["fresh"] = is_new(p)  # links of a new account are shown as text for the first days
    p["talk"] = db.val("SELECT COUNT(*) FROM comments WHERE post_id=? AND hidden=0", p["id"])
    p["mine"] = db.val("SELECT kind FROM reacts WHERE post_id=? AND user_id=?", p["id"], me) if me else None
    p["liked"] = p["mine"] in LIKES
    kept = db.one("SELECT shelf_id FROM saves WHERE user_id=? AND kind='post' AND target=?", me, p["id"]) if me else None
    p["saved"], p["shelf"] = bool(kept), kept["shelf_id"] if kept else None
    p["spreads"] = not p["circle_id"] and p["door"] != "links"  # a post for a closed circle stays there
    if p["spreads"] and not inner:
        token = db.val("SELECT token FROM shares WHERE post_id=?", p["id"]) if p["by_id"] == me and p["door"] != "public" else None
        p["address"] = url_for("share.view", token=token, _external=True) if token else url_for("posts.show", post_id=p["id"], _external=True)
        p["open_link"] = p["door"] == "public" or bool(token)
    friends = db.all(f"SELECT u.names FROM reacts r JOIN users u ON u.id=r.user_id WHERE r.post_id=? AND r.kind IN ('like','useful','learned') AND r.user_id IN ({ids(linked())}) LIMIT 2", p["id"]) if me else []
    p["friends"] = " and ".join(f["names"] for f in friends)
    p["counts"] = [(REACTS[r["kind"]], r["n"]) for r in db.all("SELECT kind,COUNT(*) AS n FROM reacts WHERE post_id=? GROUP BY kind ORDER BY kind", p["id"])] if p["by_id"] == me else []
    p["words"] = p["topics"].split()
    if p["kind"] == "poll":
        names, votes = p["choices"].split("\n"), {r["choice"]: r["n"] for r in db.all("SELECT choice,COUNT(*) AS n FROM poll_votes WHERE post_id=? GROUP BY choice", p["id"])}
        total = sum(votes.values())
        from .helpers import today
        p["voted"] = db.val("SELECT choice FROM poll_votes WHERE post_id=? AND user_id=?", p["id"], me) if me else None
        p["over"] = p["closes_on"] < today()
        p["poll"] = [(i, n, votes.get(i, 0), round(100 * votes.get(i, 0) / total) if total else 0) for i, n in enumerate(names)]
        p["total"] = total
    p["again"] = None
    if p["again_id"] and not inner:
        old = db.one(SELECT + visible() + " AND p.id=?", p["again_id"])
        p["again"] = dress(old, True) if old else {"gone": True}
    return p
