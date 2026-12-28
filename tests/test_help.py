"""The Help box of Bwiyando AI."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_help_and_kinyarwanda():
    """Every page has the Help box of Bwiyando AI, and the Kinyarwanda pages are complete."""
    import json, os, tempfile
    from pathlib import Path
    import ingazi
    app = ingazi.create_app(TESTING=True, DATABASE_URL="sqlite:///" + os.path.join(tempfile.mkdtemp(), "h.db"), SECRET_KEY="t", ADMIN_PASSWORD="Test-pass-123456", DEMO_DATA=False)
    c = app.test_client()
    r = c.get("/login")
    html = r.get_data(as_text=True)
    assert 'data-app="ingazi"' in html and "help-data.json" in html and "https://bwiyandai.onrender.com" in r.headers["Content-Security-Policy"]
    assert 'data-help="I forgot my password"' in html and "data-help" in c.get("/nothing-here").get_data(as_text=True)
    know = json.loads(c.get("/static/help-data.json").data)
    assert know["app"] == "ingazi" and len(know["qa"]) > 8 and all(x["en"] for x in know["qa"])
    with c.session_transaction() as s:
        s["lang"] = "rw"
    assert "Ubufasha bwo kwinjira" in c.get("/login").get_data(as_text=True)
    from ingazi.language import _find
    assert _find("Something nobody translated") is None
    assert Path(ingazi.__file__).with_name("kinyarwanda.csv").read_text(encoding="utf-8").count("\n") > 1500
