import tomllib
from pathlib import Path
from typing import Any

import pytest

from geodacat.catalog import themes
from geodacat.catalog.themes import plain, recognise, split_words, vocabulary, year


def theme(name: str, **more: Any) -> str | None:
    found = recognise(name, **more)
    return found["theme"] if found else None


def sure(name: str, **more: Any) -> str | None:
    found = recognise(name, **more)
    return found["certainty"] if found else None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("MDT_Lisboa_10m", "Elevation"), ("dem_30m_srtm", "Elevation"),
        ("Ortofotomapa 2018", "Imagery"), ("S2A_MSIL2A_20230714T112121", "Imagery"),
        ("LC08_L2SP_204033", "Imagery"), ("landCoverMap", "Land cover"),
        ("COS2018v2", "Land cover"), ("Uso do Solo", "Land cover"), ("ndvi_mean", "Vegetation"),
        ("Área ardida", "Natural hazards"), ("rede_hidrografica_rios", "Water"),
        ("osm_roads", "Transport"), ("Edifícios", "Buildings"), ("CAOP_freguesias", "Boundaries"),
        ("parcelas_cadastro", "Parcels"), ("precipitação_média", "Climate"),
        ("carta_solos", "Geology and soil"), ("censos_2021_bgri", "Population"),
        # Other languages, stems and words that are made of several.
        ("Straßennetz_2020", "Transport"), ("Réseau_routier", "Transport"),
        ("Gewässernetz", "Water"), ("geologische_karte", "Geology and soil"),
        ("estaciones meteorológicas", "Climate"), ("Archäologische Fundstellen",
                                                   "Culture and heritage"),
        ("air_quality_no2", "Environment"), ("wind_farms", "Networks"),
        ("fire stations", "Economy and services"), ("sea_surface_temperature", "Sea and coast"),
        ("vineyards", "Agriculture"), ("GBIF occurrences", "Nature protection"),
        ("x1", None), ("results_final", None), ("study area", None), ("sample_points", None),
    ],
)  # fmt: skip
def test_names_tell_the_theme(name: str, expected: str | None) -> None:
    assert theme(name) == expected


@pytest.mark.parametrize(
    "name",
    ["Rede_Estacoes_Norte", "station_network", "red de puntos", "limits", "power", "image test",
     "Rio Maior", "catastrophe_model", "speed_limits", "ports", "nbr_items"],
)  # fmt: skip
def test_words_with_many_meanings_decide_nothing_alone(name: str) -> None:
    assert theme(name) is None


def test_a_network_is_not_always_a_road() -> None:
    """Every network counted as transport once, also that of weather stations."""
    assert theme("Rede_Meteo_Norte") == "Climate"
    assert theme("Rede de estações meteorológicas") == "Climate"
    assert theme("Rede viária") == "Transport"
    assert theme("rede_eletrica") == "Networks"


def test_attributes_tell_what_the_name_does_not() -> None:
    found = recognise("stations", columns=["id", "name", "altitude", "tmax", "tmin", "precip"])
    assert found and found["theme"] == "Climate" and found["certainty"] == "likely"
    assert [reason["where"] for reason in found["because"]] == ["columns"] * 3
    # What all data has says nothing, and neither does a hit among a hundred.
    assert theme("stations", columns=["ID", "NAME", "LAT", "LON", "ALTITUDE", "AREA"]) is None
    assert theme("data", columns=[f"c{i}" for i in range(80)] + ["species", "genus"]) is None


def test_the_name_counts_more_than_the_folder_and_metadata_most() -> None:
    assert theme("layer1", folders=["Projects", "Rios"]) == "Water"
    assert theme("roads", folders=["Rios"]) == "Transport"
    assert theme("layer1", folders=["Rios"], keywords=["elevation"]) == "Elevation"
    assert theme("roads", topics=["inlandWaters"]) == "Water"  # an ISO topic
    assert theme("x", keywords=["Protected sites"]) == "Nature protection"  # of INSPIRE


def test_how_sure_it_is() -> None:
    assert sure("roads") == "likely"
    assert sure("roads", topics=["transportation"]) == "stated"
    assert sure("layer1", folders=["Rivers"]) == "unsure"
    doubtful = recognise("rail_and_rivers")
    assert doubtful and doubtful["certainty"] == "unsure"
    assert {doubtful["theme"], doubtful["other"]} == {"Transport", "Water"}
    # Imagery is how it was made and no rival to what it shows.
    assert theme("Sentinel2_NDVI_2021") == "Vegetation"
    assert sure("Sentinel2_NDVI_2021") == "likely"
    assert theme("T29SND", mission="Sentinel-2") == "Imagery"


def test_words_of_the_user_win() -> None:
    assert theme("Rede_Estacoes_XY", own={"xy": "Climate"}) == "Climate"
    assert theme("roads", own={"roads": "My own theme"}) == "My own theme"
    assert theme("Rede viaria", own={"viaria": ""}) is None  # it means nothing here
    assert theme("Estações Meteo", own={"estacoesmeteo": "Water"}) == "Water"
    assert theme("地図 2020", own={"地図": "Boundaries"}) == "Boundaries"


def test_the_vocabulary_does_not_contradict_itself() -> None:
    entries = tomllib.loads(Path(themes.__file__).with_name("themes.toml").read_text("utf-8"))
    strong = [w for entry in entries["theme"] for w in entry["words"].split()]
    columns = [w for entry in entries["theme"] for w in entry["columns"].split()] if all(
        "columns" in entry for entry in entries["theme"]) else []  # fmt: skip
    weak = {w for entry in entries["theme"] for w in entry.get("weak", "").split()}
    assert len(strong) == len(set(strong)) and len(columns) == len(set(columns))
    assert not weak & set(strong)
    for word in (*strong, *weak):
        assert word.rstrip("*").isalnum() and word == plain(word).lower(), word
    # A word has to be found the way it is looked for.
    known = vocabulary()
    for word in strong:
        assert known.of(word.rstrip("*")) is not None or word.endswith("*")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Lisboa_DTM_2019", 2019), ("S2A_20230714T112121", 2023), ("orto-2015-2018", 2018),
        ("censos1991", 1991), ("grid_2000m", None), ("tile_2000x2000", None), ("id_120195", None),
        ("plan_2050", None), ("2004 roads", 2004), ("v2", None), ("img_2021-03-05", 2021),
    ],
)  # fmt: skip
def test_names_tell_the_year(name: str, expected: int | None) -> None:
    found = year(name, [], [])
    assert (found[0] if found else None) == expected


def test_years_from_metadata_and_folders() -> None:
    assert year("dtm", ["2010", "v2"], ["2021-06-30"]) == (2021, "metadata")
    assert year("dtm", ["2010", "old"], []) == (2010, "folder")


def test_words() -> None:
    assert split_words("Lisboa_DTM_2019") == ["lisboa", "dtm", "2019"]
    assert split_words("LandCoverMap") == ["land", "cover", "map"]
    assert split_words("地図") == ["地図"]


def test_the_interface_offers_all_themes_by_the_same_names() -> None:
    texts = Path(__file__).parents[2] / "web/src/i18n/en.ts"
    offered = texts.read_text(encoding="utf-8").split("themes: [")[1].split("]")[0]
    assert [line.strip(' ",') for line in offered.strip().splitlines()] == list(vocabulary().themes)
