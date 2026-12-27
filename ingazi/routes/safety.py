"""My safety: devices, recovery key, trusted people, history, and 'This was not me'."""
import json
import secrets

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db
from ..helpers import FormError, event, hours_later, log, moment, notify, now, row_id
from ..keys import new_key, same_shape
from ..people import USER, linked, snapshot
from ..security import clear, need
from ..ui import a, act, field, form, join, note, options, page, stack, table

bp = Blueprint("safety", __name__)


@bp.get("/safety")
@need()
def index():
    db, me = get_db(), g.user
    devices = db.all("SELECT * FROM sessions WHERE user_id=? AND revoked_at='' ORDER BY seen_at DESC", me["id"])
    friends = db.all(f"SELECT {USER} FROM trusted t JOIN users u ON u.id=t.friend_id WHERE t.user_id=?", me["id"])
    cases = db.all("SELECT * FROM recoveries WHERE user_id=? AND status IN ('open','ready') ORDER BY id DESC", me["id"])
    events = db.all("SELECT * FROM security_events WHERE user_id=? ORDER BY id DESC LIMIT 25", me["id"])
    steps = [("Recovery key saved", bool(me["key_hash"])), ("Two or more trusted people", len(friends) >= 2), ("Sign-in code from your phone", bool(me["totp"]))]
    return page("My safety",
                *[note(join(f"Somebody asks to open this account without the password. Started {c['at']}.", act("It is not me. Stop it", url_for("safety.stop"), "red", id=c["id"])), "red") for c in cases],
                note(join("Something here was not you?", a("Protect my account now", "safety.attack")), "red"),
                dict(block="ladder", title="How safe is this account?", steps=[(t, ok) for t, ok in steps]),
                table("Where you are signed in", ["Device", "Last used", "Network", ""], [[stack(s["device"], "This device" if s["id"] == g.session_id else "Since " + s["made_at"]), s["seen_at"], s["network"], "" if s["id"] == g.session_id else act("Sign out", url_for("safety.devices"), "red", id=s["id"])] for s in devices]),
                note(act("Sign out everywhere else", url_for("safety.devices"), "ghost", id="all"), "blue") if len(devices) > 1 else None,
                form("Make a new recovery key", url_for("safety.key"), [field("old", "Present password", "password", autocomplete="current-password")], "Show me 12 words", tone="green", note="Write the words on paper. They open your account even when the password, the phone and the profile were changed by someone else. The old key stops working."),
                form("Trusted people", url_for("safety.trust"), [field("people", "Choose 2 to 5 connections who know your voice", "checks", False, value=[f["id"] for f in friends], options=options(db.all(f"SELECT {USER} FROM users u WHERE u.id IN ({','.join(map(str, linked())) or '0'}) ORDER BY u.names")))], note="If you lose everything, two of them can confirm that it is really you. They never see your account. They are told when you choose them."),
                note(join("Sign-in code from your phone: " + ("on." if me["totp"] else "off."), a("Change", "auth.set_code"), a("Change password", "auth.password"), a("My data and closing", "safety.data")), "green" if me["totp"] else "gold"),
                table("Safety history", ["What happened", "When"], [[stack(e["what"], e["device"]), e["at"]] for e in events], "Nothing yet."))


@bp.post("/safety/devices")
@need()
def devices():
    db, me = get_db(), g.user
    if request.form.get("id") == "all":
        n = db.run("UPDATE sessions SET revoked_at=? WHERE user_id=? AND id<>? AND revoked_at=''", now(), me["id"], g.session_id).rowcount
    else:
        n = db.run("UPDATE sessions SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at=''", now(), row_id("id", "device", "SELECT 1 AS x FROM sessions WHERE id=?"), me["id"]).rowcount
    event(me["id"], f"Signed out {n} other device(s)")
    flash("Signed out there. Change your password if you do not know that device.", "green")
    return redirect(url_for("safety.index"))


@bp.post("/safety/key")
@need()
def key():
    db, me = get_db(), g.user
    if me["is_demo"]:
        raise FormError("Demo accounts are shared, so their key cannot change.")
    if not check_password_hash(me["password_hash"], request.form.get("old", "")[:200]):
        raise FormError("The present password is not correct.")
    words = new_key()
    db.update("users", me["id"], key_hash=generate_password_hash(same_shape(words)), key_at=now())
    event(me["id"], "New recovery key made")
    return render_template("key.html", title="Your recovery key", words=words.split(), first=False)


@bp.post("/safety/trusted")
@need()
def trust():
    db, me = get_db(), g.user
    chosen = {int(x) for x in request.form.getlist("people") if x.isascii() and x.isdigit()} & linked()
    if chosen and not 2 <= len(chosen) <= 5:
        raise FormError("Choose 2 to 5 people.")
    old = {r["friend_id"] for r in db.all("SELECT friend_id FROM trusted WHERE user_id=?", me["id"])}
    db.run("DELETE FROM trusted WHERE user_id=?", me["id"])
    for f in chosen:
        db.add("trusted", user_id=me["id"], friend_id=f)
    notify(chosen - old, f"{me['names']} trusts you to confirm their identity if they ever lose their account", url_for("recover.vouch"), "blue")
    event(me["id"], "Trusted people changed")
    flash("Saved.", "green")
    return redirect(url_for("safety.index"))


@bp.post("/safety/stop")
@need()
def stop():
    db, me = get_db(), g.user
    n = db.run("UPDATE recoveries SET status='stopped', reason='Stopped from a device that was signed in', done_at=? WHERE id=? AND user_id=? AND status IN ('open','ready')", now(), row_id("id", "case", "SELECT 1 AS x FROM recoveries WHERE id=?"), me["id"]).rowcount
    if n:
        event(me["id"], "Stopped a recovery that was not yours")
    flash("It is stopped. Nobody can open the account that way.", "green")
    return redirect(url_for("safety.index"))


def contain(uid, since="", restore=True):
    """An attack against a member is not a fault of the member: undo it, close the doors, keep the proof."""
    db, done = get_db(), []
    u = db.one("SELECT * FROM users WHERE id=?", uid)
    if since:
        n = db.run("UPDATE posts SET hidden=2 WHERE by_id=? AND at>=? AND hidden=0", uid, since).rowcount
        n += db.run("UPDATE comments SET hidden=2 WHERE by_id=? AND at>=? AND hidden=0", uid, since).rowcount
        m = db.run("UPDATE messages SET hidden=2 WHERE by_id=? AND at>=? AND hidden=0", uid, since).rowcount
        k = db.run("DELETE FROM links WHERE a_id=? AND status='asked' AND at>=?", uid, since).rowcount
        k += db.run("DELETE FROM links WHERE (a_id=? OR b_id=?) AND status='linked' AND way IN ('code','near') AND at>=?", uid, uid, since).rowcount  # the thief may have met somebody
        j = db.run("UPDATE jobs SET status='removed', review='Published during an attack on the account' WHERE by_id=? AND at>=? AND status<>'removed'", uid, since).rowcount
        old = db.one("SELECT * FROM snapshots WHERE user_id=? AND at>=? ORDER BY id LIMIT 1", uid, since) if restore else None
        if old:
            snapshot(u)  # the attacker's version is kept as proof
            db.update("users", uid, **{c: old[c] for c in ("names", "headline", "about", "place", "email", "phone", "photo_id")})
            done.append("your profile is back as it was before")
        done += [w for x, w in ((n, f"{n} posts and comments are hidden"), (m, f"{m} messages are hidden"), (k, f"{k} invitations and connections are withdrawn"), (j, f"{j} opportunities are removed")) if x]
    if u["state"] == "normal":
        db.update("users", uid, state="protected", state_until=hours_later(24))
    event(uid, "Account protected after an attack: " + ("; ".join(done) or "devices signed out"))
    return done


@bp.route("/safety/attack", methods=["GET", "POST"])
@need()
def attack():
    db, me = get_db(), g.user
    if request.method == "POST":
        since = moment("since", "When it started", required=False)
        done = contain(me["id"], since, bool(request.form.get("restore")))
        db.run("UPDATE sessions SET revoked_at=? WHERE user_id=? AND id<>? AND revoked_at=''", now(), me["id"], g.session_id)
        if not me["is_demo"]:
            db.update("users", me["id"], must_change=1)
        flash("Your account is protected and other devices are signed out. " + ("Also: " + "; ".join(done) + ". " if done else "") + "Choose a new password now.", "green")
        return redirect(url_for("auth.password") if not me["is_demo"] else url_for("safety.index"))
    shots = db.all("SELECT * FROM snapshots WHERE user_id=? ORDER BY id DESC LIMIT 12", me["id"])
    return page("This was not me", note("What somebody else did with your account is an attack against you. It never counts as your fault.", "green"),
                form("Protect my account", url_for("safety.attack"), [field("since", "When did it start?", "datetime-local", False, help="Everything posted, sent or changed after this moment is undone. Empty: only close the doors."), field("restore", "Put back my names, photo, email and phone as they were before", "checkbox", False, value=1)], "Protect now", open=True, tone="red", note="All other devices are signed out. For 24 hours the account cannot write to new people or publish, so an attacker has nothing to use. Hidden things are kept as proof."),
                table("Earlier versions of my profile", ["Names and headline", "Until"], [[stack(s["names"], s["headline"]), s["at"]] for s in shots], "Your profile never changed."))


# ---------- my data ----------
MINE = {"items": "user_id", "skills": "user_id", "letters": "by_id", "posts": "by_id", "comments": "by_id", "reacts": "user_id", "saves": "user_id", "follows": "user_id", "applies": "user_id", "job_alerts": "user_id", "services": "user_id", "orders": "client_id", "goers": "user_id", "passed": "user_id", "certificates": "user_id", "snapshots": "user_id", "security_events": "user_id", "sessions": "user_id", "reports": "by_id", "visits": "user_id", "shelves": "user_id", "user_links": "user_id", "problems": "user_id", "wants": "user_id", "invites": "user_id", "carriers": "user_id", "buys": "buyer_id", "wishes": "user_id", "answers": "user_id", "subs": "user_id", "bills": "user_id", "boosts": "user_id"}


def my_data(uid):
    db = get_db()
    u = {k: v for k, v in db.one("SELECT * FROM users WHERE id=?", uid).items() if k not in ("password_hash", "totp", "totp_spare", "totp_last", "key_hash")}
    out = {"made": now(), "account": u, **{t: [{k: v for k, v in r.items() if k != "mark"} for r in db.all(f"SELECT * FROM {t} WHERE {c}=?", uid)] for t, c in MINE.items()}}
    out["connections"] = db.all("SELECT u.names,u.username,l.relation,l.status,l.at FROM links l JOIN users u ON u.id=CASE WHEN l.a_id=? THEN l.b_id ELSE l.a_id END WHERE l.a_id=? OR l.b_id=?", uid, uid, uid)
    out["messages"] = db.all("SELECT m.talk_id,m.by_id,m.body,m.at FROM messages m JOIN talks t ON t.id=m.talk_id WHERE t.a_id=? OR t.b_id=? ORDER BY m.id", uid, uid)
    out["calls"] = db.all("SELECT by_id,to_id,kind,status,at,seconds FROM calls WHERE by_id=? OR to_id=? ORDER BY id", uid, uid)
    out["weeks_of_talking"] = db.all("SELECT p.* FROM pairs p JOIN talks t ON t.id=p.talk_id WHERE t.a_id=? OR t.b_id=?", uid, uid)
    out["market"] = db.all("SELECT * FROM products WHERE user_id=?", uid)
    out["identity_check"] = db.all("SELECT status,note,at FROM id_checks WHERE user_id=?", uid)
    out["from_hafi_connect"] = db.all("SELECT source,data FROM hafi_archive WHERE user_id=?", uid)
    for name, table in (("documents", "docs"), ("ratings_i_gave", "ratings"), ("payments", "payments"), ("saved", "saves")):
        out[name] = db.all(f"SELECT * FROM {table} WHERE user_id=?", uid)
    out["decisions"] = db.all("SELECT code,reason,step,what,evidence,until,decided_at FROM cases WHERE user_id=? AND status='decided'", uid)
    return Response(json.dumps(out, ensure_ascii=False, indent=1, default=str), mimetype="application/json", headers={"Content-Disposition": f'attachment; filename="ingazi-{u["username"]}.json"'})


def erase(uid):
    """Erases the person. What others need stays without a name: their side of conversations, and decisions still under review."""
    db = get_db()
    alone = db.all("SELECT o.name FROM org_staff s JOIN orgs o ON o.id=s.org_id WHERE s.user_id=? AND s.role='admin' AND NOT EXISTS (SELECT 1 FROM org_staff x WHERE x.org_id=s.org_id AND x.user_id<>s.user_id AND x.role='admin')", uid)
    for j in db.all("SELECT id FROM jobs WHERE by_id=? AND status='published'", uid):
        if alone:
            db.update("jobs", j["id"], status="closed")
    db.run("DELETE FROM proofs WHERE skill_id IN (SELECT id FROM skills WHERE user_id=?) OR by_id=?", uid, uid)
    db.run("DELETE FROM proofs WHERE item_id IN (SELECT id FROM items WHERE user_id=?)", uid)
    db.run("UPDATE posts SET hidden=3, body='', title='', link='', choices='' WHERE by_id=?", uid)
    db.run("DELETE FROM post_versions WHERE post_id IN (SELECT id FROM posts WHERE by_id=?)", uid)
    db.run("UPDATE comments SET hidden=3, body='' WHERE by_id=?", uid)
    db.run("UPDATE messages SET body='(erased)' WHERE by_id=?", uid)
    db.run("UPDATE services SET hidden=1, about='' WHERE user_id=?", uid)
    from .market import _back_in_stock
    for b in db.all("SELECT b.* FROM buys b JOIN products p ON p.id=b.product_id WHERE (b.buyer_id=? OR p.user_id=?) AND b.status IN ('asked','agreed','called','taken','carried')", uid, uid):
        _back_in_stock(b)
        db.update("buys", b["id"], status="cancelled", reason="The account was closed")
    db.run("UPDATE buys SET status='agreed', carrier_id=NULL, fee=0 WHERE carrier_id=? AND status IN ('called','taken')", uid)
    db.run("UPDATE buys SET words='', address='' WHERE buyer_id=?", uid)
    db.run("UPDATE wishes SET hidden=1, title='', about='' WHERE user_id=?", uid)
    db.run("UPDATE applies SET letter='', status='withdrawn' WHERE user_id=?", uid)
    db.run("DELETE FROM links WHERE a_id=? OR b_id=?", uid, uid)
    db.run("DELETE FROM meets WHERE host_id=? OR guest_id=?", uid, uid)
    db.run("DELETE FROM pairs WHERE talk_id IN (SELECT id FROM talks WHERE a_id=? OR b_id=?)", uid, uid)
    db.run("DELETE FROM signals WHERE call_id IN (SELECT id FROM calls WHERE by_id=? OR to_id=?)", uid, uid)
    db.run("DELETE FROM calls WHERE by_id=? OR to_id=?", uid, uid)
    db.run("DELETE FROM letters WHERE user_id=? OR by_id=?", uid, uid)
    db.run("DELETE FROM trusted WHERE user_id=? OR friend_id=?", uid, uid)
    db.run("DELETE FROM visits WHERE user_id=? OR visitor_id=?", uid, uid)
    for t in ("items", "skills", "reacts", "saves", "follows", "job_alerts", "goers", "passed", "poll_votes", "snapshots", "security_events", "sessions", "notifications", "org_staff", "circle_people", "shelves", "user_links", "near", "problems", "wants", "invites", "carriers", "answers"):
        db.run(f"DELETE FROM {t} WHERE user_id=?", uid)
    db.run("UPDATE products SET hidden=1, about='', title='', sector='', cell='' WHERE user_id=?", uid)
    for t in ("id_documents", "id_checks", "phone_codes", "old_logins", "hafi_archive"):
        db.run(f"DELETE FROM {t} WHERE user_id=?", uid)
    db.run("DELETE FROM shares WHERE post_id IN (SELECT id FROM posts WHERE by_id=?)", uid)
    db.run("DELETE FROM docs WHERE user_id=?", uid)
    db.run("DELETE FROM ratings WHERE user_id=?", uid)
    db.run("UPDATE subs SET status='ended', why='' WHERE user_id=?", uid)  # bills stay without a name: the law asks for money records
    db.run("DELETE FROM boosts WHERE user_id=?", uid)
    db.run("UPDATE payments SET phone='' WHERE user_id=?", uid)  # money records are kept without the number
    db.run("DELETE FROM files WHERE owner_id=? AND context NOT IN ('logo','app')", uid)
    db.update("users", uid, username=f"closed-{uid}", names="Closed account", email="", phone="", headline="", about="", place="", open_to="", topics="", photo_id=None, cover_id=None, active=0, staff="", totp="", totp_spare="", key_hash="", password_hash=secrets.token_hex(20), searchable=0)
    log("An account was closed by its owner")


@bp.route("/my-data", methods=["GET", "POST"])
@need()
def data():
    db, me = get_db(), g.user
    if request.method == "POST":
        if request.form.get("do") == "take":
            return my_data(me["id"])
        if me["is_demo"]:
            raise FormError("Demo accounts are shared, so they cannot be erased here.")
        if not request.form.get("sure") or not check_password_hash(me["password_hash"], request.form.get("old", "")[:200]):
            raise FormError("Tick the box and write your password.")
        if "admin" in me["staff"].split() and not db.one("SELECT 1 AS x FROM users WHERE active=1 AND id<>? AND staff LIKE '%admin%'", me["id"]):
            raise FormError("You are the only administrator. Give this role to someone else first.")
        erase(me["id"])
        clear()
        flash("Your account is closed and your data is erased. Thank you for the time you gave.", "green")
        return redirect(url_for("home.index"))
    return page("My data and closing", form("Download everything", url_for("safety.data"), [field("do", "", "hidden", value="take")], "Download (JSON)", open=True, tone="green", note="Your profile, posts, messages, applications, decisions and safety history in one file."),
                form("Close my account", url_for("safety.data"), [field("old", "Password", "password", autocomplete="current-password"), field("sure", "Erase my account. I know that it cannot come back.", "checkbox")], "Close and erase", tone="red", note="It happens now, not after 30 days. Nobody tries to make you stay. Your messages become '(erased)' in other people's inbox."))
