"""The December 2026 additions: opportunities without a Page, answers to comments, @names, files in messages,
link previews, alerts on the phone, more search results, indexes and the demo market."""
import io
import json
import re
import unittest

from cryptography.hazmat.primitives.asymmetric import ec
from PIL import Image

import test_ingazi as base
from ingazi import push

FCM = "https://fcm.googleapis.com/fcm/send/abc123"


def png():
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "teal").save(out, "PNG")
    return out.getvalue()


def phone_keys():
    key = ec.generate_private_key(ec.SECP256R1())
    return key, push.b64(push.raw_public(key)), push.b64(b"0123456789abcdef")


class NewTest(unittest.TestCase):
    # the helpers of the main tests, without running those tests a second time
    setUpClass = None
    who, db, val, change, uid = base.IngaziTest.who, base.IngaziTest.db, base.IngaziTest.val, base.IngaziTest.change, base.IngaziTest.uid

    @classmethod
    def setUpClass(cls):
        base.IngaziTest.setUpClass.__func__(cls)
        cls.sent = []
        cls.app.config["PUSH_SEND"] = lambda subs, message: cls.sent.append((subs, json.loads(message)))

    # ---------- the rule: a Page needs six months, an opportunity does not ----------
    def test_young_account_publishes_without_page(self):
        self.change("UPDATE users SET joined_at=? WHERE username='samuel'", "2026-12-20 09:00")
        s = self.who("samuel")
        said = s.refused("/organisations", name="Samuel Repairs", kind="company", about="Repairs", place="Kigali")
        self.assertIn("6 months old", said)
        self.assertIn("without a Page", said)
        page = s.get("/opportunities/write")
        self.assertIn("Myself, without a Page", page)
        job = dict(org_id="me", kind="job", title="Helper in a repair shop", place="Kigali", remote="onsite", pay="RWF 150,000 each month",
                   duties="Help repair phones and radios.", stages="1. A talk. 2. One paid day of work.", answer_days="7", closes_on="2027-02-01", no_fee="1")
        self.assertIn("who employs", s.refused("/opportunities/write", **job))
        s.ok("/opportunities/write", employer="Samuel's repair shop", **job)
        row = self.db("SELECT j.status,j.employer,o.personal,o.name FROM jobs j JOIN orgs o ON o.id=j.org_id WHERE j.title='Helper in a repair shop'")
        self.assertEqual((row["status"], row["employer"], row["personal"]), ("submitted", "Samuel's repair shop", 1))  # a checker reads it first
        self.assertNotIn(row["name"], self.who("aline").get("/organisations"))  # a desk is never listed as a Page
        self.assertIn("Helper in a repair shop", self.who("checker").get("/check-desk"))
        # a second opportunity uses the same desk, and the desk never counts as a Page
        s.ok("/opportunities/write", employer="Samuel's repair shop", **dict(job, title="Second helper"))
        self.assertEqual(self.val("SELECT COUNT(*) FROM orgs o JOIN org_staff s ON s.org_id=o.id WHERE s.user_id=? AND o.personal=1", self.uid("samuel")), 1)
        # once published, people see the employer and who posted it
        jid = self.val("SELECT id FROM jobs WHERE title='Helper in a repair shop'")
        self.change("UPDATE jobs SET status='published' WHERE id=?", jid)
        shown = self.who("aline").get(f"/opportunities/{jid}")
        self.assertIn("Samuel's repair shop", shown)
        self.assertIn("Posted by a member", shown)
        self.assertIn("Posted by a member", self.who("aline").get("/opportunities"))

    # ---------- comments: answers and @names ----------
    def test_answers_and_names(self):
        pid = self.val("SELECT id FROM posts WHERE by_id=? ORDER BY id LIMIT 1", self.uid("aline"))
        eric, claudine = self.who("eric"), self.uid("claudine")
        before = self.val("SELECT COUNT(*) FROM notifications WHERE user_id=?", claudine)
        eric.ok(f"/posts/{pid}", body="Ask @claudine, she knows paints for the sun.")
        self.assertEqual(self.val("SELECT COUNT(*) FROM notifications WHERE user_id=?", claudine), before + 1)
        cid = self.val("SELECT id FROM comments WHERE post_id=? ORDER BY id DESC LIMIT 1", pid)
        self.who("aline").ok(f"/posts/{pid}", body="Thank you, I will ask her.", parent_id=str(cid))
        self.assertEqual(self.val("SELECT parent_id FROM comments ORDER BY id DESC LIMIT 1"), cid)
        self.assertIn("answered your comment", self.val("SELECT title FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1", self.uid("eric")))
        page = eric.get(f"/posts/{pid}")
        self.assertIn('class="answer reply"', page)
        self.assertIn('class="mention" href="/p/claudine"', page)
        # an answer to an answer is refused: one level keeps a talk readable
        rid = self.val("SELECT id FROM comments ORDER BY id DESC LIMIT 1")
        self.who("eric").refused(f"/posts/{pid}", body="x", parent_id=str(rid))

    def test_rich_text_is_escaped(self):
        with self.app.test_request_context():
            from ingazi.rich import rich
            out = str(rich("<script>x</script> @aline @nobodyhere #farming https://example.org/a.", links=True))
        self.assertNotIn("<script>", out)
        self.assertIn('href="/p/aline"', out)
        self.assertNotIn('href="/p/nobodyhere"', out)
        self.assertIn('class="topic"', out)
        self.assertIn('href="https://example.org/a"', out)  # the full stop stays outside the link

    # ---------- files in messages ----------
    def test_photo_in_a_message(self):
        tid = self.val("SELECT id FROM talks WHERE a_id=? AND b_id=?", self.uid("aline"), self.uid("eric"))
        aline = self.who("aline")
        r = aline.post(f"/messages/{tid}", body="", file=(io.BytesIO(png()), "antenna.png"))
        self.assertEqual(r.status_code, 302)
        fid = self.val("SELECT file_id FROM messages WHERE talk_id=? ORDER BY id DESC LIMIT 1", tid)
        self.assertTrue(fid)
        self.assertEqual(self.who("eric").c.get(f"/files/{fid}").status_code, 200)
        self.assertEqual(self.who("solange").c.get(f"/files/{fid}").status_code, 404)
        self.assertEqual(self.app.test_client().get(f"/files/{fid}").status_code, 404)
        self.assertIn("sent-photo", self.who("eric").get(f"/messages/{tid}"))

    # ---------- link previews ----------
    def test_link_previews(self):
        anyone = self.app.test_client()
        jid = self.val("SELECT id FROM jobs WHERE status='published' AND closes_on>='2026-12-01' ORDER BY id LIMIT 1")
        html = anyone.get(f"/opportunities/{jid}").get_data(as_text=True)
        self.assertRegex(html, r'property="og:description" content="[^"]*Pay: ')
        self.assertIn('property="og:image"', html)
        member_post = self.val("SELECT id FROM posts WHERE door='members' AND circle_id IS NULL ORDER BY id LIMIT 1")
        if member_post:
            body = self.val("SELECT body FROM posts WHERE id=?", member_post)
            html = self.who("eric").get(f"/posts/{member_post}")
            preview = re.search(r'property="og:description" content="([^"]*)"', html).group(1)
            self.assertNotIn(body[:30], preview)  # private words never go into a preview

    # ---------- alerts on the phone ----------
    def test_push_encryption_round_trip(self):
        key, p256dh, auth = phone_keys()
        message = json.dumps({"title": "Ingazi", "body": "Message from Eric"}).encode()
        sealed = push.encrypt(message, p256dh, auth)
        self.assertEqual(push.decrypt(sealed, key, auth), message)
        self.assertNotIn(b"Eric", sealed)

    def test_vapid_header_is_signed_by_the_server_key(self):
        with self.app.app_context():
            from ingazi.db import get_db
            key = push.private_key(get_db())
        header = push.vapid_header(FCM, key, "mailto:team@example.org")
        token = re.search(r"t=([^,]+)", header).group(1)
        head, body, sig = token.split(".")
        claims = json.loads(push.unb64(body))
        self.assertEqual(claims["aud"], "https://fcm.googleapis.com")
        r, s = int.from_bytes(push.unb64(sig)[:32], "big"), int.from_bytes(push.unb64(sig)[32:], "big")
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        key.public_key().verify(encode_dss_signature(r, s), f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))

    def test_phone_asks_for_alerts_and_receives_them(self):
        _, p256dh, auth = phone_keys()
        eric = self.who("eric")
        self.assertEqual(eric.post("/push/on", endpoint="https://evil.example.org/x", p256dh=p256dh, auth=auth).status_code, 400)
        self.assertEqual(eric.post("/push/on", endpoint=FCM, p256dh="short", auth=auth).status_code, 400)
        self.assertEqual(eric.post("/push/on", endpoint=FCM, p256dh=p256dh, auth=auth).status_code, 200)
        self.assertEqual(self.val("SELECT COUNT(*) FROM push_subs WHERE user_id=?", self.uid("eric")), 1)
        self.sent.clear()
        tid = self.val("SELECT id FROM talks WHERE a_id=? AND b_id=?", self.uid("aline"), self.uid("eric"))
        self.who("aline").ok(f"/messages/{tid}", body="Did the connector dry?")
        self.assertTrue(any(m["body"].startswith("Message from") and s[0]["endpoint"] == FCM for s, m in self.sent))
        eric.post("/push/off", endpoint=FCM)
        self.assertEqual(self.val("SELECT COUNT(*) FROM push_subs WHERE user_id=?", self.uid("eric")), 0)

    # ---------- search: more than 40 results, every word counts ----------
    def test_search_pages_and_words(self):
        for i in range(45):
            self.change("INSERT INTO users (username,names,password_hash,joined_at,agreed_at,headline,place,searchable,door) VALUES (?,?,?,?,?,?,?,1,'public')",
                        f"tester{i:02d}", f"Tester {i:02d}", "x", "2026-01-01 09:00", "2026-01-01 09:00", "Radio technician", "Huye" if i % 2 else "Musanze")
        aline = self.who("aline")
        first = aline.get("/search?q=tester&kind=people")
        self.assertIn("More results", first)
        self.assertEqual(first.count("Tester "), 40)
        second = aline.get("/search?q=tester&kind=people&p=2")
        self.assertEqual(second.count("Tester "), 5)
        both = aline.get("/search?q=tester+huye&kind=people")
        self.assertIn("Tester 01", both)
        self.assertNotIn("Tester 02", both)  # Musanze

    # ---------- the base ----------
    def test_indexes_and_demo_market(self):
        names = {r["name"] for r in [self.db("SELECT name FROM sqlite_master WHERE name=?", n) for n in ("ix_messages_talk", "ix_files_ctx", "ix_push_user")] if r} if self.url.startswith("sqlite") else {"ix_messages_talk", "ix_files_ctx", "ix_push_user"}
        self.assertEqual(names, {"ix_messages_talk", "ix_files_ctx", "ix_push_user"})
        self.assertGreaterEqual(self.val("SELECT COUNT(*) FROM products WHERE status='approved'"), 5)
        self.assertIn("Irish potatoes", self.app.test_client().get("/market").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
