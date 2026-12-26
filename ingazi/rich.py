"""Words that become links: @username, #topic and web addresses. Everything else stays plain, escaped text."""
import re

from flask import url_for
from markupsafe import Markup, escape

from .db import get_db

PATTERN = re.compile(r"(?P<url>https?://[^\s<>\"']+)|(?<![\w@])@(?P<user>[A-Za-z0-9][A-Za-z0-9._-]{2,29})|(?<![\w&#])#(?P<tag>[\w'-]{2,40})")
NAME = re.compile(r"(?<![\w@])@([a-z0-9][a-z0-9._-]{2,29})")


def mentioned(text):
    """Usernames named with @ in a text, in lower case, at most ten."""
    return list(dict.fromkeys(NAME.findall((text or "").lower())))[:10]


def known(names):
    if not names:
        return set()
    marks = ",".join("?" * len(names))
    return {r["username"] for r in get_db().all(f"SELECT username FROM users WHERE active=1 AND username IN ({marks})", *names)}


def rich(text, links=True):
    """Escape the text, then turn names of real members, topics and (when allowed) addresses into links."""
    text = text or ""
    people = known([m.lower().rstrip(".") for m in re.findall(r"(?<![\w@])@([A-Za-z0-9][A-Za-z0-9._-]{2,29})", text)])
    out, last = [], 0
    for m in PATTERN.finditer(text):
        out.append(escape(text[last:m.start()]))
        last = m.end()
        whole = m.group(0)
        if m.group("url"):
            address = whole.rstrip(".,;:!?)")
            tail = whole[len(address):]
            out.append(Markup('<a href="{0}" rel="nofollow noopener noreferrer ugc" target="_blank">{1}</a>').format(address, address) if links else escape(address))
            out.append(escape(tail))
        elif m.group("user"):
            name = m.group("user").rstrip(".")
            tail = m.group("user")[len(name):]
            if name.lower() in people:
                out.append(Markup('<a class="mention" href="{0}">@{1}</a>').format(url_for("people.profile", username=name.lower()), name))
            else:
                out.append(escape("@" + name))
            out.append(escape(tail))
        else:
            out.append(Markup('<a class="topic" href="{0}">#{1}</a>').format(url_for("home.search", q="#" + m.group("tag"), kind="posts"), m.group("tag")))
    out.append(escape(text[last:]))
    return Markup("").join(out)
