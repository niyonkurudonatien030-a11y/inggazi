"""Kinyarwanda pages. Words live in kinyarwanda.csv; correct or add a line there and it changes everywhere.

Only a text that is exactly equal to an English line is changed. Messages, lessons and works (class "pre") stay as people wrote them;
a title with exactly the same words as a button, such as "Meeting", is shown in Kinyarwanda too.
"""
import csv
import re
from html import escape, unescape
from pathlib import Path

HERE = Path(__file__).parent
WORDS = {row[0]: row[1] for row in list(csv.reader((HERE / "kinyarwanda.csv").open(encoding="utf-8")))[1:] if len(row) > 1 and row[1]}
_LEAVE = re.compile(r'(<(script|style|textarea)\b.*?</\2>|<(?:div|p|span|strong|td)[^>]*class="[^"]*\bpre\b[^"]*"[^>]*>[^<]*|<strong>[^<]*)', re.S)
_TEXT = re.compile(r">(\s*)([^<>]{2,60}?)(\s*)(?=<)")
_LABEL = re.compile(r'(data-l|aria-label|placeholder)="([^"]{2,60})"')


def _say(words):
    return escape(WORDS.get(unescape(words), ""), quote=True) or words


def translate(html):
    out = []
    for i, part in enumerate(_LEAVE.split(html)):
        if i % 3 == 2:
            continue  # the tag name caught by the pattern
        if i % 3 == 0:
            part = _TEXT.sub(lambda m: f">{m[1]}{_say(m[2])}{m[3]}", part)
            part = _LABEL.sub(lambda m: f'{m[1]}="{_say(m[2])}"', part)
        out.append(part)
    return "".join(out).replace('<html lang="en"', '<html lang="rw"', 1)
