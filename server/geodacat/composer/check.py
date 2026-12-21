"""Print checks use the same measured boxes and projected scales as the export."""

import sqlite3
from itertools import combinations
from typing import Literal

import numpy as np
from pydantic import BaseModel

from geodacat.composer import colours, elements, pages, store
from geodacat.composer import model as m


class Finding(BaseModel):
    kind: Literal["layer", "frame", "element"]
    id: str
    name: str
    reason: Literal[
        "missing",
        "offline",
        "small",
        "coarse",
        "outside",
        "overlap",
        "credits",
        "colour",
        "grey",
        "coordinates",
    ]


def findings(db: sqlite3.Connection, doc: m.MapDocument, dpi: int, name: str = "") -> list[Finding]:
    layout = pages.layout(doc, store.systems(db, doc), store.details(db, doc, name))
    states = {item.uid: item.state for item in store.used(db, doc)}
    issues: list[Finding] = []

    def report(item: m.Layer | m.MapFrame | m.Element, reason: str) -> None:
        kind = (
            "frame"
            if isinstance(item, m.MapFrame)
            else "layer"
            if isinstance(item, m.AnyLayer)
            else "element"
        )
        issues.append(
            Finding.model_validate(
                dict(
                    kind=kind,
                    id=item.id,
                    name=getattr(item, "name", "") or getattr(item, "text", "")[:60],
                    reason=reason,
                )
            )
        )

    for layer in doc.layers:
        views = [layout.frames[f.id] for f in doc.frames if layer in doc.shown(f)]
        if not views or isinstance(layer, m.ReliefLayer):
            continue
        ids = layer.datasets if isinstance(layer, m.FootprintLayer) else [layer.dataset]
        status = {states.get(str(uid)) for uid in ids}
        if "missing" in status or "gone" in status:
            report(layer, "missing")
        if "offline" in status:
            report(layer, "offline")
        swatches: list[str] = []
        if not isinstance(layer, m.FootprintLayer) and status == {"ready"}:
            row = db.execute(
                "SELECT position FROM dataset WHERE uid=?", (str(layer.dataset),)
            ).fetchone()
            if row and row[0] != "located":
                report(layer, "coordinates")
        if isinstance(layer, m.RasterLayer):
            row = db.execute(
                "SELECT pixel_size FROM dataset WHERE uid=?", (str(layer.dataset),)
            ).fetchone()
            if (
                row
                and row[0]
                and any(row[0] * 1000 / view.scale > min(0.5, 50.8 / dpi) for view in views)
            ):
                report(layer, "coarse")
            if style := layer.style:
                if style.mode == "classes":
                    swatches = [s.colour for s in style.classes if s.visible]
                elif style.mode not in ("rgb", "relief"):
                    swatches = colours.PALETTES[style.ramp].colours
        if isinstance(layer, m.VectorLayer):
            if layer.style.labels and layer.style.labels.size < 6:
                report(layer, "small")
            if by := layer.style.by:
                swatches = [s.colour for s in by.classes if s.visible]
        if len(swatches) > 1:
            if not safe(swatches):
                report(layer, "colour")
            rgb = np.array([list(bytes.fromhex(c[1:])) for c in swatches])
            if np.min(np.abs(np.diff(rgb @ [0.2126, 0.7152, 0.0722]))) < 12:
                report(layer, "grey")
    if elements.credits(doc) and not any(
        isinstance(e, m.Credits) and e.visible for e in doc.elements
    ):
        report(doc.frames[0], "credits")
    visible: list[m.MapFrame | m.Element] = [
        part for part in (*doc.frames, *doc.elements) if part.id in layout.placed
    ]
    for part in visible:
        box = layout.placed[part.id]
        if (
            min(box.x, box.y) < -0.01
            or box.x + box.width > doc.page.width + 0.01
            or box.y + box.height > doc.page.height + 0.01
        ):
            report(part, "outside")
        if getattr(part, "size", 6) < 6:
            report(part, "small")
    covered = set()
    for a, b in combinations(visible, 2):
        if (isinstance(a, m.MapFrame) or isinstance(b, m.MapFrame)) and not all(
            isinstance(p, m.MapFrame) and p.role == "map" for p in (a, b)
        ):
            continue
        x, y = layout.placed[a.id], layout.placed[b.id]
        if (
            min(x.x + x.width, y.x + y.width) > max(x.x, y.x) + 0.1
            and min(x.y + x.height, y.y + y.height) > max(x.y, y.y) + 0.1
        ):
            for item in (a, b):
                if item.id not in covered:
                    report(item, "overlap")
                covered.add(item.id)
    return issues


MACHADO = np.array(
    [
        [
            [0.152286, 1.052583, -0.204868],
            [0.114503, 0.786281, 0.099216],
            [-0.003882, -0.048116, 1.051998],
        ],
        [
            [0.367322, 0.860646, -0.227968],
            [0.280085, 0.672501, 0.047413],
            [-0.011820, 0.042940, 0.968881],
        ],
    ]
)
LMS = np.array(
    [[0.412221, 0.536333, 0.051446], [0.211903, 0.6807, 0.107397], [0.088302, 0.281719, 0.629979]]
)
LAB = np.array(
    [
        [0.210454, 0.793618, -0.004072],
        [1.977998, -2.428592, 0.450594],
        [0.025904, 0.782772, -0.808676],
    ]
)


def safe(colours: list[str]) -> bool:
    rgb = np.array([list(bytes.fromhex(c[1:])) for c in colours]) / 255
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    for matrix in MACHADO:
        seen = (linear @ matrix.T).clip(0, 1)
        lab = np.cbrt(seen @ LMS.T) @ LAB.T
        if np.linalg.norm(np.diff(lab, axis=0), axis=1).min() < 0.06:
            return False
    return True
