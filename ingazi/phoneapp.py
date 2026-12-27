"""The Android app file that the Download button gives, and the paper that ties it to this website.

The first file comes with the code, in ingazi/app. The administrator can upload a newer .zip of pwabuilder.com, which then goes first. Only the .apk and assetlinks.json are kept.
The signing key inside the .zip is never read and never saved."""
import io
import json
import re
import zipfile
from pathlib import Path

from flask import g

from .db import get_db
from .helpers import FormError, setting

MB = 1024 * 1024
APK = "application/vnd.android.package-archive"
HERE = Path(__file__).parent / "app"  # Ingazi.apk and assetlinks.json that come with the code


def current():
    """The app file without its bytes: the uploaded one, or the one that comes with the code (id 0), or None. Asked once for each page."""
    if "phoneapp" not in g:
        g.phoneapp = get_db().one("SELECT id,name,size FROM files WHERE context='app' ORDER BY id DESC LIMIT 1")
        own = HERE / "Ingazi.apk"
        if not g.phoneapp and own.is_file():
            g.phoneapp = {"id": 0, "name": "Ingazi.apk", "size": own.stat().st_size}
    return g.phoneapp


def _names(data):
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError):
        raise FormError("This file is not a real .zip or .apk file.")


def _links(raw):
    """Keeps only the package name and the fingerprints, written again by us."""
    try:
        found = [x["target"] for x in json.loads(raw)]
        out = [(str(t["package_name"]), [str(s).upper() for s in t["sha256_cert_fingerprints"]]) for t in found if t.get("namespace") == "android_app"]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise FormError("assetlinks.json in this package cannot be read.")
    good = [(n, s) for n, s in out if re.fullmatch(r"[A-Za-z]\w*(\.[A-Za-z]\w*)+", n) and s and all(re.fullmatch(r"([0-9A-F]{2}:){31}[0-9A-F]{2}", x) for x in s)]
    if not good or len(good) != len(out):
        raise FormError("assetlinks.json in this package is not complete.")
    return json.dumps([{"relation": ["delegate_permission/common.handle_all_urls"], "target": {"namespace": "android_app", "package_name": n, "sha256_cert_fingerprints": s}} for n, s in good])


def open_package(data):
    """(the .apk, the text of assetlinks.json or '') from an .apk or from the .zip of PWABuilder."""
    pack, links = _names(data), ""
    if "AndroidManifest.xml" not in pack.namelist():
        inside = [i for i in pack.infolist() if i.filename.lower().endswith(".apk")]
        if not inside:
            raise FormError("There is no .apk file in this .zip. Choose the Android package.")
        if len(inside) > 1:
            inside = [i for i in inside if "unsigned" not in i.filename.lower()][:1] or inside[:1]
        paper = [i for i in pack.infolist() if i.filename.split("/")[-1] == "assetlinks.json"]
        if inside[0].file_size > 10 * MB or paper and paper[0].file_size > 20000:
            raise FormError("The app file is larger than 10 MB.")
        try:
            data, links = pack.read(inside[0]), _links(pack.read(paper[0])) if paper else ""
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
            raise FormError("This .zip is damaged. Download it again.")
        pack = _names(data)
    if len(data) > 10 * MB:
        raise FormError("The app file is larger than 10 MB.")
    if not {"AndroidManifest.xml", "classes.dex"} <= set(pack.namelist()):
        raise FormError("This .apk is not a complete Android app.")
    return data, links


def content(f):
    return bytes(get_db().val("SELECT data FROM files WHERE id=?", f["id"])) if f["id"] else (HERE / "Ingazi.apk").read_bytes()


def links():
    """Both papers, so phones with the first app keep working after an upload."""
    own = HERE / "assetlinks.json"
    out = json.loads(setting("assetlinks") or "[]")
    if own.is_file():
        out += [x for x in json.loads(_links(own.read_text())) if x not in out]
    return json.dumps(out)
