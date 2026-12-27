"""Who may use which part of Ingazi. Asked on the server before every page, so hiding a button is never the only protection.

The code only says what CAN be sold. The administrator decides in Monetization what IS sold. Without a decision everything stays as it is: free.
Signing in, the profile, connections, messages, calls, reading, applying and safety are never marked here, so nobody can lock them.

A new part of the app becomes manageable in the dashboard with one line above its page function:
    @bp.route("/stories", methods=["GET", "POST"])
    @sellable("stories", "Write a story", "POST")
"""
import json

from flask import g

from .db import get_db
from .helpers import setting, today
from .words import LIMITS

PARTS, ROUTES = {}, {}  # filled from the @sellable marks when the app starts
EXTRAS = {"page_early": f"Open a Page before {LIMITS['page_months']} months", "badge": "Badge on the listings of a seller"}  # nobody has these without a package or an upgrade
NUMBERS = {"listings": ("Market listings at one time", 5), "featured": ("Listings shown first, marked as paid", 0), "documents": ("Documents kept in My documents", 20), "posts_day": ("Posts in one day", LIMITS["posts_day"]),
           "shelves": ("Collections of saved posts", LIMITS["shelves"]), "links": ("Links on the profile", LIMITS["links"]), "invites": ("Candidates invited for one opportunity", 30)}
RULES = {"free": "Free for everyone", "paid": "Only with a package", "off": "Switched off for everyone"}
UPGRADED = {"page_early": 1, "badge": 1, "listings": 20}  # what a member has whom the team upgraded by hand


def sellable(key, label, method="POST"):
    """Marks a page (GET) or an action (POST) that the administrator may put in a package."""
    def mark(view):
        view.sells = [*getattr(view, "sells", ()), (key, label, method)]
        return view
    return mark


def register(app):
    for endpoint, view in app.view_functions.items():
        for key, label, method in getattr(view, "sells", ()):
            if key in EXTRAS or key in NUMBERS:
                raise RuntimeError(f"The name {key} is used twice in access.py")
            PARTS[key] = label
            ROUTES[endpoint, method] = key


def kind_of(key):
    return "part" if key in PARTS else "extra" if key in EXTRAS else "number" if key in NUMBERS else ""


def label_of(key):
    return PARTS.get(key) or EXTRAS.get(key) or (NUMBERS[key][0] if key in NUMBERS else key)


def controls():
    return {**{k: PARTS[k] for k in sorted(PARTS, key=PARTS.get)}, **EXTRAS, **{k: v[0] for k, v in NUMBERS.items()}}


def rules():
    """control -> the administrator's decision. Read once for each request."""
    if "rules" not in g:
        g.rules = {r["control"]: r for r in get_db().all("SELECT * FROM features")}
    return g.rules


def live():
    """Paid services are on. Until the administrator switches them on, nothing needs a package."""
    return setting("billing_on") == "1" and (setting("billing_from") or "") <= today()


def forget():
    for k in ("rules", "gives"):
        g.pop(k, None)


def merge(into, more):
    for k, n in more.items():
        into[k] = max(into.get(k, 0), int(n))
    return into


def given(user):
    """What this member's packages open. A package keeps what it had on the day it started, and also gets what is added later."""
    kept = g.setdefault("gives", {})
    if user["id"] not in kept:
        db, day = get_db(), today()
        out = dict(UPGRADED) if user["premium_until"] >= day else {}
        for s in db.all("SELECT plan_id,gives FROM subs WHERE user_id=? AND status='active' AND starts<=? AND (ends='' OR ends>=?)", user["id"], day, day):
            merge(out, json.loads(s["gives"]))
            merge(out, {r["control"]: r["amount"] for r in db.all("SELECT f.control,p.amount FROM plan_features p JOIN features f ON f.id=p.feature_id WHERE p.plan_id=?", s["plan_id"])})
        kept[user["id"]] = out
    return kept[user["id"]]


def may(user, key):
    rule = rules().get(key)
    if rule and rule["rule"] == "off":
        return False
    if user and (given(user).get(key) or key in PARTS and "admin" in user.get("roles", ())):
        return True
    if rule and rule["rule"] == "free":
        return True
    return key not in EXTRAS and not (rule and live())


def amount(user, key):
    """A limit, such as listings at one time: the free number, or more from a package."""
    normal, rule = NUMBERS[key][1], rules().get(key)
    if rule and rule["free"] is not None and (rule["rule"] == "free" or live()):
        normal = rule["free"]
    return max(normal, given(user).get(key, 0)) if user else normal


def closed(user, endpoint, method):
    """The part that stops this request, or ''."""
    key = ROUTES.get((endpoint, "GET" if method == "HEAD" else method))
    return key if key and not may(user, key) else ""
