import math
from collections import Counter
from typing import Any

from geodacat.composer.breaks import breaks
from geodacat.composer.colours import PALETTES
from geodacat.composer.model import Category, Classification
from geodacat.extract.table import Table


def classify(table: Table, field: str, method: Any, steps: int) -> Classification:
    column = next((i for i, f in enumerate(table.fields) if f.GetName() == field), None)
    if column is None:
        raise ValueError("Choose a column in this layer.")
    counts: Counter[str] = Counter()
    values: list[float] = []
    missing = False
    for raw in table.values(column):
        if raw is None or raw == "":
            missing = True
        elif method == "categories":
            counts[str(raw)[:1024]] += 1
        elif isinstance(raw, (int, float)) and math.isfinite(raw):
            values.append(raw)
        else:
            missing = True
    if not values and not counts:
        raise ValueError("This column has no values for that style.")
    edges: list[float] = []
    if method == "categories":
        row = PALETTES["Paired"].colours
        classes = [
            Category(value=v, name=v[:200], colour=row[i])
            for i, (v, _) in enumerate(counts.most_common(12))
        ]
    else:
        edges = breaks(values, method, steps)
        row = PALETTES["viridis"].colours
        classes = [
            Category(
                value=str(v),
                name=f"≤ {v:g}" if i == 0 else f"> {edges[i - 1]:g} to {v:g}",
                colour=row[round(i * (len(row) - 1) / max(1, len(edges) - 1))],
            )
            for i, v in enumerate(edges)
        ]
    other = (
        Category(value="", name="Other", colour="#8a96a1") if missing or len(counts) > 12 else None
    )
    return Classification(field=field, method=method, classes=classes, edges=edges, other=other)
