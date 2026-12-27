"""My documents (uploaded academic and professional papers) and the CV and letter maker."""
import io
import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, send_file, url_for

from .. import access, docmaker, media
from ..access import sellable
from ..ai import company as ai_company
from ..db import get_db
from ..helpers import TYPES, MAGIC, FormError, choice, now, row_id, text
from ..security import need, slow_down, unchecked
from ..ui import a, act, field, form, join, note, page

bp = Blueprint("documents", __name__)
KINDS = {"cv": "CV / resume", "transcript": "Academic transcript", "degree": "Degree or diploma", "certificate": "Certificate", "letter": "Letter or recommendation", "research": "Research or publication", "other": "Other"}
ALLOWED = ("pdf", "docx", "jpg", "jpeg", "png")


def _store(kind, title, name, data):
    db, me = get_db(), g.user
    if db.val("SELECT COUNT(*) FROM docs WHERE user_id=?", me["id"]) >= access.amount(me, "documents"):
        raise FormError(f"{access.amount(me, 'documents')} documents is the limit. Remove one first.")
    did = db.insert("docs", user_id=me["id"], kind=kind, title=title, at=now())
    db.insert("files", name=name, mime=TYPES[name.rsplit(".", 1)[-1].lower()], size=len(data), data=data, owner_id=me["id"], context="doc", context_id=did)


@bp.route("/documents", methods=["GET", "POST"])
@need()
def index():
    db, me = get_db(), g.user
    if request.method == "POST":
        do = request.form.get("do")
        if do == "upload":
            up = request.files.get("file")
            name = (up.filename if up else "").replace("\\", "/").split("/")[-1][-120:].replace("\r", "").replace("\n", "")
            ext = name.rsplit(".", 1)[-1].lower()
            if ext not in ALLOWED:
                raise FormError("Choose a PDF, DOCX, JPG or PNG file.")
            data = up.read(5 * 1024 * 1024 + 1)
            if len(data) > 5 * 1024 * 1024 or not data or not data.startswith(MAGIC[ext]):
                raise FormError("The file must be a real " + ext.upper() + " up to 5 MB.")
            _store(choice("kind", KINDS, "type"), text("title", limit=120), name, data)
            flash("Saved. Only you can open it.", "green")
        else:
            did = row_id("id", "document", "SELECT 1 AS x FROM docs WHERE id=? AND user_id=?", me["id"])
            if do == "link":
                missing = unchecked(me)
                if missing:
                    raise FormError(missing[0])
                db.update("docs", did, token=secrets.token_urlsafe(24))
            elif do == "unlink":
                db.update("docs", did, token="")
            elif do == "remove":
                db.run("DELETE FROM files WHERE context='doc' AND context_id=?", did)
                db.run("DELETE FROM docs WHERE id=?", did)
        return redirect(url_for("documents.index"))
    url, blocks = url_for("documents.index"), []
    for d in db.all("SELECT d.*,f.id AS file_id,f.name FROM docs d JOIN files f ON f.context='doc' AND f.context_id=d.id WHERE d.user_id=? ORDER BY d.id DESC", me["id"]):
        link = url_for("documents.shared", token=d["token"], _external=True) if d["token"] else ""
        blocks.append(note(join(a(d["title"], "files.show", file_id=d["file_id"]), f"{KINDS.get(d['kind'], '')} · {d['at'][:10]}", f"Link: {link}" if link else "",
                                act("Stop the link", url, "ghost", do="unlink", id=d["id"]) if link else act("Make a link to share", url, "ghost", do="link", id=d["id"]),
                                act("Remove", url, "ghost", "Remove this document?", do="remove", id=d["id"])), "blue"))
    return page("My documents", note(a("Make a CV or letter from a form", "documents.make"), "green"),
                form("Upload a document", url, [field("do", "", "hidden", value="upload"), field("kind", "Type", "select", options=list(KINDS.items())), field("title", "Title", maxlength=120), field("file", "File (PDF, DOCX, JPG, PNG)", "file", accept=".pdf,.docx,.jpg,.jpeg,.png")], "Upload", open=True),
                *(blocks or [note("No document yet.", "blue")]))


@bp.get("/d/<token>")
def shared(token):
    db = get_db()
    f = db.one("SELECT f.* FROM docs d JOIN users u ON u.id=d.user_id JOIN files f ON f.context='doc' AND f.context_id=d.id WHERE d.token=? AND d.token<>'' AND u.active=1 AND u.state<>'closed'", token[:64]) or abort(404)
    return media.serve(f, public=True)


def _prefill():
    db, me = get_db(), g.user
    items = db.all("SELECT * FROM items WHERE user_id=? ORDER BY ends DESC,starts DESC,id DESC", me["id"])
    def lines(*kinds):
        return "\n".join(", ".join(x for x in (i["title"], i["place"], " to ".join(y for y in (i["starts"], i["ends"]) if y)) if x) for i in items if i["kind"] in kinds)
    return dict(names=me["names"], contact=", ".join(x for x in (me["phone"], me["email"], me["place"]) if x), headline=me["headline"], summary=me["about"], target="", organisation="", why="", referees="",
                education=lines("study"), experience=lines("work", "volunteer"), projects=lines("project", "publication"), languages=lines("language"), certificates=lines("certificate", "award"),
                skills="\n".join(r["name"] for r in db.all("SELECT name FROM skills WHERE user_id=? ORDER BY name", me["id"])))


@bp.route("/documents/make", methods=["GET", "POST"])
@sellable("cv", "Make a CV or letter", "POST")
@need()
def make():
    ai = ai_company()
    if request.method == "POST":
        kind = choice("kind", docmaker.KINDS, "document")
        d = {name: text(name, label, False, 3000 if big else 200) for name, label, big in docmaker.FIELDS}
        if not d["names"]:
            raise FormError("Fill in your names.")
        if request.form.get("ai") and ai:
            slow_down(f"ai{g.user['id']}", 5)
            get_db().commit()  # the count stays even when the writer fails
            content = docmaker.with_ai(kind, d)
        else:
            content = docmaker.draft(kind, d)
        return render_template("draft.html", title=docmaker.KINDS[kind], content=content, kind=kind)
    v = _prefill()
    fields = [field("kind", "Document", "select", options=list(docmaker.KINDS.items()))]
    fields += [field(name, label, "textarea" if big else "text", name == "names", v[name]) for name, label, big in docmaker.FIELDS]
    if ai:
        fields.append(field("ai", f"Let AI write it. What I typed in this form is sent to {ai}, a company outside Rwanda, which may read and keep it.", "checkbox", False))
    return page("Make a CV or letter", note("Filled from your profile. Change anything, then make the draft. You can edit the draft before downloading.", "blue"),
                form("Your information", url_for("documents.make"), fields, "Make the draft", open=True, tone="green"))


@bp.post("/documents/download")
@need()
def download():
    content = text("content", "Document", limit=20000)
    title = docmaker.KINDS[choice("kind", docmaker.KINDS, "document")]
    how = choice("format", ("pdf", "docx", "save_pdf", "save_docx"), "format")
    ext = how.rsplit("_", 1)[-1]
    data = docmaker.as_pdf(content) if ext == "pdf" else docmaker.as_docx(content)
    name = f"{title.split(' /')[0].replace(' ', '-')}.{ext}"
    if how.startswith("save_"):
        _store("cv" if request.form["kind"] == "cv" else "letter", title, name, data)
        flash("Saved in My documents.", "green")
        return redirect(url_for("documents.index"))
    return send_file(io.BytesIO(data), mimetype=TYPES[ext], as_attachment=True, download_name=name)
