"""Who fits an opportunity. The points come only from what members of Ingazi can already read on a profile, and from job preferences.

Name, photo, age, gender, religion, language of the name and connections never count. What a person saved, liked or applied for is private and
never counts either. The points order a list; a person of the Page reads the profiles and decides.
"""
from .db import get_db
from .people import ids, linked, walled
from .suggest import words
from .words import JOBS, REMOTE, RUNGS

PROOF = {1: 0.6, 2: 0.75, 3: 0.9, 4: 1.0}  # a skill that was shown or confirmed counts more than one that was only said


def _level(kinds):
    return 4 if "org" in kinds else 3 if "person" in kinds else 2 if kinds & {"item", "course"} else 1


def people_data(uids):
    """uid -> what the profile shows, read in four questions for everybody together."""
    db, inside = get_db(), ids(uids)
    out = {u: dict(skills={}, items=[], want=None) for u in uids}
    kinds = {}
    for r in db.all(f"SELECT p.skill_id,p.kind FROM proofs p JOIN skills s ON s.id=p.skill_id WHERE s.user_id IN ({inside})"):
        kinds.setdefault(r["skill_id"], set()).add(r["kind"])
    for r in db.all(f"SELECT id,user_id,name FROM skills WHERE user_id IN ({inside})"):
        out[r["user_id"]]["skills"][r["name"]] = _level(kinds.get(r["id"], set()))
    for r in db.all(f"SELECT user_id,title,body,place FROM items WHERE user_id IN ({inside})"):
        out[r["user_id"]]["items"].append(r)
    for r in db.all(f"SELECT * FROM wants WHERE user_id IN ({inside})"):
        out[r["user_id"]]["want"] = r
    return out


def fit(job, u, data):
    """{'points': 0 to 100, 'why': [...], 'missing': [...]}"""
    why, missing, asked = [], [], [s.strip() for s in job["skills"].split(",") if s.strip()]
    told = words(u["headline"], u["about"], *[f"{i['title']} {i['body']}" for i in data["items"]])
    points = 0.0
    for want in asked:
        best, name, level = 0.0, "", 1
        for have, rung in data["skills"].items():
            same = 1.0 if have.lower() == want.lower() else 0.7 if words(have) & words(want) else 0.0
            if same * PROOF[rung] > best:
                best, name, level = same * PROOF[rung], have, rung
        if best:
            why.append(f"{name} ({RUNGS[level].lower()})")
        elif words(want) & told:
            best = 0.35
            why.append(f"{want} is in the experience")
        else:
            missing.append(want)
        points += 50 * best / len(asked)
    same = words(job["title"], job["duties"]) & told
    points += (20 if asked else 70) * min(1, len(same) / 6)
    if same:
        why.append("experience with " + ", ".join(sorted(same)[:4]))
    want = data["want"]
    if job["remote"] == "remote":
        points += 10
    elif words(job["place"]) & words(u["place"], want["places"] if want else ""):
        points += 10
        why.append("near " + job["place"] if words(job["place"]) & words(u["place"]) else "wants to work in " + job["place"])
    if want and job["kind"] in want["kinds"].split():
        points += 10
        why.append("looks for: " + JOBS[job["kind"]].lower())
    if want and want["remote"] == job["remote"]:
        points += 5
        why.append(REMOTE[job["remote"]].lower())
    if u["open_to"] and (u["open_who"] == "members" or u["open_who"] == "links" and u["id"] in linked()):
        points += 5
        why.append("open to: " + u["open_to"][:60])
    return dict(points=round(points), why=why, missing=missing)


def level(points):
    return ("Strong match", "green") if points >= 65 else ("Good match", "blue") if points >= 40 else ("Partial match", "gold")


def candidates(job, most=20):
    """The best members for this opportunity. Only people who let members see their profile, and who did not switch this off."""
    db = get_db()
    pool = db.all(f"""SELECT u.id,u.names,u.username,u.headline,u.about,u.place,u.photo_id,u.open_to,u.open_who,u.state FROM users u WHERE u.active=1 AND u.state='normal' AND u.searchable=1 AND u.findable=1 AND u.door<>'links' AND u.agreed_at<>''
        AND u.id NOT IN ({ids(walled())}) AND u.id NOT IN (SELECT user_id FROM org_staff WHERE org_id=?) AND u.id NOT IN (SELECT user_id FROM applies WHERE job_id=?) ORDER BY u.id DESC LIMIT 2000""", job["org_id"], job["id"])
    if not pool:
        return []
    data = people_data([u["id"] for u in pool])
    found = [dict(u, **fit(job, u, data[u["id"]])) for u in pool]
    return sorted([f for f in found if f["points"] >= 20], key=lambda f: (-f["points"], f["names"]))[:most]
