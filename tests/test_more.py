"""Media posts, outside links, reposts, documents, suggestions, ratings, saving, adverts, payments, backup."""
import gzip
import io
import json
import unittest
import zipfile

from ingazi.db import Database
import test_from_hafi as base
from test_from_hafi import flashes, picture, post
from ingazi import twostep
import from_hafi

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2000
MP3 = b"ID3" + b"\x00" * 500


class MoreTest(base.HafiTest):
    test_move = test_dry_run_and_wrong_key_change_nothing = test_new_person_check_and_market = test_sms_reset = None

    def setUp(self):
        super().setUp()
        from_hafi.main(self.hafi, apply=True)
        self.app.config["REQUIRE_ID"] = False
        self.jean, self.alice, self.anyone = self.login("jean.uwimana"), self.login("alice.mukamana"), self.app.test_client()

    def sql(self, sql, *p):
        db = Database(self.url)
        db.run(sql, *p)
        db.commit()
        db.close()

    def write(self, client, files=(), body="My work", door="members"):
        r = post(client, "/posts", kind="work", body=body, door=door, disclose="none", file=[(io.BytesIO(d), n) for n, d in files])
        said = flashes(client)
        self.assertIn("Published.", said, said)
        return int(r.location.rsplit("/", 1)[-1])

    def test_media_links_and_reposts(self):
        self.other = self.login("jean.uwimana.2")
        pid = self.write(self.jean, [("a.mp4", MP4)], body="")
        fid = self.val("SELECT id FROM files WHERE context='post'")
        self.assertEqual(self.anyone.get(f"/files/{fid}").status_code, 404)
        part = self.jean.get(f"/files/{fid}", headers={"Range": "bytes=0-9"})
        self.assertEqual((part.status_code, len(part.data)), (206, 10))
        self.assertIn("<video", self.jean.get(f"/posts/{pid}").get_data(as_text=True))
        self.write(self.jean, [("a.mp3", MP3)])
        two = self.write(self.jean, [("1.jpg", picture("red")), ("2.jpg", picture("blue"))])
        self.assertEqual(self.val("SELECT COUNT(*) FROM files WHERE context_id=? AND context='post'", two), 2)
        before = self.val("SELECT COUNT(*) FROM posts")
        post(self.jean, "/posts", kind="work", body="x", door="members", disclose="none", file=[(io.BytesIO(b"<html>"), "bad.mp4")])
        self.assertIn("not a real", " ".join(flashes(self.jean)))
        self.assertEqual(self.val("SELECT COUNT(*) FROM posts"), before)
        # only the author makes the outside link; it opens that post and its files, then stops
        post(self.other, f"/posts/{pid}/link")
        self.assertEqual(self.val("SELECT COUNT(*) FROM shares"), 0)
        post(self.jean, f"/posts/{pid}/link")
        token = self.val("SELECT token FROM shares")
        self.assertIn("<video", self.anyone.get(f"/s/{token}").get_data(as_text=True))
        self.assertEqual(self.anyone.get(f"/files/{fid}?t={token}").status_code, 200)
        other = self.val("SELECT id FROM files WHERE context_id=? AND context='post'", two)
        self.assertEqual(self.anyone.get(f"/files/{other}?t={token}").status_code, 404)
        post(self.jean, f"/posts/{pid}/link", do="stop")
        self.assertEqual(self.anyone.get(f"/s/{token}").status_code, 404)
        self.assertEqual(self.anyone.get(f"/files/{fid}?t={token}").status_code, 404)
        post(self.other, f"/posts/{pid}/repost")
        self.assertEqual(self.val("SELECT door FROM posts WHERE again_id=?", pid), "members")
        self.assertEqual(self.other.get("/home").status_code, 200)
        post(self.other, f"/posts/{pid}/repost")
        self.assertEqual(self.val("SELECT COUNT(*) FROM posts WHERE again_id=? AND hidden=0", pid), 0)

    def test_documents(self):
        post(self.jean, "/documents", do="upload", kind="degree", title="My degree", file=(io.BytesIO(b"%PDF-1.4 x"), "d.pdf"))
        self.assertEqual(self.val("SELECT COUNT(*) FROM docs"), 1, flashes(self.jean))
        fid = self.val("SELECT id FROM files WHERE context='doc'")
        self.assertEqual(self.alice.get(f"/files/{fid}").status_code, 404)
        did = str(self.val("SELECT id FROM docs"))
        post(self.jean, "/documents", do="link", id=did)
        token = self.val("SELECT token FROM docs")
        self.assertEqual(self.anyone.get(f"/d/{token}").status_code, 200)
        self.assertIn(token, self.jean.get("/documents").get_data(as_text=True))
        post(self.jean, "/documents", do="unlink", id=did)
        self.assertEqual(self.anyone.get(f"/d/{token}").status_code, 404)
        form = self.jean.get("/documents/make").get_data(as_text=True)
        self.assertIn("Electrician", form)
        self.assertNotIn("Anthropic", form)
        r = post(self.jean, "/documents/make", kind="cv", names="Jean Uwimana", education="Electronics, UR", skills="solar\nwiring")
        self.assertIn("## Education", r.get_data(as_text=True))
        content = "# Jean Uwimana\n\n## Skills\n- solar <b> & wiring"
        pdf = post(self.jean, "/documents/download", content=content, kind="cv", format="pdf")
        self.assertEqual(pdf.data[:4], b"%PDF")
        word = post(self.jean, "/documents/download", content=content, kind="cv", format="docx")
        self.assertIn(b"solar &lt;b&gt;", zipfile.ZipFile(io.BytesIO(word.data)).read("word/document.xml"))
        post(self.jean, "/documents/download", content=content, kind="cv", format="save_docx")
        self.assertEqual(self.val("SELECT COUNT(*) FROM docs"), 2)

    def test_suggestions_ratings_saves_places(self):
        page = self.jean.get("/for-you").get_data(as_text=True)
        self.assertIn("What to do next", page)
        post(self.jean, "/for-you")
        self.assertIn("Suggestions are off", self.jean.get("/for-you").get_data(as_text=True))
        sid = self.val("SELECT id FROM services")
        self.assertIn("Electrician", self.anyone.get("/services").get_data(as_text=True))
        self.assertEqual(self.anyone.get(f"/services/{sid}").status_code, 200)
        self.assertIn("Electrician", self.anyone.get("/services?province=Southern+Province").get_data(as_text=True))
        self.assertNotIn("Electrician in Huye", self.anyone.get("/services?district=Gasabo").get_data(as_text=True))
        self.assertIn("Huye Farm", self.anyone.get("/organisations?district=Huye").get_data(as_text=True))
        self.assertIn("Fresh maize", self.anyone.get("/market?province=Southern+Province").get_data(as_text=True))
        self.assertEqual(self.val("SELECT stars FROM ratings WHERE kind='service'"), 5)  # moved from Hafi
        post(self.alice, f"/rate/service/{sid}", stars="1", body="blocked")
        self.assertEqual(self.val("SELECT COUNT(*) FROM ratings"), 1)  # blocked people cannot rate
        self.sql("DELETE FROM blocks")
        post(self.alice, f"/rate/service/{sid}", stars="4", body="Careful work")
        self.assertIn("4.5 of 5", self.alice.get(f"/services/{sid}").get_data(as_text=True))
        post(self.jean, f"/rate/service/{sid}", stars="5", body="me")
        self.assertIn("yourself", " ".join(flashes(self.jean)))
        oid = self.val("SELECT id FROM orgs")
        for kind, target in (("service", sid), ("org", oid), ("product", 1)):
            post(self.jean, f"/save/{kind}/{target}")
        saved = self.jean.get("/saved").get_data(as_text=True)
        for name in ("Electrician in Huye", "Huye Farm", "Fresh maize"):
            self.assertIn(name, saved)

    def test_adverts_payments_backup(self):
        self.assertEqual(self.jean.get("/premium").status_code, 404)
        self.app.config["PAYMENTS"] = "test"
        post(self.alice, "/premium", what="product:1", days="7", phone="0781000002")
        self.assertEqual(self.val("SELECT featured_until FROM products"), "", "not before the check")
        pid = str(self.val("SELECT id FROM payments"))
        post(self.jean, "/premium", do="check", id=pid)
        self.assertEqual(self.val("SELECT status FROM payments"), "pending")
        post(self.alice, "/premium", do="check", id=pid)
        post(self.alice, "/premium", do="check", id=pid)
        first = self.val("SELECT featured_until FROM products")
        self.assertTrue(first)
        self.assertIn("Featured (paid)", self.anyone.get("/market").get_data(as_text=True))
        self.sql("UPDATE users SET must_change=0, totp=? WHERE username='admin'", twostep.new_key())
        admin = self.app.test_client()
        with admin.session_transaction() as s:
            s["csrf"] = "t"
        key = self.val("SELECT totp FROM users WHERE username='admin'")
        import time
        post(admin, "/login", username="admin", password="demo-test-password")
        import hmac, base64, struct, hashlib
        def totp(step):
            h = hmac.new(base64.b32decode(key), struct.pack(">Q", step), hashlib.sha1).digest()
            o = h[-1] & 15
            return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 1000000:06d}"
        step = int(time.time()) // 30
        post(admin, "/login/code", code=totp(step - 1))
        post(admin, "/adverts", title="Solar fair", body="In Huye", link="https://example.rw", ends_on="2027-12-31")
        self.assertIn("Solar fair", self.anyone.get("/").get_data(as_text=True))
        r = post(admin, "/team/backup", old="demo-test-password", code=totp(step))
        data = json.loads(gzip.decompress(r.data))["tables"]
        self.assertEqual(len(data["users"]), 4)
        self.assertEqual(self.jean.get("/team/backup").status_code, 403)
        # erasing an account removes its documents, links and ratings
        post(self.jean, "/documents", do="upload", kind="cv", title="CV", file=(io.BytesIO(b"%PDF-1.4"), "c.pdf"))
        post(self.jean, "/my-data", do="erase", sure="1", old="oldpassword1")
        self.assertEqual(self.val("SELECT COUNT(*) FROM docs"), 0)


if __name__ == "__main__":
    unittest.main()
