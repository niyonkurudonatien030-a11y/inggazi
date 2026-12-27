"""The ways to pay. Each way does two things: start a payment, and ask the company whether it was really paid.

Every way is closed until the administrator opens it, and it can open only when its connection is written and its keys are in Render.
Keys never enter the database or a page. A new company needs one class here; billing.py, the packages and the dashboard stay the same.
"""
import os
import uuid

import requests
from flask import current_app

from .db import get_db


def key(name):
    return current_app.config.get(name) or os.environ.get(name, "")


class Way:
    label, about, needs, asks, written, by_hand = "", "", (), "", False, False

    def missing(self):
        """What stops this way from opening. An empty list means that it is ready."""
        return ([] if self.written else ["The connection to this company is not written yet. It needs a contract and the company's documents first"]) + [f"The key {n} is not in Render" for n in self.needs if not key(n)]

    def accepts(self, currency, cents):
        return True

    def start(self, bill, phone=""):
        raise NotImplementedError

    def check(self, bill):
        """('waiting' | 'paid' | 'failed', cents, currency), as the company says."""
        raise NotImplementedError


class Momo(Way):
    label, about, written, asks = "MTN MoMo", "The member approves the payment on the phone.", True, "phone"
    needs = ("MOMO_SUBSCRIPTION_KEY", "MOMO_API_USER", "MOMO_API_KEY")

    def accepts(self, currency, cents):
        return cents % 100 == 0 and currency == ("EUR" if key("MOMO_ENVIRONMENT") == "sandbox" else "RWF")  # MTN's test system accepts EUR only

    def _call(self, method, path, token=None, headers=None, **kw):
        h = {"Ocp-Apim-Subscription-Key": key("MOMO_SUBSCRIPTION_KEY"), **(headers or {})}
        if token:
            h.update({"Authorization": f"Bearer {token}", "X-Target-Environment": key("MOMO_ENVIRONMENT")})
        r = requests.request(method, key("MOMO_BASE_URL") + path, headers=h, timeout=20, **kw)
        r.raise_for_status()
        return r

    def _token(self):
        return self._call("POST", "/collection/token/", auth=(key("MOMO_API_USER"), key("MOMO_API_KEY"))).json()["access_token"]

    def start(self, bill, phone=""):
        self._call("POST", "/collection/v1_0/requesttopay", self._token(), {"X-Reference-Id": bill["reference"]},
                   json={"amount": str(bill["cents"] // 100), "currency": bill["currency"], "externalId": str(bill["id"]), "payer": {"partyIdType": "MSISDN", "partyId": phone.lstrip("+")}, "payerMessage": "Ingazi", "payeeNote": "Ingazi"})

    def check(self, bill):
        r = self._call("GET", f"/collection/v1_0/requesttopay/{bill['reference']}", self._token()).json()
        state = {"SUCCESSFUL": "paid", "FAILED": "failed"}.get(r.get("status"), "waiting")
        return state, round(float(r.get("amount") or 0) * 100), r.get("currency", "")


class Airtel(Way):
    label, about, asks = "Airtel Money", "The member approves the payment on the phone.", "phone"
    needs = ("AIRTEL_BASE_URL", "AIRTEL_CLIENT_ID", "AIRTEL_CLIENT_SECRET")


class Visa(Way):
    label, about = "Visa", "The member pays on the page of a card company. Ingazi never sees the card number."
    needs = ("CARD_GATEWAY_URL", "CARD_GATEWAY_KEY")


class Mastercard(Visa):
    label = "Mastercard"


class Bank(Way):
    label, about, written, by_hand = "Bank transfer", "The member sends money with the reference. An administrator confirms it after reading the bank account.", True, True

    def missing(self):
        return [] if row("bank")["words"] else ["Write the bank details that members will see"]

    def start(self, bill, phone=""):
        """Nothing to call: the page shows the bank details and the reference."""

    def check(self, bill):
        return "waiting", 0, ""


WAYS = {"momo": Momo(), "airtel": Airtel(), "visa": Visa(), "mastercard": Mastercard(), "bank": Bank()}


def row(name):
    return get_db().one("SELECT * FROM pay_ways WHERE name=?", name) or {"name": name, "is_open": 0, "words": ""}


def is_open(name):
    return name in WAYS and bool(row(name)["is_open"]) and not WAYS[name].missing()


def open_ways():
    return [n for n in WAYS if is_open(n)]


def new_reference():
    return str(uuid.uuid4())
