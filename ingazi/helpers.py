"""Dates, form reading, uploads, notifications and the activity log."""
import re
import hmac
import hashlib
import csv
import io
import time
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from flask import current_app, Response, g, request

from .db import get_db

KIGALI = timezone(timedelta(hours=2))


class FormError(Exception):
    """Shown to the person as a message; nothing is saved."""


def now():
    return datetime.now(KIGALI).strftime("%Y-%m-%d %H:%M")


def clock():
    """Seconds, for the things that end after minutes."""
    return int(time.time())


def months_ago(n):
    """The same day n months ago. 31 August minus 6 months is the last day of February."""
    d = date.fromisoformat(today())
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    return date(y, m + 1, min(d.day, monthrange(y, m + 1)[1])).isoformat()


def months_after(day_, n):
    """The first day on which months_ago(n) reaches day_."""
    d = date.fromisoformat(day_)
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    last = monthrange(y, m + 1)[1]
    return (date(y, m + 1, d.day) if d.day <= last else date(y, m + 1, last) + timedelta(days=1)).isoformat()


def today():
    return datetime.now(KIGALI).strftime("%Y-%m-%d")


def text(name, label=None, required=True, limit=4000):
    value = request.form.get(name, "").strip().replace("\x00", "")
    if required and not value:
        raise FormError(f"Fill in: {label or name.replace('_', ' ')}.")
    if len(value) > limit:
        raise FormError(f"{label or name} is too long (maximum {limit} characters).")
    return value


def whole(name, label=None, low=1, high=500_000_000):
    raw = text(name, label).replace(",", "").replace(" ", "")
    if not raw.lstrip("-").isascii() or not raw.lstrip("-").isdigit() or not low <= int(raw) <= high:
        raise FormError(f"{label or name} must be a whole number from {low:,} to {high:,}.")
    return int(raw)


def decimal(raw, label, low, high):
    try:
        value = float(raw)
    except ValueError:
        raise FormError(f"{label} must be a number.") from None
    if not low <= value <= high:  # also refuses NaN
        raise FormError(f"{label} must be between {low:g} and {high:g}.")
    return round(value, 2)


def day(name, label=None, required=True, past_only=False):
    raw = text(name, label, required)
    if not raw:
        return ""
    try:
        value = date.fromisoformat(raw).isoformat()
    except ValueError:
        raise FormError(f"{label or name} is not a correct date.") from None
    if past_only and value > today():
        raise FormError(f"{label or name} cannot be in the future.")
    return value


def moment(name, label=None, required=True):
    raw = text(name, label, required)
    if not raw:
        return ""
    try:
        return datetime.fromisoformat(raw).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        raise FormError(f"{label or name} is not a correct date and time.") from None


def web_link(name, label="Internet address", required=False):
    value = text(name, label, required, limit=1000)
    link = clean_link(value)
    if value and not link:
        raise FormError(f"{label}: this link is not complete. Write it like example.com/page" + ("." if required else ", or leave it empty."))
    return link


def clean_link(value):
    """'meet.google.com/abc', 'www.x.rw' or a pasted sentence with a link in it becomes 'https://...'. Returns '' when there is no link."""
    value = (value or "").strip()
    inside = re.search(r"https?://\S+", value, re.I)
    if inside:
        value = inside[0].rstrip(".,;)>”\"'") if inside[0] != value else value
    elif re.search(r"\s", value) or re.match(r"[a-z][a-z0-9+.-]*:(?!\d)", value, re.I):  # words, or mailto: and javascript:
        return ""
    value = "https://" + re.sub(r"^(https?:)?//", "", value, flags=re.I)
    host = re.split(r"[/?#]", value[8:])[0]
    good = re.fullmatch(r"([^\W_]([\w-]*[^\W_])?\.)+([^\W\d_]{2,}|xn--[a-z0-9-]+)\.?(:\d{1,5})?", host, re.I)
    return value if good and len(value) <= 500 and not re.search(r"[\s<>\"\\]", value) else ""


def choice(name, options, label=None):
    value = request.form.get(name, "")
    if value not in options:
        raise FormError(f"Choose: {label or name.replace('_', ' ')}.")
    return value


def row_id(name, label, sql, *params):
    """Read an id from the form and confirm it exists with the given query (id goes first)."""
    raw = request.form.get(name, "")
    if not raw.isascii() or not raw.isdigit() or int(raw) > 2_000_000_000 or not get_db().one(sql, int(raw), *params):
        raise FormError(f"Choose: {label}.")
    return int(raw)


# ---------- files (kept in the database, because Render's free disk is temporary) ----------
TYPES = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "txt": "text/plain"}
MAGIC = {"pdf": b"%PDF", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff", "png": b"\x89PNG",
         "docx": b"PK", "pptx": b"PK", "xlsx": b"PK", "txt": b""}


def save_file(context, context_id, images_only=False, keep=False, name_of_field="file", sound=False):
    upload = request.files.get(name_of_field)
    if not upload or not upload.filename:
        return None
    name = upload.filename.replace("\\", "/").split("/")[-1].replace("\r", "").replace("\n", "")[-120:]
    ext = name.rsplit(".", 1)[-1].lower()
    allowed = ("jpg", "jpeg", "png") if images_only else tuple(TYPES)
    from .media import MEDIA, _real
    songs = {k: v for k, v in MEDIA.items() if v.startswith("audio/")} if sound else {}
    if ext not in allowed and ext not in songs:
        raise FormError("Allowed files: " + ", ".join((*allowed, *songs)) + ".")
    data = upload.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise FormError("The file is larger than 5 MB.")
    if not data or not _real(ext, data):
        raise FormError("This file is empty or is not a real ." + ext + " file.")
    db = get_db()
    if not keep:
        db.run("DELETE FROM files WHERE context=? AND context_id=?", context, context_id)
    return db.insert("files", name=name, mime=songs.get(ext) or TYPES[ext], size=len(data), data=data,
                     owner_id=g.user["id"], context=context, context_id=context_id)


def file_of(context, context_id):
    return get_db().one("SELECT id,name,size FROM files WHERE context=? AND context_id=?", context, context_id)


# ---------- notifications and activity log ----------
def notify(user_ids, title, link="", tone="blue"):
    db = get_db()
    me = g.user["id"] if getattr(g, "user", None) else None
    people = sorted({u for u in user_ids if u and u != me})
    for uid in people:
        db.add("notifications", user_id=uid, title=title, link=link, tone=tone, at=now())
    if people:
        from . import push
        push.send(people, title, link)  # phones that asked for alerts; never blocks the page


def staff(*work, but=()):
    """Team members who may do this work, without the people in `but`."""
    from .words import CAN
    roles = {r for w in work for r in CAN[w]}
    return [u["id"] for u in get_db().all("SELECT id,staff FROM users WHERE active=1 AND staff<>''") if roles & set(u["staff"].split()) and u["id"] not in but]


def event(user_id, what, device=""):
    """A line in the person's own security history."""
    get_db().insert("security_events", user_id=user_id, what=what, device=device or device_name(), at=now())


def device_name():
    ua = request.headers.get("User-Agent", "") if request else ""
    system = next((n for k, n in (("Android", "Android phone"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows computer"), ("Mac OS", "Mac"), ("Linux", "Linux computer")) if k in ua), "Unknown device")
    browser = next((n for k, n in (("Edg", "Edge"), ("OPR", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari")) if k in ua), "browser")
    return f"{system}, {browser}"


def log(action, detail=""):
    user = getattr(g, "user", None)
    db = get_db()
    if db.pg:
        db.run("SELECT pg_advisory_xact_lock(730261)")  # one entry after the other, so the chain never splits
    row = dict(user_id=user["id"] if user else None, action=action, detail=str(detail)[:500], at=now(), prev=db.val("SELECT seal FROM audit ORDER BY id DESC LIMIT 1") or "start")
    db.add("audit", seal=seal(row), **row)


def seal(row):
    """Each log entry is sealed together with the seal before it, so a changed or removed entry is discovered."""
    words = "|".join(str(row[k]) for k in ("prev", "at", "user_id", "action", "detail"))
    return hmac.new(current_app.config["SECRET_KEY"].encode(), words.encode(), hashlib.sha256).hexdigest()


def check_log():
    """(whole?, entries checked, first wrong entry). """
    last, n = "start", 0
    for r in get_db().all("SELECT * FROM audit WHERE seal<>'' ORDER BY id"):
        if r["prev"] != last or not hmac.compare_digest(seal(r), r["seal"]):
            return False, n, r["id"]
        last, n = r["seal"], n + 1
    return True, n, None


def setting(key, default=""):
    if "settings" not in g:
        g.settings = {r["key"]: r["value"] for r in get_db().all("SELECT key,value FROM settings")}
    return g.settings.get(key, default)


def later(days, start=None):
    return (date.fromisoformat(start or today()) + timedelta(days=days)).isoformat()


def hours_later(hours):
    return (datetime.now(KIGALI) + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")


def csv_file(name, header, rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    for row in rows:  # a leading = + - @ could run as a formula in Excel
        writer.writerow(["'" + c if isinstance(c, str) and c[:1] in "=+-@\t\r" else c for c in row])
    return Response("\ufeff" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
