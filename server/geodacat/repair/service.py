"""Runs trials in the background, because listing a network drive can take minutes."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event, Lock, Thread
from typing import Literal

from geodacat.catalog.database import Catalogue
from geodacat.errors import NotThere, Refused
from geodacat.repair.trial import FilesTrial, SourceTrial, try_files, try_source

log = logging.getLogger(__name__)
KEPT = 4  # trials whose result can still be used


class Stopped(Exception):
    pass


@dataclass
class Trial:
    id: int
    state: Literal["looking", "done", "failed"] = "looking"
    seen: int = 0  # files
    problem: str | None = None
    result: SourceTrial | FilesTrial | None = None
    stop: Event = field(default_factory=Event)

    def progress(self, files: int) -> None:
        self.seen = files
        if self.stop.is_set():
            raise Stopped


class Repairs:
    def __init__(self, catalogue: Catalogue) -> None:
        self.catalogue = catalogue
        self.trials: dict[int, Trial] = {}
        self.last = 0
        self.lock = Lock()

    def start_source(self, source_id: int, folder: str) -> Trial:
        return self._start(lambda t: try_source(self.catalogue, source_id, folder, t.progress))

    def start_files(self, source: int | None, asset: str | None, folder: str) -> Trial:
        return self._start(lambda t: try_files(self.catalogue, source, asset, folder, t.progress))

    def _start(self, work: Callable[[Trial], SourceTrial | FilesTrial]) -> Trial:
        with self.lock:
            self.last += 1
            trial = self.trials[self.last] = Trial(self.last)
            for old in list(self.trials)[:-KEPT]:
                self.trials.pop(old).stop.set()
        Thread(target=self._run, args=(trial, work), name="trial", daemon=True).start()
        return trial

    def _run(self, trial: Trial, work: Callable[[Trial], SourceTrial | FilesTrial]) -> None:
        try:
            trial.result = work(trial)
            trial.state = "done"
        except Stopped:
            trial.problem, trial.state = "Stopped.", "failed"
        except Refused as error:
            trial.problem, trial.state = str(error), "failed"
        except Exception:
            log.exception("A trial failed")
            trial.problem, trial.state = "The search stopped because of a fault.", "failed"

    def get(self, number: int) -> Trial:
        trial = self.trials.get(number)
        if trial is None:
            raise NotThere("This trial is no longer available. Please look again.")
        return trial

    def forget(self, number: int) -> None:
        trial = self.trials.pop(number, None)
        if trial:
            trial.stop.set()

    def stop(self) -> None:
        for trial in self.trials.values():
            trial.stop.set()
