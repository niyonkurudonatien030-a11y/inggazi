"""Checks the features taken from Hafi Connect and the move of its data."""
import io
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from werkzeug.security import generate_password_hash

sys.path.insert(0, str(Path(__file__).parents[1]))
import from_hafi  # noqa: E402
from ingazi import create_app, identity  # noqa: E402
from ingazi.db import Database  # noqa: E402

OLD_SQL = (Path(__file__).parent / "hafi_schema.sql").read_text()


def picture(colour):
    out = io.BytesIO()
    Image.new("RGB", (400, 400), colour).save(out, "JPEG")
    return out.getvalue()


def post(client, url, **data):
    client.get("/login")
    with client.session_transaction() as s:
        if "csrf" not in s:
            s["csrf"] = "t"
        token = s["csrf"]
    return client.post(url, data={"csrf": token, **data}, content_type="multipart/form-data")


def flashes(client):
    with client.session_transaction() as s:
        return [m for _, m in s.pop("_flashes", [])]


class HafiTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.url = os.environ.get("HAFI_TEST_DATABASE_URL") or f"sqlite:///{folder}/new.db"
        if self.url.startswith("postgres"):  # an empty test database only: everything in it is removed
            import psycopg
            with psycopg.connect(self.url, autocommit=True) as c:
                c.execute("DROP SCHEMA IF EXISTS ingazi CASCADE")
        self.hafi = f"{folder}/hafi.db"
        self.app = create_app(TESTING=True, DATABASE_URL=self.url, SECRET_KEY="test", ADMIN_PASSWORD="demo-test-password", FILE_KEY="old-key", REQUIRE_ID=True, SMS_PROVIDER="off")
        os.environ.update(DATABASE_URL=self.url, FILE_KEY="old-key")
        self.make_old()

    def make_old(self):
        old = sqlite3.connect(self.hafi)
        old.executescript(OLD_SQL)
        pw = generate_password_hash("oldpassword1")
        with self.app.app_context():
            sealed = identity.seal_bytes(picture("red"))

        def add(table, **c):
            old.execute(f"INSERT INTO {table} ({','.join(c)}) VALUES ({','.join('?' * len(c))})", list(c.values()))

        for i, (role, name) in enumerate((("worker", "Jean Uwimana"), ("business", "Alice Mukamana"), ("customer", "Jean Uwimana"), ("admin", "Boss")), 1):
            add("users", id=i, role=role, full_name=name, phone=f"+25078100000{i}", email=f"u{i}@x.rw", password_hash=pw, district="Huye", consent_at="2026-09-01T10:00:00+00:00")
        add("providers", id=1, user_id=1, category="Electrician", skills="wiring", district="Huye", description="I wire houses well", contact_phone="+250781000001", status="approved")
        add("seekers", user_id=1, headline="Electrician", skills="wiring, solar, wiring", experience="2 years")
        add("businesses", id=1, user_id=2, name="Huye Farm", category="Farm", district="Huye", description="We grow", services="maize", contact_phone="+250781000002", status="approved", verified=1)
        add("jobs", id=1, business_id=1, title="Field helper", category="Farm", district="Huye", job_type="Internship", description="Help in the field", deadline="2027-01-30", status="approved")
        add("applications", job_id=1, user_id=1, message="I am ready", status="hired")
        add("bookings", provider_id=1, customer_id=3, details="Fix a socket", preferred_date="2026-12-01", status="completed", price=5000)
        add("enquiries", business_id=1, user_id=3, message="Do you sell maize?", reply="Yes")
        add("messages", sender_id=1, recipient_id=3, body="Hello")
        add("reviews", target_type="provider", target_id=1, user_id=3, rating=5, comment="Good")
        add("products", id=1, user_id=2, kind="agriculture", title="Fresh maize", description="Dry maize from Huye", price=500, unit="kg", district="Huye", photo=picture("yellow"), status="approved")
        add("photos", kind="business", target_id=1, data=picture("green"), status="approved")
        add("verifications", user_id=1, status="approved")
        add("documents", user_id=1, kind="id_card", mime="image/jpeg", data=sealed)
        add("phone_checks", user_id=1, verified=1)
        add("saved", user_id=1, kind="job", target_id=1)
        add("alerts", user_id=1, district="Huye")
        add("blocks", user_id=2, blocked_id=1)
        add("payments", user_id=2, reference="r1", kind="premium", target_id=2, days=30, amount=10000, currency="RWF", status="successful")
        old.commit()
        old.close()

    def val(self, sql, *p):
        db = Database(self.url)
        try:
            return db.val(sql, *p)
        finally:
            db.close()

    def login(self, username, password="oldpassword1"):
        c = self.app.test_client()
        r = post(c, "/login", username=username, password=password)
        self.assertEqual((r.status_code, r.location), (302, "/home"), username)
        return c

    def test_dry_run_and_wrong_key_change_nothing(self):
        from_hafi.main(self.hafi)
        self.assertEqual(self.val("SELECT COUNT(*) FROM users"), 1)
        os.environ["FILE_KEY"] = "wrong"
        with self.assertRaises(SystemExit):
            from_hafi.main(self.hafi, apply=True)
        self.assertEqual(self.val("SELECT COUNT(*) FROM users"), 1)

    def test_move(self):
        from_hafi.main(self.hafi, apply=True)
        with self.assertRaises(SystemExit):
            from_hafi.main(self.hafi, apply=True)
        self.assertEqual(self.val("SELECT COUNT(*) FROM users"), 4)
        for who in ("jean.uwimana", "0781000001", "+250 781 000 001", "u1@x.rw"):
            worker = self.login(who)
        client = self.login("jean.uwimana.2")
        boss = self.login("alice.mukamana")
        for c in (worker, client, boss):
            menu = c.get("/home").get_data(as_text=True)
            pages = set(re.findall(r'href="(/[^"#]*)"', menu))
            for page in pages | {"/market", "/market/1", "/services/1", "/organisations/1", "/opportunities/1", "/applications", "/verify", "/saved", "/my-data"}:
                if not page.startswith("/static"):
                    self.assertIn(c.get(page).status_code, (200, 302, 404 if page in ("/market/1", "/services/1") else 200), page)
        self.assertIn("Fresh maize", client.get("/market").get_data(as_text=True))
        photo = self.val("SELECT id FROM files WHERE context='product'")
        self.assertEqual(client.get(f"/files/{photo}").status_code, 200)
        export = post(worker, "/my-data", do="take").get_data(as_text=True)
        self.assertNotIn("password_hash", export)
        # the identity check still gates people who were never approved
        post(client, "/market", kind="product", title="Chair", about="A wooden chair", price="1000", district="Huye")
        self.assertIn("identity must be confirmed", " ".join(flashes(client)))
        self.assertEqual(self.val("SELECT COUNT(*) FROM products"), 1)
        # an administrator opens the moved document with the old key
        admin = self.app.test_client()
        db = Database(self.url)
        db.run("UPDATE users SET must_change=0 WHERE username='admin'")
        db.commit()
        db.close()
        post(admin, "/login", username="admin", password="demo-test-password")
        doc = self.val("SELECT id FROM id_documents")
        self.assertEqual(admin.get(f"/verify/document/{doc}").data[:3], b"\xff\xd8\xff")
        self.assertEqual(worker.get(f"/verify/document/{doc}").status_code, 403)
        # erasing removes the documents and the old logins
        post(worker, "/my-data", do="erase", sure="1", old="oldpassword1")
        for table in ("id_documents", "id_checks", "phone_codes"):
            self.assertEqual(self.val(f"SELECT COUNT(*) FROM {table}"), 0, table)
        self.assertEqual(self.val("SELECT COUNT(*) FROM old_logins"), 4)

    def test_new_person_check_and_market(self):
        c = self.app.test_client()
        post(c, "/join", names="New Person", username="newperson", password="three quiet drums", purpose="client", old_enough="1", rules="1")
        photos = {k: (io.BytesIO(picture(col)), f"{k}.jpg") for k, col in (("photo1", "red"), ("photo2", "blue"), ("id_card", "green"))}
        post(c, "/verify", agree="1", **photos)
        self.assertEqual(self.val("SELECT status FROM id_checks"), "waiting", flashes(c))
        db = Database(self.url)
        db.run("UPDATE users SET must_change=0")
        db.commit()
        db.close()
        admin = self.app.test_client()
        post(admin, "/login", username="admin", password="demo-test-password")
        uid = self.val("SELECT id FROM users WHERE username='newperson'")
        post(admin, "/verify/desk", do="approve", id=str(uid))
        post(c, "/market", kind="product", title="Chair", about="A wooden chair", price="1000", district="Huye", file=(io.BytesIO(picture("red")), "c.jpg"))
        self.assertEqual(self.val("SELECT status FROM products"), "waiting", flashes(c))
        self.assertEqual(self.app.test_client().get("/market/1").status_code, 404)
        post(admin, "/market/desk", do="approve", id="1")
        self.assertIn("Chair", self.app.test_client().get("/market").get_data(as_text=True))

    def test_sms_reset(self):
        from_hafi.main(self.hafi, apply=True)
        self.app.config["SMS_PROVIDER"] = "console"
        sent = []
        from ingazi import sms
        real, sms.send = sms.send, lambda phone, message: sent.append(message) or True
        try:
            c = self.app.test_client()
            post(c, "/recover/sms", do="send", phone="0781000001")
            code = re.search(r"\d{6}", sent[-1]).group()
            post(c, "/recover/sms", phone="0781000001", code=code, new="quiet green valley")
            self.login("0781000001", "quiet green valley")
        finally:
            sms.send = real


if __name__ == "__main__":
    unittest.main()
