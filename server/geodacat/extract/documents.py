"""Reads the metadata files that lie beside a dataset. Runs only in a worker process."""

import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from geodacat.paths import extended

MAX_SIZE = 4_000_000  # bytes; larger files are not metadata written for people
MAX_ORIGINAL = 1_000_000
MAX_TEXT = 10_000
MAX_VALUES = 100


@dataclass
class Document:
    file: str
    standard: str
    original: str
    content: dict[str, list[str]] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


# Field names of the catalogue, and where each standard keeps them. Paths name the last steps
# only, without namespaces, so that the many dialects of one standard are covered.
ISO = {
    "title": ("CI_Citation/title",),
    "abstract": ("abstract",),
    "purpose": ("purpose",),
    "keywords": ("MD_Keywords/keyword",),
    "topics": ("topicCategory",),
    "organisations": ("organisationName", "CI_Organisation/name"),
    "people": ("individualName", "CI_Individual/name"),
    "dates": ("CI_Date/date",),
    "licence": ("useLimitation", "otherConstraints"),
    "lineage": ("LI_Lineage/statement",),
    "language": ("language",),
}
FGDC = {
    "title": ("citeinfo/title",),
    "abstract": ("descript/abstract",),
    "purpose": ("descript/purpose",),
    "keywords": ("themekey", "placekey"),
    "organisations": ("origin", "cntorg"),
    "people": ("cntper",),
    "dates": ("pubdate",),
    "licence": ("useconst", "accconst"),
    "lineage": ("procdesc",),
}
ESRI = {
    "title": ("idCitation/resTitle",),
    "abstract": ("idAbs",),
    "purpose": ("idPurp",),
    "keywords": ("searchKeys/keyword", "themeKeys/keyword", "placeKeys/keyword"),
    "organisations": ("rpOrgName", "idCredit"),
    "people": ("rpIndName",),
    "dates": ("pubDate", "createDate"),
    "licence": ("useLimit",),
    "lineage": ("dqInfo/dataLineage/statement",),
}
QGIS = {
    "title": ("title",),
    "abstract": ("abstract",),
    "keywords": ("keywords/keyword",),
    "organisations": ("contact/organization",),
    "people": ("contact/name",),
    "dates": ("date",),
    "licence": ("license", "rights"),
    "lineage": ("history",),
    "language": ("language",),
}


def local_name(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def standard_of(root: ElementTree.Element) -> tuple[str, dict[str, tuple[str, ...]]] | None:
    name = local_name(root.tag)
    if name in ("MD_Metadata", "MI_Metadata"):
        return "ISO 19115", ISO
    if name == "qgis":
        return "QGIS", QGIS
    if name == "metadata":
        children = {local_name(child.tag) for child in root}
        if children & {"Esri", "dataIdInfo"} and root.find("./dataIdInfo") is not None:
            return "Esri", ESRI
        if "idinfo" in children:
            return "FGDC", FGDC
    for child in root:  # catalogue services wrap the record in their own answer
        found = local_name(child.tag)
        if found in ("MD_Metadata", "MI_Metadata"):
            return "ISO 19115", ISO
    return None


def walk(node: ElementTree.Element, path: str = "") -> Iterator[tuple[str, ElementTree.Element]]:
    for child in node:
        here = f"{path}/{local_name(child.tag)}"
        yield here, child
        yield from walk(child, here)


def plain(text: str) -> str:
    """Esri stores descriptions as HTML inside the XML."""
    text = re.sub(r"<\s*(br|/p|/div|/li)\b[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^<>]+>", "", text)
    for entity, sign in (("&nbsp;", " "), ("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")):
        text = text.replace(entity, sign)
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)[:MAX_TEXT]


def value_of(node: ElementTree.Element) -> str:
    """ISO wraps texts in elements such as CharacterString, and codes in attributes."""
    text = plain(" ".join(part for part in node.itertext() if part.strip()))
    if text:
        return text
    codes = (n.get("codeListValue") or n.get("value") for n in node.iter())
    return next((code for code in codes if code), "")


def parse(file: str, data: bytes) -> Document | None:
    """None when the file is XML of another kind, for example a map style."""
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError, LookupError):
        return None
    found = standard_of(root)
    if found is None:
        return None
    standard, fields = found
    content: dict[str, list[str]] = {}
    for path, node in walk(root):
        for name, endings in fields.items():
            if any(path.endswith("/" + ending) for ending in endings):
                value = value_of(node)
                values = content.setdefault(name, [])
                if value and value not in values and len(values) < MAX_VALUES:
                    values.append(value)
    content = {name: content[name] for name in fields if content.get(name)}
    if not content:
        return None
    return Document(file, standard, data.decode("utf-8", errors="replace")[:MAX_ORIGINAL], content)


def read_documents(asset: Path, members: Sequence[str]) -> list[Document]:
    folder = asset if asset.is_dir() else asset.parent
    found = []
    for name in members:
        lower = name.lower()
        if not lower.endswith((".xml", ".qmd")) or lower.endswith(".aux.xml"):
            continue
        path = Path(extended(folder / name))
        try:
            if path.stat().st_size > MAX_SIZE:
                continue
            document = parse(name, path.read_bytes())
        except OSError:
            continue  # the dataset itself is still worth showing
        if document:
            found.append(document)
    return found
