"""The Trust centre: reports, cases, the ladder of measures, second signatures, appeals and public numbers.

Rules: a report is not proof. A person decides, with a reason. Nobody decides about himself.
Closing an account needs two people. An appeal is read by somebody who did not take part.
"""
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import get_db
from ..helpers import FormError, choice, day, event, hours_later, later, log, notify, now, row_id, staff, text, today
from ..people import snapshot
from ..security import need, same_day_count
from ..ui import a, act, field, form, join, note, page, pill, stack, stats, table
from ..words import LIMITS, OUTCOMES, REASONS, STATES, STEPS

bp = Blueprint("trust", __name__)
KINDS = {"person": "Profile", "post": "Post", "comment": "Answer", "job": "Opportunity", "org": "Organisation", "talk": "Conversation", "circle": "Group", "event": "Event", "course": "Course", "service": "Service", "product": "Market listing", "wish": "Request to buy", "rating": "Rating"}
WHERE = {"post": ("posts", "by_id", "title||' '||body"), "comment": ("comments", "by_id", "body"), "event": ("events", "by_id", "title||' '||about"), "course": ("courses", "by_id", "title||' '||about"), "service": ("services", "user_id", "title||' '||about"), "product": ("products", "user_id", "title||' '||about"), "wish": ("wishes", "user_id", "title||' '||about"), "rating": ("ratings", "user_id", "body")}


def find(kind, target):
    """(person responsible, copy of what was reported)"""
    db, me = get_db(), g.user["id"]
    if kind in WHERE:
        t, by, words = WHERE[kind]
        r = db.one(f"SELECT {by} AS uid,{words} AS words FROM {t} WHERE id=? AND hidden=0", target)
        return (r["uid"], r["words"]) if r else None
    if kind == "person":
        r = db.one("SELECT id,names,username,headline,about FROM users WHERE id=? AND active=1", target)
        return (r["id"], f"{r['names']} (@{r['username']})\n{r['headline']}\n{r['about']}") if r else None
    if kind == "job":
        r = db.one("SELECT by_id,title,pay,duties,link FROM jobs WHERE id=? AND status='published'", target)
        return (r["by_id"], "\n".join((r["title"], r["pay"], r["duties"], r["link"]))) if r else None
    if kind == "org":
        r = db.one("SELECT o.name,o.about,s.user_id FROM orgs o JOIN org_staff s ON s.org_id=o.id AND s.role='admin' WHERE o.id=? AND o.hidden=0 ORDER BY s.user_id LIMIT 1", target)
        return (r["user_id"], f"{r['name']}\n{r['about']}") if r else None
    if kind == "circle":
        r = db.one("SELECT c.name,c.about,p.user_id FROM circles c JOIN circle_people p ON p.circle_id=c.id AND p.role='moderator' WHERE c.id=? AND c.hidden=0 ORDER BY p.user_id LIMIT 1", target)
        return (r["user_id"], f"{r['name']}\n{r['about']}") if r else None
    t = db.one("SELECT * FROM talks WHERE id=? AND (a_id=? OR b_id=?)", target, me, me)  # only a person inside may show it
    if t:
        rows = db.all("SELECT m.body,m.at,u.names FROM messages m JOIN users u ON u.id=m.by_id WHERE m.talk_id=? ORDER BY m.id DESC LIMIT 20", target)[::-1]
        return (t["b_id"] if t["a_id"] == me else t["a_id"], "\n".join(f"{r['at']} {r['names']}: {r['body']}" for r in rows))
    return None


@bp.route("/report/<kind>/<int:target>", methods=["GET", "POST"])
@need()
def report(kind, target):
    db, me = get_db(), g.user
    found = find(kind, target) if kind in KINDS else None
    if not found:
        abort(404)
    uid, copy = found
    if uid == me["id"]:
        raise FormError("You cannot report yourself.")
    if request.method == "POST":
        if same_day_count("reports", "by_id", me["id"]) >= LIMITS["reports_day"]:
            raise FormError("That is the limit for today.")
        reason, danger = choice("reason", REASONS, "reason"), bool(request.form.get("danger"))
        urgent = danger or reason in ("child", "harass", "scam", "fee")
        c = db.one("SELECT * FROM cases WHERE kind=? AND target=? AND user_id=? AND status='open'", kind, target, uid)
        if c and db.one("SELECT 1 AS x FROM reports WHERE case_id=? AND by_id=?", c["id"], me["id"]):
            raise FormError("You already reported this. The Trust centre shows your report.")
        cid = c["id"] if c else db.insert("cases", code="C-" + secrets.token_hex(4).upper(), user_id=uid, reason=reason, kind=kind, target=target, copy=copy[:8000], danger=int(danger), at=now(), due=hours_later(24 if urgent else 120))
        if c and urgent:
            db.update("cases", cid, danger=int(danger or c["danger"]), due=min(c["due"], hours_later(24)))
        code = "T-" + secrets.token_hex(4).upper()
        db.insert("reports", code=code, case_id=cid, by_id=me["id"], reason=reason, body=text("body", "What happened", False, 3000), at=now())
        notify(staff("cases", but=(uid,)), "A report waits" + (": someone may be in danger" if danger else ""), url_for("trust.desk"), "red" if danger else "gold")
        flash(f"Thank you. Your report number is {code}. The other person never learns who reported.", "green")
        return redirect(url_for("trust.mine"))
    return page("Report: " + KINDS[kind], note("In danger now? Call 112. Child Help Line 116. Isange One Stop Centre 3029.", "red"), dict(block="text", title="You report this", body=copy[:600] + ("…" if len(copy) > 600 else "")),
                form("What is wrong?", url_for("trust.report", kind=kind, target=target), [field("reason", "Reason", "select", options=[("", "Choose")] + list(REASONS.items())), field("body", "What happened", "textarea", False), field("danger", "Someone may be in danger", "checkbox", False)], "Send", open=True, tone="red", note="A person reads every report. Many reports do not make a person guilty: only evidence does." + (" The last 20 messages go to the moderator with this report." if kind == "talk" else "")))


# ---------- measures ----------
def set_hidden(c, on):
    """Hides or shows the content of a case again."""
    db, kind, target = get_db(), c["kind"], c["target"]
    if kind in WHERE:
        db.run(f"UPDATE {WHERE[kind][0]} SET hidden=? WHERE id=? AND hidden=?", int(on), target, int(not on))
    elif kind == "job":
        db.update("jobs", target, status="removed" if on else "published", review=("Case " + c["code"]) if on else "")
    elif kind in ("org", "circle"):
        db.update("orgs" if kind == "org" else "circles", target, hidden=int(on))
    elif kind == "talk":
        db.run("UPDATE messages SET hidden=? WHERE talk_id=? AND by_id=? AND hidden=?", int(on), target, c["user_id"], int(not on))
    elif on:
        u = db.one("SELECT * FROM users WHERE id=?", c["user_id"])
        snapshot(u)
        db.update("users", u["id"], headline="", about="")


def set_state(uid, step, until):
    db = get_db()
    state = {3: "paused", 4: "restricted", 5: "closed"}.get(step)
    if state:
        db.update("users", uid, state=state, state_until="" if step == 5 else until + " 23:59")


def tell(c, step):
    get_db().add("notifications", user_id=c["user_id"], title=f"Decision {c['code']}: {STEPS[step][0]}. Read the reason and how to appeal", link=url_for("trust.mine"), tone="red" if step > 2 else "gold", at=now())
    notify([r["by_id"] for r in get_db().all("SELECT by_id FROM reports WHERE case_id=?", c["id"])], "Your report has an answer", url_for("trust.mine"), "green")


@bp.route("/trust/desk", methods=["GET", "POST"])
@need("cases")
def desk():
    db, me = get_db(), g.user
    if request.method == "POST":
        c = db.one("SELECT * FROM cases WHERE id=?", row_id("id", "case", "SELECT 1 AS x FROM cases WHERE id=? AND user_id<>?", me["id"]))
        if db.one("SELECT 1 AS x FROM reports WHERE case_id=? AND by_id=?", c["id"], me["id"]):
            raise FormError("You reported this yourself. Another moderator must decide.")
        raw = choice("step", [str(k) for k in STEPS], "measure")
        step, what, evidence = int(raw), text("what", "What happened", limit=2000), text("evidence", "Evidence", limit=3000)
        until = day("until", "Last day", required=step in (3, 4))
        if step in (3, 4) and not today() < until <= later(90):
            raise FormError("The last day must be between tomorrow and 90 days from now.")
        status = "second" if step == 5 else "decided"
        if not db.move("cases", c["id"], "open", status, step=step, what=what, evidence=evidence, until=until if step in (3, 4) else "", by_id=me["id"], decided_at="" if step == 5 else now()):
            raise FormError("This case is already decided.")
        log(f"Case {c['code']}: step {step}", what[:200])
        if step == 5:
            db.update("users", c["user_id"], state="restricted", state_until=later(7) + " 23:59")
            notify(staff("close", but=(me["id"], c["user_id"])), "Closing an account needs your second signature", url_for("trust.second"), "red")
            flash("Sent for a second signature. Until then the account can only read, for at most 7 days.", "gold")
        else:
            if step >= 2:
                set_hidden(c, True)
            set_state(c["user_id"], step, until)
            tell(c, step)
            flash("Decided. The person reads the reason.", "green")
        return redirect(url_for("trust.desk"))
    blocks = []
    for c in db.all("SELECT c.*,u.names,u.username,u.joined_at,u.state FROM cases c JOIN users u ON u.id=c.user_id WHERE c.status='open' AND c.user_id<>? ORDER BY c.danger DESC, c.due LIMIT 25", me["id"]):
        said = db.all("SELECT reason,body,at FROM reports WHERE case_id=? ORDER BY id", c["id"])
        before = db.all("SELECT code,step,reason FROM cases WHERE user_id=? AND status='decided' AND step>0 ORDER BY id DESC LIMIT 5", c["user_id"])
        odd = db.all("SELECT what,at FROM security_events WHERE user_id=? AND (what LIKE 'Names changed%' OR what LIKE '%photo%' OR what LIKE '%attack%' OR what LIKE '%recover%') AND at>=? ORDER BY id DESC LIMIT 4", c["user_id"], later(-30))
        blocks += [dict(block="heading", text=f"{c['code']} · {KINDS[c['kind']]} of {c['names']}", link=""), note("Someone may be in danger. Read this first.", "red") if c["danger"] else None,
                   note("Was the account attacked? Look first: " + "; ".join(f"{e['what']} ({e['at'][:10]})" for e in odd) + ". If yes, it is not the fault of the member: choose 'No measure' and send the person to recovery.", "gold") if odd else None,
                   dict(block="text", title="Copy of what was reported", body=c["copy"]), table("Reports", ["Reason", "Words"], [[REASONS[r["reason"]], r["body"] or "–"] for r in said]), table("Earlier decisions", ["", ""], [[r["code"], STEPS[r["step"]][0]] for r in before]) if before else None,
                   form("Decide " + c["code"], url_for("trust.desk"), [field("id", "", "hidden", value=c["id"]), field("step", "The smallest measure that stops the harm", "select", options=[("", "Choose")] + [(k, f"{k}. {v[0]}") for k, v in STEPS.items()]), field("until", "Last day of the pause or restriction", "date", False), field("what", "What happened, in words the person understands", "textarea"), field("evidence", "The evidence", "textarea", help="What you saw yourself, not how many people reported.")], "Decide", tone="red")]
    return page("Reports", note("Answer before the day shown. A report is an allegation. Say the rule, the evidence, and choose the smallest step.", "blue"), *blocks, None if blocks else note("No report waits.", "green"))


@bp.route("/trust/second", methods=["GET", "POST"])
@need("close")
def second():
    db, me = get_db(), g.user
    if request.method == "POST":
        c = db.one("SELECT * FROM cases WHERE id=?", row_id("id", "case", "SELECT 1 AS x FROM cases WHERE id=? AND status='second' AND by_id<>? AND user_id<>?", me["id"], me["id"]))
        if choice("do", ("yes", "no")) == "yes":
            db.move("cases", c["id"], "second", "decided", second_id=me["id"], decided_at=now())
            set_hidden(c, True)
            set_state(c["user_id"], 5, "")
            db.run("UPDATE jobs SET status='closed' WHERE by_id=? AND status='published'", c["user_id"])
            tell(c, 5)
        else:
            db.move("cases", c["id"], "second", "open", step=0, evidence=c["evidence"] + "\n\nNot signed: " + text("words", "Why not", limit=800), second_id=None, by_id=None, due=hours_later(48))
            db.update("users", c["user_id"], state="normal", state_until="")
        log(f"Case {c['code']}: second signature {request.form['do']}")
        return redirect(url_for("trust.second"))
    rows = db.all("SELECT c.*,u.names,m.names AS by_name FROM cases c JOIN users u ON u.id=c.user_id JOIN users m ON m.id=c.by_id WHERE c.status='second' AND c.by_id<>? AND c.user_id<>? ORDER BY c.id", me["id"], me["id"])
    blocks = []
    for c in rows:
        blocks += [dict(block="heading", text=f"{c['code']}: close the account of {c['names']}?", link=""), table("", ["", ""], [["Moderator", c["by_name"]], ["What happened", c["what"]], ["Evidence", c["evidence"]]]), dict(block="text", title="Copy of what was reported", body=c["copy"]), form("Second signature", url_for("trust.second"), [field("id", "", "hidden", value=c["id"]), field("do", "Decision", "select", options=[("", "Choose"), ("yes", "I read the evidence and I agree"), ("no", "I do not agree: open the case again")]), field("words", "Why not", "textarea", False)], "Sign", open=True, tone="red")]
    return page("Second signatures", *blocks, None if blocks else note("Nothing waits for a second signature.", "green"))


# ---------- the person's own side ----------
@bp.route("/trust", methods=["GET", "POST"])
@need()
def mine():
    """Answers six questions: what happened, what can I do, what is the evidence, how do I appeal, when do I hear, and how do I take my data."""
    db, me = get_db(), g.user
    if request.method == "POST":
        c = db.one("SELECT * FROM cases WHERE id=?", row_id("id", "decision", "SELECT 1 AS x FROM cases WHERE id=? AND user_id=? AND status='decided' AND step>0", me["id"]))
        if db.one("SELECT 1 AS x FROM appeals WHERE case_id=?", c["id"]):
            raise FormError("You already appealed this decision.")
        db.insert("appeals", case_id=c["id"], body=text("body", "Your words", limit=5000), at=now(), due=hours_later(120))
        notify(staff("appeals", but=(c["by_id"], c["second_id"], me["id"])), "An appeal waits", url_for("trust.appeals"), "gold")
        flash("Your appeal is sent. Somebody who did not take part in the decision reads it.", "green")
        return redirect(url_for("trust.mine"))
    cases = db.all("SELECT * FROM cases WHERE user_id=? AND (status='decided' OR status='second') ORDER BY id DESC", me["id"])
    blocks = []
    for c in cases:
        ap = db.one("SELECT * FROM appeals WHERE case_id=?", c["id"])
        if not c["step"] and not ap:
            continue
        if c["status"] == "second":
            blocks.append(note(f"Decision {c['code']} is not finished: a second person must still read it. Until {me['state_until'][:10]} you can read, take your data and prepare your words.", "gold"))
            continue
        blocks += [dict(block="heading", text=f"Decision {c['code']}", link=""), dict(block="ladder", title="The measure", steps=[(STEPS[k][0], k <= c["step"]) for k in range(1, 6)], at=c["step"]),
                   table("", ["", ""], [["What happened", c["what"]], ["The rule", REASONS[c["reason"]]], ["The evidence", c["evidence"]], ["What you can still do", STEPS[c["step"]][1]], *([["Last day", c["until"]]] if c["until"] else []), ["Decided on", c["decided_at"]]]),
                   dict(block="text", title="What was reported", body=c["copy"][:1500]),
                   note(join("Your appeal:", pill(ap["status"]), (OUTCOMES[ap["status"]] + ".") if ap["status"] in OUTCOMES else f"You receive an answer before {ap['due']}.", ap["answer"]), "green" if ap["status"] == "reversed" else "gold") if ap else form("Appeal", url_for("trust.mine"), [field("id", "", "hidden", value=c["id"]), field("body", "Why is the decision wrong? Add facts or links.", "textarea", help="If somebody else used your account, say it and open My safety.")], "Send", tone="green")]
    sent = db.all("SELECT r.*,c.status,c.step,c.due FROM reports r JOIN cases c ON c.id=r.case_id WHERE r.by_id=? ORDER BY r.id DESC LIMIT 30", me["id"])
    state = {"normal": note("Your account is in good order.", "green"), "protected": note(f"Your account is protected after an attack until {me['state_until']}. This is not a punishment.", "gold")}.get(me["state"], note(f"Your account: {STATES[me['state']].lower()}" + (f" until {me['state_until'][:10]}" if me["state_until"] else "") + ". The reason is below.", "red"))
    return page("Trust centre", state, *blocks, table("My reports", ["Report", "Answer"], [[stack(r["code"], REASONS[r["reason"]]), "Waiting until " + r["due"] if r["status"] != "decided" else "We found no broken rule" if not r["step"] else "We took a measure"] for r in sent], "You reported nothing."), note(join(a("My safety", "safety.index"), a("Download my data or close my account", "safety.data"), a("The rules", "home.rules")), "blue"))


@bp.route("/trust/appeals", methods=["GET", "POST"])
@need("appeals")
def appeals():
    db, me = get_db(), g.user
    free = "p.status='open' AND c.user_id<>? AND COALESCE(c.by_id,0)<>? AND COALESCE(c.second_id,0)<>?"
    if request.method == "POST":
        p = db.one(f"SELECT p.*,c.user_id,c.step,c.code,c.kind,c.target,c.id AS cid FROM appeals p JOIN cases c ON c.id=p.case_id WHERE p.id=? AND {free}", row_id("id", "appeal", "SELECT 1 AS x FROM appeals WHERE id=?"), *[me["id"]] * 3)
        if not p:
            raise FormError("Another reviewer must read this one, because you took part in the decision.")
        out, answer = choice("status", OUTCOMES, "outcome"), text("answer", "Reasons", limit=3000)
        if out == "modified":
            step = int(choice("step", [str(k) for k in range(1, p["step"])], "smaller measure"))
            until = day("until", "Last day", required=step in (3, 4))
        c = dict(code=p["code"], kind=p["kind"], target=p["target"], user_id=p["user_id"])
        if out != "upheld":
            db.update("users", p["user_id"], state="normal", state_until="")
            if out == "reversed":
                if p["step"] >= 2 and p["kind"] != "person":
                    set_hidden(c, False)
                db.update("cases", p["cid"], step=0)
            else:
                set_state(p["user_id"], step, until)
                if step < 2 <= p["step"] and p["kind"] != "person":
                    set_hidden(c, False)
                db.update("cases", p["cid"], step=step, until=until if step in (3, 4) else "")
        db.update("appeals", p["id"], status=out, by_id=me["id"], answer=answer, answered_at=now())
        db.add("notifications", user_id=p["user_id"], title=f"Your appeal: {OUTCOMES[out]}." + (" We are sorry." if out == "reversed" else ""), link=url_for("trust.mine"), tone="green" if out != "upheld" else "gold", at=now())
        log(f"Appeal of case {p['code']}: {out}", answer[:200])
        return redirect(url_for("trust.appeals"))
    blocks = []
    for p in db.all(f"SELECT p.*,c.code,c.step,c.what,c.evidence,c.copy,c.reason,u.names FROM appeals p JOIN cases c ON c.id=p.case_id JOIN users u ON u.id=c.user_id WHERE {free} ORDER BY p.due", *[me["id"]] * 3):
        blocks += [dict(block="heading", text=f"{p['code']} · {p['names']}", link=""), dict(block="text", title="The appeal", body=p["body"]), table("The decision", ["", ""], [["Measure", STEPS[p["step"]][0]], ["Rule", REASONS[p["reason"]]], ["What happened", p["what"]], ["Evidence", p["evidence"]], ["Answer before", p["due"]]]), dict(block="text", title="Copy of what was reported", body=p["copy"][:3000]),
                   form("Answer", url_for("trust.appeals"), [field("id", "", "hidden", value=p["id"]), field("status", "Outcome", "select", options=[("", "Choose")] + list(OUTCOMES.items())), field("step", "Smaller measure, when you reduce it", "select", False, options=[("", "–")] + [(k, STEPS[k][0]) for k in range(1, p["step"])]), field("until", "New last day", "date", False), field("answer", "Your reasons, for the person", "textarea")], "Answer", tone="green")]
    return page("Appeals", *blocks, None if blocks else note("No appeal waits for you.", "green"))


# ---------- public numbers ----------
@bp.get("/trust/numbers")
def numbers():
    db = get_db()
    n = lambda sql, *p: db.val("SELECT COUNT(*) FROM " + sql, *p) or 0
    hours = lambda rows, a_, b_: sorted((_min(r[b_]) - _min(r[a_])) / 60 for r in rows if r[a_] and r[b_])
    mid = lambda v: f"{v[len(v) // 2]:.0f} hours" if v else "–"
    from datetime import datetime
    _min = lambda s: datetime.strptime(s[:16], "%Y-%m-%d %H:%M").timestamp() / 60
    decided = db.all("SELECT at,decided_at FROM cases WHERE status='decided' AND decided_at<>''")
    answered = db.all("SELECT at,answered_at FROM appeals WHERE status<>'open'")
    changed, total = n("appeals WHERE status IN ('modified','reversed')"), len(answered)
    steps = {r["step"]: r["n"] for r in db.all("SELECT step,COUNT(*) AS n FROM cases WHERE status='decided' GROUP BY step")}
    rec = {r["status"]: r["n"] for r in db.all("SELECT status,COUNT(*) AS n FROM recoveries GROUP BY status")}
    return page("How we decide", note("These numbers count themselves from the cases. No person can write them by hand, and they contain no names.", "green"),
                stats(("Reports", n("reports"), "blue"), ("Cases decided", len(decided), "green"), ("Middle time to a decision", mid(hours(decided, "at", "decided_at")), "gold"), ("Late cases now", n("cases WHERE status='open' AND due<?", now()), "red")),
                table("Measures", ["Step", "Cases"], [[f"{k}. {v[0]}", steps.get(k, 0)] for k, v in STEPS.items()]),
                stats(("Appeals answered", total, "blue"), ("Decisions we changed", f"{changed} of {total}", "gold"), ("Middle time to an answer", mid(hours(answered, "at", "answered_at")), "green")),
                stats(("Recovery cases", sum(rec.values()), "blue"), ("Accounts opened again", rec.get("done", 0), "green"), ("Stopped by the owner", rec.get("stopped", 0), "gold"), ("Waiting", rec.get("open", 0) + rec.get("ready", 0), "orange")),
                stats(("Organisations confirmed", n("orgs WHERE status='confirmed'"), "green"), ("Opportunities sent back or removed", n("jobs WHERE status IN ('needs_changes','removed')"), "red")),
                note(join("Read", a("the rules", "home.rules")), "blue"))
