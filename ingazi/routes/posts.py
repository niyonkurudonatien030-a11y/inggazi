"""Writing, answering and keeping posts."""
import io
import re
import zipfile

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, session, url_for

from markupsafe import Markup

from .. import access, bonds, feed
from ..db import get_db
from ..media import save_media
from ..helpers import FormError, choice, day, later, log, notify, now, row_id, text, today, web_link
from ..people import USER, linked, me_id, walled
from ..rules import signs, topics
from ..security import may_reach, need, same_day_count
from ..ui import card, cards, field, form, page, posts, tabs
from ..words import DISCLOSE, DOORS, LIKES, POSTS, REACTS

bp = Blueprint("posts", __name__)


@bp.get("/write")
@need()
def compose():
    """The + button."""
    me = g.user
    orgs = get_db().all("SELECT o.id,o.name FROM org_staff s JOIN orgs o ON o.id=s.org_id WHERE s.user_id=? AND o.personal=0 ORDER BY o.name", me["id"])
    return render_template("compose.html", title="Create a post", kinds=POSTS, doors=DOORS, disclose=DISCLOSE, orgs=orgs, state=me["state"])


@bp.get("/read")
@need()
def read():
    """Reading without distraction: what everyone shares, by type, newest first."""
    kind, raw = request.args.get("kind", ""), request.args.get("p", "1")
    n = min(int(raw), 500) if raw.isascii() and raw.isdigit() and int(raw) else 1
    kind = kind if kind in POSTS else ""
    quiet = "p.by_id NOT IN (SELECT other_id FROM blocks WHERE kind='mute' AND user_id=?)"
    rows = feed.load("p.circle_id IS NULL AND " + quiet + (" AND p.kind=?" if kind else ""), g.user["id"], *([kind] if kind else []), limit=16, page=n)
    url = lambda **k: url_for("posts.read", **{x: y for x, y in {"kind": kind, **k}.items() if y})
    return render_template("read.html", title="Read posts", rows=rows[:15], kinds=POSTS, kind=kind, back=url(p=n if n > 1 else ""), more=url(p=n + 1) if len(rows) > 15 else None)


@bp.get("/shorts")
@need()
def shorts():
    """Videos of one minute or less, one on each screen, newest first. The list ends."""
    raw = request.args.get("p", "1")
    n = min(int(raw), 500) if raw.isascii() and raw.isdigit() and int(raw) else 1
    rows = feed.load("p.short=1 AND p.circle_id IS NULL AND p.by_id NOT IN (SELECT other_id FROM blocks WHERE kind='mute' AND user_id=?)", g.user["id"], limit=11, page=n)
    for p in rows:
        p["film"] = next((f for f in p["files"] if f["mime"].startswith("video/")), None)
    return render_template("shorts.html", title="Shorts", rows=[p for p in rows[:10] if p["film"]], more=url_for("posts.shorts", p=n + 1) if len(rows) > 10 else None, back="/shorts" + (f"?p={n}" if n > 1 else ""))


@bp.post("/posts")
@need()
def write():
    may_reach()
    db, me = get_db(), g.user
    if same_day_count("posts", "by_id", me["id"]) >= access.amount(me, "posts_day"):
        raise FormError(f"{access.amount(me, 'posts_day')} posts in one day is the limit. Keep this one for tomorrow.")
    kind, disclose = choice("kind", POSTS, "type"), choice("disclose", DISCLOSE, "your interest in this post")
    org = row_id("org_id", "organisation", "SELECT 1 AS x FROM org_staff WHERE org_id=? AND user_id=?", me["id"]) if request.form.get("org_id") else None
    circle = row_id("circle_id", "group", "SELECT 1 AS x FROM circle_people WHERE circle_id=? AND user_id=? AND role IN ('member','moderator')", me["id"]) if request.form.get("circle_id") else None
    again = row_id("again_id", "post", "SELECT 1 AS x FROM posts WHERE id=? AND hidden=0 AND door<>'links' AND circle_id IS NULL") if request.form.get("again_id") else None
    if again and not feed.one(again):
        abort(404)
    has_file = any(u.filename for u in request.files.getlist("file"))
    body, link = text("body", "Your words", required=not has_file or kind in ("article", "research"), limit=30000 if kind == "article" else 5000), web_link("link", "Link")
    title = text("title", "Title", required=kind in ("article", "research"), limit=160)
    paid = text("paid_by", "Who paid", required=disclose == "paid", limit=120)
    bad = signs(title, body, link)
    if "promises sure profit" in bad:
        raise FormError("This text promises sure profit. No investment is sure, so it cannot be published in these words.")
    choices = ""
    if kind == "poll":
        lines = [x.strip()[:80] for x in text("choices", "Choices, one on each line", limit=600).splitlines() if x.strip()]
        if not 2 <= len(lines) <= 6 or len(set(lines)) != len(lines):
            raise FormError("Write 2 to 6 different choices, one on each line.")
        choices = "\n".join(lines)
    pid = db.insert("posts", by_id=me["id"], org_id=org, circle_id=circle, again_id=again, kind=kind, title=title, body=body, topics=" ".join(topics(request.form.get("topics", "") + " " + " ".join(re.findall(r"#([\w'-]+)", body)))), link=link, disclose=disclose, paid_by=paid if disclose == "paid" else "", door="members" if circle else choice("door", DOORS, "who can read it"), choices=choices, closes_on=later(7) if kind == "poll" else "", at=now())
    save_media(pid)
    if request.form.get("short") == "1" and not circle and db.one("SELECT 1 AS x FROM files WHERE context='post' AND context_id=? AND mime LIKE 'video/%'", pid):
        db.update("posts", pid, short=1)  # a video of one minute or less also appears in Shorts
    if again:
        notify([db.val("SELECT by_id FROM posts WHERE id=?", again)], f"{me['names']} shared your post with their own words", url_for("posts.show", post_id=pid), "green")
    people = [db.one("SELECT id FROM users WHERE username=? AND active=1", u) for u in set(re.findall(r"(?<!\w)@([a-z0-9][a-z0-9._-]{2,29})", body.lower()))]
    notify([p["id"] for p in people[:10] if p and p["id"] not in walled()], f"{me['names']} named you in a post", url_for("posts.show", post_id=pid), "blue")
    flash("Published.", "green")
    return redirect(url_for("places.circle", row=circle) if circle else url_for("posts.show", post_id=pid))


@bp.route("/posts/<int:post_id>", methods=["GET", "POST"])
def show(post_id):
    p, me = feed.one(post_id), g.user
    if not p:
        if not me and request.method == "GET":  # a shared link of a post for members: sign in, then read. It never says if the post exists
            session["after"] = request.path
            return redirect(url_for("auth.login"))
        abort(404)
    db = get_db()
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        do = request.form.get("do", "comment")
        here = redirect(url_for("posts.show", post_id=post_id))
        if do == "like":
            liked = db.val("SELECT kind FROM reacts WHERE post_id=? AND user_id=?", post_id, me["id"])
            if liked in LIKES:
                db.run("DELETE FROM reacts WHERE post_id=? AND user_id=?", post_id, me["id"])
            else:
                db.run("INSERT INTO reacts (post_id,user_id,kind) VALUES (?,?,'like') ON CONFLICT (post_id,user_id) DO UPDATE SET kind=excluded.kind", post_id, me["id"])
            return feed.back(post_id) or here
        if do == "react":
            kind = choice("kind", REACTS)
            old = db.run("DELETE FROM reacts WHERE post_id=? AND user_id=? AND kind=?", post_id, me["id"], kind).rowcount
            if not old:
                db.run("INSERT INTO reacts (post_id,user_id,kind) VALUES (?,?,?) ON CONFLICT (post_id,user_id) DO UPDATE SET kind=excluded.kind", post_id, me["id"], kind)
            return feed.back(post_id) or here
        if do == "save":
            if not db.run("DELETE FROM saves WHERE user_id=? AND kind='post' AND target=?", me["id"], post_id).rowcount:
                db.add("saves", user_id=me["id"], kind="post", target=post_id)
                flash("Saved for later. Only you see this.", "green")
            return here
        if do == "vote":
            n = int(request.form.get("n", "-1")) if request.form.get("n", "").isdigit() else -1
            if p["kind"] != "poll" or p["over"] or not 0 <= n < len(p["poll"]) or p["voted"] is not None:
                raise FormError("This poll is closed, or you already chose.")
            db.add("poll_votes", post_id=post_id, user_id=me["id"], choice=n)
            return here
        if do == "remove":
            cid = request.form.get("id", "")
            if cid.isdigit():
                db.run("UPDATE comments SET hidden=1 WHERE id=? AND post_id=? AND (by_id=? OR ?=?)", int(cid), post_id, me["id"], p["by_id"], me["id"])
                return here
            if p["by_id"] != me["id"]:
                abort(403)
            db.update("posts", post_id, hidden=1)
            flash("Your post is removed.", "green")
            return redirect(url_for("home.dashboard"))
        if do == "edit":
            if p["by_id"] != me["id"]:
                abort(403)
            if p["kind"] == "poll" and p["total"]:
                raise FormError("People already chose, so the poll cannot change.")
            may_reach()
            db.insert("post_versions", post_id=post_id, body=p["body"], at=now())
            db.update("posts", post_id, body=text("body", "Your words", limit=30000), edited_at=now())
            return here
        if me["state"] == "paused" and p["by_id"] not in linked():
            may_reach()
        if same_day_count("comments", "by_id", me["id"]) >= 60:
            raise FormError("60 answers in one day is the limit.")
        parent = row_id("parent_id", "comment", "SELECT 1 AS x FROM comments WHERE id=? AND post_id=? AND hidden=0 AND parent_id IS NULL", post_id) if request.form.get("parent_id") else None
        body = text("body", "Your answer", limit=2000)
        cid = db.insert("comments", post_id=post_id, by_id=me["id"], body=body, at=now(), parent_id=parent)
        there = url_for("posts.show", post_id=post_id) + f"#c{cid}"
        told = set()
        if parent:
            first = db.val("SELECT by_id FROM comments WHERE id=?", parent)
            notify([first], f"{me['names']} answered your comment", there, "blue")
            told.add(first)
        if p["by_id"] not in told:
            notify([p["by_id"]], f"{me['names']} answered your post", there, "blue")
            told.add(p["by_id"])
        from ..rich import mentioned
        named = [r["id"] for r in (db.one("SELECT id FROM users WHERE username=? AND active=1", u) for u in mentioned(body)) if r and r["id"] not in told and r["id"] not in walled()]
        notify(named, f"{me['names']} named you in a comment", there, "blue")
        if p["by_id"] != me["id"]:
            bonds.touch(me["id"], p["by_id"])
        return redirect(there)
    said = [dict(c, person={"id": c["uid"], "username": c["username"], "names": c["names"], "photo_id": c["photo_id"]}) for c in db.all(f"SELECT c.id,c.parent_id,c.body,c.at,c.by_id,u.id AS uid,u.username,u.names,u.photo_id,u.joined_at FROM comments c JOIN users u ON u.id=c.by_id WHERE c.post_id=? AND c.hidden=0 AND u.active=1 ORDER BY c.id", post_id) if c["by_id"] not in walled()]
    answers = {}
    for c in said:
        if c["parent_id"]:
            answers.setdefault(c["parent_id"], []).append(c)
    said = [dict(c, answers=answers.get(c["id"], [])) for c in said if not c["parent_id"]]  # one level of answers keeps a talk readable
    versions = db.all("SELECT * FROM post_versions WHERE post_id=? ORDER BY id DESC", post_id)
    from ..ui import og
    if p["door"] == "public" and not p["circle_id"]:
        photo = next((f for f in p["files"] if f["mime"].startswith("image/")), None)
        og(p["title"] or p["body"] or p["kind_name"], url_for("files.show", file_id=photo["id"], _external=True) if photo else "", "article")
    else:
        og("A post for members of Ingazi. Sign in to read it.")
    return render_template("post_page.html", title=p["title"] or f"Post by {p['names']}", p=p, said=said, versions=versions, doors=DOORS, disclose=DISCLOSE,
                           outside=db.val("SELECT token FROM shares WHERE post_id=?", post_id) if me and me["id"] == p["by_id"] else None)


@bp.get("/posts/<int:post_id>/share")
@need()
def share(post_id):
    p = feed.one(post_id) or abort(404)
    if p["circle_id"] or p["door"] == "links":
        raise FormError("This post was written for a closed circle, so it stays there.")
    return page("Share with your own words", posts([p]), form("Your words", url_for("posts.write"), [field("again_id", "", "hidden", value=post_id), field("kind", "", "hidden", value="update"), field("body", "Why should people read this?", "textarea"), field("topics", "Topics", required=False), field("door", "Who can read it", "select", options=list(DOORS.items()), value="members"), field("disclose", "Your interest", "select", options=[(k, v) for k, v in DISCLOSE.items() if k != "paid"])], "Share", open=True, note="A share always carries your own thought and the name of the first author."))


@bp.get("/posts/<int:post_id>/download")
@need()
def download(post_id):
    """Only the writer can download a post: the words as text, together with its photos, video or documents."""
    p = feed.one(post_id) or abort(404)
    if p["by_id"] != g.user["id"]:
        abort(403)
    lines = [p["title"], f"{p['names']}, {p['at']}", "", p["body"], "", " ".join("#" + w for w in p["words"]), p["link"]]
    words = "\n".join(x for i, x in enumerate(lines) if x or i in (2, 4)).strip() + "\n"
    if not p["files"]:
        return Response(words, mimetype="text/plain", headers={"Content-Disposition": f'attachment; filename="ingazi-post-{post_id}.txt"'})
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("post.txt", words)
        for n, f in enumerate(get_db().all("SELECT name,data FROM files WHERE context='post' AND context_id=? ORDER BY id", post_id), 1):
            z.writestr(f"{n}-" + re.sub(r"[^\w.-]", "_", f["name"]).lstrip("."), bytes(f["data"]))
    return Response(out.getvalue(), mimetype="application/zip", headers={"Content-Disposition": f'attachment; filename="ingazi-post-{post_id}.zip"'})


# ---------- saving, in collections made by the person ----------
KEEP = {"post": "Post", "job": "Opportunity", "service": "Service", "org": "Page", "product": "Market"}


@bp.post("/keep")
@need()
def keep():
    db, me = get_db(), g.user
    kind, raw = choice("kind", KEEP), request.form.get("target", "")
    if not raw.isascii() or not raw.isdigit() or len(raw) > 9:
        abort(404)
    target, name = int(raw), " ".join(text("name", "Name of the collection", False, 60).split())
    if request.form.get("do") == "drop":
        db.run("DELETE FROM saves WHERE user_id=? AND kind=? AND target=?", me["id"], kind, target)
        flash("Removed from saved.", "green")
    else:
        if kind == "post":
            feed.one(target) or abort(404)
        else:
            from .extras import thing
            thing(kind, target)
        shelf = None
        if name:
            old = next((s for s in feed.shelves() if s["name"].lower() == name.lower()), None)
            if not old and len(feed.shelves()) >= access.amount(me, "shelves"):
                raise FormError(f"{access.amount(me, 'shelves')} collections are enough.")
            shelf = old["id"] if old else db.insert("shelves", user_id=me["id"], name=name, at=now())
        elif request.form.get("shelf"):
            shelf = row_id("shelf", "collection", "SELECT 1 AS x FROM shelves WHERE id=? AND user_id=?", me["id"])
        db.run("INSERT INTO saves (user_id,kind,target,shelf_id) VALUES (?,?,?,?) ON CONFLICT (user_id,kind,target) DO UPDATE SET shelf_id=excluded.shelf_id", me["id"], kind, target, shelf)
        flash("Saved" + (f" in {name or next(s['name'] for s in feed.shelves() if s['id'] == shelf)}" if shelf else "") + ". Only you see this.", "green")
    return (feed.back(target) if kind == "post" else None) or redirect(url_for("posts.show", post_id=target) if kind == "post" and request.form.get("back") else url_for("posts.saved", shelf=request.form.get("from") or None))


@bp.post("/shelves")
@need()
def shelves():
    db, me, do = get_db(), g.user, choice("do", ("new", "name", "drop"))
    if do == "new":
        if len(feed.shelves()) >= access.amount(me, "shelves"):
            raise FormError(f"{access.amount(me, 'shelves')} collections are enough.")
        return redirect(url_for("posts.saved", shelf=db.insert("shelves", user_id=me["id"], name=text("name", "Name", limit=60), at=now())))
    sid = row_id("id", "collection", "SELECT 1 AS x FROM shelves WHERE id=? AND user_id=?", me["id"])
    if do == "name":
        db.update("shelves", sid, name=text("name", "Name", limit=60))
        return redirect(url_for("posts.saved", shelf=sid))
    db.run("UPDATE saves SET shelf_id=NULL WHERE shelf_id=? AND user_id=?", sid, me["id"])  # what is inside stays saved
    db.run("DELETE FROM shelves WHERE id=?", sid)
    return redirect(url_for("posts.saved"))


@bp.get("/saved")
@need()
def saved():
    db, me = get_db(), g.user
    from .extras import THINGS, link_of
    mine, raw = feed.shelves(), request.args.get("shelf", "")
    here = next((s for s in mine if str(s["id"]) == raw), None)
    if raw and not here:
        abort(404)
    inside, p = (" AND shelf_id=?", [here["id"]]) if here else ("", [])
    count = {r["shelf_id"]: r["n"] for r in db.all("SELECT shelf_id,COUNT(*) AS n FROM saves WHERE user_id=? GROUP BY shelf_id", me["id"])}
    blocks = [tabs(("All", url_for("posts.saved"), not here), *[(f"{s['name']} ({count.get(s['id'], 0)})", url_for("posts.saved", shelf=s["id"]), s is here) for s in mine])]
    for kind, title in (("job", "Opportunities"), ("service", "Services"), ("org", "Pages"), ("product", "Market")):
        t = THINGS[kind]
        rows = db.all(f"SELECT x.id,x.{t[2]} AS title,s.shelf_id{',x.closes_on' if kind == 'job' else ''} FROM saves s JOIN {t[0]} x ON x.id=s.target WHERE s.user_id=? AND s.kind=? AND x.{t[5].replace(' AND ', ' AND x.')}" + inside.replace("shelf_id", "s.shelf_id") + " ORDER BY x.id DESC", me["id"], kind, *p)
        if rows:
            blocks.append(cards(title, [card(r["title"], link_of(kind, r["id"]), f"Last day {r['closes_on']}" if kind == "job" else "", acts=[Markup(render_template("keep.html", kind=kind, target=r["id"], shelf=r["shelf_id"], shelves=mine, here=here))]) for r in rows]))
    blocks.append(posts(feed.load("p.id IN (SELECT target FROM saves WHERE user_id=? AND kind='post'" + inside + ")", me["id"], *p, limit=50), "Nothing is saved here yet." if len(blocks) == 1 else "No post is saved here."))
    url, hid = url_for("posts.shelves"), lambda k, v: field(k, "", "hidden", value=v)
    blocks += [form("Change this collection", url, [hid("do", "name"), hid("id", here["id"]), field("name", "Name", value=here["name"], maxlength=60)], "Save"), form("Remove this collection", url, [hid("do", "drop"), hid("id", here["id"])], "Remove", tone="red", note="What is inside stays under All.")] if here else [form("New collection", url, [hid("do", "new"), field("name", "Name", maxlength=60, help="Example: Solar projects, My library, To read")], "Make it", tone="green")]
    return page("Saved feeds", *blocks, sub="Only you see this.")
