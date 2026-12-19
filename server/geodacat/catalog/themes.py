"""Guesses what a dataset is about, and from which year, by the words people use in names.

A guess is shown as such and never overrides what the data itself says.
"""

import re
import unicodedata
from collections.abc import Iterable
from datetime import UTC, datetime
from itertools import pairwise

# Words in English, Portuguese, Spanish and French, without accents. Whole words only.
WORDS = {
    "Elevation": """dem dtm dsm mdt mds mde mdsm dgm mnt mns elevation elevations elevacao
        elevacion altitude altimetria altimetry height heights srtm aster astergdem aw3d copdem
        eudem contour contours curvasnivel isolinhas hillshade slope slopes declive declives
        pendiente pente aspect relevo relief relieve terrain terreno topography topografia
        bathymetry batimetria ruggedness tpi twi""",
    "Imagery": """ortho orthophoto orthophotos orthoimage orthomosaic ortofoto ortofotos
        ortofotomapa ortofotomapas orto ortoimagem ortomosaico orthophotographie imagery imagem
        imagens imagen image satellite satelite sentinel sentinel1 sentinel2 s1a s1b s2a s2b l1c
        l2a landsat lc08 lc09 le07 lt05 modis planet planetscope worldview pleiades quickbird
        rapideye aerial aerea aerofoto aerofotografia rgb rgbn nir naip uav drone vant tci""",
    "Land cover": """landcover landuse lulc corine clc cos cosc worldcover usosolo ocupacaosolo
        ocupacao usosuelo siose ocsge esacci""",
    "Vegetation": """ndvi evi savi ndwi lai fapar vegetation vegetacao vegetacion forest forests
        floresta florestas florestal forestal bosque foret canopy tree trees arvore arvores
        arvoredo habitat habitats crops culturas agricultura agriculture burned burnedarea
        ardida ardidas incendio incendios fire fires""",
    "Water": """river rivers rio rios hydro hidro hidrografica hidrografico
        hydrography hidrografia hydrology hidrologia
        water waterways waterbodies agua aguas lake lakes lago lagos albufeira albufeiras basin
        basins bacia bacias cuenca cuencas watershed watersheds stream streams drainage drenagem
        flood floods cheia cheias inundacao inundacoes coastline wetland wetlands aquifer
        aquifero cours eau""",
    "Transport": """road roads street streets estrada estradas carretera carreteras routes rede
        viaria rodovia rodovias rodoviaria rail rails railway railways ferrovia ferrovias
        ferroviaria transport transportation transportes highway highways trail trails trilho
        trilhos ciclovia ciclovias airport airports aeroporto aeroportos ports portos""",
    "Buildings": """building buildings edificio edificios edificado edificacoes batiment batiments
        houses casas urban urbano urbana""",
    "Boundaries": """boundary boundaries limit limits limite limites admin administrative
        administrativo administrativos administrativa municipality municipalities municipio
        municipios concelho concelhos freguesia freguesias caop district districts distrito
        distritos nuts nuts2 nuts3 gadm country countries paises province provinces provincia
        provincias parish parishes border borders fronteira fronteiras communes departements""",
    "Parcels": """parcel parcels parcela parcelas cadastre cadastro cadastral cadastrais catastro
        property properties propriedade propriedades lotes loteamento loteamentos""",
    "Climate": """temperature temperatura precipitation precipitacao precipitacion rain rainfall
        chuva wind vento viento climate clima climatic worldclim chelsa era5 bioclim humidity
        humidade weather meteo meteorology meteorologia evapotranspiration""",
    "Geology and soil": """geology geologia geological geologica geologie soil soils solos suelos
        lithology litologia faults falhas minerals""",
    "Population": """population populacao poblacion census censos censo demography demografia bgri
        households""",
    "Nature protection": """protected natura2000 natura reserve reserves reserva reservas biosphere
        biodiversity biodiversidade species especies occurrences ocorrencias gbif sic zpe ramsar
        rnap ren""",
    "Networks": """pipeline pipelines electricity eletricidade eletrica power powerlines telecom
        sewer sewers saneamento esgotos utilities abastecimento conduta condutas gasoduto""",
}
THEME_OF = {word: theme for theme, words in WORDS.items() for word in words.split()}
TOPICS = {  # the fixed list of ISO 19115
    "elevation": "Elevation", "imagerybasemapsearthcover": "Imagery", "inlandwaters": "Water",
    "oceans": "Water", "transportation": "Transport", "structure": "Buildings",
    "boundaries": "Boundaries", "planningcadastre": "Parcels",
    "climatologymeteorologyatmosphere": "Climate", "geoscientificinformation": "Geology and soil",
    "society": "Population", "utilitiescommunication": "Networks",
}  # fmt: skip

PIECES = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
DATE = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?!\d)")
# Not followed by a unit: "grid_2000m" and "2000x2000" are sizes.
YEAR = re.compile(
    r"(?<!\d)(?<!\dx)(1[89]\d\d|20\d\d)(?!\d)(?!\s?(?:m|km|px|x\d|k|dpi)(?![a-z]))", re.I
)
OLDEST = 1850


def plain(text: str) -> str:
    parts = unicodedata.normalize("NFKD", text)
    return "".join(c for c in parts if not unicodedata.combining(c))


def split_words(text: str) -> list[str]:
    """`Lisboa_DTM_2019` and `LandCoverMap` become their words, in lower case."""
    ascii_text = plain(text)
    words = [w.lower() for w in PIECES.findall(ascii_text)]
    return words or [w.lower() for w in re.findall(r"\w+", ascii_text)]


def themes_in(text: str) -> list[str]:
    words = split_words(text)
    # "land cover", "uso do solo" and "s2a" are cut apart by the rules above.
    short = [w for w in words if w not in ("do", "da", "de", "dos", "das", "of", "the")]
    joined = ["".join(pair) for pair in pairwise(short)]
    joined += ["".join(three) for three in zip(short, short[1:], short[2:], strict=False)]
    return [THEME_OF[w] for w in (*words, *joined) if w in THEME_OF]


def theme(name: str, folders: Iterable[str], keywords: Iterable[str]) -> str | None:
    """The name counts most, then keywords of the metadata, then the nearest folder."""
    points: dict[str, float] = {}

    def add(found: Iterable[str], weight: float) -> None:
        for entry in found:
            points[entry] = points.get(entry, 0) + weight

    add(themes_in(name), 4)
    for keyword in keywords:
        topic = TOPICS.get(re.sub(r"[^a-z]", "", plain(keyword).lower()))
        add([topic] if topic else themes_in(keyword), 2)
    weight = 1.5
    for folder in reversed(list(folders)):
        add(themes_in(folder), weight)
        weight /= 2
    return max(points, key=lambda key: points[key]) if points else None


def year_in(text: str) -> int | None:
    """The latest believable year in a text."""
    newest = datetime.now(UTC).year + 1
    found = [int(match[0]) for match in DATE.findall(text)] or [int(y) for y in YEAR.findall(text)]
    found = [year for year in found if OLDEST <= year <= newest]
    return max(found) if found else None


def year(name: str, folders: Iterable[str], dates: Iterable[str]) -> tuple[int, str] | None:
    if found := year_in(name):
        return found, "name"
    if known := [y for date in dates if (y := year_in(date))]:
        return max(known), "metadata"
    for folder in reversed(list(folders)):
        if found := year_in(folder):
            return found, "folder"
    return None
