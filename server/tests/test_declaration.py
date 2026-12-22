"""The AI declaration (aidecl.org) must be true for the version it is shipped with."""

import json
from datetime import date
from pathlib import Path

from geodacat import __version__

DECLARATION = json.loads(
    (Path(__file__).parents[2] / "aidecl.json").read_text(encoding="utf-8"),
)


def test_it_is_about_this_version() -> None:
    assert DECLARATION["project"]["name"] == "GeoDaCat"
    assert DECLARATION["project"]["version"] == __version__


def test_it_has_what_the_format_asks_for() -> None:
    usage, made = DECLARATION["ai_usage"], DECLARATION["declaration"]
    assert DECLARATION["schema_version"] == "1.0.0"
    assert usage["used"] and usage["summary"] and made["declared_by"]
    share = usage["ai_proportion"]
    assert (
        sum(share[f"{kind}_percent"] for kind in ("ai_generated", "ai_assisted", "human_only"))
        == 100
    )
    for tool in usage["tools"]:
        start, end = (date.fromisoformat(tool["period"][key]) for key in ("start", "end"))
        assert start <= end <= date.fromisoformat(made["date"])
