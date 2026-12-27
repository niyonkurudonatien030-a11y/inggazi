"""The one door to an outside AI: Google Gemini or Anthropic, whichever key is in Render. Without a key every AI button is hidden and nothing is sent.

GEMINI_API_KEY opens Gemini, AI_API_KEY opens Anthropic. When both are there, Gemini is used. AI_MODEL is optional and changes the model.
The key stays in the header of the request, so it never appears in an address, a page or the log.
"""
import requests
from flask import current_app

GEMINI, ANTHROPIC = "gemini-flash-latest", "claude-haiku-5-5"


def company():
    """The name members must read before they send something, or '' when AI is off."""
    c = current_app.config
    return "Google" if c["GEMINI_API_KEY"] else "Anthropic" if c["AI_API_KEY"] else ""


def _model(start, normal):
    chosen = current_app.config["AI_MODEL"]
    return chosen if chosen.startswith(start) else normal  # a model name left over from the other company is ignored


def write(system, said, most=1000, wait=50):
    """Returns the answer as text, or '' when the company did not answer."""
    c, who = current_app.config, company()
    if not who:
        return ""
    try:
        if who == "Google":
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{_model('gemini', GEMINI)}:generateContent", timeout=wait, headers={"x-goog-api-key": c["GEMINI_API_KEY"]},
                              json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": said}]}], "generationConfig": {"maxOutputTokens": most + 3000}})  # Gemini counts its thinking too
            r.raise_for_status()
            parts = ((r.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=wait, headers={"x-api-key": c["AI_API_KEY"], "anthropic-version": "2023-06-01"},
                          json={"model": _model("claude", ANTHROPIC), "max_tokens": most, "system": system, "messages": [{"role": "user", "content": said}]})
        r.raise_for_status()
        return "".join(b["text"] for b in r.json()["content"] if b["type"] == "text").strip()
    except Exception as e:  # the reason goes to the log, without the key
        code = getattr(getattr(e, "response", None), "status_code", "")
        current_app.logger.warning("%s did not answer: %s %s", who, type(e).__name__, code)
        return ""
