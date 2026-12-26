"""Suggestions from the person's own profile and activity. Simple word matching, and every suggestion says why."""
import re

from flask import url_for

from .db import get_db
from .helpers import today
from .people import ids, linked, walled

STOP = set("the and for with from that this you your are was were have has will can our their about into not but all any one two job work student rwanda who what when where how more than very also its his her them they she him been being would could should may might must i am is in on at of to a an as or by be do we my me it demo".split())


def words(*texts):
    return {w for t in texts for w in re.findall(r"[^\W\d_]{3,}", (t or "").lower()) if w not in STOP}


def signals(me):
    """word -> weight. What the person did counts more than what the profile says."""
    db, uid, out = get_db(), me["id"], {}

    def add(weight, sql, *params):
        for row in db.all(sql, *params):
            for w in words(*[str(v) for v in row.values() if v]):
                out[w] = out.get(w, 0) + weight

    for w in words(me["headline"], me["about"], me["topics"]):
        out[w] = out.get(w, 0) + 2
    add(3, "SELECT name FROM skills WHERE user_id=?", uid)
    add(2, "SELECT title FROM items WHERE user_id=?", uid)
    add(3, "SELECT j.title,j.skills FROM applies p JOIN jobs j ON j.id=p.job_id WHERE p.user_id=?", uid)
    add(2, "SELECT j.title,j.skills FROM saves s JOIN jobs j ON j.id=s.target WHERE s.kind='job' AND s.user_id=?", uid)
    add(2, "SELECT target FROM follows WHERE user_id=? AND kind='topic'", uid)
    add(1, "SELECT p.topics,p.title FROM reacts r JOIN posts p ON p.id=r.post_id WHERE r.user_id=?", uid)
    add(1, "SELECT c.name FROM circle_people x JOIN circles c ON c.id=x.circle_id WHERE x.user_id=?", uid)
    add(2, "SELECT c.skill,c.title FROM passed x JOIN lessons l ON l.id=x.lesson_id JOIN courses c ON c.id=l.course_id WHERE x.user_id=?", uid)
    add(1, "SELECT s.title FROM orders o JOIN services s ON s.id=o.service_id WHERE o.client_id=?", uid)
    return out


def suggestions(me, most=4):
    """[(section, [(title, link, why)])]"""
    db, uid, mine = get_db(), me["id"], signals(me)
    place, wall = words(me["place"]), ids(walled())

    def rank(rows, title, link, texts):
        found = []
        for r in rows:
            have = words(*[r.get(k) for k in texts])
            same = sorted(have & set(mine), key=lambda w: -mine[w])
            near = sorted(place & words(r.get("place"), r.get("district")))
            score = sum(mine[w] for w in same) + 2 * len(near)
            if score:
                why = ", ".join(dict.fromkeys(same[:3] + near))
                found.append((score, r["id"], (r[title], link(r), "Matches: " + why)))
        return [x for _, _, x in sorted(found, key=lambda t: (-t[0], -t[1]))[:most]]

    out = [
        ("Opportunities", rank(db.all("SELECT j.id,j.title,j.skills,j.place,j.duties,o.name FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.status='published' AND j.closes_on>=? AND j.id NOT IN (SELECT job_id FROM applies WHERE user_id=?) ORDER BY j.id DESC LIMIT 200", today(), uid), "title", lambda r: url_for("jobs.show", job_id=r["id"]), ("title", "skills", "duties"))),
        ("Courses", rank(db.all("SELECT id,title,about,skill FROM courses WHERE hidden=0 AND status='open' AND by_id<>? AND id NOT IN (SELECT course_id FROM certificates WHERE user_id=?) ORDER BY id DESC LIMIT 200", uid, uid), "title", lambda r: url_for("places.course", row=r["id"]), ("title", "about", "skill"))),
        ("Events", rank(db.all("SELECT id,title,about,place FROM events WHERE hidden=0 AND door<>'links' AND starts_at>=? AND id NOT IN (SELECT event_id FROM goers WHERE user_id=?) ORDER BY starts_at LIMIT 200", today(), uid), "title", lambda r: url_for("places.event", row=r["id"]), ("title", "about"))),
        ("Groups", rank(db.all("SELECT id,name,about FROM circles WHERE hidden=0 AND id NOT IN (SELECT circle_id FROM circle_people WHERE user_id=?) LIMIT 200", uid), "name", lambda r: url_for("places.circle", row=r["id"]), ("name", "about"))),
        ("People you could learn from", rank([p for p in db.all(f"SELECT u.id,u.names,u.username,u.headline,u.place FROM users u WHERE u.active=1 AND u.state='normal' AND u.searchable=1 AND u.door<>'links' AND u.agreed_at<>'' AND u.id<>? AND u.id NOT IN ({wall}) ORDER BY u.id DESC LIMIT 300", uid) if p["id"] not in linked()], "names", lambda r: url_for("people.profile", username=r["username"]), ("headline",))),
        ("Services", rank(db.all(f"SELECT s.id,s.title,s.about,s.place FROM services s JOIN users u ON u.id=s.user_id WHERE s.hidden=0 AND u.active=1 AND s.user_id<>? AND s.user_id NOT IN ({wall}) ORDER BY s.id DESC LIMIT 200", uid), "title", lambda r: url_for("places.service", row=r["id"]), ("title", "about"))),
        ("Market", rank(db.all(f"SELECT p.id,p.title,p.about,p.district FROM products p JOIN users u ON u.id=p.user_id WHERE p.status='approved' AND p.hidden=0 AND u.active=1 AND p.user_id<>? AND p.user_id NOT IN ({wall}) ORDER BY p.id DESC LIMIT 200", uid), "title", lambda r: url_for("market.show", row=r["id"]), ("title", "about"))),
    ]
    return [(name, rows) for name, rows in out if rows]


def activities(me):
    """Things to do next, from what is missing or waiting."""
    db, uid = get_db(), me["id"]
    n = lambda sql, *p: db.val("SELECT COUNT(*) FROM " + sql, *p)
    out = []
    closing = db.one("SELECT j.id,j.title,j.closes_on FROM saves s JOIN jobs j ON j.id=s.target WHERE s.kind='job' AND s.user_id=? AND j.status='published' AND j.closes_on>=? AND j.id NOT IN (SELECT job_id FROM applies WHERE user_id=?) ORDER BY j.closes_on LIMIT 1", uid, today(), uid)
    if closing:
        out.append((f"Apply for {closing['title']} before {closing['closes_on']}", url_for("jobs.show", job_id=closing["id"]), "You saved it."))
    if not n("skills WHERE user_id=?", uid):
        out.append(("Add your skills", url_for("people.skills"), "Suggestions get better with them."))
    if not n("items WHERE user_id=? AND kind='study'", uid):
        out.append(("Add your education", url_for("people.add_item"), "It fills your CV too."))
    if not n("docs WHERE user_id=? AND kind='cv'", uid):
        out.append(("Make your CV", url_for("documents.make"), "You have no CV in My documents."))
    if not n("posts WHERE by_id=? AND hidden=0", uid):
        out.append(("Share one piece of your work", url_for("home.dashboard") + "#write", "You have not posted yet."))
    return out[:4]
