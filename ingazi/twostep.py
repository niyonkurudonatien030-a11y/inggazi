"""Sign-in codes from an authenticator app (TOTP, RFC 6238), with the standard library only. Idea from AmataShield."""
import base64
import hashlib
import hmac
import secrets
import struct
import time


def new_key():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(key, step):
    digest = hmac.new(base64.b32decode(key), struct.pack(">Q", step), hashlib.sha1).digest()
    at = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def step_of(key, code, last=0):
    """The time step this code belongs to, or 0. A code works once and for about a minute."""
    code = "".join(str(code or "").split())
    if len(code) != 6 or not code.isdigit() or not code.isascii():
        return 0
    now = int(time.time()) // 30
    return next((s for s in (now, now - 1, now + 1) if s > last and hmac.compare_digest(code_at(key, s), code)), 0)
