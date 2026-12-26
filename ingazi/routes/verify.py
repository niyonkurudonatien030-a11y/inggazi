"""Identity check, phone code and password reset by SMS (from Hafi Connect)."""
import hashlib
import hmac
import secrets
import time

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, request, url_for

from .. import identity, sms
from ..db import get_db
from ..helpers import FormError, choice, event, log, notify, now, row_id, staff, text
from ..security import can, need, slow_down
from ..ui import a, act, field, form, join, note, page, stack
from .auth import check_new, set_password

bp = Blueprint("verify", __name__)
PHOTOS = {"photo1": "Photo of your face", "photo2": "A second, different photo of your face", "id_card": "Photo of your identity card"}


@bp.route("/verify", methods=["GET", "POST"])
@need()
def index():
    db, me = get_db(), g.user
    check = db.one("SELECT * FROM id_checks WHERE user_id=?", me["id"])
    if request.method == "POST":
        if me["is_demo"]:
            raise FormError("Demo accounts are shared. Never upload real documents to them.")
        if check and check["status"] == "approved":
            raise FormError("Your identity is already confirmed.")
        slow_down("verify", 10)
        if not request.form.get("agree"):
            raise FormError("Agree to the identity check to continue.")
        found = {k: identity.read_photo(request.files.get(k), label) for k, label in PHOTOS.items()}
        if found["photo1"] == found["photo2"]:
            raise FormError("The two face photos must be different pictures.")
        notes = "; ".join(identity.ai_note(found[k], PHOTOS[k]) for k in ("photo1", "photo2"))
        docs = [(k, "image/jpeg", v) for k, v in found.items()]
        cv = request.files.get("cv")
        if cv and cv.filename:
            data = cv.read(3 * 1024 * 1024 + 1)
            if len(data) > 3 * 1024 * 1024 or not data.startswith(b"%PDF-"):
                raise FormError("The CV must be a PDF file up to 3 MB.")
            docs.append(("cv", "application/pdf", data))
        db.run("DELETE FROM id_documents WHERE user_id=?", me["id"])
        for kind, mime, data in docs:
            db.insert("id_documents", user_id=me["id"], kind=kind, mime=mime, data=identity.seal_bytes(data))
        db.run("DELETE FROM id_checks WHERE user_id=?", me["id"])
        db.add("id_checks", user_id=me["id"], status="waiting", ai_notes=notes, at=now())
        notify(staff("identity", but=(me["id"],)), "An identity check waits", url_for("verify.desk"), "gold")
        flash("Sent. A person checks your documents.", "green")
        return redirect(url_for("verify.index"))
    state = check["status"] if check else ""
    phone = db.one("SELECT verified FROM phone_codes WHERE user_id=?", me["id"])
    blocks = []
    if state == "approved":
        blocks.append(note("Your identity is confirmed.", "green"))
    elif state == "waiting":
        blocks.append(note("Your documents wait for a person to check them.", "blue"))
    else:
        if state == "refused":
            blocks.append(note("Not accepted: " + check["note"], "red"))
        blocks.append(form("Send your documents", url_for("verify.index"), [*[field(k, label, "file", accept="image/*") for k, label in PHOTOS.items()], field("cv", "CV (PDF)", "file", False, accept="application/pdf"), field("agree", "I agree that Ingazi keeps these files, encrypted, to check who I am", "checkbox")], "Send", open=True, note="Until a person approves you, you can read, but not publish, apply, ask for a service or write to people."))
    if sms.enabled():
        blocks.append(note("Your phone number is confirmed.", "green") if phone and phone["verified"] else note(join("Your phone number is not confirmed yet.", a("Confirm it", "verify.phone")), "gold"))
    return page("Verify my identity", *blocks)


@bp.route("/verify/desk", methods=["GET", "POST"])
@need("identity")
def desk():
    db, me = get_db(), g.user
    if request.method == "POST":
        uid = row_id("id", "person", "SELECT 1 AS x FROM id_checks WHERE user_id=? AND user_id<>? AND status='waiting'", me["id"])
        ok = choice("do", ("approve", "refuse"), "decision") == "approve"
        why = "" if ok else text("note", "Reason", limit=500)
        db.run("UPDATE id_checks SET status=?, note=?, by_id=?, at=? WHERE user_id=?", "approved" if ok else "refused", why, me["id"], now(), uid)
        log("Identity " + ("approved" if ok else "refused"), f"user {uid}")
        notify([uid], "Your identity is confirmed" if ok else "Your identity check was not accepted", url_for("verify.index"), "green" if ok else "red")
        return redirect(url_for("verify.desk"))
    blocks = []
    for r in db.all("SELECT c.user_id,c.ai_notes,u.names,u.username FROM id_checks c JOIN users u ON u.id=c.user_id WHERE c.status='waiting' AND c.user_id<>? ORDER BY c.at LIMIT 20", me["id"]):
        links = [a(d["kind"], "verify.document", doc_id=d["id"]) for d in db.all("SELECT id,kind FROM id_documents WHERE user_id=? ORDER BY kind", r["user_id"])]
        blocks.append(note(join(stack(f"{r['names']} (@{r['username']})", r["ai_notes"]), *links, act("Approve", url_for("verify.desk"), "green", do="approve", id=r["user_id"])), "blue"))
        blocks.append(form(f"Refuse {r['names']}", url_for("verify.desk"), [field("id", "", "hidden", value=r["user_id"]), field("do", "", "hidden", value="refuse"), field("note", "Reason, which the person reads")], "Refuse", tone="red"))
    return page("Identity checks", *(blocks or [note("Nobody is waiting.", "green")]))


@bp.get("/verify/document/<int:doc_id>")
@need("identity")
def document(doc_id):
    db = get_db()
    d = db.one("SELECT * FROM id_documents WHERE id=?", doc_id) or abort(404)
    log("Identity document opened", f"user {d['user_id']}, {d['kind']}")
    ext = "pdf" if d["mime"] == "application/pdf" else "jpg"
    return Response(identity.open_bytes(d["data"]), mimetype=d["mime"], headers={"Content-Disposition": f'inline; filename="{d["kind"]}.{ext}"', "Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'"})


# ---------- phone ----------
def _hash(uid, phone, code):
    return hmac.new(current_app.config["SECRET_KEY"].encode(), f"{uid}:{phone}:{code}".encode(), hashlib.sha256).hexdigest()


def _send_code(uid, phone, verified=0):
    db, code = get_db(), f"{secrets.randbelow(1_000_000):06d}"
    db.run("DELETE FROM phone_codes WHERE user_id=?", uid)
    db.add("phone_codes", user_id=uid, phone=phone, code_hash=_hash(uid, phone, code), expires=int(time.time()) + 600, verified=verified)
    sms.send(phone, f"Ingazi code: {code}. It expires in 10 minutes. Do not share it.")


def _right(uid, code):
    """Returns the row when the code is right. Five tries only; the count is saved even on failure."""
    db = get_db()
    row = db.one("SELECT * FROM phone_codes WHERE user_id=?", uid)
    if not row or row["expires"] < time.time() or row["tries"] >= 5:
        return None
    db.run("UPDATE phone_codes SET tries=tries+1 WHERE user_id=?", uid)
    db.commit()
    return row if hmac.compare_digest(row["code_hash"], _hash(uid, row["phone"], code)) else None


@bp.route("/verify/phone", methods=["GET", "POST"])
@need()
def phone():
    db, me = get_db(), g.user
    if not sms.enabled():
        abort(404)
    if request.method == "POST":
        if request.form.get("do") == "send":
            number = sms.clean_phone(text("phone", "Phone number", limit=30))
            if not number:
                raise FormError("Write a Rwandan mobile number, for example 0781234567.")
            slow_down(f"sms{me['id']}", 3)
            _send_code(me["id"], number)
            flash("We sent a code.", "green")
        else:
            row = _right(me["id"], text("code", limit=10))
            if not row:
                raise FormError("Wrong or expired code.")
            db.run("UPDATE phone_codes SET verified=1, code_hash='', expires=0 WHERE user_id=?", me["id"])
            db.update("users", me["id"], phone=row["phone"])
            flash("Your phone number is confirmed.", "green")
            return redirect(url_for("verify.index"))
        return redirect(url_for("verify.phone"))
    return page("Confirm my phone", form("Send me a code", url_for("verify.phone"), [field("do", "", "hidden", value="send"), field("phone", "Phone number", value=me["phone"])], "Send", open=True),
                form("I have a code", url_for("verify.phone"), [field("code", "The 6 numbers", inputmode="numeric", autocomplete="one-time-code")], "Confirm", open=True))


def _resettable(number):
    """Only a confirmed number, and never a team member: a stolen SIM card must not open a team account."""
    rows = get_db().all("SELECT u.* FROM users u JOIN phone_codes p ON p.user_id=u.id WHERE p.phone=? AND p.verified=1 AND u.active=1 AND u.staff='' AND u.totp=''", number)
    return rows[0] if len(rows) == 1 else None


@bp.route("/recover/sms", methods=["GET", "POST"])
def reset():
    if not sms.enabled():
        abort(404)
    db = get_db()
    if request.method == "POST":
        number = sms.clean_phone(request.form.get("phone", "")[:30])
        if not number:
            raise FormError("Write a Rwandan mobile number.")
        user = _resettable(number)
        if request.form.get("do") == "send":
            slow_down("forgot", 5)
            slow_down("sms" + number, 3)  # the same for every number, so it tells nothing about who is registered
            if user:
                _send_code(user["id"], number, verified=1)
            db.commit()
            flash("If one account has this confirmed number, we sent it a code.", "green")
        else:
            slow_down("reset", 20)
            db.commit()
            new = request.form.get("new", "")
            check_new(new, user["username"] if user else "\x00")
            if not (user and _right(user["id"], text("code", limit=10))):
                raise FormError("Wrong or expired code.")
            set_password(user["id"], new)
            db.run("UPDATE phone_codes SET code_hash='', expires=0 WHERE user_id=?", user["id"])
            event(user["id"], "Password changed with an SMS code")
            flash("Password changed. You can sign in.", "green")
            return redirect(url_for("auth.login"))
        return redirect(url_for("verify.reset"))
    return page("Reset by SMS", form("1. Send me a code", url_for("verify.reset"), [field("do", "", "hidden", value="send"), field("phone", "My confirmed phone number")], "Send", open=True),
                form("2. Choose a new password", url_for("verify.reset"), [field("phone", "Phone number"), field("code", "The 6 numbers", inputmode="numeric"), field("new", "New password", "password", help="At least 10 characters.")], "Change password", open=True))
