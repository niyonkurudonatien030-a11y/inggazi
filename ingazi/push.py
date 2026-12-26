"""Alerts on a phone when Ingazi is closed (Web Push, RFC 8030, 8291 and 8292). No outside service or library:
the browser's own push service carries a message that only that phone can open.

The keys (VAPID) are made once and kept in the database, or come from VAPID_PRIVATE_KEY in Render.
The push service sees only: an encrypted message, its size, and the time. Never the words."""
import base64
import json
import os
import struct
import threading
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import current_app

from .db import Database, get_db


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text):
    text = text.strip()
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def raw_public(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(salt, ikm, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


# ---------- keys ----------
def private_key(db=None):
    """The server's signing key: from VAPID_PRIVATE_KEY, or made once and kept in the settings table."""
    text = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if not text:
        db = db or get_db()
        text = db.val("SELECT value FROM settings WHERE key='vapid_private'") or ""
        if not text:
            key = ec.generate_private_key(ec.SECP256R1())
            text = b64(key.private_numbers().private_value.to_bytes(32, "big"))
            db.run("INSERT INTO settings (key,value) VALUES ('vapid_private',?) ON CONFLICT (key) DO NOTHING", text)
            db.commit()
            text = db.val("SELECT value FROM settings WHERE key='vapid_private'")
    if text.startswith("-----"):
        return serialization.load_pem_private_key(text.encode(), None)
    return ec.derive_private_key(int.from_bytes(unb64(text), "big"), ec.SECP256R1())


def public_key_text(db=None):
    return b64(raw_public(private_key(db)))


def vapid_header(endpoint, key, contact):
    """Authorization: a signed note (ES256 JWT) that says this server sent the message."""
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(endpoint))
    head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64(json.dumps({"aud": origin, "exp": int(time.time()) + 12 * 3600, "sub": contact}, separators=(",", ":")).encode())
    r, s = decode_dss_signature(key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    token = f"{head}.{body}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={b64(raw_public(key))}"


# ---------- encryption (aes128gcm, RFC 8291) ----------
def encrypt(message, p256dh, auth, salt=None, server_key=None):
    """Seal `message` (bytes) so that only the phone holding the private half of p256dh can open it."""
    phone = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))
    secret = unb64(auth)
    mine = server_key or ec.generate_private_key(ec.SECP256R1())
    shared = mine.exchange(ec.ECDH(), phone)
    phone_raw, mine_raw = phone.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint), raw_public(mine)
    ikm = _hkdf(secret, shared, b"WebPush: info\x00" + phone_raw + mine_raw, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    sealed = AESGCM(cek).encrypt(nonce, message + b"\x02", None)  # \x02: this is the last record
    return salt + struct.pack("!IB", 4096, len(mine_raw)) + mine_raw + sealed


def decrypt(body, phone_key, auth):
    """The phone's side, used by the tests to prove that encrypt() is right."""
    salt, rs, n = body[:16], *struct.unpack("!IB", body[16:21])
    server_raw, sealed = body[21:21 + n], body[21 + n:]
    server = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), server_raw)
    shared = phone_key.exchange(ec.ECDH(), server)
    ikm = _hkdf(unb64(auth), shared, b"WebPush: info\x00" + raw_public(phone_key) + server_raw, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    return AESGCM(cek).decrypt(nonce, sealed, None).rstrip(b"\x00")[:-1]


# ---------- sending ----------
def send(user_ids, title, link):
    """Called by notify(). Finds the phones of these people and sends in the background, so the page never waits."""
    if not user_ids:
        return
    db = get_db()
    marks = ",".join("?" * len(user_ids))
    subs = db.all(f"SELECT endpoint,p256dh,auth FROM push_subs WHERE user_id IN ({marks})", *user_ids)
    if not subs:
        return
    app = current_app._get_current_object()
    message = json.dumps({"title": "Ingazi", "body": title[:180], "url": link or "/alerts"}).encode()
    if app.config.get("PUSH_SEND"):  # the tests catch the messages here instead of sending them
        app.config["PUSH_SEND"](subs, message)
        return
    key, contact = private_key(db), "mailto:" + (db.val("SELECT value FROM settings WHERE key='email'") or "team@ingazi.invalid")
    threading.Thread(target=_deliver, args=(app.config["DATABASE_URL"], subs, message, key, contact), daemon=True).start()


def _deliver(url, subs, message, key, contact):
    import requests
    gone = []
    for s in subs:
        try:
            r = requests.post(s["endpoint"], data=encrypt(message, s["p256dh"], s["auth"]), timeout=8, headers={
                "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400", "Urgency": "normal",
                "Authorization": vapid_header(s["endpoint"], key, contact)})
            if r.status_code in (404, 410):  # the phone left: forget it
                gone.append(s["endpoint"])
        except Exception:  # noqa: BLE001 - a phone that cannot be reached must never break a page
            pass
    if gone:
        try:
            db = Database(url)
            for e in gone:
                db.run("DELETE FROM push_subs WHERE endpoint=?", e)
            db.commit()
            db.close()
        except Exception:  # noqa: BLE001
            pass


def good_endpoint(endpoint):
    """Only the push services of real browsers, over https. Stops anyone from making the server call other addresses."""
    host = urlsplit(endpoint).hostname or ""
    allowed = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com", "web.push.apple.com", "notify.windows.com", "push.api.chrome.google.com")
    return endpoint.startswith("https://") and any(host == h or host.endswith("." + h) for h in allowed)
