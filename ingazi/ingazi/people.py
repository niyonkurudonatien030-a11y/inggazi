"""Who may see whom. Every page asks here, so the rule is the same everywhere."""
from flask import abort, g

from .db import get_db
from .helpers import now

USER = "u.id,u.username,u.names,u.headline,u.place,u.photo_id"


def me_id():
    return g.user["id"] if g.user else 0


def linked(uid=None):
    """Ids of accepted connections. Kept for the length of one request."""
    uid = uid or me_id()
    kept = g.setdefault("linked", {})
    if uid not in kept:
        kept[uid] = {r["x"] for r in get_db().all("SELECT CASE WHEN a_id=? THEN b_id ELSE a_id END AS x FROM links WHERE status='linked' AND (a_id=? OR b_id=?)", uid, uid, uid)}
    return kept[uid]


def walled(uid=None):
    """People who blocked this person, or whom this person blocked: they do not exist for each other."""
    uid = uid or me_id()
    if "walled" not in g:
        g.walled = {r["x"] for r in get_db().all("SELECT CASE WHEN user_id=? THEN other_id ELSE user_id END AS x FROM blocks WHERE kind='block' AND (user_id=? OR other_id=?)", uid, uid, uid)} if uid else set()
    return g.walled


def ids(numbers):
    """For SQL IN (...): only whole numbers made by our own code."""
    return ",".join(str(int(n)) for n in numbers) or "0"


def door_open(owner_id, door):
    me = me_id()
    return me == owner_id and me > 0 or door == "public" or bool(me) and (door == "members" or door == "links" and owner_id in linked())


def person(username):
    u = get_db().one("SELECT * FROM users WHERE username=? AND active=1", username.lower())
    if not u or u["id"] in walled() or u["state"] == "closed" and u["id"] != me_id() or not u["agreed_at"]:
        abort(404)
    return u


def reachable(uid):
    """An active member who can be met now."""
    u = get_db().one("SELECT * FROM users WHERE id=? AND active=1 AND state<>'closed'", uid)
    return u if u and u["id"] not in walled() and u["id"] != me_id() else None


def snapshot(u):
    """Keeps the profile as it is now, before a change, so that an attack can be undone."""
    get_db().insert("snapshots", user_id=u["id"], at=now(), **{k: u[k] for k in ("names", "headline", "about", "place", "email", "phone", "photo_id")})


def rung(skill_id):
    """How high the claim of a skill stands on the ladder."""
    kinds = {r["kind"] for r in get_db().all("SELECT kind FROM proofs WHERE skill_id=?", skill_id)}
    return 4 if "org" in kinds else 3 if "person" in kinds else 2 if kinds & {"item", "course"} else 1
