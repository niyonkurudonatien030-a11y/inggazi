"""Marketplace: traders show goods, people buy or ask for what they need, and approved deliverers carry it.

Ingazi holds no money. The buyer keeps a code of four numbers and gives it only when the goods are in their hands.
"""
import secrets

from flask import Blueprint, abort, flash, g, redirect, request, url_for

from ..access import sellable
from .. import access, identity, places_filter
from ..db import get_db
from ..helpers import FormError, choice, day, later, log, notify, now, row_id, staff, text, today, whole
from ..people import USER, ids, linked, reachable, walled
from ..rules import signs
from ..security import can, may_reach, need, record_attempt, too_many_attempts
from ..suggest import words
from ..ui import a, act, card, cards, face, field, form, join, money, note, page, person_card, pill, stack, table, tabs
from ..words import BUY, DISTRICTS, MARKET, PROVINCES, QUALITY, VEHICLES

bp = Blueprint("market", __name__)
TOP = 1_000_000_000
SELECT = "SELECT p.*,u.names,u.username,o.name AS org,(SELECT MIN(f.id) FROM files f WHERE f.context='product' AND f.context_id=p.id) AS photo FROM products p JOIN users u ON u.id=p.user_id LEFT JOIN orgs o ON o.id=p.org_id AND o.hidden=0"
OPEN = ("asked", "agreed", "called", "taken", "carried")
TONE = {"asked": "gold", "agreed": "blue", "called": "gold", "taken": "blue", "carried": "blue", "done": "green", "declined": "red", "cancelled": "red"}


def _most(me):
    return access.amount(me, "listings")


def _room(me):
    """Stops a person at the limit of listings, counting only those that wait or are on sale."""
    if get_db().val("SELECT COUNT(*) FROM products WHERE user_id=? AND status IN ('waiting','approved') AND hidden=0", me["id"]) >= _most(me):
        raise FormError(f"{_most(me)} listings at one time is the limit.")


def _where(p):
    return ", ".join(x for x in (p["cell"], p["sector"], p["district"]) if x)


def _price(p):
    return money(p["price"]) + (f" per {p['unit']}" if p["unit"] else "")


def _left(p):
    return "" if p["qty"] is None else "Sold out" if p["qty"] < p["least"] else f"{p['qty']:,} {p['unit'] or 'left'}{' left' if p['unit'] else ''}"


def tile(p, mark=""):
    return dict(link=url_for("market.show", row=p["id"]), photo=p["photo"] and url_for("files.show", file_id=p["photo"]), title=p["title"], price=_price(p), small=" · ".join(x for x in (p["district"], p["brand"], _left(p)) if x), who=p["org"] or p["names"], paid=p["featured_until"] >= today(), mark=mark)


def top(here):
    names = [("Buy", "index"), ("Wanted", "wanted"), ("Deliverers", "carriers")] + ([("My orders", "orders"), ("Sell", "sell")] if g.user else [])
    return tabs(*[(n, url_for("market." + e), e == here) for n, e in names])


def form_more(place, q):
    """Province, sector and cell, under the goods, because few people need them."""
    return dict(block="places", q=q, v=place, provinces=list(PROVINCES), districts=DISTRICTS, title="Search by province, sector or cell", open=bool(place["province"] or place["sector"] or place["cell"]))


# ---------- goods ----------
@bp.route("/market", methods=["GET", "POST"])
@sellable("sell", "Sell in the market", "POST")
def index():
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        new = _read()
        _room(me)
        pid = db.insert("products", user_id=me["id"], at=now(), **new)
        _photos(pid)
        notify(staff("check", but=(me["id"],)), "A market listing waits", url_for("market.desk"), "gold")
        flash("Saved. It appears after a checker approves it.", "green")
        return redirect(url_for("market.show", row=pid))
    q, place, kind = request.args.get("q", "").strip()[:60], places_filter.chosen(), request.args.get("kind", "")
    where, params = ["p.status='approved'", "p.hidden=0", "u.active=1", "u.state='normal'", f"p.user_id NOT IN ({ids(walled())})"], []
    more, values = places_filter.clauses(place, prefix="p.")
    where, params = where + more, params + values
    if q:
        where.append("(LOWER(p.title) LIKE ? OR LOWER(p.about) LIKE ? OR LOWER(p.brand) LIKE ?)")
        params += [f"%{q.lower()}%"] * 3
    if kind in MARKET:
        where.append("p.kind=?")
        params.append(kind)
    rows = db.all(SELECT + " WHERE " + " AND ".join(where) + " ORDER BY (p.featured_until>=?) DESC, p.id DESC LIMIT 100", *params, today())
    return page("Market", top("index"), dict(block="find", q=q, hint="Search goods", options=[("", "Every district")] + [(d, d) for d in DISTRICTS], chosen=place["district"], name="district"),
                tabs(("Everything", url_for("market.index"), kind not in MARKET), *[(n, url_for("market.index", kind=k), k == kind) for k, n in MARKET.items()]),
                dict(block="goods", title="", rows=[tile(p) for p in rows], empty="Nothing matches yet."),
                form_more(place, q), note(join("Not here?", a("Say what you want to buy", "market.wanted")), "blue"))


@bp.get("/market/sell")
@need()
def sell():
    me = g.user
    mine = get_db().all(SELECT + " WHERE p.user_id=? AND p.hidden=0 ORDER BY p.id DESC", me["id"])
    v = {"org_id": request.args.get("org", ""), "least": 1}
    return page("Sell", top("sell"), dict(block="goods", title="My listings", rows=[tile(p, p["status"]) for p in mine], empty="") if mine else None,
                form("Sell something", url_for("market.index"), _fields(v), "Send for approval", open=not mine or bool(v["org_id"])), note("A checker reads each listing before it is shown. A listing with clear photos and an exact quantity is approved faster.", "blue"))


def _my_pages():
    return get_db().all("SELECT o.id,o.name FROM org_staff s JOIN orgs o ON o.id=s.org_id WHERE s.user_id=? AND o.hidden=0 AND o.personal=0 AND s.role='admin' ORDER BY o.name", g.user["id"])


def page_choice():
    """The Page that offers it, or None for the person."""
    if not request.form.get("org_id"):
        return None
    return row_id("org_id", "Page", "SELECT 1 AS x FROM org_staff WHERE org_id=? AND user_id=? AND role='admin'", g.user["id"])


def _read():
    f = request.form
    new = dict(kind=choice("kind", MARKET, "type"), title=text("title", limit=80), about=text("about", "Description", limit=1000), price=whole("price", "Price", 0, TOP), unit=text("unit", required=False, limit=20), brand=text("brand", "Brand", False, 60),
               quality=choice("quality", QUALITY, "quality") if f.get("quality") else "", qty=whole("qty", "Quantity", 0, 10_000_000) if f.get("qty") else None, least=whole("least", "Smallest order", 1, 10_000_000) if f.get("least") else 1, delivers=int(bool(f.get("delivers"))), org_id=page_choice(),
               district=choice("district", DISTRICTS, "district"), sector=text("sector", required=False, limit=60), cell=text("cell", required=False, limit=60), status="waiting", note="")
    if new["qty"] is not None and new["qty"] < new["least"]:
        raise FormError("The quantity is smaller than the smallest order.")
    return new


def _photos(pid):
    """Up to four photos. New photos replace the old ones."""
    uploads = [u for u in request.files.getlist("file") if u and u.filename]
    if not uploads:
        return
    if len(uploads) > 4:
        raise FormError("Choose at most 4 photos.")
    found = [identity.read_photo(u, "Photo") for u in uploads]
    db = get_db()
    db.run("DELETE FROM files WHERE context='product' AND context_id=?", pid)
    for data in found:
        identity.ai_note(data, "Photo")
        db.insert("files", name="photo.jpg", mime="image/jpeg", size=len(data), data=data, owner_id=g.user["id"], context="product", context_id=pid)


def _fields(v):
    f = lambda n, label, t="text", r=True, **k: field(n, label, t, r, v.get(n, ""), **k)
    mine = _my_pages()
    return [f("kind", "Type", "select", options=list(MARKET.items())), f("title", "Name of the product", maxlength=80), f("brand", "Brand", r=False, maxlength=60), f("quality", "Quality", "select", False, options=[("", "Choose")] + list(QUALITY.items())), f("about", "Description", "textarea", maxlength=1000, help="Say size, age, what is included and what is not perfect."),
            field("file", "Photos", "file", False, accept="image/*", multiple="multiple", help="Up to 4 real photos."), f("price", "Price (RWF)", "number", min=0), f("unit", "Price for one", r=False, maxlength=20, help="Example: kg, piece, litre, bag"), f("qty", "Quantity you have", "number", False, min=0, help="It goes down by itself when you accept an order. Empty: buyers ask you."), f("least", "Smallest order", "number", False, min=1),
            f("district", "District", "select", options=[(d, d) for d in DISTRICTS]), f("sector", "Sector", r=False), f("cell", "Cell", r=False), f("delivers", "It can be delivered to the buyer", "checkbox", False)] + ([f("org_id", "Who sells", "select", False, options=[("", "Myself")] + [(o["id"], o["name"]) for o in mine])] if mine else [])


@bp.route("/market/<int:row>", methods=["GET", "POST"])
def show(row):
    db, me = get_db(), g.user
    p = db.one(SELECT + " WHERE p.id=? AND p.hidden=0 AND u.active=1", row) or abort(404)
    own = bool(me) and me["id"] == p["user_id"]
    if p["user_id"] in walled() or (p["status"] != "approved" and not own and not can(me, "check")):
        abort(404)
    url = url_for("market.show", row=row)
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        do = choice("do", ("sold", "remove", "save", "stock", "buy"), "action")
        if do == "buy":
            return buy(p, own)
        if not own:
            abort(403)
        if do == "stock":
            db.update("products", row, qty=whole("qty", "Quantity", 0, 10_000_000))
            flash("The quantity is changed.", "green")
            return redirect(url)
        if do == "save":
            may_reach()
            if p["status"] in ("sold", "rejected"):
                _room(me)
            db.update("products", row, **_read())
            _photos(row)
            flash("Saved. A checker reads the change before it is shown.", "green")
            return redirect(url)
        db.update("products", row, **({"status": "sold"} if do == "sold" else {"hidden": 1}))
        return redirect(url_for("market.sell"))
    premium = access.may(db.one("SELECT * FROM users WHERE id=?", p["user_id"]), "badge")
    photos = [url_for("files.show", file_id=f["id"]) for f in db.all("SELECT id FROM files WHERE context='product' AND context_id=? ORDER BY id", row)]
    done = db.val("SELECT COUNT(*) FROM buys b JOIN products x ON x.id=b.product_id WHERE x.user_id=? AND b.status='done'", p["user_id"])
    facts = [["Price", _price(p)], ["Quantity", _left(p) or "Ask the seller"], *([["Smallest order", f"{p['least']:,} {p['unit']}"]] if p["least"] > 1 else []), *([["Brand", p["brand"]]] if p["brand"] else []), *([["Quality", QUALITY[p["quality"]]]] if p["quality"] in QUALITY else []),
             ["Where", _where(p)], ["Delivery", "Possible, with an approved deliverer" if p["delivers"] else "Pick it up"], ["Seller", join(a(p["org"], "jobs.org", org_id=p["org_id"]) if p["org"] else "", a(p["names"], "people.profile", username=p["username"]), pill("Seller with a package", "gold") if premium else "")], ["Orders received by buyers", done]]
    blocks = [dict(block="photos", rows=photos, title=p["title"]) if photos else None, table("", ["", ""], facts), dict(block="text", title="", body=p["about"])]
    if own:
        blocks += [note(join(pill(p["status"]), p["note"], a("Orders", "market.orders"), act("Mark as sold", url, "green", do="sold") if p["status"] == "approved" else "", act("Remove", url, "ghost", "Remove this listing?", do="remove")), "gold"),
                   form("Change the quantity", url, [field("do", "", "hidden", value="stock"), field("qty", "Quantity you have now", "number", value=p["qty"], min=0)], "Save", note="This does not wait for a checker."),
                   form("Change this listing", url, [field("do", "", "hidden", value="save")] + _fields(p), "Save")]
    else:
        full = p["qty"] is not None and p["qty"] < p["least"]
        if p["status"] == "approved" and me and not full:
            ways = [("pick", "I pick it up")] + ([("deliver", "Bring it to me")] if p["delivers"] else [])
            blocks.append(form("Buy", url, [field("do", "", "hidden", value="buy"), field("qty", f"How many{' (' + p['unit'] + ')' if p['unit'] else ''}", "number", value=p["least"], min=p["least"], **({"max": p["qty"]} if p["qty"] is not None else {})), field("way", "How do you get it?", "select", options=ways), field("address", "Where to bring or meet", maxlength=200, help="Sector and a place that is easy to find."), field("words", "Words to the seller", "textarea", False, maxlength=600)], "Send the order", open=True, tone="green", note="You pay nothing now. Pay the seller directly when you see the goods."))
        elif full:
            blocks.append(note("Sold out for now. Write to the seller, or say what you want under Wanted.", "gold"))
        elif not me:
            blocks.append(note(a("Sign in to buy", "auth.login"), "blue"))
        blocks.append(note(join(a("Write to the seller", "talks.start", username=p["username"]), a("Report", "trust.report", kind="product", target=row), act("Save or unsave", url_for("extras.save", kind="product", target=row), "ghost") if me else ""), "blue"))
        blocks.append(note("Never pay before you have seen the goods.", "gold"))
    return page(p["title"], *blocks)


# ---------- orders ----------
def buy(p, own):
    db, me = get_db(), g.user
    if own:
        raise FormError("This is your own product.")
    if p["status"] != "approved" or not reachable(p["user_id"]):
        raise FormError("This product is not on sale.")
    if p["user_id"] not in linked():
        may_reach()
    qty, way = whole("qty", "How many", p["least"], 10_000_000), choice("way", ("pick", "deliver") if p["delivers"] else ("pick",), "how you get it")
    if p["qty"] is not None and qty > p["qty"]:
        raise FormError(f"The seller has {p['qty']:,} now.")
    if db.val(f"SELECT COUNT(*) FROM buys WHERE product_id=? AND buyer_id=? AND status IN {OPEN}", p["id"], me["id"]):
        raise FormError("You already have an open order for this product.")
    bid = db.insert("buys", product_id=p["id"], buyer_id=me["id"], qty=qty, price=p["price"], words=text("words", "Words", False, 600), way=way, address=text("address", "Where to bring or meet", limit=200), code=f"{secrets.randbelow(9000) + 1000}", at=now())
    notify([p["user_id"]], f"{me['names']} orders: {p['title']}", url_for("market.order", bid=bid), "gold")
    flash("Your order is sent.", "green")
    return redirect(url_for("market.order", bid=bid))


ORDER = "SELECT b.*,p.title,p.unit,p.user_id AS seller_id,p.district,p.sector,p.cell,s.names AS seller,s.username AS seller_name,c.names AS buyer,c.username AS buyer_name,k.names AS carrier,k.username AS carrier_name FROM buys b JOIN products p ON p.id=b.product_id JOIN users s ON s.id=p.user_id JOIN users c ON c.id=b.buyer_id LEFT JOIN users k ON k.id=b.carrier_id"


@bp.get("/market/orders")
@need()
def orders():
    db, me = get_db(), g.user["id"]
    show_ = lambda r: [stack(a(r["title"], "market.order", bid=r["id"]), f"{r['qty']:,} {r['unit']} · {r['buyer'] if r['seller_id'] == me else r['seller']} · {r['at'][:10]}"), pill(BUY[r["status"]], TONE[r["status"]])]
    rows = db.all(ORDER + " WHERE b.buyer_id=? OR p.user_id=? OR (b.carrier_id=? AND b.status IN ('called','taken','carried','done')) ORDER BY b.id DESC LIMIT 200", me, me, me)
    part = lambda test, title, empty="": table(title, ["Order", "Now"], [show_(r) for r in rows if test(r)], empty) if empty or any(test(r) for r in rows) else None
    return page("My orders", top("orders"), part(lambda r: r["seller_id"] == me and r["status"] in OPEN, "I sell"), part(lambda r: r["carrier_id"] == me and r["status"] in OPEN, "I deliver"), part(lambda r: r["buyer_id"] == me and r["status"] in OPEN, "I buy", "No open order."), part(lambda r: r["status"] not in OPEN, "Finished"))


def _back_in_stock(b):
    if b["status"] in ("agreed", "called", "taken"):
        get_db().run("UPDATE products SET qty=qty+? WHERE id=? AND qty IS NOT NULL", b["qty"], b["product_id"])


@bp.route("/market/orders/<int:bid>", methods=["GET", "POST"])
@need()
def order(bid):
    """Asked, accepted, given to a deliverer or picked up, received. Each step belongs to one person."""
    db, me = get_db(), g.user["id"]
    b = db.one(ORDER + " WHERE b.id=?", bid) or abort(404)
    buyer, seller, carrier = b["buyer_id"] == me, b["seller_id"] == me, b["carrier_id"] == me and b["status"] in ("called", "taken", "carried", "done")
    if not (buyer or seller or carrier):
        abort(404)
    url, all_ = url_for("market.order", bid=bid), [x for x in (b["buyer_id"], b["seller_id"], b["carrier_id"]) if x and x != me]
    if request.method == "POST":
        do = choice("do", ("accept", "decline", "cancel", "call", "take", "refuse", "goods", "code", "got"), "step")

        def move(old, new, right, say, **more):
            if not right:
                abort(403)
            if b["status"] not in old or not db.move("buys", bid, b["status"], new, **more):
                raise FormError("This step is not possible now. Look at the order again.")
            notify(all_, f"{b['title']}: {say}", url, "red" if new in ("declined", "cancelled") else "green")

        if do == "accept":
            if not seller:
                abort(403)
            if db.run("UPDATE products SET qty=CASE WHEN qty IS NULL THEN NULL ELSE qty-? END WHERE id=? AND (qty IS NULL OR qty>=?)", b["qty"], b["product_id"], b["qty"]).rowcount != 1:
                raise FormError("You do not have this quantity any more. Change the quantity of the listing, or decline.")
            move(("asked",), "agreed", True, "the seller accepted")
        elif do == "decline":
            move(("asked",), "declined", seller, "the seller declined", reason=text("reason", "Reason", limit=300))
        elif do == "cancel":
            why = text("reason", "Reason", limit=300)
            move(("asked", "agreed", "called", "taken") if buyer else ("agreed", "called", "taken"), "cancelled", buyer or seller, "cancelled", reason=why)
            _back_in_stock(b)
        elif do == "call":
            if b["way"] != "deliver":
                raise FormError("The buyer picks this order up.")
            uid = row_id("carrier_id", "deliverer", "SELECT 1 AS x FROM carriers WHERE user_id=? AND status='approved' AND user_id NOT IN (?,?)", b["buyer_id"], b["seller_id"])
            if not reachable(uid):
                raise FormError("This deliverer is not available.")
            move(("agreed",), "called", buyer or seller, "a deliverer is asked", carrier_id=uid, fee=whole("fee", "Fee", 0, 10_000_000))
            notify([uid], f"Delivery work: {b['title']}, {b['district']} to {b['address'][:60]}", url, "gold")
        elif do == "take":
            if not approved(me):
                abort(403)
            move(("called",), "taken", carrier, "the deliverer accepted")
        elif do == "refuse":
            move(("called", "taken"), "agreed", carrier, "the deliverer cannot come. Choose another one", carrier_id=None, fee=0)
            return redirect(url_for("market.orders"))
        elif do == "goods":
            move(("taken",), "carried", carrier, "on the way")
        elif do == "got":
            move(("agreed", "taken", "carried"), "done", buyer, "the buyer has it", done_at=now())
        elif do == "code":
            hand = carrier if b["way"] == "deliver" and b["carrier_id"] else seller
            if not hand:
                abort(403)
            key = f"buy|{bid}"
            if too_many_attempts(key, "", 5):
                raise FormError("Too many wrong codes. Wait 15 minutes, or ask the buyer to press “I have it”.")
            if request.form.get("code", "").strip() != b["code"]:
                record_attempt(key, "")
                db.commit()
                raise FormError("This is not the code of the buyer.")
            move(("carried",) if carrier else ("agreed",), "done", True, "received", done_at=now())
        return redirect(url)
    total, say = b["qty"] * b["price"], lambda *x: note(join(*x), "blue")
    steps = [("Order sent", True), ("Accepted by the trader", b["status"] in ("agreed", "called", "taken", "carried", "done"))] + ([("A deliverer accepted", b["status"] in ("taken", "carried", "done")), ("On the way", b["status"] in ("carried", "done"))] if b["way"] == "deliver" else []) + [("Received by the buyer", b["status"] == "done")]
    person = lambda names, user: a(names, "people.profile", username=user)
    blocks = [dict(block="ladder", title=BUY[b["status"]], steps=steps) if b["status"] not in ("declined", "cancelled") else note(f"{BUY[b['status']]}: {b['reason']}", "red"),
              table("", ["", ""], [["Product", a(b["title"], "market.show", row=b["product_id"])], ["Quantity", f"{b['qty']:,} {b['unit']}"], ["Goods", money(total)], *([["Delivery", money(b["fee"])], ["Together", money(total + b["fee"])]] if b["fee"] else []), ["Buyer", person(b["buyer"], b["buyer_name"])], ["Seller", person(b["seller"], b["seller_name"])], *([["Deliverer", person(b["carrier"], b["carrier_name"])]] if b["carrier"] else []), ["From", _where(b)], ["To" if b["way"] == "deliver" else "Meeting place", b["address"]], *([["Words", b["words"]]] if b["words"] else [])])]
    hid = lambda v: field("do", "", "hidden", value=v)
    if buyer and b["status"] in OPEN:
        blocks.append(dict(block="code", code=b["code"], say="Give this code only when the goods are in your hands. It says that you received them."))
    if seller and b["status"] == "asked":
        blocks += [say(act("Accept the order", url, "green", do="accept")), form("Decline", url, [hid("decline"), field("reason", "Reason", help="The buyer reads it.")], "Decline", tone="red")]
    if (buyer or seller) and b["status"] == "agreed" and b["way"] == "deliver":
        ready = db.all(f"SELECT {USER},c.vehicle,c.price,c.districts FROM carriers c JOIN users u ON u.id=c.user_id WHERE c.status='approved' AND u.active=1 AND u.state='normal' AND u.id NOT IN (?,?) AND u.id NOT IN ({ids(walled())}) ORDER BY u.names", b["buyer_id"], b["seller_id"])
        near = sorted(ready, key=lambda r: b["district"] not in r["districts"].split(","))
        blocks.append(form("Choose a deliverer", url, [hid("call"), field("carrier_id", "Deliverer", "select", options=[(r["id"], f"{r['names']}, {VEHICLES[r['vehicle']].lower()}, {r['price']}" + (f", works in {b['district']}" if b["district"] in r["districts"].split(",") else "")) for r in near]), field("fee", "Fee you agree on (RWF)", "number", min=0)], "Ask this deliverer", open=True, tone="green", note="Write to the deliverer first and agree on the fee. Say who pays it.") if near else note(join("No approved deliverer is free yet.", a("Deliverers", "market.carriers")), "gold"))
    if carrier and b["status"] == "called":
        blocks.append(say(f"The fee is {money(b['fee'])}.", act("Accept this delivery", url, "green", do="take"), act("I cannot", url, "ghost", do="refuse")))
    if carrier and b["status"] == "taken":
        blocks.append(say("Check the goods with the seller before you take them.", act("I have the goods", url, "green", do="goods"), act("I cannot", url, "ghost", do="refuse")))
    if carrier and b["status"] == "carried" or seller and b["status"] == "agreed" and b["way"] == "pick":
        blocks.append(form("Give the goods", url, [hid("code"), field("code", "Code of the buyer", inputmode="numeric", maxlength=4, autocomplete="off")], "Finish", open=True, tone="green"))
    if buyer and b["status"] in ("agreed", "taken", "carried"):
        blocks.append(say("No code was asked?", act("I have it", url, "ghost", "Did you receive everything?", do="got")))
    if (buyer and b["status"] in ("asked", "agreed", "called", "taken")) or (seller and b["status"] in ("agreed", "called", "taken")):
        blocks.append(form("Cancel this order", url, [hid("cancel"), field("reason", "Reason")], "Cancel the order", tone="red"))
    names = {b["buyer_id"]: b["buyer_name"], b["seller_id"]: b["seller_name"], b["carrier_id"]: b["carrier_name"]}
    label = {b["buyer_id"]: "the buyer", b["seller_id"]: "the seller", b["carrier_id"]: "the deliverer"}
    blocks.append(say(*[a(f"Write to {label[x]}", "talks.start", username=names[x]) for x in all_ if names.get(x)], a("Report a person", "trust.report", kind="person", target=all_[0]) if all_ else ""))
    return page("Order", *blocks, note("Ingazi holds no money. Pay when you see the goods, and keep the message of the payment.", "gold") if b["status"] in OPEN else None)


# ---------- wanted ----------
@bp.route("/market/wanted", methods=["GET", "POST"])
@sellable("wanted", "Ask for goods under Wanted", "POST")
def wanted():
    """People say what they want to buy, and traders answer."""
    db, me = get_db(), g.user
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        may_reach()
        if db.val("SELECT COUNT(*) FROM wishes WHERE user_id=? AND hidden=0 AND until>=?", me["id"], today()) >= 5:
            raise FormError("Five open requests is the limit. Close one first.")
        new = dict(title=text("title", "What do you want", limit=80), about=text("about", "Details", limit=800), amount=text("amount", "Quantity", False, 60), price=whole("price", "Price", 0, TOP) if request.form.get("price") else 0, district=choice("district", DISTRICTS, "district"), until=day("until", "Until"))
        if not today() <= new["until"] <= later(60):
            raise FormError("Choose a day in the next 60 days.")
        bad = signs(new["title"], new["about"])
        if bad:
            raise FormError("This text has a warning sign: it " + bad[0] + ". Change it first.")
        wid = db.insert("wishes", user_id=me["id"], at=now(), **new)
        want = words(new["title"])
        sellers = {p["user_id"] for p in db.all("SELECT p.user_id,p.title,p.about FROM products p JOIN users u ON u.id=p.user_id WHERE p.status='approved' AND p.hidden=0 AND u.active=1 AND p.user_id<>? ORDER BY p.id DESC LIMIT 500", me["id"]) if want & words(p["title"], p["about"])} - walled()
        notify(sorted(sellers)[:20], f"Somebody wants to buy: {new['title']}", url_for("market.wish", row=wid), "gold")
        flash("Published. Traders who sell something similar receive an alert.", "green")
        return redirect(url_for("market.wish", row=wid))
    rows = db.all(f"SELECT w.*,u.names,(SELECT COUNT(*) FROM answers x WHERE x.wish_id=w.id) AS n FROM wishes w JOIN users u ON u.id=w.user_id WHERE w.hidden=0 AND w.until>=? AND u.active=1 AND u.state='normal' AND w.user_id NOT IN ({ids(walled())}) ORDER BY w.id DESC LIMIT 100", today())
    return page("Wanted", top("wanted"), cards("", [card(r["title"], url_for("market.wish", row=r["id"]), " · ".join(x for x in (r["amount"], f"up to {money(r['price'])}" if r["price"] else "", r["district"]) if x), r["about"][:140], pills=[pill(f"{r['n']} offers" if r["n"] != 1 else "1 offer", "blue")] if r["n"] else [], small=f"{r['names']} · until {r['until']}") for r in rows], "Nobody asks for anything now."),
                form("Say what you want to buy", url_for("market.wanted"), [field("title", "What do you want?", maxlength=80), field("about", "Details", "textarea", maxlength=800, help="Size, brand, quality, and what it is for."), field("amount", "Quantity", required=False, maxlength=60), field("price", "Highest price (RWF)", "number", False, min=0), field("district", "Where", "select", options=[(d, d) for d in DISTRICTS]), field("until", "Until", "date", value=later(14), min=today(), max=later(60))], "Publish") if me else note(a("Sign in to ask", "auth.login"), "blue"))


@bp.route("/market/wanted/<int:row>", methods=["GET", "POST"])
def wish(row):
    db, me = get_db(), g.user
    w = db.one("SELECT w.*,u.names,u.username FROM wishes w JOIN users u ON u.id=w.user_id WHERE w.id=? AND w.hidden=0 AND u.active=1", row) or abort(404)
    if w["user_id"] in walled():
        abort(404)
    own, url, over = bool(me) and w["user_id"] == me["id"], url_for("market.wish", row=row), w["until"] < today()
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        if choice("do", ("offer", "stop")) == "stop":
            if not own:
                abort(403)
            db.update("wishes", row, hidden=1)
            return redirect(url_for("market.wanted"))
        if own or over or not reachable(w["user_id"]):
            raise FormError("You cannot answer this request.")
        may_reach()
        pid = row_id("product_id", "product", "SELECT 1 AS x FROM products WHERE id=? AND user_id=? AND status='approved' AND hidden=0", me["id"]) if request.form.get("product_id") else None
        db.run("INSERT INTO answers (wish_id,user_id,product_id,price,words,at) VALUES (?,?,?,?,?,?) ON CONFLICT (wish_id,user_id) DO UPDATE SET product_id=excluded.product_id,price=excluded.price,words=excluded.words,at=excluded.at", row, me["id"], pid, whole("price", "Your price", 0, TOP), text("words", "Your offer", limit=600), now())
        notify([w["user_id"]], f"{me['names']} has an offer: {w['title']}", url, "green")
        flash("Your offer is sent. Only this person sees it.", "green")
        return redirect(url)
    found = db.all(f"SELECT x.*,{USER},p.title FROM answers x JOIN users u ON u.id=x.user_id LEFT JOIN products p ON p.id=x.product_id AND p.hidden=0 AND p.status='approved' WHERE x.wish_id=? AND u.active=1 AND (?=1 OR x.user_id=?) ORDER BY x.price", row, int(own), me["id"] if me else 0)
    goods = db.all("SELECT id,title FROM products WHERE user_id=? AND status='approved' AND hidden=0 ORDER BY title", me["id"]) if me and not own else []
    return page(w["title"], table("", ["", ""], [["Quantity", w["amount"] or "Ask"], ["Highest price", money(w["price"]) if w["price"] else "Not said"], ["Where", w["district"]], ["Until", w["until"]], ["Asked by", a(w["names"], "people.profile", username=w["username"])]]), dict(block="text", title="", body=w["about"]),
                cards("Offers" if own else "My offer", [card(x["names"], url_for("people.profile", username=x["username"]), money(x["price"]), x["words"], face(x), acts=[a("See the product", "market.show", row=x["product_id"])] * bool(x["title"]) + ([a("Write", "talks.start", username=x["username"])] if own else []), small=x["at"]) for x in found], "No offer yet.") if own or found else None,
                form("I have this", url, [field("do", "", "hidden", value="offer"), field("price", "Your price (RWF)", "number", min=0), field("product_id", "One of my listings", "select", False, options=[("", "None")] + [(p["id"], p["title"]) for p in goods]), field("words", "Your offer", "textarea", maxlength=600, help="Quantity, quality, and when it is ready.")], "Send the offer", tone="green") if me and not own and not over else None,
                note(act("Close this request", url, "ghost", do="stop"), "blue") if own else note(a("Report", "trust.report", kind="wish", target=row), "blue") if me else note(a("Sign in to answer", "auth.login"), "blue"))


# ---------- deliverers ----------
def approved(uid):
    return bool(get_db().one("SELECT 1 AS x FROM carriers WHERE user_id=? AND status='approved'", uid))


@bp.route("/market/deliverers", methods=["GET", "POST"])
def carriers():
    db, me = get_db(), g.user
    mine = db.one("SELECT * FROM carriers WHERE user_id=?", me["id"]) if me else None
    known = bool(me and db.one("SELECT 1 AS x FROM id_checks WHERE user_id=? AND status='approved'", me["id"]))
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        if request.form.get("do") == "stop":
            db.run("DELETE FROM carriers WHERE user_id=?", me["id"])
            return redirect(url_for("market.carriers"))
        may_reach()
        if not known:
            raise FormError("Deliverers carry the goods of other people. Verify your identity first.")
        where = [d for d in request.form.getlist("districts") if d in DISTRICTS]
        if not where:
            raise FormError("Choose at least one district.")
        vehicle = choice("vehicle", VEHICLES, "how you travel")
        db.run("DELETE FROM carriers WHERE user_id=?", me["id"])
        db.add("carriers", user_id=me["id"], vehicle=vehicle, plate=text("plate", "Plate number", vehicle not in ("foot", "bicycle"), 20), districts=",".join(where), price=text("price", "Price", limit=120), about=text("about", "About", False, 500), at=now())
        notify(staff("check", but=(me["id"],)), "A deliverer waits for approval", url_for("market.desk"), "gold")
        flash("Sent. You receive work after a checker approves you.", "green")
        return redirect(url_for("market.carriers"))
    here = request.args.get("district", "")
    rows = [r for r in db.all(f"SELECT {USER},c.vehicle,c.price,c.districts,c.about AS words,(SELECT COUNT(*) FROM buys b WHERE b.carrier_id=c.user_id AND b.status='done') AS n FROM carriers c JOIN users u ON u.id=c.user_id WHERE c.status='approved' AND u.active=1 AND u.state='normal' AND u.id NOT IN ({ids(walled())}) ORDER BY u.names") if here not in DISTRICTS or here in r["districts"].split(",")]
    v = mine or {}
    f = lambda n, l, t="text", r=True, **k: field(n, l, t, r, v.get(n, ""), **k)
    apply_ = form("Change my details" if mine else "Work as a deliverer", url_for("market.carriers"), [f("vehicle", "How do you travel?", "select", options=list(VEHICLES.items())), f("plate", "Plate number", r=False, maxlength=20, help="Needed for a motorcycle, car, pickup or truck. Only the checker sees it."), field("districts", "Where do you work?", "checks", False, (v.get("districts") or "").split(","), [(d, d) for d in DISTRICTS]), f("price", "Price", maxlength=120, help="Example: RWF 1,000 in one sector, then 300 for each km"), f("about", "What people should know", "textarea", False, maxlength=500)], "Send for approval", note="After a change, a checker approves you again." if mine else "") if known else note(join("To work as a deliverer, verify your identity first.", a("Verify my identity", "verify.index")), "gold") if me else note(a("Sign in to work as a deliverer", "auth.login"), "blue")
    return page("Deliverers", top("carriers"), dict(block="find", q=None, hint="", options=[("", "Every district")] + [(d, d) for d in DISTRICTS], chosen=here, name="district"),
                note(join("You:", pill({"waiting": "Waiting for a checker", "approved": "Approved", "refused": "Not approved"}[mine["status"]], {"approved": "green", "refused": "red"}.get(mine["status"], "gold")), mine["note"], act("Stop this work", url_for("market.carriers"), "ghost", do="stop")), "blue") if mine else None,
                cards("", [person_card(r, f"{VEHICLES[r['vehicle']]} · {r['price']}", [a("Write", "talks.start", username=r["username"])], r["districts"].replace(",", ", "), [pill("Approved", "green"), pill(f"{r['n']} received", "blue")]) for r in rows], "No approved deliverer here yet."), apply_,
                note(join("Do you need a deliverer every week?", a("Publish delivery work", "jobs.write")), "blue") if me else None)


# ---------- the checkers ----------
@bp.route("/market/desk", methods=["GET", "POST"])
@need("check")
def desk():
    db, me, here = get_db(), g.user, url_for("market.desk")
    if request.method == "POST":
        ok = choice("do", ("approve", "refuse"), "decision") == "approve"
        if request.form.get("who"):
            uid = row_id("who", "deliverer", "SELECT 1 AS x FROM carriers WHERE user_id=? AND user_id<>?", me["id"])
            db.run("UPDATE carriers SET status=?,note=? WHERE user_id=?", "approved" if ok else "refused", "" if ok else text("note", "Reason", limit=300), uid)
            log("Deliverer " + ("approved" if ok else "refused"), f"user {uid}")
            notify([uid], "You are approved as a deliverer" if ok else "Your work as a deliverer is not approved. Read why", url_for("market.carriers"), "green" if ok else "red")
            return redirect(here)
        pid = row_id("id", "listing", "SELECT 1 AS x FROM products WHERE id=? AND user_id<>? AND status='waiting'", me["id"])
        why = "" if ok else text("note", "Reason", limit=300)
        db.update("products", pid, status="approved" if ok else "rejected", note=why)
        p = db.one("SELECT user_id,title FROM products WHERE id=?", pid)
        log("Listing " + ("approved" if ok else "refused"), f"listing {pid}")
        notify([p["user_id"]], f"{p['title']}: {'approved' if ok else 'not accepted'}", url_for("market.show", row=pid), "green" if ok else "red")
        return redirect(here)
    blocks = []
    for p in db.all(SELECT + " WHERE p.status='waiting' AND p.hidden=0 AND p.user_id<>? ORDER BY p.id LIMIT 30", me["id"]):
        blocks.append(note(join(a(p["title"], "market.show", row=p["id"]), f"{p['names']}: {p['about'][:200]}", act("Approve", here, "green", do="approve", id=p["id"])), "blue"))
        blocks.append(form(f"Refuse: {p['title']}", here, [field("id", "", "hidden", value=p["id"]), field("do", "", "hidden", value="refuse"), field("note", "Reason")], "Refuse", tone="red"))
    for c in db.all(f"SELECT {USER},c.vehicle,c.plate,c.districts,c.price,c.about AS words,c.status FROM carriers c JOIN users u ON u.id=c.user_id WHERE c.status IN ('waiting','approved') AND u.active=1 AND u.id<>? ORDER BY CASE WHEN c.status='waiting' THEN 0 ELSE 1 END, u.names LIMIT 60", me["id"]):
        wait = c["status"] == "waiting"
        blocks.append(note(join("Deliverer:", a(c["names"], "people.profile", username=c["username"]), f"{VEHICLES[c['vehicle']]}, {c['plate'] or 'no plate'}, {c['districts'].replace(',', ', ')}. {c['price']}. {c['words']}", act("Approve", here, "green", do="approve", who=c["id"]) if wait else pill("Approved", "green")), "gold" if wait else "blue"))
        blocks.append(form(("Refuse: " if wait else "Stop the approval: ") + c["names"], here, [field("who", "", "hidden", value=c["id"]), field("do", "", "hidden", value="refuse"), field("note", "Reason")], "Refuse" if wait else "Stop", tone="red"))
    return page("Listings and deliverers to check", *(blocks or [note("Nothing is waiting.", "green")]))
