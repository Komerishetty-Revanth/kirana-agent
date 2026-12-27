"""Read the text of a photo of a bill, on this server.

Nothing is written to disk. The photo is decoded in memory, cleaned up with Pillow, turned
to upright if Tesseract's orientation check says so, read by Tesseract, and then dropped.

Languages come from the Tesseract packs installed on the server: English is required,
Hindi and Telugu are used when present. The Dockerfile installs all three.
"""

from __future__ import annotations

import base64
import binascii
import io
import re

import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

PHOTO_READ_PATH = "/api/purchases/read"
# Base64 adds about a third to the size of the photo, so the request limit is larger than the photo limit.
REQUEST_LIMIT = 12 * 1024 * 1024
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 30_000_000
WANTED_LANGS = ("eng", "hin", "tel")
# Tesseract reads small print poorly, so narrow photos are scaled up to this width.
TARGET_WIDTH = 2000
# "--psm 6": a single uniform block of text, which suits a bill's table rows.
TESSERACT_CONFIG = "--psm 6"


class PhotoError(ValueError):
    """A problem with the photo that is safe to show to the user."""


def tesseract_languages() -> list[str]:
    try:
        return list(pytesseract.get_languages(config=""))
    except pytesseract.TesseractNotFoundError as exc:
        raise PhotoError("Photo reading is not set up on this server.") from exc


def decode_base64(value: str) -> bytes:
    """Accepts plain base64 or a data URL such as 'data:image/jpeg;base64,...'."""
    value = "".join(value.split())
    if value.startswith("data:") and "," in value:
        value = value.split(",", 1)[1]
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PhotoError("That photo could not be read.") from exc


def open_photo(data: bytes) -> Image.Image:
    if not data:
        raise PhotoError("That photo is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise PhotoError("That photo is larger than 8 MB.")
    try:
        image = Image.open(io.BytesIO(data))
        if image.width * image.height > MAX_PIXELS:
            raise PhotoError("That photo is too large to read.")
        image.load()
    except PhotoError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise PhotoError("That file is not a photo I can read.") from exc
    # Phones store the rotation in metadata; apply it so the text is the right way up.
    return ImageOps.exif_transpose(image)


def prepare(image: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(image)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    if gray.width < TARGET_WIDTH:
        scale = min(3.0, TARGET_WIDTH / gray.width)
        gray = gray.resize(
            (round(gray.width * scale), round(gray.height * scale)),
            Image.Resampling.LANCZOS,
        )
    return gray


def _upright(image: Image.Image) -> Image.Image:
    """Rotate the photo when Tesseract's orientation check finds it turned sideways."""
    try:
        osd = pytesseract.image_to_osd(image)
    except pytesseract.TesseractError:
        return image
    match = re.search(r"Rotate:\s*(\d+)", osd)
    angle = int(match.group(1)) if match else 0
    if angle in (90, 180, 270):
        return image.rotate(-angle, expand=True)  # PIL rotates counter-clockwise
    return image


def read_text(data: bytes) -> str:
    installed = tesseract_languages()
    langs = [lang for lang in WANTED_LANGS if lang in installed]
    if "eng" not in langs:
        raise PhotoError("English text reading is not installed on this server.")
    image = _upright(prepare(open_photo(data)))
    try:
        return pytesseract.image_to_string(image, lang="+".join(langs), config=TESSERACT_CONFIG)
    except pytesseract.TesseractError as exc:
        raise PhotoError("Could not read the photo.") from exc