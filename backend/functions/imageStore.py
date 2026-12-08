"""Persists images from the image-translate feature to local disk,
compressed first so storage cost stays negligible.

A phone photo straight off the camera is typically 3-4MB at 3000x4000px --
far more resolution and file size than anything here actually needs (the
vision model doesn't need 12 megapixels to read a menu, and neither does a
human looking back at their own scan history later). Resizing to a modest
max dimension and re-encoding as WebP before writing to disk cuts that by
90%+ in practice, which is what makes storing these on the NAS's own disk
a genuine non-issue rather than something that needs cloud storage
economics thought through.

Deliberately NOT using audioStore.py's in-memory-buffer-then-write pattern
here -- there's no equivalent "whole-file post-processing" step images
need the way audio needed loudness normalization, so a plain
compress-and-write is enough.
"""

import io
import os
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image

IMAGE_DIR = Path(os.getenv("IMAGE_STORE_DIR", "/app/data/images"))

MAX_DIMENSION = 1024  # px, longest side
WEBP_QUALITY = 80  # good visual quality, small file size


def compress_image(raw_bytes: bytes) -> bytes:
    """Resize to MAX_DIMENSION on the longest side (never upscales a
    smaller image) and re-encode as WebP. Returns the compressed bytes;
    does not touch disk -- callers decide whether/where to persist them.
    """
    img = Image.open(io.BytesIO(raw_bytes))

    # Flatten transparency onto white -- WebP handles alpha fine, but a
    # photo of a menu/sign has no meaningful transparency and this avoids
    # any downstream surprise from an unexpected alpha channel.
    if img.mode in ("RGBA", "LA", "P"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        background.paste(img, mask=img.split()[-1])
        img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")

    if max(img.size) > MAX_DIMENSION:
        img.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.LANCZOS)

    out = io.BytesIO()
    img.save(out, format="WEBP", quality=WEBP_QUALITY)
    return out.getvalue()


def save_image(raw_bytes: bytes) -> str:
    """Compresses and writes an image to disk. Returns the filename
    (not the full path) -- storage.py records reference images by
    filename the same way they already reference audio filenames.
    """
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    compressed = compress_image(raw_bytes)

    filename = f"{uuid.uuid4()}.webp"
    (IMAGE_DIR / filename).write_bytes(compressed)
    return filename


def image_path_for(filename: str) -> Path:
    return IMAGE_DIR / filename


def delete_image(filename: Optional[str]) -> None:
    if filename:
        image_path_for(filename).unlink(missing_ok=True)
