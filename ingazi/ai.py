"""The one door to an outside AI: Google Gemini or Anthropic, whichever key is in Render. Without a key every AI button is hidden and nothing is sent.

GEMINI_API_KEY opens Gemini, AI_API_KEY opens Anthropic. When both are there, Gemini is used. AI_MODEL is optional and changes the model.
The key stays in the header of the request, so it never appears in an address, a page or the log. When the AI fails, problem() says why, for administrators.
"""
import re
import time

import requests
from flask import current_app

GEMINI = ("gemini-flash-latest", "gemini-3.8-flash", "gemini-3.5-flash-lite")  # the next one is tried when a model is busy, full or gone
ANTHROPIC = ("claude-haiku-5-5",)


def clean_key(value):
    """People paste a key with quotes, spaces, a line break or 'GEMINI_API_KEY=' in front. None of these belongs to the key."""
    value = re.sub(r"[\s\u200b\ufeff\"'“”‘’`]", "", value or "")
    return re.sub(r"^(export)?[A-Z_]*KEY=", "", value)


def company():
    """The name members must read before they send something, or '' when AI is off."""
    c = current_app.config
    return "Google" if clean_key(c["GEMINI_API_KEY"]) else "Anthropic" if clean_key(c["AI_API_KEY"]) else ""


def _models(start, normal):
    chosen = current_app.config["AI_MODEL"].strip().removeprefix("models/")
    return list(dict.fromkeys(([chosen] if chosen.startswith(start) else []) + list(normal)))  # a model name left over from the other company is ignored


def why(who, code, said):
    """Turns the refusal of the company into words that say what to do."""
    low = said.lower()
    if "leaked" in low:
        return f"{who} blocked this key because it was seen in a public place. Make a new key and put it only in Render."
    if "location" in low or "region" in low:
        return f"{who} does not give its free plan in the country where the Render server stands. Link a billing account to the project of the key, or use another AI company."
    if code == 401 or "api key" in low or "api_key" in low:
        return f"{who} does not accept the key in Render. Copy the whole key again and paste it. If it was deleted, make a new one."
    return {400: f"{who} did not understand the request.", 402: f"The credit at {who} is finished.", 403: f"{who} refuses this project or key. Look in the account of the key for a message about billing or access.",
            404: f"{who} no longer has this model. Remove AI_MODEL from Render, or write a newer name.", 429: f"The free limit at {who} is reached. Wait, or link a billing account.",
            0: f"The server could not reach {who} in time."}.get(code, f"{who} is busy now. Try again in a few minutes." if code >= 500 else f"{who} answered with error {code}.")


def problem():
    """(time, words, details) of the last failure since the app started, or None after a good answer."""
    return current_app.extensions.get("ai_problem")


def _ask(who, model, system, said, most, wait):
    c = current_app.config
    if who == "Google":
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", timeout=wait, headers={"x-goog-api-key": clean_key(c["GEMINI_API_KEY"])},
                          json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": said}]}], "generationConfig": {"maxOutputTokens": most + 3000}})  # Gemini counts its thinking too
    else:
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=wait, headers={"x-api-key": clean_key(c["AI_API_KEY"]), "anthropic-version": "2023-06-01"},
                          json={"model": model, "max_tokens": most, "system": system, "messages": [{"role": "user", "content": said}]})
    if r.status_code != 200:
        try:
            e = r.json().get("error") or {}
            words = " ".join(str(x) for x in (e.get("status") or e.get("type"), e.get("message"), *[d.get("reason") for d in e.get("details") or [] if isinstance(d, dict) and d.get("reason")]) if x)
        except Exception:  # noqa: BLE001 - not every refusal is JSON
            words = ""
        return "", r.status_code, words
    data = r.json()
    if who == "Google":
        first = (data.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in (first.get("content") or {}).get("parts") or [] if not p.get("thought"))
        return text.strip(), 200, f"empty answer {first.get('finishReason') or (data.get('promptFeedback') or {}).get('blockReason') or ''}"
    return "".join(b["text"] for b in data["content"] if b["type"] == "text").strip(), 200, "empty answer"


def write(system, said, most=1000, wait=50):
    """Returns the answer as text, or '' when no model answered. The reason is kept for problem()."""
    who = company()
    if not who:
        return ""
    end, words, details = time.time() + wait, "", []
    for model in _models("gemini", GEMINI) if who == "Google" else _models("claude", ANTHROPIC):
        left = end - time.time()
        if left < 4:
            break
        try:
            text, code, reply = _ask(who, model, system, said, most, left)
        except requests.RequestException as e:
            text, code, reply = "", 0, type(e).__name__
        if text:
            current_app.extensions.pop("ai_problem", None)
            return text
        for k in ("GEMINI_API_KEY", "AI_API_KEY"):  # a company could repeat the key in its message
            if clean_key(current_app.config[k]):
                reply = reply.replace(clean_key(current_app.config[k]), "(key)")
        details.append(f"{model}: {code or 'no answer'} {reply[:300]}")
        words = words or (f"{who} gave no words for this question. Write it in another way." if code == 200 else why(who, code, reply))
        if code in (401, 402, 403) or "api key" in reply.lower():
            break  # the same for every model
    current_app.logger.warning("AI failed. %s", " | ".join(details))
    from .helpers import now
    current_app.extensions["ai_problem"] = (now(), words, " | ".join(details))
    return ""


def failed(advice):
    """The sentence for a person after a failure. Administrators read the reason, members a short line."""
    from flask import g
    from .security import can
    p = problem()
    return f"The AI did not answer. {p[1]} ({p[2][:260]})" if p and can(g.user, "settings") else f"The AI did not answer. {advice}"
