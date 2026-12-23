"""Finding files again that were moved. First a trial, then the decision."""

import sys
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from geodacat.api.browse import FULL_PATH, check_server, local
from geodacat.api.organise import Change
from geodacat.api.security import AnyCaller, who_may_change
from geodacat.api.services import OpenCatalogue, RunningCrawler, RunningRepairs
from geodacat.errors import NotThere, Refused
from geodacat.ids import from_ns
from geodacat.paths import bare
from geodacat.repair import apply, matching, trial
from geodacat.repair.service import Trial

router = APIRouter(prefix="/api/repair", tags=["repair"])
SHOWN = 300  # pairs of each kind
LevelName = Literal["certain", "likely", "possible", "copy"]


class Wanted(BaseModel):
    """`source`: the whole source lies in `folder` now. `files`: look for missing files there;
    of one source, of one file, or all. Without a folder, everywhere in the catalogue."""

    kind: Literal["source", "files"]
    folder: str = Field(default="", max_length=32_000)
    source: int | None = None
    asset: UUID | None = None


class SourceOutcome(BaseModel):
    folder: str
    same: int
    changed: int
    lost: int
    lost_examples: list[str]
    new: int
    better: str | None  # a folder near it that fits better


class FoundPair(BaseModel):
    asset: str
    level: LevelName
    old: str
    new: str


class Move(BaseModel):
    old: str
    new: str
    files: int


class Unfound(BaseModel):
    asset: str
    path: str
    fits: int  # files that could be meant, but cannot be told apart


class FilesOutcome(BaseModel):
    folder: str
    adds_source: bool  # the folder is not in the catalogue yet
    levels: dict[LevelName, int]
    moves: list[Move]
    pairs: list[FoundPair]
    unfound: list[Unfound]
    unfound_count: int


class TrialState(BaseModel):
    id: int
    state: Literal["looking", "done", "failed"]
    seen: int
    problem: str | None
    source: SourceOutcome | None = None
    files: FilesOutcome | None = None


class Decision(BaseModel):
    """Which pairs of a trial to repair: whole levels, and single files by the id of their entry."""

    levels: set[LevelName] = {"certain", "likely"}
    also: set[UUID] = Field(default=set(), max_length=10_000)
    without: set[UUID] = Field(default=set(), max_length=10_000)


class NearFile(BaseModel):
    name: str
    path: str
    format: str
    size: int
    modified_at: str
    fits: bool  # has the format of the file that is missing


class NearQuestion(BaseModel):
    asset: UUID
    folder: str = Field(max_length=32_000)


class OneFile(BaseModel):
    asset: UUID
    path: str = Field(min_length=1, max_length=32_000)


def shown(found: Trial) -> TrialState:
    state = TrialState(id=found.id, state=found.state, seen=found.seen, problem=found.problem)
    result = found.result
    if isinstance(result, trial.SourceTrial):
        state.source = SourceOutcome(
            folder=result.folder, same=result.same, changed=result.changed,
            lost=len(result.lost), lost_examples=result.lost[:SHOWN], new=result.new,
            better=result.better,
        )  # fmt: skip
    elif isinstance(result, trial.FilesTrial):
        state.files = files_outcome(result)
    return state


def files_outcome(result: trial.FilesTrial) -> FilesOutcome:
    plan = result.plan
    levels: dict[LevelName, int] = {"certain": 0, "likely": 0, "possible": 0, "copy": 0}
    pairs = []
    for pair in plan.pairs:
        name: LevelName = pair.level.name  # type: ignore[assignment]
        levels[name] += 1
        if levels[name] <= SHOWN:
            lost, found = pair.lost, pair.found
            old = matching.full_path(lost.root, lost.path)
            new = matching.full_path(found.root, found.path)
            pairs.append(FoundPair(asset=lost.uid, level=name, old=old, new=new))
    unfound = [*plan.unclear, *((lost, 0) for lost in plan.nothing)]
    good = [pair for pair in plan.pairs if pair.level <= matching.Level.likely]
    return FilesOutcome(
        folder=result.folder,
        adds_source=bool(result.folder) and result.source_id is None,
        levels=levels,
        moves=[Move(old=a, new=b, files=n) for a, b, n in matching.moves_of(good)[:20]],
        pairs=pairs,
        unfound=[
            Unfound(asset=lost.uid, path=matching.full_path(lost.root, lost.path), fits=fits)
            for lost, fits in unfound[:SHOWN]
        ],
        unfound_count=len(unfound),
    )


def clean_folder(who: AnyCaller, text: str) -> str:
    folder = local(text.strip().strip('"'))
    if sys.platform == "win32":
        folder = folder.replace("/", "\\")
    check_server(who, folder)
    if folder and not Path(folder).is_absolute():
        raise HTTPException(400, FULL_PATH)
    return folder if len(folder) <= 3 else bare(folder)


@router.post("/trials", operation_id="startTrial", status_code=202)
def start_trial(wanted: Wanted, repairs: RunningRepairs, who: AnyCaller) -> TrialState:
    """Looks in the background. Ask for the trial again until it is no longer `looking`."""
    folder = clean_folder(who, wanted.folder)
    if wanted.kind == "source":
        if wanted.source is None or not folder:
            raise HTTPException(400, "Please choose the folder where the files are now.")
        return shown(repairs.start_source(wanted.source, folder))
    asset = str(wanted.asset) if wanted.asset else None
    return shown(repairs.start_files(wanted.source, asset, folder))


@router.get("/trials/{number}", operation_id="getTrial")
def get_trial(number: int, repairs: RunningRepairs) -> TrialState:
    return shown(repairs.get(number))


@router.delete("/trials/{number}", operation_id="stopTrial", status_code=204)
def stop_trial(number: int, repairs: RunningRepairs) -> None:
    repairs.forget(number)


@router.post("/trials/{number}/apply", operation_id="applyTrial")
def apply_trial(
    number: int,
    repairs: RunningRepairs,
    catalogue: OpenCatalogue,
    crawler: RunningCrawler,
    decision: Decision | None = None,
) -> Change:
    result = repairs.get(number).result
    decision = decision or Decision()
    if isinstance(result, trial.SourceTrial):
        done = apply.move_source(catalogue, result)
    elif isinstance(result, trial.FilesTrial):
        also, without = ({str(uid) for uid in s} for s in (decision.also, decision.without))
        chosen = [
            pair
            for pair in result.plan.pairs
            if pair.lost.uid in also
            or (pair.level.name in decision.levels and pair.lost.uid not in without)
        ]
        done = apply.move_files(catalogue, result, chosen)
    else:
        raise Refused("This trial has no result yet.")
    repairs.forget(number)
    return finished(done, crawler)


def finished(done: apply.Done, crawler: RunningCrawler) -> Change:
    for source in done.to_scan:
        crawler.request(source)
    crawler.wake()
    return Change(changed=done.changed, undo=None if done.batch.is_empty else done.batch.id)


# ---------- one file, chosen by hand ----------


@router.post("/files", operation_id="listFilesNear", dependencies=[Depends(who_may_change)])
def list_files_near(near: NearQuestion, catalogue: OpenCatalogue, who: AnyCaller) -> list[NearFile]:
    """The spatial files directly in a folder. Those of the right format come first. No GET, for
    the same reason as `browse`."""
    folder = clean_folder(who, near.folder)
    with catalogue.read() as db:
        wanted = db.execute("SELECT format FROM asset WHERE uid = ?", (str(near.asset),)).fetchone()
    if wanted is None:
        raise NotThere("This file is no longer in the catalogue.")
    files = [
        NearFile(
            name=found.name, path=matching.full_path(folder, found.path), format=found.format,
            size=found.size, modified_at=from_ns(found.modified_ns),
            fits=found.format == wanted["format"],
        )
        for found in trial.assets_directly_in(folder)
    ]  # fmt: skip
    return sorted(files, key=lambda file: (not file.fits, file.name.casefold()))[:1000]


@router.post("/one", operation_id="repairOne")
def repair_one(
    wanted: OneFile, catalogue: OpenCatalogue, crawler: RunningCrawler, who: AnyCaller
) -> Change:
    """Says by hand which file an entry continues with."""
    path = clean_folder(who, wanted.path)
    result, pair = trial.by_hand(catalogue, str(wanted.asset), path)
    return finished(apply.move_files(catalogue, result, [pair]), crawler)
