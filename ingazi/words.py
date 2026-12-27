"""Every list of choices and every limit in one place."""
PURPOSES = {"student": "Student", "researcher": "Researcher", "professional": "Professional", "employer": "Employer or institution", "investor": "Investor", "client": "Client looking for services", "maker": "Maker or entrepreneur"}
RELATIONS = {"colleague": "We work or worked together", "classmate": "We studied together", "teacher": "Teacher and student", "coauthor": "We research or write together", "project": "We built a project together", "client": "Client and provider", "investor": "Investor and founder", "met": "We met at an event", "learn": "I want to learn from your work"}
DOORS = {"public": "Everyone on the internet", "members": "Members of Ingazi", "links": "Only my connections"}
WHO = {"nobody": "Nobody", "links": "My connections", "members": "All members"}
# a claim climbs this ladder, never the person
RUNGS = {1: "Said by the member", 2: "Shown with work", 3: "Confirmed by a person who worked with them", 4: "Confirmed by an organisation"}
ITEMS = {"work": "Experience", "study": "Education", "project": "Project", "publication": "Publication", "certificate": "Licence or certificate", "volunteer": "Volunteer work", "language": "Language", "award": "Award"}
POSTS = {"update": "Update", "lesson": "What I learned", "work": "Work to show", "question": "Question", "article": "Article", "research": "Research note", "poll": "Poll", "failure": "A failure and its lesson"}
DISCLOSE = {"none": "I gain nothing from this post", "own": "It is about my own business or employer", "paid": "Somebody paid me for this post", "affiliate": "I earn money when people use the link", "invest": "I have money in what I describe"}
LIKES = ("like", "useful", "learned", "bravo")  # older reactions count as a like
REACTS = {"like": "Like", "useful": "Useful", "learned": "I learned", "bravo": "Well done", "doubt": "I see it differently"}
ORGS = {"company": "Company", "school": "School or university", "research": "Research centre", "public": "Public institution", "ngo": "Association or NGO", "startup": "Start-up", "cooperative": "Cooperative", "provider": "Service provider", "trader": "Shop or trader"}
JOBS = {"job": "Job", "internship": "Internship", "scholarship": "Scholarship", "grant": "Grant", "research": "Call for researchers", "volunteer": "Volunteer work", "team": "Team for a project", "delivery": "Delivery work", "cofounder": "Co-founder or partner", "invest": "Investment (disclosed risk)"}
REMOTE = {"onsite": "At the workplace", "hybrid": "Partly from home", "remote": "From anywhere"}
APPLY = {"sent": "Sent", "seen": "Read by the employer", "talk": "Invited to talk", "offer": "Offer", "declined": "Not selected", "withdrawn": "Withdrawn by you"}
CIRCLE_DOORS = {"open": "Every member may enter", "ask": "A moderator accepts"}
REASONS = {"scam": "Fraud or fake opportunity", "fee": "Asks applicants for money", "impersonation": "Pretends to be someone else", "harass": "Harassment, hate or threat", "spam": "Spam", "false": "False qualification or claim", "hidden_ad": "Hidden advertisement", "private": "Shares private information", "child": "Danger to a child", "other": "Another problem"}
# the ladder of measures: each step is the smallest one that stops the harm
STEPS = {0: ("No measure", "Nothing changes. The report did not show a broken rule."), 1: ("Reminder", "You keep every function. We remind you of the rule."), 2: ("Content hidden", "Only this content is hidden. You keep every function."), 3: ("Pause", "You cannot write to new people, invite or publish until the date below. You can read, apply for jobs and answer your existing conversations."), 4: ("Restriction", "You can read and use the Trust centre, but not write, until the date below."), 5: ("Closed", "The account is closed. You can still read this decision, appeal, download your data and erase the account.")}
STATES = {"normal": "Normal", "protected": "Protected after an attack", "paused": "Paused", "restricted": "Restricted", "closed": "Closed"}
OUTCOMES = {"upheld": "The decision stays", "modified": "The measure was too strong, so it is reduced", "reversed": "The decision was wrong and is cancelled"}
STAFF = {"support": "Recovery helper", "moderator": "Moderator", "senior": "Appeals reviewer", "checker": "Organisation and opportunity checker", "identity": "Identity checker", "admin": "Administrator"}
STAFF_WORK = {"support": "helps people who lost their account", "moderator": "reads reports and decides", "senior": "reviews appeals, signs the closing of accounts, reads the activity log",
              "checker": "approves Pages, opportunities, listings and deliverers", "identity": "opens identity cards and face photos", "admin": "manages the staff, settings, monetization, backups and identity checks"}
CAN = {"recover": ["support"], "cases": ["moderator"], "close": ["moderator", "senior"], "appeals": ["senior"], "check": ["checker"], "identity": ["identity", "admin"], "staff": ["admin"], "money": ["admin"], "settings": ["admin"], "log": ["admin", "senior"]}
LIMITS = {"invites_week": 25, "talks_day": 10, "posts_day": 10, "reports_day": 20, "new_days": 7, "pages": 3, "page_months": 6, "shelves": 30, "links": 10}
# what makes a connection real. Change a number here and every page follows.
REAL = {"minutes": 2, "week_days": 7, "days": 3, "times": 3, "gap_minutes": 30, "words": 500, "words_each": 100,
        "calls": 3, "talk_minutes": 15, "call_seconds": 60, "voice_share": 10, "ring_seconds": 60, "sleep_days": 90}
WAYS = {"code": "Met in person (code)", "near": "Met in person (same network)", "text": "Proved by writing", "calls": "Proved by calls"}
MARKET = {"agriculture": "Farm produce", "product": "Goods", "service": "Local service"}
QUALITY = {"new": "New", "good": "Used, works well", "repair": "Used, needs repair", "first": "Farm produce, first grade", "second": "Farm produce, second grade"}
VEHICLES = {"foot": "On foot", "bicycle": "Bicycle", "moto": "Motorcycle", "car": "Car", "pickup": "Pickup", "truck": "Truck"}
BUY = {"asked": "Waiting for the trader", "agreed": "Accepted by the trader", "called": "Waiting for the deliverer", "taken": "The deliverer accepted", "carried": "On the way", "done": "Received", "declined": "Declined", "cancelled": "Cancelled"}
PROVINCES = {"Kigali City": ("Gasabo", "Kicukiro", "Nyarugenge"), "Northern Province": ("Burera", "Gakenke", "Gicumbi", "Musanze", "Rulindo"),
             "Southern Province": ("Gisagara", "Huye", "Kamonyi", "Muhanga", "Nyamagabe", "Nyanza", "Nyaruguru", "Ruhango"),
             "Eastern Province": ("Bugesera", "Gatsibo", "Kayonza", "Kirehe", "Ngoma", "Nyagatare", "Rwamagana"),
             "Western Province": ("Karongi", "Ngororero", "Nyabihu", "Nyamasheke", "Rubavu", "Rusizi", "Rutsiro")}
DISTRICTS = ("Bugesera", "Burera", "Gakenke", "Gasabo", "Gatsibo", "Gicumbi", "Gisagara", "Huye", "Kamonyi", "Karongi", "Kayonza", "Kicukiro", "Kirehe", "Muhanga", "Musanze", "Ngoma", "Ngororero", "Nyabihu", "Nyagatare", "Nyamagabe", "Nyamasheke", "Nyanza", "Nyarugenge", "Nyaruguru", "Rubavu", "Ruhango", "Rulindo", "Rusizi", "Rutsiro", "Rwamagana")
