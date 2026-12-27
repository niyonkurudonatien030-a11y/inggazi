"""New features asked for by an administrator and written with the help of an AI.

This server never runs, installs or publishes code that an AI wrote. It keeps the request, the answer of the AI, the result of the tests on GitHub,
the review and the approval. The code itself travels through GitHub, where the tests run and a person merges it.
"""
import os
import re
from pathlib import Path

import requests
from flask import current_app

from . import ai
from .helpers import FormError, setting

HERE = Path(__file__).parent
STEPS = {"asked": "Asked", "written": "Code written", "tested": "Tests passed", "reviewed": "Reviewed", "approved": "Approved", "live": "Running", "refused": "Refused"}
RULEBOOK = """Ingazi is a Flask 3 app: no build step, no outside scripts, SQLite in tests and PostgreSQL on Render.
Rules for the code:
1. Change as little as possible. Keep every existing page, rule and test. No new service and no new package without a strong reason.
2. Pages live in ingazi/routes/. They return page(title, *blocks) from ingazi/ui.py. Forms are made with form() and field().
3. Read every answer on the server with the helpers text(), whole(), choice(), row_id(). Raise FormError for a wrong answer.
4. SQL uses ? marks, never text joined together. New tables go in ingazi/schema.sql, new columns in create_tables() with add_column().
5. A new page function that could be sold gets one line above @need: @sellable("key", "Name", "POST"), or "GET" for a page that is only read. A new limit goes in NUMBERS in ingazi/access.py. After that, the administrator manages the price and rule in Monetization without code.
6. Never lock signing in, profiles, connections, messages, calls, applying, removing one's own things, or safety.
7. Never write a price, currency, period or key in the code.
8. Add tests in tests/ for what must work and for what must be refused.
9. Personal data stays private: name in your answer every new thing that is kept about a person."""


def brief(ask):
    """Everything an AI needs, as one text. It works with any AI, also without a key in Render."""
    files = "\n".join(sorted(str(p.relative_to(HERE.parent)) for p in HERE.rglob("*") if p.suffix in (".py", ".html", ".sql", ".js", ".css")))
    chosen = [f for f in ask["files"].split() if f in route_files()]
    parts = [f"# New feature for Ingazi: {ask['title']}", f"## What it must do\n{ask['what']}", f"## Who needs it and why\n{ask['why']}", "## Rules\n" + RULEBOOK, "## Files\n" + files,
             "## ingazi/access.py\n```python\n" + (HERE / "access.py").read_text() + "\n```"]
    parts += [f"## ingazi/routes/{f}\n```python\n" + (HERE / "routes" / f).read_text() + "\n```" for f in chosen]
    parts.append("## Your answer\nFirst a short plan and the risks. Then every changed or new file, complete or as a git diff, with its path. Then the tests. Then the steps to try it by hand.")
    return "\n\n".join(parts)


def route_files():
    return sorted(p.name for p in (HERE / "routes").glob("*.py") if p.name != "__init__.py")


def ask_ai(ask):
    """Returns text. Nothing in it is run here."""
    if not ai.company():
        raise FormError("No AI key is in Render. Copy the text for the AI and use any AI you like.")
    out = ai.write("You are a careful Python developer. Follow the rules in the request exactly. Say plainly what you are not sure about.", brief(ask), 8000, 55)
    if not out:
        raise FormError("The AI did not answer in time. Try again, or copy the text and use another AI.")
    return out[:150_000]


def _github(path):
    token = os.environ.get("GITHUB_TOKEN", "")
    r = requests.get("https://api.github.com" + path, timeout=15, headers={"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})})
    r.raise_for_status()
    return r.json()


def repo():
    name = setting("github_repo") or ""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
        raise FormError("First write the name of your GitHub repository, such as name/project.")
    return name


def tests_of(commit):
    """(full commit, passed, words). GitHub says it; nobody can type 'passed' by hand."""
    name = repo()
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise FormError("A commit is 7 to 40 letters and numbers, such as 7871495.")
    try:
        full = _github(f"/repos/{name}/commits/{commit}")["sha"]
        runs = _github(f"/repos/{name}/commits/{full}/check-runs")["check_runs"]
    except Exception:
        current_app.logger.warning("GitHub did not answer", exc_info=True)
        raise FormError("GitHub does not know this commit, or it did not answer. Push the code first.")
    mine = [r for r in runs if r["name"] == "tests"]
    if not mine:
        return full, False, "GitHub ran no tests for this commit. Add the tests file to the repository first."
    if any(r["status"] != "completed" for r in mine):
        return full, False, "The tests are still running. Check again in a few minutes."
    good = all(r["conclusion"] == "success" for r in mine)
    return full, good, "All tests passed on GitHub." if good else "The tests failed on GitHub. Read the report there and correct the code."


def running(commit):
    """True when the version that runs now contains this commit."""
    here = os.environ.get("RENDER_GIT_COMMIT", "")
    if not here:
        return False
    if here == commit:
        return True
    try:
        return _github(f"/repos/{repo()}/compare/{commit}...{here}")["status"] in ("ahead", "identical")
    except Exception:
        return False
