"""Monetization: free by default, decided by the administrator, checked on the server, and exact with money."""
import json
import unittest
from datetime import datetime, timedelta
from unittest import mock

import test_ingazi as base
from test_ingazi import PW, Person
from ingazi import access, billing, builder, payments
from ingazi.db import Database


def base_day(n):
    return (datetime.now() + timedelta(days=n)).strftime("%Y-%m-%d")


class Pretend(payments.Way):
    """A payment company that says what the test tells it to say."""
    label, written, asks = "Pretend Pay", True, ""
    says = ("waiting", 0, "")
    started = 0

    def start(self, bill, phone=""):
        Pretend.started += 1

    def check(self, bill):
        return self.says


class MoneyTest(base.IngaziTest):
    for _name in [n for n in dir(base.IngaziTest) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        super().setUp()
        self.admin = self.who("admin")
        db = Database(self.url)
        for t in ("boosts", "subs", "bills", "discounts", "plan_prices", "plan_features", "plans", "features", "pay_ways", "asks"):
            db.run(f"DELETE FROM {t}")
        db.run("DELETE FROM settings WHERE key IN ('billing_on','billing_from','github_repo')")
        db.run("DELETE FROM login_attempts")
        db.run("UPDATE users SET staff='' WHERE username='ad2'")
        db.commit()
        db.close()

    # ---------- help ----------
    def feature(self, control, rule="paid", free="", name=None):
        self.admin.ok("/team/money/features", control=control, name=name or control, rule=rule, free=free)
        return self.val("SELECT id FROM features WHERE control=?", control)

    def plan(self, name, features=(), numbers=(), price="1000", currency="RWF", unit="month", every=1, sale=True):
        url = self.admin.ok("/team/money/packages", name=name).location
        self.admin.ok(url, do="features", features=[str(f) for f in features], **{f"n{f}": n for f, n in numbers})
        self.admin.ok(url, do="price", price=price, currency=currency, unit=unit, every=every)
        if sale:
            self.admin.ok(url, do="status", status="on")
        return int(url.split("/")[-1])

    def launch(self, **more):
        return self.admin.ok("/team/money", do="on", sure="1", old=PW, **more)

    def service(self, p, good=True):
        said = dict(title="Repair", about="I repair radios", price="RWF 1,000")
        return p.ok("/services", **said) if good else p.refused("/services", **said)

    def pay_with(self, says):
        Pretend.says = says
        ways = mock.patch.dict(payments.WAYS, {"pretend": Pretend()})
        ways.start()
        self.addCleanup(ways.stop)
        self.change("INSERT INTO pay_ways (name,is_open) VALUES ('pretend',1) ON CONFLICT (name) DO NOTHING")

    # ---------- free ----------
    def test_nothing_is_preset(self):
        for t in ("features", "plans", "plan_prices", "discounts", "pay_ways", "bills", "subs"):
            self.assertEqual(self.val(f"SELECT COUNT(*) FROM {t}"), 0, t)
        page = self.admin.get("/team/money")
        self.assertIn("Paid services are OFF", page)
        a = self.join("np1")
        self.assertIn("Ingazi is free", a.get("/packages"))
        self.assertNotIn(">Packages<", a.get("/menu"))
        for url in ("features", "packages", "discounts", "members", "payments", "new"):
            self.admin.get(f"/team/money/{url}")
            a.get(f"/team/money/{url}", 403)
        a.get("/team/money", 403)
        self.assertNotRegex(self.admin.get("/team/money/packages"), r"RWF [\d]")

    def test_the_basic_app_can_never_be_locked(self):
        with self.app.app_context():
            locked = {e.split(".")[0] for e, _ in access.ROUTES}
        self.assertFalse(locked & {"auth", "home", "people", "talks", "calls", "meet", "safety", "recover", "trust", "verify", "files", "more", "money"}, locked)
        self.assertFalse({e for e, _ in access.ROUTES} & {"jobs.show", "jobs.index", "market.show", "posts.write", "posts.show"})
        self.admin.refused("/team/money/features", control="auth.login", name="x", rule="paid")

    # ---------- the rules on the server ----------
    def test_a_paid_feature_stops_nobody_before_the_switch(self):
        p = self.join("mo1")
        f = self.feature("service")
        self.service(p)
        self.assertIn("package", self.admin.refused("/team/money", do="on", sure="1", old=PW).lower())
        self.plan("Other", [self.feature("event")])
        self.assertIn("Nobody could get this", self.admin.refused("/team/money", do="on", sure="1", old=PW))
        plan = self.plan("Work", [f])
        self.assertIn("password", self.admin.refused("/team/money", do="on", sure="1", old="wrong").lower())
        self.admin.refused("/team/money", do="on", old=PW)
        self.service(p)
        self.launch()
        self.assertIn("package", self.service(p, False))
        p.get("/services")  # reading stays free
        self.assertIn(">Packages<", p.get("/menu"))
        self.assertIn("RWF 1,000", p.get("/packages"))
        self.admin.ok("/team/money/members", do="give", username="mo1", plan_id=plan, until=base_day(3), why="gift")
        self.service(p)
        sid = self.val("SELECT id FROM subs")
        self.admin.ok("/team/money/members", do="end", id=sid, reason="mistake")
        self.service(p, False)
        self.admin.ok("/team/money", do="off")
        self.service(p)

    def test_a_first_day_in_the_future(self):
        p = self.join("mo2")
        self.plan("Work", [self.feature("service")])
        self.launch(**{"from": base_day(4)})
        self.service(p)
        self.change("UPDATE settings SET value=? WHERE key='billing_from'", base_day(0))
        self.service(p, False)

    def test_free_paid_off_and_remove(self):
        p = self.join("mo3")
        f = self.feature("service", "off")
        self.assertIn("switched off", self.service(p, False))
        self.admin.ok(f"/team/money/features/{f}", do="rule", rule="free")
        self.service(p)
        plan = self.plan("Work", [f])
        self.assertIn("Work", self.admin.refused(f"/team/money/features/{f}", do="remove"))
        self.admin.ok(f"/team/money/packages/{plan}", do="features")
        self.admin.ok(f"/team/money/features/{f}", do="remove")
        self.service(p)

    def test_a_package_that_ended_opens_nothing(self):
        p = self.join("mo4")
        plan = self.plan("Work", [self.feature("service")])
        self.launch()
        self.admin.ok("/team/money/members", do="give", username="mo4", plan_id=plan, until=base_day(1), why="x")
        self.service(p)
        self.change("UPDATE subs SET ends=?", base_day(-1))
        self.service(p, False)

    def test_limits(self):
        p = self.join("mo5")
        f = self.feature("links", "paid", free="1")
        put = lambda n: dict(label=f"L{n}", url=f"example.com/{n}")
        for n in range(2):
            p.ok("/me/links", **put(n))
        self.admin.refused(f"/team/money/features/{f}", do="rule", rule="off")
        plan = self.plan("More", numbers=[(f, 3)])
        self.launch()
        self.assertIn("1 links", p.refused("/me/links", **put(5)))
        self.admin.ok("/team/money/members", do="give", username="mo5", plan_id=plan, why="x")
        p.ok("/me/links", **put(6))
        self.assertIn("3 links", p.refused("/me/links", **put(7)))

    def test_what_was_given_stays_until_the_last_day(self):
        p = self.join("mo6")
        f, e = self.feature("service"), self.feature("event")
        plan = self.plan("Work", [f, e])
        self.launch()
        self.admin.ok("/team/money/members", do="give", username="mo6", plan_id=plan, why="x")
        self.admin.ok(f"/team/money/packages/{plan}", do="features", features=[str(e)])
        self.service(p)
        self.admin.ok(f"/team/money/packages/{plan}", do="remove")
        self.service(p)
        self.assertNotIn("Work:", p.get("/packages"))

    def test_an_early_page_and_an_old_upgrade(self):
        p, q = self.join("mo7"), self.join("mo8")
        self.assertIn("months old", p.refused("/organisations", name="A1", kind="trader", about="x", place="Huye"))
        plan = self.plan("Pages", [self.feature("page_early")])
        self.admin.ok("/team/money/members", do="give", username="mo7", plan_id=plan, why="x")
        p.ok("/organisations", name="A1", kind="trader", about="x", place="Huye")
        self.admin.ok("/team", do="upgrade", username="mo8", until=base_day(2), why="x")
        q.ok("/organisations", name="A2", kind="trader", about="x", place="Huye")

    # ---------- money ----------
    def test_paying_once_for_the_exact_amount(self):
        self.pay_with(("waiting", 0, ""))
        p, x = self.join("pa1"), self.join("pa2")
        plan = self.plan("Work", [self.feature("service")], price="1500.50", currency="usd")
        price = self.val("SELECT id FROM plan_prices WHERE plan_id=?", plan)
        self.assertIn("not on sale", p.refused("/packages", do="order", price_id=price, way="pretend"))
        self.launch()
        self.assertIn("USD 1,500.50", p.get("/packages"))
        p.refused("/packages", do="order", price_id=price, way="momo")
        p.ok("/packages", do="order", price_id=price, way="pretend", cents="1", price="1")
        bill = self.db("SELECT * FROM bills")
        self.assertEqual((bill["cents"], bill["currency"], bill["status"]), (150050, "USD", "waiting"), "the price comes from the server")
        x.refused("/packages", do="check", id=bill["id"])
        for says in (("waiting", 0, ""), ("paid", 150049, "USD"), ("paid", 150050, "RWF")):
            Pretend.says = says
            p.post("/packages", do="check", id=bill["id"])
            self.service(p, False)
        Pretend.says = ("paid", 150050, "USD")
        for _ in range(3):
            p.post("/packages", do="check", id=bill["id"])
        self.assertEqual(self.val("SELECT COUNT(*) FROM subs"), 1)
        first = self.val("SELECT ends FROM subs")
        self.service(p)
        p.ok("/packages", do="order", price_id=price, way="pretend")
        p.post("/packages", do="check", id=self.val("SELECT MAX(id) FROM bills"))
        self.assertEqual(self.val("SELECT COUNT(*) FROM subs"), 1)
        self.assertGreater(self.val("SELECT ends FROM subs"), first, "a second period follows the first")

    def test_a_failed_payment_and_a_company_that_is_silent(self):
        self.pay_with(("failed", 0, ""))
        p = self.join("pa3")
        self.plan("Work", [self.feature("service")])
        self.launch()
        price = self.val("SELECT id FROM plan_prices")
        with mock.patch.object(Pretend, "start", side_effect=OSError):
            p.ok("/packages", do="order", price_id=price, way="pretend")
        self.assertEqual(self.val("SELECT status FROM bills"), "waiting", "the bill is kept, because the money may still arrive")
        p.post("/packages", do="check", id=self.val("SELECT MAX(id) FROM bills"))
        self.assertEqual(self.val("SELECT status FROM bills"), "failed")
        self.service(p, False)

    def test_ways_to_pay_stay_closed(self):
        for name in ("momo", "airtel", "visa", "mastercard", "bank"):
            self.assertIn("cannot open", self.admin.refused("/team/money/payments", do="open", name=name, old=PW))
        self.assertIn("No way to pay is open", self.admin.get("/team/money/payments"))
        p = self.join("pa4")
        self.plan("Work", [self.feature("service")])
        self.launch()
        self.assertIn("Payments are not open yet", p.get("/packages"))
        p.refused("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"))
        with mock.patch.dict("os.environ", {"AIRTEL_BASE_URL": "x", "AIRTEL_CLIENT_ID": "x", "AIRTEL_CLIENT_SECRET": "x"}):
            self.assertIn("not written yet", self.admin.refused("/team/money/payments", do="open", name="airtel", old=PW), "keys alone do not open a way that does not exist")
        # a bank needs no company connection: an administrator confirms it
        self.admin.ok("/team/money/payments", do="words", name="bank", words="Bank X, account name Ingazi")
        self.admin.refused("/team/money/payments", do="open", name="bank", old="wrong")
        self.admin.ok("/team/money/payments", do="open", name="bank", old=PW)
        self.assertIn("Bank X", p.get("/packages"))
        p.ok("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"), way="bank")
        self.service(p, False)
        self.admin.refused("/team/money/members", do="paid", id=self.val("SELECT MAX(id) FROM bills"), old="wrong")
        p.refused("/team/money/members", do="paid", id=self.val("SELECT MAX(id) FROM bills"), old=PW)
        self.admin.ok("/team/money/members", do="paid", id=self.val("SELECT MAX(id) FROM bills"), old=PW)
        self.service(p)

    def test_mtn_reads_only_a_real_answer(self):
        way = payments.WAYS["momo"]
        reply = mock.Mock()
        reply.json.return_value = {"status": "SUCCESSFUL", "amount": "2500", "currency": "RWF"}
        with self.app.app_context(), mock.patch.object(way, "_call", return_value=reply), mock.patch.object(way, "_token", return_value="t"):
            self.assertEqual(way.check({"reference": "r"}), ("paid", 250000, "RWF"))
            self.assertFalse(way.accepts("RWF", 2550))

    def test_discounts(self):
        self.pay_with(("waiting", 0, ""))
        p, q = self.join("di1"), self.join("di2")
        plan = self.plan("Work", [self.feature("service")], price="999")
        self.launch()
        add = lambda **m: self.admin.ok("/team/money/discounts", do="add", name="D", **m)
        self.admin.refused("/team/money/discounts", do="add", name="D")
        self.admin.refused("/team/money/discounts", do="add", name="D", percent=10, less=5, currency="RWF")
        self.admin.refused("/team/money/discounts", do="add", name="D", percent=101)
        add(percent=10)
        self.assertIn("RWF 899.10", p.get("/packages"))
        add(less="500", currency="RWF", code="half", most=1)
        add(less="900", currency="USD")
        add(percent=90, from_day=base_day(2))
        p.refused("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"), way="pretend", code="NONE")
        p.ok("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"), way="pretend", code="Half")
        self.assertEqual(self.val("SELECT cents FROM bills ORDER BY id LIMIT 1"), 49900)
        q.ok("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"), way="pretend", code="HALF")
        self.assertEqual(self.val("SELECT cents FROM bills ORDER BY id DESC LIMIT 1"), 89910, "the code was used up, so only the other discount counts")
        add(percent=100, code="GIFT", plan_id=plan, once="1")
        n = Pretend.started
        q.ok("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"), code="gift")
        self.assertEqual(Pretend.started, n, "nothing to pay, so no company is asked")
        self.service(q)

    def test_periods(self):
        d = billing.last_day
        self.assertEqual(d("2027-01-15", 1, "month"), "2027-02-14")
        self.assertEqual(d("2027-01-31", 1, "month"), "2027-02-28")
        self.assertEqual(d("2027-12-01", 1, "month"), "2027-12-31")
        self.assertEqual(d("2028-02-29", 1, "year"), "2029-02-28")
        self.assertEqual(d("2027-01-01", 2, "week"), "2027-01-14")
        self.assertEqual(d("2027-01-01", 1, "day"), "2027-01-01")
        self.assertEqual(d("2027-01-01", 1, "once"), "")
        self.assertEqual(billing.show(250000, "RWF"), "RWF 2,500")
        self.assertEqual(billing.show(499, "USD"), "USD 4.99")

    def test_wrong_prices_are_refused(self):
        url = self.admin.ok("/team/money/packages", name="P").location
        for bad in (dict(price="-1"), dict(price="abc"), dict(price="1.999"), dict(price="NaN"), dict(currency="FR"), dict(unit="hour"), dict(every="0")):
            self.admin.refused(url, **{"do": "price", "price": "5", "currency": "RWF", "unit": "month", "every": 1, **bad})
        self.assertIn("at least one feature", self.admin.refused(url, do="status", status="on"))

    def test_listings_shown_first(self):
        p, x = self.join("fe1"), self.join("fe2")
        i = [int(p.ok("/market", kind="product", title=f"Lamp {n}", about="x", price=5, unit="piece", district="Huye").location.split("/")[-1]) for n in range(2)]
        self.change("UPDATE products SET status='approved' WHERE user_id=?", self.uid("fe1"))
        p.refused("/packages", do="first", things=[f"product:{i[0]}"])
        plan = self.plan("Seen", numbers=[(self.feature("featured"), 1)])
        self.admin.ok("/team/money/members", do="give", username="fe1", plan_id=plan, until=base_day(5), why="x")
        p.refused("/packages", do="first", things=[f"product:{n}" for n in i])
        p.ok("/packages", do="first", things=[f"product:{i[0]}"])
        self.assertEqual(self.val("SELECT featured_until FROM products WHERE id=?", i[0]), base_day(5))
        self.assertIn("Featured (paid)", x.get("/market"))
        self.admin.ok("/team/money/members", do="end", id=self.val("SELECT MAX(id) FROM subs"), reason="x")
        self.assertEqual(self.val("SELECT featured_until FROM products WHERE id=?", i[0]), "")

    # ---------- a new part of the app needs no other change ----------
    def test_a_new_page_appears_in_the_dashboard_by_itself(self):
        from ingazi.security import need

        self.app._got_first_request = False  # as if the app had this page from the start

        @self.app.post("/stories")
        @access.sellable("stories", "Write a story", "POST")
        @need()
        def stories():
            return "written"
        self.addCleanup(lambda: (access.PARTS.pop("stories", None), access.ROUTES.pop(("stories", "POST"), None)))
        access.register(self.app)
        self.assertIn("Write a story", self.admin.get("/team/money/features"))
        p = self.join("ne1")
        self.assertEqual(p.post("/stories").status_code, 200)
        self.plan("Stories", [self.feature("stories")])
        self.launch()
        p.refused("/stories")

    # ---------- features written by an AI ----------
    def test_ai_code_needs_tests_review_and_approval(self):
        url = self.admin.ok("/team/money/new", title="Stories", what="Short stories", why="Writers", files=["posts.py"]).location
        text = self.admin.get(url + "/text")
        for w in ("Short stories", "@sellable", "ingazi/routes/posts.py"):
            self.assertIn(w, text)
        self.assertIn("No AI key", self.admin.refused(url, do="ai"))
        self.admin.refused(url, do="tests", commit="a" * 40)
        self.admin.ok(url, do="code", code="print('never run here')")
        self.assertIn("repository", self.admin.refused(url, do="tests", commit="a" * 40))
        self.admin.ok("/team/money/new", do="repo", repo="https://github.com/me/ingazi")
        self.admin.refused(url, do="review", read="1", data="1", tried="1", review="ok")
        result = {"conclusion": "failure"}

        def github(path):
            return {"sha": "a" * 40} if path.endswith("/commits/aaaaaaa") or path.endswith("/commits/" + "a" * 40) else {"check_runs": [{"name": "tests", "status": "completed", **result}]}
        with mock.patch.object(builder, "_github", side_effect=github):
            self.admin.post(url, do="tests", commit="aaaaaaa")
            self.assertEqual(self.val("SELECT status FROM asks"), "written")
            result["conclusion"] = "success"
            self.admin.post(url, do="tests", commit="aaaaaaa")
            self.assertEqual(self.val("SELECT status FROM asks"), "tested")
            self.admin.refused(url, do="approve", old=PW)
            self.admin.refused(url, do="review", read="1", review="ok")
            self.join("ad2")
            self.change("UPDATE users SET staff='admin' WHERE username='ad2'")
            self.admin.ok(url, do="review", read="1", data="1", tried="1", review="Good")
            self.assertIn("Another administrator", self.admin.refused(url, do="approve", old=PW))
            result["conclusion"] = "failure"
            second = Person(self.app, "ad2", base.NEW)
            second.refused(url, do="approve", old=base.NEW)
            result["conclusion"] = "success"
            second.ok(url, do="approve", old=base.NEW)
            self.assertIn("does not have this code", self.admin.refused(url, do="running"))
            with mock.patch.dict("os.environ", {"RENDER_GIT_COMMIT": "a" * 40}):
                self.admin.ok(url, do="running")
        self.assertEqual(self.val("SELECT status FROM asks"), "live")

    def test_gemini_answers_and_its_key_is_never_shown(self):
        from ingazi import ai
        c, secret = self.app.config, "secret-key-of-the-test"
        self.addCleanup(lambda: c.update(GEMINI_API_KEY="", AI_MODEL=""))
        p = self.join("ge1")
        p.refused("/assistant", question="Hi")
        c.update(GEMINI_API_KEY=secret, AI_MODEL="claude-old-name")
        self.assertIn("goes to Google", p.get("/assistant"))
        said = {"candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}, {"text": "Start with "}, {"text": "one page."}]}}]}
        reply = lambda code, data: mock.Mock(status_code=code, **{"json.return_value": data})
        with mock.patch.object(ai.requests, "post", return_value=reply(200, said)) as sent:
            page = p.post("/assistant", question="How do I write a CV?").get_data(as_text=True)
        self.assertIn("Start with one page.", page)
        self.assertNotIn("hidden", page.split("<main", 1)[1].split("Your question")[0])
        self.assertTrue(sent.call_args[0][0].endswith("/models/gemini-flash-latest:generateContent"))
        self.assertNotIn(secret, sent.call_args[0][0] + json.dumps(sent.call_args[1]["json"]) + page)
        # a full or missing model: the next one answers
        with mock.patch.object(ai.requests, "post", side_effect=[reply(429, {}), reply(404, {}), reply(200, said)]) as sent:
            self.assertIn("Start with one page.", p.post("/assistant", question="Again").get_data(as_text=True))
            self.assertEqual(sent.call_count, 3)
        # a wrong key: one try, the administrator reads why, and nobody reads the key
        bad = reply(401, {"error": {"status": "UNAUTHENTICATED", "message": f"API key {secret} not valid", "details": [{"reason": "ACCESS_TOKEN_TYPE_UNSUPPORTED"}]}})
        with mock.patch.object(ai.requests, "post", return_value=bad) as sent, self.assertLogs("ingazi", "WARNING") as log:
            self.assertEqual(p.refused("/assistant", question="Hello"), "The AI did not answer. Try again later.")
            self.assertEqual(sent.call_count, 1)
            told = self.admin.refused("/assistant", do="test")
            p.refused("/assistant", do="test")
        self.assertIn("does not accept the key", told)
        page = self.admin.get("/assistant")
        self.assertIn("ACCESS_TOKEN_TYPE_UNSUPPORTED", page)
        self.assertNotIn("For administrators", p.get("/assistant"))
        self.assertNotIn(secret, told + page + str(log.output))
        for code, words, wait in ((403, "Your API key was reported as leaked.", "public place"), (400, "User location is not supported for the API use.", "country"), (503, "overloaded", "busy")):
            with mock.patch.object(ai.requests, "post", return_value=reply(code, {"error": {"message": words}})):
                self.assertIn(wait, self.admin.refused("/assistant", do="test"))
        with mock.patch.object(ai.requests, "post", side_effect=ai.requests.ConnectionError(secret)):
            self.assertIn("could not reach", self.admin.refused("/assistant", do="test"))
        with mock.patch.object(ai.requests, "post", return_value=reply(200, said)):
            self.admin.ok("/assistant", do="test")
        self.assertNotIn("failed at", self.admin.get("/assistant"))

    def test_a_key_pasted_with_extra_signs(self):
        from ingazi.ai import clean_key
        for typed in ("AQ.abc-1_2", " AQ.abc-1_2\n", '"AQ.abc-1_2"', "GEMINI_API_KEY=AQ.abc-1_2", "“AQ.abc -1_2”"):
            self.assertEqual(clean_key(typed), "AQ.abc-1_2", typed)

    def test_closing_an_account_keeps_the_bill_and_ends_the_package(self):
        self.pay_with(("waiting", 0, ""))
        p = self.join("cl1")
        plan = self.plan("Work", [self.feature("service")])
        self.launch()
        p.ok("/packages", do="order", price_id=self.val("SELECT MAX(id) FROM plan_prices"), way="pretend")
        self.admin.ok("/team/money/members", do="give", username="cl1", plan_id=plan, why="x")
        p.ok("/my-data", old=base.NEW, sure="1")
        self.assertEqual((self.val("SELECT status FROM subs"), self.val("SELECT COUNT(*) FROM bills")), ("ended", 1))

    def test_erasing_the_demo_keeps_the_decisions(self):
        self.plan("Work", [self.feature("service")])
        self.admin.ok("/team", do="erase", word="ERASE")
        self.assertEqual((self.val("SELECT COUNT(*) FROM plans"), self.val("SELECT COUNT(*) FROM features")), (1, 1))


if __name__ == "__main__":
    unittest.main()
