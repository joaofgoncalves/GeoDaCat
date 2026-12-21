"""Themes: what they are recognised by, and words that users add."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from geodacat.api.organise import Change, outcome
from geodacat.api.security import who_may_change
from geodacat.api.services import OpenCatalogue, RunningCrawler, SearchEngine
from geodacat.catalog.themes import vocabulary
from geodacat.organise import changes, words
from geodacat.organise.selection import Selection

router = APIRouter(prefix="/api/themes", tags=["themes"])


class OwnWord(BaseModel):
    word: str
    shown: str
    theme: str  # empty: the word says nothing


class Theme(BaseModel):
    name: str
    known: list[str]  # words of GeoDaCat; a star stands for any ending


class Themes(BaseModel):
    themes: list[Theme]
    own: list[OwnWord]


class NewWords(BaseModel):
    words: list[str] = Field(min_length=1, max_length=50)
    theme: str = Field(max_length=300)


class Suggestion(BaseModel):
    word: str
    among: int  # of the datasets asked about
    everywhere: int  # of all


@router.get("", operation_id="listThemes")
def list_themes(catalogue: OpenCatalogue) -> Themes:
    known: dict[str, list[str]] = {name: [] for name in vocabulary().themes}
    for word, theme in vocabulary().words.items():
        known[theme].append(word)
    with catalogue.read() as db:
        own = [OwnWord(**row) for row in words.listed(db)]
    return Themes(themes=[Theme(name=k, known=sorted(v)) for k, v in known.items()], own=own)


@router.post("/suggestions", operation_id="suggestWords")
def suggest_words(
    what: Selection, catalogue: OpenCatalogue, engine: SearchEngine
) -> list[Suggestion]:
    """Words in the names of some datasets, by which others like them could be recognised."""
    with catalogue.read() as db:
        return [Suggestion(**row) for row in words.suggested(db, what.resolve(db, engine))]


@router.post("/words", operation_id="teachWords", dependencies=[Depends(who_may_change)])
def teach_words(wanted: NewWords, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Change:
    theme = " ".join(wanted.theme.split())
    with (
        catalogue.write() as db,
        changes.recorded(db, "theme-words", words=wanted.words, theme=theme) as batch,
    ):
        done = words.teach(db, wanted.words, theme)
    crawler.wake()
    return outcome(done, batch)


@router.delete("/words/{word}", operation_id="forgetWord", dependencies=[Depends(who_may_change)])
def forget_word(word: str, catalogue: OpenCatalogue, crawler: RunningCrawler) -> Change:
    with catalogue.write() as db, changes.recorded(db, "theme-word-gone", words=[word]) as batch:
        done = words.forget(db, word)
    crawler.wake()
    return outcome(done, batch)
