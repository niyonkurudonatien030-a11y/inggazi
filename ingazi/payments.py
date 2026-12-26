"""Paid featuring and premium through MTN Mobile Money. Off unless configured.

Something is given only after OUR server has asked MTN and received SUCCESSFUL.
"""
import uuid

import requests
from flask import current_app

from .db import get_db
from .helpers import later, notify, now, today

TABLES = {"product": "products", "service": "services", "job": "jobs", "org": "orgs"}


def on():
    return current_app.config["PAYMENTS"] in ("momo", "test")


def _call(method, path, token=None, headers=None, **kw):
    c = current_app.config
    h = {"Ocp-Apim-Subscription-Key": c["MOMO_SUBSCRIPTION_KEY"], **(headers or {})}
    if token:
        h.update({"Authorization": f"Bearer {token}", "X-Target-Environment": c["MOMO_ENVIRONMENT"]})
    r = requests.request(method, c["MOMO_BASE_URL"] + path, headers=h, timeout=20, **kw)
    r.raise_for_status()
    return r


def _token():
    c = current_app.config
    return _call("POST", "/collection/token/", auth=(c["MOMO_API_USER"], c["MOMO_API_KEY"])).json()["access_token"]


def start(user_id, kind, target, days, phone):
    c, db = current_app.config, get_db()
    amount = c["PRICE_PREMIUM"] if kind == "premium" else c["PRICES"][days]
    currency = "EUR" if c["PAYMENTS"] == "momo" and c["MOMO_ENVIRONMENT"] == "sandbox" else "RWF"  # MTN's sandbox accepts EUR only
    ref = str(uuid.uuid4())
    pid = db.insert("payments", user_id=user_id, reference=ref, kind=kind, target=target, days=days, amount=amount, currency=currency, phone=phone, at=now())
    db.commit()  # written down first, so nothing is ever lost
    if c["PAYMENTS"] == "momo":
        try:
            _call("POST", "/collection/v1_0/requesttopay", _token(), {"X-Reference-Id": ref},
                  json={"amount": str(amount), "currency": currency, "externalId": str(pid), "payer": {"partyIdType": "MSISDN", "partyId": phone.lstrip("+")}, "payerMessage": "Ingazi", "payeeNote": "Ingazi"})
        except Exception:  # it may still have reached MTN, so it stays pending and can be checked
            current_app.logger.warning("MoMo request failed", exc_info=True)
    return pid


def refresh(p):
    if p["status"] != "pending":
        return p["status"]
    c, db = current_app.config, get_db()
    if c["PAYMENTS"] == "test":
        result = {"status": "SUCCESSFUL", "amount": p["amount"], "currency": p["currency"]}
    elif c["PAYMENTS"] == "momo":
        try:
            result = _call("GET", f"/collection/v1_0/requesttopay/{p['reference']}", _token()).json()
        except Exception:
            current_app.logger.warning("MoMo status check failed", exc_info=True)
            return "pending"
    else:
        return "pending"
    if result.get("status") == "FAILED":
        db.move("payments", p["id"], "pending", "failed")
        return "failed"
    if result.get("status") != "SUCCESSFUL" or result.get("currency") != p["currency"] or float(result.get("amount", 0)) != p["amount"]:
        return "pending"
    if db.move("payments", p["id"], "pending", "successful"):  # runs once
        table, column, row = ("users", "premium_until", p["user_id"]) if p["kind"] == "premium" else (TABLES[p["kind"]], "featured_until", p["target"])
        old = db.val(f"SELECT {column} FROM {table} WHERE id=?", row) or ""
        db.update(table, row, **{column: later(p["days"], max(old, today()))})
        notify([p["user_id"]], "Payment received. Thank you.", "/premium", "green")
    return "successful"
