"""Kinyarwanda pages. Words live in kinyarwanda.csv; correct or add a line there and it changes everywhere.

Only a text that is equal to an English line is changed. A # in a line stands for any number and a * for any words. Messages, lessons and works (class "pre") stay as people wrote them;
a title with exactly the same words as a button, such as "Meeting", is shown in Kinyarwanda too.
"""
import csv
import re
from html import escape, unescape
from pathlib import Path

HERE = Path(__file__).parent
WORDS = {row[0]: row[1] for row in list(csv.reader((HERE / "kinyarwanda.csv").open(encoding="utf-8")))[1:] if len(row) > 1 and row[1]}
_LEAVE = re.compile(r'(<(script|style|textarea)\b.*?</\2>|<(?:div|p|span|strong|td)[^>]*class="[^"]*\bpre\b[^"]*"[^>]*>[^<]*|<strong>[^<]*)', re.S)
_TEXT = re.compile(r">([^<>]{2,1500})(?=<)")
_LABEL = re.compile(r'(data-l|data-ask|aria-label|placeholder|title)="([^"]{2,300})"')
_NUMBER = re.compile(r"\d[\d,.:/-]*\d|\d")
# A line with * fits any words: "Message to *". The words stay as they are, or in Kinyarwanda when they are in the CSV themselves.
FORMS = [(re.compile(re.escape(_NUMBER.sub("#", en)).replace(r"\*", "(.+?)").replace(r"\#", r"(\d[\d,.:/-]*\d|\d)")), en, rw, *re.split(r"[*#].*[*#]|[*#]", _NUMBER.sub("#", en), maxsplit=1)) for en, rw in WORDS.items() if "*" in en]


def _find(text):
    """The Kinyarwanda of one text, or None. A line with # in the CSV fits any number: "# hours" fits "12 hours"."""
    if text in WORDS:
        return WORDS[text]
    numbers = _NUMBER.findall(text)
    if numbers:
        shape = _NUMBER.sub("#", text)
        if shape in WORDS:
            left = iter(numbers)
            return re.sub("#", lambda m: next(left, ""), WORDS[shape])
    for mark in (" – ", " · "):  # "Help – Ingazi", "Huye · 3 people": each piece by itself
        if mark in text:
            pieces = [_find(piece) for piece in text.split(mark)]
            if any(pieces):
                return mark.join(new or old for new, old in zip(pieces, text.split(mark)))
    for form, english, local, start, end in FORMS:
        fits = text.startswith(start) and text.endswith(end) and form.fullmatch(text)
        if fits:
            words, marks = list(fits.groups()), re.findall(r"[*#]", english)
            names = [_find(w) or w for w, m in zip(words, marks) if m == "*"]
            digits = [w for w, m in zip(words, marks) if m == "#"]
            return re.sub(r"[*#]", lambda m: (names if m[0] == "*" else digits).pop(0) if (names if m[0] == "*" else digits) else "", local)
    count = re.fullmatch(r"(.+) (\(\d+\))", text)  # "Head teacher (1)": a number in brackets
    if count and count[1] in WORDS:
        return f"{WORDS[count[1]]} {count[2]}"
    before, colon, after = text.partition(": ")  # "Shown in: My first radio"
    if colon and len(before) < 40:
        first = WORDS.get(before + ":") or WORDS.get(before)
        if first:
            return first.rstrip(":") + ": " + (_find(after) or after)
        if _find(after):  # "Ubugwaneza: Gentleness is strength."
            return before + ": " + _find(after)
    return None


def _say(words):
    bare = words.strip()
    found = _find(" ".join(unescape(bare).split())) if bare else None
    return words.replace(bare, escape(found, quote=True), 1) if found else words


def translate(html):
    out = []
    for i, part in enumerate(_LEAVE.split(html)):
        if i % 3 == 2:
            continue  # the tag name caught by the pattern
        if i % 3 == 0:
            part = _TEXT.sub(lambda m: ">" + _say(m[1]), part)
            part = _LABEL.sub(lambda m: f'{m[1]}="{_say(m[2])}"', part)
        out.append(part)
    return "".join(out).replace('<html lang="en"', '<html lang="rw"', 1)
