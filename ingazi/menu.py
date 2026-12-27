"""The menu and the small numbers on it. It opens only with the Menu button: most used at the top, account and legal at the bottom."""
from flask import url_for

from . import access
from .db import get_db
from .security import can

MENU = [("Services", "places.services", "services"), ("Market", "market.index", "market"), ("Jobs", "jobs.index", "jobs"), ("Events", "places.events", "events"), ("AI Assistant", "extras.assistant", "ai"), ("Saved feeds", "posts.saved", "save"),
        ("Connections", "people.network", "people"), ("Opportunities", "jobs.index", "opportunities"), ("Courses", "places.courses", "courses"), ("Posts", "people.my_posts", "posts"), ("Pages", "jobs.my_pages", "pages"), ("Followers", "people.followers", "followers")]
MORE = [("For you", "extras.for_you"), ("Groups", "places.circles"), ("My applications", "jobs.mine"), ("My documents", "documents.index"), ("Verify my identity", "verify.index"), ("Trust centre", "trust.mine"), ("How we decide", "trust.numbers"), ("Packages", "money.packages"), ("Our apps", "more.apps")]
SYSTEM = [("Settings", "more.hub", "settings"), ("Privacy", "more.settings", "privacy"), ("Security", "safety.index", "security"), ("User agreement and terms of use", "home.terms", "paper"), ("Code of conduct", "home.rules", "conduct"), ("Report a problem", "more.problem", "problem"), ("Help and support", "home.help_page", "help")]
TEAM = [("Adverts", "extras.adverts", "settings"), ("Backup", "extras.download", "settings"), ("Problems", "more.problems", "settings"), ("App file", "more.app_setup", "settings"), ("Identity checks", "verify.desk", "identity"), ("Listings to check", "market.desk", "check"), ("Reports", "trust.desk", "cases"), ("Second signatures", "trust.second", "close"), ("Appeals", "trust.appeals", "appeals"), ("Recovery desk", "recover.desk", "recover"), ("To check", "jobs.desk", "check"), ("Staff members", "more.team", "staff"), ("Monetization", "money.index", "money"), ("Activity log", "more.activity", "log")]


def menu_for(user):
    where = lambda name, page: url_for(page, kind="job") if name == "Jobs" else url_for(page)
    return {"main": [(t, where(t, e), i) for t, e, i in MENU], "more": [(t, url_for(e)) for t, e in MORE if e != "money.packages" or access.live() or access.given(user)],
            "team": [(t, url_for(e)) for t, e, w in TEAM if can(user, w)], "system": [(t, url_for(e), i) for t, e, i in SYSTEM]}


def badges(user):
    db, me = get_db(), user["id"]
    return {"alerts": db.val("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", me),
            "messages": db.val("SELECT COUNT(*) FROM talks WHERE status<>'closed' AND (a_id=? AND last_at>a_seen OR b_id=? AND last_at>b_seen)", me, me),
            "links": db.val("SELECT COUNT(*) FROM links WHERE b_id=? AND status='asked'", me)}
