import pytest
from third_party import fits_gpl3


@pytest.mark.parametrize(
    ("licence", "fits"),
    [
        ("MIT", True),
        ("GPL-2.0-or-later", True),
        ("GPL-3.0-only", True),
        ("LGPL-2.1-only", True),
        ("GPL-2.0-only OR FTL", True),
        ("(MIT OR Apache-2.0)", True),
        ("MPL-2.0", True),
        ("GPL-2.0-only", False),
        ("GPL-2.0", False),
        ("AGPL-3.0-only", False),
        ("MPL-1.1", False),
        ("MIT AND GPL-2.0-only", False),
        ("not stated", False),
    ],
)
def test_what_may_go_into_the_installer(licence: str, fits: bool) -> None:
    assert fits_gpl3(licence) == fits
