"""Profiles with evidence, and a network where every connection says why."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .. import access, bonds, feed
from ..db import get_db
from ..helpers import FormError, choice, day, event, file_of, later, notify, now, row_id, save_file, text, today, web_link
from ..people import USER, door_open, ids, linked, me_id, person, reachable, rung, snapshot, walled
from ..rules import topics
from ..security import can, may_reach, need
from ..ui import a, act, card, cards, face, field, form, join, note, options, page, person_card, pill, posts, stack, stats, table, tabs, who
from ..words import DOORS, ITEMS, LIKES, LIMITS, PURPOSES, REAL, RELATIONS, RUNGS, WAYS, WHO

bp = Blueprint("people", __name__)


def profile_data(u):
    db = get_db()
    items = db.all("SELECT i.*,o.name AS org,o.status AS org_status FROM items i LEFT JOIN orgs o ON o.id=i.org_id WHERE i.user_id=? ORDER BY CASE WHEN i.ends='' THEN 0 ELSE 1 END, i.ends DESC, i.starts DESC, i.id DESC", u["id"])
    for i in items:
        i["file"] = file_of("item", i["id"])
    skills = db.all("SELECT * FROM skills WHERE user_id=? ORDER BY id", u["id"])
    for s in skills:
        s["rung"] = rung(s["id"])
        s["proofs"] = db.all("SELECT p.kind,p.words,p.by_id,u.names,u.username,i.title FROM proofs p LEFT JOIN users u ON u.id=p.by_id LEFT JOIN items i ON i.id=p.item_id WHERE p.skill_id=? ORDER BY p.id", s["id"])
    skills.sort(key=lambda s: -s["rung"])
    letters = db.all(f"SELECT l.id,l.body,l.relation,l.at,{USER.replace('u.id', 'u.id AS uid')} FROM letters l JOIN users u ON u.id=l.by_id WHERE l.user_id=? AND l.status='shown' AND u.active=1 ORDER BY l.id DESC", u["id"])
    return dict(items={k: [i for i in items if i["kind"] == k] for k in ITEMS}, skills=skills, letters=letters)


def numbers(uid):
    db = get_db()
    return dict(links=len(linked(uid)), followers=db.val("SELECT COUNT(*) FROM follows f JOIN users u ON u.id=f.user_id WHERE f.kind='person' AND f.target=? AND u.active=1", str(uid)), posts=db.val(f"SELECT COUNT(*) FROM posts p JOIN users u ON u.id=p.by_id WHERE p.by_id=? AND p.circle_id IS NULL AND {feed.visible()}", uid))


@bp.get("/me")
@need()
def mine():
    return redirect(url_for("people.profile", username=g.user["username"]))


@bp.get("/p/<username>")
def profile(username):
    u, db, me = person(username), get_db(), g.user
    own = me and me["id"] == u["id"]
    if not door_open(u["id"], u["door"]):
        if not me:
            return redirect(url_for("auth.login"))
        return render_template("profile_closed.html", title=u["names"], u=u, link=link_of(u["id"]))
    if me and not own:
        db.run("INSERT INTO visits (user_id,visitor_id,on_date) VALUES (?,?,?) ON CONFLICT DO NOTHING", u["id"], me["id"], today())
    link = link_of(u["id"]) if me and not own else None
    shared = [db.one(f"SELECT {USER} FROM users u WHERE u.id=?", x) for x in sorted(linked() & linked(u["id"]))[:6]] if me and not own else []
    contact = own or me and (u["show_contact"] == "members" or u["show_contact"] == "links" and u["id"] in linked())
    opened = u["open_to"] and (own or me and (u["open_who"] == "members" or u["open_who"] == "links" and u["id"] in linked()))
    visitors = None
    if own and u["show_visits"]:
        visitors = db.all(f"SELECT DISTINCT {USER} FROM visits v JOIN users u ON u.id=v.visitor_id WHERE v.user_id=? AND v.on_date>=? AND u.show_visits=1 AND u.active=1 ORDER BY u.names LIMIT 30", u["id"], later(-30))
    from ..ui import og
    if u["door"] == "public" and u["searchable"]:
        og(" · ".join(x for x in (u["headline"], u["place"]) if x) or "A member of Ingazi", url_for("files.show", file_id=u["photo_id"], _external=True) if u["photo_id"] else "", "profile")
    else:
        og("A member of Ingazi.")
    return render_template("profile.html", title=u["names"], u=u, own=own, link=link, shared=shared, contact=contact, opened=opened, visitors=visitors, relations=RELATIONS, ways=WAYS, who_sees=WHO, rungs=RUNGS, numbers=numbers(u["id"]), weblinks=db.all("SELECT * FROM user_links WHERE user_id=? ORDER BY id", u["id"]), kinds=ITEMS, purposes=PURPOSES,
                           posts=feed.load("p.by_id=? AND p.circle_id IS NULL", u["id"], limit=3), follows=bool(me and db.one("SELECT 1 AS x FROM follows WHERE user_id=? AND kind='person' AND target=?", me["id"], str(u["id"]))),
                           muted=bool(me and db.one("SELECT 1 AS x FROM blocks WHERE user_id=? AND other_id=? AND kind='mute'", me["id"], u["id"])), services=db.all("SELECT * FROM services WHERE user_id=? AND hidden=0", u["id"]),
                           orgs=db.all("SELECT o.id,o.name FROM org_staff s JOIN orgs o ON o.id=s.org_id WHERE s.user_id=? AND o.hidden=0 AND o.status='confirmed'", u["id"]), **profile_data(u))


@bp.get("/p/<username>/cv")
def cv(username):
    u = person(username)
    if not door_open(u["id"], u["door"]):
        abort(404)
    return render_template("cv.html", title=f"CV of {u['names']}", u=u, rungs=RUNGS, kinds=ITEMS, contact=g.user and (g.user["id"] == u["id"] or u["show_contact"] == "members" or u["show_contact"] == "links" and u["id"] in linked()), **profile_data(u))


@bp.route("/me/edit", methods=["GET", "POST"])
@need()
def edit():
    db, me = get_db(), g.user
    if request.method == "POST":
        new = dict(names=text("names", "Names", limit=80), headline=text("headline", required=False, limit=160), place=text("place", required=False, limit=100), about=text("about", required=False, limit=4000), open_to=text("open_to", required=False, limit=200), open_who=choice("open_who", WHO), purpose=choice("purpose", PURPOSES))
        photo = request.files.get("file")
        watched = [k for k in ("names", "headline", "about", "place") if new[k] != me[k]]
        if watched or photo and photo.filename:
            snapshot(me)
        if photo and photo.filename:
            new["photo_id"] = save_file("photo", me["id"], images_only=True, keep=True)
            event(me["id"], "Profile photo changed")
        if new["names"] != me["names"]:
            if db.val("SELECT COUNT(*) FROM security_events WHERE user_id=? AND what LIKE 'Names changed%' AND at>=?", me["id"], later(-30)) >= 2:
                raise FormError("Names can change twice in 30 days. If the change is serious, ask in the Trust centre.")
            event(me["id"], f"Names changed from {me['names']} to {new['names']}")
            db.add("notifications", user_id=me["id"], title="Your names on the profile changed. Was it not you? Press here.", link=url_for("safety.attack"), tone="gold", at=now())
        db.update("users", me["id"], **new)
        flash("Your profile is saved.", "green")
        return redirect(url_for("people.mine"))
    f = lambda n, l, t="text", **k: field(n, l, t, k.pop("required", False), me[n], **k)
    return page("Edit my profile", form("About me", url_for("people.edit"), [f("names", "Names", required=True, maxlength=80), field("file", "Photo", "file", False, accept="image/*", help="JPG or PNG. Large photos are made small on your phone first."), f("headline", "Headline", maxlength=160, help="What you do, in your own words. Example: Student who builds low-cost sensors for farms."), f("place", "Place", help="District or city is enough."), f("purpose", "I am here as", "select", options=list(PURPOSES.items())), f("about", "About", "textarea"),
                f("open_to", "I am open to", help="Example: internship in telecommunications from June 2027"), f("open_who", "Who can see what I am open to", "select", options=list(WHO.items()), help="Your own employer is a member too. Choose with care.")], "Save", open=True),
                note(join(a("Who can see my profile", "more.settings"), a("Earlier versions", "safety.attack")), "blue"))


@bp.post("/me/photo")
@need()
def photo():
    """The profile picture alone, so that no other field can stop it."""
    db, me = get_db(), g.user
    if request.form.get("do") == "drop":
        snapshot(me)
        db.update("users", me["id"], photo_id=None)
    else:
        fid = save_file("photo", me["id"], images_only=True, keep=True)
        if not fid:
            raise FormError("Choose a photo first.")
        snapshot(me)
        db.update("users", me["id"], photo_id=fid)
        flash("Your profile picture is saved.", "green")
    event(me["id"], "Profile photo changed")
    return redirect(url_for("people.mine"))


@bp.post("/me/cover")
@need()
def cover():
    db, me = get_db(), g.user
    if request.form.get("do") == "drop":
        db.update("users", me["id"], cover_id=None)
        db.run("DELETE FROM files WHERE context='cover' AND context_id=?", me["id"])
    else:
        fid = save_file("cover", me["id"], images_only=True)
        if not fid:
            raise FormError("Choose a photo first.")
        db.update("users", me["id"], cover_id=fid)
        flash("Your cover photo is saved.", "green")
    return redirect(url_for("people.mine"))


@bp.post("/me/links")
@need()
def weblinks():
    db, me = get_db(), g.user
    if request.form.get("drop"):
        db.run("DELETE FROM user_links WHERE id=? AND user_id=?", row_id("drop", "link", "SELECT 1 AS x FROM user_links WHERE id=? AND user_id=?", me["id"]), me["id"])
    else:
        if db.val("SELECT COUNT(*) FROM user_links WHERE user_id=?", me["id"]) >= access.amount(me, "links"):
            raise FormError(f"{access.amount(me, 'links')} links are enough. Remove one first.")
        url = web_link("url", "Link", True)
        db.insert("user_links", user_id=me["id"], label=text("label", "Name of the link", limit=60), url=url)
    return redirect(url_for("people.mine") + "#links")


# ---------- the creator's own pages ----------
@bp.get("/me/dashboard")
@need()
def board():
    db, me = get_db(), g.user
    n, likes = numbers(me["id"]), ",".join(f"'{k}'" for k in LIKES)
    rows = db.all(f"SELECT p.id,p.title,p.body,p.at,(SELECT COUNT(*) FROM reacts r WHERE r.post_id=p.id AND r.kind IN ({likes})) AS likes,(SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id AND c.hidden=0) AS talk,(SELECT COUNT(*) FROM posts x WHERE x.again_id=p.id AND x.hidden=0) AS again,(SELECT COUNT(*) FROM saves s WHERE s.kind='post' AND s.target=p.id) AS kept FROM posts p WHERE p.by_id=? AND p.hidden=0 AND NOT (p.again_id IS NOT NULL AND p.body='') ORDER BY p.id DESC LIMIT 50", me["id"])
    seen = db.val("SELECT COUNT(DISTINCT visitor_id) FROM visits WHERE user_id=? AND on_date>=?", me["id"], later(-30))
    total = lambda k: sum(r[k] for r in rows)
    return page("Dashboard", stats(("Connections", n["links"], "green"), ("Followers", n["followers"], "blue"), ("Posts", n["posts"], "gold"), ("People who opened my profile in 30 days", seen, "orange")),
                stats(("Likes", total("likes"), "red"), ("Comments", total("talk"), "blue"), ("Reposts", total("again"), "green"), ("Saved by others", total("kept"), "gold")) if rows else None,
                table("My posts", ["Post", "Likes", "Comments", "Reposts", "Saved"], [[stack(a((r["title"] or r["body"] or "Photo or video")[:70], "posts.show", post_id=r["id"]), r["at"]), r["likes"], r["talk"], r["again"], r["kept"]] for r in rows], "Write your first post."),
                actions=[("Add post", url_for("posts.compose"))], sub="Only you see this page.")


@bp.get("/me/posts")
@need()
def my_posts():
    return page("My posts", posts(feed.load("p.by_id=?", g.user["id"], limit=50), "You have not written yet."), actions=[("Add post", url_for("posts.compose")), ("Dashboard", url_for("people.board"))])


@bp.get("/followers")
@need()
def followers():
    db, me, out = get_db(), g.user, request.args.get("view") == "out"
    if out:
        rows = db.all(f"SELECT {USER} FROM follows f JOIN users u ON f.target=CAST(u.id AS TEXT) WHERE f.kind='person' AND f.user_id=? AND u.active=1 ORDER BY u.names LIMIT 200", me["id"])
    else:
        rows = db.all(f"SELECT {USER} FROM follows f JOIN users u ON u.id=f.user_id WHERE f.kind='person' AND f.target=? AND u.active=1 ORDER BY u.names LIMIT 200", str(me["id"]))
    rows = [r for r in rows if r["id"] not in walled()]
    url = url_for("people.followers")
    return page("Followers", tabs(("Follow me", url, not out), ("I follow", url + "?view=out", out)), cards("", [person_card(r) for r in rows], "You follow nobody yet." if out else "Nobody follows you yet."))


# ---------- experience, education, projects ----------
@bp.route("/me/add", methods=["GET", "POST"])
@need()
def add_item():
    db, me = get_db(), g.user
    row = request.values.get("id", "")
    old = db.one("SELECT * FROM items WHERE id=? AND user_id=?", int(row), me["id"]) if row.isascii() and row.isdigit() else None
    if request.method == "POST":
        if request.form.get("do") == "delete" and old:
            db.run("UPDATE proofs SET item_id=NULL WHERE item_id=? AND kind='org'", old["id"])
            db.run("DELETE FROM proofs WHERE item_id=?", old["id"])
            db.run("DELETE FROM files WHERE context='item' AND context_id=?", old["id"])
            db.run("DELETE FROM items WHERE id=?", old["id"])
            flash("Removed.", "green")
            return redirect(url_for("people.mine"))
        org = row_id("org_id", "organisation", "SELECT 1 AS x FROM orgs WHERE id=? AND hidden=0") if request.form.get("org_id") else None
        starts, ends = day("starts", "Start", False), day("ends", "End", False)
        if starts and ends and ends < starts:
            raise FormError("The end is before the start.")
        new = dict(kind=choice("kind", ITEMS), title=text("title", limit=160), place=text("place", "Organisation or place", False, 160), org_id=org, starts=starts, ends=ends, body=text("body", "Description", False, 3000), link=web_link("link"))
        ask = bool(org and request.form.get("ask"))
        if old:  # a changed claim loses its confirmation
            same = all(old[k] == new[k] for k in ("kind", "title", "org_id", "starts", "ends"))
            db.update("items", old["id"], **new, **({} if same and not ask else {"status": "asked" if ask else "said", "checked_by": None, "checked_at": ""}))
            if not same:
                db.run("DELETE FROM proofs WHERE item_id=? AND kind='org'", old["id"])
            iid = old["id"]
        else:
            iid = db.insert("items", user_id=me["id"], status="asked" if ask else "said", **new)
        save_file("item", iid)
        if ask:
            notify([r["user_id"] for r in db.all("SELECT user_id FROM org_staff WHERE org_id=?", org)], f"{me['names']} asks you to confirm: {new['title']}", url_for("jobs.org", org_id=org), "gold")
        flash("Saved." + (" The organisation is asked to confirm it." if ask else ""), "green")
        return redirect(url_for("people.mine"))
    v = old or {"kind": request.args.get("kind", "project")}
    orgs = db.all("SELECT id,name FROM orgs WHERE hidden=0 AND status='confirmed' ORDER BY name")
    f = lambda n, l, t="text", r=False, **k: field(n, l, t, r, v.get(n, ""), **k)
    return page("Change" if old else "Add to my profile", form("What you did", url_for("people.add_item"), [*([field("id", "", "hidden", value=old["id"])] if old else []), f("kind", "Type", "select", True, options=list(ITEMS.items())), f("title", "Title or role", r=True, maxlength=160, help="Example: Solar irrigation prototype; Intern technician; Bachelor of Electronics"), f("place", "Organisation or place"), f("org_id", "Its page on Ingazi", "select", options=[("", "No page")] + [(o["id"], o["name"]) for o in orgs]),
                f("starts", "Start", "date"), f("ends", "End", "date", help="Empty: still going on."), f("body", "What you did and what came out of it", "textarea", help="Numbers and results say more than adjectives."), f("link", "Link to see it", "url"), field("file", "Photo or document", "file", False, accept="image/*,.pdf,.docx,.xlsx,.pptx,.txt"), field("ask", "Ask the organisation to confirm this", "checkbox", False)], "Save", open=True),
                form("Remove it", url_for("people.add_item"), [field("id", "", "hidden", value=old["id"]), field("do", "", "hidden", value="delete")], "Remove", tone="red") if old else None)


# ---------- skills ----------
@bp.route("/me/skills", methods=["GET", "POST"])
@need()
def skills():
    db, me = get_db(), g.user
    if request.method == "POST":
        do = request.form.get("do", "add")
        if do == "add":
            if db.val("SELECT COUNT(*) FROM skills WHERE user_id=?", me["id"]) >= 30:
                raise FormError("30 skills are enough. Remove one first.")
            db.insert("skills", user_id=me["id"], name=text("name", "Skill", limit=60))
        else:
            sid = row_id("id", "skill", "SELECT 1 AS x FROM skills WHERE id=? AND user_id=?", me["id"])
            if do == "drop":
                db.run("DELETE FROM proofs WHERE skill_id=?", sid)
                db.run("DELETE FROM skills WHERE id=?", sid)
            elif do == "show":
                iid = row_id("item_id", "work", "SELECT 1 AS x FROM items WHERE id=? AND user_id=?", me["id"])
                if not db.one("SELECT 1 AS x FROM proofs WHERE skill_id=? AND item_id=?", sid, iid):
                    db.insert("proofs", skill_id=sid, kind="item", item_id=iid, at=now())
                    i = db.one("SELECT * FROM items WHERE id=?", iid)
                    if i["status"] == "confirmed":
                        db.insert("proofs", skill_id=sid, kind="org", item_id=iid, by_id=i["checked_by"], at=now())
        return redirect(url_for("people.skills"))
    rows, items = db.all("SELECT * FROM skills WHERE user_id=? ORDER BY name", me["id"]), db.all("SELECT id,title FROM items WHERE user_id=? ORDER BY id DESC", me["id"])
    return page("My skills", form("Add a skill", url_for("people.skills"), [field("name", "Skill", maxlength=60, help="Example: Soldering, PCB design, Kinyarwanda writing, Python")], "Add", open=True),
                table("Where each skill stands", ["Skill", "Evidence", ""], [[r["name"], join(pill(RUNGS[rung(r["id"])], ("", "blue", "gold", "green", "green")[rung(r["id"])])), act("Remove", url_for("people.skills"), "ghost", do="drop", id=r["id"])] for r in rows], "Add your first skill."),
                form("Show a skill with your work", url_for("people.skills"), [field("do", "", "hidden", value="show"), field("id", "Skill", "select", options=options(rows, "name")), field("item_id", "Work that shows it", "select", options=options(items, "title"))], "Connect them", tone="green") if rows and items else note(join("Add a project first, then connect it to a skill.", a("Add a project", "people.add_item")), "gold"),
                note("A skill climbs when there is evidence. Nobody can buy a higher place, and nobody can press one button to confirm 20 skills.", "green"))


@bp.post("/p/<username>/confirm")
@need()
def confirm(username):
    """A connection confirms one skill, with one sentence about the work they saw."""
    db, me, u = get_db(), g.user, person(username)
    if u["id"] not in linked():
        raise FormError("Only a connection who worked with this person can confirm a skill.")
    sid = row_id("id", "skill", "SELECT 1 AS x FROM skills WHERE id=? AND user_id=?", u["id"])
    words = text("words", "What you saw", limit=400)
    if len(words) < 20:
        raise FormError("Write one full sentence about the work you saw.")
    if db.one("SELECT 1 AS x FROM proofs WHERE skill_id=? AND by_id=? AND kind='person'", sid, me["id"]):
        raise FormError("You already confirmed this skill.")
    db.insert("proofs", skill_id=sid, kind="person", by_id=me["id"], words=words, at=now())
    notify([u["id"]], f"{me['names']} confirmed one of your skills", url_for("people.profile", username=username), "green")
    flash("Thank you. Your name stands with your words.", "green")
    return redirect(url_for("people.profile", username=username))


# ---------- recommendation letters ----------
@bp.route("/letters", methods=["GET", "POST"])
@need()
def letters():
    db, me = get_db(), g.user
    if request.method == "POST":
        do = choice("do", ("ask", "write", "show", "hide", "drop"))
        if do == "ask":
            who_ = row_id("user_id", "connection", f"SELECT 1 AS x FROM users WHERE id=? AND id IN ({ids(linked())})")
            if db.one("SELECT 1 AS x FROM letters WHERE user_id=? AND by_id=? AND status='asked'", me["id"], who_):
                raise FormError("You already asked this person.")
            db.insert("letters", user_id=me["id"], by_id=who_, relation=text("relation", "What you did together", limit=200), status="asked", at=now())
            notify([who_], f"{me['names']} asks you for a letter", url_for("people.letters"), "gold")
        elif do == "write":
            lid = row_id("id", "letter", "SELECT 1 AS x FROM letters WHERE id=? AND by_id=? AND status='asked'", me["id"])
            body = text("body", "Letter", limit=2500)
            if len(body) < 60:
                raise FormError("Write at least two sentences: what the person did, and what changed because of it.")
            db.update("letters", lid, body=body, status="waiting", at=now())
            notify([db.val("SELECT user_id FROM letters WHERE id=?", lid)], f"{me['names']} wrote a letter for you. Read it and choose if it is shown", url_for("people.letters"), "green")
        elif do == "drop":
            db.run("DELETE FROM letters WHERE id=? AND (user_id=? OR by_id=?)", row_id("id", "letter", "SELECT 1 AS x FROM letters WHERE id=?"), me["id"], me["id"])
        else:
            db.run("UPDATE letters SET status=? WHERE id=? AND user_id=? AND body<>''", "shown" if do == "show" else "waiting", row_id("id", "letter", "SELECT 1 AS x FROM letters WHERE id=?"), me["id"])
        return redirect(url_for("people.letters"))
    asked = db.all("SELECT l.*,u.names FROM letters l JOIN users u ON u.id=l.user_id WHERE l.by_id=? AND l.status='asked' ORDER BY l.id", me["id"])
    mine_ = db.all("SELECT l.*,u.names FROM letters l JOIN users u ON u.id=l.by_id WHERE l.user_id=? ORDER BY l.id DESC", me["id"])
    url = url_for("people.letters")
    return page("Letters of recommendation", *[form(f"{r['names']} asks you: {r['relation']}", url, [field("do", "", "hidden", value="write"), field("id", "", "hidden", value=r["id"]), field("body", "Your letter", "textarea", help="Write only what you saw yourself.")], "Send", open=True, tone="gold") for r in asked],
                form("Ask for a letter", url, [field("do", "", "hidden", value="ask"), field("user_id", "From", "select", options=options(db.all(f"SELECT id,names FROM users WHERE id IN ({ids(linked())}) ORDER BY names"))), field("relation", "What you did together", maxlength=200)], "Ask"),
                table("Letters about me", ["From", "Letter", ""], [[stack(r["names"], r["relation"]), r["body"] or "Not written yet", join(act("Hide", url, "ghost", do="hide", id=r["id"]) if r["status"] == "shown" else act("Show on my profile", url, "green", do="show", id=r["id"]) if r["body"] else "", act("Delete", url, "ghost", confirm="Delete this letter?", do="drop", id=r["id"]))] for r in mine_]))


# ---------- network ----------
def link_of(uid):
    me = me_id()
    return get_db().one("SELECT * FROM links WHERE a_id=? AND b_id=? OR a_id=? AND b_id=?", me, uid, uid, me)


@bp.get("/network")
@need()
def network():
    db, me, url = get_db(), g.user, url_for("people.connect")
    asks = db.all(f"SELECT l.id AS lid,l.relation,l.words,{USER} FROM links l JOIN users u ON u.id=l.a_id WHERE l.b_id=? AND l.status='asked' AND u.active=1 ORDER BY l.id", me["id"])
    sent = db.all(f"SELECT l.id AS lid,l.relation,{USER} FROM links l JOIN users u ON u.id=l.b_id WHERE l.a_id=? AND l.status='asked' ORDER BY l.id DESC", me["id"])
    mine_ = db.all(f"SELECT {USER},l.relation,l.way,l.status FROM links l JOIN users u ON u.id=CASE WHEN l.a_id=? THEN l.b_id ELSE l.a_id END WHERE l.status IN ('linked','slept') AND (l.a_id=? OR l.b_id=?) AND u.active=1 ORDER BY u.names", me["id"], me["id"], me["id"])
    awake, asleep = [r for r in mine_ if r["status"] == "linked"], [r for r in mine_ if r["status"] == "slept"]
    weeks = db.all(f"SELECT t.id AS tid,p.days,p.words_a+p.words_b AS words,p.calls,p.proved_at,{USER} FROM pairs p JOIN talks t ON t.id=p.talk_id JOIN users u ON u.id=CASE WHEN t.a_id=? THEN t.b_id ELSE t.a_id END WHERE (t.a_id=? OR t.b_id=?) AND t.status='open' AND u.active=1 AND (p.proved_at<>'' OR p.ends_at>=?) ORDER BY p.ends_at", me["id"], me["id"], me["id"], now())
    known = {r["id"] for r in mine_ + asks + sent}
    weeks = [w for w in weeks if w["id"] not in known and w["id"] not in walled()]
    blocked = db.all("SELECT u.id,u.names,b.kind FROM blocks b JOIN users u ON u.id=b.other_id WHERE b.user_id=?", me["id"])

    def answer(r):
        ready = bonds.proved(r["id"], me["id"])
        return [act("Approve", url, "green", do="accept", id=r["lid"]) if ready else a("Prove it first", "people.how", username=r["username"]), act("Not now", url, "ghost", do="drop", id=r["lid"])]
    wake = lambda r: [a("Message", "talks.start", username=r["username"])]
    return page("Connections",
                cards("They want to connect", [person_card(r, f"{RELATIONS[r['relation']]}. {('“' + r['words'] + '”') if r['words'] else ''}", answer(r), r["headline"]) for r in asks]) if asks else None,
                cards("Your week of talking", [person_card(w, "Complete. You can connect now." if w["proved_at"] else f"{min(w['days'], REAL['days'])} of {REAL['days']} days · {w['words']} words · {w['calls']} calls", [a("Open the conversation", "talks.show", talk_id=w["tid"])]) for w in weeks]) if weeks else None,
                cards(f"My connections ({len(awake)})", [person_card(r, small=RELATIONS[r["relation"]] + (" · " + WAYS[r["way"]] if r["way"] in WAYS else ""), acts=[a("Message", "talks.start", username=r["username"])]) for r in awake], "No connection yet. Press Connect when you are with a person you know."),
                cards(f"Slept connections ({len(asleep)})", [person_card(r, "90 days without a word. It wakes when you both write, or after a call.", wake(r)) for r in asleep]) if asleep else None,
                cards("People you may know", [person_card(u, acts=[a("See the profile", "people.profile", username=u["username"])], small=why) for u, why in suggestions()], "Add your school, work and skills, and people who share them appear here."),
                table("Waiting for an answer", ["Person", ""], [[stack(r["names"], RELATIONS[r["relation"]]), act("Withdraw", url, "ghost", do="drop", id=r["lid"])] for r in sent]) if sent else None,
                table("Muted and blocked", ["Person", ""], [[stack(b["names"], "Blocked" if b["kind"] == "block" else "Muted"), act("Undo", url_for("people.wall"), "ghost", do="undo", id=b["id"], kind=b["kind"])] for b in blocked]) if blocked else None,
                actions=[("Connect", url_for("meet.index")), ("Find people", url_for("home.search"))], sub="People you know, proved by meeting or by talking.")


@bp.get("/p/<username>/connect")
@need()
def how(username):
    """The two ways, for one person. A finished week goes straight to the approval."""
    u = person(username)
    if u["id"] == g.user["id"]:
        abort(404)
    t = bonds.talk_between(g.user["id"], u["id"])
    if bonds.proved(g.user["id"], u["id"]):
        return redirect(url_for("talks.show", talk_id=t["id"]))
    return page(f"Connect with {u['names']}", dict(block="ways", u=u, real=REAL, talking=t), sub="Choose the way that is true for you two.")


def suggestions():
    """Explainable: every suggestion says why. No hidden score."""
    db, me, out = get_db(), g.user, {}
    skip = linked() | walled() | {me["id"]} | {r["x"] for r in db.all("SELECT CASE WHEN a_id=? THEN b_id ELSE a_id END AS x FROM links WHERE a_id=? OR b_id=?", me["id"], me["id"], me["id"])}
    ok = f"u.active=1 AND u.state='normal' AND u.searchable=1 AND u.agreed_at<>'' AND u.id NOT IN ({ids(skip)})"
    for r in db.all(f"SELECT {USER},COUNT(*) AS n FROM links l JOIN users u ON u.id=CASE WHEN l.a_id IN ({ids(linked())}) THEN l.b_id ELSE l.a_id END WHERE l.status='linked' AND (l.a_id IN ({ids(linked())}) OR l.b_id IN ({ids(linked())})) AND {ok} GROUP BY {USER} ORDER BY COUNT(*) DESC, u.names LIMIT 8"):
        out[r["id"]] = (r, f"Knows {r['n']} {'person' if r['n'] == 1 else 'people'} you know")
    for r in db.all(f"SELECT DISTINCT {USER},o.name AS why FROM items i JOIN items m ON m.org_id=i.org_id AND m.user_id=? JOIN orgs o ON o.id=i.org_id JOIN users u ON u.id=i.user_id WHERE {ok} LIMIT 8", me["id"]):
        out.setdefault(r["id"], (r, f"Also at {r['why']}"))
    for r in db.all(f"SELECT DISTINCT {USER},s.name AS why FROM skills s JOIN skills m ON LOWER(m.name)=LOWER(s.name) AND m.user_id=? JOIN users u ON u.id=s.user_id WHERE {ok} LIMIT 8", me["id"]):
        out.setdefault(r["id"], (r, f"Also works with {r['why']}"))
    return list(out.values())[:8]


NOT_YET = "This connection is not proved yet. Meet and scan a code, or talk during your first seven days."


@bp.post("/network/connect")
@need()
def connect():
    db, me = get_db(), g.user
    do = choice("do", ("ask", "accept", "drop"))
    if do == "ask":
        may_reach()
        u = reachable(row_id("user_id", "person", "SELECT 1 AS x FROM users WHERE id=?")) or abort(404)
        if link_of(u["id"]):
            raise FormError("There is already a connection or an invitation between you.")
        if not bonds.proved(me["id"], u["id"]):
            raise FormError(NOT_YET)
        if db.val("SELECT COUNT(*) FROM links WHERE a_id=? AND at>=?", me["id"], later(-7)) >= LIMITS["invites_week"]:
            raise FormError(f"{LIMITS['invites_week']} invitations in one week is the limit. It keeps the network real.")
        db.insert("links", a_id=me["id"], b_id=u["id"], relation=choice("relation", RELATIONS, "how you know each other"), words=text("words", required=False, limit=300), at=now())
        notify([u["id"]], f"{me['names']} wants to connect. Your week is complete, so you can approve", url_for("people.network"), "blue")
        flash("You approved. The other person approves next.", "green")
        return redirect(url_for("people.profile", username=u["username"]))
    lid = row_id("id", "invitation", "SELECT 1 AS x FROM links WHERE id=? AND (a_id=? OR b_id=?)", me["id"], me["id"])
    r = db.one("SELECT * FROM links WHERE id=?", lid)
    if do == "accept":
        if r["b_id"] != me["id"] or r["status"] != "asked":
            raise FormError("This invitation is not waiting for you.")
        may_reach()
        way = bonds.proved(r["a_id"], r["b_id"])
        if not way:
            raise FormError(NOT_YET)
        bonds.connect(r["a_id"], r["b_id"], r["relation"], way)
        notify([r["a_id"]], f"{me['names']} accepted your invitation", url_for("people.profile", username=me["username"]), "green")
    else:
        db.run("DELETE FROM links WHERE id=?", lid)
        if r["status"] != "asked":  # after an end, a new connection must be proved again
            t = bonds.talk_between(r["a_id"], r["b_id"])
            db.run("DELETE FROM pairs WHERE talk_id=?", t["id"] if t else 0)
        db.run("DELETE FROM trusted WHERE user_id=? AND friend_id=? OR user_id=? AND friend_id=?", r["a_id"], r["b_id"], r["b_id"], r["a_id"])
        flash("Done. The other person is not told.", "green")
    return redirect(url_for("people.network"))


@bp.post("/network/follow")
@need()
def follow():
    db, me = get_db(), g.user
    kind = choice("kind", ("person", "org"))
    target = row_id("id", kind, "SELECT 1 AS x FROM users WHERE id=? AND active=1" if kind == "person" else "SELECT 1 AS x FROM orgs WHERE id=? AND hidden=0")
    if kind == "person" and not reachable(target):
        abort(404)
    if not db.run("DELETE FROM follows WHERE user_id=? AND kind=? AND target=?", me["id"], kind, str(target)).rowcount:
        db.add("follows", user_id=me["id"], kind=kind, target=str(target))
    return redirect(url_for("jobs.org", org_id=target) if kind == "org" else url_for("people.profile", username=db.val("SELECT username FROM users WHERE id=?", target)))


@bp.post("/network/wall")
@need()
def wall():
    """Mute hides posts. Block ends everything between two people; the other person is not told."""
    db, me = get_db(), g.user
    uid, do = row_id("id", "person", "SELECT 1 AS x FROM users WHERE id=?"), choice("do", ("mute", "block", "undo"))
    if uid == me["id"]:
        raise FormError("You cannot block yourself.")
    if do == "undo":
        db.run("DELETE FROM blocks WHERE user_id=? AND other_id=? AND kind=?", me["id"], uid, choice("kind", ("mute", "block")))
        return redirect(url_for("people.network"))
    db.run("INSERT INTO blocks (user_id,other_id,kind) VALUES (?,?,?) ON CONFLICT DO NOTHING", me["id"], uid, do)
    if do == "block":
        db.run("DELETE FROM links WHERE a_id=? AND b_id=? OR a_id=? AND b_id=?", me["id"], uid, uid, me["id"])
        db.run("DELETE FROM follows WHERE kind='person' AND (user_id=? AND target=? OR user_id=? AND target=?)", me["id"], str(uid), uid, str(me["id"]))
        db.run("DELETE FROM trusted WHERE user_id=? AND friend_id=? OR user_id=? AND friend_id=?", me["id"], uid, uid, me["id"])
    flash("Blocked. You do not see each other any more." if do == "block" else "Muted. Their posts leave your feed.", "green")
    return redirect(url_for("people.network"))
