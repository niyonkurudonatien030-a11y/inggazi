"""Real connections, calls, sleeping connections, Pages, collections and the new screens."""
import io
import json
import re
import unittest
import zipfile
from datetime import datetime, timedelta
from unittest import mock

import test_ingazi as base
from test_ingazi import NEW, PW, Person
from ingazi import human, phoneapp
from ingazi.bonds import sweep
from ingazi.db import Database
from ingazi.helpers import clock, months_after, months_ago, now



def said(n, start=0):
    """A message of n different, ordinary words."""
    a, b = "bcdfgklmnprst", "aeiou"
    return " ".join(f"{a[(i + start) % 13]}{b[i % 5]}{a[(i // 13) % 13]}{b[(i // 5 + start) % 5]}{a[(i // 65) % 13]}a" for i in range(n))


def base_day(n):
    return (datetime.now() + timedelta(days=n)).strftime("%Y-%m-%d")


class RealTest(base.IngaziTest):
    def pair(self, x, y):
        """Two new people with an open conversation in its first week."""
        p, q = self.join(x), self.join(y)
        t = int(p.ok(f"/messages/to/{y}", body="Good morning teacher").location.split("/")[-1])
        q.ok(f"/messages/{t}", do="accept")
        self.change("UPDATE pairs SET begin_at='2026-03-01 08:00', ends_at='2026-03-08 08:00' WHERE talk_id=?", t)
        self.change("UPDATE messages SET at='2026-03-01 08:00' WHERE talk_id=?", t)
        return p, q, t

    def write(self, person, t, day, body, hour="10:00"):
        person.ok(f"/messages/{t}", body=body)
        self.change("UPDATE messages SET at=? WHERE id=(SELECT MAX(id) FROM messages WHERE talk_id=?)", f"2026-03-{day:02d} {hour}", t)

    def week(self, t):
        return self.db("SELECT * FROM pairs WHERE talk_id=?", t)

    def call(self, t, by, to, day, seconds, by_voice=None, to_voice=None, **more):
        db = Database(self.url)
        db.insert("calls", talk_id=t, by_id=self.uid(by), to_id=self.uid(to), kind="audio", status="ended", at=f"2026-03-{day:02d} 12:00", rang=1, seconds=seconds, by_voice=seconds // 3 if by_voice is None else by_voice, to_voice=seconds // 3 if to_voice is None else to_voice, **more)
        db.commit()
        db.close()

    def linked(self, a, b):
        return self.val("SELECT status FROM links WHERE a_id=? AND b_id=? OR a_id=? AND b_id=?", self.uid(a), self.uid(b), self.uid(b), self.uid(a))

    # ---------- way 1: the code ----------
    def test_code_needs_both_and_works_once(self):
        h, s, x = self.join("host1"), self.join("scan1"), self.join("other1")
        m = h.ok("/meet/new", ).location
        mid, code = int(m.split("/")[-1]), self.val("SELECT code FROM meets ORDER BY id DESC LIMIT 1")
        page = h.get(m)
        self.assertIn('class="qr"', page)
        self.assertIn(f"{code[:4]} {code[4:]}", page)
        s.get(f"/meet/c/{code}")
        self.assertIsNone(self.val("SELECT guest_id FROM meets WHERE id=?", mid), "opening the page is not an approval")
        h.refused(m, do="yes")
        x.get(m, 404)
        s.ok(f"/meet/c/{code}", relation="met")
        self.assertIsNone(self.linked("host1", "scan1"), "one approval is not enough")
        x.refused(f"/meet/c/{code}", relation="met")
        s.refused(m, do="yes")
        h.ok(m, do="yes")
        self.assertEqual(self.linked("host1", "scan1"), "linked")
        h.refused(m, do="yes")
        self.assertIn("Met in person", h.get("/network"))
        x.ok("/meet/type", code="zzzz-zzzz")

    def test_code_ends_after_two_minutes(self):
        h, s = self.join("host2"), self.join("scan2")
        m = h.ok("/meet/new").location
        r = self.db("SELECT * FROM meets ORDER BY id DESC LIMIT 1")
        self.assertTrue(115 <= r["expires"] - clock() <= 120)
        self.change("UPDATE meets SET expires=? WHERE id=?", clock(), r["id"])
        s.refused(f"/meet/c/{r['code']}", relation="met")
        self.assertEqual(self.val("SELECT status FROM meets WHERE id=?", r["id"]), "expired")
        # the time also ends between the two approvals
        m = h.ok("/meet/new").location
        r = self.db("SELECT * FROM meets ORDER BY id DESC LIMIT 1")
        s.ok(f"/meet/c/{r['code']}", relation="met")
        self.change("UPDATE meets SET expires=? WHERE id=?", clock() - 1, r["id"])
        self.assertIn("two minutes", h.refused(m, do="yes"))
        self.assertIsNone(self.linked("host2", "scan2"))
        self.assertIn("two minutes are over", h.get(m))

    def test_guessing_codes_is_stopped(self):
        p = self.join("guess1")
        for n in range(10):
            p.post(f"/meet/c/AAAAAAA{n}", relation="met")
        with p.c.session_transaction() as s:
            s.pop("_flashes", None)
        self.assertIn("Too many wrong codes", p.refused("/meet/c/BBBBBBBB", relation="met"))

    def test_same_network(self):
        a, b, far = self.join("near1"), self.join("near2"), self.join("near3")
        a.ok("/meet/near"), b.ok("/meet/near"), far.ok("/meet/near")
        self.change("UPDATE near SET network='elsewhere' WHERE user_id=?", self.uid("near3"))
        page = a.get("/meet")
        self.assertIn(f'value="{self.uid("near2")}"', page)
        self.assertNotIn(f'value="{self.uid("near3")}"', page)
        a.refused("/meet/ask", user_id=self.uid("near3"), relation="met")
        m = a.ok("/meet/ask", user_id=self.uid("near2"), relation="met").location
        r = self.db("SELECT * FROM meets ORDER BY id DESC LIMIT 1")
        self.assertIn(r["number"], a.get(m))
        self.assertNotIn(f">{r['number']}<", b.get(m))
        a.refused(m, do="yes", number=r["number"])
        b.refused(m, do="yes", number="12")
        self.assertIsNone(self.linked("near1", "near2"))
        b.ok(m, do="yes", number=r["number"])
        self.assertEqual(self.linked("near1", "near2"), "linked")
        # three wrong numbers end it
        a.ok("/meet/near"), self.change("UPDATE near SET network=(SELECT network FROM near WHERE user_id=?), seen=? WHERE user_id=?", self.uid("near1"), clock(), self.uid("near3"))
        m = a.ok("/meet/ask", user_id=self.uid("near3"), relation="met").location
        for _ in range(3):
            far.refused(m, do="yes", number="1")
        far.refused(m, do="yes", number=self.val("SELECT number FROM meets ORDER BY id DESC LIMIT 1"))
        self.assertIsNone(self.linked("near1", "near3"))

    def test_blocked_people_cannot_meet(self):
        a, b = self.join("wall1"), self.join("wall2")
        a.ok("/network/wall", do="block", id=self.uid("wall2"))
        a.ok("/meet/new")
        b.refused(f"/meet/c/{self.val('SELECT code FROM meets ORDER BY id DESC LIMIT 1')}", relation="met")

    # ---------- way 2: the first week ----------
    def test_a_week_of_writing(self):
        p, q, t = self.pair("wk1", "wk2")
        for d in (1, 2):
            self.write(p, t, d, said(130, d)), self.write(q, t, d, said(130, d + 5), "11:00")
        q.get(f"/messages/{t}")
        w = self.week(t)
        self.assertEqual((w["days"], w["proved_at"]), (2, ""), "two days are not enough, even with 500 words")
        self.assertGreaterEqual(w["words_a"] + w["words_b"], 500)
        p.refused("/network/connect", do="ask", user_id=self.uid("wk2"), relation="met")
        self.write(p, t, 3, "See you next week")
        p.get(f"/messages/{t}")
        self.assertEqual(self.week(t)["days"], 2, "a day counts when both write")
        self.write(q, t, 3, "Yes my friend", "15:00")
        self.assertIn("You can connect now", p.get(f"/messages/{t}"))
        self.assertEqual(self.week(t)["proved_by"], "text")
        p.ok("/network/connect", do="ask", user_id=self.uid("wk2"), relation="met")
        self.assertEqual(self.linked("wk1", "wk2"), "asked")
        x = self.val("SELECT id FROM links WHERE a_id=? AND b_id=?", self.uid("wk1"), self.uid("wk2"))
        q.ok("/network/connect", do="accept", id=x)
        self.assertEqual(self.linked("wk1", "wk2"), "linked")
        # after an end, everything must be proved again
        q.ok("/network/connect", do="drop", id=x)
        p.refused("/network/connect", do="ask", user_id=self.uid("wk2"), relation="met")

    def test_both_must_contribute_and_time_counts(self):
        p, q, t = self.pair("wk3", "wk4")
        for d in (1, 2, 3):
            self.write(p, t, d, said(200, d)), self.write(q, t, d, "Yes, thank you", "11:00")
            self.write(q, t, 1, "outside", "09:00")
        p.get(f"/messages/{t}")
        w = self.week(t)
        self.assertEqual((w["days"], w["proved_at"]), (3, ""), "one person cannot write it all")
        self.write(q, t, 9, said(150, 9))
        p.get(f"/messages/{t}")
        self.assertEqual(self.week(t)["proved_at"], "", "words after the seven days do not count")
        self.assertIn("seven days are over", p.get(f"/messages/{t}"))
        p.ok(f"/messages/{t}", do="week")
        w = self.week(t)
        self.assertEqual((w["days"], w["words_a"]), (0, 0))
        self.assertGreater(w["ends_at"], now())

    def test_times_must_be_apart(self):
        p, q, t = self.pair("wk5", "wk6")
        # three days, but around one midnight and one other time: only two different times
        self.write(p, t, 1, said(200, 1), "23:40"), self.write(q, t, 1, said(200, 7), "23:50")
        self.write(p, t, 2, said(60, 2), "00:05"), self.write(q, t, 2, said(60, 8), "00:10")
        self.write(p, t, 4, said(60, 3), "10:00"), self.write(q, t, 4, said(60, 9), "10:05")
        self.change("UPDATE messages SET at='2026-03-01 23:35' WHERE talk_id=? AND body='Good morning teacher'", t)
        p.get(f"/messages/{t}")
        w = self.week(t)
        self.assertEqual((w["days"], w["times"], w["proved_at"]), (3, 2, ""))

    def test_ai_text_is_flagged_and_not_counted(self):
        p, q, t = self.pair("ai1", "ai2")
        r = p.post(f"/messages/{t}", body="Certainly! Here is a friendly message for your new connection. " + said(150))
        with p.c.session_transaction() as s:
            flash = " ".join(m for _, m in s.get("_flashes", []))
        self.assertEqual(r.status_code, 302)
        self.assertIn("looks written by an AI", flash)
        m = self.db("SELECT * FROM messages WHERE talk_id=? ORDER BY id DESC LIMIT 1", t)
        self.assertEqual(m["words"], 0)
        self.assertTrue(m["ai"])
        self.change("UPDATE messages SET at='2026-03-02 10:00' WHERE id=?", m["id"])
        self.assertIn("Not counted", q.get(f"/messages/{t}"))
        w = self.week(t)
        self.assertEqual((w["strikes_a"], w["words_a"]), (1, 3), "only the first greeting counts")
        self.assertIn("not counted", p.get(f"/messages/{t}"))

    def test_words_and_signs(self):
        self.assertEqual(human.count("Muraho, amakuru yawe? Ni meza cyane."), 6)
        self.assertEqual(human.count("yes yes yes yes yes yes"), 1)
        self.assertEqual(human.count("water bread " * 100), 2)
        self.assertEqual(human.count("sdfghjkl qwrtpsdf 12345 https://example.org/a-b"), 0)
        for text in ("As an AI language model, I cannot meet you.", "Dear [Your Name], thank you", "I hope this message finds you well. Moreover, it's important to note that we should delve into this.",
                     "**Plan**\nFurthermore, let us foster seamless work"):
            self.assertTrue(human.signs(text), text)
        for text in ("I hope you are well. When can we meet at the workshop?", "Muraho neza, ndashaka kukubaza ku mushinga wawe w'amazi.", "I like AI and I study electronics at Huye — see you tomorrow.", "Moreover the pump is broken.", said(300)):
            self.assertFalse(human.signs(text), text)
        self.assertFalse(human.signs(said(60), pasted=9999), "pasting alone is not a sign")

    def test_a_repeated_message_counts_once(self):
        p, q, t = self.pair("rep1", "rep2")
        for _ in range(3):
            self.write(p, t, 1, said(50))
        p.get(f"/messages/{t}")
        self.assertEqual(self.week(t)["words_a"], 53)

    def test_a_week_of_calls(self):
        p, q, t = self.pair("cl1", "cl2")
        self.call(t, "cl1", "cl2", 1, 400), self.call(t, "cl2", "cl1", 2, 400)
        self.call(t, "cl1", "cl2", 3, 40)
        self.call(t, "cl1", "cl2", 3, 400, to_voice=2)
        self.call(t, "cl1", "cl2", 3, 400, by_sign="flat")
        p.get(f"/messages/{t}")
        w = self.week(t)
        self.assertEqual((w["calls"], w["seconds"], w["proved_at"]), (2, 800, ""), "short, silent and machine-made calls do not count")
        self.call(t, "cl2", "cl1", 3, 99)
        p.get(f"/messages/{t}")
        self.assertEqual((self.week(t)["calls"], self.week(t)["proved_at"]), (3, ""), "14 minutes 59 seconds")
        self.change("UPDATE calls SET seconds=100 WHERE seconds=99")
        p.get(f"/messages/{t}")
        self.assertEqual(self.week(t)["proved_by"], "calls")

    # ---------- calls ----------
    def test_the_server_keeps_the_time_of_a_call(self):
        p, q, t = self.pair("ph1", "ph2")
        other = self.join("ph3")
        url = p.ok(f"/messages/{t}/call", kind="audio").location
        c = int(url.split("/")[-1])
        other.get(url, 404)
        self.assertEqual(q.c.get("/api/unread").json["ring"]["names"], "New Person")
        self.assertIsNone(p.c.get("/api/unread").json["ring"])
        self.assertEqual(p.post(f"{url}/do", do="answer").json["status"], "ringing", "the caller cannot answer")
        self.assertEqual(q.post(f"{url}/do", do="answer").json["status"], "active")
        p.post(f"{url}/beat", on="0", signal='{"sdp":1}')
        self.assertEqual([s[1] for s in q.post(f"{url}/beat", on="0").json["signals"]], ['{"sdp":1}'])
        self.assertEqual(p.post(f"{url}/beat", on="0").json["signals"], [])
        for person, who in ((p, "by"), (q, "to")):  # both connected; 10 seconds pass
            person.post(f"{url}/beat", on="1", voice="99999")
        self.assertLessEqual(self.val("SELECT by_voice FROM calls WHERE id=?", c), 1, "a phone cannot claim more voice than time")
        self.change("UPDATE calls SET tick=?, by_beat=?, to_beat=? WHERE id=?", clock() - 10, clock() - 10, clock() - 10, c)
        r = p.post(f"{url}/beat", on="1", voice="500", sign="flat nonsense").json
        self.assertTrue(10 <= r["seconds"] <= 12, r)
        self.assertTrue(10 <= r["voice"] <= 12, r)
        self.assertEqual(self.val("SELECT by_sign FROM calls WHERE id=?", c), "flat")
        self.change("UPDATE calls SET tick=?, to_beat=? WHERE id=?", clock() - 600, clock() - 600, c)
        self.assertLessEqual(p.post(f"{url}/beat", on="1").json["seconds"], 12, "when one phone is away, no time is added")
        back = q.post(f"{url}/do", do="end").json["back"]
        self.assertEqual(back, f"/messages/{t}")
        self.assertEqual(self.val("SELECT COUNT(*) FROM signals"), 0, "network addresses are not kept")
        self.assertIn("You called", p.get("/messages"))
        self.assertIn("Called you", q.get("/messages?view=calls"))
        self.assertIn("Video call", p.get(f"/messages/{t}"))

    def test_missed_and_refused_calls(self):
        p, q, t = self.pair("ms1", "ms2")
        c = int(p.ok(f"/messages/{t}/call", kind="video").location.split("/")[-1])
        self.change("UPDATE calls SET rang=? WHERE id=?", clock() - 61, c)
        self.assertIsNone(q.c.get("/api/unread").json["ring"])
        self.assertEqual(self.val("SELECT status FROM calls WHERE id=?", c), "missed")
        self.assertIn("Missed call", q.get("/alerts"))
        c = p.ok(f"/messages/{t}/call", kind="audio").location
        q.post(f"{c}/do", do="end")
        self.assertIn("Declined", p.get("/messages?view=calls"))
        z = self.join("ms3")
        z.ok("/messages/to/ms1", body="Hello there")
        z.refused(f"/messages/{self.val('SELECT MAX(id) FROM talks')}/call", kind="audio")

    def test_the_app_can_be_downloaded(self):
        g, a = Person(self.app), self.who("aline")
        for page in (g.get("/"), g.get("/login"), a.get("/home"), a.get("/messages")):
            self.assertIn('id="getbar"', page)
            self.assertIn('href="/app"', page)
        self.assertIn("Add to Home Screen", g.get("/app"))
        self.assertIn("Download the app</a>", a.get("/app"))
        file = g.c.get("/app/file")  # the file that comes with the code
        self.assertTrue(file.data.startswith(b"PK"))
        self.assertEqual({"AndroidManifest.xml", "classes.dex"} - set(zipfile.ZipFile(io.BytesIO(file.data)).namelist()), set())
        self.assertEqual(g.c.get("/.well-known/assetlinks.json").json[0]["target"]["package_name"], "com.onrender.inggazi.twa")
        with mock.patch.object(phoneapp, "HERE", phoneapp.HERE / "none"):  # nothing to download: the page does not say it
            self.assertNotIn("Download the app</a>", a.get("/app"))
            self.assertEqual(g.c.get("/app/file").status_code, 404)
            self.assertEqual(g.c.get("/.well-known/assetlinks.json").json, [])

    def test_no_signing_key_in_the_code(self):
        root = phoneapp.HERE.parent.parent
        self.assertEqual([p for p in root.rglob("*") if p.suffix in (".keystore", ".jks") or p.name == "signing-key-info.txt"], [])

    def test_the_administrator_adds_the_android_file(self):
        def pack(**files):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w") as z:
                for n, d in files.items():
                    z.writestr(n.replace("__", "."), d)
            return out.getvalue()
        apk = pack(AndroidManifest__xml=b"x", classes__dex=b"dex")
        paper = lambda **t: json.dumps([{"relation": ["x"], "target": {"namespace": "android_app", "package_name": "com.ingazi.app", "sha256_cert_fingerprints": [":".join(["AB"] * 32)], **t}}])
        whole = pack(Ingazi__apk=apk, assetlinks__json=paper(), signing__keystore=b"SECRETKEY")
        admin, a, g = self.who("admin"), self.who("aline"), Person(self.app)
        send = lambda who, data: who.refused("/app/setup", do="save", file=(io.BytesIO(data), "Ingazi.zip"))
        self.assertEqual(a.c.get("/app/setup").status_code, 403)
        a.post("/app/setup", do="save", file=(io.BytesIO(whole), "Ingazi.zip"))
        for bad in (b"hello", pack(a__txt=b"x"), pack(b__apk=b"no"), pack(b__apk=pack(a__txt=b"x")), pack(b__apk=apk, assetlinks__json="{}"), pack(b__apk=apk, assetlinks__json=paper(package_name="<b>"))):
            send(admin, bad)
            self.assertEqual(self.val("SELECT COUNT(*) FROM files WHERE context='app'"), 0)
        admin.ok("/app/setup", do="save", file=(io.BytesIO(whole), "Ingazi.zip"))
        r = g.c.get("/app/file")
        self.assertEqual((r.data, r.mimetype), (apk, "application/vnd.android.package-archive"))
        self.assertIn("attachment; filename=Ingazi.apk", r.headers["Content-Disposition"])
        self.assertEqual(g.c.get("/.well-known/assetlinks.json").json[0]["target"]["package_name"], "com.ingazi.app")
        self.assertIn('data-apk="/app/file"', g.get("/"))
        self.assertIn("Android file", g.get("/app"))
        self.assertEqual(self.val("SELECT COUNT(*) FROM files WHERE data LIKE '%SECRETKEY%'"), 0)
        admin.ok("/app/setup", do="save", file=(io.BytesIO(apk), "Ingazi.apk"))
        self.assertEqual(self.val("SELECT COUNT(*) FROM files WHERE context='app'"), 1)
        admin.ok("/app/setup", do="remove")
        self.assertNotEqual(g.c.get("/app/file").data, apk)  # back to the file of the code

    # ---------- Pages, candidates, services ----------
    def old(self, *names):
        for n in names:
            self.change("UPDATE users SET joined_at='2025-01-01 10:00' WHERE username=?", n)

    def open_page(self, p, name, **more):
        return int(p.ok("/organisations", **{"name": name, "kind": "provider", "about": "We repair", "place": "Kigali", **more}).location.split("/")[-1])

    def test_upgrade_opens_pages_and_three_is_the_most(self):
        p, admin = self.join("up1"), self.who("admin")
        self.assertIn("6 months", p.refused("/organisations", name="Early", kind="trader", about="x", place="Huye"))
        p.post("/team", do="upgrade", username="up1", until=base_day(30), why="me")
        self.assertEqual(self.val("SELECT premium_until FROM users WHERE username='up1'"), "", "nobody upgrades himself")
        admin.ok("/team", do="upgrade", username="up1", until=base_day(30), why="paid by hand")
        ids = [self.open_page(p, f"Upgraded {n}") for n in range(3)]
        self.assertIn("3 Pages", p.refused("/organisations", name="Fourth", kind="trader", about="x", place="Huye"))
        # the limit counts managed Pages, so a friend cannot make you manage a fourth
        q = self.join("up2")
        self.old("up2")
        self.befriend("up1", "up2")
        o = self.open_page(q, "Friend page")
        self.assertIn("already manages 3", q.refused(f"/organisations/{o}", do="staff", username="up1", role="admin"))
        q.ok(f"/organisations/{o}", do="staff", username="up1", role="recruiter")
        self.assertIn("Upgraded 0", p.get("/pages"))
        self.assertTrue(ids)

    def job(self, p, o, **more):
        r = p.ok("/opportunities/write", **{"org_id": o, "kind": "job", "title": "Solar technician", "place": "Musanze", "remote": "onsite", "pay": "RWF 200,000 each month", "duties": "Install and repair solar panels and batteries on roofs", "skills": "Soldering, Solar wiring", "stages": "One talk", "answer_days": 10, "closes_on": base_day(20), "no_fee": "1", "people": 3, **more})
        return int(r.location.split("/")[-1])

    def test_best_candidates(self):
        boss, good, weak, shy, off = (self.join(n) for n in ("bc1", "bc2", "bc3", "bc4", "bc5"))
        self.old("bc1")
        o = self.open_page(boss, "Sun Works")
        self.change("UPDATE orgs SET status='confirmed' WHERE id=?", o)
        db = Database(self.url)
        for n in ("bc2", "bc4", "bc5"):
            for skill in ("Soldering", "Solar wiring"):
                db.insert("skills", user_id=self.uid(n), name=skill)
        db.insert("skills", user_id=self.uid("bc3"), name="Singing")
        db.commit(); db.close()
        self.change("UPDATE users SET place='Musanze', headline='I repair solar batteries' WHERE username='bc2'")
        self.change("UPDATE users SET door='links' WHERE username='bc4'")
        off.ok("/opportunities/preferences", places="Musanze")  # the box "Pages can find me" is empty
        good.ok("/opportunities/preferences", places="Musanze", kinds="job", remote="onsite", findable="1")
        j = self.job(boss, o)
        url = f"/opportunities/{j}/candidates"
        page = boss.get(url)
        self.assertIn("/p/bc2", page)
        for hidden in ("bc3", "bc4", "bc5", "bc1"):
            self.assertNotIn(f'"/p/{hidden}"', page.split("<main", 1)[1], hidden)
        self.assertIn("looks for: job", page)
        good.get(url, 403)
        boss.refused(url, user_id=self.uid("bc4"))
        boss.ok(url, user_id=self.uid("bc2"))
        boss.ok(url, user_id=self.uid("bc2"))
        self.assertEqual(self.val("SELECT COUNT(*) FROM invites"), 1)
        self.assertIn("invites you to apply", good.get("/alerts"))
        self.assertIn("Only you see this", good.get(f"/opportunities/{j}"))
        self.assertIn("Not on your profile: Soldering", weak.get(f"/opportunities/{j}"))
        good.ok(f"/opportunities/{j}", do="apply", letter="I repaired ten systems")
        self.assertIn("of 100", boss.get(f"/opportunities/{j}/applications"))
        self.assertNotIn('"/p/bc2"', boss.get(url).split("<main", 1)[1], "who applied is not a candidate to find")
        # a member without a Page can publish, but only Pages search for people
        k = self.job(weak, "me", employer="My family")
        self.change("UPDATE jobs SET status='published' WHERE id=?", k)
        weak.refused(f"/opportunities/{k}/candidates", user_id=self.uid("bc2"))

    def test_points_never_use_who_a_person_is(self):
        from ingazi import match
        with self.app.test_request_context():
            job = dict(kind="job", title="Baker", duties="Bake bread every morning", skills="Baking, Python", place="Huye", remote="onsite")
            u = dict(id=1, headline="Baker of bread", about="", place="Huye", open_to="", open_who="nobody")
            a = match.fit(job, u, dict(skills={"Baking": 1}, items=[], want=None))
            b = match.fit(job, u, dict(skills={"baking": 4}, items=[], want=None))
            self.assertGreater(b["points"], a["points"], "a confirmed skill counts more")
            self.assertEqual(a["missing"], ["Python"])
            self.assertEqual(a, match.fit(job, dict(u, names="X", photo_id=5, id=9), dict(skills={"Baking": 1}, items=[], want=None)))
            full = match.fit(dict(job, skills="Baking"), dict(u, about="bake bread every morning huye oven flour", open_to="work", open_who="members"), dict(skills={"Baking": 4}, items=[], want=dict(kinds="job", remote="onsite", places="")))
            self.assertLessEqual(full["points"], 100)

    def test_a_service_belongs_to_a_page(self):
        p, q = self.join("sv1"), self.join("sv2")
        self.old("sv1")
        o = self.open_page(p, "Fix It Fast")
        p.ok("/services", title="Inverter repair", about="I repair", price="RWF 5,000", org_id=o, hours="Monday to Friday")
        self.assertIn("Inverter repair", q.get(f"/organisations/{o}"))
        self.assertIn("Fix It Fast", q.get("/services"))
        q.refused("/services", title="False", about="I repair", price="RWF 5,000", org_id=o)

    # ---------- market ----------
    def product(self, p, **more):
        r = p.ok("/market", **{"kind": "agriculture", "title": "Dry beans", "about": "Clean", "price": 800, "unit": "kg", "qty": 100, "least": 5, "quality": "first", "brand": "Umusaruro", "delivers": "1", "district": "Huye", **more})
        i = int(r.location.split("/")[-1])
        self.change("UPDATE products SET status='approved' WHERE id=?", i)
        return i

    def test_an_order_with_a_deliverer(self):
        s, b, k, x = (self.join(n) for n in ("or1", "or2", "or3", "or4"))
        i = self.product(s)
        page = b.get(f"/market/{i}")
        for word in ("100 kg left", "Umusaruro", "Farm produce, first grade", "Smallest order"):
            self.assertIn(word, page)
        b.refused(f"/market/{i}", do="buy", qty=2, way="pick", address="Huye")
        b.refused(f"/market/{i}", do="buy", qty=101, way="pick", address="Huye")
        s.refused(f"/market/{i}", do="buy", qty=5, way="pick", address="Huye")
        url = b.ok(f"/market/{i}", do="buy", qty=60, way="deliver", address="Ngoma").location
        o = int(url.split("/")[-1])
        row = lambda: self.db("SELECT * FROM buys WHERE id=?", o)
        code = row()["code"]
        self.assertIn(code, b.get(url))
        self.assertNotIn(f">{code}<", s.get(url), "only the buyer knows the code")
        x.get(url, 404)
        b.refused(url, do="accept")
        s.ok(url, do="accept")
        self.assertEqual(self.val("SELECT qty FROM products WHERE id=?", i), 40)
        # deliverers must be known and approved
        self.assertIn("Verify your identity", k.refused("/market/deliverers", vehicle="moto", plate="RA 1", districts="Huye", price="RWF 500"))
        self.change("INSERT INTO id_checks (user_id,status,at) VALUES (?,'approved','2026-01-01 10:00')", self.uid("or3"))
        k.refused("/market/deliverers", vehicle="moto", districts="Huye", price="RWF 500")
        k.ok("/market/deliverers", vehicle="moto", plate="RA 1", districts="Huye", price="RWF 500")
        s.refused(url, do="call", carrier_id=self.uid("or3"), fee=500)
        self.assertNotIn("/p/or3", b.get("/market/deliverers"))
        self.who(self.val("SELECT username FROM users WHERE staff LIKE '%checker%' LIMIT 1")).ok("/market/desk", do="approve", who=self.uid("or3"))
        self.assertIn("/p/or3", b.get("/market/deliverers?district=Huye"))
        self.assertNotIn("/p/or3", b.get("/market/deliverers?district=Rubavu"))
        self.assertNotIn("RA 1", b.get("/market/deliverers"), "only the checker sees the plate")
        s.ok(url, do="call", carrier_id=self.uid("or3"), fee=500)
        k.ok(url, do="take"), k.ok(url, do="goods")
        self.assertNotIn(f">{code}<", k.get(url))
        s.refused(url, do="cancel", reason="late")
        k.refused(url, do="code", code="0000")
        k.ok(url, do="code", code=code)
        self.assertEqual(row()["status"], "done")
        self.assertIn("1 received", b.get("/market/deliverers"))

    def test_stock_comes_back_and_never_goes_below_zero(self):
        s, a, b = self.join("st1"), self.join("st2"), self.join("st3")
        i = self.product(s, qty=10, least=1)
        ua = a.ok(f"/market/{i}", do="buy", qty=8, way="pick", address="Huye").location
        ub = b.ok(f"/market/{i}", do="buy", qty=8, way="pick", address="Huye").location
        s.ok(ua, do="accept")
        self.assertIn("this quantity", s.refused(ub, do="accept"))
        self.assertEqual(self.val("SELECT qty FROM products WHERE id=?", i), 2)
        a.ok(ua, do="cancel", reason="I travel")
        self.assertEqual(self.val("SELECT qty FROM products WHERE id=?", i), 10)
        a.refused(ua, do="cancel", reason="again")
        self.assertEqual(self.val("SELECT qty FROM products WHERE id=?", i), 10)
        s.ok(ub, do="accept")
        for n in range(5):
            s.refused(ub, do="code", code="1")
        self.assertIn("Too many", s.refused(ub, do="code", code=self.val("SELECT code FROM buys WHERE id=?", int(ub.split("/")[-1]))))
        b.ok(ub, do="got")
        s.ok(f"/market/{i}", do="stock", qty=0)
        self.assertIn("Sold out", a.get(f"/market/{i}"))
        a.refused(f"/market/{i}", do="buy", qty=1, way="pick", address="Huye")

    def test_wanted(self):
        s, b, x = self.join("wa1"), self.join("wa2"), self.join("wa3")
        i = self.product(s, title="Yellow maize flour")
        url = b.ok("/market/wanted", title="Maize flour for a school", about="Fine", amount="50 kg", price=700, district="Huye", until=base_day(5)).location
        self.assertIn("wants to buy", s.get("/alerts"))
        b.refused(url, do="offer", price=1, words="me")
        s.ok(url, do="offer", price=650, words="Ready on Monday", product_id=i)
        self.assertIn("Ready on Monday", b.get(url))
        self.assertNotIn("Ready on Monday", x.get(url), "an offer is private")
        x.refused(url, do="stop")
        b.refused("/market/wanted", title="Old", about="x", district="Huye", until="2020-01-01")
        b.ok(url, do="stop")
        s.get(url, 404)

    def test_closing_an_account_ends_its_orders(self):
        s, b = self.join("ce1"), self.join("ce2")
        i = self.product(s, qty=10, least=1)
        url = b.ok(f"/market/{i}", do="buy", qty=4, way="pick", address="My house").location
        s.ok(url, do="accept")
        b.ok("/my-data", old=NEW, sure="1")
        self.assertEqual(self.val("SELECT qty FROM products WHERE id=?", i), 10)
        self.assertEqual(self.db("SELECT status,address FROM buys WHERE id=?", int(url.split("/")[-1])), {"status": "cancelled", "address": ""})

    def test_new_pages_open(self):
        a = self.who("aline")
        for url in ("/market", "/market?kind=agriculture", "/market/sell", "/market/orders", "/market/wanted", "/market/deliverers", "/opportunities/preferences", "/pages", "/services", "/settings"):
            a.get(url)
        for url in ("/market", "/market/wanted", "/market/deliverers"):
            Person(self.app).get(url)
        self.assertIn('data-whole', Person(self.app).get("/join") if Person(self.app).c.get("/join").status_code == 200 else Person(self.app).get("/register"))

    def test_admin_adds_staff(self):
        admin, p = self.who("admin"), self.join("sf1")
        role = lambda: self.val("SELECT staff FROM users WHERE username='sf1'")
        PASSWORD = PW
        ok = dict(do="add", username="@sf1", old=PASSWORD)
        self.assertIn("your own password", admin.refused("/team", **{**ok, "old": "wrong"}, roles=["checker"]).lower())
        admin.refused("/team", **ok)
        admin.refused("/team", **{**ok, "username": "nobody-here"}, roles=["checker"])
        p.post("/team", **ok, roles=["admin"])
        self.assertEqual(role(), "", "only an administrator adds staff")
        p.get("/market/desk", 403)
        admin.ok("/team", **ok, roles=["checker"])
        p.get("/market/desk"), p.get("/team", 403)
        admin.ok("/team", **ok, roles=["moderator"])
        self.assertEqual(set(role().split()), {"checker", "moderator"}, "adding keeps the earlier role")
        self.assertIn("Your staff roles", p.get("/alerts"))
        self.assertIn("Change the roles of", admin.get("/team?who=sf1"))
        admin.ok("/team", **{**ok, "do": "change"}, roles=["admin"])
        self.assertEqual(role(), "admin")
        p.get("/team")
        admin.ok("/team", do="remove", username="sf1")
        self.assertEqual(role(), "")
        p.get("/team", 403)

    def test_links_as_people_type_them(self):
        from ingazi.helpers import clean_link as c
        for typed, saved in (("meet.google.com/abc-defg-hij", "https://meet.google.com/abc-defg-hij"), ("www.ur.ac.rw", "https://www.ur.ac.rw"), ("  HTTPS://Zoom.us/j/1?pwd=a.b ", "https://Zoom.us/j/1?pwd=a.b"), ("http://example.rw", "https://example.rw"),
                             ("To join, press this link: https://meet.google.com/abc.", "https://meet.google.com/abc"), ("https://a.rw/x_(y)", "https://a.rw/x_(y)"), ("example.com:8080/a", "https://example.com:8080/a"), ("", "")):
            self.assertEqual(c(typed), saved, typed)
        for bad in ("Kigali", "javascript:alert(1)", "javascript://a.rw/%0aalert(1)", "mailto:a@b.rw", "me@gmail.com", "two words.com", "https://", "a..rw", 'a.rw/"onclick=x', "https://good.rw@evil.rw", "data:text/html,x.rw"):
            self.assertEqual(c(bad), "", bad)
        p = self.join("ln1")
        p.ok("/me/links", label="Mine", url="github.com/ln1")
        self.assertIn('href="https://github.com/ln1"', p.get("/p/ln1"))
        self.assertIn("not complete", p.refused("/me/links", label="Bad", url="github"))
        self.assertNotIn('type="url"', p.get("/events") + p.get("/write"))

    def test_sound_in_a_conversation(self):
        import io
        a, b, x = self.join("so1"), self.join("so2"), self.join("so3")
        self.befriend("so1", "so2")
        url = a.ok("/messages/to/so2", body="Listen to this").location
        a.ok(url, body="", file=(io.BytesIO(b"ID3" + b"\x00" * 900), "song.mp3"))
        self.assertIn("<audio", b.get(url))
        fid = self.val("SELECT MAX(id) FROM files WHERE context='message'")
        self.assertEqual(b.c.get(f"/files/{fid}").mimetype, "audio/mpeg")
        x.get(f"/files/{fid}", 404)
        a.refused(url, body="", file=(io.BytesIO(b"MZ not a song"), "song.mp3"))
        a.refused("/me/add", kind="project", title="Song", file=(io.BytesIO(b"ID3" + b"\x00" * 900), "song.mp3"))

    def test_shorts(self):
        a, k = self.who("aline"), self.who("kevin")
        film = lambda: (io.BytesIO(b"\x1a\x45\xdf\xa3" + b"0" * 500), "me.webm")
        post = lambda **m: int(a.ok("/posts", kind="work", disclose="none", body="My pump", **m).location.split("/")[-1])
        yes, long, words, circle = post(door="members", short="1", file=film()), post(door="members", file=film()), post(door="members", short="1"), post(door="links", short="1", file=film())
        page = k.get("/shorts")
        self.assertIn(f'id="post-{yes}"', page)
        for i in (long, words):
            self.assertNotIn(f'id="post-{i}"', page)
        self.assertNotIn(f'id="post-{circle}"', self.who("josiane").get("/shorts"), "privacy holds in Shorts too")
        self.assertEqual(k.ok(f"/posts/{yes}", do="like", back="/shorts").location, f"/shorts#post-{yes}")
        self.assertIn("/shorts", k.get("/read"))

    def test_profile_picture(self):
        from test_from_hafi import picture
        p, seen = self.join("pic1"), self.who("aline")
        self.assertIn('action="/me/photo"', p.get("/p/pic1"))
        self.assertNotIn('action="/me/photo"', seen.get("/p/pic1"))
        p.refused("/me/photo")
        p.refused("/me/photo", file=(io.BytesIO(b"not a photo"), "a.jpg"))
        p.ok("/me/photo", file=(io.BytesIO(picture("red")), "me.jpg"))
        f = self.val("SELECT photo_id FROM users WHERE username='pic1'")
        self.assertIn(f"/files/{f}", seen.get("/p/pic1"))
        self.assertEqual(seen.c.get(f"/files/{f}").status_code, 200)
        p.ok("/me/photo", do="drop")
        self.assertIsNone(self.val("SELECT photo_id FROM users WHERE username='pic1'"))

    def test_block_instead_of_close(self):
        a, b = self.join("bz1"), self.join("bz2")
        url = a.ok("/messages/to/bz2", body="Hello").location
        t = int(url.split("/")[-1])
        for p in (a, b):
            page = p.get(url)
            self.assertIn('class="calls off"', page, "the call buttons are always there")
            self.assertIn("Block this person", page)
            self.assertNotIn("Close the conversation", page)
            p.refused(url, do="close")
        a.refused(url + "/call", kind="audio")
        b.ok("/network/wall", do="block", id=self.uid("bz1"))
        self.assertIn("Unblock", b.get(url))
        self.assertNotIn("Unblock", a.get(url), "the blocked person cannot undo it")
        self.assertNotIn("blocked", a.get(url), "and is not told")
        for p in (a, b):
            p.refused(url, body="Are you there"), p.refused(url, do="accept"), p.refused(url + "/call", kind="audio")
        b.ok("/network/wall", do="undo", id=self.uid("bz1"), kind="block")
        b.ok(url, do="accept")
        b.ok(url, body="Welcome back")
        a.ok(url, body="Thank you")
        self.assertIn('class="calls"', a.get(url))
        # conversations closed by an older version come back at the next start
        from ingazi import create_app
        t2 = int(a.ok("/messages/to/aline", body="Good morning").location.split("/")[-1])
        self.change("UPDATE talks SET status='closed' WHERE id IN (?,?)", t, t2)
        create_app(TESTING=True, DATABASE_URL=self.url, SECRET_KEY="t", ADMIN_PASSWORD="demo-test-password", REQUIRE_ID=False)
        self.assertEqual([self.val("SELECT status FROM talks WHERE id=?", i) for i in (t, t2)], ["open", "asked"])

    # ---------- sleep ----------
    def ago(self, days, minutes=0):
        return (datetime.strptime(now(), "%Y-%m-%d %H:%M") - timedelta(days=days, minutes=minutes)).strftime("%Y-%m-%d %H:%M")

    def sweep(self):
        db = Database(self.url)
        n = sweep(db)
        db.commit()
        db.close()
        return n

    def test_connections_sleep_after_90_days_and_wake(self):
        a, b, c = self.join("sl1"), self.join("sl2"), self.join("sl3")
        self.befriend("sl1", "sl2"), self.befriend("sl1", "sl3")
        self.sweep()
        self.assertEqual(self.linked("sl1", "sl2"), "linked", "older connections start their 90 days now")
        self.change("UPDATE links SET last_touch=? WHERE a_id=? AND b_id=?", self.ago(90, 1), self.uid("sl1"), self.uid("sl2"))
        self.change("UPDATE links SET last_touch=? WHERE a_id=? AND b_id=?", self.ago(89), self.uid("sl1"), self.uid("sl3"))
        self.sweep()
        self.assertEqual((self.linked("sl1", "sl2"), self.linked("sl1", "sl3")), ("slept", "linked"))
        self.assertIn("Slept connections (1)", a.get("/network"))
        self.assertIn("sleeps after 90", b.get("/alerts"))
        self.change("UPDATE users SET door='links' WHERE username='sl2'")
        self.assertIn("only to connections", a.get("/p/sl2"), "a sleeping connection does not open closed doors")
        t = int(a.ok("/messages/to/sl2", body="How are you").location.split("/")[-1])
        self.assertEqual(self.linked("sl1", "sl2"), "slept", "one person cannot wake it alone")
        self.assertIn("wakes when the other person answers", a.get(f"/messages/{t}"))
        b.ok(f"/messages/{t}", body="I am well, thank you")
        self.assertEqual(self.linked("sl1", "sl2"), "linked")
        self.assertEqual(self.sweep(), 0)

    def test_words_and_replies_keep_a_connection_awake(self):
        a, b = self.join("aw1"), self.join("aw2")
        self.befriend("aw1", "aw2")
        old = "UPDATE links SET last_touch='2026-01-01 10:00' WHERE a_id=?"
        touch = lambda: self.val("SELECT last_touch FROM links WHERE a_id=?", self.uid("aw1"))[:10]
        self.change(old, self.uid("aw1"))
        a.ok("/messages/to/aw2", body="Hello friend")
        self.assertEqual(touch(), now()[:10])
        self.change(old, self.uid("aw1"))
        i = int(a.ok("/posts", kind="update", disclose="none", door="members", body="My pump works").location.split("/")[-1])
        b.ok(f"/posts/{i}", do="like")
        self.assertEqual(touch(), "2026-01-01", "a like is not a word")
        b.ok(f"/posts/{i}", body="Well done")
        self.assertEqual(touch(), now()[:10])

    # ---------- Pages ----------
    def test_pages_need_six_months_and_three_is_the_most(self):
        self.assertEqual(months_after("2026-06-25", 6), "2026-12-25")
        self.assertEqual(months_after("2025-08-31", 6), "2026-03-01")
        p = self.join("pg1")
        new = lambda n: dict(name=f"Workshop {n}", kind="company", about="We repair", place="Kigali")
        self.assertIn("6 months", p.refused("/organisations", **new(1)))
        self.assertIn("6 months", p.get("/pages"))
        one_day = (datetime.strptime(months_ago(6), "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        self.change("UPDATE users SET joined_at=? WHERE username='pg1'", one_day + " 10:00")
        p.refused("/organisations", **new(1))
        self.change("UPDATE users SET joined_at=? WHERE username='pg1'", months_ago(6) + " 10:00")
        for n in (1, 2, 3):
            p.ok("/organisations", **new(n))
        self.assertIn("3 Pages", p.refused("/organisations", **new(4)))
        self.assertEqual(self.val("SELECT COUNT(*) FROM orgs WHERE by_id=?", self.uid("pg1")), 3)

    # ---------- posts ----------
    def test_the_buttons_of_a_post(self):
        a, k = self.who("aline"), self.who("kevin")
        i = int(a.ok("/posts", kind="work", disclose="none", door="public", body="A new sensor").location.split("/")[-1])
        card = lambda who: re.search(rf'<article class="post[^>]*id="post-{i}">.*?</article>', who.get(f"/posts/{i}"), re.S)[0]
        mine, theirs, guest = card(a), card(k), card(Person(self.app))
        for word in ("Like", "Comment", "Repost", "Share", "Save", "Copy link", "WhatsApp"):
            self.assertIn(word, theirs)
        self.assertIn("Download post", mine)
        self.assertNotIn("Download", theirs)
        self.assertRegex(theirs, r'</svg>Report</a>\s*</article>$', "the last thing on the card")
        self.assertIn("Copy link", guest)
        k.get(f"/posts/{i}/download", 403)
        self.assertIn(b"A new sensor", a.c.get(f"/posts/{i}/download").data)
        k.ok(f"/posts/{i}", do="react", kind="useful")
        self.assertIn('aria-pressed="true"', card(k), "an older reaction is a like")
        k.ok(f"/posts/{i}", do="like")
        self.assertIn('aria-pressed="false"', card(k))
        self.assertEqual(k.ok(f"/posts/{i}", do="like", back="/read?kind=work").location, f"/read?kind=work#post-{i}")
        self.assertEqual(k.ok(f"/posts/{i}", do="like", back="//evil.org").location, f"/posts/{i}")

    def test_download_with_photos(self):
        from test_from_hafi import picture
        a = self.who("aline")
        r = a.post("/posts", kind="work", disclose="none", door="members", body="Two photos", file=[(io.BytesIO(picture("red")), "../a.jpg"), (io.BytesIO(picture("blue")), "b.jpg")])
        z = zipfile.ZipFile(io.BytesIO(a.c.get(r.location + "/download").data))
        self.assertEqual(z.namelist(), ["post.txt", "1-a.jpg", "2-b.jpg"])

    def test_collections(self):
        a, k = self.who("samuel"), self.who("kevin")
        i = self.val("SELECT id FROM posts WHERE door='public' AND hidden=0 ORDER BY id LIMIT 1")
        a.ok("/keep", kind="post", target=i, name="Solar library")
        s = self.val("SELECT id FROM shelves WHERE name='Solar library'")
        a.ok("/keep", kind="post", target=i, name="solar LIBRARY")
        self.assertEqual(self.val("SELECT COUNT(*) FROM shelves WHERE user_id=?", self.uid("samuel")), 1)
        self.assertIn(f'id="post-{i}"', a.get(f"/saved?shelf={s}"))
        k.get(f"/saved?shelf={s}", 404)
        k.refused("/keep", kind="post", target=i, shelf=s)
        k.refused("/shelves", do="drop", id=s)
        svc = self.val("SELECT id FROM services WHERE hidden=0 LIMIT 1")
        a.ok("/keep", kind="service", target=svc, shelf=s)
        self.assertIn("Services", a.get(f"/saved?shelf={s}"))
        a.ok("/shelves", do="drop", id=s)
        self.assertIn(f'id="post-{i}"', a.get("/saved"), "removing a collection keeps what is inside")
        a.ok("/keep", kind="post", target=i, do="drop")
        hidden = self.val("SELECT id FROM posts WHERE door='links' LIMIT 1") or 999999
        self.who("josiane").refused("/keep", kind="post", target=hidden)

    def test_guests_see_public_posts_only(self):
        a, g = self.who("aline"), Person(self.app)
        open_ = int(a.ok("/posts", kind="update", disclose="none", door="public", body="Open words here").location.split("/")[-1])
        closed = int(a.ok("/posts", kind="update", disclose="none", door="members", body="Members words here").location.split("/")[-1])
        front = g.get("/")
        self.assertIn("Open words here", front)
        self.assertNotIn("Members words here", front)
        g.get(f"/posts/{open_}")
        self.assertEqual(g.c.get(f"/posts/{closed}").location, "/login")
        self.assertEqual(g.c.get("/posts/99999999").location, "/login", "the answer never says if a post exists")
        self.assertIn("Members words here", self.who("josiane").get("/read"), "people who are not connected still read")

    # ---------- screens ----------
    def test_front_page_and_recovery(self):
        g = Person(self.app)
        front, login = g.get("/"), g.get("/login")
        for gone in ("Climb with", "Where it began", "Why Ingazi", "What is different", "Lost your account", "/recover"):
            self.assertNotIn(gone, front)
        self.assertIn("/recover", login)
        self.assertEqual(g.c.get("/about").status_code, 302)
        self.assertNotIn("/recover\"", self.who("aline").get("/home"))

    def test_bars_and_menu_order(self):
        page = self.who("aline").get("/home")
        top = page[page.index('<header class="top">'):page.index("</header>")]
        self.assertLess(top.index("logo.svg"), top.index("Aline Uwera"))
        self.assertEqual(re.findall(r'title="(\w+)"', top), ["Search", "Opportunities", "Messages", "Menu"])
        tabs = page[page.index('<nav class="tabs"'):]
        self.assertEqual(re.findall(r"</svg><span>([\w ]+)</span>", tabs), ["Home", "Connections", "Post", "Read", "Notifications"])
        menu = page[page.index('<nav class="drawer"'):page.index('<main id="main"')]
        self.assertEqual(re.findall(r"</svg><span>([\w ]+)</span>", menu), ["Services", "Market", "Jobs", "Events", "AI Assistant", "Saved feeds", "Connections", "Opportunities", "Courses", "Posts", "Pages", "Followers",
                                                                             "Settings", "Privacy", "Security", "User agreement and terms of use", "Code of conduct", "Report a problem", "Help and support", "Log out", "Delete account"])

    def test_profile_sections(self):
        p = self.join("prof1")
        page = p.get("/p/prof1")
        for word in ("Dashboard", "Add post", "Personal details", "Links", "Projects", "CV details", "followers", "connections"):
            self.assertIn(word, page)
        self.assertEqual(page.count(">Edit</label>"), 4)
        p.ok("/me/links", label="My code", url="https://github.com/x")
        p.refused("/me/links", label="Bad", url="javascript:alert(1)")
        from test_from_hafi import picture
        p.ok("/me/cover", file=(io.BytesIO(picture("red")), "c.jpg"))
        f = self.val("SELECT cover_id FROM users WHERE username='prof1'")
        seen = self.who("aline")
        self.assertIn("https://github.com/x", seen.get("/p/prof1"))
        self.assertNotIn(">Edit</label>", seen.get("/p/prof1"))
        self.assertEqual(seen.c.get(f"/files/{f}").status_code, 200)
        self.assertEqual(Person(self.app).c.get(f"/files/{f}").status_code, 404)
        seen.refused("/me/links", drop=self.val("SELECT id FROM user_links"))
        for url in ("/me/dashboard", "/me/posts", "/followers", "/followers?view=out", "/pages", "/assistant", "/settings/app", "/problem", "/terms", "/apps", "/write", "/read", "/meet", "/menu"):
            p.get(url)
        p.ok("/problem", body="The page is slow")
        self.assertIn("The page is slow", self.who("admin").get("/problems"))

    def test_closing_erases_the_new_things(self):
        p, q, t = self.pair("er1", "er2")
        p.ok("/me/links", label="x", url="https://example.org"), p.ok("/shelves", do="new", name="Mine"), p.ok("/meet/new"), p.ok("/meet/near")
        self.call(t, "er1", "er2", 1, 100)
        data = json.loads(p.post("/my-data", do="take").get_data(as_text=True))
        self.assertEqual(len(data["calls"]), 1)
        u = self.uid("er1")
        p.ok("/my-data", old=NEW, sure="1")
        for table, column in (("user_links", "user_id"), ("shelves", "user_id"), ("near", "user_id"), ("meets", "host_id"), ("calls", "by_id"), ("pairs", "talk_id")):
            self.assertEqual(self.val(f"SELECT COUNT(*) FROM {table} WHERE {column}=?", t if table == "pairs" else u), 0, table)


for name in [n for n in dir(base.IngaziTest) if n.startswith("test_") and n not in RealTest.__dict__]:
    setattr(RealTest, name, None)  # the older tests run in their own file
del base

if __name__ == "__main__":
    unittest.main()
