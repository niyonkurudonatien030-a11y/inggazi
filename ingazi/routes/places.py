"""Groups, events, courses with certificates, and services with honest reviews."""
import secrets

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for

from ..access import sellable
from .. import feed
from ..db import get_db
from ..helpers import FormError, choice, file_of, log, moment, notify, now, row_id, save_file, text, today, web_link, whole
from ..people import USER, door_open, ids, linked, reachable, walled
from ..rules import signs
from ..security import may_reach, need
from ..ui import a, act, card, cards, face, field, form, join, note, options, outside, page, person_card, pill, posts, stack, table, who
from ..words import CIRCLE_DOORS, DISCLOSE, DOORS, POSTS

from .. import places_filter

bp = Blueprint("places", __name__)


# ---------- groups ----------
@bp.route("/groups", methods=["GET", "POST"])
@sellable("group", "Open a group", "POST")
@need()
def circles():
    db, me = get_db(), g.user
    if request.method == "POST":
        may_reach()
        cid = db.insert("circles", name=text("name", "Name", limit=100), about=text("about", "What it is for", limit=1500), rules=text("rules", "Rules", False, 2000), door=choice("door", CIRCLE_DOORS, "who may enter"), at=now())
        db.add("circle_people", circle_id=cid, user_id=me["id"], role="moderator")
        return redirect(url_for("places.circle", row=cid))
    rows = db.all("SELECT c.*,(SELECT COUNT(*) FROM circle_people p WHERE p.circle_id=c.id AND p.role<>'asked') AS n,(SELECT role FROM circle_people p WHERE p.circle_id=c.id AND p.user_id=?) AS role FROM circles c WHERE c.hidden=0 ORDER BY c.name", me["id"])
    show = lambda r: card(r["name"], url_for("places.circle", row=r["id"]), f"{r['n']} people", r["about"][:140], pills=[pill("You are in", "green")] if r["role"] in ("member", "moderator") else [])
    return page("Groups", cards("My groups", [show(r) for r in rows if r["role"]]) if any(r["role"] for r in rows) else None, cards("Other groups", [show(r) for r in rows if not r["role"]]),
                form("Open a group", url_for("places.circles"), [field("name", "Name", maxlength=100), field("about", "What it is for", "textarea"), field("rules", "Rules of this group", "textarea", False), field("door", "Who may enter", "select", options=list(CIRCLE_DOORS.items()))], "Open"))


@bp.route("/groups/<int:row>", methods=["GET", "POST"])
@need()
def circle(row):
    db, me = get_db(), g.user
    c = db.one("SELECT * FROM circles WHERE id=? AND hidden=0", row) or abort(404)
    role = db.val("SELECT role FROM circle_people WHERE circle_id=? AND user_id=?", row, me["id"])
    url = url_for("places.circle", row=row)
    mods = [r["user_id"] for r in db.all("SELECT user_id FROM circle_people WHERE circle_id=? AND role='moderator'", row)]
    if request.method == "POST":
        do = request.form.get("do")
        if do == "enter" and not role:
            db.add("circle_people", circle_id=row, user_id=me["id"], role="member" if c["door"] == "open" else "asked")
            if c["door"] != "open":
                notify(mods, f"{me['names']} asks to enter {c['name']}", url, "gold")
        elif do == "leave" and role:
            if role == "moderator" and len(mods) == 1 and db.val("SELECT COUNT(*) FROM circle_people WHERE circle_id=? AND role='member'", row):
                raise FormError("Give the moderator role to another member first.")
            db.run("DELETE FROM circle_people WHERE circle_id=? AND user_id=?", row, me["id"])
            return redirect(url_for("places.circles"))
        elif role == "moderator" and do in ("in", "out", "moderator"):
            uid = row_id("id", "person", "SELECT 1 AS x FROM circle_people WHERE user_id=? AND circle_id=?", row)
            if do == "out":
                db.run("DELETE FROM circle_people WHERE circle_id=? AND user_id=? AND role<>'moderator'", row, uid)
            else:
                db.run("UPDATE circle_people SET role=? WHERE circle_id=? AND user_id=?", "member" if do == "in" else "moderator", row, uid)
                notify([uid], f"{c['name']}: " + ("you are in" if do == "in" else "you are a moderator"), url, "green")
        elif role == "moderator" and do == "hide":
            pid = row_id("id", "post", "SELECT 1 AS x FROM posts WHERE id=? AND circle_id=?", row)
            db.update("posts", pid, hidden=1)
            notify([db.val("SELECT by_id FROM posts WHERE id=?", pid)], f"A moderator of {c['name']} removed your post: {text('reason', 'Reason', limit=200)}", url, "gold")
        else:
            abort(403)
        return redirect(url)
    inside = role in ("member", "moderator")
    people = db.all(f"SELECT {USER},p.role FROM circle_people p JOIN users u ON u.id=p.user_id WHERE p.circle_id=? AND u.active=1 ORDER BY u.names", row)
    waiting = [p for p in people if p["role"] == "asked"]
    shown = feed.load("p.circle_id=?", row, limit=40) if inside else []
    return page(c["name"], dict(block="text", title="", body=c["about"] + ("\n\nRules: " + c["rules"] if c["rules"] else "")), note("A moderator will answer you.", "gold") if role == "asked" else None if inside else note(act("Enter this group" if c["door"] == "open" else "Ask to enter", url, "green", do="enter"), "green"),
                table("They ask to enter", ["", ""], [[join(who(p)), join(act("Accept", url, "green", do="in", id=p["id"]), act("No", url, "ghost", do="out", id=p["id"]))] for p in waiting]) if role == "moderator" and waiting else None,
                form("Write in this group", url_for("posts.write"), [field("circle_id", "", "hidden", value=row), field("kind", "Type", "select", options=[(k, v) for k, v in POSTS.items() if k != "poll"]), field("title", "Title", required=False), field("body", "Your words", "textarea"), field("link", "Link", "url", False), field("file", "Photos, video, audio or document", "file", False, multiple="multiple", accept="image/*,video/*,audio/*,.pdf,.docx,.xlsx,.pptx,.txt"), field("disclose", "Your interest", "select", options=[(k, v) for k, v in DISCLOSE.items() if k != "paid"])], "Publish") if inside else None,
                posts(shown, "No post yet.") if inside else None,
                form("Remove a post", url, [field("do", "", "hidden", value="hide"), field("id", "Post", "select", options=[(p["id"], f"{p['names']}: {(p['title'] or p['body'])[:50]}") for p in shown]), field("reason", "Reason, sent to the writer")], "Remove", tone="red") if role == "moderator" and shown else None,
                table("People", ["", ""], [[join(who(p), pill("Moderator", "green") if p["role"] == "moderator" else ""), join(act("Make moderator", url, "ghost", do="moderator", id=p["id"]), act("Remove", url, "ghost", do="out", id=p["id"])) if role == "moderator" and p["role"] == "member" else ""] for p in people if p["role"] != "asked"]) if inside else None,
                note(join(act("Leave", url, "ghost", do="leave") if role else "", a("Report this group", "trust.report", kind="circle", target=row)), "blue"))


# ---------- events ----------
@bp.route("/events", methods=["GET", "POST"])
@sellable("event", "Plan an event", "POST")
def events():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        starts, ends = moment("starts_at", "Start"), moment("ends_at", "End")
        if ends <= starts or starts < now():
            raise FormError("The event must start in the future and end after its start.")
        link = web_link("link")
        if not link and request.form.get("online"):
            link = "https://meet.jit.si/ingazi-" + secrets.token_hex(8)
        place = text("place", required=False, limit=160)
        if not link and not place:
            raise FormError("Give a place, a link, or ask for an online room.")
        eid = db.insert("events", by_id=me["id"], title=text("title", limit=160), about=text("about", "What will happen", limit=4000), starts_at=starts, ends_at=ends, place=place, link=link, door=choice("door", ("public", "members")), price=text("price", "Cost", False, 80), at=now())
        db.add("goers", event_id=eid, user_id=me["id"])
        return redirect(url_for("places.event", row=eid))
    rows = db.all(f"SELECT e.*,u.names FROM events e JOIN users u ON u.id=e.by_id WHERE e.hidden=0 AND u.active=1 AND e.ends_at>=? AND e.by_id NOT IN ({ids(walled())})" + ("" if me else " AND e.door='public'") + " ORDER BY e.starts_at LIMIT 60", now())
    return page("Events", cards("", [card(e["title"], url_for("places.event", row=e["id"]), f"{e['starts_at']} · {e['place'] or 'Online'}", e["about"][:140], small="By " + e["names"] + (" · " + e["price"] if e["price"] else " · free")) for e in rows], "No event is planned."),
                form("Plan an event", url_for("places.events"), [field("title", "Title", maxlength=160), field("about", "What will happen, and for whom", "textarea"), field("starts_at", "Start", "datetime-local"), field("ends_at", "End", "datetime-local"), field("place", "Place", required=False), field("link", "Link of the online meeting", "url", False), field("online", "Make an online room for me (Jitsi)", "checkbox", False), field("price", "Cost", required=False, help="Empty when it is free."), field("door", "Who can see it", "select", options=[("members", "Members"), ("public", "Everyone")])], "Publish") if me else None)


def the_event(row):
    e = get_db().one("SELECT e.*,u.names,u.username,u.active FROM events e JOIN users u ON u.id=e.by_id WHERE e.id=? AND e.hidden=0", row)
    if not e or not e["active"] or e["by_id"] in walled() or e["door"] != "public" and not g.user:
        abort(404)
    return e


@bp.route("/events/<int:row>", methods=["GET", "POST"])
def event(row):
    db, me, e = get_db(), g.user, the_event(row)
    url = url_for("places.event", row=row)
    going = me and db.one("SELECT 1 AS x FROM goers WHERE event_id=? AND user_id=?", row, me["id"])
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        if request.form.get("do") == "cancel" and e["by_id"] == me["id"]:
            db.update("events", row, hidden=1)
            notify([r["user_id"] for r in db.all("SELECT user_id FROM goers WHERE event_id=?", row)], f"Cancelled: {e['title']}", url_for("places.events"), "red")
            return redirect(url_for("places.events"))
        if going:
            db.run("DELETE FROM goers WHERE event_id=? AND user_id=?", row, me["id"])
        else:
            db.add("goers", event_id=row, user_id=me["id"])
            notify([e["by_id"]], f"{me['names']} comes to {e['title']}", url, "green")
        return redirect(url)
    friends = db.all(f"SELECT {USER} FROM goers x JOIN users u ON u.id=x.user_id WHERE x.event_id=? AND u.active=1 AND (u.id IN ({ids(linked())}) OR ?=?) ORDER BY u.names", row, e["by_id"], me["id"]) if me else []
    return page(e["title"], table("", ["", ""], [["When", f"{e['starts_at']} to {e['ends_at']} (Kigali)"], ["Place", e["place"] or "Online"], ["Cost", e["price"] or "Free"], ["By", join(who(e))], *([["Online room", outside("Open the room", e["link"])]] if e["link"] and going else [])]), dict(block="text", title="", body=e["about"]),
                note(join(act("I cannot come" if going else "I come", url, "ghost" if going else "green", do="go"), a("Add to my calendar", "places.event_file", row=row), act("Cancel the event", url, "red", confirm="Cancel this event?", do="cancel") if e["by_id"] == me["id"] else a("Report", "trust.report", kind="event", target=row)), "blue") if me else note(a("Sign in to come", "auth.login"), "blue"),
                cards("People who come" if e["by_id"] == (me or {}).get("id") else "People you know who come", [person_card(u) for u in friends]) if friends else None)


@bp.get("/events/<int:row>.ics")
def event_file(row):
    e = the_event(row)
    from datetime import datetime, timedelta
    t = lambda s: (datetime.strptime(s, "%Y-%m-%d %H:%M") - timedelta(hours=2)).strftime("%Y%m%dT%H%M00Z")
    c = lambda s: s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")
    return Response("\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Ingazi//EN", "BEGIN:VEVENT", f"UID:event-{row}@ingazi", f"DTSTAMP:{t(now())}", f"DTSTART:{t(e['starts_at'])}", f"DTEND:{t(e['ends_at'])}", f"SUMMARY:{c(e['title'])}", f"LOCATION:{c(e['place'] or 'Online')}", "END:VEVENT", "END:VCALENDAR", ""]), mimetype="text/calendar", headers={"Content-Disposition": f'attachment; filename="event-{row}.ics"'})


# ---------- courses ----------
@bp.route("/courses", methods=["GET", "POST"])
@sellable("course", "Teach a course", "POST")
def courses():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        cid = db.insert("courses", by_id=me["id"], title=text("title", limit=160), about=text("about", "What people learn", limit=3000), skill=text("skill", limit=60), hours=whole("hours", "Hours", 1, 500), at=now())
        return redirect(url_for("places.course", row=cid))
    rows = db.all("SELECT c.*,u.names,(SELECT COUNT(*) FROM lessons l WHERE l.course_id=c.id) AS n FROM courses c JOIN users u ON u.id=c.by_id WHERE c.hidden=0 AND u.active=1 AND (c.status='open' OR c.by_id=?) ORDER BY c.title", me["id"] if me else 0)
    return page("Courses", note("Courses are free. A certificate puts evidence under the skill on your profile.", "green"), cards("", [card(c["title"], url_for("places.course", row=c["id"]), f"By {c['names']}", c["about"][:140], small=f"{c['n']} lessons · {c['hours']} hours · {c['skill']}", pills=[pill("Draft", "gold")] if c["status"] == "draft" else []) for c in rows], "No course yet. Teach the first one."),
                form("Teach a course", url_for("places.courses"), [field("title", "Title", maxlength=160), field("about", "What people learn", "textarea"), field("skill", "Skill it shows", maxlength=60), field("hours", "Hours of work", "number", min=1)], "Start") if me else None)


def the_course(row):
    c = get_db().one("SELECT c.*,u.names,u.username FROM courses c JOIN users u ON u.id=c.by_id WHERE c.id=? AND c.hidden=0 AND u.active=1", row)
    if not c or c["status"] != "open" and (not g.user or g.user["id"] != c["by_id"]):
        abort(404)
    return c


@bp.route("/courses/<int:row>", methods=["GET", "POST"])
def course(row):
    db, me, c = get_db(), g.user, the_course(row)
    own, url = me and c["by_id"] == me["id"], url_for("places.course", row=row)
    if request.method == "POST":
        if not own:
            abort(403)
        if request.form.get("do") == "open":
            if db.val("SELECT COUNT(*) FROM lessons WHERE course_id=?", row) < 2:
                raise FormError("Write at least two lessons first.")
            db.update("courses", row, status="open")
        else:
            if db.one("SELECT 1 AS x FROM certificates WHERE course_id=?", row):
                raise FormError("People already have certificates, so the lessons cannot change. Make a new course.")
            lines = [x.strip() for x in text("choices", "Answers", limit=600).splitlines() if x.strip()]
            if not 2 <= len(lines) <= 5 or len(set(lines)) != len(lines):
                raise FormError("Write 2 to 5 different answers, one on each line, the correct one first.")
            spot = secrets.randbelow(len(lines))  # the correct answer moves to a random place
            lines.insert(spot, lines.pop(0))
            db.insert("lessons", course_id=row, title=text("title", limit=160), body=text("body", "Lesson", limit=20000), link=web_link("link"), question=text("question", limit=400), choices="\n".join(lines), correct=spot)
        return redirect(url)
    lessons = db.all("SELECT l.*,(SELECT 1 FROM passed p WHERE p.lesson_id=l.id AND p.user_id=?) AS ok FROM lessons l WHERE l.course_id=? ORDER BY l.id", me["id"] if me else 0, row)
    cert = me and db.one("SELECT code FROM certificates WHERE course_id=? AND user_id=?", row, me["id"])
    return page(c["title"], dict(block="text", title="", body=c["about"]), note(join("Your certificate is ready.", a("Open it", "places.certificate", code=cert["code"])), "green") if cert else None,
                table("Lessons", ["Lesson", ""], [[a(f"{n}. {x['title']}", "places.lesson", row=x["id"]), pill("Passed", "green") if x["ok"] else ""] for n, x in enumerate(lessons, 1)], "No lesson yet."),
                form("Add a lesson", url, [field("title", "Title"), field("body", "Lesson", "textarea"), field("link", "Video or page", "url", False), field("question", "One question about it"), field("choices", "Answers, one on each line. Write the correct one first", "textarea")], "Add", tone="green") if own else None,
                note(act("Open the course for everyone", url, "green", do="open"), "gold") if own and c["status"] == "draft" else note(a("Report this course", "trust.report", kind="course", target=row), "blue") if me and not own else None, sub=f"By {c['names']} · {c['hours']} hours · shows the skill {c['skill']}")


@bp.route("/lessons/<int:row>", methods=["GET", "POST"])
def lesson(row):
    db, me = get_db(), g.user
    x = db.one("SELECT * FROM lessons WHERE id=?", row) or abort(404)
    c = the_course(x["course_id"])
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        if request.form.get("answer") != str(x["correct"]):
            raise FormError("Not this one. Read the lesson again and try once more.")
        db.run("INSERT INTO passed (lesson_id,user_id,at) VALUES (?,?,?) ON CONFLICT DO NOTHING", row, me["id"], now())
        after = db.one("SELECT id FROM lessons l WHERE course_id=? AND NOT EXISTS (SELECT 1 FROM passed p WHERE p.lesson_id=l.id AND p.user_id=?) ORDER BY id LIMIT 1", c["id"], me["id"])
        if after:
            flash("Correct.", "green")
            return redirect(url_for("places.lesson", row=after["id"]))
        if me["id"] != c["by_id"] and not db.one("SELECT 1 AS x FROM certificates WHERE course_id=? AND user_id=?", c["id"], me["id"]):
            db.insert("certificates", code="ING-" + secrets.token_hex(5).upper(), course_id=c["id"], user_id=me["id"], on_date=today())
            s = next((s for s in db.all("SELECT id,name FROM skills WHERE user_id=?", me["id"]) if s["name"].lower() == c["skill"].lower()), None)
            db.insert("proofs", skill_id=s["id"] if s else db.insert("skills", user_id=me["id"], name=c["skill"]), kind="course", words=c["title"], at=now())
            flash("Correct, and the course is finished. Your certificate is ready.", "green")
        return redirect(url_for("places.course", row=c["id"]))
    return page(x["title"], dict(block="text", title="", body=x["body"]), note(outside("Open the video or page", x["link"]), "blue") if x["link"] else None,
                form(x["question"], url_for("places.lesson", row=row), [field("answer", "Your answer", "select", options=[("", "Choose")] + list(enumerate(x["choices"].split("\n"))))], "Answer", open=True, tone="green") if me else note(a("Sign in to answer and receive a certificate", "auth.login"), "blue"), actions=[(c["title"], url_for("places.course", row=c["id"]))])


@bp.get("/certificate/<code>")
def certificate(code):
    r = get_db().one("SELECT x.*,c.title,c.hours,c.skill,t.names AS teacher,u.names FROM certificates x JOIN courses c ON c.id=x.course_id JOIN users t ON t.id=c.by_id JOIN users u ON u.id=x.user_id WHERE x.code=? AND u.active=1", code.upper()) or abort(404)
    return render_template("certificate.html", title="Certificate", r=r)


# ---------- services ----------
@bp.route("/services", methods=["GET", "POST"])
@sellable("service", "Offer a service", "POST")
def services():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        new = dict(title=text("title", limit=140), about=text("about", "What you do", limit=2500), price=text("price", limit=120), place=text("place", required=False, limit=120))
        if signs(*new.values()):
            raise FormError("This text has a warning sign: it " + signs(*new.values())[0] + ". Change it first.")
        from .market import page_choice
        sid = db.insert("services", user_id=me["id"], org_id=page_choice(), hours=text("hours", "When", False, 120), at=now(), **new)
        save_file("service", sid, images_only=True)
        return redirect(url_for("places.service", row=sid))
    q, place = request.args.get("q", "").strip()[:60], places_filter.chosen()
    where, params = places_filter.clauses(place, "s.place")
    if q:
        where.append("(LOWER(s.title) LIKE ? OR LOWER(s.about) LIKE ?)")
        params += [f"%{q.lower()}%"] * 2
    extra = "".join(" AND " + w for w in where)
    from .market import _my_pages
    mine = _my_pages() if me else []
    rows = db.all(f"SELECT s.*,(SELECT name FROM orgs x WHERE x.id=s.org_id AND x.hidden=0) AS org,u.names,u.photo_id,u.id AS uid,(SELECT COUNT(*) FROM orders o WHERE o.service_id=s.id AND o.status='done') AS n,(SELECT COUNT(*) FROM orders o WHERE o.service_id=s.id AND o.again='yes') AS yes FROM services s JOIN users u ON u.id=s.user_id WHERE s.hidden=0 AND u.active=1 AND u.state='normal' AND s.user_id NOT IN ({ids(walled())}) {extra} ORDER BY (s.featured_until>=?) DESC, s.id DESC LIMIT 100", *params, today())
    work = db.all("SELECT o.*,s.title,c.names AS client,p.names AS provider FROM orders o JOIN services s ON s.id=o.service_id JOIN users c ON c.id=o.client_id JOIN users p ON p.id=s.user_id WHERE o.client_id=? OR s.user_id=? ORDER BY o.id DESC LIMIT 30", me["id"], me["id"]) if me else []
    return page("Services", places_filter.block(place, q), cards("", [card(r["title"], url_for("places.service", row=r["id"]), f"{r['org'] or r['names']} · {r['price']}", r["about"][:140], face({"photo_id": r["photo_id"], "names": r["names"], "id": r["uid"]}), small=(f"{r['yes']} of {r['n']} clients would ask again" if r["n"] else "No finished work yet") + (f" · {r['place']}" if r["place"] else "") + (" · Featured (paid)" if r["featured_until"] >= today() else "")) for r in rows], "No service yet."),
                table("My agreements", ["Work", "Status"], [[stack(a(o["title"], "places.service", row=o["service_id"]), f"{o['client']} and {o['provider']}"), pill(o["status"])] for o in work]) if work else None,
                note(join("A Page shows your services, your posts and your work together, and it can publish work to hire a team.", a("My Pages", "jobs.my_pages")), "blue") if me and not mine else None,
                form("Offer a service", url_for("places.services"), [field("title", "Title", maxlength=140, help="Example: I repair inverters and solar systems"), field("about", "What you do, and what you do not do", "textarea"), field("price", "Price", help="An amount or a clear way to count it."), field("place", "Where", required=False), field("hours", "When", required=False, maxlength=120, help="Example: Monday to Saturday, 8:00 to 17:00"), field("file", "Photo of your work", "file", False, accept="image/*"), field("org_id", "Who offers it", "select", False, request.args.get("org", ""), [("", "Myself")] + [(o["id"], o["name"]) for o in mine])], "Publish", open=bool(request.args.get("org"))) if me else note(a("Sign in to offer a service", "auth.login"), "blue"))


@bp.route("/services/<int:row>", methods=["GET", "POST"])
def service(row):
    from .extras import rating_blocks
    """A review exists only when both people say that the work happened."""
    db, me = get_db(), g.user
    s = db.one("SELECT s.*,(SELECT name FROM orgs x WHERE x.id=s.org_id AND x.hidden=0) AS org,u.names,u.username,u.active FROM services s JOIN users u ON u.id=s.user_id WHERE s.id=? AND s.hidden=0", row)
    if not s or not s["active"] or s["user_id"] in walled():
        abort(404)
    own, url = bool(me) and s["user_id"] == me["id"], url_for("places.service", row=row)
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        do = choice("do", ("ask", "accept", "decline", "finish", "done", "reply", "stop"))
        if do == "ask":
            if own or not reachable(s["user_id"]):
                abort(403)
            if s["user_id"] not in linked():
                may_reach()
            if db.one("SELECT 1 AS x FROM orders WHERE service_id=? AND client_id=? AND status IN ('asked','agreed','finished')", row, me["id"]):
                raise FormError("You already have an open request here.")
            db.insert("orders", service_id=row, client_id=me["id"], body=text("body", "What you need", limit=2000), at=now())
            notify([s["user_id"]], f"{me['names']} asks for your service", url, "gold")
        elif do == "stop" and own:
            db.update("services", row, hidden=1)
            return redirect(url_for("places.services"))
        else:
            o = db.one("SELECT * FROM orders WHERE id=?", row_id("id", "request", "SELECT 1 AS x FROM orders WHERE id=? AND service_id=?", row))
            steps = {"accept": ("asked", "agreed", own), "decline": ("asked", "declined", own), "finish": ("agreed", "finished", own), "done": ("finished", "done", o["client_id"] == me["id"])}
            if do == "reply":
                if not own or o["reply"] or not o["review"]:
                    abort(403)
                db.update("orders", o["id"], reply=text("body", "Reply", limit=800))
            else:
                old, new, right = steps[do]
                if not right:
                    abort(403)
                more = dict(review=text("body", "Your review", limit=1200), again=choice("again", ("yes", "no"), "would you ask again")) if do == "done" else {}
                if not db.move("orders", o["id"], old, new, **more):
                    raise FormError("This step is not possible now.")
                notify([o["client_id"] if own else s["user_id"]], f"{s['title']}: {new}", url, "green")
        return redirect(url)
    orders = db.all("SELECT o.*,u.names,u.username FROM orders o JOIN users u ON u.id=o.client_id WHERE o.service_id=? AND (o.client_id=? OR ?=?) ORDER BY o.id DESC", row, me["id"], s["user_id"], me["id"]) if me else []
    done = db.all("SELECT o.*,u.names FROM orders o JOIN users u ON u.id=o.client_id WHERE o.service_id=? AND o.status='done' ORDER BY o.id DESC", row)
    blocks = []
    for o in orders:
        hid = field("id", "", "hidden", value=o["id"])
        if own and o["status"] in ("asked", "agreed"):
            blocks.append(note(join(o["names"] + ": " + o["body"], *((act("Accept", url, "green", do="accept", id=o["id"]), act("Decline", url, "ghost", do="decline", id=o["id"])) if o["status"] == "asked" else (act("The work is finished", url, "green", do="finish", id=o["id"]),))), "gold"))
        elif o["client_id"] == me["id"] and o["status"] == "finished":
            blocks.append(form("The work is finished. How was it?", url, [field("do", "", "hidden", value="done"), hid, field("again", "Would you ask this person again?", "select", options=[("", "Choose"), ("yes", "Yes"), ("no", "No")]), field("body", "What was good, and what can be better?", "textarea")], "Confirm and publish the review", open=True, tone="green"))
        elif o["client_id"] == me["id"] and o["status"] != "done":
            blocks.append(note(join("Your request:", pill(o["status"])), "blue"))
    return page(s["title"], dict(block="photos", rows=[url_for("files.show", file_id=pic["id"])], title=s["title"]) if (pic := file_of("service", row)) else None, table("", ["", ""], [["By", join(a(s["org"], "jobs.org", org_id=s["org_id"]) if s["org"] else "", who(s))], ["Price", s["price"]], ["Where", s["place"] or "Ask"], ["When", s["hours"] or "Ask"]]), dict(block="text", title="", body=s["about"]), *blocks,
                note(a("Sign in to ask for this service", "auth.login"), "blue") if not me else None if own else form("Ask for this service", url, [field("do", "", "hidden", value="ask"), field("body", "What you need, where and when", "textarea")], "Send", note="Ingazi does not hold money. Agree on the price in writing, and pay after you see the work."),
                table("Reviews from finished work", ["Client", "Review"], [[stack(r["names"], "Would ask again" if r["again"] == "yes" else "Would not ask again"), r["review"] + (f"\n\nAnswer: {r['reply']}" if r["reply"] else "")] for r in done], "No finished work yet. A review needs real work that both people confirmed."),
                *[form(f"Answer the review of {r['names']}", url, [field("do", "", "hidden", value="reply"), field("id", "", "hidden", value=r["id"]), field("body", "Your answer", "textarea")], "Publish") for r in done if own and not r["reply"]],
                *rating_blocks("service", row, own),
                note(join(act("Save or unsave", url_for("extras.save", kind="service", target=row), "ghost"), act("Stop offering this", url, "ghost", do="stop") if own else a("Report this service", "trust.report", kind="service", target=row)), "blue") if me else None)
