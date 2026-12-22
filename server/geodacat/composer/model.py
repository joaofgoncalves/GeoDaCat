"""The document of a map: the contract between server and web interface (ADR 15).

Lengths are millimetres on paper, sizes of text are points, colours are `#rrggbb`. Only what the
program can draw belongs in here, so a new ability brings its fields along. New fields need a
default; then older documents stay valid. Anything else needs a new `VERSION` and a step in
`UPGRADES`.
"""

import json
import re
from collections.abc import Callable
from typing import Annotated, Any, Final, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StringConstraints,
    ValidationError,
    model_validator,
)

from geodacat.composer.colours import PALETTES
from geodacat.errors import Refused
from geodacat.geometry import reference

VERSION: Final = 1
MOST_LAYERS, MOST_FRAMES, MOST_ELEMENTS = 30, 6, 60
MOST_DATASETS = 2000  # in one layer of footprints
LARGEST = 1_000_000  # characters of a document


def drawable(value: Any) -> Any:
    """Without control characters and halves of characters, as a copied text may hold them."""
    if isinstance(value, str):
        return NOT_DRAWABLE.sub("", value)
    if isinstance(value, list):
        return [drawable(one) for one in value]
    if isinstance(value, dict):
        return {key: drawable(one) for key, one in value.items()}
    return value


def known_system(code: str) -> str:
    if reference(code) is None:
        raise ValueError(f"{code} is no coordinate system GeoDaCat knows.")
    return code


Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$", to_lower=True)]
System = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]+:\d+$"), AfterValidator(known_system)]
Length = Annotated[FiniteFloat, Field(gt=0, le=2000)]
Offset = Annotated[FiniteFloat, Field(ge=-2000, le=2000)]
Width = Annotated[FiniteFloat, Field(gt=0, le=20)]  # of a line
TextSize = Annotated[FiniteFloat, Field(ge=2, le=300)]
Share = Annotated[FiniteFloat, Field(ge=0, le=1)]
Font = Literal[
    "Segoe UI",
    "Arial",
    "Calibri",
    "Times New Roman",
    "Georgia",
    "IBM Plex Sans Condensed",
    "IBM Plex Serif",
    "IBM Plex Mono",
]
Anchor = Literal[
    "top-left", "top", "top-right", "left", "middle", "right", "bottom-left", "bottom",
    "bottom-right",
]  # fmt: skip

INK = "#1b2530"
NOT_DRAWABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


class Part(BaseModel):
    """A field that nobody knows is a mistake, not something to lose in silence."""

    model_config = ConfigDict(extra="forbid")


# ---------- page ----------


class PageSetup(Part):
    """The name of a size, such as A4, follows from its sides."""

    width: Length = 297
    height: Length = 210
    margin: Annotated[FiniteFloat, Field(ge=0, le=200)] = 10
    background: Colour | None = "#ffffff"  # None: transparent, where the format can be

    @model_validator(mode="after")
    def has_room(self) -> Self:
        if min(self.width, self.height) < 10:
            raise ValueError("A page needs at least 10 mm in each direction.")
        if 2 * self.margin >= min(self.width, self.height):
            raise ValueError("The margins leave no room on the page.")
        return self


class Box(Part):
    """A place on the page that keeps its distance to a corner, a side or the middle of the area
    inside the margins. Offsets lead towards the middle of the page; from the middle itself they
    lead right and down."""

    anchor: Anchor = "top-left"
    dx: Offset = 0
    dy: Offset = 0
    width: Length | None = None  # None: as large as the content
    height: Length | None = None


class MapBox(Box):
    """A map has no size of its own."""

    width: Length
    height: Length


# ---------- layers ----------


class LineLook(Part):
    colour: Colour = INK
    width: Width = 0.3
    dash: Literal["solid", "dashed", "dotted", "dash-dot"] = "solid"
    casing: Colour | None = None  # along both sides, as for roads
    casing_width: Width = 0.25


class PointLook(Part):
    shape: Literal[
        "circle", "square", "diamond", "triangle", "star", "hexagon", "plus", "cross"
    ] = "circle"
    size: Width = 2  # across
    fill: Colour | None = "#2f66cf"
    outline: LineLook | None = LineLook(colour="#ffffff", width=0.2)


class AreaLook(Part):
    pattern: Literal["solid", "diagonal", "crosshatch", "dots"] = "solid"
    pattern_colour: Colour = INK
    fill: Colour | None = "#c9dcef"
    outline: LineLook | None = LineLook(colour="#2f66cf", width=0.2)


class Simple(Part):
    point: PointLook | None = None
    area: AreaLook | None = None
    line: LineLook | None = None


class Category(Part):
    look: Simple | None = None
    value: str = Field(max_length=1024)
    name: Name = ""
    colour: Colour
    visible: bool = True


class Classification(Part):
    field: Name
    method: Literal["categories", "equal", "natural", "round", "quantiles"] = "categories"
    classes: list[Category] = Field(min_length=1, max_length=12)
    edges: list[FiniteFloat] = Field(default=[], max_length=9)
    other: Category | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.method == "categories":
            if self.edges or len({s.value for s in self.classes}) != len(self.classes):
                raise ValueError("Choose distinct categories.")
        elif len(self.edges) != len(self.classes) or self.edges != sorted(set(self.edges)):
            raise ValueError("Choose increasing step limits.")
        return self


class Labels(Part):
    field: Name
    size: TextSize = 8
    colour: Colour = INK
    halo: Colour | None = "#ffffff"


class VectorStyle(Part):
    """One look for each kind of shape, because a layer may hold several."""

    labels: Labels | None = None
    by: Classification | None = None
    point: PointLook = PointLook()
    line: LineLook = LineLook(colour="#2f66cf", width=0.4)
    area: AreaLook = AreaLook()


class AnyLayer(Part):
    locked: bool = False
    id: Id
    name: Name = ""
    visible: bool = True
    opacity: Share = 1
    blend: Literal["normal", "multiply"] = "normal"
    in_legend: bool = True


class Swatch(Part):
    value: FiniteFloat
    colour: Colour
    name: Name = ""
    visible: bool = True


Band = Annotated[int, Field(ge=1, le=65535)]


class Sun(Part):
    azimuth: FiniteFloat = 315
    angle: Annotated[FiniteFloat, Field(ge=0, le=90)] = 45
    factor: Annotated[FiniteFloat, Field(ge=0, le=1000000)] = 1


class RasterStyle(Part):
    sun: Sun | None = None
    mode: Literal["stretched", "steps", "classes", "rgb", "index", "relief"] = "stretched"
    bands: list[Band] = Field(default=[1], min_length=1, max_length=3)
    ranges: list[tuple[FiniteFloat, FiniteFloat]] = Field(
        default=[(0, 1)], min_length=1, max_length=3
    )
    ramp: Name = "viridis"
    reverse: bool = False
    middle: FiniteFloat | None = None
    steps: Annotated[int, Field(ge=2, le=9)] = 5
    classes: list[Swatch] = Field(default=[], max_length=256)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.sun and self.mode != "relief":
            raise ValueError("Sun position is only used for relief.")
        if self.ramp not in PALETTES:
            raise ValueError("Unknown colours.")
        if len(self.bands) != {"rgb": 3, "index": 2}.get(self.mode, 1):
            raise ValueError("Choose the bands for this look.")
        if len(self.ranges) != (3 if self.mode == "rgb" else 1) or any(
            high <= low for low, high in self.ranges
        ):
            raise ValueError("Choose a range for each channel.")
        if self.middle is not None and not self.ranges[0][0] < self.middle < self.ranges[0][1]:
            raise ValueError("The middle must be inside the range.")
        if len({s.value for s in self.classes}) != len(self.classes):
            raise ValueError("Two classes have the same value.")
        return self


class WebLook(Part):
    """What is chosen for a layer of a web service that hands over pictures."""

    style: Annotated[str, StringConstraints(max_length=300)] = ""  # empty: the usual one
    time: Annotated[str, StringConstraints(max_length=100, pattern=r"^[\w:.+/-]*$")] = ""


class RasterLayer(AnyLayer):
    kind: Literal["raster"] = "raster"
    dataset: UUID
    style: RasterStyle | None = None
    web: WebLook | None = None


class VectorLayer(AnyLayer):
    geometry: Literal["point", "line", "area", "mixed"] = "mixed"
    kind: Literal["vector"] = "vector"
    dataset: UUID
    style: VectorStyle = VectorStyle()


class FootprintLayer(AnyLayer):
    """Where datasets lie, for data that cannot be drawn or to show what there is."""

    kind: Literal["footprints"] = "footprints"
    datasets: list[UUID] = Field(min_length=1, max_length=MOST_DATASETS)
    style: AreaLook = AreaLook(fill=None)


class ReliefLayer(AnyLayer):
    kind: Literal["relief"] = "relief"
    blend: Literal["normal", "multiply"] = "multiply"
    in_legend: bool = False


Layer = Annotated[
    RasterLayer | VectorLayer | FootprintLayer | ReliefLayer, Field(discriminator="kind")
]


# ---------- maps on the page ----------


class Grid(Part):
    units: Literal["degrees", "metres"] = "degrees"
    style: Literal["lines", "crosses", "ticks"] = "ticks"
    labels: bool = True
    interval: Annotated[FiniteFloat, Field(ge=1e-8, le=1e8)] | None = None
    colour: Colour = INK


Location = tuple[
    Annotated[FiniteFloat, Field(ge=-180, le=180)], Annotated[FiniteFloat, Field(ge=-90, le=90)]
]


class Note(Part):
    kind: Literal["arrow", "line", "box", "circle", "text"] = "arrow"
    start: Location
    end: Location
    text: Name = ""
    colour: Colour = "#ad243c"
    width: Width = 0.6
    size: TextSize = 10


class MapFrame(Part):
    notes: list[Note] = Field(default=[], max_length=100)
    basemap: Literal[
        "none", "outline", "streets", "grey", "dark", "satellite", "satellite-2016", "marble",
        "night", "relief",
    ] = "none"  # fmt: skip
    place_names: bool = True
    grid: Grid | None = None
    linked_to: Id | None = None
    hidden_layers: list[Id] = Field(default=[], max_length=MOST_LAYERS)
    letter: Annotated[str, StringConstraints(max_length=8)] = ""
    role: Literal["map", "locator", "detail"] = "map"
    parent: Id | None = None
    scope: Literal["region", "country", "world"] = "country"
    lock_scale: bool = False
    lock_centre: bool = False
    locked: bool = False
    id: Id
    box: MapBox
    centre: Location  # longitude and latitude, so that it stays when the system changes
    scale: Annotated[FiniteFloat, Field(ge=1, le=1e9)]  # 25000 for 1 : 25,000
    crs: System | None = None  # None: chosen by GeoDaCat
    border: LineLook | None = LineLook()


# ---------- elements ----------


class AnyElement(Part):
    locked: bool = False
    panel: bool = False
    id: Id
    box: Box = Box()
    visible: bool = True


class TextElement(AnyElement):
    frame: Id | None = None
    kind: Literal["title", "text", "sources", "crs", "date"] = "text"
    text: Annotated[str, StringConstraints(max_length=5000)] = ""
    size: TextSize = 9
    colour: Colour = INK
    bold: bool = False
    italic: bool = False
    align: Literal["left", "middle", "right"] = "left"


class Logo(AnyElement):
    kind: Literal["logo"] = "logo"
    picture: int | None = Field(default=None, ge=1)


class ScaleBar(AnyElement):
    kind: Literal["scale_bar"] = "scale_bar"
    frame: Id
    size: TextSize = 8
    colour: Colour = INK


class ScaleText(AnyElement):
    """`1 : 25 000`"""

    kind: Literal["scale"] = "scale"
    frame: Id
    size: TextSize = 8
    colour: Colour = INK


class NorthArrow(AnyElement):
    kind: Literal["north_arrow"] = "north_arrow"
    frame: Id
    colour: Colour = INK


class LegendEntry(Part):
    key: str = Field(max_length=1400)
    name: Name | None = None
    visible: bool = True


class Legend(AnyElement):
    kind: Literal["legend"] = "legend"
    columns: Annotated[int, Field(ge=1, le=6)] = 1
    vertical: bool = False
    colour: Colour = INK
    size: TextSize = 8
    entries: list[LegendEntry] = Field(default=[], max_length=8000)


class Credits(AnyElement):
    kind: Literal["credits"] = "credits"
    panel: bool = True
    size: Annotated[FiniteFloat, Field(ge=5, le=72)] = 6
    box: Box = Box(anchor="bottom-left", dx=2, dy=28)


Element = Annotated[
    TextElement | Logo | ScaleBar | ScaleText | NorthArrow | Legend | Credits,
    Field(discriminator="kind")
]  # fmt: skip


# ---------- the whole ----------


class MapDocument(Part):
    version: Literal[1] = VERSION
    page: PageSetup = PageSetup()
    font: Font = "Segoe UI"
    layers: list[Layer] = Field(default=[], max_length=MOST_LAYERS)  # the first lies on top
    frames: list[MapFrame] = Field(default=[], max_length=MOST_FRAMES)
    elements: list[Element] = Field(default=[], max_length=MOST_ELEMENTS)

    @model_validator(mode="before")
    @classmethod
    def only_what_can_be_drawn(cls, value: Any) -> Any:
        return drawable(value)

    @model_validator(mode="after")
    def fits_together(self) -> Self:
        everything = [part.id for part in (*self.layers, *self.frames, *self.elements)]
        if len(set(everything)) < len(everything):
            raise ValueError("Two parts of the map have the same id.")
        frames = {frame.id for frame in self.frames}
        main = {frame.id for frame in self.frames if frame.role == "map"}
        roots = {f.id for f in self.frames if f.role == "map" and not f.linked_to}
        for part in self.frames:
            if part.linked_to and (part.linked_to not in roots or part.role != "map"):
                raise ValueError("Choose an independent map to link to.")
            if part.role != "map" and part.parent not in main:
                raise ValueError("An inset needs a main map.")
        if sum(isinstance(e, Logo) for e in self.elements) > 8:
            raise ValueError("A page can hold up to eight logos.")
        for element in self.elements:
            frame = getattr(element, "frame", None)
            if frame is not None and frame not in frames:
                raise ValueError(f"There is no map {frame} for this {element.kind}.")
        return self

    def shown(self, frame: MapFrame) -> list[Layer]:
        if frame.role == "locator":
            return []
        return [
            layer for layer in self.layers if layer.visible and layer.id not in frame.hidden_layers
        ]

    def legend_layers(self) -> list[Layer]:
        return [
            layer
            for layer in self.layers
            if not self.frames
            or any(
                frame.role != "locator" and layer.id not in frame.hidden_layers
                for frame in self.frames
            )
        ]

    def datasets(self) -> list[str]:
        """The permanent ids of all datasets in it, each once."""
        found: dict[str, None] = {}
        for layer in self.layers:
            if isinstance(layer, ReliefLayer):
                continue
            ids = layer.datasets if isinstance(layer, FootprintLayer) else [layer.dataset]
            found.update(dict.fromkeys(map(str, ids)))
        return list(found)


# From a version to the next one. Each step gets the document as it was stored and returns it.
UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def write(document: MapDocument) -> str:
    text = document.model_dump_json()
    if len(text) > LARGEST:
        raise Refused("This map has too much in it to be saved.")
    return text


def read(text: str) -> MapDocument:
    """A stored document, brought up to date."""
    stored: dict[str, Any] = json.loads(text)
    version = stored.get("version", 1)
    if version > VERSION:
        raise Refused("This map was made by a newer version of GeoDaCat.")
    for step in range(version, VERSION):
        stored = {**UPGRADES[step](stored), "version": step + 1}
    try:
        return MapDocument.model_validate(stored)
    except ValidationError as error:
        raise Refused("This map is damaged and cannot be opened.") from error
