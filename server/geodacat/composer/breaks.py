"""Bounded Fisher-Jenks fits to ordered samples, retaining repeated values as weights."""

import math
from typing import Literal

import numpy as np

Method = Literal["natural", "equal", "quantiles", "round"]


def breaks(values: list[float], method: Method = "natural", steps: int = 5) -> list[float]:
    """Inclusive upper edges, including the maximum. Equal values are never split."""
    if not values:
        return []
    x = np.sort(np.asarray(values, dtype=float))
    low, high = float(x[0]), float(x[-1])
    steps = min(max(steps, 1), 9, len(x))
    if high == low or steps == 1:
        return [high]
    if method == "equal":
        return [float(v) for v in np.linspace(low, high, steps + 1)[1:]]
    if method == "round":
        aim = (high - low) / steps
        unit = 10.0 ** math.floor(math.log10(aim))
        width = next(n * unit for n in (1, 2, 2.5, 5, 10) if n * unit >= aim)
        start = math.floor(low / width)
        cuts = [(start + i) * width for i in range(1, steps)]
        return [v for v in cuts if low < v < high] + [high]
    if method == "quantiles":
        return sorted({float(x[math.ceil(i * len(x) / steps) - 1]) for i in range(1, steps + 1)})
    if len(x) > 5000:
        x = x[np.linspace(0, len(x) - 1, 5000).astype(int)]
    distinct, weights = np.unique(x, return_counts=True)
    count = len(distinct)
    if count <= steps:
        return [float(v) for v in distinct]
    scaled = (distinct - low) / (high - low)
    w = np.r_[0, np.cumsum(weights)]
    sums = np.r_[0, np.cumsum(scaled * weights)]
    squares = np.r_[0, np.cumsum(scaled**2 * weights)]
    cost = np.full(count + 1, np.inf)
    cost[0] = 0
    cut = np.zeros((steps + 1, count + 1), dtype=int)
    for k in range(1, steps + 1):
        previous = cost
        cost = np.full(count + 1, np.inf)
        for end in range(k, count + 1):
            starts = slice(k - 1, end)
            variance = (
                squares[end]
                - squares[starts]
                - (sums[end] - sums[starts]) ** 2 / (w[end] - w[starts])
            )
            totals = previous[starts] + variance
            best = int(totals.argmin())
            cost[end] = totals[best]
            cut[k, end] = best + k - 1
    edges = []
    end = count
    for k in range(steps, 0, -1):
        edges.append(float(distinct[end - 1]))
        end = int(cut[k, end])
    return edges[::-1]
