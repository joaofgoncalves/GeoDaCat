"""Makes what format libraries say fit for JSON and the database. Runs only in a worker process.

Old files hold text in the encoding of some computer, without naming it, and numbers that are not
finite. Neither may keep a file out of the catalogue.
"""

import json
import locale
import math
import re
from typing import Any

# GDAL marks each byte that is no UTF-8 with half of a character. JSON would hand it on unseen.
MARKED = re.compile(r"(?<!\\ud[89ab][0-9a-f]{2})\\u(?:d[89ab][0-9a-f]{2}(?!\\ud[c-f])|d[c-f])")


def usual_encoding() -> str:
    """That of old programs on this computer. Its files are most likely in it."""
    name = locale.getencoding()
    return "cp1252" if name.lower().replace("-", "") == "utf8" else name


def readable(text: str | bytes) -> str:
    if isinstance(text, str):
        try:
            text.encode()
            return text
        except UnicodeEncodeError:
            text = text.encode("utf-8", "surrogateescape" if escaped(text) else "replace")
    try:
        return text.decode()
    except UnicodeDecodeError:
        return text.decode(usual_encoding(), "replace")


def escaped(text: str) -> bool:
    return all(not "\ud800" <= c <= "\udfff" or "\udc80" <= c <= "\udcff" for c in text)


def clean(value: Any) -> Any:
    """Text that can be read, and no numbers that JSON does not know."""
    if isinstance(value, str | bytes):
        return readable(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {clean(key): clean(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [clean(item) for item in value]
    return value


def known(facts: dict[str, Any]) -> dict[str, Any]:
    """Without lists of numbers that lack one, because half an extent is none."""
    return {
        key: None
        if isinstance(value, list | tuple)
        and any(isinstance(v, float) and not math.isfinite(v) for v in value)
        else value
        for key, value in facts.items()
    }


def to_line(answer: dict[str, Any]) -> str:
    """As JSON. Nearly all answers are fine as they are, so only the others are gone through."""
    try:
        text = json.dumps(answer, allow_nan=False)
        if not MARKED.search(text):
            return text
    except (ValueError, TypeError):
        pass
    return json.dumps(clean(answer))
