"""Logos are decoded once in a reader. Only bounded RGBA pixels leave that process."""

import base64
import io
from typing import Any

from PIL import Image, ImageOps

from geodacat.crawl.readers import ReaderProcess
from geodacat.errors import Refused

MAX_BYTES = 5_000_000


def decoded(encoded: str) -> dict[str, Any]:
    with Image.open(io.BytesIO(base64.b64decode(encoded)), formats=["PNG", "JPEG"]) as image:
        if image.width * image.height > 24_000_000:
            return {"status": "unreadable"}
        image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
        return {
            "status": "read",
            "width": rgba.width,
            "height": rgba.height,
            "pixels": base64.b64encode(rgba.tobytes()).decode("ascii"),
        }


def prepare(content: bytes) -> dict[str, Any]:
    reader = ReaderProcess(limit=30, in_front=True)
    try:
        answer = reader.ask(
            {"do": "logo", "path": "logo", "image": base64.b64encode(content).decode("ascii")}
        )
    finally:
        reader.close()
    if answer["status"] != "read":
        raise Refused("Choose a PNG or JPEG with at most 24 million pixels.")
    return answer
