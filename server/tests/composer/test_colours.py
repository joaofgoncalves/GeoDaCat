"""Check neighbouring swatches in linear light under both Machado et al. (2009) models."""

import numpy as np

from geodacat.composer.colours import PALETTES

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


def test_safety() -> None:
    for row in PALETTES.values():
        assert row.safe == safe(row.colours), row.name
