"""Draws pages. The only file that knows Cairo (ADR 14).

A page is a function that draws on a `Sheet`. The same function makes the picture on the screen,
PNG, PDF and SVG. Lengths are millimetres from the top left corner, sizes of text are points,
colours are `#rrggbb`. Nothing here opens a file of the user.
"""

import ctypes
import io
import itertools
import math
import struct
import sys
import zlib
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any, BinaryIO, Literal
from xml.sax.saxutils import escape

import cairo
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from geodacat import fonts

INCH = 25.4  # millimetres
POINT = INCH / 72  # millimetres
ROWS = 1024  # pixels in a strip of a large page
MOST = 200_000_000  # pixels of a page
CAIRO = "cairo.dll" if sys.platform == "win32" else "libcairo.so.2"  # loaded with `cairo` above

# Every Windows has these, and `fonts.py` knows what stands in for them on Linux. The later ones
# are for scripts that the chosen one does not have.
FONT = "Segoe UI"
OTHER_FONTS: tuple[str, ...] = (
    "Segoe UI",
    "Arial",
    "Microsoft YaHei",
    "Yu Gothic",
    "Malgun Gothic",
    "Nirmala UI",
)
BOXES = "Liberation Sans"  # of our own on Linux

Array = NDArray[Any]
Box = tuple[float, float, float, float]  # left, top, width, height
Dash = Literal["solid", "dashed", "dotted", "dash-dot"]
Blend = Literal["normal", "multiply"]
Align = Literal["left", "middle", "right"]

# In widths of the line. A round dot is a dash without length and with round ends. Cairo draws
# such dots only when there is nothing else in the pattern, so between dashes they are square.
DASHES: dict[Dash, tuple[float, ...]] = {
    "solid": (),
    "dashed": (5, 3),
    "dotted": (0, 2.5),
    "dash-dot": (7, 2.5, 1.2, 2.5),
}
THINNEST = 0.25  # millimetres; the dashes of thinner lines do not get any shorter


@dataclass(frozen=True)
class Line:
    colour: str = "#1b2530"
    width: float = 0.3
    dash: Dash = "solid"
    casing: str | None = None  # a second colour along both sides, as for roads
    casing_width: float = 0.25  # on each side


@dataclass(frozen=True)
class Lettering:
    size: float = 9  # points
    colour: str = "#1b2530"
    bold: bool = False
    italic: bool = False
    font: str = FONT
    halo: str | None = None
    halo_width: float = 0.5
    align: Align = "left"


Page = Callable[["Sheet"], None]


def rgb(colour: str) -> tuple[float, float, float]:
    value = int(colour.removeprefix("#"), 16)
    return (value >> 16 & 255) / 255, (value >> 8 & 255) / 255, (value & 255) / 255


def options() -> cairo.FontOptions:
    """Letters keep their exact widths, or texts would be longer on the screen than in print."""
    found = cairo.FontOptions()
    found.set_hint_style(cairo.HINT_STYLE_NONE)
    found.set_hint_metrics(cairo.HINT_METRICS_OFF)
    found.set_antialias(cairo.ANTIALIAS_GRAY)
    return found


@lru_cache(maxsize=3)
def private_font(font: str) -> None:
    if sys.platform == "win32":
        load = ctypes.WinDLL("gdi32").AddFontResourceExW
        load.argtypes = (ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p)
        for file in Path(__file__).with_name("fonts").glob(font.replace(" ", "") + "-*.ttf"):
            load(str(file), 0x10, None)  # FR_PRIVATE, available only to this process


@lru_cache(maxsize=12)
def windows_face(font: str, bold: bool, italic: bool) -> cairo.FontFace:
    """DirectWrite's system collection omits private fonts. Ask Cairo for a GDI face.
    The first five slots of pycairo's public C API are defined in py3cairo.h.
    FontFace_FromFontFace takes ownership of the new cairo_font_face_t.
    """

    class LogFont(ctypes.Structure):
        _fields_ = [
            ("height", ctypes.c_long),
            ("width", ctypes.c_long),
            ("escapement", ctypes.c_long),
            ("orientation", ctypes.c_long),
            ("weight", ctypes.c_long),
            ("italic", ctypes.c_ubyte),
            ("underline", ctypes.c_ubyte),
            ("strike", ctypes.c_ubyte),
            ("charset", ctypes.c_ubyte),
            ("precision", ctypes.c_ubyte * 4),
            ("name", ctypes.c_wchar * 32),
        ]

    private_font(font)
    request = LogFont(weight=700 if bold else 400, italic=int(italic), charset=1, name=font)
    make = ctypes.CDLL(CAIRO).cairo_win32_font_face_create_for_logfontw
    make.argtypes = [ctypes.POINTER(LogFont)]
    make.restype = ctypes.c_void_p
    capsule = ctypes.pythonapi.PyCapsule_Import
    capsule.argtypes = [ctypes.c_char_p, ctypes.c_int]
    capsule.restype = ctypes.POINTER(ctypes.c_void_p)
    api = capsule(b"cairo.CAPI", 0)
    wrap = ctypes.PYFUNCTYPE(ctypes.py_object, ctypes.c_void_p)(api[4])
    result: cairo.FontFace = wrap(make(ctypes.byref(request)))
    return result


@lru_cache(maxsize=256)
def face_of(font: str, bold: bool, italic: bool, letters: str) -> tuple[cairo.FontFace, bool]:
    """The chosen font, or the first other one that has all of these letters.

    And whether it must be made to lean, because it has no italic. Windows does that by itself."""
    slant = cairo.FONT_SLANT_ITALIC if italic else cairo.FONT_SLANT_NORMAL
    weight = cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL
    size, plain = cairo.Matrix(10, 0, 0, 10), cairo.Matrix()
    chosen: cairo.FontFace = cairo.ToyFontFace(font, slant, weight)
    if sys.platform == "win32" and font in (
        "IBM Plex Sans Condensed",
        "IBM Plex Serif",
        "IBM Plex Mono",
    ):
        chosen = windows_face(font, bold, italic)
    others = OTHER_FONTS
    if sys.platform != "win32":
        fonts.fontconfig()  # makes our own known to Cairo
        font, *more = fonts.INSTEAD.get(font, (font, BOXES))
        chosen = cairo.ToyFontFace(font, slant, weight)
        elsewhere = fonts.of_the_system(letters, bold)
        others = (*more, *([elsewhere.name] if elsewhere else []))
    for name in (font, *others):
        face = chosen if name == font else cairo.ToyFontFace(name, slant, weight)
        scaled = cairo.ScaledFont(face, size, plain, options())
        glyphs: Any = scaled.text_to_glyphs(0, 0, letters, False)
        if all(glyph.index for glyph in glyphs):  # 0 is the empty box
            break
    else:  # an empty box for a letter that no font has
        face = chosen if sys.platform == "win32" else cairo.ToyFontFace(BOXES, slant, weight)
        name = BOXES
    leans = italic and sys.platform != "win32" and not fonts.has_italic(name, bold)
    return face, leans


class Sheet:
    """A page that is being drawn."""

    def __init__(self, pen: "cairo.Context[Any]", sharp: bool) -> None:
        self.pen = pen
        self.patterns: dict[tuple[str, str], cairo.SurfacePattern] = {}
        self.sharp = sharp  # PDF and SVG keep lines and texts as such
        pen.set_font_options(options())
        pen.set_line_join(cairo.LINE_JOIN_ROUND)

    def next_page(self) -> None:
        self.pen.show_page()

    # ---------- where and how ----------

    @contextmanager
    def inside(self, box: Box) -> Iterator[None]:
        """Nothing that is drawn here shows outside of the box."""
        self.pen.save()
        self.pen.rectangle(*box)
        self.pen.clip()
        try:
            yield
        finally:
            self.pen.restore()

    @contextmanager
    def layer(self, opacity: float = 1, blend: Blend = "normal") -> Iterator[None]:
        """What is drawn here becomes transparent as a whole, also where it lies over itself."""
        if opacity >= 1 and blend == "normal":
            yield
            return
        pen = self.pen
        pen.push_group()
        try:
            yield
        finally:
            group = pen.pop_group()
            pen.save()
            pen.set_source(group)
            if blend == "multiply":
                pen.set_operator(cairo.OPERATOR_MULTIPLY)
            pen.paint_with_alpha(opacity)
            pen.restore()

    # ---------- what ----------

    def fill(self, box: Box, colour: str) -> None:
        self.pen.rectangle(*box)
        self.pen.set_source_rgb(*rgb(colour))
        self.pen.fill()

    def frame(self, box: Box, line: Line) -> None:
        left, top, width, height = box
        corners = [(left, top), (left + width, top), (left + width, top + height),
                   (left, top + height)]  # fmt: skip
        self.areas([[np.array(corners)]], None, line)

    def picture(self, pixels: Array, box: Box, smooth: bool = True) -> None:
        """Pixels with the channels red, green, blue, opacity, stretched over the box."""
        left, top, width, height = box
        rows, columns = pixels.shape[:2]
        pen = self.pen
        pen.save()
        pen.rectangle(*box)
        pen.clip()
        pen.translate(left, top)
        pen.scale(width / columns, height / rows)
        # A PDF or SVG takes a JPEG as it is, a fifth of the size of the plain pixels. Where there
        # is nothing to see, a mask says so, because a JPEG has no opacity.
        photo = photo_of(pixels) if self.sharp and smooth else None
        holes = photo is not None and not (pixels[..., 3] == 255).all()
        surface = surface_of(pixels if photo is None else photo[0])
        if photo is not None:
            attach_jpeg(surface, photo[1])
        pattern = cairo.SurfacePattern(surface)
        pattern.set_filter(cairo.FILTER_GOOD if smooth else cairo.FILTER_NEAREST)
        if not self.sharp:
            # Or the outermost pixels would fade. A PDF stores the picture as it is.
            pattern.set_extend(cairo.EXTEND_PAD)
        pen.set_source(pattern)
        if holes:
            pen.mask_surface(mask_of(pixels[..., 3]), 0, 0)
        else:
            pen.paint()
        pen.restore()

    def lines(self, parts: Iterable[Array], line: Line) -> None:
        """Every part is an array of places."""
        self.pen.new_path()
        for part in parts:
            self._way(part)
        self._stroke(line)

    def areas(
        self,
        shapes: Iterable[Sequence[Array]],
        fill: str | None,
        outline: Line | None = None,
        pattern: str = "solid",
        pattern_colour: str = "#1b2530",
    ) -> None:
        """Every shape is a list of rings. Rings inside another one are holes."""
        pen = self.pen
        pen.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        for rings in shapes:
            pen.new_path()
            for ring in rings:
                self._way(ring)
                pen.close_path()
            if fill:
                pen.set_source_rgb(*rgb(fill))
                pen.fill_preserve()
            if pattern != "solid":
                self.hatch(pattern, pattern_colour)
            if outline:
                self._stroke(outline)
        pen.new_path()

    def marks(
        self, places: Array, shape: str, across: float, fill: str | None, outline: Line | None
    ) -> None:
        if shape == "circle":
            self.circles(places, across, fill, outline)
            return
        if shape == "square":
            unit = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)])
        elif shape in ("cross", "plus"):
            unit = np.array(
                [
                    (-0.3, -1),
                    (0.3, -1),
                    (0.3, -0.3),
                    (1, -0.3),
                    (1, 0.3),
                    (0.3, 0.3),
                    (0.3, 1),
                    (-0.3, 1),
                    (-0.3, 0.3),
                    (-1, 0.3),
                    (-1, -0.3),
                    (-0.3, -0.3),
                ]
            )
            if shape == "cross":
                unit = unit @ np.array([[0.75, 0.75], [-0.75, 0.75]])
        else:
            count = {"diamond": 4, "triangle": 3, "star": 10, "hexagon": 6}[shape]
            angles = np.arange(count) * 2 * math.pi / count
            unit = np.column_stack([np.sin(angles), -np.cos(angles)])
            if shape == "star":
                unit[1::2] *= 0.45
        self.areas(([place + unit * across / 2] for place in places), fill, outline)

    def hatch(self, pattern: str, colour: str) -> None:
        """A repeating vector tile in page millimetres, clipped to the current path."""
        key = pattern, colour
        if key in self.patterns:
            self.pen.set_source(self.patterns[key])
            self.pen.fill_preserve()
            return
        # On pixel surfaces Cairo otherwise rasterises a recording at a slightly
        # different origin in each strip. Anchor the repeat to a fixed-size tile.
        tile: cairo.Surface
        if self.sharp:
            tile = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, cairo.Rectangle(0, 0, 3, 3))
        else:
            tile = cairo.ImageSurface(cairo.FORMAT_ARGB32, 96, 96)
        ctx = cairo.Context(tile)
        if not self.sharp:
            ctx.scale(32, 32)
        ctx.set_source_rgb(*rgb(colour))
        ctx.set_line_width(0.22)
        if pattern == "dots":
            ctx.arc(1.5, 1.5, 0.36, 0, 2 * math.pi)
            ctx.fill()
        else:
            ctx.move_to(-1, 4)
            ctx.line_to(4, -1)
            if pattern == "crosshatch":
                ctx.move_to(-1, -1)
                ctx.line_to(4, 4)
            ctx.stroke()
        source = cairo.SurfacePattern(tile)
        source.set_extend(cairo.EXTEND_REPEAT)
        if not self.sharp:
            source.set_matrix(cairo.Matrix(32, 0, 0, 32))
            source.set_filter(cairo.FILTER_BEST)
        self.patterns[key] = source
        self.pen.set_source(source)
        self.pen.fill_preserve()

    def circles(
        self, places: Array, across: float, fill: str | None, outline: Line | None = None
    ) -> None:
        pen = self.pen
        for x, y in places.tolist():
            pen.new_path()
            pen.arc(x, y, across / 2, 0, 2 * math.pi)
            if fill:
                pen.set_source_rgb(*rgb(fill))
                pen.fill_preserve()
            if outline:
                self._stroke(outline)
        pen.new_path()

    def text(self, x: float, y: float, text: str, look: Lettering) -> float:
        """`y` is the line the letters stand on. Returns the width."""
        pen = self.pen
        text = self.lettered(text, look)
        width = float(pen.text_extents(text).x_advance)
        x -= {"left": 0, "middle": width / 2, "right": width}[look.align]
        if look.halo:
            pen.new_path()
            pen.move_to(x, y)
            pen.text_path(text)
            pen.set_dash([])
            pen.set_line_width(2 * look.halo_width)
            pen.set_source_rgb(*rgb(look.halo))
            pen.stroke()
        pen.move_to(x, y)
        pen.set_source_rgb(*rgb(look.colour))
        pen.show_text(text)  # stays text in a PDF, which can then be searched
        pen.new_path()
        return width

    @cached_property
    def _label_ruler(self) -> "Sheet":
        # Cairo rounds ink bounds to device pixels. Use the same grid for every output
        # so a close pair of labels cannot switch places between PNG and PDF.
        ruler = measuring()
        ruler.pen.scale(10, 10)
        return ruler

    def label_size(self, text: str, look: Lettering) -> tuple[float, float]:
        ruler = self._label_ruler
        ink = ruler.pen.text_extents(ruler.lettered(text, look))
        pad = (look.halo_width if look.halo else 0) + 0.4
        return float(ink.width + 2 * pad), float(ink.height + 2 * pad)

    def label(self, x: float, y: float, angle: float, text: str, look: Lettering) -> None:
        """Centre the ink, including rotated text, in its reserved space."""
        self.pen.save()
        self.pen.translate(x, y)
        self.pen.rotate(angle)
        ink = self.pen.text_extents(self.lettered(text, look))
        self.text(-ink.x_bearing - ink.width / 2, -ink.y_bearing - ink.height / 2, text, look)
        self.pen.restore()

    def width(self, text: str, look: Lettering) -> float:
        return float(self.pen.text_extents(self.lettered(text, look)).x_advance)

    def lettered(self, text: str, look: Lettering) -> str:
        """Takes up the font, and returns the text as this font can write it."""
        letters = "".join(sorted({c for c in text if not c.isspace()}))
        face, leans = face_of(look.font, look.bold, look.italic, letters)
        size = look.size * POINT
        self.pen.set_font_face(face)
        self.pen.set_font_matrix(cairo.Matrix(size, 0, -0.2 * size if leans else 0, size))
        for space in {c for c in text if c.isspace() and c != " "}:
            glyphs: Any = self.pen.get_scaled_font().text_to_glyphs(0, 0, space, False)
            if not all(glyph.index for glyph in glyphs):  # it would be an empty box
                text = text.replace(space, " ")
        return text

    def _way(self, places: Array) -> None:
        pen, points = self.pen, iter(places.tolist())
        first = next(points, None)
        if first is None:
            return
        pen.move_to(*first)
        for x, y in points:
            pen.line_to(x, y)

    def _stroke(self, line: Line) -> None:
        pen = self.pen
        if line.casing:
            pen.set_dash([])
            pen.set_line_cap(cairo.LINE_CAP_BUTT)
            pen.set_line_width(line.width + 2 * line.casing_width)
            pen.set_source_rgb(*rgb(line.casing))
            pen.stroke_preserve()
        dashes = DASHES[line.dash]
        is_round = line.dash == "dotted"
        pen.set_line_cap(cairo.LINE_CAP_ROUND if is_round else cairo.LINE_CAP_BUTT)
        pen.set_dash([part * max(line.width, THINNEST) for part in dashes])
        pen.set_line_width(line.width)
        pen.set_source_rgb(*rgb(line.colour))
        pen.stroke()


JPEG_QUALITY = 92  # differences are not visible in print
FEW_COLOURS = 256  # a picture with fewer is a drawing or classes, and stays exact
WORTH = 40_000  # pixels; smaller pictures are not worth it


def photo_of(pixels: Array) -> tuple[Array, bytes] | None:
    """The picture without holes, and as JPEG, when that is right for it: a photo or shaded
    terrain, where most neighbours differ. Classes and drawings keep their exact colours."""
    seen = pixels[..., 3] > 0
    if seen.sum() < WORTH or ((pixels[..., 3] > 0) & (pixels[..., 3] < 255)).any():
        return None
    some = pixels[:: max(1, pixels.shape[0] // 200), :: max(1, pixels.shape[1] // 200)]
    some = some[some[..., 3] > 0][:, :3]
    if len(np.unique(some, axis=0)) < FEW_COLOURS:
        return None
    whole = pixels.copy()
    # An average colour in the holes, so that no edge of black shines through beside them.
    whole[~seen, :3] = some.mean(axis=0).round().astype(np.uint8)
    whole[..., 3] = 255
    out = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(whole[..., :3])).save(
        out, "JPEG", quality=JPEG_QUALITY, subsampling=0
    )
    return whole, out.getvalue()


_attached: dict[int, bytes] = {}  # pictures that Cairo still looks at
_numbers = itertools.count(1)


def _forget(number: int) -> None:
    _attached.pop(number, None)


_let_go = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(_forget)


def attach_jpeg(surface: cairo.ImageSurface, data: bytes) -> None:
    """Gives Cairo the JPEG of a picture, to put into a PDF or SVG as it is.

    Not with `surface.set_mime_data`: pycairo then touches the surface once more when the file is
    finished. By that time it is gone, and the whole program ended now and then with it."""
    attach = ctypes.CDLL(CAIRO).cairo_surface_set_mime_data
    attach.argtypes = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_ulong,
                       ctypes.c_void_p, ctypes.c_void_p)  # fmt: skip
    # As PycairoSurface in py3cairo.h, the public interface: the surface follows the head.
    address = ctypes.c_void_p.from_address(id(surface) + object.__basicsize__)
    number = next(_numbers)
    _attached[number] = data
    if attach(address, cairo.MIME_TYPE_JPEG.encode(), data, len(data), _let_go, number):
        _attached.pop(number, None)  # refused; the plain pixels are used


def mask_of(opacity: Array) -> cairo.ImageSurface:
    rows, columns = opacity.shape
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, columns)
    data = np.zeros((rows, stride), np.uint8)
    data[:, :columns] = opacity
    return cairo.ImageSurface.create_for_data(
        memoryview(data.reshape(-1)), cairo.FORMAT_A8, columns, rows, stride
    )


def surface_of(pixels: Array) -> cairo.ImageSurface:
    """Cairo wants blue first and the colours multiplied by the opacity."""
    rows, columns = pixels.shape[:2]
    opacity = pixels[..., 3]
    solid = bool((opacity == 255).all())
    data = np.empty((rows, columns, 4), np.uint8)
    if solid:
        data[..., :3] = pixels[..., 2::-1]
    else:
        weight = opacity.astype(np.uint16)[..., None]
        data[..., :3] = (pixels[..., 2::-1] * weight + 127) // 255
    data[..., 3] = opacity
    # Without the fourth channel a PDF needs no mask, which makes it smaller.
    kind = cairo.FORMAT_RGB24 if solid else cairo.FORMAT_ARGB32
    return cairo.ImageSurface.create_for_data(memoryview(data.reshape(-1)), kind, columns, rows)


# ---------- files ----------


def size_in_pixels(width: float, height: float, dpi: float) -> tuple[int, int]:
    columns, rows = round(width / INCH * dpi), round(height / INCH * dpi)
    if not 0 < columns * rows <= MOST:
        raise ValueError("The page would have too many pixels.")
    return columns, rows


def strips(
    page: Page, width: float, height: float, dpi: float, rows: int = ROWS,
    background: str | None = "#ffffff",
) -> Iterator[Array]:  # fmt: skip
    """The page from top to bottom, piece by piece, so that large ones need little memory.

    Pixels with the channels red, green, blue, opacity.
    """
    return strips_by(lambda top, bottom: page, width, height, dpi, rows, background)


def strips_by(
    make: Callable[[float, float], Page], width: float, height: float, dpi: float,
    rows: int = ROWS, background: str | None = "#ffffff",
) -> Iterator[Array]:  # fmt: skip
    """As `strips`, with a page made for each strip: `make(top, bottom)` in millimetres gets
    what lies between them ready, and leaves out what does not."""
    columns, total = size_in_pixels(width, height, dpi)
    for top in range(0, total, rows):
        count = min(rows, total - top)
        page = make(top / total * height, (top + count) / total * height)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, columns, count)
        pen = cairo.Context(surface)
        if background:
            pen.set_source_rgb(*rgb(background))
            pen.paint()
        pen.translate(0, -top)
        pen.scale(columns / width, total / height)
        page(Sheet(pen, sharp=False))
        surface.flush()
        data = np.frombuffer(surface.get_data(), np.uint8).reshape(count, columns, 4)
        pixels = data[..., [2, 1, 0, 3]]
        if not background:
            opacity = np.maximum(pixels[..., 3:], 1).astype(np.uint16)
            pixels[..., :3] = (pixels[..., :3] * np.uint16(255) + opacity // 2) // opacity
        yield pixels


def png(
    page: Page, width: float, height: float, dpi: float, background: str | None = "#ffffff"
) -> bytes:
    pixels = np.vstack(list(strips(page, width, height, dpi, background=background)))
    out = io.BytesIO()
    image = Image.fromarray(pixels[..., :3] if background else pixels)
    image.save(out, "PNG", dpi=(dpi, dpi))
    return out.getvalue()


def write_png(
    out: BinaryIO, pieces: Iterable[Array], columns: int, rows: int, dpi: float,
    alpha: bool = False, texts: dict[str, str] | None = None,
) -> None:  # fmt: skip
    """A PNG written piece by piece, as `strips` makes them, so that it never lies in memory
    whole. With its size on paper, and texts such as the title where they are given."""
    packer = zlib.compressobj(6)

    def chunk(kind: bytes, data: bytes) -> None:
        out.write(struct.pack(">I", len(data)) + kind + data)
        out.write(struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    out.write(b"\x89PNG\r\n\x1a\n")
    chunk(b"IHDR", struct.pack(">IIBBBBB", columns, rows, 8, 6 if alpha else 2, 0, 0, 0))
    per_metre = round(dpi / 0.0254)
    chunk(b"pHYs", struct.pack(">IIB", per_metre, per_metre, 1))
    for key, value in (texts or {}).items():
        if value:
            chunk(b"iTXt", key.encode("latin-1") + b"\0\0\0\0\0" + value.encode())
    for piece in pieces:
        channels = piece if alpha else piece[..., :3]
        lines = np.concatenate(
            [np.zeros((len(channels), 1), np.uint8), channels.reshape(len(channels), -1)], axis=1
        )  # every line begins with the number of its filter, 0: none
        chunk(b"IDAT", packer.compress(lines.tobytes()))
    chunk(b"IDAT", packer.flush())
    chunk(b"IEND", b"")


def pdf(page: Page, width: float, height: float, title: str = "") -> bytes:
    out = io.BytesIO()
    pdf_into(out, page, width, height, title)
    return out.getvalue()


def pdf_into(
    out: BinaryIO,
    page: Page,
    width: float,
    height: float,
    title: str = "",
    author: str = "",
    notes: str = "",
) -> None:
    """Title and author go into the properties of the file only when they are given."""
    with cairo.PDFSurface(out, width / POINT, height / POINT) as surface:
        if title:
            surface.set_metadata(cairo.PDF_METADATA_TITLE, title)
        if author:
            surface.set_metadata(cairo.PDF_METADATA_AUTHOR, author)
        if notes:
            surface.set_metadata(cairo.PDF_METADATA_SUBJECT, notes)
        surface.set_metadata(cairo.PDF_METADATA_CREATOR, "GeoDaCat")
        pen = cairo.Context(surface)
        pen.scale(1 / POINT, 1 / POINT)
        page(Sheet(pen, sharp=True))


def svg(page: Page, width: float, height: float) -> bytes:
    out = io.BytesIO()
    svg_into(out, page, width, height)
    return out.getvalue()


def svg_into(
    out: BinaryIO,
    page: Page,
    width: float,
    height: float,
    title: str = "",
    author: str = "",
    notes: str = "",
) -> None:
    class Header(io.BytesIO):
        pending = True
        prefix = b""

        def write(self, data: Any) -> int:
            count = len(data)
            if self.pending:
                self.prefix += data
                start = self.prefix.find(b"<svg ")
                end = self.prefix.find(b">", start)
                if start < 0 or end < 0:
                    return count
                data = self.prefix[: end + 1]
                for tag, value in (("title", title), ("desc", author), ("metadata", notes)):
                    if value:
                        safe = escape("".join(c for c in value if c.isprintable()))
                        data += f"<{tag}>{safe}</{tag}>".encode()
                data += self.prefix[end + 1 :]
                self.pending = False
                self.prefix = b""
            out.write(data)
            return count

    with cairo.SVGSurface(Header(), width / POINT, height / POINT) as surface:
        pen = cairo.Context(surface)
        pen.scale(1 / POINT, 1 / POINT)
        page(Sheet(pen, sharp=True))


def measuring() -> Sheet:
    """A sheet that draws nowhere, for measuring texts."""
    surface = cairo.ImageSurface(cairo.FORMAT_A8, 1, 1)
    return Sheet(cairo.Context(surface), sharp=True)
