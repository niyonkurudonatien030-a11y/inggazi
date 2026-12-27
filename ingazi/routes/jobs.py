"""Organisations and opportunities. An opportunity must say the pay, the steps and the day of the answer."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .. import access, billing, feed, match, places_filter
from ..access import sellable
from ..db import get_db
from ..helpers import FormError, choice, day, event, file_of, later, log, months_after, months_ago, notify, now, row_id, save_file, staff, text, today, web_link, whole
from ..people import USER, door_open, ids, linked, reachable
from ..rules import signs
from ..security import can, may_reach, need
from ..ui import a, act, card, cards, face, field, form, join, note, options, outside, page, person_card, pill, posts, search_box, stack, stats, table, tabs, who
from ..words import APPLY, JOBS, LIMITS, ORGS, REMOTE

bp = Blueprint("jobs", __name__)
TONE = {"published": "green", "submitted": "gold", "needs_changes": "orange", "removed": "red", "closed": "blue", "draft": "gold"}


def my_role(org_id):
    return g.user and get_db().val("SELECT role FROM org_staff WHERE org_id=? AND user_id=?", org_id, g.user["id"])


def my_role_of(org_id, uid):
    return get_db().val("SELECT role FROM org_staff WHERE org_id=? AND user_id=?", org_id, uid)


def personal_desk(me):
    """A member without a Page publishes from a private desk. It is not a Page: it is never listed,
    never counts towards the three Pages, and every opportunity from it is read by a checker first."""
    db = get_db()
    row = db.one("SELECT o.id FROM orgs o JOIN org_staff s ON s.org_id=o.id AND s.user_id=? WHERE o.personal=1", me["id"])
    if row:
        return row["id"]
    oid = db.insert("orgs", name=f"{me['names']} · @{me['username']}", kind="company", about="Opportunities published by a member without a Page.", personal=1, at=now())
    db.add("org_staff", org_id=oid, user_id=me["id"], role="recruiter")
    return oid


def confirmed(status):
    return pill("Confirmed", "green") if status == "confirmed" else pill("Not confirmed yet", "gold")


def org_face(o):
    return face({"photo_id": o.get("logo_id"), "names": o["name"], "id": o["id"]}, "square")


def org_card(o):
    return card(o["name"], url_for("jobs.org", org_id=o["id"]), ORGS[o["kind"]], o["about"][:140], org_face(o), [confirmed(o["status"])], small=o["place"])


def answer_rate(org_id):
    """Of the applications whose promised day has passed, how many received an answer."""
    late = get_db().all("SELECT p.status,p.answered_at,p.at,j.closes_on,j.answer_days FROM applies p JOIN jobs j ON j.id=p.job_id WHERE j.org_id=? AND p.status<>'withdrawn'", org_id)
    due = [r for r in late if r["answered_at"] or later(r["answer_days"], r["closes_on"]) < today()]
    good = [r for r in due if r["answered_at"] and r["answered_at"][:10] <= later(r["answer_days"], r["closes_on"])]
    return (round(100 * len(good) / len(due)), len(due)) if due else (None, 0)


def who_offers(j):
    """The name shown for an opportunity: the Page, or for a member without a Page, the employer they named."""
    if j.get("org_personal"):
        return (j.get("employer") or "Private employer") + " · by a member"
    return j["org"]


def job_card(j):
    days = "Last day " + j["closes_on"]
    badge = pill("Posted by a member", "gold") if j.get("org_personal") else confirmed(j["org_status"])
    return card(j["title"], url_for("jobs.show", job_id=j["id"]), f"{who_offers(j)} · {j['place']} · {REMOTE[j['remote']]}", "Pay: " + j["pay"], "", [pill(JOBS[j["kind"]], "blue"), badge] + ([pill("Paid placement", "orange")] if j["sponsor"] else []) + ([pill("Featured (paid)", "orange")] if j.get("featured_until", "") >= today() else []), small=days)


# ---------- organisations ----------
def managed(uid):
    return get_db().val("SELECT COUNT(*) FROM org_staff s JOIN orgs o ON o.id=s.org_id WHERE s.user_id=? AND s.role='admin' AND o.personal=0", uid)


def upgrade_way():
    """Where a member asks for an upgrade: the packages when paid services are on, otherwise the team."""
    return a("See the packages", "money.packages") if access.live() and billing.plans(True) else a("Ask the team for an upgrade", "home.help_page")


def why_no_page(me):
    """'' when this person may open a Page: an account of six months or an upgraded one, and three managed Pages at most. The team is no exception."""
    n = LIMITS["page_months"]
    if me["joined_at"][:10] > months_ago(n) and not access.may(me, "page_early"):
        return f"You can open a Page when your account is {n} months old: from {months_after(me['joined_at'][:10], n)}, or now with an upgraded account. You can already publish opportunities without a Page."
    if managed(me["id"]) >= LIMITS["pages"]:
        return f"{LIMITS['pages']} Pages is the most that one person can manage."
    return ""


def page_form(me):
    no = why_no_page(me)
    return note(join(no, upgrade_way() if "upgraded" in no else ""), "gold") if no else form("Open a Page", url_for("jobs.orgs"), [field("name", "Name", maxlength=120), field("kind", "Type", "select", options=list(ORGS.items())), field("about", "What it does", "textarea"), field("site", "Website", "url", False), field("place", "Place"), field("size", "How many people", required=False)], "Open the Page")


@bp.get("/pages")
@need()
def my_pages():
    me = g.user
    rows = get_db().all("SELECT o.* FROM orgs o JOIN org_staff s ON s.org_id=o.id WHERE s.user_id=? AND o.personal=0 ORDER BY o.name", me["id"])
    seen = get_db().all("SELECT o.* FROM orgs o JOIN follows f ON f.target=CAST(o.id AS TEXT) AND f.kind='org' WHERE f.user_id=? AND o.hidden=0 ORDER BY o.name LIMIT 100", me["id"])
    return page("Pages", cards("Pages I manage", [org_card(o) for o in rows], "You manage no Page."), page_form(me), cards("Pages I follow", [org_card(o) for o in seen]) if seen else None, actions=[("All Pages", url_for("jobs.orgs"))])


@bp.route("/organisations", methods=["GET", "POST"])
@sellable("page", "Open a Page", "POST")
def orgs():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        no = why_no_page(me)
        if no:
            raise FormError(no)
        oid = db.insert("orgs", name=text("name", "Name", limit=120), kind=choice("kind", ORGS, "type"), about=text("about", "What it does", limit=3000), site=web_link("site", "Website"), place=text("place", "Place", limit=120), size=text("size", "People", False, 40), by_id=me["id"], at=now())
        db.add("org_staff", org_id=oid, user_id=me["id"], role="admin")
        flash("The page is open. Ask for confirmation so that people can trust it.", "green")
        return redirect(url_for("jobs.org", org_id=oid))
    kind = request.args.get("kind", "")
    q, place = request.args.get("q", "").strip()[:60], places_filter.chosen()
    where, params = places_filter.clauses(place, "place")
    if kind in ORGS:
        where.append("kind=?")
        params.append(kind)
    if q:
        where.append("(LOWER(name) LIKE ? OR LOWER(about) LIKE ?)")
        params += [f"%{q.lower()}%"] * 2
    extra = "".join(" AND " + w for w in where)
    rows = db.all(f"SELECT * FROM orgs WHERE hidden=0 AND personal=0{extra} ORDER BY (featured_until>=?) DESC, CASE WHEN status='confirmed' THEN 0 ELSE 1 END, name LIMIT 100", *params, today())
    return page("Organisations", tabs(("All", url_for("jobs.orgs"), kind not in ORGS), *[(n, url_for("jobs.orgs", kind=k), k == kind) for k, n in ORGS.items()]), places_filter.block(place, q), cards("", [dict(org_card(o), small="Featured (paid)") if o["featured_until"] >= today() else org_card(o) for o in rows], "No organisation matches."),
                page_form(me) if me else note(a("Sign in to open a page for your organisation", "auth.login"), "blue"))


@bp.route("/organisations/<int:org_id>", methods=["GET", "POST"])
def org(org_id):
    db, me = get_db(), g.user
    o = db.one("SELECT * FROM orgs WHERE id=?", org_id)
    role = my_role(org_id) if o else None
    if not o or o["hidden"] and not role and not can(me, "check"):
        abort(404)
    if o["personal"]:
        owner = db.val("SELECT u.username FROM org_staff s JOIN users u ON u.id=s.user_id WHERE s.org_id=?", org_id)
        return redirect(url_for("people.profile", username=owner)) if owner else abort(404)
    here = redirect(url_for("jobs.org", org_id=org_id))
    from ..ui import og
    og(o["about"], url_for("files.show", file_id=o["logo_id"], _external=True) if o.get("logo_id") else "")
    if request.method == "POST":
        if role != "admin" and not (role and request.form.get("do") in ("yes", "no")):
            abort(403)
        do = request.form.get("do")
        if do == "edit":
            db.update("orgs", org_id, about=text("about", "What it does", limit=3000), site=web_link("site"), place=text("place", limit=120), size=text("size", required=False, limit=40))
            logo = save_file("logo", org_id, images_only=True)
            if logo:
                db.update("orgs", org_id, logo_id=logo)
        elif do == "proof":
            if o["status"] == "confirmed":
                raise FormError("This organisation is already confirmed.")
            db.update("orgs", org_id, status="asked", proof=text("proof", "Proof", limit=2000), answer="")
            save_file("proof", org_id)
            notify(staff("check"), f"Check an organisation: {o['name']}", url_for("jobs.desk"), "gold")
            flash("Sent. A checker reads it.", "green")
        elif do == "staff":
            u = db.one("SELECT id FROM users WHERE username=? AND active=1", text("username").lower().lstrip("@"))
            if not u or u["id"] not in linked():
                raise FormError("Write the username of one of your connections.")
            if request.form.get("role") == "admin" and my_role_of(org_id, u["id"]) != "admin" and managed(u["id"]) >= LIMITS["pages"]:
                raise FormError(f"This person already manages {LIMITS['pages']} Pages, which is the most.")
            db.run("INSERT INTO org_staff (org_id,user_id,role) VALUES (?,?,?) ON CONFLICT (org_id,user_id) DO UPDATE SET role=excluded.role", org_id, u["id"], choice("role", ("admin", "recruiter")))
            notify([u["id"]], f"You now work on the page of {o['name']}", url_for("jobs.org", org_id=org_id), "green")
        elif do == "unstaff":
            uid = row_id("id", "person", "SELECT 1 AS x FROM org_staff WHERE user_id=? AND org_id=?", org_id)
            if not db.one("SELECT 1 AS x FROM org_staff WHERE org_id=? AND role='admin' AND user_id<>?", org_id, uid):
                raise FormError("The page needs one administrator.")
            db.run("DELETE FROM org_staff WHERE org_id=? AND user_id=?", org_id, uid)
        elif do in ("yes", "no"):
            if o["status"] != "confirmed":
                raise FormError("Only a confirmed organisation can confirm people.")
            i = db.one("SELECT * FROM items WHERE id=?", row_id("id", "claim", "SELECT 1 AS x FROM items WHERE id=? AND org_id=? AND status='asked'", org_id))
            if i["user_id"] == me["id"]:
                raise FormError("You cannot confirm your own claim. Ask a colleague on this page.")
            db.update("items", i["id"], status="confirmed" if do == "yes" else "said", checked_by=me["id"], checked_at=now())
            if do == "yes":
                for s in db.all("SELECT DISTINCT skill_id FROM proofs WHERE item_id=? AND kind='item'", i["id"]):
                    db.insert("proofs", skill_id=s["skill_id"], kind="org", item_id=i["id"], by_id=me["id"], at=now())
            notify([i["user_id"]], f"{o['name']} " + ("confirmed" if do == "yes" else "could not confirm") + f": {i['title']}", url_for("people.mine"), "green" if do == "yes" else "gold")
        return here
    from .extras import rating_blocks
    rate, n = answer_rate(org_id)
    jobs = db.all("SELECT j.*,o.name AS org,o.status AS org_status,o.personal AS org_personal FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.org_id=? AND j.status='published' AND j.closes_on>=? ORDER BY j.id DESC", org_id, today())
    people = [u for u in db.all(f"SELECT DISTINCT {USER},u.door FROM items i JOIN users u ON u.id=i.user_id WHERE i.org_id=? AND i.status='confirmed' AND i.ends='' AND u.active=1 AND u.state<>'closed' ORDER BY u.names LIMIT 30", org_id) if door_open(u["id"], u["door"])]
    mine = bool(me and db.one("SELECT 1 AS x FROM follows WHERE user_id=? AND kind='org' AND target=?", me["id"], str(org_id)))
    url, blocks = url_for("jobs.org", org_id=org_id), []
    if role:
        claims = db.all("SELECT i.id,i.title,i.starts,i.ends,u.names,u.username FROM items i JOIN users u ON u.id=i.user_id WHERE i.org_id=? AND i.status='asked' ORDER BY i.id", org_id)
        team = db.all(f"SELECT {USER},s.role FROM org_staff s JOIN users u ON u.id=s.user_id WHERE s.org_id=? ORDER BY u.names", org_id)
        blocks += [note(join(a("Publish an opportunity", "jobs.write", org=org_id), a("Our opportunities and best candidates", "jobs.ours", org_id=org_id), a("Offer a service", "places.services", org=org_id), a("Sell a product", "market.sell", org=org_id)), "blue"), note("The checker answered: " + o["answer"], "gold") if o["answer"] else None,
                   table("People who ask you to confirm their work here", ["Claim", ""], [[stack(join(c["names"]), f"{c['title']}, {c['starts'] or '?'} to {c['ends'] or 'now'}"), join(act("It is true", url, "green", do="yes", id=c["id"]), act("I cannot confirm", url, "ghost", do="no", id=c["id"]))] for c in claims]) if claims else None]
        if role == "admin":
            f = lambda nm, l, t="text", r=False: field(nm, l, t, r, o[nm])
            blocks += [form("Ask for confirmation", url, [field("do", "", "hidden", value="proof"), field("proof", "How can we check that this organisation exists and that you work for it?", "textarea", help="Registration number, official website with your name, or a work email we can write to. Do not send identity cards."), field("file", "Document", "file", False, accept="image/*,.pdf,.docx,.xlsx,.pptx,.txt")], "Send", tone="gold") if o["status"] != "confirmed" else None,
                       form("Change the page", url, [field("do", "", "hidden", value="edit"), f("about", "What it does", "textarea", True), f("site", "Website", "url"), f("place", "Place", r=True), f("size", "How many people"), field("file", "Logo", "file", False, accept="image/*")]),
                       table("People who manage this page", ["Person", ""], [[stack(t["names"], t["role"]), act("Remove", url, "ghost", do="unstaff", id=t["id"])] for t in team]), form("Add a person", url, [field("do", "", "hidden", value="staff"), field("username", "Username of a connection"), field("role", "Role", "select", options=[("recruiter", "Publishes and reads applications"), ("admin", "Manages the page")])], "Add")]
    return page(o["name"], dict(block="org", o=o, face=org_face(o), status=confirmed(o["status"]), kind=ORGS[o["kind"]], rate=rate, n=n, follow=act("Stop following" if mine else "Follow", url_for("people.follow"), "ghost" if mine else "", kind="org", id=org_id) if me else "", report=a("Report", "trust.report", kind="org", target=org_id) if me else ""), *blocks,
                *page_offers(org_id), cards("Open opportunities", [job_card(j) for j in jobs], "No open opportunity now."), *rating_blocks("org", org_id, bool(role)), note(act("Save or unsave", url_for("extras.save", kind="org", target=org_id), "ghost"), "blue") if me else None, cards("People confirmed here", [person_card(p) for p in people]) if people else None, dict(block="heading", text="Posts", link=""), posts(feed.load("p.org_id=?", org_id, limit=10), "No post yet."))


def page_offers(org_id):
    """What this Page does and sells."""
    db = get_db()
    does = db.all("SELECT s.id,s.title,s.price,s.place,s.about FROM services s JOIN users u ON u.id=s.user_id WHERE s.org_id=? AND s.hidden=0 AND u.active=1 AND u.state='normal' ORDER BY s.id DESC LIMIT 20", org_id)
    from .market import SELECT, tile
    sells = db.all(SELECT + " WHERE p.org_id=? AND p.status='approved' AND p.hidden=0 AND u.active=1 AND u.state='normal' ORDER BY p.id DESC LIMIT 20", org_id)
    return [cards("Services", [card(r["title"], url_for("places.service", row=r["id"]), r["price"], r["about"][:140], small=r["place"]) for r in does]) if does else None,
            dict(block="goods", title="Products", rows=[tile(p) for p in sells], empty="") if sells else None]


# ---------- opportunities ----------
@bp.get("/opportunities")
def index():
    db, me = get_db(), g.user
    q, kind, remote = request.args.get("q", "").strip()[:80], request.args.get("kind", ""), request.args.get("remote", "")
    raw = request.args.get("p", "1")
    n = min(int(raw), 50) if raw.isascii() and raw.isdigit() and int(raw) else 1
    where, params = ["j.status='published'", "j.closes_on>=?", "o.hidden=0"], [today()]
    if kind in JOBS:
        where.append("j.kind=?"); params.append(kind)
    if remote in REMOTE:
        where.append("j.remote=?"); params.append(remote)
    if q:
        where.append("(LOWER(j.title) LIKE ? OR LOWER(j.skills) LIKE ? OR LOWER(j.place) LIKE ? OR LOWER(o.name) LIKE ? OR LOWER(j.employer) LIKE ?)"); params += [f"%{q.lower()}%"] * 5
    rows = db.all("SELECT j.*,o.name AS org,o.status AS org_status,o.personal AS org_personal FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE " + " AND ".join(where) + f" ORDER BY (j.featured_until>=?) DESC, j.id DESC LIMIT 31 OFFSET {30 * (n - 1)}", *params, today())
    more = url_for("jobs.index", q=q, kind=kind, remote=remote, p=n + 1) if len(rows) > 30 else None
    rows = rows[:30]
    alerts = db.all("SELECT * FROM job_alerts WHERE user_id=? ORDER BY id", me["id"]) if me else []
    return page("Opportunities", search_box(q, "Title, skill, place or organisation", [("", "Every type")] + list(JOBS.items()), kind), note("You never pay to apply. Report any opportunity that asks for money.", "green"),
                cards("", [job_card(j) for j in rows], "No opportunity matches now. Make an alert and we tell you.", more),
                form("Tell me when a new one matches", url_for("jobs.alert"), [field("words", "Word in the title, skills or place", value=q, maxlength=60), field("kind", "Type", "select", False, kind, [("", "Every type")] + list(JOBS.items()))], "Make an alert") if me else None,
                table("My alerts", ["Word", ""], [[stack(r["words"], JOBS.get(r["kind"], "Every type")), act("Stop", url_for("jobs.alert"), "ghost", drop=r["id"])] for r in alerts]) if alerts else None,
                actions=[("My preferences", url_for("jobs.prefs")), ("My applications", url_for("jobs.mine")), *([("What I published", url_for("jobs.ours", org_id=desk))] if (desk := me and db.val("SELECT o.id FROM orgs o JOIN org_staff s ON s.org_id=o.id AND s.user_id=? WHERE o.personal=1", me["id"])) else []), ("Publish", url_for("jobs.write"))] if me else [])


@bp.post("/opportunities/alert")
@need()
def alert():
    db, me = get_db(), g.user
    if request.form.get("drop"):
        db.run("DELETE FROM job_alerts WHERE id=? AND user_id=?", row_id("drop", "alert", "SELECT 1 AS x FROM job_alerts WHERE id=?"), me["id"])
    else:
        if db.val("SELECT COUNT(*) FROM job_alerts WHERE user_id=?", me["id"]) >= 10:
            raise FormError("Ten alerts is the limit.")
        db.insert("job_alerts", user_id=me["id"], words=text("words", "Word", limit=60).lower(), kind=request.form.get("kind", "") if request.form.get("kind") in JOBS else "")
        flash("You will receive an alert.", "green")
    return redirect(url_for("jobs.index"))


@bp.route("/opportunities/write", methods=["GET", "POST"])
@sellable("opportunity", "Publish an opportunity", "POST")
@need()
def write():
    db, me = get_db(), g.user
    row = request.values.get("id", "")
    old = db.one("SELECT j.* FROM jobs j JOIN org_staff s ON s.org_id=j.org_id AND s.user_id=? WHERE j.id=? AND j.status IN ('needs_changes','submitted','published')", me["id"], int(row)) if row.isascii() and row.isdigit() else None
    mine_ = db.all("SELECT o.id,o.name,o.status FROM org_staff s JOIN orgs o ON o.id=s.org_id WHERE s.user_id=? AND o.hidden=0 AND o.personal=0 AND s.role IN ('admin','recruiter') ORDER BY o.name", me["id"])
    if request.method == "POST":
        may_reach()
        if request.form.get("org_id", "me") == "me":
            oid = personal_desk(me)
        else:
            oid = row_id("org_id", "organisation", "SELECT 1 AS x FROM org_staff WHERE org_id=? AND user_id=?", me["id"])
        new = dict(org_id=oid, by_id=me["id"], kind=choice("kind", JOBS, "type"), title=text("title", limit=160), place=text("place", limit=120), remote=choice("remote", REMOTE, "where the work is done"), pay=text("pay", "Pay or value", limit=200), duties=text("duties", "What the person will do", limit=6000), skills=text("skills", "Skills", False, 400), stages=text("stages", "Steps of the selection", limit=600), answer_days=whole("answer_days", "Days to answer", 1, 60), people=whole("people", "How many people", 1, 500) if request.form.get("people") else 1, fee=text("fee", required=False, limit=400), sponsor=text("sponsor", required=False, limit=160), closes_on=day("closes_on", "Last day"), link=web_link("link", "Official page"), employer=text("employer", "Employer", False, 160), at=now())
        if new["closes_on"] < today():
            raise FormError("The last day is in the past.")
        if len(new["pay"]) < 4 or new["pay"].lower().strip(" .") in ("negotiable", "secret", "confidential", "good salary", "attractive"):
            raise FormError("Say the pay: an amount, a range, or 'No pay' with the reason. 'Negotiable' is not an answer.")
        if not request.form.get("no_fee"):
            raise FormError("Confirm that nobody pays to apply, to be trained or to be hired. Opportunities that ask for money cannot be published.")
        o = db.one("SELECT * FROM orgs WHERE id=?", oid)
        if o["personal"] and not new["employer"]:
            raise FormError("Without a Page, say who employs: a company, a family, a project, or your own name.")
        bad = signs(new["title"], new["pay"], new["duties"], new["stages"], new["link"], new["fee"])
        if new["kind"] == "invest":
            bad.append("is an investment, so a person checks the risk words")
        if new["fee"]:
            bad.append("mentions a cost for the person")
        safe = o["status"] == "confirmed" and not bad
        new.update(status="published" if safe else "submitted", flags="; ".join(bad), review="")
        if old:
            db.update("jobs", old["id"], **new)
            jid = old["id"]
        else:
            jid = db.insert("jobs", **new)
        if safe:
            tell(jid)
            flash("Published.", "green")
        else:
            notify(staff("check"), f"Check an opportunity: {new['title']}", url_for("jobs.desk"), "gold")
            why = f", because it {bad[0]}." if bad else (", because it does not come from a confirmed Page." if o["personal"] else ", because the organisation is not confirmed yet.")
            flash("A checker reads it before it is shown" + why, "gold")
        return redirect(url_for("jobs.show", job_id=jid))
    v = dict(old) if old else {"people": 1, "org_id": request.args.get("org", "me"), "answer_days": 14, "closes_on": later(21)}
    if old and db.val("SELECT personal FROM orgs WHERE id=?", old["org_id"]):
        v["org_id"] = "me"
    f = lambda n, l, t="text", r=True, **k: field(n, l, t, r, v.get(n, ""), **k)
    return page("Publish an opportunity", note("The checker wrote: " + old["review"], "gold") if old and old["review"] else None, form("The opportunity", url_for("jobs.write"), [*([field("id", "", "hidden", value=old["id"])] if old else []), f("org_id", "Who publishes", "select", options=[*[(o["id"], o["name"]) for o in mine_], ("me", "Myself, without a Page")], help="Without a Page, a checker reads the opportunity before it is shown."), f("employer", "Employer", r=False, help="Needed without a Page: a company, a family, a project or your own name."), f("kind", "Type", "select", options=list(JOBS.items())), f("title", "Title", maxlength=160), f("people", "How many people do you need?", "number", min=1, max=500), f("place", "Place"), f("remote", "Where the work is done", "select", options=list(REMOTE.items())),
                f("pay", "Pay or value", help="Example: RWF 250,000 to 300,000 each month. Or: No pay, transport is given."), f("duties", "What the person will do", "textarea"), f("skills", "Skills", r=False, help="Separate with commas. Ingazi uses them to find the best candidates for your Page."), f("stages", "Steps of the selection", "textarea", help="Example: 1. We read the letter. 2. A talk of 30 minutes. 3. A small practical test, paid."), f("answer_days", "Every person receives an answer within how many days after the last day?", "number", min=1, max=60), f("closes_on", "Last day", "date"), f("fee", "Any cost for the person", r=False, help="Example: the person brings a laptop. Empty when there is none."), f("sponsor", "Paid placement or outside recruiter", r=False, help="Say who pays for this announcement, if somebody does."), f("link", "Official page", "url", False),
                field("no_fee", "Nobody pays to apply, to be trained or to be hired", "checkbox")], "Send", open=True))


def tell(job_id):
    """Alerts for people whose saved word is in this opportunity."""
    db = get_db()
    j = db.one("SELECT j.*,o.name AS org FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.id=?", job_id)
    words = " ".join((j["title"], j["skills"], j["place"], j["org"])).lower()
    notify([r["user_id"] for r in db.all("SELECT user_id,words,kind FROM job_alerts") if r["words"] in words and r["kind"] in ("", j["kind"])], f"New: {j['title']} at {j['org']}", url_for("jobs.show", job_id=job_id), "green")


@bp.route("/opportunities/<int:job_id>", methods=["GET", "POST"])
def show(job_id):
    db, me = get_db(), g.user
    j = db.one("SELECT j.*,o.name AS org,o.status AS org_status,o.hidden AS org_hidden,o.personal AS org_personal FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.id=?", job_id)
    role = my_role(j["org_id"]) if j else None
    if not j or (j["status"] not in ("published", "closed") or j["org_hidden"]) and not role and not can(me, "check"):
        abort(404)
    mine_ = db.one("SELECT * FROM applies WHERE job_id=? AND user_id=?", job_id, me["id"]) if me else None
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        do, here = request.form.get("do"), redirect(url_for("jobs.show", job_id=job_id))
        if do == "save":
            if not db.run("DELETE FROM saves WHERE user_id=? AND kind='job' AND target=?", me["id"], job_id).rowcount:
                db.add("saves", user_id=me["id"], kind="job", target=job_id)
            return here
        if do == "close" and role:
            db.update("jobs", job_id, status="closed")
            return here
        if do == "withdraw" and mine_:
            db.update("applies", mine_["id"], status="withdrawn", answered_at=now())
            db.run("DELETE FROM files WHERE context='apply' AND context_id=?", mine_["id"])
            flash("Withdrawn. Your document is erased.", "green")
            return here
        if do != "apply" or j["status"] != "published" or j["closes_on"] < today():
            raise FormError("This opportunity is closed.")
        if role:
            raise FormError("You published this opportunity, so you cannot apply." if j["org_personal"] else "You work on this page, so you cannot apply here.")
        if mine_:
            raise FormError("You already applied.")
        aid = db.insert("applies", job_id=job_id, user_id=me["id"], letter=text("letter", "Why you", limit=4000), at=now())
        if not save_file("apply", aid) and request.form.get("doc_id"):
            did = row_id("doc_id", "document", "SELECT 1 AS x FROM docs WHERE id=? AND user_id=?", me["id"])
            f = db.one("SELECT * FROM files WHERE context='doc' AND context_id=?", did)
            db.insert("files", name=f["name"], mime=f["mime"], size=f["size"], data=bytes(f["data"]), owner_id=me["id"], context="apply", context_id=aid)
        notify([r["user_id"] for r in db.all("SELECT user_id FROM org_staff WHERE org_id=?", j["org_id"])], f"New application: {j['title']}", url_for("jobs.applicants", job_id=job_id), "blue")
        flash(f"Sent. They promised an answer before {later(j['answer_days'], j['closes_on'])}.", "green")
        return here
    rate, n = answer_rate(j["org_id"])
    url = url_for("jobs.show", job_id=job_id)
    saved = me and db.one("SELECT 1 AS x FROM saves WHERE user_id=? AND kind='job' AND target=?", me["id"], job_id)
    skills = [s.strip() for s in j["skills"].split(",") if s.strip()]
    have = {r["name"].lower() for r in db.all("SELECT name FROM skills WHERE user_id=?", me["id"])} if me else set()
    over = j["closes_on"] < today() or j["status"] != "published"
    from ..ui import og
    og(f"{who_offers(j)} · {j['place']} · Pay: {j['pay']} · Last day {j['closes_on']}. You never pay to apply.")
    return page(j["title"], note(join("Status:", pill(j["status"].replace("_", " "), TONE[j["status"]]), j["review"]), "gold") if role or j["status"] != "published" else None,
                table("", ["", ""], [["Organisation", join(a(j["org"], "jobs.org", org_id=j["org_id"]), confirmed(j["org_status"])) if not j["org_personal"] else join(j["employer"] or "Private employer", pill("Posted by a member, read by a checker", "gold"), a("See who posted", "jobs.org", org_id=j["org_id"]))], ["Type", JOBS[j["kind"]]], ["Place", f"{j['place']}, {REMOTE[j['remote']].lower()}"], ["People needed", j["people"]], ["Pay", j["pay"]], ["Last day", j["closes_on"]], ["You receive an answer before", later(j["answer_days"], j["closes_on"])], ["How often they answer in time", f"{rate}% of {n}" if rate is not None else "No history yet"], *([["Cost for you", j["fee"]]] if j["fee"] else []), *([["Paid placement", j["sponsor"]]] if j["sponsor"] else [])]),
                dict(block="text", title="What you will do", body=j["duties"]), dict(block="text", title="Steps of the selection", body=j["stages"]),
                note(join("Skills:", *[pill(s, "green" if s.lower() in have else "blue") for s in skills], *(["Green ones are on your profile."] if have else [])), "blue") if skills else None,
                own_fit(j, me) if me and not role else note(join(a("See the best candidates", "jobs.best", job_id=job_id), a("Applications", "jobs.applicants", job_id=job_id)), "green") if role and not j["org_personal"] and j["status"] == "published" else None,
                note(outside("Official page of this opportunity", j["link"]), "blue") if j["link"] else None,
                note("This is an investment, and you can lose all the money. Ingazi does not recommend it and does not hold money.", "red") if j["kind"] == "invest" else None,
                note(join("You applied on", mine_["at"][:10], pill(APPLY[mine_["status"]], "blue"), mine_["reason"], act("Withdraw", url, "ghost", confirm="Withdraw your application?", do="withdraw") if mine_["status"] not in ("withdrawn", "declined") else ""), "green") if mine_ else
                form("Apply", url, [field("do", "", "hidden", value="apply"), field("letter", "Why you, in your own words", "textarea", help="Your profile is sent with it. Name one piece of work that shows you can do this."), field("file", "CV or document", "file", False, accept="image/*,.pdf,.docx,.xlsx,.pptx,.txt", help="Optional. Your Ingazi profile also prints as a CV."), field("doc_id", "Or one of my documents", "select", False, options=[("", "None")] + [(d["id"], d["title"]) for d in db.all("SELECT id,title FROM docs WHERE user_id=? ORDER BY id DESC", me["id"])])], "Send", open=True, tone="green") if me and not over and not role else note(a("Sign in to apply", "auth.login"), "blue") if not me and not over else note("This opportunity is closed.", "gold") if over else None,
                note(join(act("Remove from saved" if saved else "Save", url, "ghost", do="save"), a("Report this opportunity", "trust.report", kind="job", target=job_id) if j["status"] == "published" and not role else "", a("Applications", "jobs.applicants", job_id=job_id) if role else "", a("Change", "jobs.write", id=job_id) if role and j["status"] != "closed" else "", act("Close it", url, "ghost", do="close") if role and j["status"] == "published" else ""), "blue") if me else None)


@bp.get("/applications")
@need()
def mine():
    rows = get_db().all("SELECT p.*,j.title,j.closes_on,j.answer_days,o.name FROM applies p JOIN jobs j ON j.id=p.job_id JOIN orgs o ON o.id=j.org_id WHERE p.user_id=? ORDER BY p.id DESC", g.user["id"])
    return page("My applications", table("", ["Opportunity", "Status", "Answer promised before"], [[stack(a(r["title"], "jobs.show", job_id=r["job_id"]), r["name"]), join(pill(APPLY[r["status"]], "red" if r["status"] == "declined" else "green" if r["status"] in ("talk", "offer") else "blue"), r["reason"]), later(r["answer_days"], r["closes_on"])] for r in rows], "You did not apply yet."))


@bp.get("/organisations/<int:org_id>/opportunities")
@need()
def ours(org_id):
    if not my_role(org_id):
        abort(403)
    db = get_db()
    personal = db.val("SELECT personal FROM orgs WHERE id=?", org_id)
    rows = db.all("SELECT j.*,(SELECT COUNT(*) FROM applies p WHERE p.job_id=j.id AND p.status<>'withdrawn') AS n,(SELECT COUNT(*) FROM applies p WHERE p.job_id=j.id AND p.status IN ('sent','seen')) AS w FROM jobs j WHERE j.org_id=? ORDER BY j.id DESC", org_id)
    return page("Our opportunities", table("", ["Title", "Status", "Applications", "Without an answer", "Candidates"], [[a(r["title"], "jobs.show", job_id=r["id"]), pill(r["status"].replace("_", " "), TONE[r["status"]]), a(r["n"], "jobs.applicants", job_id=r["id"]), r["w"], a("Best candidates", "jobs.best", job_id=r["id"]) if r["status"] == "published" and r["closes_on"] >= today() and not personal else ""] for r in rows]), actions=[("Publish", url_for("jobs.write", org=org_id))])


@bp.route("/opportunities/<int:job_id>/applications", methods=["GET", "POST"])
@need()
def applicants(job_id):
    """Everybody receives an answer, and a refusal carries a reason."""
    db = get_db()
    j = db.one("SELECT * FROM jobs WHERE id=?", job_id) or abort(404)
    if not my_role(j["org_id"]):
        abort(403)
    if request.method == "POST":
        p = db.one("SELECT * FROM applies WHERE id=?", row_id("id", "application", "SELECT 1 AS x FROM applies WHERE id=? AND job_id=?", job_id))
        status = choice("status", ("seen", "talk", "offer", "declined"))
        reason = text("reason", "Reason", required=status == "declined", limit=600)
        if p["status"] == "withdrawn":
            raise FormError("The person withdrew.")
        db.update("applies", p["id"], status=status, reason=reason, **({"answered_at": p["answered_at"] or now()} if status != "seen" else {}))
        notify([p["user_id"]], f"{j['title']}: {APPLY[status]}", url_for("jobs.mine"), "green" if status in ("talk", "offer") else "blue")
        return redirect(url_for("jobs.applicants", job_id=job_id))
    rows = db.all(f"SELECT p.id AS pid,p.letter,p.status,p.reason,p.at,{USER} FROM applies p JOIN users u ON u.id=p.user_id WHERE p.job_id=? AND p.status<>'withdrawn' AND u.active=1 ORDER BY p.id", job_id)
    blocks, data = [], match.people_data([r["id"] for r in rows]) if rows else {}
    for r in rows:
        f = file_of("apply", r["pid"])
        fits = match.fit(j, db.one("SELECT id,headline,about,place,open_to,open_who FROM users WHERE id=?", r["id"]), data[r["id"]])
        skills = ", ".join(s["name"] for s in db.all("SELECT name FROM skills WHERE user_id=? ORDER BY name LIMIT 12", r["id"]))
        blocks += [cards("", [card(r["names"], url_for("people.profile", username=r["username"]), r["headline"], r["letter"], face(r), [pill(APPLY[r["status"]], "blue"), pill(f"{match.level(fits['points'])[0]}, {fits['points']} of 100", match.level(fits["points"])[1])], [a(f["name"], "files.show", file_id=f["id"])] if f else [], "Skills: " + (skills or "none on the profile"))]),
                   form(f"Answer {r['names']}", url_for("jobs.applicants", job_id=job_id), [field("id", "", "hidden", value=r["pid"]), field("status", "Answer", "select", options=[("talk", "Invite to talk"), ("offer", "Offer"), ("declined", "Not selected"), ("seen", "Only mark as read")]), field("reason", "Words to the person", "textarea", False, help="A refusal needs a true reason that helps the person next time.")], "Send the answer", tone="green")]
    return page("Applications: " + j["title"], note(f"In the order they came. Nobody can pay to stand higher. The match only compares words of the profile with this opportunity: read each person before you decide. You promised an answer before {later(j['answer_days'], j['closes_on'])}.", "gold"), *blocks, None if rows else note("No application yet.", "blue"))


# ---------- the best candidates ----------
def own_fit(j, me):
    """The same points that a Page would see, shown to the person first, with what is missing."""
    f = match.fit(j, me, match.people_data([me["id"]])[me["id"]])
    name, tone = match.level(f["points"])
    return note(join(pill(f"{name}, {f['points']} of 100", tone), "You have: " + "; ".join(f["why"]) + "." if f["why"] else "Your profile says nothing about this work yet.", "Not on your profile: " + ", ".join(f["missing"]) + "." if f["missing"] else "", a("Improve my profile", "people.mine"), "Only you see this."), "blue")


@bp.route("/opportunities/<int:job_id>/candidates", methods=["GET", "POST"])
@sellable("candidates", "See the best candidates", "GET")
@sellable("invite", "Invite a candidate", "POST")
@need()
def best(job_id):
    db, me = get_db(), g.user
    j = db.one("SELECT j.*,o.name AS org,o.personal AS org_personal FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.id=? AND o.hidden=0", job_id) or abort(404)
    if my_role(j["org_id"]) not in ("admin", "recruiter"):
        abort(403)
    if j["org_personal"] or j["status"] != "published" or j["closes_on"] < today():
        raise FormError("Candidates are found for open opportunities of a Page." if j["org_personal"] else "This opportunity is not open.")
    url, found = url_for("jobs.best", job_id=job_id), match.candidates(j)
    asked = {r["user_id"] for r in db.all("SELECT user_id FROM invites WHERE job_id=?", job_id)}
    if request.method == "POST":
        may_reach()
        uid = row_id("user_id", "person", "SELECT 1 AS x FROM users WHERE id=?")
        if uid not in {f["id"] for f in found}:
            raise FormError("This person is not in the list any more.")
        if len(asked) >= access.amount(me, "invites"):
            raise FormError(f"{access.amount(me, 'invites')} invitations for one opportunity is the limit.")
        if uid not in asked:
            db.add("invites", job_id=job_id, user_id=uid, by_id=me["id"], at=now())
            notify([uid], f"{j['org']} invites you to apply: {j['title']}", url_for("jobs.show", job_id=job_id), "green")
        flash("Invited. The person decides to apply or not.", "green")
        return redirect(url)
    rows = []
    for f in found:
        name, tone = match.level(f["points"])
        rows.append(card(f["names"], url_for("people.profile", username=f["username"]), f["headline"], "Fits: " + "; ".join(f["why"]) + ("\nNot on the profile: " + ", ".join(f["missing"]) if f["missing"] else ""), face(f), [pill(f"{name}, {f['points']} of 100", tone)] + ([pill("Invited", "green")] if f["id"] in asked else []), [] if f["id"] in asked else [act("Invite to apply", url, "green", user_id=f["id"])], f["place"]))
    return page("Best candidates", note("Points: skills 50, experience 20, place 10, job preferences 20. A skill that somebody confirmed counts more. Name, photo, age and gender never count. The list helps you to look; you decide.", "gold"),
                cards("", rows, "Nobody matches yet. Write the skills of this opportunity in simple words, separated by commas."), sub=f"{j['title']} · {j['org']}", actions=[("The opportunity", url_for("jobs.show", job_id=job_id)), ("Applications", url_for("jobs.applicants", job_id=job_id))])


@bp.route("/opportunities/preferences", methods=["GET", "POST"])
@need()
def prefs():
    """What a member wants. A Page sees it only as a reason in its list of candidates."""
    db, me = get_db(), g.user
    if request.method == "POST":
        kinds = " ".join(k for k in request.form.getlist("kinds") if k in JOBS)
        remote = request.form.get("remote") if request.form.get("remote") in REMOTE else ""
        db.run("INSERT INTO wants (user_id,kinds,remote,places,at) VALUES (?,?,?,?,?) ON CONFLICT (user_id) DO UPDATE SET kinds=excluded.kinds,remote=excluded.remote,places=excluded.places,at=excluded.at", me["id"], kinds, remote, text("places", "Places", False, 200), now())
        db.update("users", me["id"], findable=int(bool(request.form.get("findable"))))
        flash("Saved.", "green")
        return redirect(url_for("jobs.prefs"))
    w = db.one("SELECT * FROM wants WHERE user_id=?", me["id"]) or dict(kinds="", remote="", places="")
    hidden = me["door"] == "links" or not me["searchable"]
    return page("My job preferences", note("Your profile is closed to members or to search, so Pages do not see you among candidates.", "gold") if hidden else None,
                form("What do you look for?", url_for("jobs.prefs"), [field("kinds", "Types", "checks", False, w["kinds"].split(), list(JOBS.items())), field("remote", "Where", "select", False, w["remote"], [("", "Anywhere")] + list(REMOTE.items())), field("places", "Places", required=False, value=w["places"], maxlength=200, help="Example: Kigali, Huye, Musanze"), field("findable", "Pages can find me as a candidate", "checkbox", False, me["findable"])], "Save", open=True),
                note("A Page sees what members can already read on your profile, and these preferences when they fit. It never sees what you saved, liked or applied for elsewhere.", "blue"))


# ---------- the checkers ----------
@bp.route("/check-desk", methods=["GET", "POST"])
@need("check")
def desk():
    db, me = get_db(), g.user
    if request.method == "POST":
        kind, ok, words = choice("kind", ("org", "job")), choice("do", ("yes", "no")) == "yes", text("words", "Reason", required=request.form.get("do") == "no", limit=1000)
        if kind == "org":
            o = db.one("SELECT * FROM orgs WHERE id=?", row_id("id", "organisation", "SELECT 1 AS x FROM orgs WHERE id=? AND status='asked'"))
            if my_role(o["id"]):
                raise FormError("You work on this page. Another checker must decide.")
            db.update("orgs", o["id"], status="confirmed" if ok else "unconfirmed", checked_by=me["id"], checked_at=now(), answer=words)
            db.run("DELETE FROM files WHERE context='proof' AND context_id=?", o["id"])  # keep the result, not the document
            notify([r["user_id"] for r in db.all("SELECT user_id FROM org_staff WHERE org_id=?", o["id"])], f"{o['name']}: " + ("confirmed" if ok else "more proof is needed"), url_for("jobs.org", org_id=o["id"]), "green" if ok else "gold")
            log(f"Organisation {o['id']}: {'confirmed' if ok else 'sent back'}", words)
        else:
            j = db.one("SELECT * FROM jobs WHERE id=?", row_id("id", "opportunity", "SELECT 1 AS x FROM jobs WHERE id=? AND status='submitted'"))
            if my_role(j["org_id"]):
                raise FormError("You work on this page. Another checker must decide.")
            db.update("jobs", j["id"], status="published" if ok else "needs_changes", review=words, checked_by=me["id"])
            notify([j["by_id"]], f"{j['title']}: " + ("published" if ok else "please change something"), url_for("jobs.show", job_id=j["id"]), "green" if ok else "gold")
            if ok:
                tell(j["id"])
            log(f"Opportunity {j['id']}: {'published' if ok else 'sent back'}", words)
        return redirect(url_for("jobs.desk"))
    url = url_for("jobs.desk")
    decide = lambda kind, rid: form("Decide", url, [field("kind", "", "hidden", value=kind), field("id", "", "hidden", value=rid), field("do", "Decision", "select", options=[("yes", "Good"), ("no", "Send back")]), field("words", "Words to the organisation", "textarea", False, help="Needed when you send it back.")], "Save", open=True, tone="green")
    blocks = []
    for o in db.all("SELECT * FROM orgs WHERE status='asked' ORDER BY id LIMIT 20"):
        f = file_of("proof", o["id"])
        blocks += [dict(block="heading", text=o["name"], link=url_for("jobs.org", org_id=o["id"])), table("Organisation", ["", ""], [["Type", ORGS[o["kind"]]], ["Website", o["site"] or "none"], ["Proof", o["proof"]], ["Document", a(f["name"], "files.show", file_id=f["id"]) if f else "none"]]), decide("org", o["id"])]
    for j in db.all("SELECT j.*,o.name AS org,o.status AS org_status,o.personal AS org_personal FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.status='submitted' ORDER BY j.id LIMIT 20"):
        blocks += [dict(block="heading", text=j["title"], link=url_for("jobs.show", job_id=j["id"])), note("Why a person checks: it " + "; it ".join(j["flags"].split("; ")), "red") if j["flags"] else None, table("Opportunity", ["", ""], [["Organisation", join(j["org"], confirmed(j["org_status"]))], ["Pay", j["pay"]], ["Cost", j["fee"] or "none"], ["What", j["duties"][:700]]]), decide("job", j["id"])]
    return page("To check", *blocks, None if blocks else note("Nothing waits.", "green"))
