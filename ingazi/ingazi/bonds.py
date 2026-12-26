"""What makes a connection real, and what puts it to sleep.

Way 1: two people meet. One shows a code, the other scans it, both approve within two minutes.
Way 2: during the first seven days they talk on three different days, and either write 500 words or call three times for 15 minutes.
After 90 days without a word the connection sleeps until both speak again.
"""
from datetime import datetime, timedelta

from .db import get_db
from .helpers import hours_later, now
from .words import REAL

FORMAT = "%Y-%m-%d %H:%M"


def both(a, b):
    return "(a_id=? AND b_id=? OR a_id=? AND b_id=?)", (a, b, b, a)


def link_between(a, b):
    sql, p = both(a, b)
    return get_db().one(f"SELECT * FROM links WHERE {sql}", *p)


def talk_between(a, b):
    sql, p = both(a, b)
    return get_db().one(f"SELECT * FROM talks WHERE {sql}", *p)


# ---------- the first week ----------
def pair_of(talk_id):
    return get_db().one("SELECT * FROM pairs WHERE talk_id=?", talk_id)


def start_week(talk, begin=None):
    """The seven days start when the second person answers. The first message counts too."""
    get_db().run("INSERT INTO pairs (talk_id,begin_at,ends_at) VALUES (?,?,?) ON CONFLICT DO NOTHING", talk["id"], begin or now(), hours_later(24 * REAL["week_days"]))


def new_week(talk):
    get_db().run("DELETE FROM pairs WHERE talk_id=? AND proved_at='' AND ends_at<?", talk["id"], now())
    start_week(talk)


def counts(call):
    """A call counts when it was long enough and both voices were heard, without signs of a made voice."""
    need = max(5, call["seconds"] * REAL["voice_share"] // 100)
    return call["seconds"] >= REAL["call_seconds"] and min(call["by_voice"], call["to_voice"]) >= need and not call["by_sign"] and not call["to_sign"]


def measure(talk):
    """Counts the week again from the messages and calls, and writes the result down."""
    db, p = get_db(), pair_of(talk["id"])
    if not p or p["proved_at"]:
        return p
    a, b, span = talk["a_id"], talk["b_id"], (talk["id"], p["begin_at"], p["ends_at"])
    said = db.all("SELECT by_id,at,words,ai FROM messages WHERE talk_id=? AND at>=? AND at<=? AND hidden=0 ORDER BY id", *span)
    real = [m for m in said if not m["ai"] and m["words"]]
    calls = [c for c in db.all("SELECT * FROM calls WHERE talk_id=? AND at>=? AND at<=? AND status='ended'", *span) if counts(c)]
    wrote = {who: {m["at"][:10] for m in real if m["by_id"] == who} for who in (a, b)}
    days = wrote[a] & wrote[b] | {c["at"][:10] for c in calls}  # a day counts when both took part
    times, last = 0, None
    for at in sorted([m["at"] for m in real] + [c["at"] for c in calls]):
        t = datetime.strptime(at, FORMAT)
        if last is None or t - last >= timedelta(minutes=REAL["gap_minutes"]):
            times += 1
        last = t
    new = dict(days=len(days), times=times, words_a=sum(m["words"] for m in real if m["by_id"] == a), words_b=sum(m["words"] for m in real if m["by_id"] == b),
               calls=len(calls), seconds=sum(c["seconds"] for c in calls), strikes_a=sum(1 for m in said if m["ai"] and m["by_id"] == a), strikes_b=sum(1 for m in said if m["ai"] and m["by_id"] == b))
    p.update(new)
    steady = p["days"] >= REAL["days"] and p["times"] >= REAL["times"]
    by_text = p["words_a"] + p["words_b"] >= REAL["words"] and min(p["words_a"], p["words_b"]) >= REAL["words_each"]
    by_calls = p["calls"] >= REAL["calls"] and p["seconds"] >= 60 * REAL["talk_minutes"]
    if steady and (by_text or by_calls):
        p["proved_at"], p["proved_by"] = now(), "text" if by_text else "calls"
        new.update(proved_at=p["proved_at"], proved_by=p["proved_by"])
        from flask import url_for
        for uid in (a, b):
            db.add("notifications", user_id=uid, title="Your week of talking is complete. You can connect now", link=url_for("talks.show", talk_id=talk["id"]), tone="green", at=now())
    db.run(f"UPDATE pairs SET {','.join(k + '=?' for k in new)} WHERE talk_id=?", *new.values(), talk["id"])
    return p


def proved(a, b):
    """The way this pair proved itself by talking, or ''."""
    t = talk_between(a, b)
    p = t and pair_of(t["id"])
    return p["proved_by"] if p and p["proved_at"] else ""


# ---------- the connection ----------
def connect(a, b, relation, way):
    """Both people approved: the connection is active from now."""
    db, r = get_db(), link_between(a, b)
    new = dict(status="linked", way=way, last_touch=now(), slept_at="", woke_a=0, woke_b=0)
    if r:
        db.update("links", r["id"], **new, **({"at": now(), "relation": relation} if r["status"] == "asked" else {}))
    else:
        db.insert("links", a_id=a, b_id=b, relation=relation, at=now(), **new)
    t = talk_between(a, b)
    if t and t["status"] != "open":
        db.update("talks", t["id"], status="open")


def touch(by, to, spoke_both=False, human=True):
    """Any direct word keeps a connection awake. A sleeping one wakes when both have spoken, or after a real call."""
    db, r = get_db(), link_between(by, to)
    if not r or r["status"] not in ("linked", "slept"):
        return
    if r["status"] == "linked":
        db.update("links", r["id"], last_touch=now())
    elif human:
        side = "woke_a" if r["a_id"] == by else "woke_b"
        r[side] = 1
        if spoke_both or r["woke_a"] and r["woke_b"]:
            db.update("links", r["id"], status="linked", slept_at="", woke_a=0, woke_b=0, last_touch=now())
            from flask import url_for
            db.add("notifications", user_id=to, title="Your connection is awake again", link=url_for("people.network"), tone="green", at=now())
        else:
            db.update("links", r["id"], **{side: 1})


def sweep(db):
    """Puts quiet connections to sleep. Runs by itself, at most once an hour. Connections older than this rule start their 90 days today."""
    db.run("UPDATE links SET last_touch=? WHERE status='linked' AND last_touch=''", now())
    quiet = db.all("SELECT l.id,l.a_id,l.b_id,a.names AS an,b.names AS bn FROM links l JOIN users a ON a.id=l.a_id JOIN users b ON b.id=l.b_id WHERE l.status='linked' AND l.last_touch<=?", hours_later(-24 * REAL["sleep_days"]))
    for r in quiet:
        if db.move("links", r["id"], "linked", "slept", slept_at=now(), woke_a=0, woke_b=0):
            for uid, other in ((r["a_id"], r["bn"]), (r["b_id"], r["an"])):
                db.add("notifications", user_id=uid, title=f"Your connection with {other} sleeps after {REAL['sleep_days']} quiet days. Write or call to wake it", link="/network", tone="gold", at=now())
    return len(quiet)
