"""Small building blocks. A page is a list of blocks shown by templates/page.html."""
from flask import render_template, url_for
from markupsafe import Markup, escape

from .security import csrf_token

TONES = {w: t for t, words in {"green": "normal accepted published confirmed open_now done agreed offer reversed solved linked",
                              "gold": "waiting asked submitted draft sent needs_changes protected open seen talk modified paused unconfirmed", "red": "declined refused removed closed restricted upheld expired", "blue": "said shown"}.items() for w in words.split()}



def money(n):
    return f"RWF {int(n or 0):,}"


def num(n):
    return "–" if n is None else f"{n:.1f}".rstrip("0").rstrip(".")


def pill(word, tone=None):
    word = str(word).replace("_", " ")
    return Markup('<span class="pill {}">{}</span>').format(tone or TONES.get(word.replace(" ", "_").lower(), "blue"), word[:1].upper() + word[1:])


def a(label, endpoint, **values):
    return Markup('<a href="{}">{}</a>').format(url_for(endpoint, **values), label)


def outside(label, url):
    return Markup('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>').format(url, label)


def act(label, url, tone="", confirm="", **data):
    """A one-press button that posts safely."""
    hidden = Markup("").join(Markup('<input type="hidden" name="{}" value="{}">').format(k, v) for k, v in data.items())
    ask = Markup(' data-confirm="{}"').format(confirm) if confirm else ""
    return Markup('<form method="post" action="{}" class="inline"{}><input type="hidden" name="csrf" value="{}">{}<button class="btn small {}">{}</button></form>'
                  ).format(url, ask, csrf_token(), hidden, tone, label)


def join(*parts):
    return Markup(" ").join(escape(p) for p in parts if p)


def stack(main, sub):
    return Markup('<span class="stack"><strong>{}</strong><small>{}</small></span>').format(main, sub)


def field(name, label, type="text", required=True, value="", options=None, help="", **attrs):
    return dict(name=name, label=label, type=type, required=required, value="" if value is None else value,
                options=options or [], help=help, attrs=attrs)


def form(title, action, fields, submit="Save", open=False, tone="blue", note=""):
    upload = any(f["type"] == "file" for f in fields)
    return dict(block="form", title=title, action=action, fields=fields, submit=submit, open=open, tone=tone, upload=upload, note=note)


def table(title, columns, rows, empty="Nothing here yet.", tone="blue", search=False, more=None):
    return dict(block="table", title=title, columns=columns, rows=rows, empty=empty, tone=tone, search=search, more=more)


def stats(*items):
    """Each item: (label, value, tone, link or None)"""
    return dict(block="stats", items=[tuple(i) + (None,) * (4 - len(i)) for i in items])


def note(body, tone="gold"):
    return dict(block="note", body=body, tone=tone)


def prose(title, body):
    return dict(block="prose", title=title, body=body)


def bars(title, items, tone="blue"):
    """Each item: (label, percent or None, text at the end)"""
    return dict(block="bars", title=title, items=items, tone=tone)


def og(desc, image="", kind="website"):
    """What WhatsApp, Facebook, X and LinkedIn show when somebody shares this page: a sentence and a picture.
    Only for pages that anybody may open; private words never go here."""
    from flask import g, url_for as url
    g.og = {"desc": " ".join((desc or "").split())[:200], "image": image or url("static", filename="img/share.png", _external=True), "kind": kind}


def page(title, *blocks, sub="", actions=(), tools=""):
    return render_template("page.html", title=title, sub=sub, actions=actions, tools=tools, blocks=[b for b in blocks if b])


def options(rows, label="names", blank=None):
    out = [("", blank)] if blank else []
    return out + [(r["id"], r[label]) for r in rows]


def raw(html):
    """Only for html made by our own code."""
    return dict(block="raw", html=Markup(html))


# ---------- pictures for buttons: drawn here on a grid of 24, so no other company is asked ----------
ICONS = {
    "image": "M4 5h16v14H4zM4 16l4.500-4.500L13 16M12 15l3-3 5 5M9 10a1 1 0 100-2 1 1 0 000 2z", "document": "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7", "audio": "M9 18V6l10-2v12M9 18a2.500 2.500 0 11-5 0 2.500 2.500 0 015 0zM19 16a2.500 2.500 0 11-5 0 2.500 2.500 0 015 0z", "clip": "M20 11.500l-8 8a5 5 0 01-7-7l8.500-8.500a3.500 3.500 0 015 5L10 17.500a2 2 0 01-3-3l7.500-7.500",
    "get": "M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 20h14", "home": "M4 11l8-7 8 7M6 10v10h4v-6h4v6h4V10", "people": "M9 11a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM2.5 20c.4-4 3-6 6.500-6s6.100 2 6.500 6M16 4.500a3.500 3.500 0 010 6.300M18 14.500c2 .9 3.200 2.800 3.500 5.500",
    "plus": "M12 5v14M5 12h14", "read": "M12 6c-2-1.500-5-2-9-2v14c4 0 7 .5 9 2 2-1.500 5-2 9-2V4c-4 0-7 .5-9 2zM12 6v14", "bell": "M6 16V11a6 6 0 0112 0v5l2 2H4zM10 21h4",
    "search": "M11 18a7 7 0 100-14 7 7 0 000 14zM16 16l5 5", "opportunities": "M12 3l2.700 5.700 6.300.8-4.600 4.300 1.200 6.200L12 17l-5.600 3 1.200-6.200L3 9.500l6.300-.8z", "messages": "M4 5h16v11H10l-5 4v-4H4z", "menu": "M4 7h16M4 12h16M4 17h16", "close": "M6 6l12 12M18 6L6 18",
    "like": "M12 20S4 15 4 9.200A4.200 4.200 0 0112 7a4.200 4.200 0 018 2.200C20 15 12 20 12 20z", "comment": "M4 5h16v11H10l-5 4v-4H4z", "repost": "M7 8h11l-3-3M17 16H6l3 3M18 8v4M6 16v-4", "share": "M12 15V4M8 7.500L12 4l4 3.500M5 12v8h14v-8", "save": "M6 4h12v16l-6-4.500L6 20z", "report": "M6 21V4M6 5h12l-3 4 3 4H6",
    "call": "M6 3h3l2 5-2.500 1.500a12 12 0 006 6L16 13l5 2v3c0 1.700-1.300 3-3 3C10 21 3 14 3 6c0-1.700 1.300-3 3-3z", "video": "M3 7h12v10H3zM15 11l6-3.500v9L15 13", "hang": "M3 14c5-5 13-5 18 0l-2.500 3-3.500-1.500V13a12 12 0 00-6 0v2.500L5.500 17z", "mic": "M12 14a3 3 0 003-3V6a3 3 0 00-6 0v5a3 3 0 003 3zM6 11a6 6 0 0012 0M12 17v4", "camera": "M4 8h4l1.500-3h5L16 8h4v11H4zM12 16.500a3 3 0 100-6 3 3 0 000 6z",
    "qr": "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h3v3M20 14v6h-3M14 20h.01", "wifi": "M3 9.500c5-5 13-5 18 0M6 13c3.500-3.500 8.500-3.500 12 0M9 16.500c2-2 4-2 6 0M12 20h.01",
    "services": "M14.500 6.500a4 4 0 005 5L11 20a2.100 2.100 0 01-3-3l8.500-8.500M14.500 6.500L17 4a4 4 0 00-5 5", "market": "M4 9l1.500-5h13L20 9M4 9v11h16V9M4 9h16M9 20v-6h6v6", "jobs": "M4 8h16v11H4zM9 8V5h6v3M4 13h16", "events": "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", "ai": "M12 3l1.800 5.200L19 10l-5.200 1.800L12 17l-1.800-5.200L5 10l5.200-1.800zM18 16l.8 2.200L21 19l-2.200.8L18 22l-.8-2.200L15 19l2.200-.8z", "courses": "M2 9l10-5 10 5-10 5zM6 11.500V17c3.500 2.500 8.500 2.500 12 0v-5.500", "posts": "M5 4h14v16H5zM8 8h8M8 12h8M8 16h5", "pages": "M4 20V8l7-4v16M11 9h9v11M4 20h16M14.500 12.500h2M14.500 16h2M7 11h1M7 15h1", "followers": "M10 11a3.500 3.500 0 100-7 3.500 3.500 0 000 7zM3 20c.5-4 3.300-6 7-6 1.500 0 2.800.3 4 1M18 14v6M15 17h6",
    "settings": "M12 15a3 3 0 100-6 3 3 0 000 6zM12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M5.600 18.400l2.100-2.100M16.300 7.700l2.100-2.100", "privacy": "M2.500 12C5 7.500 8.300 5.500 12 5.500s7 2 9.500 6.500c-2.500 4.500-5.800 6.500-9.500 6.500S5 16.500 2.500 12zM12 15a3 3 0 100-6 3 3 0 000 6z", "security": "M12 3l8 3v6c0 5-3.500 8-8 9.500C7.500 20 4 17 4 12V6zM9 12l2 2 4-4", "paper": "M6 3h9l4 4v14H6zM9 11h7M9 15h7", "conduct": "M12 4v16M7 20h10M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z", "problem": "M12 4l9 16H3zM12 10v4M12 17h.01", "help": "M12 21a9 9 0 100-18 9 9 0 000 18zM9.500 9.500a2.500 2.500 0 113.500 2.300c-.7.3-1 .8-1 1.700M12 17h.01", "out": "M14 4H5v16h9M10 12h11M17.500 8.500L21 12l-3.500 3.500", "trash": "M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13",
}


def icon(name):
    return Markup('<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="{}"/></svg>').format(ICONS[name])


def file_icon(mime):
    """The icon that fits a file: picture, video, sound or paper."""
    return icon({"image": "image", "video": "video", "audio": "audio"}.get((mime or "").split("/")[0], "document"))


def call_buttons(talk_id, words=False, off=False):
    """Audio and video, inside a chat or next to an earlier call. Pale (off): a press explains why a call is not possible yet."""
    out = Markup('<form method="post" action="{}" class="calls{}"><input type="hidden" name="csrf" value="{}">').format(url_for("calls.start", talk_id=talk_id), " off" if off else "", csrf_token())
    for kind, picture, label in (("audio", "call", "Audio call"), ("video", "video", "Video call")):
        out += Markup('<button class="btn small ghost" name="kind" value="{}" aria-label="{}" title="{}">{}{}</button>').format(kind, label, label, icon(picture), Markup("<span>{}</span>").format(label) if words else "")
    return out + Markup("</form>")


# ---------- Ingazi's own blocks ----------
def face(person, size=""):
    """The photo, or the first letters of the names on a colour."""
    if person.get("photo_id"):
        return Markup('<img class="face {}" src="{}" alt="" loading="lazy" width="48" height="48">').format(size, url_for("files.show", file_id=person["photo_id"]))
    letters = "".join(w[0] for w in (person.get("names") or person.get("name") or "?").split()[:2]).upper()
    return Markup('<span class="face {} t{}" aria-hidden="true">{}</span>').format(size, (person.get("id") or 0) % 5, letters)


def who(person):
    return Markup('<a href="{}">{}</a>').format(url_for("people.profile", username=person["username"]), person["names"])


def card(title, link="", sub="", body="", picture="", pills=(), acts=(), small=""):
    return dict(title=title, link=link, sub=sub, body=body, picture=picture, pills=list(pills), acts=list(acts), small=small)


def cards(title, rows, empty="Nothing here yet.", more=None):
    return dict(block="cards", title=title, rows=rows, empty=empty, more=more)


def person_card(u, sub="", acts=(), small="", pills=()):
    return card(u["names"], url_for("people.profile", username=u["username"]), sub or u["headline"], "", face(u), pills, acts, small or u["place"])


def posts(rows, empty="Nothing here yet.", more=None):
    return dict(block="posts", rows=rows, empty=empty, more=more)


def tabs(*items):
    """Each item: (label, url, is it open now?)"""
    return dict(block="tabs", items=items)


def text(title, body):
    return dict(block="text", title=title, body=body)


def search_box(value="", hint="Search", options=None, chosen="", name="kind"):
    return dict(block="find", q=value, hint=hint, options=options, chosen=chosen, name=name)
