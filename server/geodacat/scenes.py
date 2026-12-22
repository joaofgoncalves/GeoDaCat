"""What the names of satellite products say, and which band files make one scene.

Names only: nothing is opened here. The crawler groups files with it, the index reads dates from
it, and the readers learn which band is which colour.
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

FORMAT = "Satellite scene"


@dataclass(frozen=True)
class Scene:
    """What is known about an image taken from above. Everything may be missing."""

    acquired: str | None = None  # ISO, UTC; only a date when the time is not known
    mission: str | None = None  # Sentinel-2
    satellite: str | None = None  # Sentinel-2B
    sensor: str | None = None  # MSI
    level: str | None = None  # L2A
    cloud: float | None = None  # per cent
    tile: str | None = None  # 29SMC, or path and row as 204/033
    orbit: int | None = None  # relative
    direction: str | None = None  # ascending or descending
    sun_elevation: float | None = None
    sun_azimuth: float | None = None
    mode: str | None = None  # IW, GRDH, VV+VH
    product: str | None = None  # the official name

    def over(self, other: "Scene") -> "Scene":
        """This one, with gaps filled from another."""
        mine = {key: value for key, value in asdict(self).items() if value is not None}
        return Scene(**{**asdict(other), **mine})

    def to_json(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value is not None}


# ---------- names ----------


def moment(text: str) -> str | None:
    """`20230714T112119` or `20230714` as ISO. None when it is no date."""
    digits = re.sub(r"\D", "", text)
    for form, length in (("%Y%m%d%H%M%S", 14), ("%Y%m%d%H%M", 12), ("%Y%m%d", 8)):
        if len(digits) >= length:
            try:
                found = datetime.strptime(digits[:length], form).replace(tzinfo=UTC)
            except ValueError:
                return None
            if not 1950 <= found.year <= datetime.now(UTC).year + 1:
                return None
            if length == 8:
                return found.date().isoformat()
            return found.isoformat(timespec="seconds").replace("+00:00", "Z")
    return None


def day_of_year(text: str) -> str | None:
    """`2023195` is 14 July 2023."""
    try:
        year, number = int(text[:4]), int(text[4:7])
        if not (1950 <= year <= datetime.now(UTC).year + 1 and 1 <= number <= 366):
            return None
        return (datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=number - 1)).date().isoformat()
    except ValueError:
        return None


LANDSAT = {"C": "OLI/TIRS", "O": "OLI", "T": "TIRS", "E": "ETM+", "M": "MSS"}
LANDSAT_LEVELS = {"L1": "L1", "L2": "L2", "L3": "L3"}


def landsat_sensor(letter: str, number: int) -> str:
    return "TM" if letter == "T" and number in (4, 5) else LANDSAT[letter]


def sentinel1(m: re.Match[str]) -> Scene:
    kind = m["kind"].rstrip("_")
    polarisation = {"SV": "VV", "SH": "HH", "DV": "VV+VH", "DH": "HH+HV"}.get(m["pol"])
    return Scene(
        acquired=moment(m["start"]), mission="Sentinel-1", satellite=f"Sentinel-1{m['unit']}",
        sensor="C-SAR", level=f"L{m['level']} {kind[:3]}",
        mode=" ".join(p for p in (m["mode"], polarisation) if p), product=m[0],
    )  # fmt: skip


def sentinel2(m: re.Match[str]) -> Scene:
    return Scene(
        acquired=moment(m["start"]), mission="Sentinel-2", satellite=f"Sentinel-2{m['unit']}",
        sensor="MSI", level=m["level"], tile=m["tile"], orbit=int(m["orbit"]), product=m[0],
    )  # fmt: skip


def sentinel2_granule(m: re.Match[str]) -> Scene:
    return Scene(acquired=moment(m["start"]), mission="Sentinel-2", sensor="MSI", tile=m["tile"])


def sentinel3(m: re.Match[str]) -> Scene:
    sensor = {"OL": "OLCI", "SL": "SLSTR", "SR": "SRAL", "SY": "Synergy"}.get(m["sensor"])
    return Scene(
        acquired=moment(m["start"]), mission="Sentinel-3", satellite=f"Sentinel-3{m['unit']}",
        sensor=sensor, level=f"L{m['level']} {m['kind'].strip('_')}", product=m[0],
    )  # fmt: skip


def sentinel5(m: re.Match[str]) -> Scene:
    return Scene(
        acquired=moment(m["start"]), mission="Sentinel-5P", satellite="Sentinel-5P",
        sensor="TROPOMI", level=f"{m['level'].strip('_')} {m['kind'].strip('_')}",
        product=m[0],
    )  # fmt: skip


def landsat(m: re.Match[str]) -> Scene:
    number = int(m["unit"])
    return Scene(
        acquired=moment(m["start"]), mission="Landsat", satellite=f"Landsat {number}",
        sensor=landsat_sensor(m["sensor"], number), level=m["level"],
        tile=f"{m['path']}/{m['row']}", product=m[0],
    )  # fmt: skip


def landsat_old(m: re.Match[str]) -> Scene:
    number = int(m["unit"])
    return Scene(
        acquired=day_of_year(m["day"]), mission="Landsat", satellite=f"Landsat {number}",
        sensor=landsat_sensor(m["sensor"], number), level="L1",
        tile=f"{m['path']}/{m['row']}", product=m[0],
    )  # fmt: skip


def hls(m: re.Match[str]) -> Scene:
    mission = "Landsat" if m["kind"] == "L30" else "Sentinel-2"
    time = m["time"]
    day = day_of_year(m["day"])
    acquired = f"{day}T{time[:2]}:{time[2:4]}:{time[4:]}Z" if day else None
    return Scene(
        acquired=acquired, mission=mission, level=f"HLS {m['kind']}", tile=m["tile"], product=m[0]
    )


def modis(m: re.Match[str]) -> Scene:
    short = m["short"].upper()
    mission, sensor = {
        "MOD": ("Terra", "MODIS"), "MYD": ("Aqua", "MODIS"), "MCD": ("Terra/Aqua", "MODIS"),
        "VNP": ("Suomi NPP", "VIIRS"), "VJ1": ("NOAA-20", "VIIRS"),
    }[short[:3]]  # fmt: skip
    return Scene(
        acquired=day_of_year(m["day"]), mission=mission, satellite=mission, sensor=sensor,
        level=short, tile=m["tile"], product=m[0],
    )  # fmt: skip


def aster(m: re.Match[str]) -> Scene:
    month, day, year, time = m["month"], m["day"], m["year"], m["time"]
    return Scene(
        acquired=moment(f"{year}{month}{day}{time}"), mission="Terra", satellite="Terra",
        sensor="ASTER", level=m["level"], product=m[0],
    )  # fmt: skip


def planet(m: re.Match[str]) -> Scene:
    sky = m["unit"].lower().startswith("ss")
    return Scene(
        acquired=moment(m["start"] + (m["time"] or "")),
        mission="SkySat" if sky else "PlanetScope", satellite=m["unit"],
        level=m["level"].upper() if len(m["level"]) == 2 else None, product=m[0],
    )  # fmt: skip


def airbus(m: re.Match[str]) -> Scene:
    name = {"PHR1": "Pléiades 1", "PNEO": "Pléiades Neo ", "SPOT6": "SPOT 6", "SPOT7": "SPOT 7"}
    unit = m["unit"].upper()
    family = next(key for key in name if unit.startswith(key))
    satellite = name[family] + unit[len(family) :]
    mission = satellite.split(" ")[0] if satellite.startswith("SPOT") else (
        "Pléiades Neo" if unit.startswith("PNEO") else "Pléiades")  # fmt: skip
    return Scene(
        acquired=moment(m["start"]), mission=mission, satellite=satellite, mode=m["kind"].upper(),
        product=m[0],
    )  # fmt: skip


START = r"(?<![A-Za-z0-9])"
RULES: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], Scene]], ...] = tuple(
    (re.compile(START + pattern, re.IGNORECASE if loose else 0), make)
    for pattern, make, loose in (
        (r"S1(?P<unit>[A-D])_(?P<mode>IW|EW|WV|S[1-6]|EN|N\d)_(?P<kind>[A-Z]{3}[FHM_])_"
         r"(?P<level>[012])[SA](?P<pol>SH|SV|DH|DV|HH|HV|VV|VH)_(?P<start>\d{8}T\d{6})_"
         r"\d{8}T\d{6}_\d{6}_[0-9A-F]{6}_[0-9A-F]{4}", sentinel1, False),
        (r"S2(?P<unit>[A-D])_MSI(?P<level>L1C|L2A|L1B)_(?P<start>\d{8}T\d{6})_N\d{4}_"
         r"R(?P<orbit>\d{3})_T(?P<tile>\d\d[A-Z]{3})_\d{8}T\d{6}", sentinel2, False),
        (r"T(?P<tile>\d\d[A-Z]{3})_(?P<start>\d{8}T\d{6})", sentinel2_granule, False),
        (r"S3(?P<unit>[A-D_])_(?P<sensor>OL|SL|SR|SY|DO|MW|GN|AX)_(?P<level>[012_])_"
         r"(?P<kind>\w{6})_(?P<start>\d{8}T\d{6})_\d{8}T\d{6}[0-9A-Za-z_]*", sentinel3, False),
        (r"S5P_[A-Z]{4}_(?P<level>L\db?_?)_(?P<kind>[A-Z0-9_]{6})_(?P<start>\d{8}T\d{6})_"
         r"\d{8}T\d{6}_\d{5}[0-9T_]*", sentinel5, False),
        (r"L(?P<sensor>[COTEM])0(?P<unit>[1-9])_(?P<level>L[123]\w\w)_(?P<path>\d{3})"
         r"(?P<row>\d{3})_(?P<start>\d{8})_\d{8}_\d\d_(?:T1|T2|RT|A1|A2)", landsat, False),
        (r"L(?P<sensor>[COTEM])(?P<unit>[1-9])(?P<path>\d{3})(?P<row>\d{3})(?P<day>\d{7})"
         r"[A-Z]{3}\d\d", landsat_old, False),
        (r"HLS\.(?P<kind>[LS]30)\.T(?P<tile>\d\d[A-Z]{3})\.(?P<day>\d{7})T(?P<time>\d{6})\.v\d\.\d",
         hls, False),
        (r"(?P<short>(?:MOD|MYD|MCD|VNP|VJ1)\w{2,6})\.A(?P<day>\d{7})(?:\.(?P<tile>h\d\dv\d\d))?",
         modis, False),
        (r"AST_(?P<level>L1T|L1A|L1B|\d\d)_\d{3}(?P<month>\d\d)(?P<day>\d\d)(?P<year>\d{4})"
         r"(?P<time>\d{6})", aster, False),
        (r"(?P<start>20\d{6})_(?:(?P<time>\d{6})_)?(?:\d\d_)?(?P<unit>[0-9a-f]{4}|ss\w{2,4})_"
         r"(?:u\d{4}_)?(?P<level>[13][AB]|(?:basic_|ortho_)?analytic|visual)", planet, True),
        (r"(?:DIM|IMG)?_?(?P<unit>PHR1[AB]|PNEO[34]|SPOT[67])_(?P<kind>MS-FS|PMS-N|PMS-X|MS|PMS|P)"
         r"_(?:\d{3}_)?(?P<start>20\d{12})", airbus, True),
    )
)  # fmt: skip


def from_name(name: str) -> Scene | None:
    """What the official name of a product says. Works on files, folders and cut-out parts."""
    for pattern, make in RULES:
        if match := pattern.search(name):
            return make(match)
    return None


# A complete date in any other name: `Satellite_scene_20230714`, `ortho-2019-05-31`.
ANY_DATE = re.compile(
    r"(?<!\d)((?:19[5-9]|20\d)\d)([-_.]?)(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?!\d)"
    r"(?!\s?[ck]?m(?![a-z]))",  # "ortho_2019_05_10m" is of May, with pixels of 10 m
    re.IGNORECASE,
)


def date_in(name: str) -> str | None:
    found = [d for m in ANY_DATE.finditer(name) if (d := moment(m[1] + m[3] + m[4]))]
    return found[0] if len(set(found)) == 1 else None  # two dates are a period, not a moment


# ---------- which files make one scene ----------

LANDSAT_BANDS = (r"B\d{1,2}|B6_VCID_[12]|BQA|QA_PIXEL|QA_RADSAT|SR_B\d|SR_QA_AEROSOL|SR_CLOUD_QA|"
                 r"SR_ATMOS_OPACITY|ST_B\d{1,2}|ST_[A-Z]{2,5}|[VS][AZ]A")  # fmt: skip
GROUPS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"(?P<scene>L[COTEM]0\d_L\w{{3}}_\d{{6}}_\d{{8}}_\d{{8}}_\d\d_(?:T1|T2|RT))_"
        rf"(?P<band>{LANDSAT_BANDS})\.tiff?",
        r"(?P<scene>L[COTEM]\d\d{13}[A-Z]{3}\d\d)_(?P<band>B\d{1,2}|B6_VCID_[12]|BQA)\.tiff?",
        r"(?P<scene>T\d\d[A-Z]{3}_\d{8}T\d{6})_(?P<band>B\d[\dA]|TCI|SCL|AOT|WVP)"
        r"(?:_(?P<metres>\d0)m)?\.(?:jp2|tiff?)",
        r"(?P<scene>HLS\.[LS]30\.T\d\d[A-Z]{3}\.\d{7}T\d{6}\.v\d\.\d)\."
        r"(?P<band>B\d[\dA]|Fmask|[SV][AZ]A)\.tiff?",
    )
)
# Text files that describe the scene: `..._T1_MTL.txt`, `..._T1_ANG.txt`.
ABOUT = re.compile(
    r"(?P<scene>L[COTEM]\d\w+?)_(?:MTL|ANG|VER|GCP|stac|\w\w_stac)\.(?:txt|xml|json|jpg)",
    re.IGNORECASE,
)
ARCHIVES = re.compile(
    r"(?:S1[A-D]_\w+|S2[A-D]_MSIL\w+|S3[A-D_]_\w+)(?:\.(?:SAFE|SEN3))?\.zip|"
    r"L[COTEM]0\d_L\w{3}_\d{6}_\d{8}_\d{8}_\d\d_(?:T1|T2|RT)\.tar",
    re.IGNORECASE,
)
PRODUCT_FOLDERS = {".safe": "manifest.safe", ".sen3": "xfdumanifest.xml"}


def is_product_folder(path: str, names: set[str]) -> bool:
    """A `.SAFE` or `.SEN3` folder as ESA delivers it. `names` are the files in it, small."""
    ending = path.lower()[-5:]
    marker = PRODUCT_FOLDERS.get(ending)
    return marker is not None and (marker in names or any(n.startswith("mtd_msi") for n in names))


@dataclass(frozen=True)
class BandFile:
    scene: str
    band: str
    metres: int | None


def band_file(name: str) -> BandFile | None:
    for pattern in GROUPS:
        if match := pattern.fullmatch(name):
            metres = match.groupdict().get("metres")
            return BandFile(match["scene"], match["band"].upper(), int(metres) if metres else None)
    return None


# ---------- what the bands are ----------


@dataclass(frozen=True)
class Band:
    name: str
    meaning: str  # the common name of the STAC standard, or ''
    micrometres: float | None = None
    files: tuple[str, ...] = field(default=())


def table(text: str) -> dict[str, tuple[str, float | None]]:
    """`B04:red:0.665` as lookup."""
    found: dict[str, tuple[str, float | None]] = {}
    for entry in text.split():
        name, meaning, *waves = entry.split(":")
        found[name] = (meaning, float(waves[0]) if waves else None)
    return found


MSI = table("""B01:coastal:0.443 B02:blue:0.490 B03:green:0.560 B04:red:0.665 B05:rededge071:0.704
    B06:rededge075:0.740 B07:rededge078:0.783 B08:nir:0.842 B8A:nir08:0.865 B09:nir09:0.945
    B10:cirrus:1.375 B11:swir16:1.610 B12:swir22:2.190 SCL:classes AOT:aerosol WVP:vapour""")
OLI = table("""B1:coastal:0.443 B2:blue:0.482 B3:green:0.561 B4:red:0.655 B5:nir08:0.865
    B6:swir16:1.609 B7:swir22:2.201 B8:pan:0.590 B9:cirrus:1.373 B10:lwir11:10.90
    B11:lwir12:12.00""")
TM = table("""B1:blue:0.485 B2:green:0.560 B3:red:0.660 B4:nir08:0.835 B5:swir16:1.650
    B6:lwir:11.45 B7:swir22:2.220 B8:pan:0.710""")
MSS = table("B1:green:0.55 B2:red:0.65 B3:rededge:0.75 B4:nir08:0.95")
MSS_OLD = table("B4:green:0.55 B5:red:0.65 B6:rededge:0.75 B7:nir08:0.95")
HLS_L = table("""B01:coastal:0.443 B02:blue:0.482 B03:green:0.561 B04:red:0.655 B05:nir08:0.865
    B06:swir16:1.609 B07:swir22:2.201 B09:cirrus:1.373 B10:lwir11:10.90 B11:lwir12:12.00""")


def meaning_of(scene: str, band: str) -> tuple[str, float | None]:
    """The colour a band stands for and its wavelength, by the product it belongs to."""
    name = band.upper().removeprefix("SR_").removeprefix("ST_")
    if scene.upper().startswith(("S2", "T", "HLS.S30")):
        return MSI.get(name, ("", None))
    if scene.upper().startswith("HLS.L30"):
        return HLS_L.get(name, ("", None))
    number = re.match(r"L([COTEM])0?(\d)", scene, re.IGNORECASE)
    if number is None:
        return "", None
    if int(number[2]) >= 8:
        return OLI.get(name, ("", None))
    if number[1].upper() == "M":
        return (MSS if int(number[2]) >= 4 else MSS_OLD).get(name, ("", None))
    return TM.get(name.replace("B6_VCID_1", "B6"), ("", None))


def is_colour(file: str) -> bool:
    """Whether a band file holds what the sensor saw, and not a mask or angles."""
    one = band_file(file)
    return one is not None and meaning_of(one.scene, one.band)[1] is not None
