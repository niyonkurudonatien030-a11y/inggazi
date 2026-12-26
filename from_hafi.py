"""Move the people and records of Hafi Connect into Ingazi.

  python from_hafi.py hafi.db            dry run: shows what would move, changes nothing
  python from_hafi.py hafi.db --apply    really moves it

Set DATABASE_URL (the Ingazi database) and FILE_KEY (the value of the old HAFI_FILE_KEY).
The Hafi file is only read. Take a backup of both first. Never put hafi.db in GitHub.
"""
import json
import os
import re
import sqlite3
import sys
import unicodedata

from flask import Flask

from ingazi import identity
from ingazi.db import Database, create_tables
from ingazi.helpers import later, now
from ingazi.routes.auth import KEPT
from ingazi.sms import clean_phone

# the original rows are also kept as records
ARCHIVE = ("users", "providers", "seekers", "businesses", "jobs", "applications", "bookings", "reviews", "reports", "ads", "payments")
SECRET = {"password_hash", "session_version", "code_hash", "secret", "data", "photo"}
OWNER = ("user_id", "customer_id", "reporter_id")


def stamp(value):
    return (value or now())[:16].replace("T", " ")


def move(old, db):
    """Returns (counts, things left out). The caller commits or rolls back."""
    count, left = {}, []

    def add(table, **cols):
        count[table] = count.get(table, 0) + 1
        return db.insert(table, **cols)

    def put(table, **cols):
        count[table] = count.get(table, 0) + 1
        db.add(table, **cols)

    have = {r["name"] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    rows = lambda t: [dict(r) for r in old.execute(f"SELECT * FROM {t}")] if t in have else []
    everyone = {r["id"]: r for r in rows("users")}
    U = {}  # old user id -> new user id

    def new_name(full):
        base = unicodedata.normalize("NFKD", full).encode("ascii", "ignore").decode().lower()
        base = re.sub(r"[^a-z0-9]+", ".", base).strip(".")[:24] or "member"
        if len(base) < 3 or base in KEPT:
            base = "member." + base
        name, n = base, 1
        while db.one("SELECT 1 AS x FROM users WHERE username=?", name):
            n += 1
            name = f"{base}.{n}"
        return name

    for u in everyone.values():
        if u["role"] == "admin":
            left.append(f"Hafi admin '{u['full_name']}': not moved. Use the Ingazi administrator.")
            continue
        # quiet by default: nothing about them becomes more public than before
        U[u["id"]] = add("users", username=new_name(u["full_name"]), names=u["full_name"], email=u["email"] or "", phone=u["phone"], password_hash=u["password_hash"], active=u["is_active"],
                         purpose={"worker": "professional", "business": "employer", "customer": "client"}[u["role"]], place=u["district"] or "", searchable=0, door="members",
                         joined_at=stamp(u["created_at"]), agreed_at=stamp(u["consent_at"]))
        for login in (u["phone"], (u["email"] or "").lower()):
            if login:
                put("old_logins", login=login, user_id=U[u["id"]])

    for s in rows("seekers"):
        uid = U.get(s["user_id"])
        if not uid:
            continue
        db.update("users", uid, headline=s["headline"][:160])
        for name in dict.fromkeys(x.strip()[:60] for x in s["skills"].split(",") if x.strip()):
            put("skills", user_id=uid, name=name)
        for kind, title in (("work", "experience"), ("study", "education")):
            if s[title]:
                put("items", user_id=uid, kind=kind, title=title.title(), body=s[title])

    providers, S = {p["id"]: p for p in rows("providers")}, {}
    for p in providers.values():
        uid = U.get(p["user_id"])
        if not uid:
            continue
        about = p["description"] + "\n\nSkills: " + p["skills"]
        if p["contact_consent"]:  # the number is shown only when the person had agreed
            about += f"\nPhone: {p['contact_phone']}" + (f"\nWhatsApp: {p['whatsapp']}" if p["whatsapp"] else "")
        S[p["id"]] = add("services", user_id=uid, title=f"{p['category']} in {p['district']}"[:140], about=about, price="Ask for a price",
                         place=", ".join(x for x in (p["sector"], p["district"]) if x), at=stamp(p["created_at"]), hidden=int(p["status"] != "approved"))
        db.update("services", S[p["id"]], featured_until=p.get("featured_until") or "")

    O = {}
    for b in rows("businesses"):
        uid = U.get(b["user_id"])
        if not uid:
            continue
        name, n = b["name"], 1
        while db.one("SELECT 1 AS x FROM orgs WHERE name=?", name):
            n += 1
            name = f"{b['name']} ({n})"
        about = b["description"] + "\n\nServices: " + b["services"]
        if b["contact_consent"]:
            about += f"\nPhone: {b['contact_phone']}" + (f"\nEmail: {b['contact_email']}" if b["contact_email"] else "")
        O[b["id"]] = (add("orgs", name=name, kind="company", about=about, place=", ".join(x for x in (b["sector"], b["district"]) if x),
                          status="confirmed" if b["verified"] else "unconfirmed", at=stamp(b["created_at"]), hidden=int(b["status"] != "approved")), uid)
        put("org_staff", org_id=O[b["id"]][0], user_id=uid, role="admin")
        db.update("orgs", O[b["id"]][0], featured_until=b.get("featured_until") or "")

    J = {}
    for j in rows("jobs"):
        if j["business_id"] not in O:
            continue
        oid, uid = O[j["business_id"]]
        J[j["id"]] = add("jobs", org_id=oid, by_id=uid, kind="internship" if "intern" in j["job_type"].lower() else "job", title=j["title"], place=j["district"], remote="onsite",
                         pay=j["pay"] or "Not stated in Hafi Connect", duties=j["description"] + (f"\n\nRequirements: {j['requirements']}" if j["requirements"] else ""),
                         skills=j["category"], stages="Not stated in Hafi Connect", answer_days=14, closes_on=j["deadline"],
                         status={"approved": "published", "pending": "submitted", "rejected": "removed", "closed": "closed"}[j["status"]], at=stamp(j["created_at"]))
    for j in rows("jobs"):
        if j["id"] in J:
            db.update("jobs", J[j["id"]], featured_until=j.get("featured_until") or "")
    for u in everyone.values():
        if u["id"] in U and u.get("premium_until"):
            db.update("users", U[u["id"]], premium_until=u["premium_until"])
    states = {"sent": "sent", "shortlisted": "talk", "interview": "talk", "hired": "offer", "rejected": "declined"}
    for p in rows("applications"):
        if p["job_id"] in J and p["user_id"] in U:
            add("applies", job_id=J[p["job_id"]], user_id=U[p["user_id"]], letter=p["message"], status=states[p["status"]], at=stamp(p["created_at"]))

    # a completed booking waits for the client to confirm it and say whether they would ask again
    states = {"requested": "asked", "accepted": "agreed", "declined": "declined", "cancelled": "declined", "completed": "finished"}
    for b in rows("bookings"):
        if b["provider_id"] in S and b["customer_id"] in U:
            add("orders", service_id=S[b["provider_id"]], client_id=U[b["customer_id"]], body=f"{b['details']}\nDay: {b['preferred_date']}", status=states[b["status"]], at=stamp(b["created_at"]))

    talks = {}

    def say(sender, to, body, at):
        if sender not in U or to not in U or sender == to:
            return
        a, b, key = U[sender], U[to], frozenset((U[sender], U[to]))
        if key not in talks:
            talks[key] = add("talks", a_id=a, b_id=b, status="open", at=stamp(at), last_at=stamp(at), a_seen=now(), b_seen=now())
        db.update("talks", talks[key], last_at=stamp(at))
        add("messages", talk_id=talks[key], by_id=a, body=body, at=stamp(at))

    owners = {b["id"]: b["user_id"] for b in rows("businesses")}
    said = [(m["created_at"], m["sender_id"], m["recipient_id"], m["body"]) for m in rows("messages")]
    for e in rows("enquiries"):
        said.append((e["created_at"], e["user_id"], owners.get(e["business_id"]), e["message"]))
        if e["reply"]:
            said.append((e["created_at"], owners.get(e["business_id"]), e["user_id"], e["reply"]))
    for at, sender, to, body in sorted(said, key=lambda x: x[0] or ""):
        say(sender, to, body, at)
    for b in rows("blocks"):
        if b["user_id"] in U and b["blocked_id"] in U:
            put("blocks", user_id=U[b["user_id"]], other_id=U[b["blocked_id"]], kind="block")

    made_products = []
    for p in rows("products"):
        uid = U.get(p["user_id"])
        if not uid:
            continue
        pid = add("products", user_id=uid, kind=p["kind"], title=p["title"], about=p["description"], price=p["price"], unit=p["unit"] or "", district=p["district"],
                  sector=p["sector"] or "", cell=p["cell"] or "", status={"pending": "waiting"}.get(p["status"], p["status"]), note=p["note"] or "", at=stamp(p["created_at"]))
        made_products.append(pid)
        if p["photo"]:
            add("files", name="photo.jpg", mime="image/jpeg", size=len(p["photo"]), data=p["photo"], owner_id=uid, context="product", context_id=pid)
    logos = set()
    for p in rows("photos"):
        if p["kind"] == "business" and p["target_id"] in O:
            oid, uid = O[p["target_id"]]
            context, target = ("logo", oid) if p["status"] == "approved" and oid not in logos else ("hafi-photo", oid)
        elif p["kind"] == "provider" and p["target_id"] in S:
            uid = U[providers[p["target_id"]]["user_id"]]
            context, target = "hafi-photo", S[p["target_id"]]
        else:
            continue
        fid = add("files", name="photo.jpg", mime="image/jpeg", size=len(p["data"]), data=p["data"], owner_id=uid, context=context, context_id=target)
        if context == "logo":
            logos.add(oid)
            db.update("orgs", oid, logo_id=fid)

    documents = rows("documents")
    if documents:  # stop now if the key is wrong, or nobody could ever open the files
        try:
            identity.open_bytes(documents[0]["data"])
        except Exception:
            raise SystemExit("FILE_KEY does not open the stored documents. Use the value of HAFI_FILE_KEY. Nothing was changed.") from None
    for d in documents:
        if d["user_id"] in U:  # still encrypted: copied as it is
            add("id_documents", user_id=U[d["user_id"]], kind=d["kind"], mime=d["mime"], data=d["data"])
    for v in rows("verifications"):
        if v["user_id"] in U:
            put("id_checks", user_id=U[v["user_id"]], status={"pending": "waiting", "approved": "approved", "rejected": "refused"}[v["status"]], note=v["note"] or "", ai_notes=v["ai_notes"] or "", at=now())
    for p in rows("phone_checks"):
        if p["verified"] and p["user_id"] in U:
            put("phone_codes", user_id=U[p["user_id"]], phone=everyone[p["user_id"]]["phone"], verified=1)

    P = {}
    for p, new in zip([p for p in rows("products") if p["user_id"] in U], made_products):
        P[p["id"]] = new
        db.update("products", new, featured_until=p.get("featured_until") or "")
    targets = {"job": ("job", J), "provider": ("service", S), "business": ("org", {k: v[0] for k, v in O.items()}), "product": ("product", P)}
    for s in rows("saved"):
        kind, found = targets[s["kind"]]
        if s["user_id"] in U and s["target_id"] in found:
            put("saves", user_id=U[s["user_id"]], kind=kind, target=found[s["target_id"]])
    for r in rows("reviews"):
        found = S if r["target_type"] == "provider" else {k: v[0] for k, v in O.items()}
        if r["user_id"] in U and r["target_id"] in found:
            add("ratings", kind="service" if r["target_type"] == "provider" else "org", target=found[r["target_id"]], user_id=U[r["user_id"]], stars=r["rating"], body=r["comment"], at=stamp(r.get("created_at")), hidden=r.get("hidden", 0))
    for ad in rows("ads"):
        add("ads", title=ad["title"], body=ad["body"], link=ad["url"], ends_on=ad["ends_on"], active=ad["active"])
    for al in rows("alerts"):
        word = al["district"] or al["category"]
        if word and al["user_id"] in U:
            add("job_alerts", user_id=U[al["user_id"]], words=word.lower())
    for uid in U.values():
        put("notifications", user_id=uid, title="Hafi Connect is now part of Ingazi. Read the rules and the privacy page, then check your profile.", link="/privacy", at=now())

    for table in ARCHIVE:
        for r in rows(table):
            old_uid = r["id"] if table == "users" else next((r[c] for c in OWNER if c in r), None)
            if table in ("providers", "businesses", "seekers"):
                old_uid = r["user_id"]
            elif table == "jobs":
                old_uid = owners.get(r["business_id"])
            clean = {k: v for k, v in r.items() if k not in SECRET and not isinstance(v, bytes)}
            add("hafi_archive", source=table, user_id=U.get(old_uid), data=json.dumps(clean, ensure_ascii=False))
    waiting = sum(r["status"] == "open" for r in rows("reports"))
    if waiting:
        left.append(f"{waiting} open report(s): kept as records only. Read them in Hafi before moving.")
    return count, left


def main(path, apply=False, allow_demo=False):
    url, key = os.environ.get("DATABASE_URL"), os.environ.get("FILE_KEY")
    if not url or not key:
        raise SystemExit("Set DATABASE_URL and FILE_KEY first.")
    if not os.path.isfile(path):
        raise SystemExit(f"No file called {path}")
    old = sqlite3.connect(f"file:{os.path.abspath(path)}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    app = Flask("from_hafi")
    app.config["FILE_KEY"] = key
    db = Database(url)
    try:
        with app.app_context():
            create_tables(db)
            db.commit()
            if not db.val("SELECT COUNT(*) FROM users"):
                raise SystemExit("Open the Ingazi website once first, so that its administrator exists.")
            if db.val("SELECT COUNT(*) FROM hafi_archive") or db.val("SELECT COUNT(*) FROM old_logins"):
                raise SystemExit("Hafi data is already in this database. Nothing was changed.")
            if not allow_demo and db.val("SELECT COUNT(*) FROM users WHERE is_demo=1"):
                raise SystemExit("This database holds demo accounts with shared passwords. Erase the demo first (Team > Erase the demo).")
            count, left = move(old, db)
        db.commit() if apply else db.rollback()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
        old.close()
    print("Moved:" if apply else "DRY RUN, nothing was changed. Would move:")
    for table, n in sorted(count.items()):
        print(f"  {table:14} {n}")
    for line in left:
        print("  NOTE:", line)
    return count


if __name__ == "__main__":
    args = sys.argv[1:]
    paths = [a for a in args if not a.startswith("--")]
    if len(paths) != 1:
        raise SystemExit(__doc__)
    main(paths[0], "--apply" in args, "--allow-demo" in args)
