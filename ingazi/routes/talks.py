"""Messages. Connections write freely; others first send one request with a reason."""
from flask import Blueprint, abort, flash, g, redirect, request, url_for

from .. import bonds, human
from ..db import get_db
from ..helpers import save_file, FormError, notify, now, text
from ..people import USER, linked, person, reachable
from ..rules import signs
from ..security import may_reach, need, same_day_count
from ..ui import a, act, call_buttons, card, cards, face, field, form, icon, join, note, page, pill, tabs
from ..words import LIMITS, REAL, RELATIONS, WAYS

bp = Blueprint("talks", __name__)


def other(t):
    return get_db().one(f"SELECT {USER},u.active,u.state FROM users u WHERE u.id=?", t["b_id"] if t["a_id"] == g.user["id"] else t["a_id"])


@bp.get("/messages")
@need()
def index():
    db, me, rows, asks = get_db(), g.user["id"], [], []
    for t in db.all("SELECT * FROM talks WHERE a_id=? OR b_id=? ORDER BY last_at DESC LIMIT 100", me, me):
        u, last = other(t), db.one("SELECT body,hidden FROM messages WHERE talk_id=? ORDER BY id DESC LIMIT 1", t["id"])
        new = t["last_at"] > (t["a_seen"] if t["a_id"] == me else t["b_seen"])
        c = card(u["names"], url_for("talks.show", talk_id=t["id"]), "(hidden)" if last and last["hidden"] else (last or {}).get("body", "")[:90], "", face(u), [pill("New", "green")] if new else [], small=t["last_at"])
        (asks if t["status"] == "asked" and t["b_id"] == me else rows).append(c)
    from .calls import history
    view = request.args.get("view", "")
    past = history(me, limit=60 if view == "calls" else 6) if view != "chats" else []
    names = {t["id"]: other(t) for t in db.all(f"SELECT * FROM talks WHERE id IN ({','.join(str(c['talk_id']) for c in past) or '0'})")}
    calls = [card(names[c["talk_id"]]["names"], url_for("talks.show", talk_id=c["talk_id"]), join(icon("video" if c["kind"] == "video" else "call"), c["said"], c["long"]), "", face(names[c["talk_id"]]), [pill("Missed", "red")] if c["said"] == "Missed call" else [], [call_buttons(c["talk_id"])] if names[c["talk_id"]]["active"] else [], c["at"]) for c in past]
    url = url_for("talks.index")
    return page("Messages", tabs(("All", url, view not in ("chats", "calls")), ("Chats", url + "?view=chats", view == "chats"), ("Calls", url + "?view=calls", view == "calls")),
                cards("Requests", asks) if asks and view != "calls" else None, cards("" if view == "chats" else "Chats", rows, "No conversation yet. Open a person's profile and press Message.") if view != "calls" else None,
                cards("Calls", calls, "No call yet. Open a conversation and press the call button.") if view != "chats" else None)


@bp.route("/messages/to/<username>", methods=["GET", "POST"])
@need()
def start(username):
    db, me, u = get_db(), g.user, person(username)
    if u["id"] == me["id"]:
        abort(404)
    t = db.one("SELECT * FROM talks WHERE a_id=? AND b_id=? OR a_id=? AND b_id=?", me["id"], u["id"], u["id"], me["id"])
    if t:
        return redirect(url_for("talks.show", talk_id=t["id"]))
    friend = (bonds.link_between(me["id"], u["id"]) or {}).get("status") in ("linked", "slept")
    if request.method == "POST":
        if not reachable(u["id"]):
            abort(404)
        if not friend:
            may_reach()
            if same_day_count("talks", "a_id", me["id"]) >= LIMITS["talks_day"]:
                raise FormError(f"{LIMITS['talks_day']} new conversations in one day is the limit.")
        tid = db.insert("talks", a_id=me["id"], b_id=u["id"], status="open" if friend else "asked", at=now(), last_at=now(), a_seen=now())
        send(tid, u["id"])
        return redirect(url_for("talks.show", talk_id=tid))
    return page(f"Message to {u['names']}", None if friend else note("You are not connected, so this is one request. The person reads it and chooses to answer or not.", "gold"), form("Message", url_for("talks.start", username=username), [field("body", "Say who you are and why you write", "textarea", maxlength=4000, **{"data-write": "chat"})], "Send", open=True))


def send(talk_id, to_id):
    up = request.files.get("file")
    has_file = bool(up and up.filename)
    db, body, me = get_db(), text("body", "Message", required=not has_file, limit=4000), g.user["id"]
    bad = signs(body)
    pasted = request.form.get("pasted", "")
    made = human.signs(body, int(pasted) if pasted.isascii() and pasted.isdigit() and len(pasted) < 6 else 0)
    real = human.count(body)  # a long message sent again is counted once; a short greeting may come back every day
    again = real >= 10 and db.one("SELECT 1 AS x FROM messages WHERE talk_id=? AND by_id=? AND body=?", talk_id, me, body)
    mid = db.insert("messages", talk_id=talk_id, by_id=me, body=body, at=now(), flags="; ".join(bad), words=0 if made or again else real, ai="; ".join(made))
    if has_file:  # a photo, a sound or a document: it opens only for the two people of this conversation, and its words are not counted
        db.update("messages", mid, file_id=save_file("message", mid, sound=True))
    bonds.touch(me, to_id, human=not made)
    if made:
        flash("Sent, but its words are not counted, because it looks written by an AI: " + "; ".join(made) + ". Write in your own words.", "gold")
    notify([to_id], f"Message from {g.user['names']}", url_for("talks.show", talk_id=talk_id), "blue")


def week(t, uid, first=False):
    """People who are not connected yet start their seven days when the second person answers."""
    link = bonds.link_between(g.user["id"], uid)
    if not (link and link["status"] in ("linked", "slept")):
        bonds.start_week(t, t["at"] if first else None)


def proof(t, u, link):
    """Where these two people stand: connected, asleep, or how far their week has come."""
    if link and link["status"] == "linked":
        return None
    if link and link["status"] == "slept":
        me_woke = link["woke_a"] if link["a_id"] == g.user["id"] else link["woke_b"]
        return note("Your connection sleeps, because you did not speak for 90 days. " + ("You wrote. It wakes when the other person answers." if me_woke else "It wakes when you both write, or after a call of one minute."), "gold")
    p = bonds.measure(t)
    if not p:
        return None
    a_side = t["a_id"] == g.user["id"]
    p = dict(p, mine=p["words_a"] if a_side else p["words_b"], theirs=p["words_b"] if a_side else p["words_a"], strikes=p["strikes_a"] if a_side else p["strikes_b"], minutes=p["seconds"] // 60)
    return dict(block="proof", p=p, real=REAL, u=u, relations=RELATIONS, over=not p["proved_at"] and p["ends_at"] < now(), asked=bool(link), by_me=bool(link and link["a_id"] == g.user["id"]), link=link, url=url_for("talks.show", talk_id=t["id"]))


@bp.route("/messages/<int:talk_id>", methods=["GET", "POST"])
@need()
def show(talk_id):
    db, me = get_db(), g.user
    t = db.one("SELECT * FROM talks WHERE id=? AND (a_id=? OR b_id=?)", talk_id, me["id"], me["id"]) or abort(404)
    u, url = other(t), url_for("talks.show", talk_id=talk_id)
    asked = t["status"] == "asked"
    if request.method == "POST":
        do = request.form.get("do", "send")
        if not reachable(u["id"]):
            raise FormError("You cannot write to this person.")
        if do == "accept" and asked and t["b_id"] == me["id"]:
            db.update("talks", talk_id, status="open")
            week(t, u["id"], first=True)
            return redirect(url)
        if do == "week" and t["status"] == "open":
            bonds.new_week(t)
            return redirect(url)
        if asked and t["a_id"] == me["id"]:
            raise FormError("Your request waits for an answer. You can write again after it is accepted.")
        week(t, u["id"], first=asked)
        send(talk_id, u["id"])
        bonds.measure(t)
        db.update("talks", talk_id, status="open", last_at=now(), **{"a_seen" if t["a_id"] == me["id"] else "b_seen": now()})
        return redirect(url + "#last")
    db.update("talks", talk_id, **{"a_seen" if t["a_id"] == me["id"] else "b_seen": now()})
    rows = db.all("SELECT m.*,u.names,f.name AS file_name,f.mime AS file_mime,f.size AS file_size FROM messages m JOIN users u ON u.id=m.by_id LEFT JOIN files f ON f.id=m.file_id AND f.context='message' WHERE m.talk_id=? ORDER BY m.id DESC LIMIT 200", talk_id)[::-1]
    seen_by_them = t["b_seen"] if t["a_id"] == me["id"] else t["a_seen"]
    last_mine = max((r["id"] for r in rows if r["by_id"] == me["id"]), default=None)
    flags = {f for r in rows if r["by_id"] != me["id"] for f in r["flags"].split("; ") if f}
    for r in rows:
        r["user_id"] = r["by_id"]
        r["mark"] = "" if not r["ai"] or r["hidden"] else "Not counted: it looks written by an AI"
        r["body"] = "This message is hidden because it was sent during an attack or broke a rule." if r["hidden"] else r["body"]
        if r["hidden"]:
            r["file_id"] = None
        r["seen"] = r["id"] == last_mine and seen_by_them and seen_by_them >= r["at"]
    mine = t["a_id"] == me["id"]
    link = bonds.link_between(me["id"], u["id"])
    if t["status"] == "open" and u["active"]:
        week(t, u["id"])
    here = u["active"] and reachable(u["id"])
    wall, blocked = url_for("people.wall"), db.one("SELECT 1 AS x FROM blocks WHERE user_id=? AND other_id=? AND kind='block'", me["id"], u["id"])
    shut = note(join(f"You blocked {u['names']}.", act("Unblock", wall, "green", do="undo", id=u["id"], kind="block")) if blocked else "You cannot write to this person.", "gold")
    from .calls import history
    calls = history(me["id"], talk_id, 10)
    lines = sorted(rows + [dict(c, call=True) for c in calls], key=lambda r: r["at"])
    return page(u["names"], proof(t, u, link) if t["status"] == "open" and here else None, note("Careful: in this conversation the other person " + "; ".join(sorted(flags)) + ". Never send money, a PIN, a password or an identity document here.", "red") if flags else None, dict(block="talk", rows=lines),
                note(join("This person is not your connection.", act("Accept", url, "green", do="accept")), "gold") if here and asked and not mine else None,
                shut if not here else note(f"Waiting for an answer. You can write more and call when {u['names']} accepts.", "gold") if asked and mine else form("Write", url, [field("body", "Message", "textarea", False, maxlength=4000, **{"data-write": "chat"}), field("file", "Photo, audio or document", "file", False, accept="image/*,audio/*,.pdf,.docx,.xlsx,.pptx,.txt", help="Up to 5 MB. Only the two of you can open it.")], "Send", open=True) if not asked else None,
                note(join(a("Profile", "people.profile", username=u["username"]) if u["active"] else "", a("Report", "trust.report", kind="talk", target=talk_id), act("Block this person", wall, "ghost", f"Block {u['names']}? You will not see each other, write or call, and your connection ends.", do="block", id=u["id"]) if here else ""), "blue"),
                sub=WAYS.get(link["way"], "Connected") if link and link["status"] == "linked" else "", tools=call_buttons(talk_id, True, off=t["status"] != "open") if here else "")
