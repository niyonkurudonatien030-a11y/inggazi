"""Run:  python -m unittest discover tests
Set TEST_DATABASE_URL to test on PostgreSQL (use an empty test database)."""
import os
import re
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from ingazi import create_app  # noqa: E402
from ingazi.db import Database  # noqa: E402
from ingazi.helpers import later, today  # noqa: E402

PW = "demo-test-password"
NEW = "three quiet drums"
KEY = "inka amata ubuki inzuki umugati soko inzira ikiraro umugezi ikiyaga umusozi igiti"
EVERYONE = ["admin", "aline", "eric", "claudine", "solange", "mod1", "senior", "helper", "checker", "seller"]


class Person:
    """A signed-in browser."""
    def __init__(self, app, name=None, password=PW):
        self.c, self.name = app.test_client(), name
        if name:
            r = self.post("/login", username=name, password=password)
            assert r.status_code == 302 and r.location == "/home", f"{name} could not sign in"

    def get(self, url, code=200):
        r = self.c.get(url)
        assert r.status_code == code, f"{self.name} GET {url}: {r.status_code}, expected {code}"
        return unescape(r.get_data(as_text=True))

    def post(self, path, /, **data):
        self.c.get("/login")
        self.c.get("/recover")
        with self.c.session_transaction() as s:
            inside = "token" in s
        if inside:
            self.c.get("/password")
        with self.c.session_transaction() as s:
            token = s.get("csrf", "")
        return self.c.post(path, data={"csrf": token, **data}, content_type="multipart/form-data")

    def ok(self, path, /, **data):
        r = self.post(path, **data)
        with self.c.session_transaction() as s:
            bad = [m for t, m in s.get("_flashes", []) if t == "red"]
            s.pop("_flashes", None)
        assert r.status_code == 302 and not bad, f"{self.name} POST {path}: {r.status_code} {bad}"
        return r

    def refused(self, path, /, **data):
        """The app must say no: a closed door or a red message."""
        r = self.post(path, **data)
        with self.c.session_transaction() as s:
            bad = [m for t, m in s.get("_flashes", []) if t == "red"]
            s.pop("_flashes", None)
        assert r.status_code in (403, 404) or bad, f"{self.name} POST {path} was accepted ({r.status_code})"
        return bad[0] if bad else r.status_code


class IngaziTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"
        cls.app = create_app(TESTING=True, DATABASE_URL=cls.url, SECRET_KEY="test", ADMIN_PASSWORD=PW, DEMO_DATA=True, DEMO_PASSWORD=PW, REQUIRE_ID=False)
        db = Database(cls.url)
        db.run("UPDATE users SET must_change=0 WHERE username='admin'")
        db.commit()
        db.close()
        cls.people = {}

    def who(self, name):
        if name not in self.people:
            self.people[name] = Person(self.app, name)
        return self.people[name]

    def db(self, sql, *params):
        db = Database(self.url)
        try:
            return db.one(sql, *params)
        finally:
            db.close()

    def val(self, sql, *params):
        row = self.db(sql, *params)
        return next(iter(row.values())) if row else None

    def change(self, sql, *params):
        db = Database(self.url)
        db.run(sql, *params)
        db.commit()
        db.close()

    def uid(self, name):
        return self.val("SELECT id FROM users WHERE username=?", name)

    # ---------- help ----------
    def join(self, name, names="New Person", **more):
        self.change("DELETE FROM login_attempts")
        p = Person(self.app)
        r = p.post("/join", **{"names": names, "username": name, "password": NEW, "purpose": "student", "old_enough": "1", "rules": "1", **more})
        page = r.get_data(as_text=True)
        assert r.status_code == 200 and "Your recovery key" in page, re.findall(r'role="alert">(.*?)<', page)
        p.words = " ".join(re.findall(r'<li class="pre">(\w+)</li>', page))
        p.name = name
        return p

    def befriend(self, a, b, relation="project"):
        db = Database(self.url)
        db.insert("links", a_id=self.uid(a), b_id=self.uid(b), relation=relation, status="linked", at="2026-01-01 10:00")
        db.commit()
        db.close()

    def prove(self, a, b):
        """As if these two finished their week of talking."""
        db = Database(self.url)
        t = db.insert("talks", a_id=self.uid(a), b_id=self.uid(b), status="open", at="2026-01-01 10:00", last_at="2026-01-01 10:00")
        db.add("pairs", talk_id=t, begin_at="2026-01-01 10:00", ends_at="2026-01-08 10:00", proved_at="2026-01-04 10:00", proved_by="text")
        db.commit()
        db.close()

    def red(self, r):
        return re.findall(r'role="alert">(.*?)<', r.get_data(as_text=True))

    # ---------- pages ----------
    def test_every_page_opens_for_every_person(self):
        for name in [None] + EVERYONE:
            p, seen, todo = Person(self.app) if not name else self.who(name), set(), ["/", "/home", "/trust/numbers", "/search?q=a&kind=jobs"]
            while todo and len(seen) < 130:
                url = todo.pop(0).split("#")[0]
                key = re.sub(r"\d+", "N", url)
                if url in seen or sum(re.sub(r"\d+", "N", s) == key for s in seen) >= 3:
                    continue
                seen.add(url)
                r = p.c.get(url)
                self.assertIn(r.status_code, (200, 302), f"{name}: {url}")
                if r.mimetype == "text/html":
                    todo += [unescape(x) for x in re.findall(r'href="(/[^"]*)"', r.get_data(as_text=True)) if not x.startswith("/static")]
            self.assertGreater(len(seen), 20)

    def test_guests_and_doors(self):
        g = Person(self.app)
        for url in ("/home", "/network", "/messages", "/groups", "/settings", "/trust", "/trust/desk", "/safety"):
            self.assertEqual(g.c.get(url).status_code, 302, url)
        self.assertIn("Aline Uwera", g.get("/p/aline"))
        self.assertNotIn("Internship in electronics or", g.get("/p/aline"), "what a person is open to is not public")
        self.assertEqual(g.c.get("/p/olivier").status_code, 302)
        self.assertNotIn("Olivier", g.get("/search?q=olivier"))
        self.change("UPDATE users SET door='links' WHERE username='david'")
        self.assertIn("only to connections", self.who("aline").get("/p/david"))
        self.assertNotIn("David Rukundo", self.who("aline").get("/search?q=david"))
        self.assertIn("banana fibre", self.who("patrick").get("/p/david"))
        self.change("UPDATE users SET door='members' WHERE username='david'")
        self.who("eric").get("/trust/desk", 403)
        self.who("mod1").get("/trust/appeals", 403)
        self.who("mod1").get("/recovery-desk", 403)
        self.who("helper").get("/trust/desk", 403)

    # ---------- accounts ----------
    def test_joining(self):
        g = Person(self.app)
        form = dict(names="A", username="abc", password=NEW, purpose="student", rules="1")
        self.assertTrue(self.red(g.post("/join", **form)), "16 years must be confirmed")
        form["old_enough"] = "1"
        for bad in (dict(username="aline"), dict(username="Home"), dict(password="short"), dict(password="abc12345678"), dict(contact="07")):
            self.assertTrue(self.red(g.post("/join", **{**form, **bad})), bad)
        p = self.join("fresh1", contact="fresh@example.org")
        self.assertEqual(len(p.words.split()), 12)
        self.assertNotIn(p.words.split()[0], self.val("SELECT key_hash FROM users WHERE username='fresh1'"))
        self.assertNotIn("fresh@example.org", self.who("aline").get("/p/fresh1"))

    def test_devices_can_be_signed_out(self):
        a = self.join("twodev")
        b = Person(self.app, "twodev", NEW)
        b.get("/home")
        a.ok("/safety/devices", id="all")
        self.assertEqual(b.c.get("/home").status_code, 302)
        a.get("/home")
        c = Person(self.app, "twodev", NEW)
        a.ok("/password", old=NEW, new="four quiet drums", again="four quiet drums")
        self.assertEqual(c.c.get("/home").status_code, 302, "a new password closes the other devices")
        a.get("/home")

    # ---------- the story of the founder ----------
    def test_attack_is_undone_with_the_key(self):
        owner = self.join("donat", "Donatien Owner", contact="own@example.org")
        owner.ok("/me/edit", names="Donatien Owner", headline="Builder", purpose="student", open_who="nobody")
        owner.ok("/posts", kind="update", disclose="none", door="members", body="My own old post")
        self.change("UPDATE posts SET at='2026-01-01 08:00' WHERE body='My own old post'")
        self.change("UPDATE snapshots SET at='2026-01-01 08:00' WHERE user_id=?", self.uid("donat"))
        thief = Person(self.app, "donat", NEW)
        thief.ok("/me/edit", names="Fashion Shop", headline="Buy clothes", purpose="client", open_who="nobody")
        thief.ok("/settings", door="public", show_contact="nobody", email="thief@example.org")
        thief.ok("/posts", kind="update", disclose="none", door="public", body="Cheap clothes here")
        self.prove("donat", "olivier")
        thief.ok("/network/connect", do="ask", user_id=self.uid("olivier"), relation="client")
        thief.ok("/password", old=NEW, new="thief has it now", again="thief has it now")
        self.assertEqual(owner.c.get("/home").status_code, 302, "the owner is locked out")
        g = Person(self.app)
        g.refused("/recover/key", username="donat", words="inka " * 12, new="my own drums again")
        g.ok("/recover/key", username="donat", words=owner.words.upper(), new="my own drums again", since="2026-06-01T00:00")
        self.assertEqual(thief.c.get("/home").status_code, 302, "the thief is out")
        row = self.db("SELECT names,headline,email,state FROM users WHERE username='donat'")
        self.assertEqual(row, {"names": "Donatien Owner", "headline": "Builder", "email": "own@example.org", "state": "protected"})
        back = Person(self.app, "donat", "my own drums again")
        page = self.who("aline").get("/p/donat")
        self.assertIn("My own old post", page)
        self.assertNotIn("Cheap clothes", page)
        self.assertIsNone(self.db("SELECT 1 AS x FROM links WHERE a_id=?", self.uid("donat")))
        self.assertIn("not a punishment", back.refused("/posts", kind="update", disclose="none", door="members", body="x"))
        self.change("UPDATE users SET state_until='2026-01-01 00:00' WHERE username='donat'")
        back.ok("/posts", kind="update", disclose="none", door="members", body="I am back")
        self.assertIn("Fashion Shop", back.get("/safety/attack"), "the attack is kept as proof")

    def test_protect_while_signed_in(self):
        p = self.join("stay1")
        other = Person(self.app, "stay1", NEW)
        p.ok("/safety/attack", since="2026-01-01T00:00", restore="1")
        self.assertEqual(other.c.get("/home").status_code, 302)
        self.assertEqual(p.c.get("/home").location, "/password")

    def test_trusted_people_open_an_account(self):
        p = self.join("lost1", "Lost Person")
        for f in ("eric", "olivier"):
            self.befriend("lost1", f)
        p.refused("/safety/trusted", people=self.uid("eric"))
        p.ok("/safety/trusted", people=[self.uid("eric"), self.uid("olivier")])
        g = Person(self.app)
        code = g.ok("/recover/ask", username="lost1", wants="open", way="trusted", story="Phone stolen").location.split("code=")[1]
        x = self.val("SELECT id FROM recoveries WHERE code=?", code)
        self.who("eric").refused("/vouch", id=x, answer="yes")
        self.who("eric").ok("/vouch", id=x, answer="yes", spoke="1")
        self.who("aline").refused("/vouch", id=x, answer="yes", spoke="1")
        g.post("/recover/case", code=code, do="open", new="another good one")
        self.assertEqual(self.val("SELECT status FROM recoveries WHERE id=?", x), "open", "one person is not enough")
        self.who("olivier").ok("/vouch", id=x, answer="yes", spoke="1")
        g.post("/recover/case", code=code, do="open", new="another good one")
        self.assertEqual(self.val("SELECT status FROM recoveries WHERE id=?", x), "ready", "24 hours must pass")
        self.change("UPDATE recoveries SET ready_at='2026-01-01 00:00' WHERE id=?", x)
        g.ok("/recover/case", code=code, do="open", new="another good one")
        Person(self.app, "lost1", "another good one").get("/home")

    def test_the_owner_stops_a_thief_who_asks_for_recovery(self):
        p = self.join("calm1")
        g = Person(self.app)
        code = g.ok("/recover/ask", username="calm1", wants="close", way="person", story="Give it to me").location.split("code=")[1]
        x = self.val("SELECT id FROM recoveries WHERE code=?", code)
        self.who("helper").ok("/recovery-desk", id=x, do="allow", body="Accepted")
        self.assertIn("Stop it", p.get("/safety"))
        p.ok("/safety/stop", id=x)
        self.change("UPDATE recoveries SET ready_at='2026-01-01 00:00' WHERE id=?", x)
        g.post("/recover/case", code=code, do="close", sure="1")
        self.assertEqual(self.val("SELECT active FROM users WHERE username='calm1'"), 1)

    def test_no_dead_end_and_no_hint_about_accounts(self):
        g = Person(self.app)
        code = g.ok("/recover/ask", username="nobody-here", wants="open", way="person", story="x").location.split("code=")[1]
        page = g.get(f"/recover/case?code={code}")
        self.assertNotIn("No account", page)
        p = self.join("gone1")
        code = g.ok("/recover/ask", username="gone1", wants="data", way="person", story="I want my data").location.split("code=")[1]
        x = self.val("SELECT id FROM recoveries WHERE code=?", code)
        self.who("helper").ok("/recovery-desk", id=x, do="refuse", body="Tell me your first connection")
        self.assertIn("does not mean that you lied", g.get(f"/recover/case?code={code}"))
        g.ok("/recover/case", code=code, do="say", body="It was Eric")
        self.assertEqual(self.val("SELECT status FROM recoveries WHERE id=?", x), "open")
        self.who("helper").ok("/recovery-desk", id=x, do="allow", body="Good")
        self.change("UPDATE recoveries SET ready_at='2026-01-01 00:00' WHERE id=?", x)
        r = g.post("/recover/case", code=code, do="data")
        self.assertIn('"gone1"', r.get_data(as_text=True))
        self.assertNotIn("password_hash", r.get_data(as_text=True))

    def test_closing_erases(self):
        p = self.join("leave1", "Leaving Person", contact="0788123456")
        self.befriend("leave1", "eric")
        p.ok("/posts", kind="update", disclose="none", door="public", body="Words to erase")
        p.ok("/messages/to/eric", body="Private words to erase")
        self.assertIn("Words to erase", p.post("/my-data", do="take").get_data(as_text=True))
        p.refused("/my-data", old="wrong password", sure="1")
        uid = self.uid("leave1")
        p.ok("/my-data", old=NEW, sure="1")
        row = self.db("SELECT names,phone,active FROM users WHERE id=?", uid)
        self.assertEqual(row, {"names": "Closed account", "phone": "", "active": 0})
        self.assertEqual(self.val("SELECT COUNT(*) FROM messages WHERE body LIKE '%to erase%'"), 0)
        self.assertEqual(self.val("SELECT COUNT(*) FROM posts WHERE body LIKE '%to erase%'"), 0)
        self.who("eric").get("/messages")
        Person(self.app).get("/p/leave1", 404)

    # ---------- evidence ----------
    def test_a_skill_climbs_only_with_evidence(self):
        with self.app.test_request_context("/"):
            from ingazi.people import rung
            s = self.val("SELECT id FROM skills WHERE user_id=? AND name='Technical writing'", self.uid("aline"))
            self.assertEqual(rung(s), 1)
            self.who("patrick").refused("/p/aline/confirm", id=s, words="I saw this many times at work")
            self.who("eric").refused("/p/aline/confirm", id=s, words="Good")
            self.who("eric").ok("/p/aline/confirm", id=s, words="Her report explained the fault in one page.")
            self.who("eric").refused("/p/aline/confirm", id=s, words="Her report explained the fault in one page.")
            self.assertEqual(rung(s), 3)
            e = self.val("SELECT s.id FROM skills s JOIN users u ON u.id=s.user_id WHERE u.username='eric' AND s.name='Fibre networks'")
            self.assertEqual(rung(e), 4)
            i = self.db("SELECT * FROM items WHERE user_id=? AND title='Network engineer'", self.uid("eric"))
            self.who("eric").ok("/me/add", id=i["id"], kind="work", title="Director of networks", org_id=i["org_id"], starts=i["starts"])
            self.assertEqual(self.val("SELECT status FROM items WHERE id=?", i["id"]), "said", "a changed claim loses its confirmation")
            self.assertLess(rung(e), 4)

    def test_organisations_confirm_claims(self):
        i = self.val("SELECT id FROM items WHERE user_id=? AND status='asked'", self.uid("solange"))
        o = self.val("SELECT org_id FROM items WHERE id=?", i)
        self.who("claudine").refused(f"/organisations/{o}", do="yes", id=i)
        self.who("diane").ok(f"/organisations/{o}", do="yes", id=i)
        self.assertIn("Confirmed by Huye", self.who("aline").get("/p/solange"))
        shop = self.val("SELECT id FROM orgs WHERE status='asked'")
        self.who("eric").refused("/check-desk", kind="org", id=shop, do="yes")
        self.who("checker").refused("/check-desk", kind="org", id=shop, do="no")
        self.who("checker").ok("/check-desk", kind="org", id=shop, do="yes", words="Called the sector")
        self.assertEqual(self.val("SELECT status FROM orgs WHERE id=?", shop), "confirmed")

    # ---------- network ----------
    def test_connecting_needs_a_reason_and_blocks_hold(self):
        p = self.join("net1")
        ol = self.uid("olivier")
        p.refused("/network/connect", do="ask", user_id=ol)
        self.assertIn("not proved", p.refused("/network/connect", do="ask", user_id=ol, relation="learn"))
        self.prove("net1", "olivier")
        p.ok("/network/connect", do="ask", user_id=ol, relation="learn")
        p.refused("/network/connect", do="ask", user_id=ol, relation="learn")
        x = self.val("SELECT id FROM links WHERE a_id=?", self.uid("net1"))
        p.refused("/network/connect", do="accept", id=x)
        self.who("olivier").ok("/network/connect", do="accept", id=x)
        self.assertEqual(self.val("SELECT status FROM links WHERE id=?", x), "linked")
        self.who("olivier").ok("/network/wall", do="block", id=self.uid("net1"))
        p.get("/p/olivier", 404)
        p.get("/messages/to/olivier", 404)
        p.refused("/network/connect", do="ask", user_id=ol, relation="learn")
        self.assertNotIn("Olivier", p.get("/search?q=olivier"))
        self.assertNotIn("Which lesson should I write next", p.get("/home?view=all"))

    def test_invitation_limit(self):
        p = self.join("many1")
        db = Database(self.url)
        from ingazi.helpers import now
        for n in range(25):
            u = db.insert("users", username=f"filler{n}", names="F", password_hash="x", joined_at=now(), agreed_at=now(), searchable=0)
            db.insert("links", a_id=self.uid("many1"), b_id=u, relation="met", at=now())
        db.commit()
        db.close()
        self.prove("many1", "jean")
        self.assertIn("limit", p.refused("/network/connect", do="ask", user_id=self.uid("jean"), relation="met"))

    # ---------- posts ----------
    def test_posts_doors_money_and_numbers(self):
        a, k, s = self.who("aline"), self.who("kevin"), self.who("samuel")
        a.refused("/posts", kind="update", disclose="paid", door="members", body="Buy this")
        a.refused("/posts", kind="update", disclose="none", door="members", body="Guaranteed profit, double your money")
        i = int(a.ok("/posts", kind="update", disclose="paid", paid_by="Amazi shop", door="links", body="Secret for friends #pumps").location.split("/")[-1])
        self.assertIn("Paid by Amazi shop", k.get(f"/posts/{i}"))
        s.get(f"/posts/{i}", 404)
        s.refused(f"/posts/{i}", do="react", kind="useful")
        k.refused(f"/posts/{i}", do="edit", body="hacked")
        k.ok(f"/posts/{i}", do="react", kind="useful")
        self.assertIn("Only you see this: Useful 1", a.get(f"/posts/{i}"))
        self.assertNotIn("Only you see this", k.get(f"/posts/{i}"), "no public count")
        a.ok(f"/posts/{i}", do="edit", body="Changed words")
        self.assertIn("Secret for friends", k.get(f"/posts/{i}"), "earlier words stay readable")
        self.assertNotIn("<script>alert", k.c.get(f"/posts/{int(a.ok('/posts', kind='update', disclose='none', door='members', body='<script>alert(1)</script>').location.split('/')[-1])}").get_data(as_text=True))

    def test_feed_is_in_order_of_time_and_links_of_new_accounts_are_text(self):
        times = re.findall(r'href="/posts/\d+">(\d{4}-\d\d-\d\d \d\d:\d\d)<', self.who("aline").get("/home?view=all"))
        self.assertGreater(len(times), 5)
        p = self.join("link1")
        i = p.ok("/posts", kind="update", disclose="none", door="public", body="See", link="https://example.org/a").location
        self.assertIn("shown as text", self.who("aline").get(i))
        self.assertNotIn('href="https://example.org/a"', self.who("aline").get(i))

    def test_poll_and_closed_group(self):
        poll = self.val("SELECT id FROM posts WHERE kind='poll'")
        self.who("eric").ok(f"/posts/{poll}", do="vote", n=1)
        self.who("eric").refused(f"/posts/{poll}", do="vote", n=0)
        self.who("eric").refused(f"/posts/{poll}", do="vote", n=99)
        c = self.val("SELECT id FROM circles WHERE door='ask'")
        i = int(self.val("SELECT id FROM posts WHERE circle_id IS NOT NULL"))
        self.who("samuel").get(f"/posts/{i}", 404)
        self.who("solange").refused("/posts", kind="update", disclose="none", circle_id=c, body="I am not in yet")
        self.who("kevin").refused(f"/groups/{c}", do="in", id=self.uid("solange"))
        self.who("aline").ok(f"/groups/{c}", do="in", id=self.uid("solange"))
        self.who("solange").ok("/posts", kind="update", disclose="none", circle_id=c, body="Now I am in")
        self.who("aline").refused(f"/groups/{c}", do="leave")

    # ---------- opportunities ----------
    JOB = dict(kind="job", title="Baker", place="Kigali", remote="onsite", pay="RWF 150,000 each month", duties="Bake bread", stages="One talk", answer_days=10, closes_on=later(9), no_fee="1")

    def test_opportunity_rules(self):
        c, net = self.who("claudine"), self.val("SELECT id FROM orgs WHERE name LIKE 'Umurongo%'")
        self.who("diane").refused("/opportunities/write", org_id=net, **self.JOB)
        c.refused("/opportunities/write", org_id=net, **{**self.JOB, "pay": "Negotiable"})
        c.refused("/opportunities/write", org_id=net, **{k: v for k, v in self.JOB.items() if k != "no_fee"})
        url = c.ok("/opportunities/write", org_id=net, **self.JOB).location
        self.assertIn("Baker", Person(self.app).get(url))
        bad = c.ok("/opportunities/write", org_id=net, **{**self.JOB, "title": "Driver", "duties": "Drive. Pay a registration fee first."}).location
        Person(self.app).get(bad, 404)
        self.assertIn("asks for money", self.who("checker").get("/check-desk"))
        inv = c.ok("/opportunities/write", org_id=net, **{**self.JOB, "kind": "invest", "title": "Invest with us"}).location
        Person(self.app).get(inv, 404)
        a = self.who("aline")
        self.change("INSERT INTO job_alerts (user_id,words,kind) VALUES (?,'driver','')", self.uid("aline"))
        j = int(bad.split("/")[-1])
        self.who("checker").ok("/check-desk", kind="job", id=j, do="yes", words="Corrected by phone")
        self.assertIn("New: Driver", a.get("/alerts"))

    def test_applications_are_private_and_answered(self):
        import io
        j = self.val("SELECT id FROM jobs WHERE title LIKE 'Intern, fibre%'")
        a = self.who("aline")
        a.ok(f"/opportunities/{j}", do="apply", letter="My sensor ran 124 days", file=(io.BytesIO(b"%PDF-1.4 cv"), "cv.pdf"))
        a.refused(f"/opportunities/{j}", do="apply", letter="Again")
        self.who("claudine").refused(f"/opportunities/{j}", do="apply", letter="Me")
        f = self.val("SELECT id FROM files WHERE context='apply'")
        self.who("claudine").get(f"/files/{f}")
        self.who("kevin").get(f"/files/{f}", 404)
        Person(self.app).get(f"/files/{f}", 404)
        self.who("kevin").get(f"/opportunities/{j}/applications", 403)
        p = self.val("SELECT id FROM applies WHERE job_id=? AND user_id=?", j, self.uid("aline"))
        self.who("claudine").refused(f"/opportunities/{j}/applications", id=p, status="declined")
        self.who("claudine").ok(f"/opportunities/{j}/applications", id=p, status="declined", reason="We needed radio work")
        self.assertIn("We needed radio work", a.get("/applications"))

    # ---------- messages ----------
    def test_message_requests_and_warnings(self):
        s, j = self.who("samuel"), self.who("josiane")
        t = int(s.ok("/messages/to/josiane", body="I like your work").location.split("/")[-1])
        s.refused(f"/messages/{t}", body="Why no answer?")
        self.who("aline").get(f"/messages/{t}", 404)
        j.ok(f"/messages/{t}", body="Thank you")
        s.ok(f"/messages/{t}", body="Please send me your momo pin code")
        self.assertIn("Careful", j.get(f"/messages/{t}"))
        self.assertNotIn("Careful", s.get(f"/messages/{t}"))
        j.ok("/network/wall", do="block", id=self.uid("samuel"))
        s.refused(f"/messages/{t}", body="Hello?")
        j.ok("/network/wall", do="undo", id=self.uid("samuel"), kind="block")

    # ---------- trust ----------
    def report(self, who, kind, target, reason="spam", **more):
        self.who(who).ok(f"/report/{kind}/{target}", reason=reason, **more)
        return self.val("SELECT id FROM cases WHERE kind=? AND target=? ORDER BY id DESC LIMIT 1", kind, target)

    def test_ladder_notice_and_appeal(self):
        bad = self.join("rude1", "Rude Person")
        i = int(bad.ok("/posts", kind="update", disclose="none", door="public", body="You are all stupid").location.split("/")[-1])
        c = self.report("aline", "post", i, "harass", body="Rude")
        self.assertEqual(self.report("kevin", "post", i, "harass"), c, "two reports are one case")
        self.who("aline").refused(f"/report/post/{i}", reason="spam")
        self.assertNotIn("Aline", self.who("mod1").get("/trust/desk").split("<main")[1].split("<footer")[0].replace("Aline Uwera wants", ""), "the moderator does not read who reported")
        m = self.who("mod1")
        m.refused("/trust/desk", id=c, step=3, what="Insults", evidence="The post")
        m.refused("/trust/desk", id=c, step=4, what="Insults", evidence="The post", until=later(400))
        m.ok("/trust/desk", id=c, step=3, what="Insults against members", evidence="The words of the post", until=later(5))
        m.refused("/trust/desk", id=c, step=0, what="x", evidence="x")
        Person(self.app).get(f"/posts/{i}", 302)
        self.who("patrick").get(f"/posts/{i}", 404)
        bad.refused("/posts", kind="update", disclose="none", door="public", body="More")
        page = bad.get("/trust")
        for words in ("Insults against members", "The words of the post", "What you can still do", later(5)):
            self.assertIn(words, page)
        bad.ok("/trust", id=c, body="It was a quote from a play")
        bad.refused("/trust", id=c, body="Again")
        a = self.val("SELECT id FROM appeals WHERE case_id=?", c)
        self.change("UPDATE users SET staff='moderator senior' WHERE username='mod1'")
        m.refused("/trust/appeals", id=a, status="upheld", answer="I was right")
        self.change("UPDATE users SET staff='moderator' WHERE username='mod1'")
        self.who("senior").ok("/trust/appeals", id=a, status="reversed", answer="It was a quote")
        self.assertIn("You are all stupid", Person(self.app).get(f"/posts/{i}"))
        bad.ok("/posts", kind="update", disclose="none", door="public", body="Thank you")
        self.assertIn("The decision was wrong", bad.get("/trust"))

    def test_closing_needs_two_people_and_leaves_a_door(self):
        bad = self.join("scam1", "Scam Person", contact="scam@example.org")
        c = self.report("aline", "person", self.uid("scam1"), "scam")
        self.who("mod1").ok("/trust/desk", id=c, step=5, what="Sold fake jobs", evidence="Three receipts")
        self.assertEqual(self.val("SELECT state FROM users WHERE username='scam1'"), "restricted")
        self.who("mod1").refused("/trust/second", id=c, do="yes")
        self.who("senior").ok("/trust/second", id=c, do="yes")
        self.assertEqual(self.val("SELECT state FROM users WHERE username='scam1'"), "closed")
        self.who("aline").get("/p/scam1", 404)
        self.assertEqual(bad.c.get("/home").location, "/trust")
        self.assertIn("Sold fake jobs", bad.get("/trust"))
        bad.ok("/trust", id=c, body="Please read again")
        self.who("senior").refused("/trust/appeals", id=self.val("SELECT id FROM appeals WHERE case_id=?", c), status="upheld", answer="x")
        Person(self.app).ok("/recover/key", username="scam1", words=bad.words, new="one more good one")
        self.assertEqual(self.val("SELECT state FROM users WHERE username='scam1'"), "closed", "a recovery does not undo a decision")
        again = Person(self.app)
        again.post("/login", username="scam1", password="one more good one")
        self.assertIn("scam@example.org", again.post("/my-data", do="take").get_data(as_text=True))
        again.ok("/my-data", old="one more good one", sure="1")

    def test_nobody_judges_himself_and_pauses_end(self):
        self.who("mod2").ok("/posts", kind="update", disclose="none", door="public", body="Moderator post")
        i = self.val("SELECT id FROM posts WHERE body='Moderator post'")
        c = self.report("aline", "post", i)
        self.who("mod2").refused("/trust/desk", id=c, step=0, what="Fine", evidence="Fine")
        self.assertNotIn("Moderator post", self.who("mod2").get("/trust/desk"))
        p = self.join("pause1")
        self.change("UPDATE users SET state='restricted', state_until='2099-01-01 00:00' WHERE username='pause1'")
        p.refused("/network/follow", kind="person", id=self.uid("eric"))
        self.change("UPDATE users SET state_until='2026-01-01 00:00' WHERE username='pause1'")
        p.ok("/network/follow", kind="person", id=self.uid("eric"))

    def test_only_a_person_inside_can_report_a_conversation(self):
        t = self.val("SELECT id FROM talks WHERE a_id=? AND b_id=?", self.uid("aline"), self.uid("eric"))
        self.who("kevin").get(f"/report/talk/{t}", 404)
        self.who("mod1").get(f"/messages/{t}", 404)

    # ---------- courses, services, events ----------
    def test_certificate_and_review(self):
        k, c = self.who("kevin"), self.val("SELECT id FROM courses")
        db = Database(self.url)
        for x in db.all("SELECT id,correct FROM lessons WHERE course_id=? ORDER BY id", c):
            k.refused(f"/lessons/{x['id']}", answer=9)
            k.ok(f"/lessons/{x['id']}", answer=x["correct"])
        db.close()
        code = self.val("SELECT code FROM certificates WHERE user_id=?", self.uid("kevin"))
        self.assertIn("Kevin Ishimwe", Person(self.app).get(f"/certificate/{code}"))
        self.assertIn("Finished the course", k.get("/p/kevin"))
        s = self.val("SELECT id FROM services WHERE user_id=?", self.uid("josiane"))
        url, e, j = f"/services/{s}", self.who("esther"), self.who("josiane")
        e.ok(url, do="ask", body="Books for 12 cows")
        o = self.val("SELECT id FROM orders WHERE service_id=?", s)
        e.refused(url, do="done", id=o, again="yes", body="Great")
        e.refused(url, do="accept", id=o)
        j.ok(url, do="accept", id=o)
        j.ok(url, do="finish", id=o)
        j.refused(url, do="done", id=o, again="yes", body="I am great")
        e.ok(url, do="done", id=o, again="no", body="Late by a month")
        self.assertIn("Late by a month", self.who("aline").get(url))
        self.assertIn("0 of 1 clients", self.who("aline").get("/services"))

    def test_event_room_is_for_people_who_come(self):
        o = self.who("olivier")
        e = o.ok("/events", title="Night code", about="Code", starts_at=later(2) + "T18:00", ends_at=later(2) + "T19:00", online="1", door="public").location
        self.assertNotIn("meet.jit.si", Person(self.app).get(e))
        a = self.who("aline")
        self.assertNotIn("meet.jit.si", a.get(e))
        a.ok(e)
        self.assertIn("meet.jit.si", a.get(e))
        self.assertIn("BEGIN:VEVENT", a.get(e + ".ics"))

    # ---------- the house ----------
    def test_csrf_language_files(self):
        self.assertEqual(self.who("eric").c.post("/my-data", data={"do": "take"}).mimetype, "text/html")
        p = Person(self.app)
        p.ok("/view", lang="rw", theme="night")
        self.assertIn("Iyandikishe", p.get("/"))
        for url in ("/sw.js", "/static/offline.html", "/static/manifest.json", "/static/img/icon-512.png"):
            self.assertEqual(p.c.get(url).status_code, 200)
        for _ in range(7):
            page = p.post("/login", username="nobody", password="x").get_data(as_text=True)
        self.assertIn("Wagerageje kenshi", page)
        self.assertNotIn("evil", p.c.get("/login").headers.get("Location", ""))

    def test_log_team_backup_and_erasing_the_demo(self):
        import tools
        a = self.who("admin")
        self.assertIn("The log is whole", a.get("/activity"))
        self.assertIn("one administrator", a.refused("/team", do="remove", username="admin"))
        folder = tempfile.mkdtemp()
        source, target = Database(self.url), Database(f"sqlite:///{folder}/new.db")
        try:
            n = tools.backup(source, f"{folder}/b.gz")
            source.rollback()
            self.assertEqual(tools.restore(target, f"{folder}/b.gz"), n)
            target.commit()
        finally:
            source.close()
            target.close()
        set_ = dict(TESTING=True, DATABASE_URL=f"sqlite:///{folder}/new.db", SECRET_KEY="test", ADMIN_PASSWORD=PW, DEMO_DATA=True, DEMO_PASSWORD=PW)
        app = create_app(**set_)
        p = Person(app, "admin")
        self.assertIn("Demo with invented people", p.get("/home"))
        p.refused("/team", do="erase", word="yes")
        p.ok("/team", do="erase", word="ERASE")
        create_app(**set_)
        db = Database(f"sqlite:///{folder}/new.db")
        self.assertEqual([db.val(f"SELECT COUNT(*) FROM {t}") for t in ("users", "posts", "jobs", "cases", "messages")], [1, 0, 0, 0, 0])
        db.close()
        self.assertNotIn("Demo with invented people", p.get("/home"))


if __name__ == "__main__":
    unittest.main()
