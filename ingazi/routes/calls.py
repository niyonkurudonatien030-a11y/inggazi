"""Audio and video calls between two people. The sound goes from phone to phone and is never recorded here.

The server only introduces the phones to each other and keeps the time: a second counts when both phones say that they are connected.
"""
from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, url_for

from .. import bonds
from ..db import get_db
from ..helpers import FormError, choice, clock, now
from ..people import USER, reachable
from ..security import need
from ..words import REAL

bp = Blueprint("calls", __name__)
SIGNS = {"flat": "the voice never changes its tone", "device": "the sound comes from a program, not a microphone"}
STEP = 12  # seconds: phones report every 4 seconds, and a longer silence is not counted


def tidy(c):
    """Ends a call that nobody ended: not answered in a minute, or both phones gone."""
    t = clock()
    if c["status"] == "ringing" and t - c["rang"] > REAL["ring_seconds"]:
        finish(c, "missed")
    elif c["status"] == "active" and t - max(c["by_beat"], c["to_beat"], c["tick"]) > 45:
        finish(c, "ended")
    return c


def finish(c, status):
    db = get_db()
    if not db.move("calls", c["id"], c["status"], status):
        c.update(db.one("SELECT * FROM calls WHERE id=?", c["id"]))
        return
    db.run("DELETE FROM signals WHERE call_id=?", c["id"])
    c.update(db.one("SELECT * FROM calls WHERE id=?", c["id"]))
    talk = db.one("SELECT * FROM talks WHERE id=?", c["talk_id"])
    if status == "missed":
        who = db.val("SELECT names FROM users WHERE id=?", c["by_id"])
        db.add("notifications", user_id=c["to_id"], title=f"Missed call from {who}", link=url_for("talks.show", talk_id=c["talk_id"]), tone="gold", at=now())
    if c["seconds"]:
        db.update("talks", talk["id"], last_at=now(), a_seen=now(), b_seen=now())
        bonds.touch(c["by_id"], c["to_id"], spoke_both=bonds.counts(c), human=bonds.counts(c))
    bonds.measure(talk)


def open_call(uid):
    """The call in which this person is now, or None."""
    for c in get_db().all("SELECT * FROM calls WHERE status IN ('ringing','active') AND (by_id=? OR to_id=?) ORDER BY id DESC", uid, uid):
        if tidy(c)["status"] in ("ringing", "active"):
            return c
    return None


def ringing(uid):
    """For the bell on every page: who calls this person now."""
    c = open_call(uid)
    if not c or c["to_id"] != uid or c["status"] != "ringing":
        return None
    return {"url": url_for("calls.show", call_id=c["id"]), "kind": c["kind"], "names": get_db().val("SELECT names FROM users WHERE id=?", c["by_id"])}


@bp.post("/messages/<int:talk_id>/call")
@need()
def start(talk_id):
    db, me = get_db(), g.user
    t = db.one("SELECT * FROM talks WHERE id=? AND (a_id=? OR b_id=?)", talk_id, me["id"], me["id"]) or abort(404)
    kind = choice("kind", ("audio", "video"))
    to = t["b_id"] if t["a_id"] == me["id"] else t["a_id"]
    if not reachable(to):
        raise FormError("You cannot call this person.")
    if t["status"] == "asked":
        raise FormError("You can call after the other person answers your first message." if t["a_id"] == me["id"] else "Press Accept first. Then you can call.")
    running = open_call(me["id"])
    if running:
        if running["talk_id"] == talk_id:
            return redirect(url_for("calls.show", call_id=running["id"]))
        raise FormError("End your other call first.")
    if open_call(to):
        raise FormError("This person is in another call. Try again later.")
    cid = db.insert("calls", talk_id=talk_id, by_id=me["id"], to_id=to, kind=kind, at=now(), rang=clock())
    return redirect(url_for("calls.show", call_id=cid))


def mine(call_id):
    c = get_db().one("SELECT * FROM calls WHERE id=?", call_id)
    if not c or g.user["id"] not in (c["by_id"], c["to_id"]):
        abort(404)
    return tidy(c)


@bp.get("/calls/<int:call_id>")
@need()
def show(call_id):
    c, conf = mine(call_id), current_app.config
    if c["status"] not in ("ringing", "active"):
        return redirect(url_for("talks.show", talk_id=c["talk_id"]))
    caller = c["by_id"] == g.user["id"]
    other = get_db().one(f"SELECT {USER} FROM users u WHERE u.id=?", c["to_id"] if caller else c["by_id"])
    ice = [{"urls": conf["STUN_URL"]}] if conf["STUN_URL"] else []
    if conf["TURN_URL"]:
        ice.append({"urls": conf["TURN_URL"], "username": conf["TURN_USER"], "credential": conf["TURN_PASSWORD"]})
    return render_template("call.html", title=f"Call with {other['names']}", c=c, other=other, caller=caller, ice=ice)


@bp.post("/calls/<int:call_id>/do")
@need()
def act(call_id):
    c, me = mine(call_id), g.user["id"]
    do = choice("do", ("answer", "end"))
    if do == "answer" and c["to_id"] == me and c["status"] == "ringing":
        if not get_db().move("calls", call_id, "ringing", "active", tick=clock()):
            abort(409)
        return jsonify(status="active")
    if do == "end" and c["status"] in ("ringing", "active"):
        finish(c, "ended" if c["status"] == "active" else "declined" if c["to_id"] == me else "missed")
    return jsonify(status=c["status"], back=url_for("talks.show", talk_id=c["talk_id"]))


@bp.post("/calls/<int:call_id>/beat")
@need()
def beat(call_id):
    """Each phone reports here. The clock of the server decides, so nobody can add minutes that did not pass."""
    db, c, me, t = get_db(), mine(call_id), g.user["id"], clock()
    side = "by" if c["by_id"] == me else "to"
    if c["status"] == "active" and request.form.get("on") == "1":
        passed = min(STEP, max(0, t - c[side + "_beat"])) if c[side + "_beat"] else 0
        heard = request.form.get("voice", "0")
        heard = min(passed, int(heard)) if heard.isascii() and heard.isdigit() and len(heard) < 6 else 0
        found = " ".join(sorted(set(c[side + "_sign"].split()) | {s for s in request.form.get("sign", "").split() if s in SIGNS}))
        db.run(f"UPDATE calls SET {side}_beat=?, {side}_voice={side}_voice+?, {side}_sign=? WHERE id=?", t, heard, found, call_id)
        db.run("UPDATE calls SET seconds=seconds+(CASE WHEN CAST(? AS INTEGER)-tick BETWEEN 0 AND ? THEN CAST(? AS INTEGER)-tick ELSE 0 END), tick=? WHERE id=? AND status='active' AND by_beat>? AND to_beat>?", t, STEP, t, t, call_id, t - STEP, t - STEP)
    for one in request.form.getlist("signal")[:40]:
        if c["status"] == "active" and 0 < len(one) <= 30000:
            db.insert("signals", call_id=call_id, by_id=me, body=one)
    since = request.form.get("since", "0")
    since = int(since) if since.isascii() and since.isdigit() and len(since) < 10 else 0
    c = db.one("SELECT * FROM calls WHERE id=?", call_id)
    news = db.all("SELECT id,body FROM signals WHERE call_id=? AND id>? AND by_id<>? ORDER BY id LIMIT 60", call_id, since, me) if c["status"] == "active" else []
    return jsonify(status=c["status"], seconds=c["seconds"], voice=c[side + "_voice"], sign=[SIGNS[s] for s in c[side + "_sign"].split()], signals=[[n["id"], n["body"]] for n in news], back=url_for("talks.show", talk_id=c["talk_id"]))


def history(uid, talk_id=None, limit=12):
    """Rows for the pages: who, when, how long, and whether it counts for a connection."""
    where, params = (" AND talk_id=?", (talk_id,)) if talk_id else ("", ())
    rows = [tidy(c) for c in get_db().all(f"SELECT * FROM calls WHERE (by_id=? OR to_id=?){where} ORDER BY id DESC LIMIT {int(limit)}", uid, uid, *params)]
    for c in rows:
        out = c["by_id"] == uid
        c["other_id"] = c["to_id"] if out else c["by_id"]
        c["said"] = ("Call now" if c["status"] in ("ringing", "active") else ("Not answered" if out else "Missed call") if c["status"] == "missed" else "Declined" if c["status"] == "declined" else "You called" if out else "Called you")
        c["long"] = f"{c['seconds'] // 60} min {c['seconds'] % 60:02d} s" if c["seconds"] else ""
        c["good"] = c["status"] == "ended" and bonds.counts(c)
        c["found"] = c["status"] == "ended" and bool(c["by_sign"] or c["to_sign"])
    return rows
