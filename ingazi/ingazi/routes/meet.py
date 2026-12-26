"""Way 1 of a real connection: two people who are together. One code, one use, two minutes, two approvals."""
import hashlib
import hmac
import ipaddress
import secrets

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for
from markupsafe import Markup

from ..bonds import connect, link_between
from ..db import get_db
from ..helpers import FormError, choice, clock, notify, now, row_id
from ..people import USER, ids, reachable, walled
from ..security import may_reach, need, record_attempt, too_many_attempts
from ..words import REAL, RELATIONS

bp = Blueprint("meet", __name__)
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # without I, L, O, 0 and 1, which look alike
LIFE = 60 * REAL["minutes"]


def qr(text):
    """The code as a small picture made here, without another company."""
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    q = QRCode(None, QRErrorCorrectLevel.M)
    q.addData(text)
    q.make()
    n = q.getModuleCount()
    path = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y in range(n) for x in range(n) if q.isDark(y, x))
    return Markup(f'<svg class="qr" viewBox="0 0 {n + 8} {n + 8}" role="img" aria-label="Connection code" shape-rendering="crispEdges"><path fill="#fff" d="M0 0h{n + 8}v{n + 8}H0z"/><path fill="#000" d="{path}"/></svg>')


def network():
    """A print of the network of this phone. Phones on one Wi-Fi or hotspot share it; the address itself is not kept."""
    raw = (request.headers.get("CF-Connecting-IP") if current_app.config.get("ON_RENDER") else "") or request.remote_addr or ""
    try:
        ip = ipaddress.ip_address(raw.strip())
        raw = str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        return ""
    return hmac.new(current_app.config["SECRET_KEY"].encode(), b"net|" + raw.encode(), hashlib.sha256).hexdigest()[:32]


def fresh(m):
    """The state now. An open meeting ends by itself after two minutes."""
    if m["status"] == "open" and m["expires"] <= clock():
        get_db().move("meets", m["id"], "open", "expired")
        m["status"] = "expired"
    return m


def not_yet_linked(uid):
    r = link_between(g.user["id"], uid)
    if r and r["status"] == "linked":
        raise FormError("You are already connected.")


@bp.get("/meet")
@need()
def index():
    db, me, net = get_db(), g.user, network()
    here = db.one("SELECT * FROM near WHERE user_id=? AND seen>? AND network=?", me["id"], clock() - LIFE, net) if net else None
    around = db.all(f"SELECT {USER} FROM near n JOIN users u ON u.id=n.user_id WHERE n.network=? AND n.seen>? AND n.user_id<>? AND u.active=1 AND u.state<>'closed' AND u.id NOT IN ({ids(walled())}) AND u.id NOT IN (SELECT CASE WHEN a_id=? THEN b_id ELSE a_id END FROM links WHERE status='linked' AND (a_id=? OR b_id=?)) ORDER BY u.names LIMIT 20", net, clock() - LIFE, me["id"], me["id"], me["id"], me["id"]) if here else []
    return render_template("meet.html", title="Connect", here=here, around=around, relations=RELATIONS, real=REAL, code=request.args.get("code", "")[:12])


@bp.post("/meet/new")
@need()
def new():
    """The receiver shows this code."""
    may_reach()
    db, me = get_db(), g.user
    db.run("UPDATE meets SET status='expired' WHERE host_id=? AND way='code' AND status='open'", me["id"])  # one code at a time
    code = "".join(secrets.choice(LETTERS) for _ in range(8))
    mid = db.insert("meets", code=code, way="code", host_id=me["id"], at=now(), expires=clock() + LIFE)
    return redirect(url_for("meet.show", meet_id=mid))


@bp.route("/meet/c/<code>", methods=["GET", "POST"])
@need()
def scan(code):
    """The sender arrives here from the camera, or by typing the code. Opening the page changes nothing; pressing the button does."""
    db, me = get_db(), g.user
    key = f"meet|{me['id']}"  # counted for the person, because a whole event can share one network
    if too_many_attempts(key, "", 10):
        raise FormError("Too many wrong codes. Wait 15 minutes.")
    m = db.one("SELECT * FROM meets WHERE code=? AND way='code'", code.upper().replace("-", "").replace(" ", "")[:12])
    if not m:
        record_attempt(key, "")
        flash("This code is not correct. Look at the other phone again.", "red")
        return redirect(url_for("meet.index"))
    if m["host_id"] == me["id"] or m["guest_id"] == me["id"]:
        return redirect(url_for("meet.show", meet_id=m["id"]))
    host = reachable(m["host_id"]) or abort(404)
    if fresh(m)["status"] != "open" or m["guest_id"]:
        flash("This code was used or its two minutes are over. Ask for a new one.", "red")
        return redirect(url_for("meet.index"))
    if request.method == "POST":
        may_reach()
        not_yet_linked(host["id"])
        relation = choice("relation", RELATIONS, "how you know each other")
        if db.run("UPDATE meets SET guest_id=?,relation=? WHERE id=? AND guest_id IS NULL AND status='open' AND expires>?", me["id"], relation, m["id"], clock()).rowcount != 1:
            raise FormError("This code was used or its two minutes are over. Ask for a new one.")
        return redirect(url_for("meet.show", meet_id=m["id"]))
    return render_template("meet_one.html", title=f"Connect with {host['names']}", m=m, other=host, side="scan", left=m["expires"] - clock(), relations=RELATIONS)


@bp.post("/meet/type")
@need()
def typed():
    code = "".join(c for c in request.form.get("code", "").upper() if c.isalnum())[:12]
    if len(code) != 8:
        raise FormError("The code has 8 letters and numbers.")
    return redirect(url_for("meet.scan", code=code))


# ---------- the same Wi-Fi or hotspot ----------
@bp.post("/meet/near")
@need()
def near():
    db, me, net = get_db(), g.user, network()
    if not net:
        raise FormError("Your network could not be read. Use the code.")
    db.run("INSERT INTO near (user_id,network,seen) VALUES (?,?,?) ON CONFLICT (user_id) DO UPDATE SET network=excluded.network, seen=excluded.seen", me["id"], net, clock())
    return redirect(url_for("meet.index") + "#near")


@bp.post("/meet/ask")
@need()
def ask():
    """Asking is the first approval. The other person approves with the number they hear from the asker."""
    may_reach()
    db, me, net = get_db(), g.user, network()
    uid = row_id("user_id", "person", "SELECT 1 AS x FROM users WHERE id=?")
    u = reachable(uid) or abort(404)
    same = db.val("SELECT COUNT(*) FROM near WHERE user_id IN (?,?) AND network=? AND seen>?", me["id"], uid, net, clock() - LIFE) if net else 0
    if same != 2:
        raise FormError("You are no longer on the same network. Both press “Look around” again, or use the code.")
    not_yet_linked(uid)
    old = db.one("SELECT id FROM meets WHERE way='near' AND status='open' AND expires>? AND (host_id=? AND guest_id=? OR host_id=? AND guest_id=?)", clock(), uid, me["id"], me["id"], uid)
    if old:
        return redirect(url_for("meet.show", meet_id=old["id"]))
    mid = db.insert("meets", code=secrets.token_hex(12), way="near", host_id=uid, guest_id=me["id"], relation=choice("relation", RELATIONS, "how you know each other"), number=f"{secrets.randbelow(900) + 100}", at=now(), expires=clock() + LIFE)
    notify([uid], f"{me['names']} is next to you and wants to connect. You have two minutes", url_for("meet.show", meet_id=mid), "gold")
    return redirect(url_for("meet.show", meet_id=mid))


# ---------- the two approvals ----------
def mine(meet_id):
    m = get_db().one("SELECT * FROM meets WHERE id=?", meet_id)
    if not m or g.user["id"] not in (m["host_id"], m["guest_id"]):
        abort(404)
    return fresh(m)


@bp.route("/meet/<int:meet_id>", methods=["GET", "POST"])
@need()
def show(meet_id):
    db, me, m = get_db(), g.user, mine(meet_id)
    host = m["host_id"] == me["id"]
    if request.method == "POST":
        do = choice("do", ("yes", "no"))
        if m["status"] != "open":
            raise FormError("The two minutes are over. Start again." if m["status"] == "expired" else "This meeting is finished.")
        if do == "no":
            db.move("meets", meet_id, "open", "refused")
            flash("Stopped. Nothing is saved between you.", "green")
            return redirect(url_for("meet.index"))
        if not host or not m["guest_id"]:
            abort(403)
        may_reach()
        if m["way"] == "near" and not hmac.compare_digest(request.form.get("number", "").strip().encode(), m["number"].encode()):
            db.update("meets", meet_id, tries=m["tries"] + 1, status="refused" if m["tries"] >= 2 else "open")
            flash("This is not the number. " + ("Start again." if m["tries"] >= 2 else "Ask the person next to you."), "red")
            return redirect(url_for("meet.show", meet_id=meet_id))
        guest = reachable(m["guest_id"]) or abort(404)
        # one statement decides, so an approval after the last second can never pass
        if db.run("UPDATE meets SET status='done' WHERE id=? AND status='open' AND expires>?", meet_id, clock()).rowcount != 1:
            raise FormError("The two minutes are over. Start again.")
        connect(guest["id"], me["id"], m["relation"], m["way"])
        notify([guest["id"]], f"You and {me['names']} are connected", url_for("people.profile", username=me["username"]), "green")
        flash(f"You and {guest['names']} are connected.", "green")
        return redirect(url_for("people.profile", username=guest["username"]))
    uid = m["guest_id"] if host else m["host_id"]
    other = db.one(f"SELECT {USER} FROM users u WHERE u.id=?", uid) if uid else None
    picture = qr(url_for("meet.scan", code=m["code"], _external=True)) if host and m["way"] == "code" and m["status"] == "open" and not uid else ""
    return render_template("meet_one.html", title="Connect", m=m, other=other, side="host" if host else "guest", left=max(0, m["expires"] - clock()), qr=picture, relations=RELATIONS)


@bp.get("/meet/<int:meet_id>/state")
@need()
def state(meet_id):
    m = mine(meet_id)
    return jsonify(key=f"{m['status']}{m['guest_id'] or ''}", left=max(0, m["expires"] - clock()))
