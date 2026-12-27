"""Packages, prices, discounts and bills. It knows nothing about MTN or banks: payments.py does. It holds no price of its own: the administrator writes them all."""
import json
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from flask import current_app, request, url_for

from . import access, payments
from .db import get_db
from .helpers import FormError, notify, now, today

UNITS = {"day": "Days", "week": "Weeks", "month": "Months", "year": "Years", "once": "Once, without an end"}
TABLES = {"product": "products", "service": "services", "job": "jobs", "org": "orgs"}
NEVER = "9999-12-31"


# ---------- money and time ----------
def cents_of(name, label="Price"):
    """Reads '2500' or '4.99'. Money is kept as whole cents, so nothing is lost by rounding."""
    try:
        n = Decimal(request.form.get(name, "").replace(",", "").replace(" ", ""))
    except InvalidOperation:
        raise FormError(f"{label}: write a number, such as 2500 or 4.99.")
    if not n.is_finite() or n < 0 or n > 1_000_000_000 or n != n.quantize(Decimal("0.01")):
        raise FormError(f"{label}: use 0 or more, with two decimals at most.")
    return int(n * 100)


def currency_of(name="currency", required=True):
    c = request.form.get(name, "").strip().upper()
    if not c and not required:
        return ""
    if not re.fullmatch(r"[A-Z]{3}", c):
        raise FormError("Currency: write its three letters, such as RWF or USD.")
    return c


def show(cents, currency):
    return f"{currency} {cents // 100:,}" + (f".{cents % 100:02d}" if cents % 100 else "")


def period(every, unit):
    return "once, without an end" if unit == "once" else f"each {unit}" if every == 1 else f"every {every} {unit}s"


def last_day(start, every, unit):
    """The last day of a period that begins on this day. '' means that it never ends."""
    if unit == "once":
        return ""
    d = date.fromisoformat(start)
    if unit in ("day", "week"):
        after = d + timedelta(days=every * (7 if unit == "week" else 1))
    else:
        n = d.month - 1 + every * (12 if unit == "year" else 1)
        after = None
        for day in range(d.day, 27, -1):  # 31 January and one month: the end of February
            try:
                after = date(d.year + n // 12, n % 12 + 1, day)
                break
            except ValueError:
                continue
        after = after or date(d.year + n // 12, n % 12 + 1, d.day)
        if after.day != d.day:
            return after.isoformat()
    return (after - timedelta(days=1)).isoformat()


# ---------- packages ----------
def on_sale(p):
    return p["status"] == "on" and (p["from_day"] or "") <= today() and (not p["to_day"] or p["to_day"] >= today())


def plans(sale=False):
    rows = get_db().all("SELECT * FROM plans WHERE status<>'gone' ORDER BY place,id")
    return [p for p in rows if on_sale(p)] if sale else rows


def inside(plan_id):
    return get_db().all("SELECT f.*,p.amount FROM plan_features p JOIN features f ON f.id=p.feature_id WHERE p.plan_id=? ORDER BY f.name", plan_id)


def prices(plan_id, all_=False):
    return get_db().all("SELECT * FROM plan_prices WHERE plan_id=?" + ("" if all_ else " AND is_on=1") + " ORDER BY currency,cents", plan_id)


def unreachable():
    """Paid features that no package on sale contains: when paid services are on, nobody could use them."""
    have = {f["id"] for p in plans(True) for f in inside(p["id"])}
    return [f for f in access.rules().values() if f["rule"] == "paid" and access.kind_of(f["control"]) in ("part",) and f["id"] not in have]


# ---------- discounts ----------
def discount_for(price, code="", user_id=None):
    """The one discount that saves most. Discounts are never added together."""
    db, best = get_db(), (0, None)
    for d in db.all("SELECT * FROM discounts WHERE is_on=1 AND (plan_id IS NULL OR plan_id=?) AND (code='' OR code=?)", price["plan_id"], code.strip().upper()):
        if (d["from_day"] or "") > today() or d["to_day"] and d["to_day"] < today() or d["cents"] and d["currency"] != price["currency"]:
            continue
        used = "SELECT COUNT(*) FROM bills WHERE discount_id=? AND status IN ('waiting','paid')"
        if d["most"] and db.val(used, d["id"]) >= d["most"] or d["once"] and user_id and db.val(used + " AND user_id=?", d["id"], user_id):
            continue
        less = d["cents"] or int((Decimal(price["cents"]) * d["percent"] / 100).quantize(Decimal(1), ROUND_HALF_UP))
        if less > best[0]:
            best = (min(less, price["cents"]), d)
    return best


# ---------- what a member has ----------
def start_plan(user_id, plan_id, every=1, unit="once", until=None, by=None, why="", bill_id=None):
    """Gives a package. When the member already has it, the new period begins after the old one."""
    db = get_db()
    gives = json.dumps({f["control"]: f["amount"] for f in inside(plan_id)})
    old = db.one("SELECT * FROM subs WHERE user_id=? AND plan_id=? AND status='active' AND (ends='' OR ends>=?) ORDER BY id DESC LIMIT 1", user_id, plan_id, today())
    if old:
        first = (date.fromisoformat(old["ends"]) + timedelta(days=1)).isoformat() if old["ends"] else ""
        ends = until if until is not None else last_day(first, every, unit) if first else ""
        sid = old["id"]
        db.update("subs", sid, ends=ends, gives=json.dumps(access.merge(json.loads(old["gives"]), json.loads(gives))))
    else:
        ends = until if until is not None else last_day(today(), every, unit)
        sid = db.insert("subs", user_id=user_id, plan_id=plan_id, starts=today(), ends=ends, gives=gives, by_id=by, why=why, bill_id=bill_id, at=now())
    access.forget()
    lift(user_id)
    name = db.val("SELECT name FROM plans WHERE id=?", plan_id)
    notify([user_id], f"Your package {name} is open" + (f" until {ends}" if ends else ""), url_for("money.packages"), "green")
    return sid


def lift(user_id):
    """Keeps the chosen listings first, as many as the packages allow and only while they last."""
    db, day = get_db(), today()
    user = db.one("SELECT * FROM users WHERE id=?", user_id)
    ends = [s["ends"] or NEVER for s in db.all("SELECT ends FROM subs WHERE user_id=? AND status='active' AND (ends='' OR ends>=?)", user_id, day)]
    most = access.amount(user, "featured") if ends else 0
    for n, b in enumerate(db.all("SELECT * FROM boosts WHERE user_id=? ORDER BY at,kind,target", user_id)):
        keep = n < most
        db.update(TABLES[b["kind"]], b["target"], featured_until=max(ends) if keep else "")
        if not keep:
            db.run("DELETE FROM boosts WHERE kind=? AND target=?", b["kind"], b["target"])


# ---------- bills ----------
def order(user, price_id, code="", way="", phone=""):
    """Writes the bill first, then asks the company. Prices are read here and never taken from the form."""
    db = get_db()
    price = db.one("SELECT * FROM plan_prices WHERE id=? AND is_on=1", price_id)
    plan = price and db.one("SELECT * FROM plans WHERE id=?", price["plan_id"])
    if not access.live() or not plan or not on_sale(plan):
        raise FormError("This package is not on sale now.")
    if code and not db.one("SELECT 1 AS x FROM discounts WHERE is_on=1 AND code=?", code.strip().upper()):
        raise FormError("This discount code does not exist, or it ended.")
    less, d = discount_for(price, code, user["id"])
    total = price["cents"] - less
    if total and not payments.is_open(way):
        raise FormError("Payments are not open yet.")
    if total and not payments.WAYS[way].accepts(price["currency"], total):
        raise FormError(f"{payments.WAYS[way].label} does not accept this price. Choose another way to pay.")
    bid = db.insert("bills", user_id=user["id"], plan_id=plan["id"], price_id=price["id"], discount_id=d and d["id"], currency=price["currency"], cents=total, every=price["every"], unit=price["unit"], way=way if total else "", reference=payments.new_reference(), at=now())
    if not total:
        settle(bid, 0, price["currency"])
        return bid
    db.commit()  # written down before the company is asked, so no payment is ever lost
    try:
        payments.WAYS[way].start(db.one("SELECT * FROM bills WHERE id=?", bid), phone)
    except Exception:  # it may still have arrived, so the bill waits and can be checked
        current_app.logger.warning("The payment company did not answer", exc_info=True)
    return bid


def settle(bill_id, cents, currency, by=None):
    """The only door from money to a package. It opens once, and only for the exact amount."""
    db = get_db()
    b = db.one("SELECT * FROM bills WHERE id=?", bill_id)
    if not b or b["status"] != "waiting" or cents != b["cents"] or currency != b["currency"]:
        return False
    if not db.move("bills", bill_id, "waiting", "paid", paid_at=now(), by_id=by):
        return False
    start_plan(b["user_id"], b["plan_id"], b["every"], b["unit"], bill_id=bill_id)
    return True


def check(bill):
    """Asks the company, never the member's phone, whether the money arrived."""
    if bill["status"] != "waiting" or bill["way"] not in payments.WAYS:
        return bill["status"]
    try:
        state, cents, currency = payments.WAYS[bill["way"]].check(bill)
    except Exception:
        current_app.logger.warning("The payment company did not answer", exc_info=True)
        return "waiting"
    if state == "failed":
        get_db().move("bills", bill["id"], "waiting", "failed")
    elif state == "paid" and not settle(bill["id"], cents, currency):
        current_app.logger.warning("Bill %s: the paid amount is different", bill["id"])
    return get_db().val("SELECT status FROM bills WHERE id=?", bill["id"])
