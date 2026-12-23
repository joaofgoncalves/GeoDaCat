"""Fonts on Linux, where those of Windows are missing.

Maps and pictures name fonts that every Windows has. Free ones with the same widths of letters
stand in for them, so lines break at the same places (ADR 17). They are known to this process
only: nothing is installed. For other scripts fontconfig finds a font of the system.
"""

import ctypes
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

OWN = Path(__file__).parent / "composer" / "fonts"
STANDINS = OWN / "standins"

# The later ones have letters that the first does not have.
INSTEAD = {
    "Segoe UI": ("Selawik", "Liberation Sans"),
    "Arial": ("Liberation Sans",),
    "Calibri": ("Carlito", "Liberation Sans"),
    "Times New Roman": ("Liberation Serif",),
    "Georgia": ("Gelasio", "Liberation Serif"),
}


class Found(NamedTuple):
    name: str
    file: Path
    number: int  # in a file with several fonts
    italic: bool


# From fontconfig.h, unchanged for twenty years.
MATCH_PATTERN, MATCHED = 0, 0


@lru_cache(maxsize=1)
def fontconfig() -> ctypes.CDLL:
    """The library that Cairo uses as well, so both know the same fonts."""
    beside = Path(sys.prefix) / "lib" / "libfontconfig.so.1"
    lib = ctypes.CDLL(str(beside) if beside.exists() else "libfontconfig.so.1")
    pointer, text, number = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    for name, result, *arguments in (
        ("FcConfigAppFontAddDir", number, pointer, text),
        ("FcPatternCreate", pointer),
        ("FcPatternDestroy", None, pointer),
        ("FcPatternAddInteger", number, pointer, text, number),
        ("FcPatternAddString", number, pointer, text, text),
        ("FcPatternAddBool", number, pointer, text, number),
        ("FcPatternAddCharSet", number, pointer, text, pointer),
        ("FcPatternGetString", number, pointer, text, number, pointer),
        ("FcPatternGetInteger", number, pointer, text, number, pointer),
        ("FcPatternGetMatrix", number, pointer, text, number, pointer),
        ("FcCharSetCreate", pointer),
        ("FcCharSetAddChar", number, pointer, ctypes.c_uint32),
        ("FcCharSetDestroy", None, pointer),
        ("FcConfigSubstitute", number, pointer, pointer, number),
        ("FcDefaultSubstitute", None, pointer),
        ("FcFontMatch", pointer, pointer, pointer, pointer),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, arguments
    for folder in (OWN, STANDINS):
        lib.FcConfigAppFontAddDir(None, str(folder).encode())
    return lib


def best(
    letters: str = "", bold: bool = False, italic: bool = False, name: str = ""
) -> Found | None:
    """What fontconfig thinks is nearest."""
    lib = fontconfig()
    wanted, charset = lib.FcPatternCreate(), lib.FcCharSetCreate()
    try:
        for letter in set(letters):
            lib.FcCharSetAddChar(charset, ord(letter))
        if letters:
            lib.FcPatternAddCharSet(wanted, b"charset", charset)
        if name:
            lib.FcPatternAddString(wanted, b"family", name.encode())
        lib.FcPatternAddInteger(wanted, b"weight", 200 if bold else 80)
        lib.FcPatternAddInteger(wanted, b"slant", 100 if italic else 0)
        lib.FcPatternAddBool(wanted, b"scalable", 1)
        lib.FcConfigSubstitute(None, wanted, MATCH_PATTERN)
        lib.FcDefaultSubstitute(wanted)
        outcome = ctypes.c_int()
        found = lib.FcFontMatch(None, wanted, ctypes.byref(outcome))
    finally:
        lib.FcCharSetDestroy(charset)
        lib.FcPatternDestroy(wanted)
    if not found:
        return None
    try:
        texts, numbers = [], []
        for field in (b"family", b"file"):
            text = ctypes.c_char_p()
            if lib.FcPatternGetString(found, field, 0, ctypes.byref(text)) != MATCHED:
                return None
            texts.append(os.fsdecode(text.value or b""))
        for field in (b"index", b"slant"):
            number = ctypes.c_int(0)
            lib.FcPatternGetInteger(found, field, 0, ctypes.byref(number))
            numbers.append(number.value)
        # Fontconfig calls a font italic that has to be made so, and gives a matrix for it.
        made = lib.FcPatternGetMatrix(found, b"matrix", 0, ctypes.byref(ctypes.c_void_p()))
        italic = numbers[1] > 0 and made != MATCHED
        # The upper half of the number says which form of a variable font.
        return Found(texts[0], Path(texts[1]), numbers[0] & 0xFFFF, italic)
    finally:
        lib.FcPatternDestroy(found)


@lru_cache(maxsize=256)
def of_the_system(letters: str, bold: bool = False) -> Found | None:
    """A font that has these letters, or most of them."""
    return best(letters, bold) if letters else None


@lru_cache(maxsize=64)
def has_italic(name: str, bold: bool = False) -> bool:
    found = best(name=name, bold=bold, italic=True)
    return found is not None and found.italic
