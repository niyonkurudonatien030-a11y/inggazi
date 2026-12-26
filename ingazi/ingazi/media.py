"""Photos, video and audio of a post. Up to 4 photos, or 1 video, or 1 audio file, or 1 document."""
import io

from flask import g, request, send_file

from . import identity
from .db import get_db
from .helpers import TYPES, MAGIC, FormError

MEDIA = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm",
         "mp3": "audio/mpeg", "m4a": "audio/mp4", "ogg": "audio/ogg", "opus": "audio/ogg", "wav": "audio/wav", "aac": "audio/aac"}
LIMIT = {"image": 5, "video": 20, "audio": 10, "application": 5, "text": 2}  # MB


def _real(ext, data):
    """The first bytes must fit the name, so a renamed page or program is refused."""
    head = data[:16]
    if ext in ("mp4", "m4v", "m4a", "mov"):
        return head[4:8] == b"ftyp" or ext == "mov" and head[4:8] in (b"moov", b"wide", b"mdat")
    if ext == "webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if ext in ("ogg", "opus"):
        return head.startswith(b"OggS")
    if ext == "wav":
        return head.startswith(b"RIFF") and head[8:12] == b"WAVE"
    if ext == "mp3":
        return head.startswith(b"ID3") or len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0
    if ext == "aac":
        return len(head) > 1 and head[0] == 0xFF and head[1] & 0xF0 == 0xF0
    return head.startswith(MAGIC[ext])


def save_media(post_id):
    uploads = [u for u in request.files.getlist("file") if u and u.filename]
    if not uploads:
        return 0
    if len(uploads) > 4:
        raise FormError("Choose at most 4 photos.")
    found = []
    for up in uploads:
        name = up.filename.replace("\\", "/").split("/")[-1].replace("\r", "").replace("\n", "")[-120:]
        ext = name.rsplit(".", 1)[-1].lower()
        mime = MEDIA.get(ext) or TYPES.get(ext)
        if not mime:
            raise FormError("Allowed: photos, video (mp4, mov, webm), audio (mp3, m4a, ogg, wav) and documents.")
        most = LIMIT[mime.split("/")[0]]
        data = up.read(most * 1024 * 1024 + 1)
        if len(data) > most * 1024 * 1024:
            raise FormError(f"{name} is larger than {most} MB.")
        if not data or not _real(ext, data):
            raise FormError(f"{name} is empty or is not a real .{ext} file.")
        if mime.startswith("image/"):  # removes hidden data, such as where the photo was taken
            data, mime, name = identity.clean_image(data), "image/jpeg", name.rsplit(".", 1)[0] + ".jpg"
        found.append((name, mime, data))
    if len(found) > 1 and not all(m.startswith("image/") for _, m, _ in found):
        raise FormError("Several files at once must all be photos.")
    db = get_db()
    for name, mime, data in found:
        db.insert("files", name=name, mime=mime, size=len(data), data=data, owner_id=g.user["id"], context="post", context_id=post_id)
    return len(found)


def serve(f, public=False):
    """Sends a stored file. Video and audio can be read in pieces, which phones need in order to play them."""
    kind = f["mime"].split("/")[0]
    name = "".join(c if c.isalnum() and c.isascii() or c in "._-" else "_" for c in f["name"])
    r = send_file(io.BytesIO(bytes(f["data"])), mimetype=f["mime"], conditional=True, as_attachment=kind not in ("image", "video", "audio"), download_name=name, etag=f"{f['id']}-{f['size']}")
    r.headers["Cache-Control"] = "public, max-age=300" if public else "private, max-age=86400"
    r.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'"
    return r
