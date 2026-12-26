"""SMS through Africa's Talking. SMS_PROVIDER: africastalking, console (local testing) or off."""
import re

import requests
from flask import current_app


def enabled():
    return current_app.config["SMS_PROVIDER"] != "off"


def clean_phone(raw):
    """+2507XXXXXXXX for a Rwandan mobile number, or None."""
    m = re.match(r"^(?:\+?250|0)(7\d{8})$", re.sub(r"[\s\-()]", "", raw or ""))
    return f"+250{m.group(1)}" if m else None


def send(phone, message):
    """True when the message was handed over. Never raises."""
    c = current_app.config
    if c["SMS_PROVIDER"] == "console":
        print(f"\n*** SMS to {phone}: {message} ***\n", flush=True)
        return True
    if c["SMS_PROVIDER"] != "africastalking":
        return False
    sandbox = c["AT_USERNAME"] == "sandbox"
    host = "api.sandbox.africastalking.com" if sandbox else "api.africastalking.com"
    data = {"username": c["AT_USERNAME"], "message": message, "bulkSMSMode": 1}
    if sandbox:
        url, data["to"] = f"https://{host}/version1/messaging", phone
    else:
        url = f"https://{host}/version1/messaging/bulk"
        data.update(phoneNumber=[phone], senderId=c["AT_SENDER"])
    try:
        reply = requests.post(url, data=data, timeout=15, headers={"apiKey": c["AT_API_KEY"], "Accept": "application/json"})
        reply.raise_for_status()
        sent = reply.json()["SMSMessageData"]["Recipients"]
        return bool(sent) and sent[0]["status"] == "Success"
    except Exception:
        current_app.logger.warning("SMS not sent", exc_info=True)
        return False
