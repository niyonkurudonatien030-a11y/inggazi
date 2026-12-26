"""Counts the real words of a message and looks for signs that a machine wrote it.

These are signs, not proof: no tool can be certain. So a flagged message is only left out of the count,
the writer reads why, and nothing else happens to the account. Nothing is sent to another company.
"""
import re

STRONG = [(r"\bas an? (ai|artificial intelligence|language model|assistant)\b|\bi(?: a|')m an? (ai|language model)\b", "it says that an AI wrote it"),
          (r"\[(your|insert|name|company|recipient|date)\b[^\]]{0,40}\]", "it has an empty place to fill, such as [your name]"),
          (r"\b(certainly|sure|of course)[!,.]\s+here(?:'s| is| are)\b|\bhere(?:'s| is) (a|an|your) (?:\w+ ){0,3}(draft|message|reply|response|version)\b", "it starts like the answer of an AI")]
SOFT = [r"i hope this (message|email|note) finds you well", r"\bdelve\b", r"\btapestry\b", r"\btestament to\b", r"\bin today'?s (fast[- ]paced|digital|ever)", r"\bit(?:'s| is) (important|worth) (to note|noting)\b", r"\bfurthermore\b", r"\bmoreover\b", r"\bin conclusion\b",
        r"\bfeel free to\b", r"\bnot only\b.{1,80}\bbut also\b", r"\bfoster(ing)?\b", r"\bseamless(ly)?\b", r"\bunderscore[sd]?\b", r"\bever[- ]evolving\b", r"\bpivotal\b", r"\bnavigat(e|ing) the (complexities|challenges)\b", r"\bi(?:'d| would) be (happy|glad|delighted) to (help|assist)\b"]
_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")


def word_list(text):
    return [w.lower() for w in _WORD.findall(re.sub(r"https?://\S+|www\.\S+", " ", text or ""))]


def count(text):
    """Real words only. The same word again and again, and letters pressed at random, do not fill the count."""
    kept, last = [], None
    for w in word_list(text):
        if w != last and len(w) <= 25 and (len(w) < 5 or re.search(r"[aeiouyàâäéèêëîïôöùûü]", w)):
            kept.append(w)
        last = w
    return len(set(kept)) if len(kept) >= 12 and len(set(kept)) / len(kept) < 0.35 else len(kept)


def signs(text, pasted=0):
    """Reasons to believe that a machine wrote it. An empty list: nothing found."""
    words = (text or "").lower().replace("’", "'")
    strong = [why for pattern, why in STRONG if re.search(pattern, words)]
    if strong:
        return strong
    out, points = [], 0
    soft = [m[0] for p in SOFT if (m := re.search(p, words, re.S))]
    if soft:
        points += len(soft)
        out.append("it uses phrases that AI writers repeat: " + ", ".join(f"“{s[:40]}”" for s in soft[:4]))
    if re.search(r"\*\*[^*\n]+\*\*|^#{1,4} \S", text or "", re.M):
        points += 1
        out.append("it has the marks of a formatted AI answer (** or #)")
    if (text or "").count("—") >= 2:
        points += 1
        out.append("it uses many long dashes")
    if pasted >= 0.8 * len(text or "") and len(word_list(text)) >= 40:
        points += 1
        out.append("it was pasted, not typed")
    return out if points >= 3 else []
