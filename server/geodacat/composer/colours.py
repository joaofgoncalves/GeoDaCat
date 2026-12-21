"""Colour tables sampled in sRGB. Source notices are in packaging/palettes."""

from typing import Literal

from pydantic import BaseModel

from geodacat.preview.view import RAMPS

Family = Literal["sequential", "diverging", "cyclic", "categorical"]


class Palette(BaseModel):
    name: str
    family: Family
    colours: list[str]
    source: str
    licence: str
    safe: bool


SOURCES = {
    "ColorBrewer": "Apache-style",
    "Scientific colour maps": "MIT",
    "BIDS": "CC0",
    "PNNL": "LicenseRef-Battelle",
    "Okabe-Ito": "Matplotlib",
    "GeoDaCat": "Apache-2.0",
}

# At least 0.06 apart in OKLab after both simulations (test_colours.py).
SAFE: set[str] = {
    "Temperature",
    "inferno",
    "cividis",
    "batlow",
    "oslo",
    "vik",
    "roma",
    "bukavu",
    "romaO",
    "PuOr",
    "Paired",
    "Dark2",
    "Okabe-Ito",
    "Catalogue",
    "values",
    "grey",
    "land",
    "heat",
    "health",
    "water",
}
PALETTES: dict[str, Palette] = {}


def add(name: str, family: Family, source: str, row: str) -> None:
    PALETTES[name] = Palette(
        name=name,
        family=family,
        colours=["#" + c for c in row.split()],
        source=source,
        licence=SOURCES[source],
        safe=name in SAFE,
    )


add(
    "viridis",
    "sequential",
    "BIDS",
    "440154 472d7b 3b528b 2c728e 21918c 27ad81 5cc863 aadc32 fde725",
)
add("magma", "sequential", "BIDS", "000004 1d1147 51127c 832681 b73779 e55064 fb8761 fec287 fcfdbf")
add(
    "plasma", "sequential", "BIDS", "0d0887 4c02a1 7e03a8 aa2395 cc4778 e56b5d f89441 fdc328 f0f921"
)
add(
    "inferno",
    "sequential",
    "BIDS",
    "000004 210c4a 57106e 8a226a bc3754 e35933 f98c0a f9c932 fcffa4",
)
add(
    "cividis",
    "sequential",
    "PNNL",
    "00224e 1a386f 434e6c 61656f 7d7c78 9a9376 bbad6d ddc858 fee838",
)
add(
    "batlow",
    "sequential",
    "Scientific colour maps",
    "011959 114360 226061 4d734d 828231 be9035 f19d6b fdb4b4 faccfa",
)
add(
    "oslo",
    "sequential",
    "Scientific colour maps",
    "010101 0e1e2e 15395b 26578c 507bbc 7b98ca a2b0ca ced1d7 ffffff",
)
add(
    "lapaz",
    "sequential",
    "Scientific colour maps",
    "1a0c64 24327e 2d5393 3d71a0 5c8ca3 859e9c b3ac96 eaceb9 fef2f3",
)
add(
    "vik",
    "diverging",
    "Scientific colour maps",
    "001261 034481 307da6 94bed2 ece5e0 dcac90 c37243 942f06 590008",
)
add(
    "roma",
    "diverging",
    "Scientific colour maps",
    "7e1700 9d5818 b68c32 d0ca72 c0eac3 79d2d7 399dc7 226ab1 033198",
)
add(
    "bukavu",
    "sequential",
    "Scientific colour maps",
    "1a3333 235786 3f92c8 7ac7cc 014026 476c19 9a7d42 ceb99c ededfc",
)
add(
    "romaO",
    "cyclic",
    "Scientific colour maps",
    "733957 8b4433 aa752f cfbc66 cbe1b3 8dcccf 5495c0 585993 723959",
)
add(
    "Blues",
    "sequential",
    "ColorBrewer",
    "f7fbff deebf7 c6dbef 9ecae1 6baed6 4292c6 2171b5 08519c 08306b",
)
add(
    "Greens",
    "sequential",
    "ColorBrewer",
    "f7fcf5 e5f5e0 c7e9c0 a1d99b 74c476 41ab5d 238b45 006d2c 00441b",
)
add(
    "Purples",
    "sequential",
    "ColorBrewer",
    "fcfbfd efedf5 dadaeb bcbddc 9e9ac8 807dba 6a51a3 54278f 3f007d",
)
add(
    "Oranges",
    "sequential",
    "ColorBrewer",
    "fff5eb fee6ce fdd0a2 fdae6b fd8d3c f16913 d94801 a63603 7f2704",
)
add(
    "Reds",
    "sequential",
    "ColorBrewer",
    "fff5f0 fee0d2 fcbba1 fc9272 fb6a4a ef3b2c cb181d a50f15 67000d",
)
add(
    "Greys",
    "sequential",
    "ColorBrewer",
    "ffffff f0f0f0 d9d9d9 bdbdbd 969696 737373 525252 252525 000000",
)
add(
    "BuGn",
    "sequential",
    "ColorBrewer",
    "f7fcfd e5f5f9 ccece6 99d8c9 66c2a4 41ae76 238b45 006d2c 00441b",
)
add(
    "YlGnBu",
    "sequential",
    "ColorBrewer",
    "ffffd9 edf8b1 c7e9b4 7fcdbb 41b6c4 1d91c0 225ea8 253494 081d58",
)
add(
    "YlOrRd",
    "sequential",
    "ColorBrewer",
    "ffffcc ffeda0 fed976 feb24c fd8d3c fc4e2a e31a1c bd0026 800026",
)
add(
    "PuBuGn",
    "sequential",
    "ColorBrewer",
    "fff7fb ece2f0 d0d1e6 a6bddb 67a9cf 3690c0 02818a 016c59 014636",
)
add(
    "RdBu",
    "diverging",
    "ColorBrewer",
    "b2182b d6604d f4a582 fddbc7 f7f7f7 d1e5f0 92c5de 4393c3 2166ac",
)
add(
    "BrBG",
    "diverging",
    "ColorBrewer",
    "8c510a bf812d dfc27d f6e8c3 f5f5f5 c7eae5 80cdc1 35978f 01665e",
)
add(
    "PiYG",
    "diverging",
    "ColorBrewer",
    "c51b7d de77ae f1b6da fde0ef f7f7f7 e6f5d0 b8e186 7fbc41 4d9221",
)
add(
    "PuOr",
    "diverging",
    "ColorBrewer",
    "b35806 e08214 fdb863 fee0b6 f7f7f7 d8daeb b2abd2 8073ac 542788",
)
add(
    "PRGn",
    "diverging",
    "ColorBrewer",
    "762a83 9970ab c2a5cf e7d4e8 f7f7f7 d9f0d3 a6dba0 5aae61 1b7837",
)
add(
    "RdPu",
    "sequential",
    "ColorBrewer",
    "fff7f3 fde0dd fcc5c0 fa9fb5 f768a1 dd3497 ae017e 7a0177 49006a",
)
add(
    "Paired",
    "categorical",
    "ColorBrewer",
    "a6cee3 1f78b4 b2df8a 33a02c fb9a99 e31a1c fdbf6f ff7f00 cab2d6 6a3d9a ffff99 b15928",
)
add(
    "Dark2", "categorical", "ColorBrewer", "1b9e77 d95f02 7570b3 e7298a 66a61e e6ab02 a6761d 666666"
)
add(
    "Set3",
    "categorical",
    "ColorBrewer",
    "8dd3c7 ffffb3 bebada fb8072 80b1d3 fdb462 b3de69 fccde5 d9d9d9 bc80bd ccebc5 ffed6f",
)
add(
    "Okabe-Ito",
    "categorical",
    "Okabe-Ito",
    "000000 e69f00 56b4e9 009e73 f0e442 0072b2 d55e00 cc79a7",
)
add("Catalogue", "categorical", "GeoDaCat", "257de0 f47230 00b894 f2a600 ee7fac 008a17 6a4ce2")


add("Temperature", "sequential", "GeoDaCat", "203780 60519b 9e61a1 cf7091 ec8979 ffaf75 ffdfa5")

for key, stops in RAMPS.items():
    add(
        key,
        "diverging" if key == "water" else "sequential",
        "GeoDaCat",
        " ".join(bytes(rgb).hex() for _, rgb in stops),
    )


def stops_for(name: str) -> tuple[tuple[float, tuple[int, int, int]], ...]:
    if name in RAMPS:
        return RAMPS[name]
    row = PALETTES[name].colours
    return tuple(
        (i / (len(row) - 1), (int(c[1:3], 16), int(c[3:5], 16), int(c[5:], 16)))
        for i, c in enumerate(row)
    )
