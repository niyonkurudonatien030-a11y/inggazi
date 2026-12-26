"""Help without signing in. Three separate ways, and no way ends at a closed door: a person reads every case."""
import secrets
from datetime import datetime

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash

from ..db import get_db
from ..helpers import FormError, KIGALI, choice, event, hours_later, log, moment, notify, now, row_id, staff, text
from ..keys import same_shape
from ..people import USER
from ..security import need, record_attempt, slow_down, too_many_attempts
from ..ui import act, face, field, form, join, note, page, pill, stack, table
from .auth import DUMMY, check_new, set_password
from .safety import contain, erase, my_data

bp = Blueprint("recover", __name__)
WANTS = {"open": "Open my account again", "data": "Give me my data", "close": "Close and erase my account"}


@bp.get("/recover")
def index():
    return render_template("recover.html", title="Get your account back", wants=WANTS)


@bp.post("/recover/key")
def key():
    db, username = get_db(), request.form.get("username", "").strip().lower()[:80]
    if too_many_attempts(username + "|key", request.remote_addr, 4):
        raise FormError("Too many tries with a key. This does not close your account. Use trusted people or ask a person below.")
    u = db.one("SELECT * FROM users WHERE username=? AND active=1", username)
    if not check_password_hash((u and u["key_hash"]) or DUMMY, same_shape(request.form.get("words", ""))[:400]) or not u or u["is_demo"]:
        record_attempt(username + "|key", request.remote_addr)
        raise FormError("The username and the 12 words do not match. A wrong key proves nothing against you: check the spelling, or choose another way below.")
    new = request.form.get("new", "")
    check_new(new, username)
    done = contain(u["id"], moment("since", "When it started", required=False))
    finish(u, new)
    flash("The account is yours again. Every device is signed out. " + ("Also: " + "; ".join(done) + ". " if done else "") + "Sign in with the new password, then make a new recovery key.", "green")
    return redirect(url_for("auth.login"))


def finish(u, new):
    db = get_db()
    set_password(u["id"], new)
    db.update("users", u["id"], totp="", totp_spare="")
    db.run("UPDATE recoveries SET status='stopped', done_at=? WHERE user_id=? AND status IN ('open','ready')", now(), u["id"])
    event(u["id"], "Account opened again with a recovery")


@bp.post("/recover/ask")
def ask():
    """Always answers with a case code, also when the account does not exist, so nobody can learn who has an account."""
    slow_down("recover", 8)
    db = get_db()
    said, wants, way = text("username", "Username or public name", limit=80), choice("wants", WANTS), choice("way", ("trusted", "person"))
    u = db.one("SELECT * FROM users WHERE username=? AND active=1", said.lower())
    code = "R-" + secrets.token_hex(8).upper()
    rid = db.insert("recoveries", code=code, user_id=u["id"] if u else None, said=said, wants=wants, way=way, story=text("story", "What happened", limit=4000), since=moment("since", "When it started", required=False), at=now(), due=hours_later(48))
    if u:
        event(u["id"], "Somebody asked to recover this account")
        db.add("notifications", user_id=u["id"], title="Somebody asks to open your account without the password. If it is not you, stop it here.", link=url_for("safety.index"), tone="red", at=now())
        if way == "trusted":
            friends = [r["friend_id"] for r in db.all("SELECT friend_id FROM trusted WHERE user_id=?", u["id"])]
            for f in friends:
                db.add("vouches", recovery_id=rid, friend_id=f)
            notify(friends, f"{u['names']} may need you. Call them by voice, then answer.", url_for("recover.vouch"), "gold")
    notify(staff("recover"), "A recovery case waits for a person (48 hours)", url_for("recover.desk"), "gold")
    return redirect(url_for("recover.case", code=code))


def ready(x):
    return x["status"] == "ready" and x["ready_at"] <= now()


@bp.route("/recover/case", methods=["GET", "POST"])
def case():
    db, code = get_db(), request.values.get("code", "").strip().upper()[:30]
    if request.method == "POST":
        slow_down("recover-case", 25)
    x = db.one("SELECT * FROM recoveries WHERE code=?", code) if code else None
    if request.method == "POST" and x:
        do = request.form.get("do")
        if do == "say" and x["status"] in ("open", "ready", "refused"):
            db.insert("recovery_words", recovery_id=x["id"], body=text("body", "Your words", limit=3000), at=now())
            if x["status"] == "refused":  # a refusal means the proof was not enough, not that the person lied
                db.update("recoveries", x["id"], status="open", due=hours_later(48))
            notify(staff("recover"), "New words in a recovery case", url_for("recover.desk"), "gold")
        elif ready(x) and x["user_id"]:
            u = db.one("SELECT * FROM users WHERE id=? AND active=1", x["user_id"]) or abort(404)
            if do == "open" and x["wants"] == "open":
                check_new(request.form.get("new", ""), u["username"])
                done = contain(u["id"], x["since"])
                finish(u, request.form["new"])
                db.update("recoveries", x["id"], status="done", done_at=now())
                flash(f"The account is yours again, @{u['username']}. " + ("Also: " + "; ".join(done) + ". " if done else "") + "Sign in, then make a new recovery key.", "green")
                return redirect(url_for("auth.login"))
            if do == "data" and x["wants"] == "data":
                event(u["id"], "Data downloaded through a recovery case")
                return my_data(u["id"])
            if do == "close" and x["wants"] == "close":
                if not request.form.get("sure"):
                    raise FormError("Tick the box first.")
                db.update("recoveries", x["id"], status="done", done_at=now())
                erase(u["id"])
                flash("The account is closed and its data is erased.", "green")
                return redirect(url_for("home.index"))
        return redirect(url_for("recover.case", code=code))
    words = db.all("SELECT * FROM recovery_words WHERE recovery_id=? ORDER BY id", x["id"]) if x else []
    yes = db.val("SELECT COUNT(*) FROM vouches WHERE recovery_id=? AND answer='yes'", x["id"]) if x else 0
    return render_template("case.html", title="My recovery case", code=code, x=x, words=words, yes=yes, ready=bool(x and ready(x)), wants=WANTS)


@bp.route("/vouch", methods=["GET", "POST"])
@need()
def vouch():
    """A trusted person says: yes, I spoke with them, it is really them."""
    db, me = get_db(), g.user
    if request.method == "POST":
        rid, answer = row_id("id", "case", "SELECT 1 AS x FROM recoveries WHERE id=? AND status='open'"), choice("answer", ("yes", "no"))
        if answer == "yes" and not request.form.get("spoke"):
            raise FormError("First speak with them by voice or face to face. A text message can come from the attacker.")
        if not db.run("UPDATE vouches SET answer=?, at=? WHERE recovery_id=? AND friend_id=? AND answer=''", answer, now(), rid, me["id"]).rowcount:
            raise FormError("You already answered.")
        x = db.one("SELECT * FROM recoveries WHERE id=?", rid)
        if db.val("SELECT COUNT(*) FROM vouches WHERE recovery_id=? AND answer='yes'", rid) >= 2 and not db.one("SELECT 1 AS x FROM vouches WHERE recovery_id=? AND answer='no'", rid):
            db.update("recoveries", rid, status="ready", ready_at=hours_later(24), reason="Two trusted people confirmed")
            event(x["user_id"], "Two trusted people confirmed a recovery. It opens after 24 hours")
        flash("Thank you. Your answer is saved.", "green")
        return redirect(url_for("recover.vouch"))
    rows = db.all(f"SELECT r.id,r.at,v.answer,{USER.replace('u.id', 'u.id AS uid')} FROM vouches v JOIN recoveries r ON r.id=v.recovery_id JOIN users u ON u.id=r.user_id WHERE v.friend_id=? ORDER BY r.id DESC LIMIT 20", me["id"])
    mine = db.all("SELECT u.names FROM trusted t JOIN users u ON u.id=t.user_id WHERE t.friend_id=? ORDER BY u.names", me["id"])
    return page("Confirm a person", note("Call the person or meet them. Never confirm from a text message: the attacker may be writing it.", "red"),
                *[form(f"{r['names']} asks to open their account", url_for("recover.vouch"), [field("id", "", "hidden", value=r["id"]), field("answer", "Is it really them?", "select", options=[("yes", "Yes, it is them"), ("no", "No, or I am not sure")]), field("spoke", "I spoke with them by voice or face to face", "checkbox", False)], "Answer", open=True, tone="gold") for r in rows if not r["answer"]],
                table("Who trusts you", [""], [[m["names"]] for m in mine], "Nobody chose you yet."))


@bp.route("/recovery-desk", methods=["GET", "POST"])
@need("recover")
def desk():
    """Support sees the case and facts to compare. Support never sees messages, passwords or keys."""
    db, me = get_db(), g.user
    if request.method == "POST":
        x = db.one("SELECT * FROM recoveries WHERE id=?", row_id("id", "case", "SELECT 1 AS x FROM recoveries WHERE id=?"))
        if x["user_id"] == me["id"]:
            raise FormError("This case is about your own account. Another helper must read it.")
        do = choice("do", ("ask", "allow", "refuse"))
        body = text("body", "Your words to the person", limit=2000)
        if do == "allow":
            if not x["user_id"]:
                raise FormError("No account has this username. Ask the person for the correct one.")
            if not db.move("recoveries", x["id"], "open", "ready", ready_at=hours_later(24), by_id=me["id"], reason=body):
                raise FormError("This case is already decided.")
            event(x["user_id"], "A recovery helper accepted a recovery. It opens after 24 hours", "Ingazi team")
            db.add("notifications", user_id=x["user_id"], title="A recovery of your account was accepted. If it is not you, stop it within 24 hours.", link=url_for("safety.index"), tone="red", at=now())
        elif do == "refuse" and not db.move("recoveries", x["id"], "open", "refused", by_id=me["id"], reason=body):
            raise FormError("This case is already decided.")
        db.insert("recovery_words", recovery_id=x["id"], by_id=me["id"], body=body, at=now())
        log(f"Recovery case {x['id']}: {do}", body[:200])
        flash("Saved. The person reads it with the case code.", "green")
        return redirect(url_for("recover.desk"))
    blocks = []
    for x in db.all("SELECT * FROM recoveries WHERE status='open' ORDER BY due LIMIT 30"):
        u = db.one("SELECT * FROM users WHERE id=?", x["user_id"]) if x["user_id"] else None
        facts = [["Asks for", WANTS[x["wants"]]], ["Says the attack started", x["since"] or "not said"], ["Answer before", x["due"]]]
        if u:
            shots = db.all("SELECT names,at FROM snapshots WHERE user_id=? ORDER BY id DESC LIMIT 4", u["id"])
            facts += [["Account", f"@{u['username']}, joined {u['joined_at'][:7]}"], ["Names over time", "; ".join([u["names"] + " (now)"] + [f"{s['names']} (until {s['at'][:10]})" for s in shots])], ["Trusted people", f"{db.val('SELECT COUNT(*) FROM vouches WHERE recovery_id=? AND answer=?', x['id'], 'yes')} said yes, {db.val('SELECT COUNT(*) FROM vouches WHERE recovery_id=? AND answer=?', x['id'], 'no')} said no"], ["Last sign-ins", "; ".join(f"{s['device']} {s['made_at'][:10]}" for s in db.all("SELECT device,made_at FROM sessions WHERE user_id=? ORDER BY id DESC LIMIT 3", u["id"])) or "none"]]
        else:
            facts.append(["Account", "No account has this username. Do not say so: ask for the correct one."])
        said = db.all("SELECT * FROM recovery_words WHERE recovery_id=? ORDER BY id", x["id"])
        blocks += [dict(block="heading", text=f"{x['said']} · {x['at']}", link=""), dict(block="text", title="", body=x["story"]), table("Facts to compare", ["", ""], facts), table("Words until now", ["", ""], [["Team" if w["by_id"] else "Person", w["body"]] for w in said]) if said else None,
                   form("Answer", url_for("recover.desk"), [field("id", "", "hidden", value=x["id"]), field("do", "Decision", "select", options=[("ask", "Ask for another proof"), ("allow", "It is the owner: open after 24 hours"), ("refuse", "Not enough proof now")]), field("body", "Your words to the person", "textarea", help="Ask for facts that an attacker cannot read on the profile: the month of joining, old names, a first connection, what they applied for.")], "Send", open=True, tone="green")]
    return page("Recovery desk", note("A failed check means that this proof was not enough. It is never proof of fraud.", "green"), *blocks, None if blocks else note("No case waits.", "blue"))
