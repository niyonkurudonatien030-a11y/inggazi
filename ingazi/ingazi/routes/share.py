"""Repost, and links that let people outside Ingazi read one post. Only the author can make such a link."""
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .. import feed
from ..db import get_db
from ..helpers import FormError, notify, now
from ..security import may_reach, need, same_day_count
from ..words import LIMITS

bp = Blueprint("share", __name__)


def shared_post(token):
    """The post behind an outside link, or None."""
    r = get_db().one(feed.SELECT + "p.id=(SELECT post_id FROM shares WHERE token=?) AND p.hidden=0 AND p.circle_id IS NULL AND u.active=1 AND u.state<>'closed'", token[:64])
    return feed.dress(r) if r else None


@bp.post("/posts/<int:post_id>/repost")
@need()
def repost(post_id):
    may_reach()
    db, me = get_db(), g.user
    p = feed.one(post_id) or abort(404)
    if p["circle_id"] or p["door"] == "links":
        raise FormError("This post was written for a closed circle, so it stays there.")
    if p["again_id"] and not p["body"]:  # reposting a repost points at the first post
        p = feed.one(p["again_id"]) or abort(404)
        post_id = p["id"]
    mine = db.one("SELECT id FROM posts WHERE by_id=? AND again_id=? AND body='' AND hidden=0", me["id"], post_id)
    if mine:
        db.update("posts", mine["id"], hidden=1)
        flash("Repost removed.", "green")
    else:
        if same_day_count("posts", "by_id", me["id"]) >= LIMITS["posts_day"]:
            raise FormError("That is the limit of posts for today.")
        new = db.insert("posts", by_id=me["id"], again_id=post_id, kind="update", body="", door=p["door"], at=now())  # never wider than the first post
        notify([p["by_id"]], f"{me['names']} reposted your post", url_for("posts.show", post_id=new), "green")
        flash("Reposted.", "green")
    return feed.back(int(request.form.get("from", post_id)) if request.form.get("from", "").isdigit() else post_id) or redirect(url_for("posts.show", post_id=post_id))


@bp.post("/posts/<int:post_id>/link")
@need()
def link(post_id):
    db, me = get_db(), g.user
    p = feed.one(post_id) or abort(404)
    if p["by_id"] != me["id"] or p["circle_id"]:
        abort(403)
    if request.form.get("do") == "stop":
        db.run("DELETE FROM shares WHERE post_id=?", post_id)
        flash("The outside link no longer works.", "green")
    elif not db.one("SELECT 1 AS x FROM shares WHERE post_id=?", post_id):
        may_reach()
        db.add("shares", token=secrets.token_urlsafe(24), post_id=post_id, at=now())
    return redirect(url_for("posts.show", post_id=post_id))


@bp.get("/s/<token>")
def view(token):
    p = shared_post(token) or abort(404)
    from ..ui import og
    photo = next((f for f in p.get("files", []) if f["mime"].startswith("image/")), None)
    og(p["title"] or p["body"], url_for("files.show", file_id=photo["id"], t=token, _external=True) if photo else "", "article")
    return render_template("shared.html", title=p["title"] or f"Post by {p['names']}", p=p, token=token)
