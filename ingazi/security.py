"""Sign-in state, page protection, limits and who may do which work."""
import hashlib
import hmac
import secrets
import time
from functools import wraps

from flask import abort, current_app, flash, g, redirect, request, session, url_for

from .db import get_db
from .helpers import FormError, clock, now, today
from .language import translate
from .words import CAN

# what a restricted or closed person can always do: read the reason, appeal, protect the account, take the data, leave
ALWAYS = ("auth.", "trust.", "recover.", "safety.", "more.view", "more.problem", "files.", "share.view", "documents.shared", "home.terms", "home.app", "home.rules", "home.privacy", "home.help_page", "home.alerts", "home.index")


# what a person can still do before the identity check: build the profile and send the documents
OPEN_UNCHECKED = ("verify.", "people.edit", "people.add", "people.skills", "more.settings", "documents.", "extras.save", "extras.for_you", "people.cover", "people.photo", "people.weblinks", "posts.keep", "posts.shelves", "extras.assistant", "money.packages")


def unchecked(me):
    """(message, page) when this person must still be checked. The team and demo accounts are not asked."""
    c = current_app.config
    if me["is_demo"] or me["staff"]:
        return None
    db = get_db()
    if c["REQUIRE_ID"] and not db.one("SELECT 1 AS x FROM id_checks WHERE user_id=? AND status='approved'", me["id"]):
        return "Your identity must be confirmed before you can do this.", "verify.index"
    if c["SMS_PROVIDER"] != "off" and not db.one("SELECT 1 AS x FROM phone_codes WHERE user_id=? AND verified=1", me["id"]):
        return "Confirm your phone number first.", "verify.phone"
    return None


def mark_of(token):
    return hashlib.sha256(token.encode()).hexdigest()


def init_security(app):
    @app.before_request
    def load_user():
        g.user, g.session_id = None, None
        if request.endpoint == "posts.write":
            request.max_content_length = 32 * 1024 * 1024
        if request.endpoint == "verify.index":
            request.max_content_length = 20 * 1024 * 1024
        if request.endpoint == "more.app_setup":
            request.max_content_length = 25 * 1024 * 1024
        if request.endpoint in ("static", "healthz", "more.worker", "more.app_links"):
            return None
        db, token = get_db(), session.get("token")
        if clock() - app.extensions.get("swept", 0) > 3600:  # quiet connections fall asleep without a timer outside the app
            app.extensions["swept"] = clock()
            from .bonds import sweep
            sweep(db)
            db.commit()
        if token:
            row = db.one("SELECT id,user_id,seen_at FROM sessions WHERE mark=? AND revoked_at=''", mark_of(token))
            user = row and db.one("SELECT * FROM users WHERE id=? AND active=1", row["user_id"])
            if user:
                if user["state_until"] and user["state_until"] <= now() and user["state"] != "closed":  # every pause ends by itself
                    db.update("users", user["id"], state="normal", state_until="")
                    user["state"] = "normal"
                if row["seen_at"][:15] != now()[:15]:
                    db.update("sessions", row["id"], seen_at=now())
                user["roles"] = user["staff"].split() if user["state"] == "normal" else []
                g.user, g.session_id = user, row["id"]
            else:
                clear()
        if request.method == "POST" and not hmac.compare_digest(request.form.get("csrf", "").encode(), session.get("csrf", "-").encode()):
            flash("The page was open too long. Please try again.", "red")
            return redirect(url_for("auth.login") if not g.user else url_for("home.dashboard"))
        me, where = g.user, request.endpoint or ""
        if me:
            if me["must_change"] and not where.startswith("auth."):
                return redirect(url_for("auth.password"))
            if me["state"] == "closed" and not where.startswith(ALWAYS):
                return redirect(url_for("trust.mine"))
            if me["state"] == "restricted" and request.method == "POST" and not where.startswith(ALWAYS):
                raise FormError("Your account can only read now. The Trust centre shows the reason, the last day and how to appeal.")
            if request.method == "POST" and not where.startswith(ALWAYS + OPEN_UNCHECKED):
                missing = unchecked(me)
                if missing:
                    flash(missing[0], "red")
                    return redirect(url_for(missing[1]))
        from . import access
        key = access.closed(me, where, request.method)
        if key:
            rule = access.rules()[key]
            if rule["rule"] == "off":
                flash(f"{rule['name']}: switched off for now.", "red")
                return redirect(url_for("home.dashboard" if me else "home.index"))
            flash(f"{rule['name']}: this is part of a package.", "red")
            return redirect(url_for("money.packages"))
        return None

    @app.after_request
    def finish(response):
        db = g.get("db")
        if db:
            db.commit() if response.status_code < 400 else db.rollback()
        h = response.headers
        if session.get("lang") == "rw" and response.mimetype == "text/html" and not response.is_streamed and request.endpoint != "static":
            response.set_data(translate(response.get_data(as_text=True)))
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "same-origin"
        h["Content-Security-Policy"] = (f"default-src 'self'; connect-src 'self' {current_app.config['HELP_AI_URL']}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if not current_app.testing and session.get("token") and request.endpoint not in ("static", "files.show"):
            h["Cache-Control"] = "no-store"
        return response

    @app.teardown_appcontext
    def close(_error):
        db = g.pop("db", None)
        if db:
            db.close()


def clear():
    keep = {k: session[k] for k in ("lang", "theme") if k in session}
    session.clear()
    session.update(keep)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def can(user, *work):
    return bool(user) and any(role in CAN[w] for w in work for role in user.get("roles", ()))


def need(*work):
    """Protect a page: the person must be signed in and, with a kind of work, belong to the team that does it."""
    def wrap(view):
        @wraps(view)
        def inner(*args, **kwargs):
            if not g.user:
                session["after"] = request.full_path if request.method == "GET" else ""
                return redirect(url_for("auth.login"))
            if work and not can(g.user, *work):
                abort(403)
            return view(*args, **kwargs)
        return inner
    return wrap


def may_reach():
    """Reaching new people or publishing. It rests while an account is paused or protected after an attack."""
    me = g.user
    if me["state"] == "protected":
        raise FormError(f"Your account is protected after an attack. Writing to new people and publishing open again at {me['state_until']}. This is not a punishment.")
    if me["state"] != "normal":
        raise FormError("Publishing and writing to new people are paused. The Trust centre shows the reason, the last day and how to appeal.")


def is_new(user):
    from .helpers import later
    from .words import LIMITS
    return user["joined_at"][:10] > later(-LIMITS["new_days"])


# ---------- sign-in limits ----------
def too_many_attempts(key, ip, most=6):
    db, since = get_db(), int(time.time()) - 900
    db.run("DELETE FROM login_attempts WHERE at_epoch<?", since)
    count = "SELECT COUNT(*) FROM login_attempts WHERE login_key=?"
    return db.val(count, f"{key}|{ip}") >= most or db.val(count, key) >= most * 7


def record_attempt(key, ip):
    for k in (f"{key}|{ip}", key):
        get_db().add("login_attempts", login_key=k, at_epoch=int(time.time()))


def slow_down(kind, most=10):
    """At most `most` public forms of one kind in 15 minutes from one network."""
    ip = request.remote_addr or ""
    if too_many_attempts(kind + "|" + ip, ip, most):
        raise FormError("Too many tries from this network. Wait 15 minutes.")
    record_attempt(kind + "|" + ip, ip)


def same_day_count(table, column, user_id, date_column="at"):
    return get_db().val(f"SELECT COUNT(*) FROM {table} WHERE {column}=? AND {date_column}>=?", user_id, today())
