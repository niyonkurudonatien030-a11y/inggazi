"""Create an account, sign in, sign out, password and the optional code from a phone."""
import re
import secrets
import time

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import sms, twostep
from ..db import get_db
from ..helpers import FormError, choice, device_name, event, log, now, text
from ..keys import new_key, same_shape
from ..security import clear, mark_of, need, record_attempt, slow_down, too_many_attempts
from ..ui import a, field, form, join, note, outside, page, stack
from ..words import PURPOSES, STAFF

bp = Blueprint("auth", __name__)
DUMMY = generate_password_hash("no such account")
KEPT = ("home", "feed", "network", "people", "jobs", "orgs", "talks", "trust", "safety", "recover", "login", "join", "admin", "ingazi", "staff", "help", "about", "support")


def open_session(user):
    """Every device has its own session, so each one can be closed from the Safety page."""
    db, token = get_db(), secrets.token_urlsafe(32)
    clear()
    session.permanent = True
    session["token"] = token
    ip = request.remote_addr or ""
    net = ".".join(ip.split(".")[:2]) + ".x.x" if ip.count(".") == 3 else ip[:9]
    known = db.one("SELECT 1 AS x FROM sessions WHERE user_id=? AND device=?", user["id"], device_name())
    g.session_id = db.insert("sessions", user_id=user["id"], mark=mark_of(token), device=device_name(), network=net, made_at=now(), seen_at=now())
    if not known and db.one("SELECT 1 AS x FROM sessions WHERE user_id=? AND id<>?", user["id"], g.session_id):
        db.add("notifications", user_id=user["id"], title=f"New sign-in: {device_name()}. Was it you? If not, press here.", link=url_for("safety.index"), tone="gold", at=now())
    event(user["id"], "Signed in")


def enter(user):
    after = session.get("after", "")
    open_session(user)
    return redirect(after if re.match(r"^/(?![/\\])", after) else url_for("home.dashboard"))


@bp.route("/join", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("home.dashboard"))
    said = {k: request.form.get(k, "") for k in ("names", "username", "contact", "purpose")}
    error = ""
    if request.method == "POST":
        try:
            slow_down("join", 60)
            db = get_db()
            names, username, password = text("names", "Your names", limit=80), text("username", limit=30).lower(), request.form.get("password", "")
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,29}", username) or username in KEPT:
                raise FormError("Choose a username of 3 to 30 letters, numbers, dots or dashes.")
            if db.one("SELECT 1 AS x FROM users WHERE username=?", username):
                raise FormError("This username is taken. Choose another one.")
            check_new(password, username)
            contact = text("contact", "Email or phone", required=False, limit=120)
            if contact and not ("@" in contact or len(re.sub(r"\D", "", contact)) >= 9):
                raise FormError("Write a complete email or phone number, or leave it empty.")
            if not request.form.get("old_enough") or not request.form.get("rules"):
                raise FormError("Confirm that you are 18 or older and that you accept the rules.")
            purpose = choice("purpose", PURPOSES, "why you are here")
        except FormError as e:
            error = str(e)
        else:
            words = new_key()
            uid = db.insert("users", names=names, username=username, email=contact if "@" in contact else "", phone="" if "@" in contact else contact, password_hash=generate_password_hash(password), purpose=purpose, joined_at=now(), agreed_at=now(), key_hash=generate_password_hash(same_shape(words)), key_at=now())
            open_session(db.one("SELECT * FROM users WHERE id=?", uid))
            return render_template("key.html", title="Your recovery key", words=words.split(), first=True)
    return render_template("join.html", title="Create an account", purposes=PURPOSES, said=said, error=error)


def check_new(password, username):
    if not 10 <= len(password) <= 200:
        raise FormError("Use a password of at least 10 characters. Three or four words together work well.")
    if username in password.lower() or len(set(password)) < 5 or password.lower() in ("1234567890", "password123", "qwertyuiop"):
        raise FormError("This password is easy to guess. Choose another one.")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("home.dashboard"))
    error, username = "", request.form.get("username", "").strip().lower()[:80]
    if request.method == "POST":
        if too_many_attempts(username, request.remote_addr):
            error = "Too many attempts. Wait 15 minutes, or open the recovery page below."
        else:
            user = get_db().one("SELECT * FROM users WHERE username=?", username)
            if not user:  # people moved from Hafi Connect may type their old phone number or email
                key = sms.clean_phone(username) or username
                user = get_db().one("SELECT u.* FROM old_logins o JOIN users u ON u.id=o.user_id WHERE o.login=?", key)
                username = user["username"] if user else username  # one attempt counter for each account
                if user and too_many_attempts(username, request.remote_addr):
                    user = None
            good = check_password_hash(user["password_hash"] if user else DUMMY, request.form.get("password", "")[:200])
            if user and user["active"] and good:
                if user["totp"]:
                    after = session.get("after", "")
                    clear()
                    session["half"], session["after"] = [user["id"], user["password_hash"][-12:], int(time.time())], after
                    return redirect(url_for("auth.code"))
                return enter(user)
            record_attempt(username, request.remote_addr)
            error = "The username or password is not correct."
    return render_template("login.html", title="Sign in", error=error, username=username, demo=demo_logins())


@bp.route("/login/code", methods=["GET", "POST"])
def code():
    half, db, error = session.get("half"), get_db(), ""
    user = db.one("SELECT * FROM users WHERE id=? AND active=1", half[0]) if half and time.time() - half[2] < 600 else None
    if not user or user["password_hash"][-12:] != half[1] or not user["totp"]:
        session.pop("half", None)
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        key, said = user["username"] + "|code", request.form.get("code", "")[:40]
        if too_many_attempts(key, request.remote_addr):
            error = "Too many attempts. Wait 15 minutes."
        else:
            step = twostep.step_of(user["totp"], said, user["totp_last"])
            if step and db.run("UPDATE users SET totp_last=? WHERE id=? AND totp_last<?", step, user["id"], step).rowcount:
                return enter(user)
            if user["totp_spare"] and check_password_hash(user["totp_spare"], said.strip().upper()):
                db.update("users", user["id"], totp_spare="", totp="")
                flash("The spare code worked once, and the sign-in code is now off. Set it up again on the Safety page.", "gold")
                return enter(user)
            record_attempt(key, request.remote_addr)
            error = "This code is not correct. Wait for the next one and try again."
    return render_template("code.html", title="Sign-in code", error=error)


@bp.route("/account/code", methods=["GET", "POST"])
@need()
def set_code():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not check_password_hash(me["password_hash"], request.form.get("old", "")[:200]):
            raise FormError("The present password is not correct.")
        if me["totp"]:
            db.update("users", me["id"], totp="", totp_spare="")
            event(me["id"], "Sign-in code turned off")
            flash("The sign-in code is off.", "gold")
            return redirect(url_for("safety.index"))
        if me["is_demo"]:
            raise FormError("Demo accounts are shared, so they cannot have a sign-in code.")
        key = session.get("new_key", "")
        step = twostep.step_of(key, request.form.get("code")) if key else 0
        if not step:
            raise FormError("This code is not correct. Check the key in the app, and the time of your phone.")
        spare = secrets.token_hex(5).upper()
        db.update("users", me["id"], totp=key, totp_last=step, totp_spare=generate_password_hash(spare))
        session.pop("new_key", None)
        event(me["id"], "Sign-in code turned on")
        flash(f"The sign-in code is on. Write this spare code on paper, for the day you lose the phone: {spare}. It is shown only now.", "gold")
        return redirect(url_for("safety.index"))
    old = field("old", "Present password", "password", autocomplete="current-password")
    if me["totp"]:
        return page("Sign-in code", note("The sign-in code protects this account.", "green"), form("Turn it off", url_for("auth.set_code"), [old], "Turn off", open=True, tone="red"))
    session["new_key"] = key = session.get("new_key") or twostep.new_key()
    return page("Sign-in code", note("With a code from your phone, a stolen password is not enough to open your account. Use a free authenticator app, for example Google Authenticator. It works without internet.", "blue"),
                note(stack("Key to write in the app (choose: time based)", " ".join(key[i:i + 4] for i in range(0, 32, 4))), "gold"), note(outside("Open it in the app on this phone", f"otpauth://totp/Ingazi:{me['username']}?secret={key}&issuer=Ingazi"), "gold"),
                form("Turn it on", url_for("auth.set_code"), [old, field("code", "The 6 numbers that the app shows now", inputmode="numeric", autocomplete="one-time-code")], "Turn on", open=True, tone="green"))


@bp.post("/logout")
def logout():
    if g.session_id:
        get_db().update("sessions", g.session_id, revoked_at=now())
    clear()
    return redirect(url_for("home.index"))


@bp.route("/password", methods=["GET", "POST"])
@need()
def password():
    db, me = get_db(), g.user
    if request.method == "POST":
        new = request.form.get("new", "")
        if me["is_demo"]:
            raise FormError("Demo accounts are shared, so their password cannot change here.")
        if not check_password_hash(me["password_hash"], request.form.get("old", "")[:200]):
            raise FormError("The present password is not correct.")
        check_new(new, me["username"])
        if new == request.form.get("old") or new != request.form.get("again"):
            raise FormError("The two new passwords must be the same, and different from the old one.")
        set_password(me["id"], new, g.session_id)
        event(me["id"], "Password changed")
        flash("Your password is changed. Your other devices are signed out.", "green")
        return redirect(url_for("home.dashboard"))
    return page("Choose your own password" if me["must_change"] else "Change password", form("Change password", url_for("auth.password"), [field("old", "Present password", "password", autocomplete="current-password"), field("new", "New password", "password", help="At least 10 characters.", autocomplete="new-password"), field("again", "New password again", "password", autocomplete="new-password")], open=True), sub=f"@{me['username']}")


def set_password(uid, new, keep_session=0):
    db = get_db()
    db.update("users", uid, password_hash=generate_password_hash(new), must_change=0)
    db.run("UPDATE sessions SET revoked_at=? WHERE user_id=? AND id<>? AND revoked_at=''", now(), uid, keep_session or 0)


# ---------- demonstration ----------
def demo_open():
    """True while invented accounts exist: their password may be known to anyone, so nothing real belongs here yet."""
    if "demo_open" not in g:
        g.demo_open = bool(get_db().one("SELECT 1 AS x FROM users WHERE is_demo=1 AND active=1 LIMIT 1"))
    return g.demo_open


def demo_logins():
    c, db = current_app.config, get_db()
    if not (c["SHOW_DEMO_LOGINS"] and c["DEMO_DATA"] and c["DEMO_PASSWORD"] and demo_open() and db.val("SELECT COUNT(*) FROM users WHERE is_demo=0") <= 1):
        return None
    people = db.all("SELECT username,names,staff,headline FROM users WHERE is_demo=1 AND active=1 ORDER BY id")
    return {"password": c["DEMO_PASSWORD"], "people": [dict(p, job=", ".join(STAFF[s] for s in p["staff"].split()) or p["headline"]) for p in people]}
