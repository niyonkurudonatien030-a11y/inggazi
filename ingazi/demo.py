"""Invented people and organisations, so that every page can be tried. Erase them in Team > Erase the demo."""
from werkzeug.security import generate_password_hash

from .helpers import hours_later, later, now, today
from .keys import same_shape

KEY = "inka amata ubuki inzuki umugati soko inzira ikiraro umugezi ikiyaga umusozi igiti"
P = [  # username, names, purpose, place, headline, team roles, about
    ("aline", "Aline Uwera", "student", "Kigali", "Electronics student who builds sensors for farms", "", "I study electronics and I learn best with my hands. My soil sensor has run in a field for four months."),
    ("eric", "Eric Habimana", "professional", "Kigali", "Network engineer, fibre and radio links", "", "Nine years of fibre, towers and rain. I answer students who show me what they tried first."),
    ("diane", "Diane Mukamana", "researcher", "Huye", "Researcher in water and soils", "", "I measure water on terraces and publish the data with the paper."),
    ("patrick", "Patrick Niyonzima", "maker", "Musanze", "I make spare parts from scrap metal", "", "Welder for 14 years. I teach two apprentices every year."),
    ("claudine", "Claudine Ingabire", "employer", "Kigali", "Hiring manager at Umurongo Networks (demo)", "", "I read every application myself."),
    ("jean", "Jean Bosco Nshuti", "professional", "Rubavu", "Solar technician, 60 homes installed", "", "I install, repair and explain."),
    ("solange", "Solange Iradukunda", "student", "Huye", "Final-year student in agricultural engineering", "", "Looking for a farm that wants to test drip irrigation."),
    ("samuel", "Samuel Gatete", "investor", "Kigali", "I invest in small workshops that already sell", "", "Small amounts, written agreements, no hurry."),
    ("yvonne", "Yvonne Nyiramana", "researcher", "Kigali", "Kinyarwanda language and speech technology", "", "I collect voices with consent and share the method."),
    ("olivier", "Olivier Mugabo", "professional", "Kigali", "Python teacher and web developer", "", "I write courses for people who learn on a phone."),
    ("esther", "Esther Uwamahoro", "client", "Bugesera", "Dairy farmer with 12 cows", "", "I look for people who repair milk coolers."),
    ("kevin", "Kevin Ishimwe", "student", "Kigali", "Telecommunication student, radio and antennas", "", "Building a low-cost antenna analyser."),
    ("josiane", "Josiane Umuhoza", "professional", "Kigali", "Accountant for cooperatives", "", "Clear books make calm meetings."),
    ("david", "David Rukundo", "maker", "Kigali", "Furniture from banana fibre and eucalyptus", "", "Design that a village workshop can repair."),
    ("mod1", "Grace Mutesi", "professional", "Kigali", "Ingazi team", "moderator", ""), ("mod2", "Felix Ndahiro", "professional", "Kigali", "Ingazi team", "moderator", ""),
    ("senior", "Immaculee Kayitesi", "professional", "Kigali", "Ingazi team", "senior", ""), ("helper", "Theo Bizimana", "professional", "Kigali", "Ingazi team", "support", ""),
    ("checker", "Rose Mukeshimana", "professional", "Kigali", "Ingazi team", "checker", ""), ("seller", "Best Offers", "client", "", "Easy money for everyone", "", "")]


def add_demo(db, password):
    secret, u = generate_password_hash(password), {}
    key = generate_password_hash(same_shape(KEY))
    for i, (name, names, purpose, place, head, staff, about) in enumerate(P):
        u[name] = db.insert("users", username=name, names=names, password_hash=secret, is_demo=1, purpose=purpose, place=place, headline=head, about=about, staff=staff, joined_at=f"{later(-300 + i * 7)} 09:00", agreed_at=now(), key_hash=key, key_at=now(), door="public" if i < 6 else "members", show_visits=int(i < 8), open_to="Internship in electronics or telecommunication from June 2027" if name == "aline" else "", open_who="members" if name == "aline" else "nobody")
    link = lambda a, b, r, s="linked", w="": db.insert("links", a_id=u[a], b_id=u[b], relation=r, status=s, words=w, at=f"{later(-20)} 10:00")
    for a, b, r in [("aline", "eric", "learn"), ("aline", "solange", "classmate"), ("aline", "kevin", "classmate"), ("aline", "olivier", "teacher"), ("eric", "claudine", "colleague"), ("diane", "solange", "teacher"), ("diane", "yvonne", "coauthor"), ("patrick", "jean", "project"), ("jean", "esther", "client"), ("samuel", "patrick", "investor"), ("olivier", "yvonne", "project"), ("kevin", "eric", "met"), ("david", "patrick", "project"), ("josiane", "esther", "client")]:
        link(a, b, r)
    link("diane", "aline", "project", "asked", "Your soil sensor could help our terraces study.")
    link("jean", "aline", "met", "asked")
    db.update("links", link("aline", "david", "met", "slept"), slept_at=now(), last_touch=f"{later(-95)} 10:00")
    for a, b in (("aline", "eric"), ("aline", "solange"), ("kevin", "aline"), ("kevin", "eric")):
        db.add("trusted", user_id=u[a], friend_id=u[b])

    org = lambda name, kind, about, admin, status="confirmed", place="Kigali", **k: (lambda oid: (db.add("org_staff", org_id=oid, user_id=u[admin], role="admin"), oid)[1])(db.insert("orgs", name=name, kind=kind, about=about, place=place, status=status, at=now(), checked_by=u["checker"] if status == "confirmed" else None, checked_at=now() if status == "confirmed" else "", **k))
    net = org("Umurongo Networks (demo)", "company", "We build and repair fibre and radio links for schools, clinics and small towns.", "claudine", size="38")
    uni = org("Huye Institute of Technology (demo)", "school", "Teaching and research in engineering and agriculture.", "diane", place="Huye", size="900")
    lab = org("Amazi Research Lab (demo)", "research", "Open data about water, soil and terraces.", "diane", place="Huye", size="11")
    shop = org("Musanze Metal Workshop (demo)", "startup", "Spare parts for pumps, mills and bicycles.", "patrick", "asked", "Musanze", proof="Registered with the district. We can send photos of the workshop and you can call the sector office.")
    db.add("org_staff", org_id=net, user_id=u["eric"], role="recruiter")

    item = lambda who, kind, title, body="", **k: db.insert("items", user_id=u[who], kind=kind, title=title, body=body, **k)
    ok = dict(status="confirmed", checked_at=now())
    i1 = item("aline", "project", "Soil moisture sensor with solar power (demo)", "ESP32, 3 sensors, one small panel. 124 days without a visit. Error against the oven method: 4%.", starts=later(-200), ends=later(-30))
    i2 = item("aline", "study", "Bachelor in Electronics", "", org_id=uni, starts=later(-700), checked_by=u["diane"], **ok)
    i3 = item("eric", "work", "Network engineer", "Planned 210 km of fibre. Response time after a cut went from 9 hours to 4.", org_id=net, starts=later(-1500), checked_by=u["claudine"], **ok)
    item("eric", "certificate", "Fibre splicing certificate", place="Training centre", starts=later(-900), ends=later(-895))
    i5 = item("diane", "publication", "Water that stays: 40 terraces in two seasons (demo)", "Open data and method included.", starts=later(-400), ends=later(-390), org_id=lab)
    i6 = item("patrick", "project", "Pump handle from scrap steel (demo)", "Costs RWF 6,500. 31 pumps repaired in Musanze.", starts=later(-160), ends=later(-100))
    item("solange", "study", "Bachelor in Agricultural Engineering", "", org_id=uni, starts=later(-1200), status="asked")
    item("kevin", "project", "Antenna analyser for students (demo)", "Works from 1 to 60 MHz.", starts=later(-90))
    item("jean", "volunteer", "Solar light for two village libraries", place="Rubavu", starts=later(-300), ends=later(-280))

    def skill(who, name, *proofs):
        sid = db.insert("skills", user_id=u[who], name=name)
        for kind, by, it, words in proofs:
            db.insert("proofs", skill_id=sid, kind=kind, by_id=u.get(by), item_id=it, words=words, at=now())
    skill("aline", "Soldering", ("item", None, i1, ""), ("person", "eric", None, "I opened her sensor box after four months in the rain. Every joint was clean."))
    skill("aline", "Microcontrollers", ("item", None, i1, ""))
    skill("aline", "Technical writing")
    skill("eric", "Fibre networks", ("item", None, i3, ""), ("org", "claudine", i3, ""))
    skill("eric", "Radio links")
    skill("diane", "Field measurement", ("item", None, i5, ""), ("person", "yvonne", None, "We collected data together for two seasons, and her notebook had no empty day."))
    skill("patrick", "Welding", ("item", None, i6, ""), ("person", "jean", None, "He made the frame of my solar trolley. It still carries 80 kg."))
    skill("kevin", "Soldering"); skill("kevin", "Antennas"); skill("olivier", "Python"); skill("jean", "Solar installation"); skill("solange", "Drip irrigation")
    db.insert("letters", user_id=u["aline"], by_id=u["eric"], relation="I guided her project", body="Aline asked for help only after she had measured the problem twice. When my own answer was wrong, she showed me politely and with a graph. The sensor now works better than my first plan.", status="shown", at=now())
    db.insert("letters", user_id=u["kevin"], by_id=u["aline"], relation="We built the analyser in one semester", status="asked", at=now())

    def post(who, kind, body, title="", topics="", hours=1, **k):
        return db.insert("posts", by_id=u[who], kind=kind, title=title, body=body, topics=topics, at=hours_later(-hours), **{"door": "members", **k})
    p1 = post("patrick", "failure", "I sold 12 pump handles that were too thin. Five came back broken. I paid the farmers again and now I test each handle with 60 kg for one hour before it leaves the workshop.", "Twelve handles, five broken", "metal repair", 30, door="public")
    p2 = post("eric", "lesson", "A cable does not break where it is weak. It breaks where nobody looks. We now walk 5 km of line every Friday, and cuts went from 11 to 4 in three months.", "", "fibre networks", 20, door="public")
    post("claudine", "update", "We open two internships in January. The pay is in the announcement, and every person receives an answer before the date we promise.", "", "internship networks", 9, org_id=net, disclose="own")
    p4 = post("solange", "question", "Who has a field of 10 by 10 metres near Huye where I can test drip irrigation until March? You keep the harvest and the data.", "", "water farming", 6)
    post("diane", "research", "Forty terraces, two seasons. Where grass strips were kept, the soil held 18% more water after a dry week (our own data, 2025 to 2026). The table and the method are in the link.", "Grass strips and water", "water soil", 16, link="https://example.org/terraces", door="public")
    post("olivier", "poll", "Which lesson should I write next for people who learn Python on a phone?", "", "python teaching", 5, choices="Files and folders\nReading errors\nA small website", closes_on=later(6))
    post("yvonne", "article", "When we record a voice, we take something from a person. So first we explain, in Kinyarwanda, what we will do with it. Then we ask. Then we ask again after one day.\n\nIn our last project 9 of 120 people said no on the second day. That is not a loss. That is the proof that the first yes was real.\n\nOur form has only six sentences. You can copy it.", "Ask twice before you record", "language kinyarwanda", 26, door="public")
    post("samuel", "update", "I put RWF 2,000,000 into a workshop last year and I may lose it. I write the numbers here every three months, good or bad.", "", "investment", 12, disclose="invest")
    post("aline", "work", "The solar sensor is 124 days old today. One problem: ants like the box. Does anybody know a paint that they do not?", "", "sensors farming", 3)
    for pid, who, body in ((p1, "jean", "Thank you for writing the number. I will test my brackets in the same way."), (p1, "david", "Would a curved handle need less steel? I can draw one."), (p4, "esther", "I am in Bugesera, not Huye, but I have the land if you can travel."), (p2, "aline", "Do you walk with a map or with a phone?")):
        db.insert("comments", post_id=pid, by_id=u[who], body=body, at=hours_later(-2))
    for pid, who, kind in ((p1, "jean", "learned"), (p1, "eric", "useful"), (p1, "david", "learned"), (p2, "aline", "useful"), (p2, "kevin", "learned"), (p4, "diane", "useful")):
        db.add("reacts", post_id=pid, user_id=u[who], kind=kind)
    for who, words in (("aline", "farming sensors water"), ("solange", "water farming")):
        for w in words.split():
            db.add("follows", user_id=u[who], kind="topic", target=w)
    db.add("follows", user_id=u["aline"], kind="org", target=str(net)); db.add("follows", user_id=u["aline"], kind="person", target=str(u["patrick"]))

    job = lambda oid, who, kind, title, pay, **k: db.insert("jobs", org_id=oid, by_id=u[who], kind=kind, title=title, pay=pay, at=now(), **{"place": "Kigali", "remote": "onsite", "stages": "1. We read your words. 2. A talk of 30 minutes. 3. A small practical test.", "answer_days": 14, "closes_on": later(25), "status": "published", **k})
    j1 = job(net, "claudine", "internship", "Intern, fibre and radio links (demo)", "RWF 120,000 each month, and transport", duties="You join the repair team three days a week. You measure, write down, and repair with a technician. At the end you write one page that helps the next intern.", skills="Soldering, Radio links, Technical writing")
    job(net, "claudine", "job", "Field technician, Northern Province (demo)", "RWF 280,000 to 340,000 each month", place="Musanze", duties="Install and repair links for schools and clinics. A driving licence helps but is not needed.", skills="Fibre networks, Climbing")
    job(lab, "diane", "research", "Two field assistants for a water study (demo)", "RWF 8,000 each day, 40 days", place="Huye", duties="Measure soil water on 40 terraces, twice each week, and write every number.", skills="Field measurement")
    job(uni, "diane", "scholarship", "Scholarship for women in agricultural engineering (demo)", "Fees and RWF 60,000 each month for 9 months", place="Huye", remote="hybrid", duties="For students who already built or tested something in a field.", skills="")
    job(shop, "patrick", "cofounder", "Partner for sales of spare parts (demo)", "30% of the profit, no salary in the first 6 months", place="Musanze", duties="Visit cooperatives, write orders, and tell me the truth about my prices.", status="submitted")
    old = job(net, "claudine", "job", "Office assistant (demo)", "RWF 180,000 each month", duties="Papers and calls.", closes_on=later(-30), status="closed")
    db.insert("applies", job_id=old, user_id=u["josiane"], letter="I kept the books of three cooperatives.", status="declined", reason="We needed somebody every day, and you can come two days. Your accounts test was the best one.", at=f"{later(-40)} 10:00", answered_at=f"{later(-24)} 10:00")
    db.insert("applies", job_id=j1, user_id=u["kevin"], letter="I built an antenna analyser and I want to see real towers. I can start on 5 January.", at=now())
    db.insert("job_alerts", user_id=u["aline"], words="intern", kind="")

    t = db.insert("talks", a_id=u["aline"], b_id=u["eric"], status="open", at=now(), last_at=hours_later(-1), a_seen=hours_later(-3), b_seen=now())
    for who, body, h in (("aline", "Good morning. My receiver loses the signal when it rains. I attach nothing, I only want to know where to look first.", 5), ("eric", "Look at the connector first, not the radio. Water enters there. Tell me what you find, with a photo.", 4), ("eric", "And write the number before and after. Then you will not need me next time.", 1)):
        db.insert("messages", talk_id=t, by_id=u[who], body=body, at=hours_later(-h))
    from .rules import signs
    bad = "Hello dear, we selected you for a job abroad. Pay first a registration fee of 50,000 with momo and contact me on WhatsApp today."
    t2 = db.insert("talks", a_id=u["seller"], b_id=u["solange"], status="asked", at=now(), last_at=now(), a_seen=now())
    db.insert("messages", talk_id=t2, by_id=u["seller"], body=bad, at=now(), flags="; ".join(signs(bad)))

    # a week of talking that needs one more day
    from .bonds import start_week
    t3 = db.insert("talks", a_id=u["aline"], b_id=u["yvonne"], status="open", at=f"{later(-2)} 09:00", last_at=f"{later(-1)} 18:10", a_seen=now(), b_seen=now())
    start_week({"id": t3}, f"{later(-2)} 09:00")
    for who, body, d, h in (("aline", "Good morning Yvonne. I read your article about recording voices, and I want to add spoken Kinyarwanda to my soil sensor.", 2, "09:00"), ("yvonne", "Good morning Aline. Start with ten short sentences that a farmer really needs, and ask two people to read them.", 2, "12:30"), ("aline", "I wrote the ten sentences last night. The longest one has nine words. Is that too long for a small speaker?", 1, "17:40"), ("yvonne", "Nine is fine if the first word says what to do. Send me the list and I will read it on Sunday.", 1, "18:10")):
        db.insert("messages", talk_id=t3, by_id=u[who], body=body, at=f"{later(-d)} {h}", words=len(body.split()))

    c1 = db.insert("circles", name="Repair before you buy (demo)", about="People who repair machines, radios, pumps and phones.", rules="Say what is broken, what you measured and what you tried.", at=now())
    c2 = db.insert("circles", name="Young engineers of Rwanda (demo)", about="Students who build. Show something every month.", door="ask", at=now())
    for c, who, role in ((c1, "patrick", "moderator"), (c1, "jean", "member"), (c1, "aline", "member"), (c1, "david", "member"), (c2, "aline", "moderator"), (c2, "kevin", "member"), (c2, "solange", "asked")):
        db.add("circle_people", circle_id=c, user_id=u[who], role=role)
    post("jean", "question", "An inverter of 1 kVA clicks but gives no light. The battery has 12.4 volts. Where do I look next?", "", "repair solar", 8, circle_id=c1)
    e = db.insert("events", by_id=u["olivier"], title="Write your first Python program on a phone (demo)", about="Two hours. Bring a phone and a question. We start from nothing.", starts_at=f"{later(9)} 14:00", ends_at=f"{later(9)} 16:00", place="Kigali Public Library", door="public", at=now())
    for who in ("olivier", "kevin", "aline"):
        db.add("goers", event_id=e, user_id=u[who])
    co = db.insert("courses", by_id=u["olivier"], title="Python on a phone: the first steps (demo)", about="Four short lessons. After them you can write a program that answers a question.", skill="Python", hours=6, status="open", at=now())
    for title, body, q, ch, n in (("Variables", "A variable is a name for a value.\n\nprice = 500\nloaves = 3\nprint(price * loaves)\n\nThe computer reads from top to bottom.", "What does this program print?", "1500\n5003\nprice", 0), ("Decisions", "if loaves > 10:\n    print('Bake tomorrow')\nelse:\n    print('Bake today')\n\nThe space at the start of a line has a meaning.", "There are 4 loaves. What is printed?", "Bake tomorrow\nBake today\nNothing", 1)):
        db.insert("lessons", course_id=co, title=title, body=body, question=q, choices=ch, correct=n)
    s = db.insert("services", user_id=u["jean"], title="I repair inverters and solar systems (demo)", about="I come, I measure, I tell you the price before I open anything. I do not sell new systems.", price="RWF 10,000 for the visit, then an agreed price", place="Rubavu and Musanze", at=now())
    db.insert("orders", service_id=s, client_id=u["esther"], body="The milk cooler stops at night.", status="done", at=now(), review="He found a loose wire in 20 minutes and did not invent a bigger problem.", again="yes", reply="Thank you. Please keep the cable away from the door.")
    db.insert("services", user_id=u["josiane"], title="Monthly books for cooperatives (demo)", about="I keep the books and explain them to all members in one meeting.", price="RWF 60,000 each month", place="Kigali and online", at=now())

    # market: farm produce, goods and services from real-looking sellers, already approved by the checker
    for who, kind, title, about, price, unit, district, sector in (
            ("josiane", "agriculture", "Irish potatoes, Kinigi (demo)", "Fresh from the cooperative, sorted by size. Delivery to Musanze town on Tuesdays and Fridays.", 450, "kg", "Musanze", "Kinigi"),
            ("josiane", "agriculture", "Fresh milk, cooled (demo)", "Milk cooled to 4 degrees within two hours of milking. Tested at the collection centre every morning.", 400, "litre", "Nyagatare", "Rwimiyaga"),
            ("eric", "service", "Repair of solar home systems (demo)", "Batteries, charge controllers and wiring. I explain what failed and give a written price before I start.", 5000, "visit", "Gasabo", "Kimironko"),
            ("patrick", "product", "Used bicycle spare parts (demo)", "Chains, brake pads and tyres, checked one by one. Ask for the size you need.", 3000, "piece", "Musanze", "Muhoza"),
            ("aline", "product", "Soil-moisture sensor kit (demo)", "A capacitive probe, a small board and a guide in Kinyarwanda and English. For school projects and gardens.", 25000, "kit", "Nyarugenge", "Nyarugenge")):
        db.insert("products", user_id=u[who], kind=kind, title=title, about=about, price=price, unit=unit, district=district, sector=sector, status="approved", at=now())

    for title, qty, brand, quality, delivers in (("Irish potatoes, Kinigi (demo)", 800, "", "first", 1), ("Fresh milk, cooled (demo)", 120, "", "first", 1), ("Used bicycle spare parts (demo)", 14, "Phoenix", "good", 1), ("Soil-moisture sensor kit (demo)", 6, "AU Lab", "new", 0)):
        db.run("UPDATE products SET qty=?,brand=?,quality=?,delivers=?,least=? WHERE title=?", qty, brand, quality, delivers, 10 if qty > 500 else 1, title)
    db.add("carriers", user_id=u["patrick"], vehicle="moto", plate="RA 000 A", districts="Musanze,Burera,Rubavu", price="RWF 1,000 in one sector, then 300 for each km", about="I carry up to 60 kg, with a rain cover.", status="approved", at=now())
    db.insert("wishes", user_id=u["esther"], title="Dry beans for a school kitchen (demo)", about="Clean and dry, this season. The school pays on the day of delivery.", amount="200 kg", price=900, district="Rubavu", until=later(12), at=now())
    db.add("wants", user_id=u["aline"], kinds="internship job", remote="onsite", places="Kigali, Huye", at=now())
    db.insert("buys", product_id=db.val("SELECT id FROM products WHERE title LIKE 'Irish%'"), buyer_id=u["aline"], qty=20, price=450, words="For a family party.", way="deliver", address="Muhoza, next to the market", code="4821", status="asked", at=now())

    # trust: one decision that was wrong and was reversed, one open report, one recovery
    case = lambda **k: db.insert("cases", **{"danger": 0, "evidence": "", "what": "", "at": f"{later(-9)} 09:00", "due": f"{later(-4)} 09:00", **k})
    c = case(code="C-DEMO0001", user_id=u["david"], reason="spam", kind="person", target=u["david"], copy="David Rukundo (@david)", status="decided", step=0, what="Many invitations were sent in one evening.", evidence="22 invitations between 19:00 and 21:00.", by_id=u["mod1"], decided_at=f"{later(-8)} 15:00")
    db.insert("reports", code="T-DEMO0001", case_id=c, by_id=u["samuel"], reason="spam", body="He invited all my friends.", at=f"{later(-9)} 09:00")
    db.insert("appeals", case_id=c, body="I came home from a trade fair with 22 cards. I met every one of these people.", status="reversed", at=f"{later(-8)} 18:00", due=f"{later(-3)} 18:00", by_id=u["senior"], answer="Nine of them confirm the meeting. The decision was wrong and is cancelled. We are sorry.", answered_at=f"{later(-7)} 11:00")
    c = case(code="C-DEMO0002", user_id=u["seller"], reason="fee", kind="talk", target=t2, copy=f"{now()} Best Offers: {bad}", status="open", at=now(), due=hours_later(24))
    db.insert("reports", code="T-DEMO0002", case_id=c, by_id=u["solange"], reason="fee", body="I never applied for a job abroad.", at=now())
    db.insert("recoveries", code="R-DEMO00000001", user_id=u["kevin"], said="kevin", wants="open", way="trusted", story="Yesterday my photo and name changed and the account sells shoes. I cannot sign in.", since=f"{later(-1)} 19:00", at=now(), due=hours_later(48))
    rid = db.val("SELECT id FROM recoveries WHERE code='R-DEMO00000001'")
    for f in ("aline", "eric"):
        db.add("vouches", recovery_id=rid, friend_id=u[f])
    for who, title, link_, tone in (("aline", "Kevin Ishimwe may need you. Call them by voice, then answer.", "/vouch", "gold"), ("aline", "Diane Mukamana wants to connect", "/network", "blue"), ("solange", "Message from Best Offers", "/messages", "blue")):
        db.add("notifications", user_id=u[who], title=title, link=link_, tone=tone, at=now())
