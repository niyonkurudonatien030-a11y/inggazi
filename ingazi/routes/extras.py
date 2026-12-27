"""From Hafi Connect: star ratings, saving, adverts, and the administrator's backup."""
import time
from datetime import date

from flask import Blueprint, Response, abort, flash, g, redirect, request, url_for
from werkzeug.security import check_password_hash

from .. import ai, backup, docmaker, suggest, twostep
from ..access import sellable
from ..ai import company as ai_company
from ..db import get_db
from ..people import walled
from ..helpers import FormError, choice, day, log, now, row_id, text, today, web_link, whole
from ..security import can, need, record_attempt, slow_down, too_many_attempts
from ..ui import a, act, card, cards, field, form, join, note, page, pill, stack, table

bp = Blueprint("extras", __name__)

# kind -> (table, owner column or None for organisations, title column, page, parameter, "is shown" SQL)
THINGS = {"service": ("services", "user_id", "title", "places.service", "row", "hidden=0"),
          "org": ("orgs", None, "name", "jobs.org", "org_id", "hidden=0"),
          "product": ("products", "user_id", "title", "market.show", "row", "hidden=0 AND status='approved'"),
          "job": ("jobs", "by_id", "title", "jobs.show", "job_id", "status='published'")}


def thing(kind, target):
    if kind not in THINGS:
        abort(404)
    t = THINGS[kind]
    row = get_db().one(f"SELECT * FROM {t[0]} WHERE id=? AND {t[5]}", target) or abort(404)
    owners = [r["user_id"] for r in get_db().all("SELECT user_id FROM org_staff WHERE org_id=?", target)] if kind == "org" else [row[t[1]]]
    if walled() & set(owners):  # people who blocked each other do not exist for each other
        abort(404)
    return row


def link_of(kind, target):
    return url_for(THINGS[kind][3], **{THINGS[kind][4]: target})


def owns(kind, row):
    me = g.user["id"]
    if kind == "org":
        return bool(get_db().one("SELECT 1 AS x FROM org_staff WHERE org_id=? AND user_id=? AND role='admin'", row["id"], me))
    return row[THINGS[kind][1]] == me


# ---------- for you ----------
@bp.route("/for-you", methods=["GET", "POST"])
@sellable("suggestions", "Suggestions for me", "GET")
@need()
def for_you():
    db, me = get_db(), g.user
    off = db.one("SELECT 1 AS x FROM follows WHERE user_id=? AND kind='off' AND target='suggest'", me["id"])
    url = url_for("extras.for_you")
    if request.method == "POST":
        if off:
            db.run("DELETE FROM follows WHERE user_id=? AND kind='off' AND target='suggest'", me["id"])
        else:
            db.add("follows", user_id=me["id"], kind="off", target="suggest")
        return redirect(url)
    if off:
        return page("For you", note(join("Suggestions are off.", act("Turn on", url, "green")), "blue"))
    to_do = suggest.activities(me)
    return page("For you", note("Made from your profile and what you did here, by matching words. Each one says why. Your feed stays newest first.", "blue"),
                cards("What to do next", [card(t, u, why) for t, u, why in to_do]) if to_do else None,
                *[cards(name, [card(t, u, why) for t, u, why in rows]) for name, rows in suggest.suggestions(me)],
                note(act("Turn suggestions off", url, "ghost"), "gold"))


# ---------- the assistant ----------
@bp.route("/assistant", methods=["GET", "POST"])
@sellable("assistant", "Ask the AI Assistant", "POST")
@need()
def assistant():
    me, said, asked = g.user, "", ""
    on = ai_company()
    if request.method == "POST":
        if not on:
            abort(404)
        if request.form.get("do") == "test":
            if not can(me, "settings"):
                abort(403)
            slow_down(f"aitest{me['id']}", 10)
            if not ai.write("Answer with one short sentence.", "Say that you are ready.", 100, 40):
                raise FormError(ai.failed(""))
            flash(f"The AI works. {on} answered.", "green")
            return redirect(url_for("extras.assistant"))
        asked, key = text("question", "Your question", limit=2000), f"assistant|{me['id']}"
        if too_many_attempts(key, "", 5):
            raise FormError("Five questions in 15 minutes is the limit.")
        record_attempt(key, "")
        said = docmaker.answer(asked)
    return page("AI Assistant", dict(block="text", title=asked, body=said) if said else None,
                form("Ask about work, study or writing", url_for("extras.assistant"), [field("question", "Your question", "textarea", maxlength=2000)], "Ask", open=True, tone="green", note=f"Your question goes to {on}, a company outside Rwanda, which may read and keep it. Do not write private facts. An AI can be wrong: check what matters.") if on else None,
                team_note(on) if can(me, "settings") else None,
                dict(block="writing"),
                cards("Make", [card("CV or letter", url_for("documents.make"), "Fill a form, then download PDF or Word."), card("Suggestions for me", url_for("extras.for_you"), "Opportunities, courses, events and people that match your profile. Each one says why.")]),
                None if on else note("Questions to an AI are off on this network. The administrator can turn them on with a key.", "blue"))


def team_note(on):
    """What only administrators see: whether the AI works, and why not."""
    p = ai.problem()
    if not on:
        return note("For administrators: put a key in Render under Environment, with the name GEMINI_API_KEY. Never write it here.", "gold")
    return note(join(f"For administrators: the AI failed at {p[0][11:]}. {p[1]} Details: {p[2]}" if p else "For administrators:", act("Test the AI now", url_for("extras.assistant"), "ghost", do="test")), "red" if p else "blue")


# ---------- saving ----------
@bp.post("/save/<kind>/<int:target>")
@need()
def save(kind, target):
    thing(kind, target)
    db, me = get_db(), g.user
    if not db.run("DELETE FROM saves WHERE user_id=? AND kind=? AND target=?", me["id"], kind, target).rowcount:
        db.add("saves", user_id=me["id"], kind=kind, target=target)
        flash("Saved. You find it under Saved.", "green")
    else:
        flash("Removed from saved.", "green")
    return redirect(link_of(kind, target))


# ---------- stars ----------
def rating_blocks(kind, target, own):
    """Stars and comments for a service or an organisation, with the form for a signed-in person."""
    db, me = get_db(), g.user
    rows = db.all("SELECT r.*,u.names FROM ratings r JOIN users u ON u.id=r.user_id WHERE r.kind=? AND r.target=? AND r.hidden=0 AND u.active=1 ORDER BY r.id DESC LIMIT 50", kind, target)
    average = f"{sum(r['stars'] for r in rows) / len(rows):.1f} of 5, from {len(rows)}" if rows else "No rating yet"
    out = [table(f"Ratings: {average}", ["Person", "Words"], [[stack(r["names"], "★" * r["stars"] + "☆" * (5 - r["stars"])), join(r["body"], a("Report", "trust.report", kind="rating", target=r["id"]) if me and r["user_id"] != me["id"] else "")] for r in rows], "A rating is an opinion of one member. Reviews from finished work are shown apart.")]
    if me and not own:
        out.append(form("Rate", url_for("extras.rate", kind=kind, target=target), [field("stars", "Stars", "select", options=[("", "Choose")] + [(str(n), "★" * n) for n in range(5, 0, -1)]), field("body", "Your words", "textarea", maxlength=600)], "Publish"))
    return out


@bp.post("/rate/<kind>/<int:target>")
@need()
def rate(kind, target):
    if kind not in ("service", "org"):
        abort(404)
    row, db, me = thing(kind, target), get_db(), g.user
    if owns(kind, row):
        raise FormError("You cannot rate yourself.")
    stars = int(choice("stars", ("1", "2", "3", "4", "5"), "stars"))
    words = text("body", "Your words", limit=600)
    db.run("INSERT INTO ratings (kind,target,user_id,stars,body,at) VALUES (?,?,?,?,?,?) ON CONFLICT (kind,target,user_id) DO UPDATE SET stars=excluded.stars, body=excluded.body, at=excluded.at", kind, target, me["id"], stars, words, now())
    flash("Thank you.", "green")
    return redirect(link_of(kind, target))


# ---------- adverts ----------
def advert():
    """One running advert, or None. It is always labelled, and never placed among posts."""
    rows = get_db().all("SELECT * FROM ads WHERE active=1 AND ends_on>=? ORDER BY id", today())
    return rows[date.today().toordinal() % len(rows)] if rows else None


@bp.route("/adverts", methods=["GET", "POST"])
@need("settings")
def adverts():
    db, url = get_db(), url_for("extras.adverts")
    if request.method == "POST":
        if request.form.get("do") == "stop":
            db.update("ads", row_id("id", "advert", "SELECT 1 AS x FROM ads WHERE id=?"), active=0)
        else:
            db.insert("ads", title=text("title", limit=80), body=text("body", "Text", limit=200), link=web_link("link", "Link", True), ends_on=day("ends_on", "Last day"))
            log("Advert added")
        return redirect(url)
    rows = db.all("SELECT * FROM ads ORDER BY id DESC LIMIT 40")
    return page("Adverts", table("", ["Advert", "Until", ""], [[stack(r["title"], r["body"]), r["ends_on"], act("Stop", url, "ghost", do="stop", id=r["id"]) if r["active"] else pill("stopped")] for r in rows], "No advert."),
                form("New advert", url, [field("title", "Title", maxlength=80), field("body", "Text", maxlength=200), field("link", "Link", "url"), field("ends_on", "Last day", "date")], "Add", open=True))


# ---------- the old address of paid services ----------
@bp.get("/premium")
def premium():
    return redirect(url_for("money.packages"))


# ---------- backup ----------
@bp.route("/team/backup", methods=["GET", "POST"])
@need("settings")
def download():
    db, me = get_db(), g.user
    if not me["totp"]:
        return page("Backup", note(join("Turn on the sign-in code first. A backup holds everybody's private data.", a("Turn it on", "auth.set_code")), "gold"))
    if request.method == "POST":
        slow_down(f"backup{me['id']}", 5)
        db.commit()
        step = twostep.step_of(me["totp"], request.form.get("code", "")[:40], me["totp_last"])
        if not step or not check_password_hash(me["password_hash"], request.form.get("old", "")[:200]):
            raise FormError("Wrong password or code. Use a new code from the app.")
        db.update("users", me["id"], totp_last=step)
        log("Backup downloaded")
        data, _ = backup.dump(db)
        return Response(data, mimetype="application/gzip", headers={"Content-Disposition": f'attachment; filename="ingazi-backup-{today()}.json.gz"', "Cache-Control": "no-store"})
    return page("Backup", note("Keep the file locked. Never put it in GitHub, email or WhatsApp.", "red"), form("Download a backup", url_for("extras.download"), [field("old", "Password", "password"), field("code", "Sign-in code", inputmode="numeric")], "Download", open=True))
