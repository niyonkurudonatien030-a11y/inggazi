"""The front page, the feed with an end, search, alerts and the public papers."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from .. import feed
from ..db import get_db
from ..helpers import choice, event, later, now, setting, text, today
from ..people import USER, ids, linked, walled
from ..rules import topics
from ..security import need
from ..ui import a, act, card, cards, face, form, field, join, note, outside, page, person_card, pill, posts, search_box, tabs
from ..words import ITEMS, JOBS, REASONS, RUNGS, STEPS
from .auth import demo_open

bp = Blueprint("home", __name__)


@bp.get("/")
def index():
    if g.user:
        return redirect(url_for("home.dashboard"))
    db = get_db()
    jobs = db.all("SELECT j.id,j.title,j.kind,j.place,j.pay,j.closes_on,o.name FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.status='published' AND o.hidden=0 AND j.closes_on>=? ORDER BY j.id DESC LIMIT 4", today())
    events = db.all("SELECT e.id,e.title,e.starts_at,e.place FROM events e JOIN users u ON u.id=e.by_id WHERE e.hidden=0 AND e.door='public' AND u.active=1 AND e.ends_at>=? ORDER BY e.starts_at LIMIT 3", now())
    counts = [("Members", db.val("SELECT COUNT(*) FROM users WHERE active=1 AND agreed_at<>''")), ("Posts in 7 days", db.val("SELECT COUNT(*) FROM posts WHERE hidden=0 AND at>=?", later(-7))),
              ("Open opportunities", db.val("SELECT COUNT(*) FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.status='published' AND o.hidden=0 AND j.closes_on>=?", today()))]
    return render_template("front.html", title="Ingazi", jobs=jobs, events=events, counts=counts, rows=feed.load("p.again_id IS NULL", limit=6), kinds=JOBS)


def page_no():
    raw = request.args.get("p", "1")
    return min(int(raw), 500) if raw.isascii() and raw.isdigit() and int(raw) else 1


@bp.get("/home")
@need()
def dashboard():
    db, me = get_db(), g.user
    view, n = request.args.get("view", "mine"), page_no()
    quiet = ids(r["other_id"] for r in db.all("SELECT other_id FROM blocks WHERE user_id=? AND kind='mute'", me["id"]))
    follow = {k: ids(int(r["target"]) for r in db.all("SELECT target FROM follows WHERE user_id=? AND kind=?", me["id"], k)) for k in ("person", "org")}
    mine = f"p.by_id={me['id']} OR p.by_id IN ({ids(linked())}) OR p.by_id IN ({follow['person']}) OR p.org_id IN ({follow['org']}) OR p.circle_id IN (SELECT circle_id FROM circle_people WHERE user_id={me['id']})"
    wanted = [r["target"] for r in db.all("SELECT target FROM follows WHERE user_id=? AND kind='topic' ORDER BY target", me["id"])]
    if view == "topics":
        where, params = "(" + " OR ".join(["' '||p.topics||' ' LIKE ?"] * len(wanted) or ["1=0"]) + ")", [f"% {w} %" for w in wanted]
    elif view == "all":
        where, params = "p.circle_id IS NULL", []
    else:
        view, where, params = "mine", f"({mine})", []
    rows = feed.load(f"{where} AND p.by_id NOT IN ({quiet})", *params, limit=16, page=n)
    more = url_for("home.dashboard", view=view, p=n + 1) if len(rows) > 15 else None
    rows, last = rows[:15], me["seen_feed"]
    for r in rows:
        r["new"] = bool(last) and r["at"] > last and r["by_id"] != me["id"]
    if n == 1 and view == "mine":
        db.update("users", me["id"], seen_feed=now())
    todo = [("Add a headline and a few words about you", url_for("people.edit"), not me["headline"] or not me["about"]), ("Show one project or piece of work", url_for("people.add_item"), not db.one("SELECT 1 AS x FROM items WHERE user_id=?", me["id"])), ("Connect with three people you know", url_for("people.network"), len(linked()) < 3), ("Follow topics you care about", url_for("home.dashboard", view="topics"), not wanted), ("Protect the account with two trusted people", url_for("safety.index"), db.val("SELECT COUNT(*) FROM trusted WHERE user_id=?", me["id"]) < 2)]
    todo = [t for t in todo if t[2]]
    return render_template("home.html", title="Home", view=view, n=n, rows=rows, more=more, todo=todo[:3], wanted=wanted,
                           asks=db.val("SELECT COUNT(*) FROM links WHERE b_id=? AND status='asked'", me["id"]))


@bp.post("/topics")
@need()
def follow_topics():
    db, me = get_db(), g.user
    if request.form.get("drop"):
        db.run("DELETE FROM follows WHERE user_id=? AND kind='topic' AND target=?", me["id"], request.form["drop"][:30])
    else:
        for t in topics(text("topics", "Topics", limit=200)):
            db.run("INSERT INTO follows (user_id,kind,target) VALUES (?,'topic',?) ON CONFLICT DO NOTHING", me["id"], t)
    return redirect(url_for("home.dashboard", view="topics"))


# ---------- search ----------
@bp.get("/search")
def search():
    db, q, kind = get_db(), request.args.get("q", "").strip()[:80], request.args.get("kind", "people")
    like, me, blocks = f"%{q.lower()}%", g.user, []
    raw = request.args.get("p", "1")
    n = min(int(raw), 50) if raw.isascii() and raw.isdigit() and int(raw) else 1
    off, extra = 40 * (n - 1), {"more": False}

    def take(rows):
        """40 results on a page; the 41st only says that there is a next page."""
        extra["more"] = len(rows) > 40
        return rows[:40]
    where = [("people", "People"), ("work", "Work shown"), ("jobs", "Opportunities"), ("orgs", "Organisations"), ("posts", "Posts"), ("services", "Services"), ("courses", "Courses"), ("groups", "Groups")]
    if kind not in dict(where):
        kind = "people"
    words = q.lower().split()[:6] or [""]
    each = " AND ".join(["(LOWER(u.names) LIKE ? OR u.username LIKE ? OR LOWER(u.headline) LIKE ? OR LOWER(u.place) LIKE ? OR EXISTS (SELECT 1 FROM skills s WHERE s.user_id=u.id AND LOWER(s.name) LIKE ?))"] * len(words))
    if q and kind == "people":
        doors = f"u.door='public' OR {1 if me else 0}=1 AND (u.door='members' OR u.id IN ({ids(linked())}))"
        rows = take(db.all(f"SELECT {USER} FROM users u WHERE u.active=1 AND u.state<>'closed' AND u.agreed_at<>'' AND u.searchable=1 AND u.id NOT IN ({ids(walled())}) AND ({doors}) AND {each} ORDER BY u.names LIMIT 41 OFFSET {off}", *[w for word in words for w in [f"%{word}%"] * 5]))
        blocks = [cards("People", [person_card(u) for u in rows], "Nobody was found. Names, headlines, places and skills are searched.")]
    elif q and kind == "work":
        doors = f"u.door='public' OR {1 if me else 0}=1 AND (u.door='members' OR u.id IN ({ids(linked())}))"
        rows = take(db.all(f"SELECT i.*,u.username,u.names FROM items i JOIN users u ON u.id=i.user_id WHERE u.active=1 AND u.state<>'closed' AND u.searchable=1 AND u.id NOT IN ({ids(walled())}) AND ({doors}) AND i.kind IN ('project','publication') AND (LOWER(i.title) LIKE ? OR LOWER(i.body) LIKE ?) ORDER BY i.id DESC LIMIT 41 OFFSET {off}", like, like))
        blocks = [cards("Projects and publications", [card(r["title"], url_for("people.profile", username=r["username"]), f"{ITEMS[r['kind']]} by {r['names']}", r["body"][:160]) for r in rows])]
    elif q and kind == "jobs":
        from .jobs import job_card
        blocks = [cards("Opportunities", [job_card(j) for j in take(db.all(f"SELECT j.*,o.name AS org,o.status AS org_status,o.personal AS org_personal FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.status='published' AND j.closes_on>=? AND (LOWER(j.title) LIKE ? OR LOWER(j.skills) LIKE ? OR LOWER(j.place) LIKE ? OR LOWER(o.name) LIKE ?) ORDER BY j.id DESC LIMIT 41 OFFSET {off}", today(), *[like] * 4))])]
    elif q and kind == "orgs":
        from .jobs import org_card
        blocks = [cards("Organisations", [org_card(o) for o in take(db.all(f"SELECT * FROM orgs WHERE hidden=0 AND personal=0 AND (LOWER(name) LIKE ? OR LOWER(about) LIKE ?) ORDER BY name LIMIT 41 OFFSET {off}", like, like))])]
    elif q and kind == "posts":
        found = feed.load("LOWER(p.body) LIKE ? OR LOWER(p.title) LIKE ? OR ' '||p.topics||' ' LIKE ?", like, like, f"% {q.lower().lstrip('#')} %", limit=31, page=n)
        extra["more"] = len(found) > 30
        blocks = [posts(found[:30])]
    elif q and kind in ("services", "courses", "groups"):
        sql, link = {"services": (f"SELECT s.id,s.title,s.about,u.names AS sub FROM services s JOIN users u ON u.id=s.user_id WHERE s.hidden=0 AND u.active=1 AND (LOWER(s.title) LIKE ? OR LOWER(s.about) LIKE ?) LIMIT 41 OFFSET {off}", "places.service"),
                     "courses": (f"SELECT c.id,c.title,c.about,u.names AS sub FROM courses c JOIN users u ON u.id=c.by_id WHERE c.hidden=0 AND c.status='open' AND (LOWER(c.title) LIKE ? OR LOWER(c.about) LIKE ?) LIMIT 41 OFFSET {off}", "places.course"),
                     "groups": (f"SELECT id,name AS title,about,'' AS sub FROM circles WHERE hidden=0 AND (LOWER(name) LIKE ? OR LOWER(about) LIKE ?) LIMIT 41 OFFSET {off}", "places.circle")}[kind]
        blocks = [cards(dict(where)[kind], [card(r["title"], url_for(link, row=r["id"]), r["sub"], r["about"][:160]) for r in take(db.all(sql, like, like))])]
    if blocks and blocks[0].get("block") == "cards":
        blocks[0]["more"] = url_for("home.search", q=q, kind=kind, p=n + 1) if extra["more"] else None
    elif extra["more"]:
        blocks.append(note(a("More results", "home.search", q=q, kind=kind, p=n + 1), "blue"))
    if n > 1:
        blocks.insert(0, note(a("Back to the first results", "home.search", q=q, kind=kind), "blue"))
    return page("Search", search_box(q, "Name, skill, place or word", where, kind), *blocks, None if q else note("Search shows results by name or date. Nobody can pay to appear first.", "green"))


# ---------- alerts ----------
@bp.get("/alerts")
@need()
def alerts():
    db, me = get_db(), g.user
    rows = db.all("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 60", me["id"])
    db.run("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_read=0", me["id"])
    return page("Notifications", dict(block="feed", rows=rows), dict(block="phone"))


@bp.get("/api/unread")
@need()
def unread():
    from ..menu import badges
    from .calls import ringing
    return {**badges(g.user), "ring": ringing(g.user["id"])}


# ---------- public papers ----------
@bp.get("/about")
def about():
    return redirect(url_for("home.index"))  # the story page is gone; old links still arrive somewhere


@bp.get("/app")
def app():
    """How to put Ingazi on this phone or computer, for browsers that cannot do it with one press."""
    return render_template("app.html", title="Download the app")


@bp.get("/terms")
def terms():
    return render_template("terms.html", title="User agreement and terms of use")


@bp.get("/menu")
@need()
def menu_page():
    """The menu as a page, for a phone where the script did not load."""
    return render_template("menu_page.html", title="Menu")


@bp.get("/rules")
def rules():
    return render_template("rules.html", title="The rules", reasons=REASONS, steps=STEPS, rungs=RUNGS)


@bp.get("/privacy")
def privacy():
    return render_template("privacy.html", title="Privacy")


@bp.get("/help")
def help_page():
    return render_template("help.html", title="Help")
