"""Marketplace: farm produce, goods and local services (from Hafi Connect). A checker approves each listing."""
from flask import Blueprint, abort, flash, g, redirect, request, url_for

from .. import identity, places_filter
from ..db import get_db
from ..helpers import FormError, choice, log, notify, now, row_id, staff, text, today, whole
from ..people import ids, walled
from ..security import can, may_reach, need
from ..ui import a, act, card, cards, field, form, join, money, note, page, pill, search_box, stack
from ..words import DISTRICTS, MARKET

bp = Blueprint("market", __name__)
MOST = 5  # listings one person can have waiting or on sale
SELECT = "SELECT p.*,u.names,u.username,f.id AS photo FROM products p JOIN users u ON u.id=p.user_id LEFT JOIN files f ON f.context='product' AND f.context_id=p.id"


def _most(me):
    return 20 if me["premium_until"] >= today() else MOST


def _where(p):
    return ", ".join(x for x in (p["cell"], p["sector"], p["district"]) if x)


def _card(p):
    pic = ""
    if p["photo"]:
        from markupsafe import Markup
        pic = Markup('<img class="face" src="{}" alt="" loading="lazy" width="48" height="48">').format(url_for("files.show", file_id=p["photo"]))
    price = money(p["price"]) + (f" per {p['unit']}" if p["unit"] else "")
    return card(p["title"], url_for("market.show", row=p["id"]), f"{price} · {_where(p)}", p["about"][:140], pic, small=("Featured (paid) · " if p["featured_until"] >= today() else "") + f"{MARKET.get(p['kind'], '')} · {p['names']}")


@bp.route("/market", methods=["GET", "POST"])
def index():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        new = _read(request.form)
        if db.val("SELECT COUNT(*) FROM products WHERE user_id=? AND status IN ('waiting','approved') AND hidden=0", me["id"]) >= _most(me):
            raise FormError(f"{_most(me)} listings at one time is the limit.")
        pid = db.insert("products", user_id=me["id"], at=now(), **new)
        _photo(pid)
        notify(staff("check", but=(me["id"],)), "A market listing waits", url_for("market.desk"), "gold")
        flash("Saved. It appears after a checker approves it.", "green")
        return redirect(url_for("market.show", row=pid))
    q, place = request.args.get("q", "").strip()[:60], places_filter.chosen()
    where, params = ["p.status='approved'", "p.hidden=0", "u.active=1", "u.state='normal'", f"p.user_id NOT IN ({ids(walled())})"], []
    more, values = places_filter.clauses(place, prefix="p.")
    where, params = where + more, params + values
    if q:
        where.append("(LOWER(p.title) LIKE ? OR LOWER(p.about) LIKE ?)")
        params += [f"%{q.lower()}%"] * 2
    rows = db.all(SELECT + " WHERE " + " AND ".join(where) + " ORDER BY (p.featured_until>=?) DESC, p.id DESC LIMIT 100", *params, today())
    mine = db.all(SELECT + " WHERE p.user_id=? AND p.hidden=0 ORDER BY p.id DESC", me["id"]) if me else []
    return page("Market", places_filter.block(place, q),
                cards("", [_card(p) for p in rows], "Nothing matches yet."),
                cards("My listings", [dict(_card(p), pills=[pill(p["status"])]) for p in mine]) if mine else None,
                form("Sell something", url_for("market.index"), _fields({}), "Send for approval") if me else None)


def _read(data):
    return dict(kind=choice("kind", MARKET, "type"), title=text("title", limit=80), about=text("about", "Description", limit=1000), price=whole("price", "Price", 0, 1_000_000_000), unit=text("unit", required=False, limit=20),
                district=choice("district", DISTRICTS, "district"), sector=text("sector", required=False, limit=60), cell=text("cell", required=False, limit=60), status="waiting", note="")


def _photo(pid):
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return
    data = identity.read_photo(upload, "Photo")
    identity.ai_note(data, "Photo")
    db = get_db()
    db.run("DELETE FROM files WHERE context='product' AND context_id=?", pid)
    db.insert("files", name="photo.jpg", mime="image/jpeg", size=len(data), data=data, owner_id=g.user["id"], context="product", context_id=pid)


def _fields(v):
    f = lambda n, label, t="text", r=True, **k: field(n, label, t, r, v.get(n, ""), **k)
    return [f("kind", "Type", "select", options=list(MARKET.items())), f("title", "Title", maxlength=80), f("about", "Description", "textarea"), f("price", "Price (RWF)", "number", min=0), f("unit", "Unit (kg, piece, day)", r=False),
            f("district", "District", "select", options=[(d, d) for d in DISTRICTS]), f("sector", "Sector", r=False), f("cell", "Cell", r=False), field("file", "Photo", "file", False, accept="image/*")]


@bp.route("/market/<int:row>", methods=["GET", "POST"])
def show(row):
    db, me = get_db(), g.user
    p = db.one(SELECT + " WHERE p.id=? AND p.hidden=0 AND u.active=1", row) or abort(404)
    own = bool(me) and me["id"] == p["user_id"]
    if p["user_id"] in walled() or (p["status"] != "approved" and not own and not can(me, "check")):
        abort(404)
    url = url_for("market.show", row=row)
    if request.method == "POST":
        if not own:
            abort(403)
        do = choice("do", ("sold", "remove", "save"), "action")
        if do == "save":
            may_reach()
            if p["status"] in ("sold", "rejected") and db.val("SELECT COUNT(*) FROM products WHERE user_id=? AND status IN ('waiting','approved') AND hidden=0", me["id"]) >= _most(me):
                raise FormError(f"{_most(me)} listings at one time is the limit.")
            db.update("products", row, **_read(request.form))
            _photo(row)
            flash("Saved. A checker reads the change before it is shown.", "green")
            return redirect(url)
        db.update("products", row, **({"status": "sold"} if do == "sold" else {"hidden": 1}))
        return redirect(url_for("market.index"))
    premium = db.val("SELECT premium_until FROM users WHERE id=?", p["user_id"]) >= today()
    blocks = [dict(block="text", title=f"{money(p['price'])}{' per ' + p['unit'] if p['unit'] else ''} · {_where(p)}", body=p["about"])]
    if p["photo"]:
        blocks.insert(0, note(a("See the photo", "files.show", file_id=p["photo"]), "blue"))
    if own:
        blocks.append(note(join(pill(p["status"]), p["note"], act("Mark as sold", url, "green", do="sold"), act("Remove", url, "ghost", do="remove")), "gold"))
        blocks.append(form("Change this listing", url, [field("do", "", "hidden", value="save")] + _fields(p), "Save"))
    else:
        blocks.append(note(join("Seller:", a(p["names"], "people.profile", username=p["username"]), a("Write to the seller", "talks.start", username=p["username"]), a("Report", "trust.report", kind="product", target=row)), "blue"))
        if me:
            blocks.append(note(join(act("Save or unsave", url_for("extras.save", kind="product", target=row), "ghost"), pill("Premium seller", "gold") if premium else ""), "blue"))
        blocks.append(note("Never pay before you have seen the goods.", "gold"))
    return page(p["title"], *blocks)


@bp.route("/market/desk", methods=["GET", "POST"])
@need("check")
def desk():
    db, me = get_db(), g.user
    if request.method == "POST":
        pid = row_id("id", "listing", "SELECT 1 AS x FROM products WHERE id=? AND user_id<>? AND status='waiting'", me["id"])
        ok = choice("do", ("approve", "refuse"), "decision") == "approve"
        why = "" if ok else text("note", "Reason", limit=300)
        db.update("products", pid, status="approved" if ok else "rejected", note=why)
        p = db.one("SELECT user_id,title FROM products WHERE id=?", pid)
        log("Listing " + ("approved" if ok else "refused"), f"listing {pid}")
        notify([p["user_id"]], f"{p['title']}: {'approved' if ok else 'not accepted'}", url_for("market.show", row=pid), "green" if ok else "red")
        return redirect(url_for("market.desk"))
    blocks = []
    for p in db.all(SELECT + " WHERE p.status='waiting' AND p.hidden=0 AND p.user_id<>? ORDER BY p.id LIMIT 30", me["id"]):
        blocks.append(note(join(a(p["title"], "market.show", row=p["id"]), f"{p['names']}: {p['about'][:200]}", act("Approve", url_for("market.desk"), "green", do="approve", id=p["id"])), "blue"))
        blocks.append(form(f"Refuse: {p['title']}", url_for("market.desk"), [field("id", "", "hidden", value=p["id"]), field("do", "", "hidden", value="refuse"), field("note", "Reason")], "Refuse", tone="red"))
    return page("Listings to check", *(blocks or [note("Nothing is waiting.", "green")]))
