"""Plain, explainable warning signs. They never punish: they only show a warning or ask a person to look."""
import re

SIGNS = [
    ("asks for money before work or study", r"(registration|application|processing|training|visa|interview|placement)\s+fees?|pay\s+(first|before|to\s+apply)|upfront|deposit\s+(is\s+)?required|kwishyura\s+(mbere|kugira)|amafaranga\s+yo\s+(kwiyandikisha|gusaba)|ohereza\s+amafaranga|frais\s+(de|d')\s*(dossier|inscription)"),
    ("promises sure profit", r"guaranteed\s+(profit|return|income)|double\s+your\s+money|risk[- ]free|no\s+risk|\d+\s*%\s*(per|a|each)\s*(day|week|month)|inyungu\s+yizewe|gukuba\s+(amafaranga|kabiri)"),
    ("asks for a password, PIN or identity document", r"\b(send|give|share|ohereza|mpa|tanga)\b.{0,40}\b(password|pin|otp|passport|national\s+id|indangamuntu|ijambo\s+ry'?ibanga|momo\s+code)\b"),
    ("asks to pay with mobile money, gift cards or crypto", r"western\s+union|gift\s*cards?|\busdt\b|bitcoin|crypto\s+wallet|\*182\*|send\s+.{0,20}(momo|mobile\s+money)"),
    ("moves the talk to another app quickly", r"(contact|write|join|text|message)\s+(me|us)?\s*(on|via|at)\s+(whatsapp|telegram)|t\.me/|wa\.me/"),
    ("uses a shortened link that hides the address", r"https?://(bit\.ly|tinyurl\.com|t\.co|goo\.gl|cutt\.ly|is\.gd|rb\.gy)/"),
]


def signs(*texts):
    words = " ".join(t for t in texts if t).lower()
    return [name for name, pattern in SIGNS if re.search(pattern, words, re.S)]


def has_link(text):
    return bool(re.search(r"https?://|www\.", text or "", re.I))


def topics(text):
    """Cleans '#Energy, water' to 'energy water'."""
    out = []
    for w in re.split(r"[\s,#]+", (text or "").lower()):
        w = re.sub(r"[^\w'-]", "", w)[:30]
        if len(w) > 1 and w not in out:
            out.append(w)
    return out[:5]
