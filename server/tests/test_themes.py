from pathlib import Path

import pytest

from geodacat.catalog.themes import WORDS, split_words, theme, year


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("MDT_Lisboa_10m", "Elevation"), ("dem_30m_srtm", "Elevation"),
        ("Ortofotomapa 2018", "Imagery"), ("S2A_MSIL2A_20230714T112121", "Imagery"),
        ("LC08_L2SP_204033", "Imagery"), ("landCoverMap", "Land cover"),
        ("COS2018v2", "Land cover"), ("Uso do Solo", "Land cover"), ("ndvi_mean", "Vegetation"),
        ("Área ardida", "Vegetation"),
        ("rede_hidrografica_rios", "Water"), ("osm_roads", "Transport"),
        ("Edifícios", "Buildings"),
        ("CAOP_freguesias", "Boundaries"), ("parcelas_cadastro", "Parcels"),
        ("precipitação_média", "Climate"), ("carta_solos", "Geology and soil"),
        ("censos_2021_bgri", "Population"), ("x1", None), ("results_final", None),
    ],
)  # fmt: skip
def test_names_tell_the_theme(name: str, expected: str | None) -> None:
    assert theme(name, [], []) == expected


def test_the_name_counts_more_than_the_folder_and_keywords_help() -> None:
    assert theme("layer1", ["Projects", "Rios"], []) == "Water"
    assert theme("roads", ["Rios"], []) == "Transport"
    assert theme("layer1", ["Rios"], ["elevation"]) == "Elevation"
    assert theme("layer1", [], ["inlandWaters"]) == "Water"  # an ISO topic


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
    assert [line.strip(' ",') for line in offered.strip().splitlines()] == list(WORDS)
