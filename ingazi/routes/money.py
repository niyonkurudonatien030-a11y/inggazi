"""Monetization for administrators, and the Packages page for members.

Nothing here has a preset price, period, package or date. The administrator writes each of them, and nothing needs a package before the switch on the first page.
"""
import re

from flask import Blueprint, Response, abort, flash, g, redirect, request, url_for
from werkzeug.security import check_password_hash

from .. import access, ai, billing, builder, payments, sms
from ..db import get_db
from ..helpers import FormError, choice, day, log, notify, now, row_id, setting, text, today, whole
from ..security import can, need, record_attempt, slow_down, too_many_attempts
from ..ui import a, act, card, cards, field, form, join, note, outside, page, pill, stack, stats, table, tabs

bp = Blueprint("money", __name__)
hid = lambda k, v: field(k, "", "hidden", value=v)
STATUS = {"draft": "Draft", "on": "On sale", "off": "Not on sale"}
BILL = {"waiting": ("Waiting", "gold"), "paid": ("Paid", "green"), "failed": ("Failed", "red"), "cancelled": ("Cancelled", "red")}
SECRET = field("old", "Your own password", "password", autocomplete="current-password")


def top(here):
    names = [("Overview", "index"), ("Features", "features"), ("Packages", "plans"), ("Discounts", "discounts"), ("Members", "members"), ("Payments", "ways"), ("New features", "asks")]
    return tabs(*[(n, url_for("money." + e), e == here) for n, e in names])


def my_password():
    me, key = g.user, f"money|{g.user['id']}"
    if too_many_attempts(key, "", 5):
        raise FormError("Too many wrong passwords. Wait 15 minutes.")
    if not check_password_hash(me["password_hash"], request.form.get("old", "")[:200]):
        record_attempt(key, "")
        get_db().commit()
        raise FormError("Your own password is not right.")


def put(key, value):
    get_db().run("INSERT INTO settings (key,value) VALUES (?,?) ON CONFLICT (key) DO UPDATE SET value=excluded.value", key, value)
    g.pop("settings", None)


def days():
    """Two optional days: from and until."""
    first, last = day("from_day", "First day", False), day("to_day", "Last day", False)
    if first and last and last < first:
        raise FormError("The last day is before the first day.")
    return dict(from_day=first or "", to_day=last or "")


def optional(name, label, low, high):
    return whole(name, label, low, high) if request.form.get(name, "").strip() else None


# ---------- overview and the switch ----------
@bp.route("/team/money", methods=["GET", "POST"])
@need("money")
def index():
    db, url = get_db(), url_for("money.index")
    if request.method == "POST":
        if choice("do", ("on", "off")) == "off":
            put("billing_on", "")
            log("Paid services switched off")
            flash("Paid services are off. Everything is free again.", "green")
            return redirect(url)
        my_password()
        if not request.form.get("sure"):
            raise FormError("Confirm that you want to start paid services.")
        if not billing.plans(True):
            raise FormError("No package is on sale yet. Make one first.")
        lost = billing.unreachable()
        if lost:
            raise FormError("Nobody could get this, because no package on sale has it: " + ", ".join(f["name"] for f in lost))
        first = day("from", "First day", False) or ""
        put("billing_from", first)
        put("billing_on", "1")
        log("Paid services switched on", f"from {first or 'now'}")
        flash("Paid services start on " + first + "." if first > today() else "Paid services are on.", "green")
        return redirect(url)
    on, first = setting("billing_on") == "1", setting("billing_from") or ""
    n = lambda sql, *p: db.val("SELECT COUNT(*) FROM " + sql, *p)
    paid = [r for r in access.rules().values() if r["rule"] == "paid"]
    lost = billing.unreachable() if on else []
    return page("Monetization", top("index"),
                note(f"Paid services start on {first}. Until then everything is free." if on and not access.live() else "Paid services are ON." if on else "Paid services are OFF. Ingazi is free, and nobody is stopped or asked to pay.", "gold" if on else "green"),
                note("Nobody can get these features, because no package on sale has them: " + ", ".join(f["name"] for f in lost), "red") if lost else None,
                stats(("Paid features", len(paid), "gold"), ("Packages on sale", len(billing.plans(True)), "blue"), ("Members with a package", n("subs WHERE status='active' AND (ends='' OR ends>=?)", today()), "green"), ("Open ways to pay", len(payments.open_ways()), "orange")),
                note("Always free, and it cannot be locked: signing in, the profile, connections, messages, calls, reading, applying for work, removing your own things, and safety.", "blue"),
                note(act("Switch paid services off", url, "red", "Switch paid services off? Everything becomes free again. Members keep their packages.", do="off"), "gold") if on else
                form("Switch paid services on", url, [hid("do", "on"), field("from", "First day", "date", False, help="Empty: now."), field("sure", "I read the features, packages and prices, and I want to start", "checkbox"), SECRET], "Switch on", tone="red", note="From that day, a feature marked “Only with a package” is closed for members without one." + ("" if payments.open_ways() else " No way to pay is open, so members can get a package only from you, under Members.")))


# ---------- features ----------
def feature_fields(v, new=()):
    f = lambda k, label, t="text", r=True, **x: field(k, label, t, r, v.get(k, ""), **x)
    number = v and access.kind_of(v["control"]) == "number"
    normal = access.NUMBERS[v["control"]][1] if number else ""
    rule = [("", "Choose")] + [(k, n) for k, n in access.RULES.items() if not (number and k == "off")]
    return ([f("control", "What it controls", "select", options=[("", "Choose")] + list(new), help="The list comes from the app itself. New parts of the app appear here by themselves.")] if new else []) + [
        f("name", "Name that members see", maxlength=80), f("about", "What members get", "textarea", False, maxlength=400), f("rule", "Who can use it", "select", options=rule)] + (
        [f("free", "Free number", "number", False, min=0, help="Only for a limit, such as listings at one time." + (f" Empty: {normal}, as now." if number else " Empty: as now."))] if number or new else [])


def feature_read(control):
    kind = access.kind_of(control)
    rule = choice("rule", access.RULES, "who can use it")
    if kind == "number" and rule == "off":
        raise FormError("A limit cannot be switched off. Write 0 as the free number.")
    return dict(name=text("name", limit=80), about=text("about", "What members get", False, 400), rule=rule, free=optional("free", "Free number", 0, 1_000_000) if kind == "number" else None)


@bp.route("/team/money/features", methods=["GET", "POST"])
@need("money")
def features():
    db, left = get_db(), {k: n for k, n in access.controls().items() if k not in access.rules()}
    if request.method == "POST":
        control = choice("control", left, "what it controls")
        new = feature_read(control)
        db.insert("features", control=control, at=now(), **new)
        log("Paid feature added", f"{new['name']} ({control}): {access.RULES[new['rule']]}")
        flash("Added.", "green")
        return redirect(url_for("money.features"))
    kinds = {"part": "", "extra": " (extra)", "number": " (limit)"}
    rows = [card(r["name"], url_for("money.feature", row=r["id"]), access.label_of(r["control"]), r["about"], pills=[pill(access.RULES[r["rule"]], {"free": "green", "paid": "gold", "off": "red"}[r["rule"]])] + ([] if access.kind_of(r["control"]) else [pill("Not in this version of the app", "red")]),
                 small=f"Free number: {r['free']}" if r["free"] is not None else "") for r in sorted(access.rules().values(), key=lambda r: r["name"].lower())]
    return page("Features", top("features"), None if access.live() else note("Paid services are off, so “Only with a package” does not stop anybody yet. “Switched off for everyone” works at once.", "blue"), cards("", rows, "No feature is added yet. Everything works as before and is free."),
                form("Add a feature", url_for("money.features"), feature_fields({}, [(k, n + kinds[access.kind_of(k)]) for k, n in left.items()]), "Add", open=not rows, tone="green") if left else note("Every part of the app that can be managed is in the list.", "green"))


@bp.route("/team/money/features/<int:row>", methods=["GET", "POST"])
@need("money")
def feature(row):
    db, url = get_db(), url_for("money.feature", row=row)
    r = db.one("SELECT * FROM features WHERE id=?", row) or abort(404)
    within = db.all("SELECT p.id,p.name FROM plan_features x JOIN plans p ON p.id=x.plan_id WHERE x.feature_id=? AND p.status<>'gone' ORDER BY p.name", row)
    if request.method == "POST":
        do = choice("do", ("save", "rule", "remove"))
        if do == "remove":
            if within:
                raise FormError("First take it out of these packages: " + ", ".join(p["name"] for p in within))
            db.run("DELETE FROM plan_features WHERE feature_id=?", row)
            db.run("DELETE FROM features WHERE id=?", row)
            log("Paid feature removed", r["name"])
            flash("Removed from Monetization. The app works as it did before: this part is not deleted.", "green")
            return redirect(url_for("money.features"))
        new = feature_read(r["control"]) if do == "save" else {"rule": choice("rule", [k for k in access.RULES if k != "off" or access.kind_of(r["control"]) != "number"])}
        db.update("features", row, **new)
        log("Paid feature changed", f"{new.get('name', r['name'])}: {access.RULES[new['rule']]}")
        flash("Saved.", "green")
        return redirect(url)
    ask = {"free": "Open it for everyone?", "paid": "Keep it only for members with a package?", "off": "Close it for everyone, also for members with a package?"}
    return page(r["name"], top("features"), table("", ["", ""], [["Controls", access.label_of(r["control"])], ["Who can use it", access.RULES[r["rule"]]], *([["Free number", access.NUMBERS[r["control"]][1] if r["free"] is None else r["free"]]] if access.kind_of(r["control"]) == "number" else []), ["In packages", join(*[a(p["name"], "money.plan", row=p["id"]) for p in within]) or "None"]]),
                note(join(*[act(n, url, "ghost", ask[k], do="rule", rule=k) for k, n in access.RULES.items() if k != r["rule"] and not (k == "off" and access.kind_of(r["control"]) == "number")]), "blue"),
                form("Change", url, [hid("do", "save")] + feature_fields(r), "Save"), note(act("Remove from Monetization", url, "ghost", "Remove it from Monetization? This part of the app stays, and works as before.", do="remove"), "gold"))


# ---------- packages ----------
def plan_fields(v):
    f = lambda k, label, t="text", r=True, **x: field(k, label, t, r, v.get(k, ""), **x)
    return [f("name", "Name", maxlength=60), f("about", "What it is", "textarea", False, maxlength=600), f("from_day", "On sale from", "date", False, help="Empty: no first day."), f("to_day", "On sale until", "date", False, help="Empty: no last day."), f("place", "Place in the list", "number", False, min=0, help="1 comes first.")]


def plan_read():
    return dict(name=text("name", limit=60), about=text("about", "What it is", False, 600), place=optional("place", "Place in the list", 0, 1000) or 0, **days())


@bp.route("/team/money/packages", methods=["GET", "POST"])
@need("money")
def plans():
    if request.method == "POST":
        new = plan_read()
        pid = get_db().insert("plans", at=now(), **new)
        log("Package made", new["name"])
        flash("Saved as a draft. Now choose its features and prices.", "green")
        return redirect(url_for("money.plan", row=pid))
    rows = [card(p["name"], url_for("money.plan", row=p["id"]), ", ".join(f["name"] for f in billing.inside(p["id"])) or "No features yet", " · ".join(f"{billing.show(x['cents'], x['currency'])} {billing.period(x['every'], x['unit'])}" for x in billing.prices(p["id"])) or "No price yet", pills=[pill(STATUS[p["status"]], {"on": "green", "off": "red"}.get(p["status"], "gold"))]) for p in billing.plans()]
    return page("Packages", top("plans"), cards("", rows, "No package is made yet."), form("Make a package", url_for("money.plans"), plan_fields({}), "Make the package", open=not rows, tone="green", note="It stays a draft until you put it on sale."))


@bp.route("/team/money/packages/<int:row>", methods=["GET", "POST"])
@need("money")
def plan(row):
    db, url = get_db(), url_for("money.plan", row=row)
    p = db.one("SELECT * FROM plans WHERE id=? AND status<>'gone'", row) or abort(404)
    every = sorted((r for r in access.rules().values() if access.kind_of(r["control"])), key=lambda r: r["name"].lower())
    have = {f["id"]: f["amount"] for f in billing.inside(row)}
    if request.method == "POST":
        do = choice("do", ("save", "status", "features", "price", "price_on", "price_drop", "remove"))
        if do == "save":
            db.update("plans", row, **plan_read())
        elif do == "status":
            to = choice("status", ("on", "off"))
            if to == "on" and not (have and billing.prices(row)):
                raise FormError("Choose at least one feature and one price first.")
            db.update("plans", row, status=to)
        elif do == "features":
            wish = {}
            for r in every:
                if access.kind_of(r["control"]) == "number":
                    n = optional(f"n{r['id']}", r["name"], 0, 1_000_000)
                    if n:
                        wish[r["id"]] = n
                elif str(r["id"]) in request.form.getlist("features"):
                    wish[r["id"]] = 1
            db.run("DELETE FROM plan_features WHERE plan_id=?", row)
            for fid, n in wish.items():
                db.add("plan_features", plan_id=row, feature_id=fid, amount=n)
        elif do == "price":
            unit = choice("unit", billing.UNITS, "period")
            db.insert("plan_prices", plan_id=row, currency=billing.currency_of(), cents=billing.cents_of("price"), every=1 if unit == "once" else whole("every", "How many", 1, 1000), unit=unit, at=now())
        elif do in ("price_on", "price_drop"):
            pid = row_id("id", "price", "SELECT 1 AS x FROM plan_prices WHERE id=? AND plan_id=?", row)
            if do == "price_drop":
                db.run("DELETE FROM plan_prices WHERE id=?", pid)
            else:
                db.run("UPDATE plan_prices SET is_on=1-is_on WHERE id=?", pid)
        elif do == "remove":
            db.run("UPDATE discounts SET is_on=0 WHERE plan_id=?", row)
            db.update("plans", row, status="gone")
        log(f"Package {p['name']}: {do.replace('_', ' ')}", request.form.get("status", "") if do == "status" else "")
        flash("Removed. Members who have it keep it until its last day." if do == "remove" else "Saved.", "green")
        return redirect(url_for("money.plans") if do == "remove" else url)
    n = db.val("SELECT COUNT(*) FROM subs WHERE plan_id=? AND status='active' AND (ends='' OR ends>=?)", row, today())
    switches, numbers = [r for r in every if access.kind_of(r["control"]) != "number"], [r for r in every if access.kind_of(r["control"]) == "number"]
    chooser = [hid("do", "features")] + ([field("features", "Features inside", "checks", False, [str(k) for k in have], [(str(r["id"]), r["name"]) for r in switches])] if switches else []) + [field(f"n{r['id']}", r["name"], "number", False, have.get(r["id"], ""), min=0, help="How many this package gives. Empty: not inside.") for r in numbers]
    price_rows = [[billing.show(x["cents"], x["currency"]), billing.period(x["every"], x["unit"]), join(pill("On" if x["is_on"] else "Off", "green" if x["is_on"] else "red"), act("Switch off" if x["is_on"] else "Switch on", url, "ghost", do="price_on", id=x["id"]), act("Remove", url, "ghost", "Remove this price? Earlier bills keep their price.", do="price_drop", id=x["id"]))] for x in billing.prices(row, True)]
    return page(p["name"], top("plans"), note(join(pill(STATUS[p["status"]], {"on": "green", "off": "red"}.get(p["status"], "gold")), f"{n} members have it." if n != 1 else "1 member has it.", act("Take off sale", url, "ghost", do="status", status="off") if p["status"] == "on" else act("Put on sale", url, "green", "Put this package on sale? Members see it only when paid services are on.", do="status", status="on")), "blue"),
                table("Features inside", ["Feature", "Gives"], [[f["name"], f"{f['amount']:,}" if access.kind_of(f["control"]) == "number" else "Yes"] for f in billing.inside(row)], "Nothing yet."),
                form("Choose features", url, chooser, "Save the features", note="Members who already have the package also get what you add. What they had on their first day stays until their last day.") if every else note(join("Add features first.", a("Features", "money.features")), "gold"),
                table("Prices", ["Price", "Period", ""], price_rows, "No price yet."),
                form("Add a price", url, [hid("do", "price"), field("price", "Price", inputmode="decimal"), field("currency", "Currency", maxlength=3, help="Three letters, such as RWF or USD."), field("unit", "Period", "select", options=[("", "Choose")] + list(billing.UNITS.items())), field("every", "How many of this period", "number", False, min=1, help="Write 3 and Months for three months. Not needed for “Once”.")], "Add the price"),
                form("Change the package", url, [hid("do", "save")] + plan_fields(p), "Save"), note(act("Remove this package", url, "ghost", "Remove this package? Members who have it keep it until its last day.", do="remove"), "gold"))


# ---------- discounts ----------
@bp.route("/team/money/discounts", methods=["GET", "POST"])
@need("money")
def discounts():
    db, url = get_db(), url_for("money.discounts")
    if request.method == "POST":
        do = choice("do", ("add", "switch", "remove"))
        if do == "add":
            code = text("code", "Code", False, 30).upper()
            if code and (not re.fullmatch(r"[A-Z0-9-]{3,30}", code) or db.one("SELECT 1 AS x FROM discounts WHERE code=?", code)):
                raise FormError("Use a new code of 3 to 30 letters, numbers or dashes.")
            percent, cents = optional("percent", "Percent", 1, 100), billing.cents_of("less", "Amount less") if request.form.get("less", "").strip() else 0
            if bool(percent) == bool(cents):
                raise FormError("Write a percent or an amount, and not both.")
            new = dict(name=text("name", limit=80), code=code, percent=percent or 0, cents=cents, currency=billing.currency_of() if cents else "", most=optional("most", "Most uses", 1, 1_000_000) or 0, once=int(bool(request.form.get("once"))),
                       plan_id=row_id("plan_id", "package", "SELECT 1 AS x FROM plans WHERE id=? AND status<>'gone'") if request.form.get("plan_id") else None, **days())
            db.insert("discounts", at=now(), **new)
            log("Discount added", new["name"])
        else:
            did = row_id("id", "discount", "SELECT 1 AS x FROM discounts WHERE id=?")
            db.run("DELETE FROM discounts WHERE id=?" if do == "remove" else "UPDATE discounts SET is_on=1-is_on WHERE id=?", did)
            log("Discount " + ("removed" if do == "remove" else "switched"), f"discount {did}")
        flash("Saved.", "green")
        return redirect(url)
    rows = db.all("SELECT d.*,p.name AS plan,(SELECT COUNT(*) FROM bills b WHERE b.discount_id=d.id AND b.status='paid') AS n FROM discounts d LEFT JOIN plans p ON p.id=d.plan_id ORDER BY d.id DESC")
    show = lambda d: [stack(d["name"], " · ".join(x for x in (f"Code {d['code']}" if d["code"] else "Without a code", d["plan"] or "Every package", f"from {d['from_day']}" if d["from_day"] else "", f"until {d['to_day']}" if d["to_day"] else "") if x)), f"{d['percent']}%" if d["percent"] else billing.show(d["cents"], d["currency"]), f"{d['n']}" + (f" of {d['most']}" if d["most"] else ""),
                      join(pill("On" if d["is_on"] else "Off", "green" if d["is_on"] else "red"), act("Switch off" if d["is_on"] else "Switch on", url, "ghost", do="switch", id=d["id"]), act("Remove", url, "ghost", "Remove this discount?", do="remove", id=d["id"]))]
    return page("Discounts", top("discounts"), table("", ["Discount", "Less", "Used", ""], [show(d) for d in rows], "No discount yet."),
                form("Add a discount", url, [hid("do", "add"), field("name", "Name", maxlength=80), field("code", "Code", required=False, maxlength=30, help="Empty: everybody gets it without a code."), field("percent", "Percent less", "number", False, min=1, max=100), field("less", "Or an amount less", required=False, inputmode="decimal"), field("currency", "Currency of the amount", required=False, maxlength=3),
                                              field("plan_id", "For which package", "select", False, options=[("", "Every package")] + [(p["id"], p["name"]) for p in billing.plans()]), field("from_day", "First day", "date", False), field("to_day", "Last day", "date", False), field("most", "How many times in total", "number", False, min=1, help="Empty: no limit."), field("once", "Once for each member", "checkbox", False)], "Add", tone="green", note="Discounts are not added together. The member gets the one that saves most."))


# ---------- members and bills ----------
@bp.route("/team/money/members", methods=["GET", "POST"])
@need("money")
def members():
    db, url = get_db(), url_for("money.members")
    if request.method == "POST":
        do = choice("do", ("give", "end", "paid", "drop"))
        if do == "give":
            u = db.one("SELECT * FROM users WHERE username=? AND active=1", text("username").lower().lstrip("@"))
            if not u:
                raise FormError("No active member has this username.")
            pid = row_id("plan_id", "package", "SELECT 1 AS x FROM plans WHERE id=? AND status<>'gone'")
            until = day("until", "Last day", False) or ""
            if until and until < today():
                raise FormError("The last day is in the past.")
            why = text("why", "Reason", limit=200)
            billing.start_plan(u["id"], pid, until=until, by=g.user["id"], why=why)
            log(f"Package {pid} given to @{u['username']}", f"until {until or 'no end'}. {why}")
        elif do == "end":
            sid = row_id("id", "package", "SELECT 1 AS x FROM subs WHERE id=? AND status='active'")
            s = db.one("SELECT s.*,p.name FROM subs s JOIN plans p ON p.id=s.plan_id WHERE s.id=?", sid)
            why = text("reason", "Reason", limit=200)
            db.update("subs", sid, status="ended", ends=today())
            access.forget()
            billing.lift(s["user_id"])
            notify([s["user_id"]], f"Your package {s['name']} was ended by the team: {why}", url_for("money.packages"), "red")
            log(f"Package {sid} ended", why)
        else:
            bid = row_id("id", "bill", "SELECT 1 AS x FROM bills WHERE id=? AND status='waiting'")
            b = db.one("SELECT * FROM bills WHERE id=?", bid)
            if do == "paid":
                if not (b["way"] in payments.WAYS and payments.WAYS[b["way"]].by_hand):
                    raise FormError("Only a bank transfer is confirmed by hand. The company answers for the others.")
                my_password()
                billing.settle(bid, b["cents"], b["currency"], g.user["id"])
            else:
                db.move("bills", bid, "waiting", "cancelled")
                notify([b["user_id"]], "Your unpaid bill was cancelled by the team", url_for("money.packages"), "gold")
            log(f"Bill {bid}: " + ("confirmed as paid" if do == "paid" else "cancelled"))
        flash("Saved.", "green")
        return redirect(url)
    subs = db.all("SELECT s.*,p.name AS plan,u.names,u.username FROM subs s JOIN plans p ON p.id=s.plan_id JOIN users u ON u.id=s.user_id WHERE s.status='active' AND (s.ends='' OR s.ends>=?) ORDER BY s.id DESC LIMIT 200", today())
    bills = db.all("SELECT b.*,p.name AS plan,u.names,u.username FROM bills b JOIN plans p ON p.id=b.plan_id JOIN users u ON u.id=b.user_id ORDER BY CASE WHEN b.status='waiting' THEN 0 ELSE 1 END, b.id DESC LIMIT 100")
    bill_acts = lambda b: join(pill(*BILL[b["status"]]), act("Cancel", url, "ghost", "Cancel this unpaid bill?", do="drop", id=b["id"]) if b["status"] == "waiting" else "")
    by_hand = [b for b in bills if b["status"] == "waiting" and b["way"] in payments.WAYS and payments.WAYS[b["way"]].by_hand]
    return page("Members", top("members"), table("Members with a package", ["Member", "Until"], [[stack(a(s["names"], "people.profile", username=s["username"]), f"{s['plan']} · " + (f"given: {s['why']}" if s["by_id"] else "bought")), s["ends"] or "No end"] for s in subs], "Nobody has a package yet."),
                form("Give a package", url, [hid("do", "give"), field("username", "Username"), field("plan_id", "Package", "select", options=[("", "Choose")] + [(p["id"], p["name"]) for p in billing.plans()]), field("until", "Last day", "date", False, min=today(), help="Empty: no end."), field("why", "Reason", maxlength=200, help="It is written in the activity log.")], "Give the package", tone="green", note="It works at once, also when paid services are off.") if billing.plans() else note(join("Make a package first.", a("Packages", "money.plans")), "gold"),
                form("End a package early", url, [hid("do", "end"), field("id", "Package", "select", options=[("", "Choose")] + [(s["id"], f"{s['names']}: {s['plan']}") for s in subs]), field("reason", "Reason", help="The member reads it.")], "End it", tone="red") if subs else None,
                table("Bills", ["Bill", "Amount", ""], [[stack(b["names"], f"{b['plan']} · {payments.WAYS[b['way']].label if b['way'] in payments.WAYS else 'Free'} · {b['at'][:10]} · {b['reference'][:8].upper()}"), billing.show(b["cents"], b["currency"]), bill_acts(b)] for b in bills]) if bills else None,
                form("Confirm a bank transfer", url, [hid("do", "paid"), field("id", "Bill", "select", options=[("", "Choose")] + [(b["id"], f"{b['reference'][:8].upper()}: {b['names']}, {billing.show(b['cents'], b['currency'])}") for b in by_hand]), SECRET], "The money arrived", tone="green", note="Read the bank account first. The amount and the reference must be the same.") if by_hand else None)


# ---------- ways to pay ----------
@bp.route("/team/money/payments", methods=["GET", "POST"])
@need("money")
def ways():
    db, url = get_db(), url_for("money.ways")
    if request.method == "POST":
        name, do = choice("name", payments.WAYS, "way to pay"), choice("do", ("words", "open", "close"))
        w = payments.WAYS[name]
        db.run("INSERT INTO pay_ways (name) VALUES (?) ON CONFLICT (name) DO NOTHING", name)
        if do == "words":
            db.run("UPDATE pay_ways SET words=? WHERE name=?", text("words", "Words for members", False, 1000), name)
        elif do == "close":
            db.run("UPDATE pay_ways SET is_open=0 WHERE name=?", name)
        else:
            my_password()
            if w.missing():
                raise FormError(f"{w.label} cannot open yet. " + ". ".join(w.missing()) + ".")
            db.run("UPDATE pay_ways SET is_open=1 WHERE name=?", name)
        log(f"{w.label}: " + {"words": "words changed", "open": "opened", "close": "closed"}[do])
        flash("Saved.", "green")
        return redirect(url)
    blocks = []
    for name, w in payments.WAYS.items():
        r, lack = payments.row(name), w.missing()
        shut = act("Close", url, "ghost", f"Close {w.label}? Members can no longer pay with it.", do="close", name=name) if r["is_open"] else ""
        blocks.append(note(join(stack(w.label, w.about), pill("Open", "green") if payments.is_open(name) else pill("Ready, but closed", "blue") if not lack else pill("Not ready", "gold"), ". ".join(lack) + "." if lack else "", shut), "blue"))
        blocks.append(form(f"Words for members: {w.label}", url, [hid("do", "words"), hid("name", name), field("words", "Bank name, account name and account number" if name == "bank" else "What members read before they pay", "textarea", name == "bank", r["words"], maxlength=1000)], "Save"))
        if not lack and not r["is_open"]:
            blocks.append(form(f"Open {w.label}", url, [hid("do", "open"), hid("name", name), SECRET], "Open it for members", tone="red"))
    return page("Payments", top("ways"), note("No way to pay is open. Ingazi works fully without them." if not payments.open_ways() else "Members can pay with: " + ", ".join(payments.WAYS[n].label for n in payments.open_ways()), "green"),
                note("Never write a key or password on this page. Keys go only in Render, under Environment.", "gold"), *blocks)


# ---------- new features with the help of an AI ----------
@bp.route("/team/money/new", methods=["GET", "POST"])
@need("money")
def asks():
    db, url = get_db(), url_for("money.asks")
    if request.method == "POST":
        if request.form.get("do") == "repo":
            name = text("repo", "Repository", False, 140).replace("https://github.com/", "").strip("/").removesuffix(".git")
            if name and not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
                raise FormError("Write it like name/project.")
            put("github_repo", name)
            flash("Saved.", "green")
            return redirect(url)
        picked = [f for f in request.form.getlist("files") if f in builder.route_files()][:3]
        aid = db.insert("asks", title=text("title", limit=120), what=text("what", "What it must do", limit=4000), why=text("why", "Who needs it and why", limit=2000), files=" ".join(picked), by_id=g.user["id"], at=now())
        log("New feature asked", text("title", limit=120))
        return redirect(url_for("money.ask", row=aid))
    rows = [card(r["title"], url_for("money.ask", row=r["id"]), r["why"][:140], pills=[pill(builder.STEPS[r["status"]], {"approved": "green", "live": "green", "refused": "red"}.get(r["status"], "gold"))], small=r["at"][:10]) for r in db.all("SELECT * FROM asks ORDER BY id DESC LIMIT 100")]
    return page("New features", top("asks"), note("An AI writes the code, the tests run on GitHub, and a person reviews and approves it. Ingazi never runs code from an AI by itself.", "blue"), cards("", rows, "Nothing is asked yet."),
                form("Ask for a new feature", url, [field("title", "Name", maxlength=120), field("what", "What must it do?", "textarea", maxlength=4000, help="Write what a person sees and presses, and what must be refused."), field("why", "Who needs it and why?", "textarea", maxlength=2000), field("files", "Which parts does it change? Three at most", "checks", False, options=[(f, f[:-3].capitalize()) for f in builder.route_files()])], "Save the request", tone="green"),
                form("GitHub repository", url, [hid("do", "repo"), field("repo", "Name", required=False, value=setting("github_repo"), help="Example: name/project. Ingazi reads the test results there.")], "Save"))


@bp.get("/team/money/new/<int:row>/text")
@need("money")
def ask_text(row):
    r = get_db().one("SELECT * FROM asks WHERE id=?", row) or abort(404)
    return Response(r["code"] if request.args.get("what") == "code" else builder.brief(r), mimetype="text/plain", headers={"Content-Disposition": f'attachment; filename="ingazi-feature-{row}{"-code" if request.args.get("what") == "code" else ""}.txt"'})


def _admins():
    return [u["id"] for u in get_db().all("SELECT id,staff FROM users WHERE active=1 AND state='normal' AND staff<>''") if "admin" in u["staff"].split()]


@bp.route("/team/money/new/<int:row>", methods=["GET", "POST"])
@need("money")
def ask(row):
    db, me, url = get_db(), g.user["id"], url_for("money.ask", row=row)
    r = db.one("SELECT * FROM asks WHERE id=?", row) or abort(404)
    alone = len(_admins()) < 2
    if request.method == "POST":
        do = choice("do", ("ai", "code", "tests", "review", "approve", "refuse", "running"))
        if do == "ai":
            slow_down(f"builder{me}", 5)
            code = builder.ask_ai(r)
            db.update("asks", row, code=code, status="written", commit_id="", tests="", review="", reviewed_by=None, approved_by=None, changed_at=now())
        elif do == "code":
            db.update("asks", row, code=text("code", "Answer of the AI", limit=150_000), status="written", commit_id="", tests="", review="", reviewed_by=None, approved_by=None, changed_at=now())
        elif do == "tests":
            if r["status"] in ("asked", "refused", "live"):
                raise FormError("Save the code of the AI first." if r["status"] == "asked" else "This request is finished.")
            full, good, words = builder.tests_of(text("commit", "Commit", limit=40).lower())
            db.update("asks", row, commit_id=full, tests=words, status="tested" if good else "written", review="", reviewed_by=None, approved_by=None, changed_at=now())
            flash(words, "green" if good else "gold")
        elif do == "review":
            if r["status"] != "tested":
                raise FormError("The tests must pass first.")
            if not all(request.form.get(k) for k in ("read", "data", "tried")):
                raise FormError("Confirm each of the three points, or do not approve this code.")
            db.update("asks", row, status="reviewed", review=text("review", "What you found", limit=2000), reviewed_by=me, changed_at=now())
        elif do == "approve":
            if r["status"] != "reviewed":
                raise FormError("A review must come first.")
            if r["reviewed_by"] == me and not alone:
                raise FormError("Another administrator must approve, because you wrote the review.")
            my_password()
            full, good, words = builder.tests_of(r["commit_id"])  # asked again: a result can change
            if not good or full != r["commit_id"]:
                raise FormError(words)
            db.update("asks", row, status="approved", approved_by=me, changed_at=now())
        elif do == "refuse":
            db.update("asks", row, status="refused", reason=text("reason", "Reason", limit=500), changed_at=now())
        elif do == "running":
            if r["status"] != "approved":
                raise FormError("It is not approved yet.")
            if not builder.running(r["commit_id"]):
                raise FormError("The version that runs now does not have this code yet. Merge it on GitHub and wait until Render says Live.")
            db.update("asks", row, status="live", changed_at=now())
        log(f"New feature {row}: {do}", r["title"] + (" (one administrator did the review and the approval)" if do == "approve" and r["reviewed_by"] == me else ""))
        return redirect(url)
    order = ["asked", "written", "tested", "reviewed", "approved", "live"]
    at = order.index(r["status"]) if r["status"] in order else -1
    repo = setting("github_repo")
    done = r["status"] in ("live", "refused")
    return page(r["title"], top("asks"), note(f"Refused: {r['reason']}", "red") if at < 0 else dict(block="ladder", title="", steps=[(builder.STEPS[s], i <= at) for i, s in enumerate(order)]),
                dict(block="text", title="What it must do", body=r["what"]), dict(block="text", title="Who needs it and why", body=r["why"]),
                None if done else note(join("1.", a("Download the text for the AI", "money.ask_text", row=row), act("Let the AI write it now", url, "green", "Send this request and the chosen files of Ingazi to the AI company? It can cost money on your key.", do="ai") if ai.company() else "Give it to any AI, then paste its answer below."), "blue"),
                None if done else form("Paste the answer of the AI", url, [hid("do", "code"), field("code", "Answer", "textarea", maxlength=150000)], "Save the answer", note="It is kept as text. Ingazi does not run it. A new answer starts the tests and the review again."),
                note(join("The answer is saved.", a("Download it", "money.ask_text", row=row, what="code")), "green") if r["code"] else None,
                form("2. Check the tests on GitHub", url, [hid("do", "tests"), field("commit", "Commit", value=r["commit_id"][:12], maxlength=40, help="Put the code on a new branch, never on main. GitHub shows the number of the commit.")], "Ask GitHub") if at >= 1 and not done else None,
                note(join(r["tests"], outside("Read the code on GitHub", f"https://github.com/{repo}/commit/{r['commit_id']}") if repo and r["commit_id"] else ""), "green" if at >= 2 else "gold") if r["tests"] else None,
                form("3. Review", url, [hid("do", "review"), field("read", "I read every changed line", "checkbox"), field("data", "It keeps no new private data without saying so, and has no key or price in it", "checkbox"), field("tried", "I tried it on a phone with a copy, not with real members", "checkbox"), field("review", "What you found", "textarea", maxlength=2000)], "Save the review") if r["status"] == "tested" else None,
                dict(block="text", title="Review", body=r["review"]) if r["review"] else None,
                (note("Another administrator must approve this, because you wrote the review.", "gold") if r["reviewed_by"] == me and not alone else form("4. Approve", url, [hid("do", "approve"), SECRET], "Approve this code", tone="green", note="You are the only administrator, so you do both the review and the approval. The activity log says so." if alone else "")) if r["status"] == "reviewed" else None,
                note(join("5. Merge the branch into main on GitHub. Render then starts the new version.", act("Is it running now?", url, "green", do="running")), "blue") if r["status"] == "approved" else None,
                note(join("It is running. Now decide its rule and price.", a("Features", "money.features")), "green") if r["status"] == "live" else None,
                None if done else form("Refuse this request", url, [hid("do", "refuse"), field("reason", "Reason")], "Refuse", tone="red"))


# ---------- what members see ----------
@bp.route("/packages", methods=["GET", "POST"])
def packages():
    db, me, url = get_db(), g.user, url_for("money.packages")
    if request.method == "POST":
        if not me:
            return redirect(url_for("auth.login"))
        do = choice("do", ("order", "check", "first"))
        if do == "check":
            b = db.one("SELECT * FROM bills WHERE id=?", row_id("id", "bill", "SELECT 1 AS x FROM bills WHERE id=? AND user_id=?", me["id"]))
            state = billing.check(b)
            flash({"paid": "Paid. Your package is open.", "failed": "The payment failed. No money was taken by Ingazi.", "waiting": "The money has not arrived yet."}.get(state, state), {"paid": "green", "failed": "red"}.get(state, "blue"))
        elif do == "first":
            most, mine = access.given(me).get("featured", 0), dict(my_things(me))
            picked = [k for k in request.form.getlist("things") if k in mine]
            if len(picked) > most:
                raise FormError(f"Your package shows {most} first. Choose fewer.")
            for b in db.all("SELECT * FROM boosts WHERE user_id=?", me["id"]):
                db.update(billing.TABLES[b["kind"]], b["target"], featured_until="")
            db.run("DELETE FROM boosts WHERE user_id=?", me["id"])
            for k in picked:
                kind, target = k.split(":")
                db.run("INSERT INTO boosts (user_id,kind,target,at) VALUES (?,?,?,?) ON CONFLICT (kind,target) DO NOTHING", me["id"], kind, int(target), now())
            billing.lift(me["id"])
            flash("Saved.", "green")
        else:
            slow_down(f"pay{me['id']}", 5)
            pid = row_id("price_id", "price", "SELECT 1 AS x FROM plan_prices WHERE id=? AND is_on=1")
            way = request.form.get("way", "") if payments.is_open(request.form.get("way", "")) else ""
            phone = ""
            if way and payments.WAYS[way].asks == "phone":
                phone = sms.clean_phone(text("phone", "Mobile Money number", limit=30))
                if not phone:
                    raise FormError("Write a Rwandan mobile number.")
            bid = billing.order(me, pid, text("code", "Discount code", False, 30), way, phone)
            if db.val("SELECT status FROM bills WHERE id=?", bid) != "paid":
                flash("The bill is ready. Approve the payment, then press Check." if way != "bank" else "The bill is ready. Send the money with the reference below.", "blue")
        return redirect(url)
    mine = db.all("SELECT s.*,p.name FROM subs s JOIN plans p ON p.id=s.plan_id WHERE s.user_id=? AND s.status='active' AND (s.ends='' OR s.ends>=?) ORDER BY s.id DESC", me["id"], today()) if me else []
    bills = db.all("SELECT b.*,p.name FROM bills b JOIN plans p ON p.id=b.plan_id WHERE b.user_id=? ORDER BY b.id DESC LIMIT 20", me["id"]) if me else []
    first = access.given(me).get("featured", 0) if me else 0
    blocks = [table("My packages", ["Package", "Until"], [[s["name"], s["ends"] or "No end"] for s in mine]) if mine else None]
    if not access.live():
        return page("Packages", note("Ingazi is free. Nothing needs a package now.", "green"), *blocks, first_form(me, first, url) if first else None)
    ways_, sale = payments.open_ways(), billing.plans(True)
    for p in sale:
        what = [[f["name"], f"{f['amount']:,}" if access.kind_of(f["control"]) == "number" else "Yes"] for f in billing.inside(p["id"])]
        rows = []
        for x in billing.prices(p["id"]):
            less, d = billing.discount_for(x, "", me and me["id"])
            rows.append([join(billing.show(x["cents"] - less, x["currency"]), pill(d["name"], "green") if d else ""), billing.period(x["every"], x["unit"]) + (f", without the discount {billing.show(x['cents'], x['currency'])}" if d else "")])
        blocks += [dict(block="heading", text=p["name"], link=url), dict(block="text", title="", body=p["about"]) if p["about"] else None, table("", ["Inside", ""], what), table("", ["Price", ""], rows)]
    options = [(x["id"], f"{p['name']}: {billing.show(x['cents'], x['currency'])} {billing.period(x['every'], x['unit'])}") for p in sale for x in billing.prices(p["id"])]
    free = any(x["cents"] == billing.discount_for(x)[0] for p in sale for x in billing.prices(p["id"]))
    if not sale:
        blocks.append(note("No package is on sale now.", "blue"))
    elif not me:
        blocks.append(note(a("Sign in to choose a package", "auth.login"), "blue"))
    elif ways_ or free:
        blocks.append(form("Choose a package", url, [hid("do", "order"), field("price_id", "Package and price", "select", options=[("", "Choose")] + options), field("code", "Discount code", required=False, maxlength=30)] + ([field("way", "How do you pay?", "select", options=[("", "Choose")] + [(n, payments.WAYS[n].label) for n in ways_])] if ways_ else []) + ([field("phone", "Mobile Money number", required=False, value=me["phone"], help="Only for Mobile Money.")] if any(payments.WAYS[n].asks for n in ways_) else []), "Continue", tone="green", note="A package ends on its last day. It is not renewed and nothing more is taken by itself."))
        blocks += [dict(block="text", title=payments.WAYS[n].label, body=payments.row(n)["words"]) for n in ways_ if payments.row(n)["words"]]
    else:
        blocks.append(note(join("Payments are not open yet.", a("Ask the team", "home.help_page")), "gold"))
    if bills:
        blocks.append(table("My bills", ["Bill", "Amount", ""], [[stack(b["name"], f"{b['at'][:10]} · reference {b['reference'][:8].upper()}"), billing.show(b["cents"], b["currency"]), join(pill(*BILL[b["status"]]), act("Check", url, "ghost", do="check", id=b["id"]) if b["status"] == "waiting" else "")] for b in bills]))
    return page("Packages", *blocks, first_form(me, first, url) if first else None)


def my_things(me):
    from .extras import THINGS
    db, out = get_db(), []
    for kind, t in THINGS.items():
        if kind in billing.TABLES:
            where = "id IN (SELECT org_id FROM org_staff WHERE user_id=? AND role='admin')" if kind == "org" else f"{t[1]}=?"
            out += [(f"{kind}:{r['id']}", f"{kind.title() if kind != 'org' else 'Page'}: {r['title']}") for r in db.all(f"SELECT id,{t[2]} AS title FROM {t[0]} WHERE {where} AND {t[5]} LIMIT 30", me["id"])]
    return out


def first_form(me, most, url):
    chosen = [f"{b['kind']}:{b['target']}" for b in get_db().all("SELECT * FROM boosts WHERE user_id=?", me["id"])]
    return form("Listings shown first", url, [hid("do", "first"), field("things", f"Choose {most} at most", "checks", False, chosen, my_things(me))], "Save", note="They are marked “Featured (paid)”, because everyone has the right to know.")
