"""Identity photos and documents: cleaned, then stored encrypted.

The key derivation is the one Hafi Connect used, so its stored files stay readable
when FILE_KEY has the value of the old HAFI_FILE_KEY.
"""
import base64
import hashlib
import io
import warnings

import requests
from cryptography.fernet import Fernet
from flask import current_app
from PIL import Image, ImageOps

from .helpers import FormError

AI_LABELS = [b"trainedalgorithmicmedia", b"midjourney", b"stable diffusion", b"dall-e"]


def _fernet():
    secret = current_app.config["FILE_KEY"].encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret).digest()))


def seal_bytes(data):
    return _fernet().encrypt(data)


def open_bytes(data):
    return _fernet().decrypt(bytes(data))


def read_photo(upload, label):
    """A JPEG without hidden data (such as the place where it was taken)."""
    data = upload.read(5 * 1024 * 1024 + 1) if upload and upload.filename else b""
    if not 0 < len(data) <= 5 * 1024 * 1024:
        raise FormError(f"{label}: choose a JPG or PNG photo up to 5 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            if image.format not in ("JPEG", "PNG", "WEBP") or min(image.size) < 300 or image.width * image.height > 50_000_000:
                raise ValueError
            flagged = any(x in data.lower() for x in AI_LABELS) or bool({"parameters", "prompt", "workflow"} & set(image.info))
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1600, 1600))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=85)
    except Exception:  # damaged or hostile files are simply refused
        raise FormError(f"{label}: this is not a usable photo (at least 300 by 300).") from None
    if flagged:
        raise FormError(f"{label} looks AI-generated. Add a real photo taken with a camera.")
    return out.getvalue()


def ai_note(jpeg, label):
    """Refuses a photo the detector calls AI-made. Returns the note for the checker."""
    c = current_app.config
    score = None
    if c["SIGHTENGINE_USER"] and c["SIGHTENGINE_SECRET"]:
        try:
            reply = requests.post("https://api.sightengine.com/1.0/check.json", timeout=15,
                                  data={"models": "genai", "api_user": c["SIGHTENGINE_USER"], "api_secret": c["SIGHTENGINE_SECRET"]},
                                  files={"media": ("photo.jpg", jpeg, "image/jpeg")}).json()
            score = float(reply["type"]["ai_generated"])
        except Exception:
            current_app.logger.warning("AI photo check failed", exc_info=True)
    if score is None:
        return f"{label}: not checked by a detector, look carefully"
    if score >= c["AI_LIMIT"]:
        raise FormError(f"{label} looks AI-generated. Add a real photo taken with a camera.")
    return f"{label}: AI score {score:.0%}"


def clean_image(data):
    """A JPEG of any size without hidden data."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            if image.width * image.height > 50_000_000:
                raise ValueError
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1600, 1600))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=85)
    except Exception:
        raise FormError("This is not a usable photo.") from None
    return out.getvalue()
