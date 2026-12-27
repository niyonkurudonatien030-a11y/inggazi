"""Ingazi: a professional network that protects the person."""
import secrets

from flask import Flask, flash, g, redirect, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from . import feed, phoneapp, rich, ui
from .config import Config
from .db import INTEGRITY_ERRORS, create_tables, get_db
from .helpers import FormError, now, setting, today
from .menu import badges, menu_for
from .security import can, csrf_token, init_security
from .words import LIKES, REACTS, STATES


def create_app(**override):
    app = Flask(__name__)
    app.config.from_object(Config(**override))
    app.config["SESSION_COOKIE_NAME"] = "ingazi"
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    init_security(app)

    from .routes import auth, calls, files, home, jobs, more, meet, people, places, posts, recover, safety, talks, trust
    from .routes import documents, extras, market, money, share, verify
    from . import access
    for module in (home, auth, safety, recover, people, posts, jobs, talks, places, trust, files, more, market, verify, documents, share, extras, meet, calls, money):
        app.register_blueprint(module.bp)
    access.register(app)
    app.jinja_env.filters["rich"] = rich.rich
    from . import push
    app.jinja_env.globals["push_key"] = lambda: push.public_key_text()
    app.jinja_env.globals.update(advert=extras.advert, csrf_token=csrf_token, demo_open=auth.demo_open, can=can, setting=setting, today=today, menu_for=menu_for, pill=ui.pill, face=ui.face, act=ui.act, icon=ui.icon, file_icon=ui.file_icon, shelves=feed.shelves, LIKES=LIKES, REACTS=REACTS, STATES=STATES)

    @app.context_processor
    def numbers():
        return {"count": badges(g.user) if getattr(g, "user", None) else {}, "phoneapp": phoneapp.current}

    @app.get("/healthz")
    def healthz():
        return "ok"

    def back(message):
        get_db().rollback()
        flash(message, "red")
        ref = request.referrer or ""
        return redirect(ref if ref.startswith(request.host_url) else url_for("home.dashboard" if getattr(g, "user", None) else "home.index"))

    @app.errorhandler(FormError)
    def form_error(error):
        return back(str(error))

    def duplicate(_error):
        return back("This already exists, or another record still depends on it. Nothing was changed.")
    for kind in INTEGRITY_ERRORS:
        app.register_error_handler(kind, duplicate)

    def problem(code, title, body):
        return lambda _error: (render_template("error.html", title=title, body=body), code)
    app.register_error_handler(403, problem(403, "This page is for another role", "The page belongs to the team or to the people who manage it."))
    app.register_error_handler(404, problem(404, "Page not found", "It may have moved, or its owner does not share it with you."))
    app.register_error_handler(413, problem(413, "File too large", "The largest file allowed is 5 MB."))

    @app.errorhandler(500)
    def broken(_error):
        if "db" in g:
            g.db.rollback()
        return "<h1>Something went wrong</h1><p>Nothing was saved. Go back and try again. The reason is in Render &gt; Logs.</p>", 500

    with app.app_context():
        db = get_db()
        create_tables(db)
        first_run(app, db)
        db.commit()
    return app


def first_run(app, db):
    from . import push
    push.private_key(db)  # the key for phone alerts is made once, before any page needs it
    for key, value in {"email": "", "phone": "", "place": "Kigali, Rwanda"}.items():
        db.run("INSERT INTO settings (key,value) VALUES (?,?) ON CONFLICT (key) DO NOTHING", key, value)
    c = app.config
    if not db.val("SELECT COUNT(*) FROM users"):
        password = c["ADMIN_PASSWORD"] or secrets.token_urlsafe(9)
        db.insert("users", username=c["ADMIN_USERNAME"], names="Ingazi Administrator", password_hash=generate_password_hash(password), must_change=1, joined_at=now(), agreed_at=now(), staff="admin checker moderator support", searchable=0)
        if not c["ADMIN_PASSWORD"]:
            print(f"\n  First sign-in: {c['ADMIN_USERNAME']}  password: {password}\n", flush=True)
    if c["DEMO_DATA"]:
        from .demo import add_demo
        real = db.val("SELECT COUNT(*) FROM users WHERE is_demo=0") > 1
        have = db.one("SELECT password_hash FROM users WHERE is_demo=1 LIMIT 1")
        if not have and not real and not db.one("SELECT 1 AS x FROM settings WHERE key='demo_erased'"):
            if not c["DEMO_PASSWORD"]:
                print("Demo people were not added: set DEMO_PASSWORD.", flush=True)
            else:
                add_demo(db, c["DEMO_PASSWORD"])
        elif have and c["DEMO_PASSWORD"] and not check_password_hash(have["password_hash"], c["DEMO_PASSWORD"]):
            db.run("UPDATE users SET password_hash=? WHERE is_demo=1", generate_password_hash(c["DEMO_PASSWORD"]))
            db.run("UPDATE sessions SET revoked_at=? WHERE revoked_at='' AND user_id IN (SELECT id FROM users WHERE is_demo=1)", now())
