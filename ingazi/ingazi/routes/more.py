"""Settings of the person, the language and colours, the team, the log, and the end of the demo."""
from flask import Blueprint, current_app, flash, g, redirect, request, session, url_for

from ..db import get_db
from ..helpers import FormError, check_log, choice, event, log, notify, now, row_id, setting, staff, text
from ..security import need, slow_down
from ..ui import a, act, card, cards, field, form, join, note, page, stack, table
from ..words import DOORS, STAFF, WHO

bp = Blueprint("more", __name__)


@bp.post("/view")
def view():
    if request.form.get("lang") in ("en", "rw"):
        session["lang"] = request.form["lang"]
    if request.form.get("theme") in ("light", "night"):
        session["theme"] = request.form["theme"]
    ref = request.referrer or ""
    return redirect(ref if ref.startswith(request.host_url) else url_for("home.index"))


@bp.post("/push/on")
@need()
def push_on():
    """This phone asks for alerts when Ingazi is closed. Five phones at most for one person."""
    from .. import push
    from ..helpers import device_name
    db, me = get_db(), g.user
    endpoint, p256dh, auth = (request.form.get(k, "").strip() for k in ("endpoint", "p256dh", "auth"))
    if not push.good_endpoint(endpoint) or len(endpoint) > 800 or not 80 <= len(p256dh) <= 100 or not 16 <= len(auth) <= 32:
        return {"ok": False, "why": "This browser gave an address Ingazi does not accept."}, 400
    try:
        push.encrypt(b"test", p256dh, auth)
    except Exception:  # noqa: BLE001 - a broken key from the browser
        return {"ok": False, "why": "This browser gave a key that does not work."}, 400
    db.run("DELETE FROM push_subs WHERE endpoint=?", endpoint)
    for old in db.all("SELECT id FROM push_subs WHERE user_id=? ORDER BY id DESC", me["id"])[4:]:
        db.run("DELETE FROM push_subs WHERE id=?", old["id"])
    db.add("push_subs", user_id=me["id"], endpoint=endpoint, p256dh=p256dh, auth=auth, device=device_name(), at=now())
    db.commit()
    return {"ok": True}


@bp.post("/push/off")
@need()
def push_off():
    db = get_db()
    db.run("DELETE FROM push_subs WHERE endpoint=? AND user_id=?", request.form.get("endpoint", ""), g.user["id"])
    db.commit()
    return {"ok": True}


@bp.get("/sw.js")
def worker():
    return current_app.send_static_file("js/sw.js")


@bp.route("/settings", methods=["GET", "POST"])
@need()
def settings():
    db, me = get_db(), g.user
    if request.method == "POST":
        email, phone = text("email", required=False, limit=120), text("phone", required=False, limit=40)
        if (email != me["email"] or phone != me["phone"]):
            if me["state"] == "protected":
                raise FormError("Email and phone cannot change while the account is protected after an attack.")
            from ..people import snapshot
            snapshot(me)
            event(me["id"], "Email or phone changed")
            db.add("notifications", user_id=me["id"], title="Your email or phone changed. Was it not you? Press here.", link=url_for("safety.attack"), tone="gold", at=now())
        db.update("users", me["id"], door=choice("door", DOORS), show_contact=choice("show_contact", WHO), email=email, phone=phone, searchable=int(bool(request.form.get("searchable"))), show_visits=int(bool(request.form.get("show_visits"))))
        flash("Saved.", "green")
        return redirect(url_for("more.settings"))
    f = lambda n, l, t="text", **k: field(n, l, t, False, me[n], **k)
    return page("Privacy", form("Who sees me", url_for("more.settings"), [f("door", "Who can see my profile", "select", options=list(DOORS.items())), f("searchable", "People can find me with search", "checkbox"), f("show_visits", "Show my name when I open a profile, and show me who opened mine", "checkbox"), f("email", "Email"), f("phone", "Phone"), f("show_contact", "Who can see my email and phone", "select", options=list(WHO.items()))], "Save", open=True),
                note(join(a("What Ingazi keeps about you", "home.privacy"), a("Muted and blocked people", "people.network"), a("My data", "safety.data")), "blue"))


@bp.get("/settings/app")
@need()
def hub():
    night, rw = session.get("theme") == "night", session.get("lang") == "rw"
    view = url_for("more.view")
    return page("Settings", table("", ["", ""], [["Language", act("English" if rw else "Ikinyarwanda", view, "ghost", lang="en" if rw else "rw")], ["Colours", act("Light" if night else "Night", view, "ghost", theme="light" if night else "night")],
                                                ["Who sees me, email and phone", a("Open", "more.settings")], ["Password", a("Change", "auth.password")], ["Suggestions", a("Open", "extras.for_you")], ["My profile", a("Edit", "people.edit")]]), dict(block="phone"))


@bp.route("/problem", methods=["GET", "POST"])
def problem():
    """Something in the app does not work. Reports about people go through the Trust centre."""
    db, me = get_db(), g.user
    if request.method == "POST":
        slow_down("problem", 5)
        db.insert("problems", user_id=me["id"] if me else None, body=text("body", "What happened", limit=2000), page=text("page", required=False, limit=200), at=now())
        notify(staff("settings"), "A problem in the app was reported", url_for("more.problems"), "gold")
        flash("Thank you. The team reads it.", "green")
        return redirect(url_for("home.index"))
    return page("Report a problem", form("What does not work?", url_for("more.problem"), [field("body", "What happened, and what did you expect?", "textarea", maxlength=2000), field("page", "On which page?", required=False, maxlength=200)], "Send", open=True),
                note("To report a person or a post, press Report on that person or post.", "blue"))


@bp.route("/problems", methods=["GET", "POST"])
@need("settings")
def problems():
    db, url = get_db(), url_for("more.problems")
    if request.method == "POST":
        db.update("problems", row_id("id", "problem", "SELECT 1 AS x FROM problems WHERE id=?"), done=1)
        return redirect(url)
    rows = db.all("SELECT p.*,u.names FROM problems p LEFT JOIN users u ON u.id=p.user_id WHERE p.done=0 ORDER BY p.id LIMIT 100")
    return page("Problems in the app", table("", ["Problem", ""], [[stack(r["body"], f"{r['names'] or 'Guest'} · {r['at']} · {r['page']}"), act("Solved", url, "green", id=r["id"])] for r in rows], "No problem waits."))


@bp.get("/apps")
def apps():
    """Other apps of the same team. The administrator writes the list on the Team page."""
    rows = [x.split("|", 1) for x in setting("apps").splitlines() if "|" in x]
    return page("Our apps", dict(block="phone"), cards("", [card(n.strip(), u.strip(), u.strip().replace("https://", "")) for n, u in rows if u.strip().startswith("https://")], "Only Ingazi for now."))


@bp.route("/team", methods=["GET", "POST"])
@need("staff")
def team():
    db, me = get_db(), g.user
    if request.method == "POST":
        do = request.form.get("do")
        if do == "erase":
            if text("word") != "ERASE":
                raise FormError("Write ERASE in capital letters.")
            erase_demo(db)
            flash("The demo is erased. Ingazi is empty and ready.", "green")
            return redirect(url_for("more.team"))
        if do == "contact":
            for k in ("email", "phone", "place"):
                db.run("UPDATE settings SET value=? WHERE key=?", text(k, required=False, limit=160), k)
            db.run("INSERT INTO settings (key,value) VALUES ('apps',?) ON CONFLICT (key) DO UPDATE SET value=excluded.value", text("apps", "Our apps", False, 2000))
            return redirect(url_for("more.team"))
        u = db.one("SELECT * FROM users WHERE username=? AND active=1", text("username").lower().lstrip("@"))
        if not u:
            raise FormError("No active member has this username.")
        roles = [r for r in request.form.getlist("roles") if r in STAFF]
        if "admin" in u["staff"].split() and "admin" not in roles and not db.one("SELECT 1 AS x FROM users WHERE active=1 AND id<>? AND staff LIKE '%admin%'", u["id"]):
            raise FormError("The network needs one administrator.")
        db.update("users", u["id"], staff=" ".join(roles))
        log(f"Team roles of @{u['username']}", " ".join(roles) or "none")
        db.add("notifications", user_id=u["id"], title="Your team roles: " + (", ".join(STAFF[r] for r in roles) or "none"), link=url_for("home.dashboard"), tone="blue", at=now())
        return redirect(url_for("more.team"))
    rows = [u for u in db.all("SELECT * FROM users WHERE staff<>'' AND active=1 ORDER BY names")]
    have = {r for u in rows for r in u["staff"].split()}
    count = {r: sum(r in u["staff"].split() for u in rows) for r in STAFF}
    demo = db.val("SELECT COUNT(*) FROM users WHERE is_demo=1")
    used = (db.val("SELECT COALESCE(SUM(size),0) FROM files") or 0) / 1e6
    whole_db = db.val("SELECT pg_database_size(current_database())") / 1e6 if db.pg else None
    space = note(f"Photos and documents use {used:.0f} MB" + (f"; the whole database uses {whole_db:.0f} MB" if whole_db is not None else "") + ". A free Render database holds 1,000 MB and stops after 30 days: make a backup before, and move to a paid database before real people depend on it.", "red" if (whole_db or used) > 800 else "gold" if (whole_db or used) > 500 else "blue")
    return page("Team", space, note("Missing: " + "; ".join(([f"no {STAFF[r].lower()}" for r in STAFF if r not in have] + (["only one moderator and no separate appeals reviewer"] if count["moderator"] + count["senior"] < 2 else [])) or ["nothing"]) + ". An appeal and the closing of an account need different people.", "gold"),
                table("People with a role", ["Person", "Roles"], [[stack(u["names"], "@" + u["username"]), ", ".join(STAFF[r] for r in u["staff"].split())] for u in rows]),
                form("Give or change roles", url_for("more.team"), [field("username", "Username"), field("roles", "Roles", "checks", False, options=list(STAFF.items()), help="Leave all empty to take every role away.")], "Save"),
                form("Contact on the public pages", url_for("more.team"), [field("do", "", "hidden", value="contact"), *[field(k, k.capitalize(), required=False, value=setting(k)) for k in ("email", "phone", "place")], field("apps", "Our apps, one on each line: Name | https://address", "textarea", False, value=setting("apps"))], "Save"),
                form("Erase the demo", url_for("more.team"), [field("do", "", "hidden", value="erase"), field("word", "Write ERASE")], "Erase", tone="red", note=f"It removes {demo} invented people, every other account except yours, and everything written during the demo. It cannot be undone.") if demo else None)


def erase_demo(db):
    from ..schema_tables import TABLES
    keep = ("settings", "users", "sessions", "audit")
    for t in reversed(TABLES):
        if t not in keep:
            db.run(f"DELETE FROM {t}")
    db.run("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE id<>?)", g.user["id"])
    db.run("DELETE FROM users WHERE id<>?", g.user["id"])
    db.update("users", g.user["id"], photo_id=None)
    db.run("INSERT INTO settings (key,value) VALUES ('demo_erased','1') ON CONFLICT (key) DO NOTHING")
    log("The demo was erased")


@bp.get("/activity")
@need("log")
def activity():
    whole, n, bad = check_log()
    rows = get_db().all("SELECT a.*,u.names FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 200")
    return page("Activity log", note(f"The log is whole: {n} entries checked." if whole else f"Attention: entry {bad} was changed or removed after it was written.", "green" if whole else "red"), table("", ["What", "Who", "When"], [[stack(r["action"], r["detail"]), r["names"] or "System", r["at"]] for r in rows], search=True))
